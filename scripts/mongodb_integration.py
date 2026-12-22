"""
MongoDB Integration for PowerPulse — Full Query Engine
=======================================================
Backend: TinyDB (pure-Python, no Docker needed) — same document/collection model as MongoDB.
Stores ALL 34,168 hourly records from the UCI dataset as JSON documents.

Switch to real MongoDB:  BACKEND = "mongo"  (one line change)
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

# ── Config ────────────────────────────────────────────────────────────────────
BACKEND   = "tinydb"                        # "tinydb" or "mongo"
MONGO_URI = "mongodb://localhost:27017/"
DB_NAME   = "powerpulse"

ROOT    = Path(__file__).resolve().parents[1]
PROC    = ROOT / "data" / "processed"
DB_PATH = PROC / "powerpulse_db.json"

COLLECTION_NAME = "hourly_readings"

# Column metadata shown in the UI
SCHEMA = {
    "timestamp":             "datetime  — hourly timestamp (2022-12-16 … 2026-11-26)",
    "global_active_power":   "float     — avg active power that hour (kW)",
    "global_reactive_power": "float     — avg reactive power (kW)",
    "voltage":               "float     — avg voltage (V, ~230 V nominal)",
    "global_intensity":      "float     — avg current (A)",
    "sub_metering_1":        "float     — kitchen sub-meter (Wh)",
    "sub_metering_2":        "float     — laundry sub-meter (Wh)",
    "sub_metering_3":        "float     — water-heater/AC sub-meter (Wh)",
    "energy_kwh":            "float     — total energy consumed that hour (kWh)",
    "readings":              "int       — number of 1-min samples in this hour",
    "hour":                  "int       — hour of day (0–23)",
    "dayofweek":             "int       — 0=Mon … 6=Sun",
    "month":                 "int       — 1–12",
    "is_weekend":            "int       — 1 if Sat/Sun, else 0",
}


# ── Helpers ────────────────────────────────────────────────────────────────────
def _safe(p: Path) -> str:
    return str(p).encode("ascii", "backslashreplace").decode("ascii")


def _get_col():
    """Return the TinyDB/pymongo collection handle."""
    if BACKEND == "tinydb":
        from tinydb import TinyDB
        db = TinyDB(DB_PATH)
        return db.table(COLLECTION_NAME)
    else:
        import pymongo
        client = pymongo.MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
        return client[DB_NAME][COLLECTION_NAME]


# ── 1. LOAD — insert ALL hourly records into DB ───────────────────────────────
def load_all_data(force: bool = False) -> int:
    """
    Load all 34,168 hourly records into the document store.
    Skips if already loaded (unless force=True).
    """
    col = _get_col()

    if BACKEND == "tinydb":
        existing = len(col.all())
    else:
        existing = col.count_documents({})

    if existing > 0 and not force:
        return existing

    hourly_path = PROC / "hourly_local.csv"
    if not hourly_path.exists():
        raise FileNotFoundError(f"Run preprocess.py first. {_safe(hourly_path)} not found.")

    df = pd.read_csv(hourly_path, parse_dates=["timestamp"])
    # Convert timestamps to ISO strings for JSON storage
    df["timestamp"] = df["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%S")
    records = json.loads(df.to_json(orient="records"))

    if BACKEND == "tinydb":
        col.truncate()
        col.insert_multiple(records)
    else:
        col.delete_many({})
        col.insert_many(records)

    return len(records)


# ── 2. COUNT ──────────────────────────────────────────────────────────────────
def count_documents() -> int:
    col = _get_col()
    if BACKEND == "tinydb":
        return len(col.all())
    return col.count_documents({})


# ── 3. FETCH — return first N docs ───────────────────────────────────────────
def fetch_all(limit: int = 20) -> list[dict]:
    col = _get_col()
    if BACKEND == "tinydb":
        return col.all()[:limit]
    return list(col.find({}, {"_id": 0}).limit(limit))


# ── 4. CUSTOM QUERY — parse a simple filter dict from the UI ─────────────────
def run_custom_query(
    field: str,
    operator: str,
    value: float | int | str,
    limit: int = 50,
    sort_by: str = "global_active_power",
    sort_dir: str = "desc",
) -> list[dict]:
    """
    Execute a filter query on the collection.

    operator: "==" | "!=" | ">" | ">=" | "<" | "<=" | "contains"
    """
    col = _get_col()

    if BACKEND == "tinydb":
        from tinydb import Query
        Q = Query()
        fld = getattr(Q, field)
        ops = {
            "==":       lambda: col.search(fld == value),
            "!=":       lambda: col.search(fld != value),
            ">":        lambda: col.search(fld > value),
            ">=":       lambda: col.search(fld >= value),
            "<":        lambda: col.search(fld < value),
            "<=":       lambda: col.search(fld <= value),
            "contains": lambda: col.search(fld.test(lambda v: str(value).lower() in str(v).lower())),
        }
        results = ops.get(operator, ops["=="])()
        # Sort
        reverse = sort_dir == "desc"
        try:
            results = sorted(results, key=lambda d: d.get(sort_by, 0), reverse=reverse)
        except TypeError:
            pass
        return results[:limit]
    else:
        mongo_ops = {
            "==": {"$eq": value}, "!=": {"$ne": value},
            ">":  {"$gt": value}, ">=": {"$gte": value},
            "<":  {"$lt": value}, "<=": {"$lte": value},
        }
        filt = {field: mongo_ops.get(operator, {"$eq": value})}
        sort_val = -1 if sort_dir == "desc" else 1
        return list(col.find(filt, {"_id": 0}).sort(sort_by, sort_val).limit(limit))


# ── 5. AGGREGATE — group by any field ────────────────────────────────────────
def aggregate_by(group_field: str = "hour") -> pd.DataFrame:
    """Group documents by field and compute avg/max/count of global_active_power."""
    col = _get_col()
    if BACKEND == "tinydb":
        docs = col.all()
        if not docs:
            return pd.DataFrame()
        df = pd.DataFrame(docs)
        if group_field not in df.columns:
            return pd.DataFrame()
        return (
            df.groupby(group_field)["global_active_power"]
            .agg(avg_kw="mean", peak_kw="max", records="count")
            .reset_index()
            .round(4)
        )
    else:
        pipeline = [
            {"$group": {
                "_id":     f"${group_field}",
                "avg_kw":  {"$avg": "$global_active_power"},
                "peak_kw": {"$max": "$global_active_power"},
                "records": {"$sum": 1},
            }},
            {"$sort": {"_id": 1}},
        ]
        rows = list(col.aggregate(pipeline))
        return pd.DataFrame(rows).rename(columns={"_id": group_field}).round(4)


# ── 6. UPDATE ─────────────────────────────────────────────────────────────────
def update_record(filter_field: str, filter_value: Any, set_field: str, set_value: Any) -> int:
    col = _get_col()
    if BACKEND == "tinydb":
        from tinydb import Query
        Q = Query()
        fld = getattr(Q, filter_field)
        updated = col.update({set_field: set_value}, fld == filter_value)
        return len(updated)
    else:
        result = col.update_many(
            {filter_field: filter_value},
            {"$set": {set_field: set_value, "updated_at": datetime.utcnow().isoformat()}},
        )
        return result.modified_count


# ── 7. DELETE ─────────────────────────────────────────────────────────────────
def delete_query(field: str, operator: str, value: float | int) -> int:
    col = _get_col()
    if BACKEND == "tinydb":
        from tinydb import Query
        Q = Query()
        fld = getattr(Q, field)
        ops = {
            "<":  col.search(fld < value),
            ">":  col.search(fld > value),
            "==": col.search(fld == value),
        }
        to_delete = ops.get(operator, [])
        ids = [r.doc_id for r in to_delete]
        col.remove(doc_ids=ids)
        return len(ids)
    else:
        mongo_ops = {"<": "$lt", ">": "$gt", "==": "$eq"}
        result = col.delete_many({field: {mongo_ops.get(operator, "$eq"): value}})
        return result.deleted_count


# ── 8. EXPORT — save a sample to CSV for download ────────────────────────────
def export_sample_csv(n: int = 1000) -> Path:
    """Export first n documents as a CSV file for download."""
    col = _get_col()
    if BACKEND == "tinydb":
        docs = col.all()[:n]
    else:
        docs = list(col.find({}, {"_id": 0}).limit(n))
    out = PROC / "sample_dataset_1000.csv"
    pd.DataFrame(docs).to_csv(out, index=False)
    return out


# ── CLI demo ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print(f"\nPowerPulse MongoDB Integration  (backend={BACKEND})")
    print("-" * 55)

    n = load_all_data(force=True)
    print(f"Loaded {n:,} documents into '{DB_NAME}.{COLLECTION_NAME}'")
    print(f"Total documents: {count_documents():,}")

    print("\n[FETCH] First 3 documents:")
    for doc in fetch_all(3):
        print(f"  {doc.get('timestamp','')}  power={doc.get('global_active_power',0):.3f} kW  hour={doc.get('hour',0):02d}")

    print("\n[QUERY] global_active_power > 4.0 kW (top 5):")
    for doc in run_custom_query("global_active_power", ">", 4.0, limit=5):
        print(f"  {doc.get('timestamp','')}  {doc.get('global_active_power',0):.3f} kW")

    print("\n[AGGREGATE] by hour:")
    agg = aggregate_by("hour")
    print(agg.to_string(index=False))

    out = export_sample_csv(1000)
    print(f"\n[EXPORT] Sample CSV: {_safe(out)}")
