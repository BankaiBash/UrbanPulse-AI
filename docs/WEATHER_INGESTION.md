# M1.2 — Open-Meteo Historical Weather Ingestion

## Source & Model
- **Source**: Open-Meteo Historical Weather API (`https://archive-api.open-meteo.com/v1/archive`)
- **Model**: ECMWF **ERA5** (`models=era5`) global atmospheric reanalysis
- **Spatial Resolution**: ~0.25° (~25 km grid) centered on configured Kolkata coordinates (`configs/cities/kolkata.yaml`)
- **Temporal Resolution**: Hourly (archive from 1940 to ~5 days behind present)
- **License**: CC BY 4.0 (attribution required; free non-commercial tier up to 10,000 API calls/day; **no API key required**)

## Variables Collected
- `temperature_2m` (°C)
- `relative_humidity_2m` (%)
- `precipitation` (mm)
- `rain` (mm)
- `wind_speed_10m` (km/h)
- `wind_direction_10m` (°)
- `surface_pressure` (hPa)
- `cloud_cover` (%)

## Storage & Idempotency
- **Raw** (immutable JSON): `data/raw/weather/<city>_era5_<start>_to_<end>_<timestamp>.json`
- **Processed** (Parquet, all rows incl. flagged): `data/processed/weather/<city>_weather_observations.parquet`
- **Curated** (Parquet, `VALID` & `WARNING` only): `data/curated/weather/<city>_weather_observations_valid.parquet`
- **Manifest**: `data/processed/weather/<city>_weather_manifest.json`
- **DuckDB View**: `v_weather_observations`
- Reruns deduplicate on deterministic `observation_id` (SHA-1 of `city|source|parameter|observed_at_utc`).

## Quality Validation Rules
Every record is classified `VALID`, `WARNING`, or `INVALID` without silent deletion:
- Invalid/unparseable timestamp → `INVALID`
- Duplicate `observation_id` → `INVALID`
- Negative `precipitation` or `rain` → `INVALID`
- Out-of-physical-bounds measurement → `INVALID`
- Missing/invalid coordinates → `INVALID` (outside city bbox → `WARNING`)
- Unexpected unit → `WARNING`
- Missing (`null`) value → `WARNING`
- Missing hourly intervals are counted and reported in the quality report.

## Windows PowerShell Commands
```powershell
# Inspect source metadata & availability
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py discover-weather --city kolkata

# Run a 30-day pilot ingestion
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py ingest-weather --city kolkata --start-date 2025-01-01 --end-date 2025-01-30
```
