# M1.2 Implementation Guide — Real Weather & Air Quality Ingestion

## Summary
M1.2 adds modular, idempotent, retry-resilient ingestion pipelines for **Open-Meteo Historical Weather (ERA5)** and **OpenAQ API v3** while preserving all M1.1 functionality.

## Independent Operations (`scripts/run_m1_2_ingestion.py`)
```powershell
# Inspect Open-Meteo availability
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py discover-weather --city kolkata

# Ingest 30-day Kolkata weather pilot
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py ingest-weather --city kolkata --start-date 2025-01-01 --end-date 2025-01-30

# Discover OpenAQ v3 Kolkata stations & sensors (requires OPENAQ_API_KEY in .env)
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py discover-stations --city kolkata
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py discover-sensors --city kolkata

# Ingest OpenAQ v3 measurements (independent of weather)
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py ingest-air-quality --city kolkata --start-date 2025-01-01 --end-date 2025-01-30

# Run both pipelines independently
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py run-all --city kolkata --start-date 2025-01-01 --end-date 2025-01-30

# View recent run ledger
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py summary
```

## API Endpoints Added
- `GET /api/v1/weather/summary`
- `GET /api/v1/weather/observations?parameter=&start_date=&end_date=&offset=&limit=`
- `GET /api/v1/air-quality/summary`
- `GET /api/v1/air-quality/observations?station_id=&pollutant=&start_date=&end_date=&offset=&limit=`
- `GET /api/v1/air-quality/stations`
- `GET /api/v1/air-quality/sensors?station_id=`
- `GET /api/v1/ingestion/runs`
- `GET /api/v1/ingestion/quality`

## Verification Commands
```powershell
.\.venv\Scripts\ruff.exe check src backend tests
.\.venv\Scripts\mypy.exe src backend
.\.venv\Scripts\python.exe -m pytest
```
