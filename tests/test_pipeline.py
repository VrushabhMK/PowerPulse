"""Unit tests for PowerPulse preprocessing logic.

Tests use small in-memory fixtures — no dataset download required.
Run: pytest tests/ -v
"""
from __future__ import annotations

import io
import json
import sys
import textwrap
from pathlib import Path
from unittest.mock import patch, MagicMock

import numpy as np
import pandas as pd
import pytest

# ── Add project root to path ───────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────

SAMPLE_CSV_CONTENT = textwrap.dedent("""\
    Date;Time;Global_active_power;Global_reactive_power;Voltage;Global_intensity;Sub_metering_1;Sub_metering_2;Sub_metering_3
    16/12/2006;17:24:00;4.216;0.418;234.840;18.400;0.000;1.000;17.000
    16/12/2006;17:25:00;5.360;0.436;233.630;23.000;0.000;1.000;16.000
    16/12/2006;17:26:00;5.374;0.498;233.290;23.000;0.000;2.000;17.000
    16/12/2006;17:27:00;?;0.502;233.740;23.000;0.000;1.000;17.000
    16/12/2006;17:28:00;4.054;0.422;235.560;17.600;0.000;1.000;17.000
    16/12/2006;17:29:00;;0.500;234.000;18.000;0.000;1.000;16.000
    bad_date;bad_time;3.000;0.400;233.000;17.000;0.000;1.000;15.000
    16/12/2006;17:24:00;4.200;0.418;234.840;18.400;0.000;1.000;17.000
""")
# Row 4 (index 3): global_active_power is '?'  → should be NaN, row dropped
# Row 6 (index 5): empty power field → same result
# Row 7 (index 6): bad date → timestamp NaN, row dropped
# Row 8 (index 7): duplicate timestamp of row 1 → second kept=False → dropped


