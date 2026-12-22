import sys
sys.path.insert(0, 'scripts')
from pathlib import Path
import traceback

ROOT = Path('.')
PROC = ROOT / 'data' / 'processed'

print('=== Checking data files ===')
files = ['hourly_local.csv','daily_local.csv','hourly_anomalies.csv',
         'forecast_predictions.csv','future_forecast.csv',
         'model_metrics.json','multi_household.csv']
for f in files:
    p = PROC / f
    status = 'OK' if p.exists() else 'MISSING'
    print(f'  {f}: {status}')

print('\n=== Testing mongodb_integration ===')
try:
    import mongodb_integration as mdb
    n = mdb.count_documents()
    print(f'  OK — {n} documents')
except Exception as e:
    print(f'  ERROR: {e}')
    traceback.print_exc()

print('\n=== Testing app.py imports ===')
try:
    import json, subprocess
    from datetime import datetime, timedelta
    import pandas as pd
    import plotly.express as px
    import plotly.graph_objects as go
    import streamlit as st
    print('  All imports OK')
except Exception as e:
    print(f'  Import ERROR: {e}')

print('\nAll checks done.')
