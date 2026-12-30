# Module 7 — Public Transport Demand Forecasting: Read-Only Data Audit & Feasibility Report

**Audit Date:** `2026-12-24`  
**Audit Mode:** Read-Only (zero source code, `.env`, dataset, or M1–M6 modifications; nothing downloaded, committed, or pushed)  
**Target Output:** `docs/M7_DATA_FEASIBILITY_REPORT.md`

---

## 1. Reusable Existing UrbanPulse AI Architecture

Inspecting M1–M6 confirms the following production-tested components can be directly reused for Module 7 without altering M1–M6:

- **Ingestion & Provenance (`src/urbanpulse/ingestion/`, `src/urbanpulse/common/provenance.py`)**: `fetch_json_with_retry()` (rate-limit-aware retries), `DataType` enum (`REAL_OBSERVED`, `BENCHMARK_CITY`, `SCHEDULED`, `MODEL_PREDICTED`), SHA-256 manifests, and DuckDB view registration (`register_duckdb_view` / `register_duckdb_geo_view`).
- **Forecasting & Leakage-Safe Pipeline (`src/urbanpulse/traffic/`, `src/urbanpulse/air_quality/`)**: Chronological `train / val / test` splitting (`70 / 15 / 15`), train-only scalers/imputers, causal lag & rolling features (`<= t`), calendar/cyclical encodings (`hour`, `day_of_week`, `is_weekend`), multi-horizon targets (`1h, 3h, 6h, 12h, 24h`), Persistence / Historical Average / Seasonal-Naive baselines, Ridge / Random Forest / HistGradientBoosting models, validation-calibrated 80% conformal intervals, and SHA-256 `.joblib` model loading.
- **Geospatial & Warehouse (`data/warehouses/urbanpulse.duckdb`, `data/raw/geospatial/osm/eastern-zone-latest.osm.pbf`)**: `141` KMC wards (`186.573 km²`), `195` H3 Res 7, `1,365` H3 Res 8, `33,881` Kolkata road segments, and the local Geofabrik PBF already on disk.
- **API & Dashboard (`backend/app/api/{traffic,aq_forecast}.py`, `frontend/src/`)**: Versioned `/api/v1/` FastAPI routers with Pydantic v2 schemas, `lru_cache` artifact loading, and React 18 + TypeScript + Leaflet + Recharts dashboards with explicit `BENCHMARK_CITY` vs. `Kolkata` badges.

---

## 2. Kolkata Public Transport Data Availability Audit

| Source & URL | Owner & License | Data Actually Available | Coverage & Granularity | Classification |
| --- | --- | --- | --- | --- |
| **Metro Railway Kolkata (`https://mtp.indianrailways.gov.in`) & KMRC (`https://kmrc.in`)** | Indian Railways / KMRC (Govt. of India) | Press releases, festival/annual cumulative ridership totals, train timings, and fare tables. **No open station-level hourly or daily ridership CSV/API.** | Kolkata Metro corridors; aggregate press milestones only | `UNAVAILABLE` *(granularity)* / `REQUIRES_FORMAL_REQUEST` *(RTI to PIO, Metro Railway Kolkata)* |
| **Open Government Data India (`https://data.gov.in`) & PIB Parliamentary Replies** | MoRTH / Indian Railways (`GODL`) | Macro annual financial/revenue/operational aggregates. Zero hourly or station-level passenger entry/exit series. | Annual / macro network level | `UNAVAILABLE` *(for demand forecasting)* |
| **WBTC (`https://wbtconline.in`)** | West Bengal Transport Corp. | HTML/tabular lists of bus route endpoints and major stoppages. **No official static or real-time GTFS feed (`stops.txt`, `stop_times.txt`) and no boarding/alighting passenger counts.** | Kolkata / Howrah bus routes (static text) | `UNAVAILABLE` *(no GTFS, no ridership)* |
| **OpenStreetMap / Local Geofabrik PBF (`data/raw/geospatial/osm/eastern-zone-latest.osm.pbf`)** | OpenStreetMap Contributors (`ODbL`) | **Independently verified locally** in Kolkata bbox (`88.20, 22.40, 88.50, 22.72`): **`505`** `highway=bus_stop` points, **`385`** `subway` nodes, **`955`** `public_transport` nodes. **Zero passenger ridership counts.** | Spatial infrastructure points (`INFRASTRUCTURE` / `REAL_OBSERVED` geometry only) | `AVAILABLE` *(infrastructure only, NOT passenger demand)* |

