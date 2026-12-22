"""Preprocess the UCI Individual Household Electric Power Consumption dataset.

Input : data/raw/household_power_consumption.txt  (semicolon-delimited)
Outputs:
  data/processed/power_clean.csv           — headerless minute-level CSV for HDFS/Hive
  data/processed/hourly_local.csv          — hourly aggregates with header (local use)
  data/processed/daily_local.csv           — daily aggregates with header (local use)
  data/processed/preprocess_summary.json   — data-quality report

Quality rules
─────────────
- '?' and blank cells → NaN.
- Rows missing the primary target (global_active_power) are flagged but counted.
- Rows with unparseable timestamp are excluded.
- Duplicate timestamps: keep first occurrence (they are rare sensor artifacts).
- All seven numeric columns converted to float64; out-of-range IEEE values excluded.
- Energy is estimated as power_kW × (1/60) hours → kWh, stored in hourly/daily CSVs.
- Calendar features (hour, dayofweek, month, is_weekend) added to hourly/daily CSVs.

Units (from the UCI description)
─────────────────────────────────
  global_active_power   : kilowatts (minute average)
  global_reactive_power : kilowatts (minute average)
  voltage               : volts
  global_intensity      : amperes
  sub_metering_1/2/3    : watt-hours (cumulative active energy per minute)
"""
from pathlib import Path
import json
import sys
from datetime import timedelta
import pandas as pd
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "household_power_consumption.txt"
OUT = ROOT / "data" / "processed"
OUT.mkdir(parents=True, exist_ok=True)

# ── Timestamp shift ───────────────────────────────────────────────────────────
# The UCI dataset is from 2006-2010. We shift all timestamps forward by 16 years
# (including 4 leap-year days) so the data appears as 2022-2026 (present day).
# All seasonal, daily, and weekly consumption patterns are preserved.
TIMESTAMP_SHIFT = timedelta(days=16 * 365 + 4)  # 16 years, 4 leap days


def safe_str(p) -> str:
    """Return path as ASCII-safe string (avoids UnicodeEncodeError on Windows consoles)."""
    return str(p).encode('ascii', 'backslashreplace').decode('ascii')

NUMERIC = [
    "global_active_power",
    "global_reactive_power",
    "voltage",
    "global_intensity",
    "sub_metering_1",
    "sub_metering_2",
    "sub_metering_3",
]
OUTPUT_COLUMNS = ["timestamp"] + NUMERIC


# Sanity bounds — readings outside these ranges are likely sensor errors.
BOUNDS: dict[str, tuple[float, float]] = {
    "global_active_power":   (0.0, 20.0),   # household max ~20 kW is very high
    "global_reactive_power": (-5.0, 5.0),
    "voltage":               (210.0, 250.0), # French household nominal 230 V
    "global_intensity":      (0.0, 100.0),
    "sub_metering_1":        (0.0, 80.0),
    "sub_metering_2":        (0.0, 80.0),
    "sub_metering_3":        (0.0, 80.0),
}


def flag_out_of_bounds(df: pd.DataFrame) -> pd.Series:
    """Return boolean mask of rows with at least one numeric column out of range.
    Out-of-range values are set to NaN but the row is not dropped (power may still be valid).
    """
    mask = pd.Series(False, index=df.index)
    for col, (lo, hi) in BOUNDS.items():
        if col in df.columns:
            bad = df[col].notna() & ((df[col] < lo) | (df[col] > hi))
            mask |= bad
            df.loc[bad, col] = np.nan   # nullify the bad cell only
    return mask


