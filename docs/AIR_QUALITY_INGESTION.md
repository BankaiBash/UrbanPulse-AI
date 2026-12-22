# M1.2 — OpenAQ v3 Air Quality Ingestion

## Source & Authentication
- **Source**: OpenAQ API v3 (`https://api.openaq.org/v3/`)
- **License**: Aggregated open data (typically CC BY 4.0 or upstream provider terms; check `/v3/licenses`)
- **API Key**: **Required** (`OPENAQ_API_KEY` environment variable in `.env`; free account at https://explore.openaq.org)
- **Safety**: Credentials are never hardcoded, never logged, and never exposed via FastAPI endpoints.

## Target Pollutants
`pm25`, `pm10`, `no2`, `so2`, `co`, `o3` *(only sensors actually reported by discovered Kolkata stations are queried—nothing is assumed or fabricated).*

## Behavior When `OPENAQ_API_KEY` Is Not Set
- Application startup and weather ingestion continue unaffected.
- Discovery/ingestion operations record status `skipped` with explicit `.env` configuration instructions.

## Storage Layers
- **Raw** (immutable JSON): `data/raw/air_quality/`
- **Processed** (Parquet): `data/processed/air_quality/<city>_air_quality_{stations,sensors,observations}.parquet`
- **Curated** (Parquet, `VALID` & `WARNING` only): `data/curated/air_quality/<city>_air_quality_observations_valid.parquet`
- **DuckDB Views**: `v_air_quality_stations`, `v_air_quality_sensors`, `v_air_quality_observations`

## Quality Validation Rules
- Invalid timestamp → `INVALID`
- Duplicate measurement (`observation_id`) → `INVALID`
- Negative pollutant value → `INVALID`
- Out-of-global-bounds coordinates → `INVALID` (outside city bbox or missing → `WARNING`)
- Missing station/sensor metadata → `WARNING`
- Unrecognized parameter or unexpected unit → `WARNING`
- Missing (`null`) value → `WARNING`
- Per-station hourly coverage gaps computed and logged.

## Windows PowerShell Commands
```powershell
# 1. Configure key locally in .env (never commit .env)
Copy-Item .env.example .env
# Edit .env and set OPENAQ_API_KEY=your_key

# 2. Discover real Kolkata stations and sensors
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py discover-stations --city kolkata
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py discover-sensors --city kolkata

# 3. Ingest 30 days of historical hourly measurements
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py ingest-air-quality --city kolkata --start-date 2025-01-01 --end-date 2025-01-30
```