**Critical Epistemic Finding:** Kolkata has **zero** open, machine-readable, hourly or daily passenger ridership observations. Schedules, route lists, and OSM bus/metro stop counts are **infrastructure/supply data**, not passenger demand.

---

## 3. Benchmark-City Alternative Audit — NYC MTA Subway Hourly Ridership

Live read-only probes against New York State Open Data (`https://data.ny.gov`, Socrata API) confirmed **full unauthenticated access (HTTP `200`, no API key required)**:

| Attribute | Verified Details |
| --- | --- |
| **Datasets & Socrata IDs** | 1. **`MTA Subway Hourly Ridership: 2020–2024`** (`wujg-7c2s`) — verified live max timestamp `2024-12-31T23:00:00.000`<br>2. **`MTA Subway Hourly Ridership: Beginning 2025`** (`5wq4-mkjj`) — verified live max timestamp `2026-12-16T23:00:00.000` |
| **API Endpoints** | `https://data.ny.gov/resource/wujg-7c2s.json` and `https://data.ny.gov/resource/5wq4-mkjj.json` (SoQL `$limit`, `$where`, `$order`; Socrata app token optional) |
| **Owner & License** | Metropolitan Transportation Authority (MTA) via NY State Open Data (`Public Domain / NY Open Data Terms of Use`, free commercial/non-commercial analytics & redistribution) |
| **Provenance Tag** | **`BENCHMARK_CITY`** (`city_id = new_york_city`, strictly distinguished from Kolkata) |
| **Exact Verified Fields (12)** | `transit_timestamp` (hourly local), `transit_mode`, `station_complex_id`, `station_complex`, `borough`, `payment_method`, `fare_class_category`, `ridership` (turnstile entries), `transfers`, `latitude`, `longitude`, `georeference` |
| **Spatial & Temporal Resolution** | Station-complex level (`~428` NYC subway complexes with exact WGS84 coordinates) at **1-hour resolution** spanning `2020`–`Dec 2026` |
| **Optional Complementary Weather** | Open-Meteo Historical Weather API (ERA5, `CC BY 4.0`, no key) for NYC (`40.7128°N, -74.0060°W`) matching the exact ridership window |

*(Secondary reference: TfL NUMBAT `https://crowding.data.tfl.gov.uk/` provides 15-minute typical-day snapshots rather than continuous multi-year calendar time series, making NYC MTA substantially stronger for continuous 1h–24h forecasting.)*

---

## 4. Modeling Feasibility Assessment (NYC MTA Benchmark)

To keep training fast and memory-safe on a CPU-first Windows laptop, ingesting **12–24 continuous months** (e.g., `2025-01-01` to `2026-12-16` from `5wq4-mkjj`, or `2024-01-01` to `2024-12-31` from `wujg-7c2s`) aggregated across `fare_class_category` / `payment_method` to `(station_complex_id, transit_timestamp)` for either the **top-25/50 high-volume complexes or all complexes** yields ~`8,760`–`17,520` hourly steps per station:

