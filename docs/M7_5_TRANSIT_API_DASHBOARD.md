# Module 7.5 — Transit Forecasting API and Dashboard Integration

**Status**: COMPLETE  
**Scope**: Integrates the audited M7.4 NYC MTA `386`-station hourly demand forecasting models into the FastAPI backend (`/api/v1/transit/`) and React + TypeScript dashboard (`TransitIntelligence`), while keeping Kolkata's static GTFS infrastructure strictly separate (`forecasting_supported: false`).

---

## 1. Backend API (`/api/v1/transit/`)

Implemented in [`backend/app/api/transit.py`](../backend/app/api/transit.py), [`backend/app/services/transit_service.py`](../backend/app/services/transit_service.py), and [`backend/app/schemas/transit.py`](../backend/app/schemas/transit.py), and registered in [`backend/app/main.py`](../backend/app/main.py):

| Method & Path | Purpose | Key Validation / Error Handling |
| --- | --- | --- |
| `GET /api/v1/transit/cities` | Lists NYC MTA (`demand_forecasting_benchmark`) and Kolkata GTFS (`static_infrastructure_only`). | Explicitly sets `kolkata_forecasting_supported = false`. |
| `GET /api/v1/transit/stations` | Lists the `386` primary-cohort NYC stations with borough, coordinates, `observation_count`, `coverage_pct`, `mean_ridership`. | Supports `borough`, `search`, `offset`, `limit <= 500`. |
| `GET /api/v1/transit/observations` | Returns station-level hourly ridership & weather observations (`passengers/hour`). | `404` for unknown station; preserves `NaN` as `null`. |
| `POST /api/v1/transit/forecast` | Generates station-level forecasts across `1h, 3h, 6h, 12h, 24h` using the M7.4 `38`-feature pipeline (`prepare_horizon_matrix`). | `400` for unsupported horizon or missing/DST-collapsed origin (`2026-11-01T05:00:00Z`); `404` for unknown station; `500` on SHA-256 mismatch. |
| `GET /api/v1/transit/models` | Exposes M7.4 validation/test performance (`MAE`, `RMSE`, `R²`), station summaries, and SHA-256 model registry. | Cached in memory via `@lru_cache`. |
| `GET /api/v1/transit/kolkata-infrastructure` | Returns Kolkata static GTFS stop/ward summary (`4,200+` stops across wards) with `forecasting_supported = false`. | Never fabricates Kolkata ridership. |
| `GET /api/v1/transit/limitations` | Returns DST, Kolkata-separation, and statistical limitations. | Includes M7.3 cohort coverage metadata. |

### Safe & Cached Model Loading
`load_verified_model()` verifies each `.joblib` file's SHA-256 digest against `artifacts/models/transit/model_registry.json` and asserts `tuple(bundle["feature_names"]) == ALL_MODEL_FEATURES` before loading and caching in `_MODEL_CACHE`.

---

## 2. Frontend Dashboard (`Transit Forecasting`)

Implemented in [`frontend/src/pages/TransitIntelligence.tsx`](../frontend/src/pages/TransitIntelligence.tsx), [`frontend/src/types/transit.ts`](../frontend/src/types/transit.ts), [`frontend/src/api/client.ts`](../frontend/src/api/client.ts), and lazy-loaded in [`frontend/src/App.tsx`](../frontend/src/App.tsx):
- **Dataset Separation Tabs**: `NYC MTA (Forecasting Benchmark)` vs `Kolkata GTFS (Static Infrastructure)`.
- **Controls & Coverage**: Borough filter, station-complex selector, horizon buttons (`1h`, `3h`, `6h`, `12h`, `24h`), and station coverage / historical mean / model / SHA-256 summary.
- **Visualization & Tables**: Recharts `ComposedChart` combining the `48h` historical ridership window with multi-horizon ML forecasts, held-out actuals (when available), and `Seasonal Naive 168h` comparison, plus forecast timestamp and validation/test performance tables.
- **Limitations Banner**: Explicitly displays the `DST_FALLBACK_UPSTREAM_COLLAPSED` policy, Kolkata separation notice, and Manhattan-weighted RMSE / pooled R² caveats.

---

## 3. Documented Limitations
1. **NYC Benchmark Only**: Forecasts apply strictly to NYC MTA subway complexes and do not represent Kolkata passenger demand.
2. **DST Collapsed Hour**: `2026-11-01T05:00:00Z` is preserved as an explicit gap; requests targeting that origin return `400` rather than fabricating observations.
3. **Statistical Caveats**: Pooled `R²` (`0.9470–0.9780`) reflects cross-station volume variance across `386` stations, and aggregate RMSE (`124.09–191.63`) is weighted toward high-volume Manhattan hubs.
