# PowerPulse — Project Report Outline

## Abstract
Summarize how HDFS and Hadoop MapReduce process historical household electricity readings, Hive provides SQL-style aggregation, statistical analysis flags unusual hourly power readings, and a forecasting model estimates next-hour average power.

## 1. Introduction
- Electricity demand varies over time.
- Large time-series logs are suitable for distributed processing demonstrations.
- Goal: build a reproducible batch analytics pipeline.

## 2. Problem statement
Build a Hadoop-based pipeline to clean, store, aggregate, analyze, and visualize electricity-consumption readings; flag unusual hourly readings and evaluate next-hour forecasts.

## 3. Objectives
1. Store cleaned readings in HDFS.
2. Use MapReduce to aggregate average and maximum active power by hour.
3. Query data using Hive.
4. Detect deviations using rolling Z-scores.
5. Train and evaluate a next-hour forecasting baseline.
6. Present insights in a dashboard.

## 4. Dataset
UCI Individual Household Electric Power Consumption, 2,075,259 one-minute measurements, one household, December 2006–November 2010, nine variables. Missing measurements are represented by `?`. Explicitly state the single-household limitation and historical period.

## 5. Architecture
Data source → Python cleaning → HDFS → MapReduce aggregation → Hive SQL → Python anomaly/forecast analysis → Streamlit dashboard.

## 6. Methodology
Describe cleaning rules, schema, HDFS path, mapper/reducer key-value flow, Hive table, rolling Z-score, chronological train/test split, Random Forest regression, naive baseline, and metrics MAE/RMSE/R².

## 7. Results
Fill this section only after running the project:
- Number of raw and cleaned readings
- MapReduce job status and sample output
- Hive query output
- Number of flagged hourly points
- Model metrics compared with naive baseline
- Dashboard screenshots

## 8. Limitations
- One household, not city-wide or multi-meter data
- Historical 2006–2010 observations
- Outliers do not prove faults or theft
- Small Docker cluster is not a production benchmark
- Forecasts are educational and not operational grid forecasts

## 9. Future scope
Use a dataset with multiple meter IDs and regions; add weather/calendar features; compare more forecasting models; test performance at multiple input sizes; optionally add a streaming ingestion layer.

## 10. Conclusion
Summarize actual measured results and avoid claiming improvements that were not experimentally measured.