- **Supported Horizons**: **`1h`, `3h`, `6h`, `12h`, and `24h`** (unlike M4's 31-day CAMS window where `24h` was unsupported, `>= 1` year of continuous hourly data provides `365+` daily cycles and `52+` weekly cycles!).
- **Supported Analyses & Features**:
  - Station-level hourly & daily demand forecasting, peak/off-peak (AM/PM rush) stratification, weekday vs. weekend/US-holiday regimes.
  - Causal lags (`1h, 2h, 3h, 6h, 12h, 24h, 48h, 168h`), rolling mean/std (`3h, 12h, 24h, 168h`), cyclical hour/weekday encodings, and NYC ERA5 weather covariates (`temperature_2m`, `precipitation`, `wind_speed_10m`).
- **Baselines & ML Models**:
  - Baselines: `Persistence`, `Historical Average` (train-only), `24h Seasonal Naive`, and `168h (Weekly) Seasonal Naive` (crucial for transit commuter periodicity).
  - ML Models: `Ridge Regression`, `Random Forest`, and `HistGradientBoostingRegressor` with strictly chronological splits (`70/15/15`), validation-calibrated 80% conformal intervals, and `MAE`, `RMSE`, `R²`, `sMAPE`, and `Peak-Hour RMSE`.

---

## 5. Evaluation of Scenarios A, B, and C

- **Scenario A — Kolkata passenger-demand forecasting using local observations**: **`NOT FEASIBLE (BLOCKED)`**. Zero hourly/daily Kolkata Metro or WBTC ridership datasets exist publicly.
- **Scenario B — Kolkata transport accessibility & service-frequency intelligence**: **`PARTIALLY FEASIBLE (INFRASTRUCTURE ONLY)`**. Local Geofabrik PBF (`505` bus stops, `385` subway points) supports ward/H3 stop-density accessibility mapping, but **no official WBTC GTFS schedule or frequency exists**, and zero passenger demand can be forecast.
- **Scenario C — Dual-Track Architecture (`RECOMMENDED`)**:
  1. **Primary Forecasting Track (`BENCHMARK_CITY = new_york_city`)**: Build genuine multi-horizon (`1h, 3h, 6h, 12h, 24h`) hourly station-complex demand forecasting using **NYC MTA Subway Hourly Ridership** (`5wq4-mkjj` + NYC ERA5 weather), clearly labeled `BENCHMARK_CITY`.
  2. **Secondary Kolkata Context Track (`REAL_OBSERVED` Infrastructure Only)**: Extract Kolkata's `505` bus stops & `385` subway nodes from the local Geofabrik PBF onto the `141` KMC wards / `1,365` H3 Res 8 cells as **transit stop accessibility**, with explicit `UNAVAILABLE` disclosure for Kolkata passenger demand and GTFS schedules.

---

## 6. Proposed M7 Architecture, Risks & Exact Next Step

1. **Ingestion (`src/urbanpulse/transit/ingestion.py`)**: SoQL-filtered Socrata downloader aggregating hourly ridership by `(station_complex_id, transit_timestamp)` for a documented multi-month/1-year subset + NYC ERA5 weather + Kolkata OSM transit stop extraction from local PBF.
2. **Preprocessing & Features (`preprocessing.py`, `features.py`)**: Chronological `70/15/15` split, causal lags (`1h..168h`), calendar/holiday flags, weather alignment, DuckDB views (`mta_subway_hourly_ridership`, `kolkata_transit_stops`).
3. **Baselines, ML & Evaluation (`baselines.py`, `models.py`, `evaluation.py`)**: Compare `168h Seasonal Naive` & `24h Seasonal Naive` vs. `Ridge` & `HistGradientBoostingRegressor` on untouched test set (`MAE`, `RMSE`, `sMAPE`, peak vs. off-peak).
4. **API & Dashboard (`/api/v1/transit/*`, `TransitDemand.tsx`)**: Station selector + Leaflet map (NYC complexes vs. Kolkata stop-accessibility toggle), actual-vs-predicted hourly chart, horizon selector (`1h–24h`), and explicit `BENCHMARK_CITY` badge.
5. **Key Risks**: Socrata query throttling on large pulls (mitigated via server-side SoQL `$group` aggregation by station-hour and monthly chunking); over-interpreting `BENCHMARK_CITY` NYC patterns as Kolkata travel behavior (mitigated via strict UI/API city badges).

### Exact Next Implementation Step
Upon your authorization, proceed to **M7 Stage 2 (Transit Data Engineering)**: implement `src/urbanpulse/transit/` to ingest a 12-month NYC MTA hourly station-complex subset (`5wq4-mkjj`, `2025-01-01` to `2025-12-31`) + NYC ERA5 weather + Kolkata OSM transit stop infrastructure from the local PBF.
