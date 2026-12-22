"""
Generate a rich Excel workbook from the PowerPulse processed dataset.
Produces: data/processed/PowerPulse_Dataset.xlsx

Sheets:
  1. Main Dataset      — 170,840 rows (5 households × 34,168 hourly records)
  2. Hourly Data       — 34,168 single-household hourly records
  3. Daily Summary     — 1,433 daily aggregates
  4. Anomalies         — 636 flagged anomaly records
  5. Forecast          — ML forecast predictions vs actual
  6. Future Forecast   — 24-hour ahead forecast
  7. Data Dictionary   — column definitions
"""
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[0]
PROC = ROOT / "data" / "processed"
OUT  = PROC / "PowerPulse_Dataset.xlsx"


def safe(p):
    return str(p).encode("ascii", "backslashreplace").decode("ascii")


def load(name, **kw):
    p = PROC / name
    if not p.exists():
        return pd.DataFrame()
    return pd.read_csv(p, **kw)


print("Loading data...")
multi    = load("multi_household.csv",       parse_dates=["timestamp"])
hourly   = load("hourly_local.csv",          parse_dates=["timestamp"])
daily    = load("daily_local.csv",            parse_dates=["timestamp"])
anomalies= load("hourly_anomalies.csv",       parse_dates=["timestamp"])
forecast = load("forecast_predictions.csv",   parse_dates=["timestamp"])
future   = load("future_forecast.csv",        parse_dates=["timestamp"])

# Rename hourly columns for readability
hourly = hourly.rename(columns={
    "global_active_power":   "Active Power (kW)",
    "global_reactive_power": "Reactive Power (kW)",
    "voltage":               "Voltage (V)",
    "global_intensity":      "Current (A)",
    "sub_metering_1":        "Kitchen (Wh)",
    "sub_metering_2":        "Laundry (Wh)",
    "sub_metering_3":        "Water Heater/AC (Wh)",
    "energy_kwh":            "Energy (kWh)",
    "readings":              "Min Readings",
    "hour":                  "Hour",
    "dayofweek":             "Day of Week (0=Mon)",
    "month":                 "Month",
    "is_weekend":            "Is Weekend",
})

# Rename multi-household columns for readability
if not multi.empty:
    multi = multi.rename(columns={
        "global_active_power":   "Active Power (kW)",
        "global_reactive_power": "Reactive Power (kW)",
        "voltage":               "Voltage (V)",
        "global_intensity":      "Current (A)",
        "sub_metering_1":        "Kitchen (Wh)",
        "sub_metering_2":        "Laundry (Wh)",
        "sub_metering_3":        "Water Heater/AC (Wh)",
        "energy_kwh":            "Energy (kWh)",
        "hour":                  "Hour",
        "dayofweek":             "Day of Week (0=Mon)",
        "month":                 "Month",
        "is_weekend":            "Is Weekend",
    })

data_dict = pd.DataFrame([
    ["household_id",           "Main Dataset","string",  "Household identifier (H0001–H0005)"],
    ["archetype",              "Main Dataset","string",  "Usage pattern: low_usage / average / high_usage / very_high / erratic"],
    ["timestamp",              "All",         "datetime","Hourly timestamp (2022-12-16 to 2026-11-26)"],
    ["Active Power (kW)",      "All",         "float",   "Average active power consumed that hour (kilowatts)"],
    ["Reactive Power (kW)",    "All",         "float",   "Average reactive power (kilowatts)"],
    ["Voltage (V)",            "All",         "float",   "Average line voltage (volts, nominal 230V in France)"],
    ["Current (A)",            "All",         "float",   "Average current drawn (amperes)"],
    ["Kitchen (Wh)",           "All",         "float",   "Sub-meter 1: kitchen (dishwasher, oven, microwave)"],
    ["Laundry (Wh)",           "All",         "float",   "Sub-meter 2: laundry room (washer, dryer, fridge)"],
    ["Water Heater/AC (Wh)",   "All",         "float",   "Sub-meter 3: water heater and air conditioner"],
    ["Energy (kWh)",           "All",         "float",   "Total energy consumed in this hour (kWh)"],
    ["Hour",                   "All",         "int",     "Hour of day (0–23)"],
    ["Day of Week (0=Mon)",    "All",         "int",     "0=Monday … 6=Sunday"],
    ["Month",                  "All",         "int",     "Calendar month (1–12)"],
    ["Is Weekend",             "All",         "int",     "1 if Saturday or Sunday, 0 otherwise"],
    ["energy_kwh",             "Daily",       "float",   "Total energy consumed that day (kWh)"],
    ["peak_power",             "Daily",       "float",   "Maximum hourly power that day (kW)"],
    ["min_power",              "Daily",       "float",   "Minimum hourly power that day (kW)"],
    ["actual_kw",              "Forecast",    "float",   "Actual measured active power (kW) — test set"],
    ["predicted_kw",           "Forecast",    "float",   "Random Forest prediction for next hour (kW)"],
    ["naive_kw",               "Forecast",    "float",   "Naive baseline: last hour's value (kW)"],
    ["forecast_kw",            "Future",      "float",   "24-hour ahead forecast from RF model (kW)"],
], columns=["Column", "Sheet", "Type", "Description"])

print(f"Writing Excel workbook ({len(multi):,} main rows)...")
with pd.ExcelWriter(OUT, engine="openpyxl") as writer:
    if not multi.empty:
        multi.to_excel(writer, sheet_name="Main Dataset (170K rows)", index=False)
    hourly.to_excel(writer, sheet_name="Hourly Data (Single House)", index=False)
    if not daily.empty:
        daily.to_excel(writer, sheet_name="Daily Summary", index=False)
    if not anomalies.empty:
        anomalies.to_excel(writer, sheet_name="Anomalies", index=False)
    if not forecast.empty:
        forecast.to_excel(writer, sheet_name="Forecast", index=False)
    if not future.empty:
        future.to_excel(writer, sheet_name="Future Forecast", index=False)
    data_dict.to_excel(writer, sheet_name="Data Dictionary", index=False)

size_mb = OUT.stat().st_size / 1e6
print(f"\nDone!")
print(f"  File   : {safe(OUT)}")
print(f"  Size   : {size_mb:.1f} MB")
print(f"  Sheets :")
print(f"    Main Dataset   : {len(multi):,} rows  (5 households × 34,168 hourly records)")
print(f"    Hourly Data    : {len(hourly):,} rows")
print(f"    Daily Summary  : {len(daily):,} rows")
print(f"    Anomalies      : {len(anomalies):,} rows")
print(f"    Forecast       : {len(forecast):,} rows")
print(f"    Future Forecast: {len(future):,} rows")
print(f"    Data Dictionary: column reference")

