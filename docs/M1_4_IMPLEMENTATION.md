# M1.4 Implementation Guide — Analytical Warehouse & Feature Prep

## Rebuild Warehouse (Windows PowerShell)
```powershell
# 1. Regenerate H3 index (with NULL missing-data semantics + real DEM zonal stats)
.\.venv\Scripts\python.exe scripts\run_m1_3_geospatial.py h3 --city kolkata

# 2. Build/refresh unified DuckDB warehouse & registry
.\.venv\Scripts\python.exe scripts\build_warehouse.py --city kolkata

# 3. Verify Ruff, MyPy & Pytest
.\.venv\Scripts\ruff.exe check src backend tests
.\.venv\Scripts\mypy.exe src backend
.\.venv\Scripts\python.exe -m pytest
```

## API Endpoints Added
- `GET /api/v1/warehouse/summary`
- `GET /api/v1/warehouse/datasets?availability_status=`
- `GET /api/v1/warehouse/quality`
- `GET /api/v1/warehouse/coverage`
- `GET /api/v1/warehouse/weather/aggregates?granularity=daily|monthly&parameter=&limit=`
- `GET /api/v1/warehouse/air-quality/aggregates?station_id=&pollutant=&limit=`
- `GET /api/v1/warehouse/spatial/aggregates?resolution=7|8&limit=`
- `GET /api/v1/warehouse/lineage`
