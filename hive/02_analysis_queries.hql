-- =============================================================================
-- PowerPulse Hive Analysis Queries
-- Run via:
--   docker compose exec hive beeline \
--     -u 'jdbc:hive2://localhost:10000/default' \
--     -f /workspace/hive/02_analysis_queries.hql
-- =============================================================================

USE powerpulse;

-- ---------------------------------------------------------------------------
-- Q0. Sanity check — total valid readings
-- ---------------------------------------------------------------------------
SELECT COUNT(*) AS total_readings FROM power_readings
WHERE global_active_power IS NOT NULL;

-- ---------------------------------------------------------------------------
-- Q1. Daily average consumption (most recent 30 days)
-- ---------------------------------------------------------------------------
SELECT
  reading_date,
  reading_count,
  ROUND(avg_kw, 4)     AS avg_kw,
  ROUND(energy_kwh, 3) AS energy_kwh
FROM daily_summary
ORDER BY reading_date DESC
LIMIT 30;

-- ---------------------------------------------------------------------------
-- Q2. Hourly consumption patterns (average kW by hour of day)
-- ---------------------------------------------------------------------------
SELECT
  CAST(SUBSTR(reading_timestamp, 12, 2) AS INT) AS hour_of_day,
  COUNT(*)                                        AS total_readings,
  ROUND(AVG(global_active_power), 4)              AS avg_kw,
  ROUND(MAX(global_active_power), 4)              AS max_kw,
  ROUND(MIN(global_active_power), 4)              AS min_kw
FROM power_readings
WHERE global_active_power IS NOT NULL
GROUP BY SUBSTR(reading_timestamp, 12, 2)
ORDER BY hour_of_day;

-- ---------------------------------------------------------------------------
-- Q3. Peak consumption hours (top 5 hours by average power)
-- ---------------------------------------------------------------------------
SELECT
  CAST(SUBSTR(reading_timestamp, 12, 2) AS INT) AS hour_of_day,
  ROUND(AVG(global_active_power), 4)              AS avg_kw,
  ROUND(MAX(global_active_power), 4)              AS peak_kw,
  COUNT(*)                                        AS reading_count
FROM power_readings
WHERE global_active_power IS NOT NULL
GROUP BY SUBSTR(reading_timestamp, 12, 2)
ORDER BY avg_kw DESC
LIMIT 5;

-- ---------------------------------------------------------------------------
-- Q4. Monthly average and total energy consumption
-- ---------------------------------------------------------------------------
SELECT
  SUBSTR(reading_timestamp, 1, 7)            AS year_month,
  COUNT(*)                                    AS reading_count,
  ROUND(AVG(global_active_power), 4)          AS avg_kw,
  ROUND(SUM(global_active_power) / 60.0, 2)  AS total_energy_kwh
FROM power_readings
WHERE global_active_power IS NOT NULL
GROUP BY SUBSTR(reading_timestamp, 1, 7)
ORDER BY year_month;

-- ---------------------------------------------------------------------------
-- Q5. Weekday vs. weekend average consumption
--     (uses day-of-week extracted from date string)
-- ---------------------------------------------------------------------------
SELECT
  CASE
    WHEN DAYOFWEEK(TO_DATE(SUBSTR(reading_timestamp, 1, 10))) IN (1, 7)
      THEN 'Weekend'
    ELSE 'Weekday'
  END                                             AS day_type,
  COUNT(*)                                        AS reading_count,
  ROUND(AVG(global_active_power), 4)              AS avg_kw,
  ROUND(SUM(global_active_power) / 60.0, 2)      AS total_energy_kwh
FROM power_readings
WHERE global_active_power IS NOT NULL
GROUP BY
  CASE
    WHEN DAYOFWEEK(TO_DATE(SUBSTR(reading_timestamp, 1, 10))) IN (1, 7)
      THEN 'Weekend'
    ELSE 'Weekday'
  END;

-- ---------------------------------------------------------------------------
-- Q6. Top 20 highest-consumption 1-minute readings
-- ---------------------------------------------------------------------------
SELECT
  reading_timestamp,
  ROUND(global_active_power, 4)   AS power_kw,
  ROUND(voltage, 2)               AS voltage_v,
  ROUND(global_intensity, 2)      AS intensity_a
FROM power_readings
WHERE global_active_power IS NOT NULL
ORDER BY global_active_power DESC
LIMIT 20;

-- ---------------------------------------------------------------------------
-- Q7. Anomaly summary (threshold-based review)
-- ---------------------------------------------------------------------------
SELECT
  threshold_flag,
  COUNT(*) AS flagged_minute_readings,
  ROUND(AVG(global_active_power), 4) AS avg_power_kw
FROM anomaly_candidates
GROUP BY threshold_flag
ORDER BY avg_power_kw DESC;

-- ---------------------------------------------------------------------------
-- Q8. Data quality summary
-- ---------------------------------------------------------------------------
SELECT
  COUNT(*)                                                          AS total_rows,
  SUM(CASE WHEN global_active_power IS NULL THEN 1 ELSE 0 END)     AS missing_power,
  SUM(CASE WHEN voltage IS NULL THEN 1 ELSE 0 END)                 AS missing_voltage,
  SUM(CASE WHEN global_intensity IS NULL THEN 1 ELSE 0 END)        AS missing_intensity,
  SUM(CASE WHEN sub_metering_1 IS NULL THEN 1 ELSE 0 END)          AS missing_sub1,
  ROUND(MIN(global_active_power), 4)                               AS min_power_kw,
  ROUND(MAX(global_active_power), 4)                               AS max_power_kw,
  ROUND(AVG(global_active_power), 4)                               AS grand_avg_kw
FROM power_readings;

-- ---------------------------------------------------------------------------
-- Q9. MapReduce output verification (from hourly_mr_results)
-- ---------------------------------------------------------------------------
SELECT
  hour_key,
  reading_count,
  ROUND(avg_kw, 4)     AS avg_kw,
  ROUND(min_kw, 4)     AS min_kw,
  ROUND(max_kw, 4)     AS max_kw,
  ROUND(energy_kwh, 4) AS energy_kwh
FROM hourly_mr_results
ORDER BY hour_key
LIMIT 24;
