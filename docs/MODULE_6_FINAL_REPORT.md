# Module 6 — Road Accident Hotspot Detection: Final Integration & Independent Audit Report

**Audit Date:** `2026-12-24`  
**Final Status:** **`PARTIAL`** *(Data-engineering, EDA, modelling, evaluation, FastAPI, and React infrastructure are complete and verified; live Kolkata accident hotspot detection and road-risk scoring are blocked under `CASE_C_INSUFFICIENT_DATA` due to missing geocoded accident records and missing OSM road network.)*

---

## 1. Implemented Functionality (M6.1–M6.8)

- **M6.1 Data Audit ([MODULE_6_DATA_AUDIT.md](MODULE_6_DATA_AUDIT.md))**: Read-only audit of disk, DuckDB warehouse, and external sources; recommended `Option C` (more data required).
- **M6.2 Data Engineering (`src/urbanpulse/accidents/{ingestion,spatial_mapping,data_engineering}.py`)**: Timestamp standardization (`UTC` / `Asia/Kolkata`), `EPSG:4326` coordinate & `(0,0)` sentinel validation, deterministic deduplication, ward/H3 mapping, `EPSG:32645` road-network/intersection aggregation, hourly ERA5 weather alignment, and 4 DuckDB views (`kolkata_accident_observations`, `kolkata_accident_ward_summary`, `kolkata_accident_h3_res7`, `kolkata_accident_h3_res8`).
- **M6.3 Exploratory Analysis (`src/urbanpulse/accidents/exploratory.py`)**: Temporal/severity summaries, 2D Gaussian KDE (`EPSG:32645`), Global Moran's I, Local Getis-Ord $G_i^*$, ward-area Moran's I (`0.2887`, `z = 6.3982`, `p = 0.005`, `CLUSTERED`), 2024 ERA5 weather-hazard context (`1,836` wet hours / `8,784` h), and 2 honest SVG diagnostics.
- **M6.4 Modelling Infrastructure (`src/urbanpulse/accidents/modelling.py`)**: Deterministic regime selector (`CASE_A_HOTSPOT_DETECTION`, `CASE_B_RELATIVE_ROAD_RISK`, `CASE_C_INSUFFICIENT_DATA`). Selects `CASE_C_INSUFFICIENT_DATA` for Kolkata (`141` wards, `1,365` H3 Res 8 cells with `100% NULL` scores).
- **M6.5 Evaluation & Explainability (`src/urbanpulse/accidents/evaluation.py`)**: Benjamini-Hochberg FDR multiple-testing correction, aggregation conservation, Spearman weight-sensitivity stability, and `NULL` semantics verification (`NOT_APPLICABLE_NO_LABELS`).
- **M6.6 FastAPI Integration (`backend/app/{api,schemas,services}/accidents*.py`)**: 10 cached, typed endpoints under `/api/v1/accidents/*`.
- **M6.7 React Dashboard (`frontend/src/pages/AccidentIntelligence.tsx`, `frontend/src/types/accidents.ts`)**: Honest `CASE_C_INSUFFICIENT_DATA` dashboard with Leaflet ward/H3 switcher (`141` / `195` / `1,365`), `NULL` zone diagnostics, coverage bars, and 2024 ERA5 weather-hazard context chart.

---

## 2. Actual Datasets, Provenance & Coverage

