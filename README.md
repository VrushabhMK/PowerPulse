# PowerPulse — Big Data Analytics for Household Electricity Consumption

PowerPulse is an end-to-end Big Data analytics pipeline that processes historical household electricity readings using **HDFS + Hadoop MapReduce + Hive + Python ML + Streamlit**.

> **Dataset scope:** UCI Individual Household Electric Power Consumption dataset — one household in Sceaux, France, December 2006 – November 2010. All analyses are temporal patterns for a single meter; no multi-household or regional comparisons are made.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Architecture & Data Flow](#2-architecture--data-flow)
3. [Dataset](#3-dataset)
4. [Prerequisites & Installation](#4-prerequisites--installation)
5. [Dataset Preprocessing](#5-dataset-preprocessing)
6. [Docker Startup & Shutdown](#6-docker-startup--shutdown)
7. [HDFS Upload & MapReduce](#7-hdfs-upload--mapreduce)
8. [Hive Setup & Queries](#8-hive-setup--queries)
9. [Anomaly Detection](#9-anomaly-detection)
10. [Consumption Forecasting](#10-consumption-forecasting)
11. [Dashboard](#11-dashboard)
12. [Testing](#12-testing)
13. [Troubleshooting](#13-troubleshooting)
14. [Known Limitations](#14-known-limitations)

---

## 1. Project Overview

**Objectives:**

1. Ingest and clean ~2 million minute-level electricity readings.
2. Store the cleaned dataset in HDFS.
3. Aggregate readings by hour using a real Hadoop Streaming MapReduce job.
4. Query the data via Apache Hive SQL.
5. Detect statistically unusual hourly readings using IQR rolling analysis.
6. Forecast next-hour active power using a Random Forest model vs. a naive baseline.
7. Present all insights through a multi-tab Streamlit dashboard driven by actual data.

---

## 2. Architecture & Data Flow

```
UCI dataset (ZIP, ~20 MB)
        │
        ▼
scripts/download_dataset.py
        │  household_power_consumption.txt  (132 MB, semicolon-delimited)
        ▼
scripts/preprocess.py
        │  data/processed/power_clean.csv   (headerless, for HDFS/Hive)
        │  data/processed/hourly_local.csv  (with header, for local ML)
        │  data/processed/daily_local.csv   (with header, for local ML)
        │  data/processed/preprocess_summary.json
        ▼
scripts/run_hadoop.sh   ──►  HDFS /powerpulse/cleaned/power_clean.csv
        │                          │
        │                          ▼
        │                 Hadoop Streaming MapReduce
        │                 (mapper.sh + reducer.sh)
        │                          │
        │                          ▼
        │                 HDFS /powerpulse/hourly_mr/part-00000
        │                 (hour│count│avg_kw│min_kw│max_kw│energy_kwh)
        ▼
Hive (01_create_tables.hql + 02_analysis_queries.hql)
        │  EXTERNAL TABLE power_readings → /powerpulse/cleaned
        │  EXTERNAL TABLE hourly_mr_results → /powerpulse/hourly_mr
        │  VIEWs: daily_summary, anomaly_candidates
        ▼
scripts/analyze.py
        │  data/processed/hourly_anomalies.csv
        │  data/processed/forecast_predictions.csv
        │  data/processed/future_forecast.csv
        │  data/processed/model_metrics.json
        ▼
app.py (Streamlit dashboard — reads all processed files)
```

---

## 3. Dataset

| Property | Value |
|---|---|
| Name | UCI Individual Household Electric Power Consumption |
| URL | https://archive.ics.uci.edu/dataset/235/individual+household+electric+power+consumption |
| Period | December 2006 – November 2010 |
| Rows | ~2,075,259 one-minute readings |
| Missing values | Encoded as `?` |
| Separator | Semicolon (`;`) |

**Columns:**

| Column | Unit | Description |
|---|---|---|
| `global_active_power` | kW | Household global minute-averaged active power |
| `global_reactive_power` | kW | Household global minute-averaged reactive power |
| `voltage` | V | Minute-averaged voltage |
| `global_intensity` | A | Household global minute-averaged current intensity |
| `sub_metering_1` | Wh | Active energy: kitchen |
| `sub_metering_2` | Wh | Active energy: laundry room |
| `sub_metering_3` | Wh | Active energy: electric water-heater and air-conditioner |

**Derived column:**

| Column | Unit | Calculation |
|---|---|---|
| `energy_kwh` | kWh | `global_active_power / 60` per minute record |

---

## 4. Prerequisites & Installation

**System requirements (Windows):**
- Docker Desktop with WSL 2 backend enabled.
- Python 3.10+ (tested with 3.14).
- At least 8 GB RAM; 12–16 GB recommended.

**Python environment:**

```bash
# Create virtual environment (optional but recommended)
python -m venv .venv
.venv\Scripts\activate        # Windows PowerShell
# or
source .venv/bin/activate     # WSL / Git Bash

pip install --upgrade pip
pip install -r requirements.txt
```

---

## 5. Dataset Preprocessing

```bash
# Step 1: Download dataset (~20 MB ZIP, expands to ~133 MB)
python scripts/download_dataset.py

# Step 2: Clean and aggregate
python scripts/preprocess.py
```

**Quality rules applied:**
- `?` and blank cells → `NaN`.
- Rows missing `global_active_power` or unparseable timestamp → dropped.
- Duplicate timestamps → keep first occurrence.
- Out-of-range sensor readings → cell set to NaN (row kept if power is valid).
- Records sorted chronologically.
- Calendar features added (hour, dayofweek, month, is_weekend).
- Energy estimated: `power_kW × (1/60)` → `kWh`.

**Expected output files:**

| File | Description |
|---|---|
| `data/processed/power_clean.csv` | ~1.9 M rows, headerless, for HDFS |
| `data/processed/hourly_local.csv` | ~35,000 rows, hourly aggregates |
| `data/processed/daily_local.csv` | ~1,440 rows, daily aggregates |
| `data/processed/preprocess_summary.json` | Data quality statistics |

---

## 6. Docker Startup & Shutdown

```bash
# Start all services (first run downloads images, ~2–5 min)
docker compose up -d

# Check container status
docker compose ps

# View logs if a container fails
docker compose logs --tail=100 namenode
docker compose logs --tail=100 hive

# Stop without removing data
docker compose stop

# Full shutdown (preserves volumes)
docker compose down

# Full reset — DELETES all HDFS data and volumes (dev only)
docker compose down -v
```

**Web UIs (once running):**

| Service | URL |
|---|---|
| HDFS NameNode | http://localhost:9870 |
| YARN ResourceManager | http://localhost:8088 |
| DataNode | http://localhost:9864 |
| Hive Web UI | http://localhost:10002 |

---

## 7. HDFS Upload & MapReduce

```bash
# Run the full Hadoop workflow (upload + MapReduce)
bash scripts/run_hadoop.sh
```

This script:
1. Waits for HDFS to be ready (polls up to 150 s).
2. Creates `/powerpulse/cleaned` and `/user/hive/warehouse` HDFS directories.
3. Uploads `data/processed/power_clean.csv` to HDFS.
4. Locates the Hadoop Streaming JAR automatically.
5. Removes only `/powerpulse/hourly_mr` before rerunning (safe rerun).
6. Runs Hadoop Streaming with `hadoop/mapper.sh` and `hadoop/reducer.sh`.
7. Prints a sample of the output.

**Verify HDFS manually:**

```bash
# List HDFS contents
docker compose exec namenode hdfs dfs -ls /powerpulse/

# Sample MapReduce output (tab-delimited)
# Format: hour  count  avg_kw  min_kw  max_kw  energy_kwh
docker compose exec namenode hdfs dfs -cat /powerpulse/hourly_mr/part-00000 | head -n 5

# Check Streaming JAR location
docker compose exec namenode bash -lc \
  'find "$HADOOP_HOME" -name "hadoop-streaming*.jar" 2>/dev/null'
```

---

## 8. Hive Setup & Queries

Ensure HDFS is ready and `/powerpulse/cleaned` is populated before running Hive.

```bash
# Set HDFS permissions (required for Hive to read data)
docker compose exec namenode hdfs dfs -chmod -R 777 /powerpulse /user/hive/warehouse

# Create tables
docker compose exec hive beeline \
  -u 'jdbc:hive2://localhost:10000/default' \
  -f /workspace/hive/01_create_tables.hql

# Run analysis queries
docker compose exec hive beeline \
  -u 'jdbc:hive2://localhost:10000/default' \
  -f /workspace/hive/02_analysis_queries.hql
```

**Interactive Hive shell:**

```bash
docker compose exec hive beeline -u 'jdbc:hive2://localhost:10000/default'
```

**Available objects (after DDL):**

| Object | Type | Description |
|---|---|---|
| `powerpulse.power_readings` | EXTERNAL TABLE | Minute-level cleaned readings |
| `powerpulse.hourly_mr_results` | EXTERNAL TABLE | MapReduce hourly output |
| `powerpulse.daily_summary` | VIEW | Daily aggregates from power_readings |
| `powerpulse.anomaly_candidates` | VIEW | Threshold-flagged readings |

**Sample queries:**

```sql
USE powerpulse;

-- Sanity check
SELECT COUNT(*) FROM power_readings;

-- Peak hours
SELECT CAST(SUBSTR(reading_timestamp,12,2) AS INT) AS hour,
       AVG(global_active_power) AS avg_kw
FROM power_readings
GROUP BY SUBSTR(reading_timestamp,12,2)
ORDER BY avg_kw DESC LIMIT 5;

-- MapReduce output
SELECT * FROM hourly_mr_results ORDER BY hour_key LIMIT 10;
```

> **Note:** Do not substitute Pandas queries for Hive. Verify with `SHOW TABLES;` and a `SELECT COUNT(*)` before reporting Hive as operational.

---

## 9. Anomaly Detection

```bash
python scripts/analyze.py
```

**Method:** Rolling IQR (24-hour window)
- Q1/Q3 computed from the preceding 24 hours (shift(1) to prevent leakage).
- Anomaly fence: `Q1 − 3×IQR` / `Q3 + 3×IQR`.
- Severity: MODERATE (2–5×IQR), HIGH (5–8×IQR), CRITICAL (>8×IQR).
- Secondary: rolling Z-score stored alongside IQR results.
- Comparison: Isolation Forest scores (informational only; does not override IQR labels).

**Output:** `data/processed/hourly_anomalies.csv`

| Column | Description |
|---|---|
| `timestamp` | Hour of flagged reading |
| `global_active_power` | Observed power (kW) |
| `rolling_mean_kw` | Preceding 24-hour mean |
| `deviation_iqr_multiples` | Deviation in IQR units |
| `z_score` | Rolling Z-score |
| `severity` | MODERATE / HIGH / CRITICAL |
| `direction` | unusually_high / unusually_low |
| `explanation` | Human-readable description |

> **Important:** A statistical flag means "review this reading." It does not confirm an electrical fault, meter tampering, or theft. Verify with appliance logs and on-site inspection.

---

## 10. Consumption Forecasting

```bash
python scripts/analyze.py
```

**Features:**
- Lag features: 1, 2, 3, 6, 12, 24, 48, 168 hours.
- Rolling mean: 24-hour and 168-hour (from shift(1) — no leakage).
- Calendar: hour-of-day, day-of-week, month, is_weekend.
- Target: next-hour average active power.

**Models:**
1. **Naive baseline:** predicted = current hour's power (lag-1).
2. **Random Forest:** scikit-learn, 100 trees, max_depth=14.

**Split:** Chronological — 70% train / 10% validation / 20% test (no shuffling).

**Output files:**

| File | Contents |
|---|---|
| `data/processed/forecast_predictions.csv` | Actual, RF, and naive predictions for test set |
| `data/processed/future_forecast.csv` | 24-hour ahead forecast from last known timestamp |
| `data/processed/model_metrics.json` | MAE, RMSE, R² for RF and naive on test set |

> Forecasts are educational demonstrations on 2006–2010 historical data. They are not operational grid or energy-billing forecasts.

---

## 11. Dashboard

```bash
streamlit run app.py
```

Open http://localhost:8501.

**Tabs:**

| Tab | Content |
|---|---|
| 📈 Overview | Hourly power timeline, daily and monthly energy bar charts |
| 📊 Consumption Analytics | By-hour and by-weekday charts, weekday vs. weekend comparison, top-20 peak readings |
| ⚠️ Anomaly Monitoring | Severity summary, timeline scatter plot, detailed anomaly table |
| 🤖 Forecasting | RF vs. naive vs. actual chart (horizon selector), 24-h future forecast |
| 🖥️ Data Quality & Status | Quality report, missing-value chart, Docker container status |

Date range filter is available in the sidebar. All charts use real processed data — no hardcoded numbers.

---

## 12. Testing

```bash
# Run all unit tests
python -m pytest tests/ -v

# Run with coverage (requires pytest-cov)
pip install pytest-cov
python -m pytest tests/ --cov=scripts --cov-report=term-missing
```

**Test coverage:**

| Class | Tests |
|---|---|
| `TestDatasetParsing` | Column names, source rows, separator, numeric parsing |
| `TestMissingValues` | `?` → NaN, empty → NaN, clean row count |
| `TestTimestampProcessing` | Correct parse, bad date → NaT, chronological sort |
| `TestDuplicates` | Count duplicates, keep-first strategy |
| `TestAggregation` | energy_kwh calculation, hourly mean, daily energy sum |
| `TestMapperLogic` | Valid emit, empty/negative/non-numeric skipped |
| `TestReducerLogic` | count/avg/min/max/energy_kwh, multiple hours, empty group |
| `TestAnomalyDetection` | Spike flagged, normal not flagged, no future leakage |
| `TestForecastLeakage` | Lag-1 correctness, rolling mean past-only, target=next hour, chronological split |
| `TestForecastMetrics` | MAE=0 for perfect, RMSE calculation, RF vs. naive |
| `TestDataFileHandling` | Missing files, malformed CSV, finite z-scores |

---

## 13. Troubleshooting

### Docker daemon not running
Start Docker Desktop; enable WSL 2 integration; then `docker compose ps`.

### Port already in use
Edit the left port in `compose.yaml`, e.g., `9870:9870` → `9871:9870`.

### NameNode not ready
```bash
docker compose logs --tail=100 namenode
docker compose restart namenode
# Wait for http://localhost:9870 to respond
```

### HDFS `put` fails
```bash
# Verify file was mounted
docker compose exec namenode ls -lh /data/processed/power_clean.csv
# Fix permissions
docker compose exec namenode hdfs dfs -chmod -R 777 /powerpulse
```

### Hadoop Streaming JAR not found
```bash
docker compose exec namenode bash -lc \
  'find "$HADOOP_HOME" -name "hadoop-streaming*.jar" 2>/dev/null'
```
Adjust the JAR path in `scripts/run_hadoop.sh` if needed.

### Hive cannot access HDFS
```bash
docker compose logs --tail=100 hive
# Check HDFS connectivity from Hive container
docker compose exec hive hdfs dfs -ls /
```
Verify `config/hadoop/core-site.xml` has `fs.defaultFS=hdfs://namenode:9000`.

### Memory issues
Reduce RF trees in `scripts/analyze.py` (e.g., `n_estimators=50`). Allocate more RAM to Docker Desktop (Settings → Resources).

### Python Unicode error on Windows
The PowerShell console may not support all Unicode characters. Run in WSL or set:
```powershell
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
```

---

## 14. Known Limitations

- **Single household:** UCI data is from one household; no multi-meter or regional comparisons are valid.
- **Historical data (2006–2010):** Patterns may not reflect current appliance usage or energy prices.
- **Outlier interpretation:** High readings can be legitimate appliance events (e.g., oven + dishwasher running simultaneously). Statistical flags require domain-expert review.
- **Docker cluster:** A single-node Docker cluster demonstrates HDFS and MapReduce APIs but does not establish production-scale throughput or fault tolerance.
- **Forecast quality:** Random Forest on lag features is an educational baseline. Temporal models (LSTM, Prophet) may perform better but require additional dependencies.
- **Hive startup time:** Apache Hive 4.0.0 can take 2–3 minutes to initialize its embedded metastore on first run.

---

## Official References

- UCI Dataset: https://archive.ics.uci.edu/dataset/235/individual+household+electric+power+consumption
- Apache Hadoop: https://hadoop.apache.org/
- Apache Hive: https://hive.apache.org/
- scikit-learn: https://scikit-learn.org/
- Streamlit: https://streamlit.io/