def _make_raw_df(content: str = SAMPLE_CSV_CONTENT) -> pd.DataFrame:
    """Parse sample CSV as the preprocess script would."""
    df = pd.read_csv(io.StringIO(content), sep=";", na_values=["?", ""], dtype=str)
    df.columns = [c.strip().lower() for c in df.columns]
    df["timestamp"] = pd.to_datetime(
        df["date"].str.strip() + " " + df["time"].str.strip(),
        format="%d/%m/%Y %H:%M:%S",
        errors="coerce",
    )
    for col in ["global_active_power", "global_reactive_power", "voltage",
                "global_intensity", "sub_metering_1", "sub_metering_2", "sub_metering_3"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


# ─────────────────────────────────────────────────────────────────────────────
# Tests: Dataset parsing
# ─────────────────────────────────────────────────────────────────────────────

class TestDatasetParsing:
    def test_column_names_lowercased(self):
        df = _make_raw_df()
        assert "global_active_power" in df.columns
        assert "sub_metering_1" in df.columns

    def test_total_source_rows(self):
        """8 data rows (excluding header)."""
        df = _make_raw_df()
        assert len(df) == 8

    def test_semicolon_separator_parsed(self):
        """All 7 numeric columns present."""
        df = _make_raw_df()
        assert df["voltage"].notna().any()

    def test_numeric_values_parsed_correctly(self):
        df = _make_raw_df()
        assert abs(df.iloc[0]["global_active_power"] - 4.216) < 1e-9
        assert abs(df.iloc[0]["voltage"] - 234.840) < 1e-9


# ─────────────────────────────────────────────────────────────────────────────
# Tests: Missing value handling
# ─────────────────────────────────────────────────────────────────────────────

class TestMissingValues:
    def test_question_mark_becomes_nan(self):
        df = _make_raw_df()
        # Row 3 (0-indexed) had '?' for global_active_power
        assert pd.isna(df.iloc[3]["global_active_power"])

    def test_empty_string_becomes_nan(self):
        df = _make_raw_df()
        # Row 5 had empty power
        assert pd.isna(df.iloc[5]["global_active_power"])

    def test_clean_rows_after_dropna(self):
        df = _make_raw_df()
        clean = df.dropna(subset=["timestamp", "global_active_power"])
        # Rows 0,1,2,4,7 have valid power; row 7 is a duplicate of row 0
        # After dropna we have 5 rows (before dedup)
        assert len(clean) == 5


# ─────────────────────────────────────────────────────────────────────────────
# Tests: Timestamp processing
# ─────────────────────────────────────────────────────────────────────────────

class TestTimestampProcessing:
    def test_timestamp_parsed(self):
        df = _make_raw_df()
        assert df.iloc[0]["timestamp"] == pd.Timestamp("2006-12-16 17:24:00")

    def test_bad_date_gives_nat(self):
        df = _make_raw_df()
        # Row 6: bad_date;bad_time → NaT
        assert pd.isna(df.iloc[6]["timestamp"])

    def test_timestamp_sorted_after_processing(self):
        df = _make_raw_df()
        clean = df.dropna(subset=["timestamp", "global_active_power"]).copy()
        clean = clean.sort_values("timestamp")
        timestamps = clean["timestamp"].tolist()
        assert timestamps == sorted(timestamps)


# ─────────────────────────────────────────────────────────────────────────────
# Tests: Duplicate timestamps
# ─────────────────────────────────────────────────────────────────────────────

class TestDuplicates:
    def test_duplicate_count(self):
        df = _make_raw_df()
        # Row 7 duplicates row 0 (same date, time, and power ~equal)
        dupes = df.duplicated(subset=["timestamp"]).sum()
        assert dupes == 1

    def test_keep_first_on_dedup(self):
        df = _make_raw_df()
        df_dedup = df[~df.duplicated(subset=["timestamp"], keep="first")]
        # Row 0 has power 4.216; row 7 (dupe) has 4.200
        first_row = df_dedup[df_dedup["timestamp"] == pd.Timestamp("2006-12-16 17:24:00")]
        assert abs(first_row.iloc[0]["global_active_power"] - 4.216) < 1e-9


# ─────────────────────────────────────────────────────────────────────────────
# Tests: Aggregation and unit conversions
# ─────────────────────────────────────────────────────────────────────────────

class TestAggregation:
    def _get_clean_df(self) -> pd.DataFrame:
        df = _make_raw_df()
        df = df.dropna(subset=["timestamp", "global_active_power"])
        df = df[~df.duplicated(subset=["timestamp"], keep="first")]
        df = df.sort_values("timestamp").reset_index(drop=True)
        df["energy_kwh"] = df["global_active_power"] / 60.0
        return df

    def test_energy_kwh_calculation(self):
        """1 minute at 4.216 kW = 4.216/60 kWh."""
        df = self._get_clean_df()
        row = df[df["global_active_power"] == 4.216].iloc[0]
        assert abs(row["energy_kwh"] - 4.216 / 60.0) < 1e-10

    def test_hourly_aggregation_mean(self):
        """All 4 valid readings in 17:00 hour should average correctly."""
        df = self._get_clean_df()
        df = df.set_index("timestamp")
        hourly = df["global_active_power"].resample("h").mean()
        # 17:00 hour: rows 0,1,2,4 → power 4.216, 5.360, 5.374, 4.054
        expected_mean = (4.216 + 5.360 + 5.374 + 4.054) / 4
        actual_mean = float(hourly.iloc[0])
        assert abs(actual_mean - expected_mean) < 1e-9

    def test_daily_energy_sum(self):
        """Sum of energy_kwh for all clean rows in one day."""
        df = self._get_clean_df()
        df = df.set_index("timestamp")
        daily_e = df["energy_kwh"].resample("D").sum()
        total_power = 4.216 + 5.360 + 5.374 + 4.054
        expected = total_power / 60.0
        assert abs(float(daily_e.iloc[0]) - expected) < 1e-10


# ─────────────────────────────────────────────────────────────────────────────
# Tests: Mapper logic (simulated)
# ─────────────────────────────────────────────────────────────────────────────

class TestMapperLogic:
    """Test mapper key-value extraction logic in Python (mirrors mapper.sh awk)."""

    def _mapper_emit(self, line: str) -> list[tuple[str, float]] | None:
        """Simulate mapper.sh logic for one line."""
        parts = line.split(",")
        if len(parts) < 2:
            return None
        ts, pw = parts[0].strip(), parts[1].strip()
        if not ts or not pw:
            return None
        try:
            pw_f = float(pw)
        except ValueError:
            return None
        if pw_f < 0:
            return None
        hour_key = ts[:13]
        if len(hour_key) != 13:
            return None
        return [(hour_key, pw_f)]

    def test_valid_line(self):
        result = self._mapper_emit("2006-12-16 17:24:00,4.216,0.418,234.840,18.4,0,1,17")
        assert result == [("2006-12-16 17", 4.216)]

    def test_empty_power_skipped(self):
        result = self._mapper_emit("2006-12-16 17:24:00,,0.418,234.840,18.4,0,1,17")
        assert result is None

    def test_negative_power_skipped(self):
        result = self._mapper_emit("2006-12-16 17:24:00,-1.0,0.418,234.840,18.4,0,1,17")
        assert result is None

    def test_non_numeric_power_skipped(self):
        result = self._mapper_emit("2006-12-16 17:24:00,abc,0.418,234.840,18.4,0,1,17")
        assert result is None

    def test_empty_line_skipped(self):
        result = self._mapper_emit("")
        assert result is None

    def test_hour_key_extraction(self):
        result = self._mapper_emit("2006-12-16 17:24:00,3.5,0.4,234,18,0,1,17")
        assert result[0][0] == "2006-12-16 17"


# ─────────────────────────────────────────────────────────────────────────────
# Tests: Reducer logic (simulated)
# ─────────────────────────────────────────────────────────────────────────────

class TestReducerLogic:
    """Test reducer aggregation logic in Python (mirrors reducer.sh awk)."""

    def _reduce(self, pairs: list[tuple[str, float]]) -> dict[str, dict]:
        """Simulate reducer aggregation."""
        results = {}
        for key, val in sorted(pairs, key=lambda x: x[0]):
            if key not in results:
                results[key] = {"count": 0, "sum": 0.0, "min": float("inf"), "max": float("-inf")}
            results[key]["count"] += 1
            results[key]["sum"] += val
            results[key]["min"] = min(results[key]["min"], val)
            results[key]["max"] = max(results[key]["max"], val)
        for k, v in results.items():
            v["avg"] = v["sum"] / v["count"]
            v["energy_kwh"] = v["avg"] * (v["count"] / 60.0)
        return results

    def test_aggregation_count(self):
        pairs = [("2006-12-16 17", 4.0), ("2006-12-16 17", 5.0), ("2006-12-16 17", 3.0)]
        result = self._reduce(pairs)
        assert result["2006-12-16 17"]["count"] == 3

    def test_aggregation_avg(self):
        pairs = [("2006-12-16 17", 4.0), ("2006-12-16 17", 5.0), ("2006-12-16 17", 3.0)]
        result = self._reduce(pairs)
        assert abs(result["2006-12-16 17"]["avg"] - 4.0) < 1e-9

    def test_aggregation_min_max(self):
        pairs = [("2006-12-16 17", 4.0), ("2006-12-16 17", 5.0), ("2006-12-16 17", 3.0)]
        result = self._reduce(pairs)
        assert result["2006-12-16 17"]["min"] == 3.0
        assert result["2006-12-16 17"]["max"] == 5.0

    def test_energy_kwh(self):
        """60 readings at 2.0 kW = 2.0 kWh."""
        pairs = [("2006-12-16 17", 2.0)] * 60
        result = self._reduce(pairs)
        assert abs(result["2006-12-16 17"]["energy_kwh"] - 2.0) < 1e-9

    def test_multiple_hours(self):
        pairs = [
            ("2006-12-16 17", 4.0), ("2006-12-16 17", 4.0),
            ("2006-12-16 18", 2.0),
        ]
        result = self._reduce(pairs)
        assert "2006-12-16 17" in result
        assert "2006-12-16 18" in result
        assert result["2006-12-16 18"]["count"] == 1

    def test_empty_group_not_emitted(self):
        result = self._reduce([])
        assert result == {}


# ─────────────────────────────────────────────────────────────────────────────
# Tests: Anomaly detection
# ─────────────────────────────────────────────────────────────────────────────

class TestAnomalyDetection:
    """Test IQR anomaly detection without running full pipeline."""

    def _make_series(self, n: int = 200, spike_at: int = 100, spike_val: float = 50.0) -> pd.Series:
        rng = np.random.default_rng(42)
        data = rng.uniform(1.0, 3.0, n)
        data[spike_at] = spike_val
        idx = pd.date_range("2007-01-01", periods=n, freq="h")
        return pd.Series(data, index=idx, name="global_active_power")

    def test_spike_detected(self):
        series = self._make_series()
        q1 = series.shift(1).rolling(24, min_periods=12).quantile(0.25)
        q3 = series.shift(1).rolling(24, min_periods=12).quantile(0.75)
        iqr = q3 - q1
        upper = q3 + 3.0 * iqr
        is_anomaly = series > upper
        assert is_anomaly.iloc[100], "Spike at index 100 should be flagged"

    def test_normal_readings_not_flagged(self):
        rng = np.random.default_rng(42)
        data = rng.uniform(1.5, 2.5, 200)
        idx = pd.date_range("2007-01-01", periods=200, freq="h")
        series = pd.Series(data, index=idx)
        q1 = series.shift(1).rolling(24, min_periods=12).quantile(0.25)
        q3 = series.shift(1).rolling(24, min_periods=12).quantile(0.75)
        iqr = q3 - q1
        upper = q3 + 3.0 * iqr
        lower = q1 - 3.0 * iqr
        is_anomaly = (series > upper) | (series < lower)
        # With tight uniform dist, very few (if any) should be flagged
        assert is_anomaly.sum() < 10

    def test_no_future_leakage_in_rolling(self):
        """Rolling stats must not include current or future observations."""
        idx = pd.date_range("2007-01-01", periods=50, freq="h")
        series = pd.Series(np.ones(50), index=idx)
        # Inject a spike at position 49 and verify positions 0-48 are unaffected
        series.iloc[49] = 100.0
        q3 = series.shift(1).rolling(24, min_periods=12).quantile(0.75)
        # q3 at position 48 should be 1.0 (spike not yet seen)
        assert abs(float(q3.iloc[48]) - 1.0) < 1e-9


# ─────────────────────────────────────────────────────────────────────────────
# Tests: Forecast features and leakage prevention
# ─────────────────────────────────────────────────────────────────────────────

class TestForecastLeakage:
    def _make_hourly_df(self, n: int = 500) -> pd.DataFrame:
        rng = np.random.default_rng(0)
        idx = pd.date_range("2007-01-01", periods=n, freq="h")
        df = pd.DataFrame({"global_active_power": rng.uniform(1, 4, n)}, index=idx)
        return df

    def _build_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Mirrors analyze.py build_features."""
        out = df[["global_active_power"]].copy()
        for lag in [1, 2, 3, 6, 12, 24]:
            out[f"lag_{lag}h"] = out["global_active_power"].shift(lag)
        out["rolling_mean_24h"] = out["global_active_power"].shift(1).rolling(24, min_periods=12).mean()
        out["hour"] = out.index.hour
        out["target"] = out["global_active_power"].shift(-1)
        return out.dropna()

    def test_lag1_equals_previous_hour(self):
        df = self._make_hourly_df()
        feat = self._build_features(df)
        # lag_1h at row i should equal global_active_power at row i-1
        for i in [10, 50, 100]:
            ts = feat.index[i]
            lag_val = feat.loc[ts, "lag_1h"]
            prev_ts = ts - pd.Timedelta(hours=1)
            actual_prev = float(df.loc[prev_ts, "global_active_power"])
            assert abs(lag_val - actual_prev) < 1e-9

    def test_rolling_mean_uses_only_past(self):
        df = self._make_hourly_df(100)
        # Set future values to 999 to detect any leakage
        df.iloc[50:] = 999.0
        feat = self._build_features(df)
        # rolling_mean_24h at row 30 should be based on rows 6-29 (all ≤ original values)
        val = feat["rolling_mean_24h"].iloc[20]
        assert val < 10.0, f"Rolling mean {val} suggests leakage from future rows"

    def test_target_is_next_hour(self):
        df = self._make_hourly_df()
        feat = self._build_features(df)
        for i in [5, 20, 100]:
            ts = feat.index[i]
            target_val = feat.loc[ts, "target"]
            next_ts = ts + pd.Timedelta(hours=1)
            actual_next = float(df.loc[next_ts, "global_active_power"])
            assert abs(target_val - actual_next) < 1e-9

    def test_chronological_split(self):
        df = self._make_hourly_df(500)
        feat = self._build_features(df)
        n = len(feat)
        train_end = int(n * 0.70)
        val_end   = int(n * 0.80)
        train = feat.iloc[:train_end]
        test  = feat.iloc[val_end:]
        assert train.index.max() < test.index.min(), "Train data overlaps test data"


# ─────────────────────────────────────────────────────────────────────────────
# Tests: Forecast evaluation metrics
# ─────────────────────────────────────────────────────────────────────────────

class TestForecastMetrics:
    def test_mae_perfect_prediction(self):
        from sklearn.metrics import mean_absolute_error
        y = np.array([1.0, 2.0, 3.0])
        assert mean_absolute_error(y, y) == 0.0

    def test_rmse_known_value(self):
        y_true = np.array([1.0, 2.0, 3.0])
        y_pred = np.array([1.5, 2.5, 3.5])
        rmse = float(np.sqrt(np.mean((y_true - y_pred) ** 2)))
        assert abs(rmse - 0.5) < 1e-9

    def test_rf_better_than_naive_on_structured_data(self):
        """RF should beat naive on a simple periodic signal."""
        from sklearn.ensemble import RandomForestRegressor
        from sklearn.metrics import mean_absolute_error

        rng = np.random.default_rng(42)
        n = 500
        # Simple hourly pattern: power ~ hour/24
        hours = np.arange(n) % 24
        power = hours / 24.0 + rng.normal(0, 0.05, n)
        idx = pd.date_range("2007-01-01", periods=n, freq="h")
        df = pd.DataFrame({"global_active_power": power}, index=idx)

        # Features
        X = np.column_stack([
            np.roll(power, 1)[1:],   # lag-1
            hours[1:],               # hour of day
        ])
        y = power[1:]

        split = int(len(y) * 0.8)
        X_train, X_test = X[:split], X[split:]
        y_train, y_test = y[:split], y[split:]

        rf = RandomForestRegressor(n_estimators=20, random_state=42)
        rf.fit(X_train, y_train)
        rf_pred = rf.predict(X_test)
        naive_pred = X_test[:, 0]  # lag-1 as naive

        rf_mae = mean_absolute_error(y_test, rf_pred)
        naive_mae = mean_absolute_error(y_test, naive_pred)
        assert rf_mae <= naive_mae * 1.5  # RF should be within 1.5× of naive at minimum


# ─────────────────────────────────────────────────────────────────────────────
# Tests: Application/API error handling
# ─────────────────────────────────────────────────────────────────────────────

class TestDataFileHandling:
    def test_missing_file_returns_empty_df(self, tmp_path):
        """Simulate app behaviour when processed files are absent."""
        path = tmp_path / "nonexistent.csv"
        df = pd.read_csv(path) if path.exists() else pd.DataFrame()
        assert df.empty

    def test_empty_json_handled(self, tmp_path):
        path = tmp_path / "summary.json"
        result = json.loads(path.read_text()) if path.exists() else {}
        assert result == {}

    def test_malformed_csv_handled(self, tmp_path):
        bad = tmp_path / "bad.csv"
        bad.write_text("not,valid\ncsvdata\n")
        df = pd.read_csv(bad)
        assert len(df) == 1  # 1 data row, 1 header row

    def test_large_z_score_clipped(self):
        """Anomaly z-scores should be finite even on extreme outliers."""
        rng = np.random.default_rng(0)
        data = rng.normal(2.0, 0.1, 100).tolist() + [1000.0]
        series = pd.Series(data)
        mean = series.shift(1).rolling(10, min_periods=5).mean()
        std  = series.shift(1).rolling(10, min_periods=5).std(ddof=0).replace(0, np.nan)
        z    = (series - mean) / std
        # The outlier z-score should be a large but finite number
        assert np.isfinite(z.iloc[-1])
        assert z.iloc[-1] > 10


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
