"""Generate synthetic multi-household dataset from the UCI single-household data.

Takes the real cleaned data and creates N synthetic households by applying
realistic per-household variation (usage multipliers, noise, random outages).

Output: data/processed/multi_household.csv
        data/processed/multi_household_summary.json

Usage:
    python scripts/generate_multi_household.py [--households 50]
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"


def safe_str(p) -> str:
    return str(p).encode("ascii", "backslashreplace").decode("ascii")


# Realistic household archetypes (multiplier ranges for daily usage)
ARCHETYPES = {
    "low_usage":     {"multiplier": (0.4, 0.7),  "weight": 0.20},  # singles, efficiency apts
    "average":       {"multiplier": (0.8, 1.2),  "weight": 0.40},  # average family
    "high_usage":    {"multiplier": (1.3, 1.8),  "weight": 0.25},  # large family
    "very_high":     {"multiplier": (1.9, 2.8),  "weight": 0.10},  # commercial / EV charger
    "erratic":       {"multiplier": (0.5, 2.5),  "weight": 0.05},  # irregular schedule
}


def pick_archetype(rng: np.random.Generator) -> str:
    names   = list(ARCHETYPES.keys())
    weights = [ARCHETYPES[a]["weight"] for a in names]
    return rng.choice(names, p=weights)


def generate_household(
    base: pd.DataFrame,
    household_id: int,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Return a modified copy of base with realistic per-household variation."""
    archetype = pick_archetype(rng)
    lo, hi    = ARCHETYPES[archetype]["multiplier"]
    multiplier = rng.uniform(lo, hi)

    df = base.copy()
    df["household_id"] = f"H{household_id:04d}"
    df["archetype"]    = archetype

    numeric_cols = [
        "global_active_power", "global_reactive_power",
        "global_intensity", "sub_metering_1", "sub_metering_2", "sub_metering_3",
    ]

    # Apply multiplier + Gaussian noise (~5% std)
    for col in numeric_cols:
        noise = rng.normal(1.0, 0.05, size=len(df))
        df[col] = (df[col] * multiplier * noise).clip(lower=0)

    # Voltage stays close to nominal (independent of usage level)
    df["voltage"] = (df["voltage"] + rng.normal(0, 1.5, size=len(df))).clip(210, 250)

    # Recalculate energy
    df["energy_kwh"] = df["global_active_power"] / 60.0

    # Simulate occasional outages / missing data (1-3% of hours)
    outage_frac = rng.uniform(0.01, 0.03)
    outage_mask = rng.random(size=len(df)) < outage_frac
    df.loc[outage_mask, numeric_cols + ["energy_kwh"]] = np.nan

    return df


def main(n_households: int = 50) -> None:
    hourly_path = PROC / "hourly_local.csv"
    if not hourly_path.exists():
        print(f"ERROR: {safe_str(hourly_path)} not found. Run preprocess.py first.")
        return

    print(f"Loading base hourly data from {safe_str(hourly_path)} ...")
    base = pd.read_csv(hourly_path, parse_dates=["timestamp"])
    base_rows = len(base)
    print(f"  Base records: {base_rows:,} hourly rows")

    rng = np.random.default_rng(seed=42)
    all_frames = []

    print(f"Generating {n_households} synthetic households ...")
    for hid in range(1, n_households + 1):
        hdf = generate_household(base, hid, rng)
        all_frames.append(hdf)
        if hid % 10 == 0:
            print(f"  ... {hid}/{n_households} done")

    print("Concatenating all households ...")
    multi = pd.concat(all_frames, ignore_index=True)
    multi = multi.sort_values(["timestamp", "household_id"]).reset_index(drop=True)

    out_path = PROC / "multi_household.csv"
    print(f"Writing {safe_str(out_path)} ({len(multi):,} rows) ...")
    multi.to_csv(out_path, index=False)
    size_mb = out_path.stat().st_size / 1e6

    # Summary
    summary = {
        "households":       n_households,
        "base_hourly_rows": base_rows,
        "total_rows":       len(multi),
        "size_mb":          round(size_mb, 1),
        "timestamp_range":  {
            "start": str(multi["timestamp"].min()),
            "end":   str(multi["timestamp"].max()),
        },
        "archetype_distribution": multi.groupby("archetype")["household_id"]
            .nunique().to_dict(),
        "avg_power_by_archetype_kw": multi.groupby("archetype")["global_active_power"]
            .mean().round(4).to_dict(),
    }
    summary_path = PROC / "multi_household_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2))

    print(f"\nDone!")
    print(f"  File      : {safe_str(out_path)}")
    print(f"  Size      : {size_mb:.1f} MB")
    print(f"  Rows      : {len(multi):,}")
    print(f"  Households: {n_households}")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--households", type=int, default=50,
                        help="Number of synthetic households to generate (default: 50)")
    args = parser.parse_args()
    main(n_households=args.households)
