#!/usr/bin/env bash
# run_hadoop.sh — Upload cleaned data to HDFS and run Hadoop Streaming MapReduce.
#
# Prerequisites:
#   - Docker containers running: docker compose up -d
#   - data/processed/power_clean.csv exists (run preprocess.py first)
#
# Safe rerun: only the MapReduce output dir (/powerpulse/hourly_mr) is removed
# before rerunning. Cleaned input and other HDFS paths are not touched.

set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}") / .." && pwd)"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

CLEAN_CSV="data/processed/power_clean.csv"
CONTAINER="powerpulse-namenode"

# ── 1. Pre-flight checks ────────────────────────────────────────────────────
if [ ! -f "$CLEAN_CSV" ]; then
  echo "ERROR: $CLEAN_CSV not found."
  echo "  Run: python scripts/download_dataset.py && python scripts/preprocess.py"
  exit 1
fi

if ! docker compose exec -T namenode true 2>/dev/null; then
  echo "ERROR: namenode container is not running."
  echo "  Run: docker compose up -d && docker compose ps"
  exit 1
fi

echo "Waiting for HDFS to become ready …"
for i in $(seq 1 30); do
  if docker compose exec -T namenode hdfs dfsadmin -report >/dev/null 2>&1; then
    echo "  HDFS is ready."
    break
  fi
  echo "  Attempt $i/30 — sleeping 5 s …"
  sleep 5
  if [ "$i" -eq 30 ]; then
    echo "ERROR: HDFS did not become ready after 150 s. Check: docker compose logs namenode"
    exit 1
  fi
done

# ── 2. Create HDFS directories ───────────────────────────────────────────────
echo "Creating HDFS directories …"
docker compose exec -T namenode hdfs dfs -mkdir -p /powerpulse/cleaned
docker compose exec -T namenode hdfs dfs -mkdir -p /user/hive/warehouse
docker compose exec -T namenode hdfs dfs -chmod -R 777 /powerpulse /user/hive/warehouse

# ── 3. Upload cleaned CSV ─────────────────────────────────────────────────────
echo "Uploading $CLEAN_CSV → hdfs:///powerpulse/cleaned/power_clean.csv …"
docker compose exec -T namenode hdfs dfs -put -f \
  /data/processed/power_clean.csv \
  /powerpulse/cleaned/power_clean.csv
echo "  Upload complete. Verifying …"
docker compose exec -T namenode hdfs dfs -ls /powerpulse/cleaned/

# ── 4. Run Hadoop Streaming MapReduce ────────────────────────────────────────
echo "Finding Hadoop Streaming JAR …"
docker compose exec -T namenode bash -lc '
set -e

# Locate the streaming JAR
STREAMING_JAR="$(find "$HADOOP_HOME" -name "hadoop-streaming*.jar" 2>/dev/null | head -n 1)"
if [ -z "$STREAMING_JAR" ]; then
  echo "ERROR: Hadoop Streaming JAR not found under HADOOP_HOME=$HADOOP_HOME" >&2
  echo "  Try: find / -name hadoop-streaming*.jar 2>/dev/null" >&2
  exit 2
fi
echo "  Using JAR: $STREAMING_JAR"

# Safe rerun: only remove the specific output directory
hdfs dfs -rm -r -f /powerpulse/hourly_mr >/dev/null 2>&1 || true

echo "Launching MapReduce job …"
hadoop jar "$STREAMING_JAR" \
  -D mapreduce.job.reduces=1 \
  -D mapreduce.map.output.key.field.separator="\t" \
  -files /workspace/hadoop/mapper.sh,/workspace/hadoop/reducer.sh \
  -mapper "bash mapper.sh" \
  -reducer "bash reducer.sh" \
  -input  /powerpulse/cleaned/power_clean.csv \
  -output /powerpulse/hourly_mr
'

# ── 5. Verify output ──────────────────────────────────────────────────────────
echo ""
echo "MapReduce complete. HDFS output:"
docker compose exec -T namenode hdfs dfs -ls /powerpulse/hourly_mr/
echo ""
echo "Sample output (first 10 lines):"
docker compose exec -T namenode hdfs dfs -cat /powerpulse/hourly_mr/part-00000 | head -n 10

echo ""
echo "Done. Columns: hour<TAB>count<TAB>avg_kw<TAB>min_kw<TAB>max_kw<TAB>energy_kwh"
echo "  View NameNode UI: http://localhost:9870"
echo "  View YARN UI:     http://localhost:8088"
