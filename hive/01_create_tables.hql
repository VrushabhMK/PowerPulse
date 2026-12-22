-- =============================================================================
-- PowerPulse Hive DDL
-- Run via:
--   docker compose exec hive beeline \
--     -u 'jdbc:hive2://localhost:10000/default' \
--     -f /workspace/hive/01_create_tables.hql
-- =============================================================================

CREATE DATABASE IF NOT EXISTS powerpulse
  COMMENT 'PowerPulse electricity analytics';
USE powerpulse;

-- ---------------------------------------------------------------------------
-- 1. Raw minute-level cleaned readings
--    Source: data/processed/power_clean.csv (headerless)
--    Uploaded to HDFS by scripts/run_hadoop.sh
-- ---------------------------------------------------------------------------
CREATE EXTERNAL TABLE IF NOT EXISTS power_readings (
  reading_timestamp    STRING,
  global_active_power  DOUBLE,
  global_reactive_power DOUBLE,
  voltage              DOUBLE,
  global_intensity     DOUBLE,
  sub_metering_1       DOUBLE,
  sub_metering_2       DOUBLE,
  sub_metering_3       DOUBLE
)
COMMENT 'Minute-level cleaned readings; one household 2006-2010'
ROW FORMAT DELIMITED
  FIELDS TERMINATED BY ','
STORED AS TEXTFILE
LOCATION 'hdfs://namenode:9000/powerpulse/cleaned'
TBLPROPERTIES (
  'skip.header.line.count'='0',
  'serialization.null.format'=''
);

-- ---------------------------------------------------------------------------
-- 2. Hourly MapReduce aggregates
--    Source: /powerpulse/hourly_mr (produced by run_hadoop.sh)
--    Columns match reducer.sh output:
--      hour<TAB>count<TAB>avg_kw<TAB>min_kw<TAB>max_kw<TAB>energy_kwh
-- ---------------------------------------------------------------------------
CREATE EXTERNAL TABLE IF NOT EXISTS hourly_mr_results (
  hour_key    STRING,
  reading_count INT,
  avg_kw      DOUBLE,
  min_kw      DOUBLE,
  max_kw      DOUBLE,
  energy_kwh  DOUBLE
)
COMMENT 'Hourly aggregates produced by Hadoop MapReduce'
ROW FORMAT DELIMITED
  FIELDS TERMINATED BY '\t'
STORED AS TEXTFILE
LOCATION 'hdfs://namenode:9000/powerpulse/hourly_mr'
TBLPROPERTIES ('skip.header.line.count'='0');

-- ---------------------------------------------------------------------------
-- 3. Daily aggregates summary view (computed from power_readings)
-- ---------------------------------------------------------------------------
CREATE VIEW IF NOT EXISTS daily_summary AS
SELECT
  SUBSTR(reading_timestamp, 1, 10)                    AS reading_date,
  COUNT(*)                                             AS reading_count,
  AVG(global_active_power)                             AS avg_kw,
  MIN(global_active_power)                             AS min_kw,
  MAX(global_active_power)                             AS max_kw,
  -- Estimated energy: each row is 1 minute → kWh = sum(kW)/60
  SUM(global_active_power) / 60.0                      AS energy_kwh,
  AVG(voltage)                                         AS avg_voltage,
  AVG(global_intensity)                                AS avg_intensity
FROM power_readings
WHERE global_active_power IS NOT NULL
  AND reading_timestamp IS NOT NULL
GROUP BY SUBSTR(reading_timestamp, 1, 10);

-- ---------------------------------------------------------------------------
-- 4. Anomaly review view
--    Readings above 4.5 kW are statistically unusual for this household.
--    "Anomaly" here is a review flag, NOT evidence of fault or theft.
-- ---------------------------------------------------------------------------
CREATE VIEW IF NOT EXISTS anomaly_candidates AS
SELECT
  reading_timestamp,
  global_active_power,
  global_reactive_power,
  voltage,
  global_intensity,
  CASE
    WHEN global_active_power > 6.0 THEN 'CRITICAL'
    WHEN global_active_power > 4.5 THEN 'HIGH'
    WHEN global_active_power > 3.5 THEN 'MODERATE'
    ELSE 'NORMAL'
  END AS threshold_flag,
  'threshold_review' AS detection_method,
  'Review reading: power exceeds typical household range. Statistical flag only.' AS note
FROM power_readings
WHERE global_active_power > 3.5
ORDER BY global_active_power DESC;

-- Confirm tables created
SHOW TABLES IN powerpulse;
