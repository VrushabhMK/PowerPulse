#!/usr/bin/env bash
# reducer.sh — Hadoop Streaming reducer for PowerPulse.
#
# Input  : tab-separated  hour<TAB>power_kw   (sorted by hour by Hadoop shuffle)
#
# Output : tab-separated per-hour aggregates:
#   hour<TAB>count<TAB>avg_kw<TAB>min_kw<TAB>max_kw<TAB>energy_kwh
#
# energy_kwh = avg_kW × (count / 60)
#   Each input record represents one minute of reading.
#   count/60 → hours elapsed → kWh.
#
# Edge cases handled:
#   - Empty key or value: skipped.
#   - Non-numeric value: skipped.
#   - Groups with count = 0 after filtering: not emitted.

awk -F'\t' '
BEGIN {
  key    = ""
  count  = 0
  sum    = 0
  min_v  = 1e300
  max_v  = -1e300
}

function emit() {
  if (count > 0) {
    avg      = sum / count
    energy   = avg * (count / 60.0)
    printf "%s\t%d\t%.6f\t%.6f\t%.6f\t%.6f\n", key, count, avg, min_v, max_v, energy
  }
}

{
  if (NF < 2)   next
  if ($1 == "")  next
  if ($2 !~ /^-?[0-9]+\.?[0-9]*$/) next

  val = $2 + 0

  if (key != "" && $1 != key) {
    emit()
    count = 0
    sum   = 0
    min_v = 1e300
    max_v = -1e300
  }

  key = $1
  count++
  sum += val
  if (val < min_v) min_v = val
  if (val > max_v) max_v = val
}

END {
  emit()
}
'
