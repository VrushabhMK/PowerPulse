"""Fix Unicode paths in analyze.py print statements for Windows console compatibility."""
path = 'scripts/analyze.py'
with open(path, 'r', encoding='utf-8') as f:
    content = f.read()

# Replace all raw path references in print statements
content = content.replace(
    '{anomaly_path}',
    '{safe_str(anomaly_path)}'
).replace(
    '{pred_path}',
    '{safe_str(pred_path)}'
).replace(
    '{future_path}',
    '{safe_str(future_path)}'
)

with open(path, 'w', encoding='utf-8') as f:
    f.write(content)
print('Fixed analyze.py path prints.')
