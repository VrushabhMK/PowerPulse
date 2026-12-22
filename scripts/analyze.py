"""Anomaly detection and consumption forecasting for PowerPulse.

Anomaly detection
─────────────────
Primary method: IQR-based rolling detection (robust to non-normal distributions).
  - Rolling window of 24 hours; IQR computed from shift(1) to prevent leakage.
  - Lower fence = Q1 − 3×IQR; upper fence = Q3 + 3×IQR (wide fences -> fewer false positives).
  - Severity levels: MODERATE (2-3 IQR), HIGH (3-5 IQR), CRITICAL (>5 IQR).

Secondary method: rolling Z-score (mean/std), stored alongside IQR results.

Optional: Isolation Forest scores for comparison (does NOT override IQR labels).

Forecasting
───────────
Features:
  - Lag features: t-1, t-2, t-3, t-6, t-12, t-24, t-48, t-168 hours.
  - Rolling features: 24-hour and 168-hour rolling mean (computed from shift(1) to prevent leakage).
  - Calendar: hour-of-day, day-of-week, month, is_weekend.

Models:
  1. Naive baseline: predicted = last observed value (lag-1).
  2. Random Forest regressor (scikit-learn).

Split: chronological 70 % train / 10 % validation / 20 % test.
Metrics: MAE, RMSE, R² computed on test set only.

Output files
────────────
  data/processed/hourly_anomalies.csv    -- anomaly records with explanation
  data/processed/forecast_predictions.csv -- actual vs predicted vs naive (test set)
  data/processed/future_forecast.csv     -- 24-hour ahead forecast
  data/processed/model_metrics.json      -- evaluation metrics
"""
from __future__ import annotations

from pathlib import Path
import json
import sys
import warnings

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor, IsolationForest
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

warnings.filterwarnings("ignore", category=FutureWarning)

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"
HOURLY = PROC / "hourly_local.csv"


def safe_str(p) -> str:
    """Return path as ASCII-safe string (avoids UnicodeEncodeError on Windows consoles)."""
    return str(p).encode('ascii', 'backslashreplace').decode('ascii')


# ── Anomaly thresholds (configurable) ────────────────────────────────────────
ROLLING_WINDOW = 24          # hours
IQR_MIN_PERIODS = 12         # minimum observations to compute IQR
IQR_FENCE_FACTOR = 3.0       # multiplier for IQR fences
ZSCORE_THRESHOLD = 3.0       # standard deviations for Z-score flag
SEVERITY_HIGH = 5.0          # IQR multiples for HIGH severity
SEVERITY_CRITICAL = 8.0      # IQR multiples for CRITICAL severity

# ── Forecasting thresholds ────────────────────────────────────────────────────
LAGS = [1, 2, 3, 6, 12, 24, 48, 168]
TRAIN_FRAC = 0.70
VAL_FRAC = 0.10
# TEST_FRAC = remaining 0.20


# ─────────────────────────────────────────────────────────────────────────────
# Anomaly detection helpers
# ─────────────────────────────────────────────────────────────────────────────

def _rolling_iqr(series: pd.Series, window: int, min_periods: int):
    """Compute rolling Q1 and Q3 using shift(1) to prevent leakage."""
    shifted = series.shift(1)
    q1 = shifted.rolling(window, min_periods=min_periods).quantile(0.25)
    q3 = shifted.rolling(window, min_periods=min_periods).quantile(0.75)
    return q1, q3


