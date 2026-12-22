# M1.3 Implementation Guide — Geospatial Data Engineering

## CLI Commands (Windows PowerShell)
```powershell
# M1.3.1: Ingest DataMeet Kolkata ward boundaries
.\.venv\Scripts\python.exe scripts\run_m1_3_geospatial.py wards --city kolkata

# M1.3.2: Ingest OSM roads & waterways pilot (Central Kolkata bbox)
.\.venv\Scripts\python.exe scripts\run_m1_3_geospatial.py osm --city kolkata --pilot-bbox 22.52,88.33,22.59,88.40

# M1.3.3: Ingest Copernicus DEM GLO-30 Kolkata window & derive slope
.\.venv\Scripts\python.exe scripts\run_m1_3_geospatial.py elevation --city kolkata

# M1.3.4: Build H3 spatial index (res 7 & 8) and multi-layer aggregations
.\.venv\Scripts\python.exe scripts\run_m1_3_geospatial.py h3 --city kolkata

# Run all stages
.\.venv\Scripts\python.exe scripts\run_m1_3_geospatial.py all --city kolkata
```

## API Endpoints Added
- `GET /api/v1/geospatial/summary`
- `GET /api/v1/geospatial/wards?offset=&limit=` (GeoJSON FeatureCollection)
- `GET /api/v1/geospatial/wards/{ward_id}` (GeoJSON FeatureCollection)
- `GET /api/v1/geospatial/roads/summary`
- `GET /api/v1/geospatial/waterways/summary`
- `GET /api/v1/geospatial/elevation/summary`
- `GET /api/v1/geospatial/h3?resolution=7|8&ward_id=&offset=&limit=` (GeoJSON FeatureCollection)
- `GET /api/v1/geospatial/quality`

## Quality & Test Commands
```powershell
.\.venv\Scripts\ruff.exe check src backend tests
.\.venv\Scripts\mypy.exe src backend
.\.venv\Scripts\python.exe -m pytest
```
