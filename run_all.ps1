# PowerPulse Full Project Launcher
# Run from the PowerPulse project root: .\run_all.ps1

Write-Host 'PowerPulse - Big Data Electricity Analytics' -ForegroundColor Cyan

# Step 1: Download dataset
Write-Host '[1/5] Downloading dataset...' -ForegroundColor Yellow
python scripts/download_dataset.py

# Step 2: Preprocess
Write-Host '[2/5] Preprocessing data...' -ForegroundColor Yellow
python scripts/preprocess.py

# Step 3: Analyze + ML
Write-Host '[3/5] Running analysis and ML models...' -ForegroundColor Yellow
python scripts/analyze.py

# Step 4: Start Hadoop cluster
Write-Host '[4/5] Starting Hadoop cluster (Docker)...' -ForegroundColor Yellow
docker compose up -d
Write-Host 'Waiting 60s for HDFS to initialize...' -ForegroundColor DarkYellow
Start-Sleep -Seconds 60

# Upload CSV to HDFS
Write-Host 'Uploading data to HDFS...' -ForegroundColor Yellow
docker compose exec -T namenode hdfs dfs -mkdir -p /powerpulse/cleaned
docker compose exec -T namenode hdfs dfs -mkdir -p /user/hive/warehouse
docker compose exec -T namenode hdfs dfs -chmod -R 777 /powerpulse /user/hive/warehouse
docker compose exec -T namenode hdfs dfs -put -f /data/processed/power_clean.csv /powerpulse/cleaned/power_clean.csv

# Run MapReduce
Write-Host 'Running MapReduce job...' -ForegroundColor Yellow
docker compose exec -T namenode bash -c 'JAR=$(find $HADOOP_HOME -name "hadoop-streaming*.jar" | head -1) && hdfs dfs -rm -r -f /powerpulse/hourly_mr 2>/dev/null; hadoop jar "$JAR" -D mapreduce.job.reduces=1 -files /workspace/hadoop/mapper.sh,/workspace/hadoop/reducer.sh -mapper "bash mapper.sh" -reducer "bash reducer.sh" -input /powerpulse/cleaned/power_clean.csv -output /powerpulse/hourly_mr'

Write-Host 'Hadoop UIs:' -ForegroundColor Green
Write-Host '  HDFS NameNode : http://localhost:9870'
Write-Host '  YARN Manager  : http://localhost:8088'

# Step 5: Launch Streamlit
Write-Host '[5/5] Launching PowerPulse dashboard...' -ForegroundColor Green
Write-Host 'Open: http://localhost:8501' -ForegroundColor Green
python -m streamlit run app.py