| Dataset | Source & License | Coverage & Resolution | Status |
| --- | --- | --- | --- |
| **Kolkata KMC Wards** | DataMeet Municipal Spatial Data (Community Open) | `141` wards (`186.573 km²`), `EPSG:4326` / `EPSG:32645` | `AVAILABLE` |
| **Kolkata H3 Grids** | Derived from KMC Wards (`h3` v4) | `195` Res 7, `1,365` Res 8, `EPSG:4326` | `AVAILABLE` (road/accident cols `NULL`) |
| **2024 Hourly Weather** | Open-Meteo / ECMWF ERA5 (`CC BY 4.0`) | `8,784` h (`2024-01-01` to `2024-12-31`), single ~`25 km` cell | `AVAILABLE_CONTEXT_ONLY` |
| **Kolkata Road Network** | OpenStreetMap (`ODbL`) | `0` rows (`100% NULL` across wards & H3) | `UNAVAILABLE` |
| **Historical Road Accidents** | MoRTH / NCRB (`GODL` city totals only) | `0` geocoded/timestamped rows | `UNAVAILABLE` |
| **M3 `metr_la` Traffic** | Caltrans PeMS / DCRNN (`CC BY 4.0`) | Los Angeles County, USA (2012, `207` sensors) | `EXCLUDED` (out-of-city) |

---

## 3. Detection / Risk Methodology & Evaluation Results

- **Selected Regime**: `CASE_C_INSUFFICIENT_DATA` (`accidents_available = False`, `roads_available = False`, `supervised_ml_feasible = False`).
- **Independent Verification**:
  - `kolkata_accident_observations`: `0` rows.
  - `kolkata_accident_modelling_wards`: `141` rows, `area_km2` sum = `186.573 km²`, `hotspot_z_score` = `141/141 NULL`, `relative_road_risk_index` = `141/141 NULL`.
  - `kolkata_accident_modelling_h3_res8`: `1,365` rows, `hotspot_z_score` = `1,365/1,365 NULL`.
  - `supervised_model_evaluation`: `NOT_APPLICABLE_NO_LABELS` (zero fabricated accuracy/AUC metrics).

---

## 4. Verification Results

- **Backend**:
  - `ruff check src backend tests`: `All checks passed!`
  - `mypy src backend`: `Success: no issues found in 107 source files`
  - `pip check`: `No broken requirements found.`
  - `pytest -q`: `190 passed, 1 warning in 304.57s` (all M1–M6 unit & integration tests)
- **Frontend**:
  - `npm --prefix frontend test`: `6` test files, `23` tests passed
  - `npm --prefix frontend run typecheck` (`tsc --noEmit`): Passed (exit `0`)
  - `npm --prefix frontend run build` (`vite build`): Passed (exit `0`)
- **Live Browser QA (`1440×900` desktop & `390×844` mobile)**:
  - `0` console errors, `0` HTTP `>= 400` errors, `0` mobile horizontal overflow.
  - Verified `Wards (141)` -> `H3 Res 7 (195)` -> `H3 Res 8 (1,365)` map switching, `Unavailable (NULL)` zone diagnostics, 2024 ERA5 weather chart, and M5 `Flood Susceptibility` / `Overview` regressions.
  - Fixed minor desktop KPI text clipping on `CASE_C_INSUFFICIENT_DATA` (`break-all`).
- **Security & Repository**:
  - `.env` verified ignored (`.gitignore:38:.env`).
  - Secret & personal-path scan clean across all M6 files.

---

## 5. Scientific Limitations, Remaining Work & Final Status

- **Scientific Limitations**: No geocoded Kolkata accident records or OSM road-network geometries exist locally; single-point ERA5 weather has zero spatial variation across wards; M3 `metr_la` cannot be transferred to Kolkata.
- **Remaining Work to Unlock Hotspot Detection / Road-Risk Scoring**:
  1. **Option A (Historical Hotspots)**: Ingest genuine geocoded crash records (or an explicitly labeled `BENCHMARK_CITY` such as NYC Motor Vehicle Collisions / UK STATS19).
  2. **Option B (Kolkata Road-Risk Exposure Index)**: Ingest Geofabrik Eastern Zone OSM (`eastern-zone-latest.osm.pbf`) to populate `kolkata_roads` and intersections.
- **Final Status**: **`PARTIAL`** — Ready for publication as an honest, verified `CASE_C_INSUFFICIENT_DATA` engineering, API, and dashboard release (never claiming live Kolkata accident hotspot detection).
