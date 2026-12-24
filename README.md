# UrbanPulse AI

**Predictive Urban Intelligence and Geospatial Analytics Platform**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-REST%20API-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![DuckDB](https://img.shields.io/badge/DuckDB-Analytical%20Warehouse-FFF000?logo=duckdb&logoColor=black)](https://duckdb.org/)
[![React 18](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5%20Strict-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-2563EB.svg)](LICENSE)
[![Status](https://img.shields.io/badge/Completed-Modules%201%E2%80%935%20%7C%20M6%20Partial-15803D)](docs/MODULE_6_FINAL_REPORT.md)

UrbanPulse AI is a modular, CPU-first urban data engineering, geospatial analytics, exploratory intelligence, traffic forecasting, Kolkata air-quality forecasting, flood susceptibility, and road-accident readiness platform designed to operate as a reproducible analytical foundation for city-scale decision support. Built with **Kolkata, India** as its primary study city and architected for multi-city extensibility, the repository currently delivers **Module 1 (Urban Data Engineering)**, **Module 2 (Exploratory Data Intelligence)**, **Module 3 (Traffic Congestion Forecasting on METR-LA Benchmark)**, **Module 4 (Kolkata Air Quality Forecasting · M4.9 `PARTIAL` Ground-Truth Validation)**, **Module 5 (Kolkata Urban Flood Susceptibility Mapping · `RULE_BASED_INDEX`)**, and **Module 6 (Road Accident Intelligence · `PARTIAL` · `CASE_C_INSUFFICIENT_DATA`)** — backed by a DuckDB warehouse, a **77-route** FastAPI service, and an **11-page** interactive React + TypeScript + Leaflet + Recharts command centre.

**Repository**: [https://github.com/BankaiBash/UrbanPulse-AI](https://github.com/BankaiBash/UrbanPulse-AI)  
**Target Environment**: Windows 11 · Python 3.12+ *(verified locally on Python `3.13.6`)* · Node.js 20+ *(verified on `v25.9.0`)* · CPU-first (no GPU required)

---

## Table of Contents

- [Project Overview](#project-overview)
- [System Architecture](#system-architecture)
- [Completed Modules (Modules 1 & 2)](#completed-modules-modules-1--2)
- [Datasets & Data Provenance](#datasets--data-provenance)
- [Verified Analytical Findings](#verified-analytical-findings)
- [Technology Stack](#technology-stack)
- [Installation, Execution & Reproducing the Analytical Datasets](#installation-execution--reproducing-the-analytical-datasets)
- [API Reference](#api-reference)
- [Testing & Validation](#testing--validation)
- [Dashboard Screenshots](#dashboard-screenshots)
- [Current Limitations & Future Roadmap](#current-limitations--future-roadmap)
- [Documentation Index](#documentation-index)
- [License & Acknowledgements](#license--acknowledgements)

---

## Project Overview

Urban planning and environmental risk analysis require unifying heterogeneous data streams — hourly meteorological series, atmospheric composition estimates, municipal polygon boundaries, digital elevation rasters, and hierarchical spatial grids — while preserving strict statistical validity and data lineage. Most analytical prototypes fail in practice by collapsing missing data into zeros, mixing incompatible data scopes, ignoring spatial or temporal autocorrelation, or fabricating synthetic observations where public feeds are unavailable.

UrbanPulse AI addresses these problems through a disciplined, staged engineering architecture:

1. **Primary Study City — Kolkata, West Bengal, India** (`configs/cities/kolkata.yaml`, `EPSG:4326` / `EPSG:32645`, `Asia/Kolkata`): Chosen for its high urban density, pronounced tropical monsoon seasonality, low-lying Hooghly levee and East Kolkata Wetlands topography, and severe winter boundary-layer pollution dynamics.
2. **Multi-City Benchmark Architecture (Planned for Future ML Modules)**: Rather than inventing synthetic Kolkata feeds where credible public telemetry does not exist (such as continuous road-loop traffic speeds, geocoded street crash logs, or hourly transit ridership), the architecture uses declarative city registries so future Modules 3, 6, and 7 can incorporate verified public benchmark datasets (e.g., `METR-LA` / `PEMS-BAY`, `NYC Motor Vehicle Collisions` / `UK STATS19`, `NYC MTA`) with explicit city and provenance badges.
3. **Staged Delivery & Epistemic Integrity**:
   - **Implemented & Verified**: Module 1 (`M1.1–M1.7`), Module 2 (`M2.1–M2.9`), Module 3 (`M3.1–M3.10`), Module 4 (`M4.1–M4.9`, M4.9 ground-truth validation `PARTIAL`), Module 5 (`M5.1–M5.8`, transparent `RULE_BASED_INDEX`), and Module 6 (`M6.1–M6.8`, **`PARTIAL`** · `CASE_C_INSUFFICIENT_DATA` engineering/API/dashboard infrastructure).
   - **Planned (Not Yet Implemented)**: Modules 7–11 (transit demand, full SHAP explainability, what-if simulation, tool-grounded assistant, MLOps/deployment).
   - **Non-Negotiable Rules**: Zero fabricated metrics, explicit epistemic provenance (`REAL_OBSERVED`, `HISTORICAL`, `MODEL_PREDICTED`, `SIMULATED`, `BENCHMARK_CITY`), strict `NULL` preservation for unavailable datasets, and non-destructive anomaly flagging (`"Statistical Anomaly (Inspect)"`).

---

## System Architecture

### 1. Implemented Platform Architecture

The diagram below depicts the **currently implemented** Modules 1–2 stack. Planned predictive modules (Modules 3–11) are isolated in a clearly separated dashed future block.

```mermaid
flowchart TB
    subgraph S1["A. Data Sources"]
        DS_ERA5["Open-Meteo ERA5<br/>Historical Weather (HISTORICAL)<br/>Jan 2025 Pilot & Full-Year 2024"]
        DS_CAMS["Open-Meteo / ECMWF CAMS<br/>Air Quality Model (MODEL_PREDICTED)<br/>Jan 2025 (~45 km grid)"]
        DS_DEM["Copernicus DEM GLO-30 COG<br/>Elevation Raster (REAL_OBSERVED)<br/>~30 m Digital Surface Model"]
        DS_WARDS["DataMeet KMC Boundaries<br/>141 Legacy Ward Polygons<br/>(REAL_OBSERVED)"]
        DS_OSM["OpenStreetMap (Overpass)<br/>Roads & Waterways<br/>Status: UNAVAILABLE"]
        DS_OPENAQ["OpenAQ API v3<br/>Ground Stations<br/>Status: PENDING_CREDENTIALS"]
        DS_METRLA["METR-LA Benchmark (Los Angeles)<br/>Zenodo 5146275 + DCRNN (BENCHMARK_CITY)<br/>207 Sensors · 7.09M Observations"]
    end

    subgraph S2["B. Data Engineering & Traffic ML (src/urbanpulse)"]
        DE_ING["Ingestion Clients<br/>Retry, Throttling, SHA-256 Manifests"]
        DE_VAL["Validation & Normalization<br/>Schema, Timestamps, Bounds, Provenance"]
        DE_GEO["Geospatial Processing<br/>CRS Reprojection, Ward Geometry Audit"]
        DE_RAST["Raster Processing (Rasterio)<br/>Elevation Clipping, Slope Derivation, Zonal Stats"]
        DE_H3["H3 Spatial Indexing (v4)<br/>Res 7 (195) & Res 8 (1,365) + Ward Intersections"]
        DE_TRAF["Traffic Pipeline (M3.1–M3.6)<br/>70/15/15 Splits · 35 Causal Features<br/>Baselines + RF + HistGB + SHA-256 Artifacts"]
        DE_PARQ["Immutable Raw / Processed / Curated<br/>Parquet, GeoParquet & Quality Metadata"]
    end

    subgraph S3["C. Analytical Warehouse (DuckDB)"]
        WH_DB["urbanpulse.duckdb<br/>Unified Analytical Views"]
        WH_META["dataset_registry · ingestion_runs<br/>data_quality_results"]
        WH_NULL["NULL-Preserving Semantics<br/>Unavailable OSM = NULL (never 0.0)<br/>Unavailable Quality Score = NULL"]
    end

    subgraph S4["D. Backend Services & REST API (FastAPI)"]
        BE_EDA["EDA Engine (src/urbanpulse/eda)<br/>Univariate, Bivariate, Multivariate (VIF/PCA),<br/>Temporal (ACF/Seasons), Spatial (Moran's I),<br/>Consensus Anomalies & Quality Intel"]
        BE_SVC["Warehouse & EDA Services<br/>Read-Only DuckDB, Parameterized SQL,<br/>Bounded LRU Cache (maxsize=128)"]
        BE_API["FastAPI + Pydantic v2<br/>51 Unique Routes (34 M1 + 9 EDA + 8 Traffic)<br/>X-Request-ID & Validation"]
    end

    subgraph S5["E. Frontend Application (React + TypeScript)"]
        FE_CORE["React 18 · TypeScript 5 (Strict) · Vite 5<br/>Tailwind CSS 3 · Lazy Code-Splitting<br/>AbortController API Client"]
        FE_VIZ["Recharts (Statistical & Time-Series Charts)<br/>Leaflet (Ward, H3 & Sensor Maps)"]
    end

    subgraph S6["F. User-Facing Dashboard (8 Pages)"]
        UI_OV["Overview Dashboard"]
        UI_GEO["Geospatial Intelligence"]
        UI_WX["Weather Intelligence"]
        UI_AQ["Air Quality Intelligence"]
        UI_EXP["Data Explorer"]
        UI_QL["Data Quality & Lineage"]
        UI_EDI["Exploratory Intelligence (5 Tabs)<br/>Distributions · Relationships · Temporal<br/>Spatial EDI · Anomalies & Quality"]
        UI_TRF["Traffic Intelligence (M3.8)<br/>LA Sensor Map · Backtest Forecast · Comparison"]
    end

    subgraph S7["FUTURE DEVELOPMENT — Planned Modules 4–11 (Not Yet Implemented)"]
        FUT_ML["Predictive Models (M4–M7)<br/>AQI · Flood · Accidents · Transit"]
        FUT_XAI["Explainable AI (M8) · What-If Simulator (M9)<br/>Tool-Grounded Assistant (M10) · MLOps (M11)"]
    end

    DS_ERA5 --> DE_ING
    DS_CAMS --> DE_ING
    DS_OPENAQ -.->|"Awaiting OPENAQ_API_KEY"| DE_ING
    DS_METRLA --> DE_TRAF
    DS_WARDS --> DE_GEO
    DS_DEM --> DE_RAST
    DS_OSM -.->|"Overpass Timeout -> NULL"| DE_GEO

    DE_ING --> DE_VAL --> DE_PARQ
    DE_GEO --> DE_H3 --> DE_PARQ
    DE_RAST --> DE_H3
    DE_TRAF --> DE_PARQ

    DE_PARQ --> WH_DB
    DE_VAL --> WH_META
    WH_DB --- WH_NULL
    WH_META --- WH_NULL

    WH_DB -->|"Read-Only SQL"| BE_EDA
    WH_META -->|"Read-Only SQL"| BE_EDA
    WH_DB -->|"Read-Only SQL"| BE_SVC
    BE_EDA --> BE_SVC --> BE_API

    BE_API -->|"JSON / GeoJSON over HTTP"| FE_CORE
    FE_CORE --> FE_VIZ
    FE_VIZ --> UI_OV
    FE_VIZ --> UI_GEO
    FE_VIZ --> UI_WX
    FE_VIZ --> UI_AQ
    FE_VIZ --> UI_EXP
    FE_VIZ --> UI_QL
    FE_VIZ --> UI_EDI
    FE_VIZ --> UI_TRF

    WH_DB -.->|"Planned Chronological &<br/>Spatial Block Features"| FUT_ML
    FUT_ML -.-> FUT_XAI

    style S7 stroke-dasharray: 6 4,fill:#f8fafc,stroke:#94a3b8
```

### 2. End-to-End Analytical Workflow

```mermaid
flowchart LR
    A["Raw Data<br/>(Immutable + SHA-256)"] --> B["Ingestion<br/>(Open-Meteo / DataMeet / DEM)"]
    B --> C["Validation<br/>(Schema, Bounds, Coords)"]
    C --> D["Transformation<br/>(UTC/IST, Provenance, Flags)"]
    D --> E["Geospatial Processing<br/>(Wards, Slope, H3 Res 7 & 8)"]
    E --> F["DuckDB Warehouse<br/>(Views + Registry + NULLs)"]
    F --> G["EDA Engine<br/>(SciPy, Sklearn, Moran's I)"]
    G --> H["FastAPI<br/>(43 Routes + LRU Cache)"]
    H --> I["React Dashboard<br/>(7 Pages / 11 Views)"]
    I --> J["User Insights<br/>(Honest Provenance & Caveats)"]
```

### 3. Repository Structure

```text
UrbanPulse-AI/
├── configs/cities/kolkata.yaml         # Declarative city bounds, CRS (EPSG:4326 / EPSG:32645), timezone
├── data/                               # Local gitignored data lake & warehouse (preserved via .gitkeep)
│   ├── raw/                            # Immutable source payloads + SHA-256 manifests
│   ├── processed/                      # Validated Parquet, GeoParquet & Copernicus slope GeoTIFF
│   ├── curated/                        # Curated weather observations + H3 Res 7/8 grids & ward joins
│   ├── cache/                          # Local compute/HTTP cache
│   └── warehouses/urbanpulse.duckdb    # Unified analytical DuckDB database
├── src/urbanpulse/
│   ├── common/                         # CityConfig loader, JSON logger (run_id + secret redaction), provenance
│   ├── data_engineering/               # Module 1 schemas, validators, quality scoring, reproducible pipeline
│   ├── ingestion/                      # Open-Meteo ERA5 & OpenAQ v3 clients (retry, throttle, idempotent)
│   ├── geospatial/                     # DataMeet KMC wards, OSM Overpass client, Copernicus GLO-30, H3 Res 7/8
│   ├── warehouse/                      # DuckDB warehouse builder, dataset registry, parameterized queries, lag utils
│   └── eda/                            # Module 2 EDA engine (stats, uni/bi/multivariate, temporal, spatial, anomalies, quality)
├── backend/app/                        # FastAPI app: schemas, warehouse & cached EDA services, 43 routes
├── frontend/                           # React 18 + TypeScript 5 + Vite 5 + Tailwind 3 + Recharts + Leaflet
├── scripts/                            # Reproducible CLI runners (ingestion, geospatial, pipeline, warehouse)
├── tests/                              # 110 Pytest unit & real-warehouse integration tests
├── docs/                               # Architecture specs, dataset research, API reference, M1 & M2 reports
├── requirements.txt                    # Pinned compatible Python dependencies
├── requirements-lock.txt               # Exact verified Python environment freeze
├── pyproject.toml                      # Project metadata, Pytest, Ruff & MyPy configuration
└── LICENSE                             # MIT License (code & docs) + third-party data notice
```

---

## Completed Modules (Modules 1 & 2)

### Module 1 — Urban Data Engineering (`M1.1–M1.7` · Complete & Verified)

| Stage | Scope | Implemented Functionality & Engineering Value |
| --- | --- | --- |
| **M1.1** | Backend Foundation & Configuration | Modular FastAPI + Pydantic Settings v2 configuration, declarative multi-city registry (`kolkata.yaml`), structured JSON logging with `run_id` and secret redaction, automatic data directory provisioning, and `/api/v1/health` + `/api/v1/config/*` endpoints. |
| **M1.2** | Weather & Air Quality Ingestion | Reusable Open-Meteo ERA5 weather client (30-day January 2025 pilot, retry/timeout handling, SHA-256 raw manifests, idempotent Parquet storage) and OpenAQ v3 station/sensor discovery client that degrades gracefully to `PENDING_CREDENTIALS` when `OPENAQ_API_KEY` is unset. |
| **M1.3** | Geospatial Data Engineering | DataMeet 141 KMC ward ingestion (`186.573 km²`, explicit tracking of 1 `make_valid` geometry repair), Copernicus GLO-30 COG clipping & slope raster derivation (`1,244,160` valid pixels), H3 v4 Res 7 (`195`) & Res 8 (`1,365`) indexing with ward intersections (`340` / `815`), and Overpass OSM client preserving unavailable status honestly. |
| **M1.4** | Analytical Warehouse & Feature Prep | Unified DuckDB warehouse (`urbanpulse.duckdb`) consolidating all views, `dataset_registry`, `ingestion_runs`, and `data_quality_results`; strict `NULL` semantics for unavailable OSM lengths and quality scores; leak-free `.shift(1)` / positive-lag feature preparation utilities ready for future ML stages. |
| **M1.5** | Backend API Reliability | Consolidated 34 M1 routes with parameterized SQL, read-only DuckDB connections, `X-Request-ID` middleware, CORS settings, strict input validation (`400`/`404`/`422`/`503`), and sanitized error responses (no raw tracebacks or internal paths). |
| **M1.6** | Interactive Frontend Dashboard | React 18 + TypeScript + Vite + Tailwind CSS + Leaflet + Recharts dashboard delivering 6 live-connected pages (`Overview`, `Geospatial Intelligence`, `Weather Intelligence`, `Air Quality`, `Data Explorer`, `Data Quality & Lineage`) with honest empty/unavailable states. |
| **M1.7** | Final Integration & Release Readiness | Full M1 reproducibility, security, data integrity, Ruff/MyPy/Pytest, Vitest/build, and live browser QA verification across desktop and mobile viewports. |

### Module 2 — Exploratory Data Intelligence (`M2.1–M2.9` · Complete & Verified)

| Stage | Scope | Implemented Functionality & Engineering Value |
| --- | --- | --- |
| **M2.1** | Analytical Architecture & Inventory | Complete statistical strategy, dataset scope separation rules, provenance guardrails, and non-i.i.d. inference policy ([Plan](docs/MODULE_2_EXPLORATORY_DATA_INTELLIGENCE_PLAN.md)). |
| **M2.2** | Statistical EDA Engine | Read-only allowlisted DuckDB scope loader (`data_loader.py`), descriptive statistics (`ddof=1`, bias-corrected skewness/excess kurtosis, percentiles), Freedman–Diaconis histograms, conditional Gaussian KDE, and circular wind direction statistics (`statistics.py`). |
| **M2.3** | Univariate, Bivariate & Multivariate | Zero-inflation/constant guards, Pearson `r` with Fisher-z 95% CI, Spearman `ρ`, deterministic downsampled scatter payloads, pairwise correlation matrices, complete-case OLS Variance Inflation Factor (VIF) with intercept, and standardized deterministic PCA (`scikit-learn`). |
| **M2.4** | Temporal Intelligence | Timestamp integrity audits, 24-hour `Asia/Kolkata` diurnal profiles, paginated daily and leap-year monthly aggregations, Kolkata IMD 4-season comparisons with Kruskal–Wallis `H` (automatically suppressed on January-only scopes), gap-aware ACF (lags 1–48 h), and weekday/weekend Welch's `t`, Mann–Whitney `U`, Cohen's `d`, and rank-biserial `r`. |
| **M2.5** | Geospatial Statistics & Autocorrelation | Geometry/CRS/intersection integrity audits, ward-level and H3 Res 7/8 Copernicus terrain summaries, MAUP resolution comparison, spatial correlations, and Global Moran's I with row-standardized Queen-contiguity / H3 ring-1 weights and deterministic permutation significance (`seed=42`). |
| **M2.6** | Anomaly Detection & Quality Intelligence | Three-method consensus anomaly detector (Tukey IQR `1.5×`, Z-score `|z| > 3.0`, Modified Z-score MAD `|Mz| > 3.5`; ≥2-method consensus labeled `"Statistical Anomaly (Inspect)"`) and unified 11-dataset cross-warehouse quality profiler preserving `NULL` scores. |
| **M2.7** | EDA REST API | 9 read-only `/api/v1/eda/*` endpoints (`backend/app/api/eda.py`) backed by `_BoundedEdaCache` (thread-safe LRU `maxsize=128` keyed by parameters + DuckDB file fingerprint), strict bounds validation, and bounded pagination (43 total routes). |
| **M2.8** | Interactive EDA Dashboard | Lazy-loaded `Exploratory Intelligence` page with 5 analytical tabs (`Distributions`, `Relationships`, `Temporal Intelligence`, `Spatial EDI` Leaflet choropleth, `Anomalies & Quality`), `AbortController` hook, `EdaTabErrorBoundary`, and zero `any` types. |
| **M2.9** | Final Integration & Validation | Independent `27/27` numerical audit against standalone NumPy/SciPy/GeoPandas/Rasterio code, live API latency/cache benchmarks, full quality gates, and publication of verified Kolkata findings ([M2.9 Report](docs/M2_9_FINAL_VALIDATION.md)). |

### Module 3 — Traffic Congestion Forecasting (`M3.1–M3.10` · Complete & Verified)

Built strictly on the **`BENCHMARK_CITY`** Los Angeles highway loop-detector dataset (`metr_la`, 207 sensors, 7,091,820 5-min observations, `CC BY 4.0`) because Kolkata lacks an open continuous traffic speed feed ([Module 3 Docs](docs/MODULE_3_TRAFFIC_FORECASTING.md)):

- **`M3.1–M3.3` Engineering & Leakage-Safe Features**: Checksum-verified Zenodo/DCRNN download, DuckDB registration (`metr_la_sensors`, `metr_la_observations`, `traffic_dataset_registry`), chronological `70/15/15` splitting, train-only imputers/scalers, and `35` causal features (`<= t`) with split-isolated `15m`/`30m`/`60m` targets.
- **`M3.4–M3.6` Models & Held-Out Test Evaluation**: Persistence, Historical Average, Linear Regression, `HistGradientBoostingRegressor`, and `RandomForestRegressor` (`max_samples=200,000`) selected strictly on validation RMSE and evaluated on `1,061,289–1,063,152` held-out test rows (`RandomForest` achieved lowest test RMSE: `8.9501` at 15m, `11.2813` at 30m, `14.1796` at 60m; Persistence retained lower overall MAE and congested MAE `<25 mph`).
- **`M3.7–M3.8` API & Dashboard**: `8` FastAPI endpoints under `/api/v1/traffic/*` with SHA-256 trusted model loading and `HISTORICAL_BACKTEST` tagging, paired with the lazy-loaded `Traffic Intelligence` React page (`207`-sensor Leaflet map, forecasts, comparison charts, and honest `UNAVAILABLE` state for un-ingested `pems_bay`).

### Module 4 — Kolkata Air Quality Forecasting (`M4.1–M4.9` · M4.9 Ground-Truth Validation `PARTIAL`)

Built for **Kolkata, India** using `kolkata_air_quality_cams` (`MODEL_PREDICTED`, 744h Jan 2025, ~45 km grid) aligned with `weather_observations` (`HISTORICAL`, 720h ERA5 overlap), paired with an explicit `M4.9` ground-truth audit against newly ingested OpenAQ v3 station data ([M4 Plan](docs/MODULE_4_AIR_QUALITY_FORECASTING_PLAN.md) · [M4.9 Checkpoint](docs/M4_9_FINAL_CHECKPOINT.md)):

- **`M4.2–M4.3` Data Engineering & Leakage-Safe Features**: Normalized UTC/`Asia/Kolkata` time series for `6` pollutants (`pm25`, `pm10`, `no2`, `so2`, `co`, `o3`), `35` causal features (`<= t`), chronological `521 / 111 / 112` splits, and explicit exclusion of `24h` horizon (`< 60` days coverage; `1h, 3h, 6h, 12h` supported).
- **`M4.4–M4.5` Baselines, ML Models & Uncertainty**: Persistence, Historical Average, Diurnal 24h Seasonal Naive, Ridge, Random Forest, and HistGradientBoosting (`72` SHA-256-verified `.joblib` models) with validation-calibrated 80% conformal intervals and top-10 feature importances. ML beat baselines in `3/24` tasks (`o3` `1h` `+10.67%`, `3h` `+25.41%`, `12h` `+5.47%`) and underperformed baselines in `21/24` short-window tasks.
- **`M4.6–M4.7` API & Dashboard**: `9` FastAPI endpoints under `/api/v1/aq-forecast/*` (`60` total routes) and the lazy-loaded `AQ Forecasting` React page (`AirQualityForecasting.tsx`).
- **`M4.9` Ground-Truth Validation (`PARTIAL`)**: Validated CAMS against `744` `REAL_OBSERVED` OpenAQ v3 `pm25` rows at `station_id = 8172` (`US Diplomatic Post: Kolkata`, `5.627 km` from grid, `n = 675` matched hours): `MAE = 50.3490`, `RMSE = 65.3464`, `Bias = -40.3393 µg/m³`, `Pearson r = 0.6833`, `Spearman ρ = 0.7721` ([M4.9 Validation Report](docs/M4_9_GROUND_TRUTH_VALIDATION_REPORT.md)). `16` other discovered stations and `5` pollutants had `0` Jan 2025 hourly records.

### Module 5 — Urban Flood Susceptibility Mapping (`M5.1–M5.8` · `RULE_BASED_INDEX`)

Implemented for **Kolkata, India** (`141` KMC wards, `195` H3 Res 7 cells, `1,365` H3 Res 8 cells) as a **transparent, rule-based terrain susceptibility index (`RULE_BASED_INDEX`, `0.0–1.0`) — NOT a trained flood prediction model or calibrated flood probability** ([M5 Final Report](docs/MODULE_5_FINAL_REPORT.md)):

- **Hydrological Terrain Engineering & EDA (`M5.2–M5.3`)**: Derived TPI, morphological sink depth (`mean = 2.111 m`), Laplacian curvature, and D8 TWI (`mean = 7.6499`) from `Copernicus DEM GLO-30` DSM; attached 2024 ERA5 city-wide rainfall context (`2,083.4 mm`); confirmed strong spatial clustering (Moran's I `0.59–0.74`, `p = 0.005`).
- **Rule-Based Index & Independent Evaluation (`M5.4–M5.5`)**: Combines 4 `5th–95th` percentile normalized factors (`inv_elevation 0.25`, `twi_norm 0.30`, `inv_slope 0.20`, `sink_norm 0.25`), independently verified (`max_diff = 0.0`) with exact additive factor shares (`TWI 28.02%`, `InvElev 26.11%`, `InvSlope 24.55%`, `Sink 21.32%`) and sensitivity analysis (`ρ = 0.8768–0.9994`).
- **Honest Data Limitations**: **Zero observed flood labels exist** (`observed_flood_label = 100% NULL`), and **OSM drainage (`kolkata_waterways`), roads (`kolkata_roads`), and land cover / imperviousness (`ESA WorldCover`) are `100% NULL`** (HAND is not computed).
- **API & Dashboard (`M5.6–M5.7`)**: `7` FastAPI endpoints under `/api/v1/flood/*` (`67` total routes) and the lazy-loaded `Flood Susceptibility` React page (`FloodSusceptibility.tsx`).

### Module 6 — Road Accident Intelligence (`M6.1–M6.8` · `PARTIAL` · `CASE_C_INSUFFICIENT_DATA`)

Implemented for **Kolkata, India** (`141` KMC wards, `195` H3 Res 7 cells, `1,365` H3 Res 8 cells) with **`PARTIAL`** status under **`CASE_C_INSUFFICIENT_DATA`** ([M6 Final Report](docs/MODULE_6_FINAL_REPORT.md)):

- **Honest Data Availability (`UNAVAILABLE`)**: **Zero geocoded historical accident records exist** (`kolkata_accident_observations = 0` rows; MoRTH/NCRB provides annual city totals only without coordinates) and **OSM road-network data (`kolkata_roads`) is `UNAVAILABLE` (`0` rows / `100% NULL`)**. Accordingly, **no actual accident hotspot detection, severity distribution, or road-risk prediction is claimed or fabricated**.
- **Engineering, EDA, Modelling & Evaluation Infrastructure (`M6.2–M6.5`)**: Built timestamp/coordinate validation, deterministic deduplication, `EPSG:32645` road/intersection metrics, 2D Gaussian KDE, Getis-Ord $G_i^*$, DBSCAN, Benjamini–Hochberg FDR correction, and relative road-risk exposure scoring (unit-tested on fixtures, strictly preserving `NULL` for Kolkata today; M3 `metr_la` excluded as out-of-city).
- **API & Dashboard (`M6.6–M6.7`)**: `10` cached FastAPI endpoints under `/api/v1/accidents/*` (`overview`, `coverage`, `records`, `wards`, `h3`, `hotspots`, `road-network`, `temporal`, `relationships`, `methodology`; `77` total routes) and the lazy-loaded `Accident Intelligence` React page (`AccidentIntelligence.tsx` with Leaflet Ward/H3 switcher, `NULL` diagnostics, and 2024 ERA5 weather-hazard context).

---

## Datasets & Data Provenance

### Dataset Inventory (`data/warehouses/urbanpulse.duckdb`)

| Dataset / Scope | Warehouse View | Source & Upstream License | Provenance Class | Verified Size / Coverage | Status |
| --- | --- | --- | --- | --- | --- |
| **Jan 2025 ERA5 Weather Pilot** (`pilot_jan_2025`) | `weather_observations` | Open-Meteo Historical Weather API (ECMWF ERA5, CC BY 4.0) | `HISTORICAL` | `5,760` long rows (`720` hourly timestamps × 8 vars; `2025-01-01` to `2025-01-30` IST) | `AVAILABLE` |
| **Full-Year 2024 ERA5 Weather** (`full_year_2024`) | `kolkata_weather_hourly` | Open-Meteo Historical Weather API (ECMWF ERA5, CC BY 4.0) | `HISTORICAL` | `8,784` hourly rows (leap-year 2024, 366 days, `12/12` complete months) | `AVAILABLE` |
| **Jan 2025 CAMS Air Quality** (`cams_jan_2025`) | `kolkata_air_quality_cams` | Open-Meteo Air Quality API (ECMWF Copernicus CAMS, CC BY 4.0) | `MODEL_PREDICTED` | `744` hourly rows × 9 vars (`2025-01-01` to `2025-01-31` IST) | `AVAILABLE` |
| **Kolkata Municipal Wards** (`wards`) | `kolkata_wards` | DataMeet Municipal Spatial Data (KMC GeoJSON, CC BY-SA / ODbL per upstream) | `REAL_OBSERVED` | `141` legacy KMC polygons (`186.573 km²`, 1 repaired via `make_valid`) | `AVAILABLE` |
| **Copernicus Elevation & Slope** | `kolkata_elevation` | Copernicus DEM GLO-30 COG via AWS Open Data (Copernicus DEM License) | `REAL_OBSERVED` | `1,244,160` valid ~30 m raster pixels (100% KMC coverage) | `AVAILABLE` |
| **H3 Spatial Grid Res 7** (`h3_res7`) | `kolkata_h3_res7` | Derived H3 v4 + DataMeet Wards + Copernicus GLO-30 | `REAL_OBSERVED` | `195` cells (`340` ward intersections; elevation complete, OSM lengths `NULL`) | `PARTIALLY_AVAILABLE` |
| **H3 Spatial Grid Res 8** (`h3_res8`) | `kolkata_h3_res8` | Derived H3 v4 + DataMeet Wards + Copernicus GLO-30 | `REAL_OBSERVED` | `1,365` cells (`815` ward intersections; elevation complete, OSM lengths `NULL`) | `PARTIALLY_AVAILABLE` |
| **OpenAQ Ground Air Quality** | `air_quality_observations` / `air_quality_stations` | OpenAQ API v3 (upstream provider terms / CC BY 4.0) | `REAL_OBSERVED` | `0` rows (quality score `NULL`) | `PENDING_CREDENTIALS` |
| **OSM Roads & Waterways** | `kolkata_roads` / `kolkata_waterways` | OpenStreetMap Contributors (ODbL) | `REAL_OBSERVED` | `0` rows (quality score `NULL`) | `UNAVAILABLE` |
| **METR-LA Traffic Speeds** (`metr_la`) | `metr_la_observations` / `sensors` | Caltrans PeMS / DCRNN via Zenodo 5146275 (CC BY 4.0) | `BENCHMARK_CITY` | `7,091,820` rows (`207` LA sensors, `34,260` 5-min steps; `8.08%` zero dropouts) | `AVAILABLE` |
| **PEMS-BAY Traffic Speeds** (`pems_bay`) | — | Caltrans PeMS / DCRNN via Zenodo 5146275 (CC BY 4.0) | `BENCHMARK_CITY` | `0` rows (`325` SF Bay sensors registered) | `UNAVAILABLE` |

### Availability Status Definitions

- **`AVAILABLE`**: Ingested, validated, and registered in DuckDB with verified non-zero records and intact provenance metadata.
- **`PARTIALLY_AVAILABLE`**: Spatial geometry and terrain layers are complete, but dependent OSM infrastructure columns (`road_length_km`, `waterway_length_km`) remain `NULL`; `registry_quality_score` is intentionally `NULL`.
- **`PENDING_CREDENTIALS`**: Adapter and schema are implemented, but live data ingestion requires user-supplied credentials (`OPENAQ_API_KEY`) that are not configured; `0` records and `NULL` quality score.
- **`UNAVAILABLE`**: Live extraction did not succeed (Overpass API timeouts on Kolkata's bounding box); `0` records and `NULL` quality score until an offline Geofabrik extract is ingested.

### Mandatory Data Integrity Disclosures

- **CAMS Air Quality is Model-Predicted**: `kolkata_air_quality_cams` (`MODEL_PREDICTED`) comes from ECMWF's ~45 km global atmospheric model, **not** ground-level CPCB/OpenAQ monitoring sensors.
- **OpenAQ Live Ingestion Unverified**: Ground-truth station ingestion requires a free `OPENAQ_API_KEY` in `.env` and has not been verified against live station data in this workspace.
- **OSM Roads & Waterways Unavailable (`NULL`, Not `0.0`)**: Missing road and waterway measurements remain strictly `NULL` across all H3 cells and are never coerced to zero.
- **Copernicus GLO-30 is a Digital Surface Model (DSM)**: Elevation pixels include building rooftops and tree canopy rather than bare-earth terrain (DTM), inflating apparent elevation in dense urban wards.
- **Legacy 141-Ward KMC Dataset**: Boundaries reflect the verified DataMeet 141-ward geometry (not later municipal subdivisions beyond 141 wards).
- **Coarse Gridded Weather & CAMS Resolution**: ERA5 (~25 km) and CAMS (~45 km) represent city-centroid gridded series and must never be presented as ward-level weather observations.

---

## Verified Analytical Findings

All figures below were computed directly from `data/warehouses/urbanpulse.duckdb` during Module 2 and independently cross-checked against standalone NumPy, Pandas, SciPy, GeoPandas, and Rasterio reference implementations (see [docs/MODULE_2_FINDINGS.md](docs/MODULE_2_FINDINGS.md)).

| Finding | Dataset Scope & Provenance | Verified Statistic | Analytical Interpretation & Caveats |
| --- | --- | --- | --- |
| **Dry Winter Temperature Baseline** | `pilot_jan_2025` (`HISTORICAL`, `n = 720` h) | Mean **`19.16 °C`** (std `3.86 °C`, diurnal amplitude `11.01 °C`) | Captures Kolkata's cool, high-diurnal-swing dry winter regime (peak `14:00` IST, trough `04:00` IST). Seasonal inference is automatically suppressed for this 30-day pilot. |
| **Winter Temperature–Humidity Coupling** | `pilot_jan_2025` (`HISTORICAL`, `n = 720` h) | Pearson **`r = -0.8386`** (95% CI `[-0.8591, -0.8156]`, Spearman `ρ = -0.8015`) | Strong inverse diurnal association in dry January; across full-year 2024 this weakens to `r = -0.4047` because monsoon warmth coincides with high humidity (`85.0%` mean RH). *Descriptive association only — does not prove causation; hourly observations are autocorrelated.* |
| **Full-Year 2024 Meteorological Range** | `full_year_2024` (`HISTORICAL`, `n = 8,784` h) | Mean **`26.20 °C`** (min `10.2 °C`, max `43.9 °C`; Kruskal–Wallis `H = 4,065.59`) | Captures all 4 IMD Kolkata seasons across leap-year 2024 (`Pre-monsoon` hottest `29.05 °C`; `Monsoon` wettest `0.486 mm/h`; `Winter` coolest `20.06 °C`). High lag-1h ACF (`+0.9789`) mandates chronological validation in future ML modules. |
| **Modeled Winter PM2.5 Concentration** | `cams_jan_2025` (`MODEL_PREDICTED`, `n = 744` h) | Mean **`137.03 µg/m³`** (median `123.9`, peak `363.2` at `2025-01-25T04:00+05:30`) | Exhibits strong nocturnal boundary-layer accumulation (`178.43 µg/m³` at `00:00` IST vs `76.69 µg/m³` at `15:00` IST). *Model-derived ~45 km CAMS output — not ground-truth CPCB sensor readings.* |
| **Severe Aerosol & Precipitation Collinearity** | `cams_jan_2025` (`MODEL_PREDICTED`, `n = 744`) & ERA5 scopes | CAMS `pm2_5` vs `pm10`: **`r = +0.9997`** (`VIF > 22,700`); ERA5 `precipitation == rain` (`PERFECT_COLLINEARITY`) | Reveals severe multicollinearity that requires feature pruning or regularization in future linear/tree models (`precipitation` and `rain` are algebraically identical in snow-free Kolkata). |
| **Strong Spatial Clustering of Terrain** | `wards` (`REAL_OBSERVED`, `n = 141` polygons, Queen weights) | Elevation Moran's I **`+0.7387`** (`z = 14.12`, `p = 0.001`); Slope Moran's I **`+0.6068`** | Confirmed at H3 Res 8 (`I = +0.7468`, `n = 1,365`). Reflects the Hooghly natural levee vs. East Kolkata Wetlands gradient (lowest: Ward `108` at `3.04 m`) plus DSM rooftop bias in dense wards (Ward `42` at `17.34 m`). Mandates spatial block CV in Module 5. |
| **Consensus Extreme-Event Anomalies** | `full_year_2024` (`HISTORICAL`, `n = 8,784` h) | **`21`** consensus temperature anomalies (`43.9 °C` on `2024-04-30`); Cyclone Remal pressure (`978.1 hPa`) & wind (`44.0 km/h`) on `2024-05-27` | Every flagged point is labeled **`"Statistical Anomaly (Inspect)"`** rather than automatically treated as an error, preserving real physical hazard events essential for future urban risk modeling. |

---

## Technology Stack

Verified directly against [requirements.txt](requirements.txt), [pyproject.toml](pyproject.toml), [requirements-lock.txt](requirements-lock.txt), and [frontend/package.json](frontend/package.json):

| Layer | Technologies |
| --- | --- |
| **Backend & Analytical Engine** | Python 3.12+, FastAPI, Pydantic v2, Pydantic Settings, Uvicorn, DuckDB, Pandas, NumPy, PyArrow, SciPy, Scikit-learn, HTTPX, PyYAML |
| **Geospatial Processing** | GeoPandas, Shapely, Rasterio, PyProj, H3 Python (v4), GeoParquet, GeoJSON |
| **Frontend Dashboard** | React 18, TypeScript 5 (strict mode), Vite 5, Tailwind CSS 3, Recharts 3, Leaflet 1.9, Lucide React |
| **Testing & Code Quality** | Pytest, Vitest, React Testing Library, Ruff, MyPy, TypeScript (`tsc --noEmit`) |

---

## Installation, Execution & Reproducing the Analytical Datasets

### 1. Prerequisites & Windows PowerShell Setup

```powershell
# 1. Clone the repository
git clone https://github.com/BankaiBash/UrbanPulse-AI.git
cd UrbanPulse-AI

# 2. Create and activate a Python 3.12+ virtual environment (verified on Python 3.13.6)
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install Python dependencies (or use requirements-lock.txt for exact pinned versions)
python -m pip install -r requirements.txt

# 4. Copy environment templates (never commit .env files)
Copy-Item .env.example .env
Copy-Item frontend\.env.example frontend\.env

# 5. Install frontend dependencies from lockfile
cd frontend
npm ci
cd ..
```

### 2. Environment Configuration

All 19 variables in [.env.example](.env.example) and [frontend/.env.example](frontend/.env.example) carry safe local defaults:

- **Application & Server**: `URBANPULSE_APP_NAME`, `URBANPULSE_APP_VERSION`, `URBANPULSE_ENV`, `URBANPULSE_CITY` (`kolkata`), `URBANPULSE_LOG_LEVEL`, `URBANPULSE_API_HOST` (`127.0.0.1`), `URBANPULSE_API_PORT` (`8000`), `URBANPULSE_CORS_ORIGINS`, `URBANPULSE_HTTP_TIMEOUT_SECONDS`
- **Storage & Warehouse Paths**: `URBANPULSE_DATA_RAW_DIR`, `URBANPULSE_DATA_PROCESSED_DIR`, `URBANPULSE_DATA_CURATED_DIR`, `URBANPULSE_DATA_CACHE_DIR`, `URBANPULSE_DUCKDB_PATH` (`data/warehouses/urbanpulse.duckdb`)
- **External APIs & Optional Credentials**: `OPEN_METEO_ARCHIVE_URL`, `OPEN_METEO_AQ_URL`, `OPENAQ_API_BASE_URL`, `OPENAQ_API_KEY` *(optional — free signup at https://explore.openaq.org; all ERA5, CAMS, and geospatial pipelines run without an API key)*
- **Frontend**: `VITE_API_BASE_URL` *(default `/api/v1` via Vite dev proxy)*

### 3. Reproducing the Analytical Datasets

Because raw, processed, curated, and DuckDB warehouse files are gitignored, run these verified Windows PowerShell commands after setup to rebuild all six Module 1 & Module 2 analytical scopes from live public sources:

```powershell
# 1. Full-year 2024 Kolkata ERA5 weather (scope: full_year_2024 | HISTORICAL | 8,784 rows | no API key)
.\.venv\Scripts\python.exe scripts\run_pipeline.py --dataset kolkata_weather_hourly --fetch --start-date 2024-01-01 --end-date 2024-12-31

# 2. January 2025 Kolkata CAMS air quality (scope: cams_jan_2025 | MODEL_PREDICTED | 744 rows | no API key)
.\.venv\Scripts\python.exe scripts\run_pipeline.py --dataset kolkata_air_quality_cams --fetch --start-date 2025-01-01 --end-date 2025-01-31

# 3. 30-day January 2025 weather pilot (scope: pilot_jan_2025 | HISTORICAL | 5,760 long rows / 720 timestamps | no API key)
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py ingest-weather --city kolkata --start-date 2025-01-01 --end-date 2025-01-30

# 4. Geospatial layers: 141 KMC wards, Copernicus GLO-30 DEM & slope, H3 Res 7 & 8 grids (REAL_OBSERVED | no API key)
.\.venv\Scripts\python.exe scripts\run_m1_3_geospatial.py wards --city kolkata
.\.venv\Scripts\python.exe scripts\run_m1_3_geospatial.py elevation --city kolkata
.\.venv\Scripts\python.exe scripts\run_m1_3_geospatial.py h3 --city kolkata

# 5. Build / refresh unified DuckDB analytical warehouse & dataset_registry
.\.venv\Scripts\python.exe scripts\build_warehouse.py --city kolkata
```

**Optional External Sources**:

```powershell
# Ground-truth OpenAQ v3 stations (requires OPENAQ_API_KEY in .env; otherwise remains PENDING_CREDENTIALS)
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py ingest-air-quality --city kolkata

# OSM roads & waterways via Overpass API (may time out for full city bbox; otherwise remains UNAVAILABLE with NULL H3 lengths)
.\.venv\Scripts\python.exe scripts\run_m1_3_geospatial.py osm --city kolkata
```

**Expected Output Locations**:
- `kolkata_weather_hourly` → `data/raw/kolkata/kolkata_weather_hourly/`, `data/processed/kolkata/kolkata_weather_hourly.parquet`, `artifacts/reports/kolkata_weather_hourly/`, DuckDB view `kolkata_weather_hourly`.
- `kolkata_air_quality_cams` → `data/raw/kolkata/kolkata_air_quality_cams/`, `data/processed/kolkata/kolkata_air_quality_cams.parquet`, `artifacts/reports/kolkata_air_quality_cams/`, DuckDB view `kolkata_air_quality_cams`.
- `weather_observations` → `data/raw/weather/`, `data/curated/weather/`, DuckDB view `weather_observations`.
- Geospatial & Warehouse → `data/raw/geospatial/`, `data/processed/geospatial/`, `data/curated/geospatial/`, unified warehouse at `data/warehouses/urbanpulse.duckdb`.

### 5. Reproducing Module 3 Traffic Ingestion, Training & Evaluation (`metr_la`)

```powershell
# M3.1 — Download & ingest METR-LA (72.8 MB CSV + 207 sensor coords, no API key)
.\.venv\Scripts\python.exe scripts\run_m3_1_traffic.py ingest --dataset metr_la --download

# M3.2–M3.3 — Chronological 70/15/15 splits & 35 leakage-safe features
.\.venv\Scripts\python.exe scripts\run_m3_2_preprocess.py --dataset metr_la
.\.venv\Scripts\python.exe scripts\run_m3_3_features.py --dataset metr_la

# M3.4–M3.6 — Train baselines, train RF/HistGB, and evaluate on held-out test split
.\.venv\Scripts\python.exe scripts\run_m3_4_baselines.py --dataset metr_la
.\.venv\Scripts\python.exe scripts\run_m3_5_advanced.py --dataset metr_la
.\.venv\Scripts\python.exe scripts\run_m3_6_evaluate.py --dataset metr_la
```

### 6. Launching Backend & Frontend Locally

**Terminal 1 — FastAPI Backend** (`http://127.0.0.1:8000` · Interactive OpenAPI Docs at `http://127.0.0.1:8000/docs`):

```powershell
$env:PYTHONPATH = "src;backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — React Dashboard** (`http://127.0.0.1:5173`):

```powershell
cd frontend
npm run dev
```

---

## API Reference

The FastAPI backend exposes **51 unique routes** (zero duplicates), all emitting `X-Request-ID` headers and operating strictly read-only against `data/warehouses/urbanpulse.duckdb` for analytical queries. See [docs/API_REFERENCE.md](docs/API_REFERENCE.md) for the complete specification.

### Route Groups Overview

| Route Group | Prefix / Routes | Purpose |
| --- | --- | --- |
| **System & Configuration** | `/api/v1/health`, `/api/v1/config/cities`, `/api/v1/config/datasets` | Service status, DuckDB connectivity, city registry, public dataset specs (no secrets). |
| **Ingestion & Observations** | `/api/v1/weather/*`, `/api/v1/air-quality/*`, `/api/v1/ingestion/*` | Weather & air-quality summaries, paginated observations, stations, sensors, run history. |
| **Geospatial** | `/api/v1/geospatial/*` | KMC ward GeoJSON, ward detail, Copernicus elevation summary, H3 Res 7/8 GeoJSON, spatial quality, honest 404 for unavailable OSM. |
| **Analytical Warehouse** | `/api/v1/warehouse/*` | Unified dataset registry, quality metrics, coverage, daily/monthly aggregates, lineage. |
| **Pipeline Monitor** | `/api/v1/datasets/*` | Module 1 pipeline execution, CSV/JSON upload, raw/processed preview, JSON/CSV quality report export. |
| **Exploratory Data Intelligence (M2)** | `/api/v1/eda/*` (9 endpoints below) | Read-only, cached (`_BoundedEdaCache`), paginated statistical, temporal, spatial, anomaly, and quality intelligence. |
| **Traffic Forecasting (M3)** | `/api/v1/traffic/*` (8 endpoints) | `overview`, `sensors`, `observations`, `forecast` (`POST`, `HISTORICAL_BACKTEST`), `models`, `evaluation`, `comparison`, `actual-vs-predicted`. |
| **AQ Forecasting (M4)** | `/api/v1/aq-forecast/*` (9 endpoints) | `overview`, `pollutants`, `stations`, `observations`, `forecast` (`POST`, `HISTORICAL_BACKTEST`), `actual-vs-predicted`, `evaluation`, `explainability`, `metadata`. |
| **Flood Susceptibility (M5)** | `/api/v1/flood/*` (7 endpoints) | `overview`, `wards`, `h3`, `features`, `distribution`, `contributions`, `methodology` (`RULE_BASED_INDEX`, `is_flood_probability=false`). |
| **Accident Intelligence (M6)** | `/api/v1/accidents/*` (10 endpoints) | `overview`, `coverage`, `records`, `wards`, `h3`, `hotspots`, `road-network`, `temporal`, `relationships`, `methodology` (`CASE_C_INSUFFICIENT_DATA`). |

### Module 2 Exploratory Data Intelligence Endpoints (`/api/v1/eda/*`)

| Method | Endpoint | Primary Capabilities |
| --- | --- | --- |
| `GET` | `/api/v1/eda/overview` | Scope catalog, provenance, unavailable domain disclosures, headline summary, and LRU cache stats. |
| `GET` | `/api/v1/eda/univariate` | Descriptive stats, Freedman–Diaconis histogram, conditional KDE, Tukey IQR bounds, and circular wind stats. |
| `GET` | `/api/v1/eda/bivariate` | Pearson `r` (with Fisher-z 95% CI), Spearman `ρ`, OLS trend reference, and deterministically capped scatter data. |
| `GET` | `/api/v1/eda/multivariate` | Pairwise Pearson/Spearman correlation matrix, complete-case OLS VIF (with intercept), and standardized PCA. |
| `GET` | `/api/v1/eda/temporal` | Timestamp audit, 24h `Asia/Kolkata` diurnal profile, paginated daily & monthly trends, conditional IMD 2024 seasons, 48-lag gap-aware ACF, and weekday/weekend tests. |
| `GET` | `/api/v1/eda/geospatial` | Geometry/CRS audit, paginated KMC ward or H3 Res 7/8 terrain summaries, Global Moran's I permutation test, MAUP comparison, and `NULL` OSM preservation. |
| `GET` | `/api/v1/eda/anomalies` | Configurable Tukey IQR, Z-score, and Modified Z-score (MAD) consensus anomaly detector (`"Statistical Anomaly (Inspect)"`) with pagination. |
| `GET` | `/api/v1/eda/hypothesis-tests` | Structured exploratory hypothesis test cards (Welch's `t`, Mann–Whitney `U`, Kruskal–Wallis `H`, Moran's I) with effect sizes and non-i.i.d. caveats. |
| `GET` | `/api/v1/eda/quality-intelligence` | Cross-warehouse data quality audit across all 11 datasets preserving `NULL` scores for partial/pending/unavailable datasets. |

---

## Testing & Validation

### Running Tests & Quality Checks Locally

```powershell
# Backend linting, static typing, unit + warehouse integration tests, and dependency check
.\.venv\Scripts\ruff.exe check src backend tests
.\.venv\Scripts\mypy.exe src backend
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m pip check

# Frontend typecheck, unit tests, and production bundle build
npm --prefix frontend run typecheck
npm --prefix frontend test
npm --prefix frontend run build
```

### Results from the Latest Completed Verification Run (M6.8)

*(Recorded from the verified M6.8 validation snapshot; represents actual observed results on the validated environment rather than a guarantee for modified environments.)*

| Layer | Check | Observed Result |
| --- | --- | --- |
| **Backend** | `pytest` (unit + real-warehouse integration) | **`190 passed`** (exit `0`) |
| **Backend** | `ruff check src backend tests` | **`All checks passed!`** (exit `0`) |
| **Backend** | `mypy src backend` | **`0` issues across `107` source files** (exit `0`) |
| **Backend** | `pip check` | **`No broken requirements found.`** (exit `0`) |
| **Frontend** | `vitest run` (`6` test files incl. `accidents.test.tsx`) | **`23 passed (23)`** across `6` test files (exit `0`) |
| **Frontend** | `tsc --noEmit` | **`0` TypeScript errors** (exit `0`) |
| **Frontend** | `vite build` | **Production build succeeded** (`AccidentIntelligence` lazy chunk `15.17 kB` / `4.32 kB` gzipped) |
| **Integration** | OpenAPI routes & M6 independent audit | **`77` unique FastAPI routes**; `0` accident rows, `141` wards & `1,365` H3 Res 8 cells with `100% NULL` scores |
| **Live Browser QA** | M1–M6 live QA (`1440×900` & `390×844`) | `Overview`, `Flood Susceptibility`, and `Accident Intelligence` verified live (`0` console/HTTP errors, `0` mobile overflow) |

**Known Technical Considerations**:
- `pytest` logs `1` upstream `StarletteDeprecationWarning` inside `fastapi/testclient.py` (`httpx` shortcut warning from FastAPI/Starlette, not project code).
- `vite build` logs an informational chunk-size notice for the isolated lazy-loaded `recharts-vendor` bundle (`637.94 kB` uncompressed / `186.23 kB` gzipped); the initial entry bundle remains `18.09 kB`.

---

## Dashboard Screenshots

*No dashboard screenshots are committed to the repository yet. To add genuine screenshots for public presentation without committing fabricated visuals, capture the running local application (`http://127.0.0.1:5173`) into `docs/assets/screenshots/` covering:*

1. **Overview Dashboard** — Kolkata KPI summary, dataset availability matrix, and latest ingestion metadata.
2. **Geospatial Intelligence** — Interactive Leaflet map displaying 141 KMC ward polygons and H3 Res 7/8 grids colored by Copernicus GLO-30 elevation.
3. **Exploratory Intelligence — Distributions & Relationships** — Freedman–Diaconis histogram/KDE overlay, correlation heatmap, VIF table, and PCA scree plot.
4. **Exploratory Intelligence — Temporal Intelligence** — Diurnal cycle, full-year 2024 IMD 4-season comparison, and 48-lag ACF chart.
5. **Exploratory Intelligence — Spatial EDI** — Interactive ward & H3 choropleth paired with Global Moran's I permutation diagnostics.
6. **Exploratory Intelligence — Anomalies & Quality** — `"Statistical Anomaly (Inspect)"` extreme-event inspector and 11-dataset quality table preserving literal `NULL` scores.

---

## Current Limitations & Future Roadmap

### Current Limitations (Modules 1 & 2)

- **OpenAQ Ground-Truth Air Quality (`PENDING_CREDENTIALS`)**: Live ground station observations require setting `OPENAQ_API_KEY` in `.env` and have not been ingested yet.
- **OSM Roads & Waterways (`UNAVAILABLE`)**: Overpass API queries timed out during M1.3; H3 `road_length_km` and `waterway_length_km` remain strictly `NULL` until an offline Geofabrik regional extract is integrated.
- **Coarse Gridded Weather & CAMS Spatial Resolution**: ERA5 (~25 km) and CAMS (~45 km) are single-centroid gridded series, not ward-level station readings.
- **Legacy Ward Boundaries**: DataMeet KMC boundaries represent 141 legacy wards rather than subsequent municipal subdivisions.
- **Copernicus GLO-30 DSM Surface Bias**: Elevation values reflect building rooftops and tree canopy rather than bare-earth elevation (DTM).
- **Single-Year Seasonal Baseline**: `full_year_2024` captures one leap year (`366` days), not a multi-decade climate normal.
- **No Predictive Models Yet**: All predictive ML, forecasting, SHAP, and simulation modules remain planned and are not yet implemented.

### Future Development Roadmap (Planned — Not Yet Implemented)

| Module | Domain | Target Geographic Scope | Status |
| --- | --- | --- | --- |
| **Module 6** | Road Accident Intelligence (`CASE_C_INSUFFICIENT_DATA`) | Kolkata (`141` wards, `1,365` H3 Res 8; awaiting crash/OSM data) | `Partial` |
| **Module 7** | Public Transport Demand Forecasting | Benchmark City (`NYC MTA` / `TfL NUMBAT`) | `Planned` |
| **Module 8** | Explainable AI (SHAP) | Multi-City (attached to M3–M7 trained models) | `Planned` |
| **Module 9** | What-If Scenario Simulation | Multi-City (explicitly tagged `SIMULATED` with OOD bounds) | `Planned` |
| **Module 10** | Tool-Grounded AI Urban Intelligence Assistant | Multi-City (grounded strictly in real warehouse & model outputs) | `Planned` |
| **Module 11** | MLOps, CI/CD, Testing & Deployment | Platform-Wide (MLflow, Docker, GitHub Actions CI) | `Planned` |

---

## Documentation Index

- **Project Foundation**: [Project Vision](docs/PROJECT_VISION.md) · [System Architecture](docs/ARCHITECTURE.md) · [Modules](docs/MODULES.md) · [Development Roadmap](docs/DEVELOPMENT_ROADMAP.md)
- **Research & Methodology**: [Dataset Research](docs/DATASET_RESEARCH.md) · [Dataset Feasibility](docs/DATASET_FEASIBILITY.md) · [ML Strategy](docs/ML_STRATEGY.md) · [Evaluation Protocol](docs/EVALUATION_PROTOCOL.md)
- **Module 1 Engineering**: [Warehouse Architecture](docs/WAREHOUSE_ARCHITECTURE.md) · [API Architecture](docs/API_ARCHITECTURE.md) · [API Reference](docs/API_REFERENCE.md) · [Frontend Architecture](docs/FRONTEND_ARCHITECTURE.md) · [M1.7 Release Readiness](docs/M1_7_RELEASE_READINESS.md)
- **Module 2 Exploratory Intelligence**: [Module 2 Plan](docs/MODULE_2_EXPLORATORY_DATA_INTELLIGENCE_PLAN.md) · [M2.6 Report](docs/M2_6_IMPLEMENTATION.md) · [M2.7 Report](docs/M2_7_IMPLEMENTATION.md) · [M2.8 Report](docs/M2_8_IMPLEMENTATION.md) · [Verified Kolkata Findings](docs/MODULE_2_FINDINGS.md) · [M2.9 Final Validation](docs/M2_9_FINAL_VALIDATION.md)
- **Module 3 Traffic Forecasting**: [Module 3 Technical Documentation](docs/MODULE_3_TRAFFIC_FORECASTING.md)
- **Module 4 Air Quality Forecasting**: [M4 Plan](docs/MODULE_4_AIR_QUALITY_FORECASTING_PLAN.md) · [M4.3 Features & EDA](docs/MODULE_4_STAGE_3_FEATURES_AND_EDA.md) · [M4.4 Baselines](docs/MODULE_4_STAGE_4_BASELINES.md) · [M4.9 Ground-Truth Audit](docs/MODULE_4_STAGE_9_GROUND_TRUTH_AUDIT.md) · [M4.9 Validation Report](docs/M4_9_GROUND_TRUTH_VALIDATION_REPORT.md) · [M4.9 Checkpoint](docs/M4_9_FINAL_CHECKPOINT.md)
- **Module 5 Flood Susceptibility**: [M5 Data Audit](docs/MODULE_5_DATA_AUDIT.md) · [M5 Data Engineering](docs/MODULE_5_DATA_ENGINEERING.md) · [M5 EDA](docs/MODULE_5_EDA.md) · [M5 Modelling](docs/MODULE_5_MODELLING.md) · [M5 Evaluation](docs/MODULE_5_EVALUATION.md) · [M5 Final Report](docs/MODULE_5_FINAL_REPORT.md)
- **Module 6 Road Accident Intelligence**: [M6 Data Audit](docs/MODULE_6_DATA_AUDIT.md) · [M6 Data Engineering](docs/MODULE_6_DATA_ENGINEERING.md) · [M6 EDA](docs/MODULE_6_EDA.md) · [M6 Modelling](docs/MODULE_6_MODELLING.md) · [M6 Evaluation](docs/MODULE_6_EVALUATION.md) · [M6 Final Report](docs/MODULE_6_FINAL_REPORT.md)

---

## License & Acknowledgements

### Software License

This project's source code and documentation are licensed under the **MIT License** (`Copyright (c) 2026 Abhikhya Dinda`) — see [LICENSE](LICENSE) for full terms.

### External Dataset Attribution & Ownership Notice

UrbanPulse AI does **not** own or re-license external third-party datasets ingested by its pipelines. All external sources remain governed by their respective upstream licenses and attribution terms:

- **Open-Meteo Historical Weather API (ECMWF ERA5)** — Meteorological reanalysis data provided under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) (attribution to Open-Meteo and Copernicus Climate Change Service / ECMWF).
- **Open-Meteo Air Quality API (ECMWF Copernicus CAMS)** — Global atmospheric composition model data (`MODEL_PREDICTED`) provided under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) (attribution to Open-Meteo and Copernicus Atmosphere Monitoring Service).
- **Copernicus DEM GLO-30** — Global 30 m Digital Surface Model accessed via AWS Open Data under the Copernicus DEM License (`© DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018`, provided under COPERNICUS by the European Union and ESA).
- **DataMeet Municipal Spatial Data** — Legacy 141-ward Kolkata Municipal Corporation GeoJSON boundaries courtesy of the DataMeet community.
- **OpenStreetMap** — Map tiles and planned road/waterway vector data `© OpenStreetMap contributors` (ODbL).
- **OpenAQ** — Air quality station metadata and observations (optional upon user credential setup) subject to OpenAQ API v3 and upstream station provider licenses.
