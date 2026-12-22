# UrbanPulse AI — M2.7 Implementation Report
## Exploratory Data Intelligence Backend API Integration

**Stage:** Module 2 — M2.7  
**Scope:** Read-only REST API layer (`backend/app/schemas/eda.py`, `backend/app/services/eda_service.py`, `backend/app/api/eda.py`, router mount in `backend/app/main.py`) exposing all M2.2–M2.6 EDA capabilities with bounded caching, strict validation, pagination, and OpenAPI documentation.  
**Boundary:** Backend API only — no M2.8 frontend changes, no M1 pipeline changes, no new dependencies.

---

## 1. Files Created and Modified

| File | Action | Responsibility |
|---|---|---|
| `backend/app/schemas/eda.py` | Created | Typed Pydantic v2 composite API response schemas (`EdaOverviewResponse`, `EdaMultivariateResponse`, `EdaTemporalResponse`, `EdaGeospatialResponse`, `EdaAnomalyResponse`, `EdaHypothesisTestsResponse`, `EdaPaginationMeta`) reusing M2.2–M2.6 models |
| `backend/app/services/eda_service.py` | Created | Read-only EDA service layer with bounded thread-safe LRU cache (`maxsize=128`), warehouse-fingerprint automatic invalidation, ISO date-range filtering, pagination, and direct reuse of `urbanpulse.eda.*` |
| `backend/app/api/eda.py` | Created | FastAPI router mounting all 9 read-only `/api/v1/eda/*` endpoints with OpenAPI docs, query bounds, and sanitized HTTP 400/422/503 error translation |
| `backend/app/main.py` | Modified | Registered `eda_router` alongside the 5 existing M1 routers (total **43** unique routes, zero duplicates) |
| `tests/integration/test_m2_7_eda_api.py` | Created | End-to-end API integration tests covering all 9 endpoints, OpenAPI uniqueness, validation errors, SQL-injection rejection, empty slices, NULL/provenance preservation, cache hits, pagination, and read-only DuckDB verification |
| `docs/API_REFERENCE.md` | Modified | Updated route count to 43 and documented all 9 `/api/v1/eda/*` endpoints |

---

## 2. Registered `/api/v1/eda` Endpoints

| Method | Path | Primary Query Parameters | Payload Protection / Pagination |
|---|---|---|---|
| `GET` | `/api/v1/eda/overview` | `weather_scope` | Cached per scope |
| `GET` | `/api/v1/eda/univariate` | `scope`, `variable`, `bins`, `kde_points`, `start_date`, `end_date` | `bins` 5–100, `kde_points` 20–300 |
| `GET` | `/api/v1/eda/bivariate` | `scope`, `x_var`, `y_var`, `max_points`, `start_date`, `end_date` | Deterministic scatter cap `10–2000` |
| `GET` | `/api/v1/eda/multivariate` | `scope`, `method`, `variables`, `include_vif`, `include_pca`, `max_scores` | PCA score cap `10–1000` |
| `GET` | `/api/v1/eda/temporal` | `scope`, `variable`, `granularity`, `max_lag`, `start_date`, `end_date`, `daily_offset`, `daily_limit` | Daily rows paginated (`1–366`) |
| `GET` | `/api/v1/eda/geospatial` | `level`, `metric`, `include_morans_i`, `include_resolution_comparison`, `permutations`, `offset`, `limit` | Ward records paginated (`1–141`), `permutations` `49–999` |
| `GET` | `/api/v1/eda/anomalies` | `scope`, `variable`, `method`, `iqr_multiplier`, `z_threshold`, `mad_threshold`, `min_consensus_methods`, `start_date`, `end_date`, `offset`, `limit` | Anomaly records paginated (`1–200`) |
| `GET` | `/api/v1/eda/hypothesis-tests` | `weather_scope` | Cached per scope |
| `GET` | `/api/v1/eda/quality-intelligence` | — | Cached across all 11 datasets |

---

## 3. Caching & Concurrency Design

- Implemented `_BoundedEdaCache` in `backend/app/services/eda_service.py` using `collections.OrderedDict` + `threading.RLock()` (`maxsize = 128`).
- **Cache Key:** `(warehouse_mtime_ns, warehouse_size_bytes, endpoint_name, *normalized_params)` — guarantees every parameter change hits a unique key and automatically invalidates if `data/warehouses/urbanpulse.duckdb` is rebuilt or updated.
- **Safety:** Computation executes outside the lock; only successful valid responses are cached (invalid requests and exceptions are never stored); `clear_eda_cache()` and `get_eda_cache_stats()` expose manual reset and observability.
- **Non-blocking Execution:** All endpoints are synchronous `def` handlers executed in FastAPI's AnyIO worker threadpool without introducing fake `async` wrappers over synchronous DuckDB/GeoPandas/Rasterio reads.
- **Database Access:** Strictly reuses existing read-only DuckDB access (`read_only=True`) and `SCOPE_ALLOWLIST` — zero competing DB managers and zero raw SQL interpolation.

---

## 4. Compatibility & Security Guarantees

- All 34 existing M1 routes, `X-Request-ID` middleware, CORS middleware, structured JSON logging, and sanitized global exception handling remain intact.
- Validation exceptions (`UnsupportedScopeError`, `InvalidColumnError`, `NonNumericColumnError`, `ValueError`) return HTTP `400`; query bound violations return HTTP `422`; missing warehouse files return HTTP `503` without leaking filesystem paths or Python tracebacks.
- Provenance (`HISTORICAL`, `MODEL_PREDICTED`, `REAL_OBSERVED`) and `NULL` values (`road_length_km`, `waterway_length_km`, unavailable/partial `registry_quality_score`) are preserved verbatim across JSON serialization.
