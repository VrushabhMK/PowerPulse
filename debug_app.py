"""Simulate app.py execution to find runtime errors."""
import sys, traceback
sys.path.insert(0, 'scripts')

from pathlib import Path
import pandas as pd

ROOT = Path('.')
PROC = ROOT / 'data' / 'processed'

print("Testing every loader function in app.py...\n")

errors = []

def test(name, fn):
    try:
        result = fn()
        print(f"  OK  {name}")
        return result
    except Exception as e:
        print(f"  ERR {name}: {e}")
        traceback.print_exc()
        errors.append((name, str(e)))
        return None

import json

test("load hourly_local.csv", lambda: pd.read_csv(PROC/"hourly_local.csv", parse_dates=["timestamp"]))
test("load daily_local.csv",  lambda: pd.read_csv(PROC/"daily_local.csv",  parse_dates=["timestamp"]))
test("load hourly_anomalies.csv", lambda: pd.read_csv(PROC/"hourly_anomalies.csv", parse_dates=["timestamp"]))
test("load forecast_predictions.csv", lambda: pd.read_csv(PROC/"forecast_predictions.csv", parse_dates=["timestamp"]))
test("load future_forecast.csv", lambda: pd.read_csv(PROC/"future_forecast.csv", parse_dates=["timestamp"]))
test("load model_metrics.json", lambda: json.loads((PROC/"model_metrics.json").read_text()))
test("load preprocess_summary.json", lambda: json.loads((PROC/"preprocess_summary.json").read_text()))
test("load multi_household.csv", lambda: pd.read_csv(PROC/"multi_household.csv", parse_dates=["timestamp"]))

print("\n--- mongodb_integration ---")
try:
    import mongodb_integration as mdb
    n = mdb.count_documents()
    print(f"  OK  count_documents = {n}")
    test("fetch_all(5)", lambda: mdb.fetch_all(5))
    test("aggregate_by('hour')", lambda: mdb.aggregate_by('hour'))
except Exception as e:
    print(f"  ERR: {e}")
    traceback.print_exc()

print("\n--- docker status ---")
try:
    import subprocess
    r = subprocess.run(["docker","ps"], capture_output=True, text=True, timeout=5)
    print(f"  docker ps exit={r.returncode}")
except Exception as e:
    print(f"  docker error: {e}")

if errors:
    print(f"\n{'='*50}")
    print(f"FOUND {len(errors)} ERROR(S):")
    for name, err in errors:
        print(f"  - {name}: {err}")
else:
    print("\nAll checks passed - error is in Streamlit rendering")
