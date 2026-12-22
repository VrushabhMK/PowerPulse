#!/usr/bin/env bash
# mapper.sh — Hadoop Streaming mapper for PowerPulse.
#
# Input  : headerless CSV lines from HDFS (power_clean.csv)
#   col 1 : timestamp  "YYYY-MM-DD HH:MM:SS"
#   col 2 : global_active_power (kW, float)
#   col 3 : global_reactive_power
#   col 4 : voltage
#   col 5 : global_intensity
#   col 6 : sub_metering_1
#   col 7 : sub_metering_2
#   col 8 : sub_metering_3
#
# Output : tab-separated  hour<TAB>power_kw
#   hour is "YYYY-MM-DD HH" (14 chars), used as MapReduce key.
#
# Skips:
#   - blank lines
#   - rows where timestamp or power is empty/non-numeric
#   - rows where power is negative (sensor error)

awk -F',' '
NF >= 2 {
  ts = $1
  pw = $2
  # Skip blank fields
  if (ts == "" || pw == "") next
  # Skip if power is not a number (contains non-digit chars other than . and -)
  if (pw !~ /^-?[0-9]+\.?[0-9]*$/) next
  # Skip negative power (sensor error; do not silently include)
  if (pw + 0 < 0) next
  # Extract "YYYY-MM-DD HH" from the timestamp
  hour = substr(ts, 1, 13)
  # Skip if hour extraction looks wrong (length check)
  if (length(hour) != 13) next
  printf "%s\t%.8f\n", hour, pw + 0
}
'