def detect_anomalies_iqr(df: pd.DataFrame, col: str = "global_active_power") -> pd.DataFrame:
    """IQR-based rolling anomaly detection. Returns anomaly rows with metadata."""
    series = df[col].copy()
    q1, q3 = _rolling_iqr(series, ROLLING_WINDOW, IQR_MIN_PERIODS)
    iqr = q3 - q1

    lower_fence = q1 - IQR_FENCE_FACTOR * iqr
    upper_fence = q3 + IQR_FENCE_FACTOR * iqr

    is_anomaly = (series < lower_fence) | (series > upper_fence)
    deviation_iqr = pd.Series(np.nan, index=series.index, dtype=float)
    non_zero_iqr = iqr.replace(0, np.nan)
    deviation_iqr[is_anomaly] = (
        (series[is_anomaly] - ((q1[is_anomaly] + q3[is_anomaly]) / 2))
        / non_zero_iqr[is_anomaly]
    ).abs()

    # Rolling Z-score (secondary)
    rolling_mean = series.shift(1).rolling(ROLLING_WINDOW, min_periods=IQR_MIN_PERIODS).mean()
    rolling_std = (
        series.shift(1)
        .rolling(ROLLING_WINDOW, min_periods=IQR_MIN_PERIODS)
        .std(ddof=0)
        .replace(0, np.nan)
    )
    z_score = (series - rolling_mean) / rolling_std

    anomaly_df = df.loc[is_anomaly].copy()
    anomaly_df["rolling_q1_kw"] = q1[is_anomaly]
    anomaly_df["rolling_q3_kw"] = q3[is_anomaly]
    anomaly_df["rolling_iqr_kw"] = iqr[is_anomaly]
    anomaly_df["lower_fence_kw"] = lower_fence[is_anomaly]
    anomaly_df["upper_fence_kw"] = upper_fence[is_anomaly]
    anomaly_df["rolling_mean_kw"] = rolling_mean[is_anomaly]
    anomaly_df["deviation_iqr_multiples"] = deviation_iqr[is_anomaly]
    anomaly_df["z_score"] = z_score[is_anomaly]
    anomaly_df["direction"] = np.where(
        series[is_anomaly] > anomaly_df["upper_fence_kw"],
        "unusually_high",
        "unusually_low",
    )

    def _severity(d: float) -> str:
        if pd.isna(d):
            return "UNKNOWN"
        if d >= SEVERITY_CRITICAL:
            return "CRITICAL"
        if d >= SEVERITY_HIGH:
            return "HIGH"
        return "MODERATE"

    anomaly_df["severity"] = anomaly_df["deviation_iqr_multiples"].map(_severity)
    anomaly_df["detection_method"] = "IQR_rolling"
    anomaly_df["explanation"] = anomaly_df.apply(
        lambda r: (
            f"Hourly average power ({r[col]:.3f} kW) is {r['direction'].replace('_', ' ')} "
            f"compared to the preceding {ROLLING_WINDOW}-hour window "
            f"(Q1={r['rolling_q1_kw']:.3f}, Q3={r['rolling_q3_kw']:.3f} kW). "
            f"Deviation: {r['deviation_iqr_multiples']:.1f}× IQR. "
            "This is a statistical flag; verify with appliance logs before concluding a fault."
        ),
        axis=1,
    )
    return anomaly_df.reset_index()


def add_isolation_forest_scores(df: pd.DataFrame, col: str = "global_active_power") -> pd.DataFrame:
    """Add Isolation Forest anomaly scores as a comparison column (not primary label)."""
    try:
        X = df[[col]].dropna()
        iso = IsolationForest(n_estimators=100, contamination=0.02, random_state=42)
        scores = iso.fit_predict(X)
        score_values = iso.score_samples(X)
        df = df.copy()
        df.loc[X.index, "isolation_forest_flag"] = (scores == -1).astype(int)
        df.loc[X.index, "isolation_forest_score"] = score_values
    except Exception as exc:  # noqa: BLE001
        print(f"  Isolation Forest skipped: {exc}", file=sys.stderr)
    return df


# ─────────────────────────────────────────────────────────────────────────────
# Forecasting helpers
# ─────────────────────────────────────────────────────────────────────────────

def build_features(df: pd.DataFrame, col: str = "global_active_power") -> pd.DataFrame:
    """Build lag + rolling + calendar features. All rolling/lags use shift(1) to prevent leakage."""
    out = df[[col]].copy()
    # Lag features
    for lag in LAGS:
        out[f"lag_{lag}h"] = out[col].shift(lag)
    # Rolling means (lagged so current row not included)
    out["rolling_mean_24h"] = out[col].shift(1).rolling(24, min_periods=12).mean()
    out["rolling_mean_168h"] = out[col].shift(1).rolling(168, min_periods=24).mean()
    out["rolling_std_24h"] = out[col].shift(1).rolling(24, min_periods=12).std(ddof=0)
    # Calendar
    out["hour"] = out.index.hour
    out["dayofweek"] = out.index.dayofweek
    out["month"] = out.index.month
    out["is_weekend"] = (out.index.dayofweek >= 5).astype(int)
    # Target: next-hour power (shift -1)
    out["target"] = out[col].shift(-1)
    return out.dropna()