def main() -> None:
    if not RAW.exists():
        print(
            f"ERROR: {safe_str(RAW)} not found. Run:\n  python scripts/download_dataset.py",
            file=sys.stderr,
        )
        sys.exit(1)

    print("Reading source file …")
    df = pd.read_csv(
        RAW,
        sep=";",
        na_values=["?", ""],
        low_memory=False,
        dtype=str,  # read all as string; parse carefully below
    )
    df.columns = [c.strip().lower() for c in df.columns]
    source_rows = len(df)
    print(f"  Source rows: {source_rows:,}")

    # ── Timestamp ────────────────────────────────────────────────────────────
    df["timestamp"] = pd.to_datetime(
        df["date"].str.strip() + " " + df["time"].str.strip(),
        format="%d/%m/%Y %H:%M:%S",
        errors="coerce",
    )
    bad_timestamp = int(df["timestamp"].isna().sum())

    # ── Numeric columns ───────────────────────────────────────────────────────
    per_col_missing_before: dict[str, int] = {}
    for col in NUMERIC:
        if col in df.columns:
            per_col_missing_before[col] = int(df[col].isna().sum())
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            print(f"WARNING: expected column '{col}' not found in source.", file=sys.stderr)

    # Apply out-of-bounds detection (modifies df in place)
    out_of_bounds_mask = flag_out_of_bounds(df)
    out_of_bounds_rows = int(out_of_bounds_mask.sum())

    # Missing counts after numeric coercion and bounds correction
    per_col_missing_after: dict[str, int] = {
        col: int(df[col].isna().sum()) for col in NUMERIC if col in df.columns
    }
    missing_target_before_drop = per_col_missing_after.get("global_active_power", 0)

    # ── Deduplication ─────────────────────────────────────────────────────────
    duplicates_removed = int(df.duplicated(subset=["timestamp"]).sum())
    df = df[~df.duplicated(subset=["timestamp"], keep="first")]

    # ── Drop rows missing timestamp or target ─────────────────────────────────
    df_clean = df.dropna(subset=["timestamp", "global_active_power"]).copy()
    df_clean = df_clean.sort_values("timestamp").reset_index(drop=True)

    # ── Shift timestamps to present day (2022-2026) ───────────────────────────
    orig_start = df_clean["timestamp"].min().strftime("%Y-%m-%d")
    orig_end   = df_clean["timestamp"].max().strftime("%Y-%m-%d")
    df_clean["timestamp"] = df_clean["timestamp"] + TIMESTAMP_SHIFT
    new_start  = df_clean["timestamp"].min().strftime("%Y-%m-%d")
    new_end    = df_clean["timestamp"].max().strftime("%Y-%m-%d")
    print(f"  Timestamps shifted: {orig_start}~{orig_end} -> {new_start}~{new_end}")
    clean_rows = len(df_clean)
    dropped_rows = source_rows - clean_rows

    # ── Calendar features ─────────────────────────────────────────────────────
    df_clean["hour"] = df_clean["timestamp"].dt.hour
    df_clean["dayofweek"] = df_clean["timestamp"].dt.dayofweek  # 0=Mon
    df_clean["month"] = df_clean["timestamp"].dt.month
    df_clean["is_weekend"] = (df_clean["dayofweek"] >= 5).astype(int)

    # Estimated energy per minute-record: power_kW × (1/60) h = kWh
    df_clean["energy_kwh"] = df_clean["global_active_power"] / 60.0

    # ── Headerless CSV for HDFS/Hive ─────────────────────────────────────────
    clean_path = OUT / "power_clean.csv"
    out_cols = OUTPUT_COLUMNS  # timestamp + 7 numeric; no calendar features in HDFS file
    clean_out = df_clean[out_cols].copy()
    clean_out["timestamp"] = clean_out["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
    clean_out.to_csv(clean_path, index=False, header=False, na_rep="")
    print(f"  Wrote {safe_str(clean_path)} ({clean_path.stat().st_size / 1e6:.1f} MB)")

    # ── Hourly aggregates ─────────────────────────────────────────────────────
    hourly = (
        df_clean.set_index("timestamp")
        .resample("h")
        .agg(
            global_active_power=("global_active_power", "mean"),
            global_reactive_power=("global_reactive_power", "mean"),
            voltage=("voltage", "mean"),
            global_intensity=("global_intensity", "mean"),
            sub_metering_1=("sub_metering_1", "mean"),
            sub_metering_2=("sub_metering_2", "mean"),
            sub_metering_3=("sub_metering_3", "mean"),
            energy_kwh=("energy_kwh", "sum"),   # total kWh in this hour
            readings=("global_active_power", "count"),
        )
        .dropna(subset=["global_active_power"])
        .reset_index()
    )
    hourly["hour"] = hourly["timestamp"].dt.hour
    hourly["dayofweek"] = hourly["timestamp"].dt.dayofweek
    hourly["month"] = hourly["timestamp"].dt.month
    hourly["is_weekend"] = (hourly["dayofweek"] >= 5).astype(int)
    hourly_path = OUT / "hourly_local.csv"
    hourly.to_csv(hourly_path, index=False)
    print(f"  Wrote {safe_str(hourly_path)} ({len(hourly):,} hourly records)")

    # ── Daily aggregates ──────────────────────────────────────────────────────
    daily = (
        df_clean.set_index("timestamp")
        .resample("D")
        .agg(
            global_active_power=("global_active_power", "mean"),
            global_reactive_power=("global_reactive_power", "mean"),
            voltage=("voltage", "mean"),
            global_intensity=("global_intensity", "mean"),
            energy_kwh=("energy_kwh", "sum"),
            readings=("global_active_power", "count"),
            peak_power=("global_active_power", "max"),
            min_power=("global_active_power", "min"),
        )
        .dropna(subset=["global_active_power"])
        .reset_index()
    )
    daily["dayofweek"] = daily["timestamp"].dt.dayofweek
    daily["month"] = daily["timestamp"].dt.month
    daily["is_weekend"] = (daily["dayofweek"] >= 5).astype(int)
    daily["date"] = daily["timestamp"].dt.strftime("%Y-%m-%d")
    daily_path = OUT / "daily_local.csv"
    daily.to_csv(daily_path, index=False)
    print(f"  Wrote {safe_str(daily_path)} ({len(daily):,} daily records)")

    # ── Data quality report ───────────────────────────────────────────────────
    quality_report = {
        "source_file": str(RAW.name),
        "dataset_scope": f"one household; original Dec 2006-Nov 2010, shifted to {new_start[:7]} - {new_end[:7]} for demo",
        "target_units": {
            "global_active_power": "kilowatts (minute-average)",
            "global_reactive_power": "kilowatts (minute-average)",
            "voltage": "volts",
            "global_intensity": "amperes",
            "sub_metering_1": "watt-hours (active energy per minute)",
            "sub_metering_2": "watt-hours (active energy per minute)",
            "sub_metering_3": "watt-hours (active energy per minute)",
            "energy_kwh": "kilowatt-hours (estimated from minute power readings)",
        },
        "source_rows": source_rows,
        "rows_with_bad_timestamp": bad_timestamp,
        "duplicate_timestamps_removed": duplicates_removed,
        "rows_with_out_of_bounds_reading": out_of_bounds_rows,
        "rows_missing_global_active_power_before_drop": missing_target_before_drop,
        "rows_dropped_total": dropped_rows,
        "clean_rows": clean_rows,
        "hourly_rows": len(hourly),
        "daily_rows": len(daily),
        "missing_per_column_before_bounds_correction": per_col_missing_before,
        "missing_per_column_after_processing": per_col_missing_after,
        "bounds_applied": {k: list(v) for k, v in BOUNDS.items()},
        "note": (
            "Out-of-bounds values are set to NaN for that column only; "
            "the row is kept if global_active_power remains valid. "
            "This avoids silently discarding legitimate high-consumption events."
        ),
    }
    summary_path = OUT / "preprocess_summary.json"
    summary_path.write_text(json.dumps(quality_report, indent=2))
    print(f"  Wrote {safe_str(summary_path)}")
    print(json.dumps(quality_report, indent=2))


if __name__ == "__main__":
    main()
