# M1.6 — Frontend API Integration

All backend calls go through the centralized typed client at `frontend/src/api/client.ts`.
Base URL is read from `VITE_API_BASE_URL` (default `/api/v1`, proxied to `http://127.0.0.1:8000` in Vite dev mode).

## Endpoints Consumed
- `GET /api/v1/health` (navigation rail connection status)
- `GET /api/v1/warehouse/summary`
- `GET /api/v1/warehouse/datasets?availability_status=`
- `GET /api/v1/warehouse/quality`
- `GET /api/v1/warehouse/lineage`
- `GET /api/v1/warehouse/weather/aggregates?granularity=&parameter=&limit=`
- `GET /api/v1/ingestion/runs?limit=`
- `GET /api/v1/weather/summary`
- `GET /api/v1/air-quality/summary`
- `GET /api/v1/air-quality/stations`
- `GET /api/v1/geospatial/summary`
- `GET /api/v1/geospatial/wards?offset=&limit=`
- `GET /api/v1/geospatial/h3?resolution=7|8&offset=&limit=`

No backend modifications were required for M1.6.