def evaluate(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    return {
        "MAE":  float(mean_absolute_error(y_true, y_pred)),
        "RMSE": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "R2":   float(r2_score(y_true, y_pred)),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    if not HOURLY.exists():
        print(
            "ERROR: hourly_local.csv not found. Run:\n  python scripts/preprocess.py",
            file=sys.stderr,
        )
        sys.exit(1)

    print("Loading hourly data ...")
    df = pd.read_csv(HOURLY, parse_dates=["timestamp"]).sort_values("timestamp")
    df = df.set_index("timestamp").asfreq("h")
    df["global_active_power"] = df["global_active_power"].interpolate(limit=2)
    df = df.dropna(subset=["global_active_power"]).copy()
    print(f"  Loaded {len(df):,} hourly records.")

    # ── Anomaly detection ─────────────────────────────────────────────────────
    print("Running IQR anomaly detection...")
    anomalies = detect_anomalies_iqr(df)
    anomalies = add_isolation_forest_scores(
        anomalies.set_index("timestamp") if "timestamp" in anomalies.columns else anomalies,
        col="global_active_power",
    ).reset_index()
    anomaly_path = PROC / "hourly_anomalies.csv"
    anomalies.to_csv(anomaly_path, index=False)
    print(f"  Flagged {len(anomalies):,} anomalous hourly records -> {safe_str(anomaly_path)}")

    # ── Forecasting ───────────────────────────────────────────────────────────
    print("Building feature matrix...")
    model_df = build_features(df)
    feature_cols = [c for c in model_df.columns if c != "target"]

    n = len(model_df)
    train_end = int(n * TRAIN_FRAC)
    val_end = int(n * (TRAIN_FRAC + VAL_FRAC))

    train = model_df.iloc[:train_end]
    # val   = model_df.iloc[train_end:val_end]  # available for hyper-param tuning
    test  = model_df.iloc[val_end:]

    X_train, y_train = train[feature_cols].values, train["target"].values
    X_test,  y_test  = test[feature_cols].values,  test["target"].values

    print(f"  Train: {len(train):,} | Test: {len(test):,} rows")

    # Naive baseline
    naive_pred = test[f"lag_1h"].values  # last observed = lag-1

    # Random Forest
    print("  Training Random Forest...")
    rf = RandomForestRegressor(
        n_estimators=100,
        max_depth=14,
        min_samples_leaf=2,
        random_state=42,
        n_jobs=-1,
    )
    rf.fit(X_train, y_train)
    rf_pred = rf.predict(X_test)

    metrics = {
        "target": "next-hour average global_active_power (kW)",
        "train_rows": int(len(train)),
        "val_rows":   int(val_end - train_end),
        "test_rows":  int(len(test)),
        "chronological_split": {
            "train_end_timestamp": str(train.index[-1]),
            "test_start_timestamp": str(test.index[0]),
        },
        "random_forest": evaluate(y_test, rf_pred),
        "naive_last_hour_baseline": evaluate(y_test, naive_pred),
        "note": (
            "Metrics computed on chronologically held-out test set. "
            "Random Forest R² > naive R² indicates learning beyond persistence. "
            "Historical single-household 2006-2010 dataset -- not an operational forecast."
        ),
    }
    (PROC / "model_metrics.json").write_text(json.dumps(metrics, indent=2))
    print(f"  RF   -> MAE={metrics['random_forest']['MAE']:.4f} kW  "
          f"RMSE={metrics['random_forest']['RMSE']:.4f}  "
          f"R2={metrics['random_forest']['R2']:.4f}")
    print(f"  Naive-> MAE={metrics['naive_last_hour_baseline']['MAE']:.4f} kW  "
          f"RMSE={metrics['naive_last_hour_baseline']['RMSE']:.4f}  "
          f"R2={metrics['naive_last_hour_baseline']['R2']:.4f}")

    # Test-set predictions CSV
    pred_df = pd.DataFrame({
        "timestamp": test.index + pd.Timedelta(hours=1),
        "actual_next_hour_kw": y_test,
        "predicted_next_hour_kw": rf_pred,
        "naive_prediction_kw": naive_pred,
        "abs_error_rf": np.abs(y_test - rf_pred),
        "abs_error_naive": np.abs(y_test - naive_pred),
    })
    pred_path = PROC / "forecast_predictions.csv"
    pred_df.to_csv(pred_path, index=False)
    print(f"  Saved predictions: {safe_str(pred_path)} ({len(pred_df):,} rows)")

    # ── 24-hour future forecast ───────────────────────────────────────────────
    print("Generating 24-hour-ahead forecast...")
    last_known = df.copy()
    future_rows = []
    current_series = last_known["global_active_power"].copy()

    for h in range(1, 25):
        next_ts = current_series.index[-1] + pd.Timedelta(hours=1)
        # Rebuild features from updated series
        temp_df = pd.DataFrame({"global_active_power": current_series})
        temp_df.index.name = "timestamp"
        future_feat = build_features(temp_df)
        if future_feat.empty:
            break
        last_feat = future_feat.iloc[[-1]][feature_cols]
        try:
            pred_val = float(rf.predict(last_feat)[0])
        except Exception:
            pred_val = float(current_series.iloc[-1])  # fallback

        future_rows.append({"timestamp": next_ts, "forecast_kw": max(0.0, pred_val)})
        # Append prediction to series so next step can use it as lag feature
        current_series = pd.concat([
            current_series,
            pd.Series([pred_val], index=[next_ts], name="global_active_power"),
        ])

    future_df = pd.DataFrame(future_rows)
    future_path = PROC / "future_forecast.csv"
    future_df.to_csv(future_path, index=False)
    print(f"  Saved 24-hour forecast: {safe_str(future_path)}")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
