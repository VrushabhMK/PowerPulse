# start_hadoop.ps1  —  Start the full Hadoop + Hive cluster and run MapReduce
# Run from the PowerPulse project root:
#   .\start_hadoop.ps1

Write-Host "Starting Hadoop cluster (NameNode, DataNode, ResourceManager, NodeManager, Hive)..." -ForegroundColor Cyan

# 1. Start all containers in detached mode
docker compose up -d

Write-Host ""
Write-Host "Waiting 90 seconds for HDFS NameNode to initialize..." -ForegroundColor Yellow
Start-Sleep -Seconds 90

# 2. Check status
Write-Host ""
Write-Host "Container status:" -ForegroundColor Cyan
docker compose ps

# 3. Wait for NameNode to be healthy
Write-Host ""
Write-Host "Checking HDFS health..." -ForegroundColor Yellow
$maxRetries = 20
$retry = 0
$ready = $false
while ($retry -lt $maxRetries) {
    $result = docker compose exec -T namenode hdfs dfsadmin -report 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host "HDFS is ready!" -ForegroundColor Green
        $ready = $true
        break
    }
    $retry++
    Write-Host "  Attempt $retry/$maxRetries — waiting 10s..."
    Start-Sleep -Seconds 10
}

if (-not $ready) {
    Write-Host "HDFS not ready after retries. Check logs: docker compose logs namenode" -ForegroundColor Red
    exit 1
}

# 4. Create HDFS directories
Write-Host ""
Write-Host "Creating HDFS directories..." -ForegroundColor Cyan
docker compose exec -T namenode hdfs dfs -mkdir -p /powerpulse/cleaned
docker compose exec -T namenode hdfs dfs -mkdir -p /user/hive/warehouse
docker compose exec -T namenode hdfs dfs -chmod -R 777 /powerpulse /user/hive/warehouse

# 5. Upload cleaned CSV to HDFS
Write-Host ""
Write-Host "Uploading power_clean.csv to HDFS..." -ForegroundColor Cyan
docker compose exec -T namenode hdfs dfs -put -f `
    /data/processed/power_clean.csv `
    /powerpulse/cleaned/power_clean.csv

Write-Host "Verifying upload..." -ForegroundColor Yellow
docker compose exec -T namenode hdfs dfs -ls /powerpulse/cleaned/

# 6. Run MapReduce Streaming job
Write-Host ""
Write-Host "Running Hadoop MapReduce Streaming job..." -ForegroundColor Cyan
docker compose exec -T namenode bash -c '
set -e
STREAMING_JAR="$(find $HADOOP_HOME -name hadoop-streaming*.jar 2>/dev/null | head -n 1)"
echo "Using JAR: $STREAMING_JAR"
hdfs dfs -rm -r -f /powerpulse/hourly_mr > /dev/null 2>&1 || true
hadoop jar "$STREAMING_JAR" \
  -D mapreduce.job.reduces=1 \
  -files /workspace/hadoop/mapper.sh,/workspace/hadoop/reducer.sh \
  -mapper "bash mapper.sh" \
  -reducer "bash reducer.sh" \
  -input  /powerpulse/cleaned/power_clean.csv \
  -output /powerpulse/hourly_mr
'

# 7. Show results
Write-Host ""
Write-Host "MapReduce complete! HDFS output:" -ForegroundColor Green
docker compose exec -T namenode hdfs dfs -ls /powerpulse/hourly_mr/
Write-Host ""
Write-Host "Sample output (first 10 lines):" -ForegroundColor Cyan
docker compose exec -T namenode hdfs dfs -cat /powerpulse/hourly_mr/part-00000 | Select-Object -First 10

# 8. Print UI links
Write-Host ""
Write-Host "======================================================" -ForegroundColor Green
Write-Host " Hadoop Cluster is RUNNING!" -ForegroundColor Green
Write-Host "======================================================" -ForegroundColor Green
Write-Host " HDFS NameNode UI  : http://localhost:9870"
Write-Host " YARN ResourceMgr  : http://localhost:8088"
Write-Host " DataNode UI       : http://localhost:9864"
Write-Host " Hive Server       : http://localhost:10002"
Write-Host "======================================================" -ForegroundColor Green
Write-Host ""
Write-Host "Now open the PowerPulse dashboard:" -ForegroundColor Cyan
Write-Host "  python -m streamlit run app.py"
