# UrbanPulse AI

**Predictive Urban Intelligence and Geospatial Analytics Platform**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-REST%20API-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![DuckDB](https://img.shields.io/badge/DuckDB-Analytical%20Warehouse-FFF000?logo=duckdb&logoColor=black)](https://duckdb.org/)
[![React 18](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5%20Strict-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-2563EB.svg)](LICENSE)
[![Status](https://img.shields.io/badge/Completed-Modules%201%E2%80%9311-15803D)](docs/M11_FINAL_COMPLETION_REPORT.md)

UrbanPulse AI is a modular, CPU-first urban data engineering, geospatial analytics, exploratory intelligence, traffic forecasting, Kolkata air-quality forecasting, flood susceptibility, road-exposure intelligence, transit demand forecasting, explainable AI, what-if scenario analysis, tool-grounded urban intelligence assistant, and MLOps platform designed to operate as a reproducible analytical foundation for city-scale decision support. Built with **Kolkata, India** as its primary study city and architected for multi-city extensibility, the repository delivers **Modules 1–11** — including **Module 10 (AI-Powered Urban Intelligence Assistant · offline deterministic core `COMPLETE`; optional external Tier 2 LLM & dense embeddings `PARTIAL`)** and **Module 11 (MLOps, CI/CD, Deployment & Hardening · local MLOps engine, monitoring, drift, deployment config & security hardening `COMPLETE`; GitHub-hosted CI execution & live cloud deployment `PARTIAL` pending push/authorized host)** — backed by a DuckDB warehouse, a **97-route** FastAPI service across **13** routers, and a **14-page** interactive React + TypeScript + Leaflet + Recharts command centre.

**Repository**: [https://github.com/BankaiBash/UrbanPulse-AI](https://github.com/BankaiBash/UrbanPulse-AI)  
**Target Environment**: Windows 11 · Python 3.12+ *(verified locally on Python `3.13.6`)* · Node.js 20+ *(verified on `v25.9.0`)* · CPU-first (no GPU required)

---

## Table of Contents

- [Project Overview](#project-overview)
- [System Architecture](#system-architecture)
- [Completed Modules (Modules 1–10)](#completed-modules-modules-110)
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
   - **Implemented & Verified**: Modules 1–11 (`M1`–`M9` complete; `M10` offline core complete / external LLM partial; `M11` local experiment tracking, SHA-256 model registry, 8-stage pipelines, monitoring, drift detection, Docker/Nginx/Compose deployment config, CI/CD workflows & production security hardening complete locally; GitHub Actions runner & live cloud deployment pending push/authorized host).
   - **Non-Negotiable Rules**: Zero fabricated metrics, explicit epistemic provenance (`REAL_OBSERVED`, `HISTORICAL`, `MODEL_PREDICTED`, `SIMULATED`, `BENCHMARK_CITY`), strict `NULL` preservation for unavailable datasets, and non-destructive anomaly flagging (`"Statistical Anomaly (Inspect)"`).

---

## System Architecture

### 1. Implemented Platform Architecture

The diagram below depicts the **currently implemented** Modules 1–10 stack. Planned development (Module 11) is isolated in a clearly separated dashed future block.

```mermaid
flowchart TB
    subgraph S1["A. Data Sources"]
        DS_ERA5["Open-Meteo ERA5<br/>Historical Weather (HISTORICAL)<br/>Jan 2025 Pilot & Full-Year 2024"]
        DS_CAMS["Open-Meteo / ECMWF CAMS<br/>Air Quality Model (MODEL_PREDICTED)<br/>Jan & Mar 2025 (~45 km grid)"]
        DS_DEM["Copernicus DEM GLO-30 COG<br/>Elevation Raster (REAL_OBSERVED)<br/>~30 m Digital Surface Model"]
        DS_WARDS["DataMeet KMC Boundaries<br/>141 Legacy Ward Polygons<br/>(REAL_OBSERVED)"]
        DS_OSM["Geofabrik Eastern Zone OSM<br/>Kolkata Roads: 33,881 Segments · 4,125 km<br/>(Waterways: UNAVAILABLE)"]
        DS_OPENAQ["OpenAQ API v3 (COMPLETE)<br/>13 Active Stations · 52,303 Rows<br/>(REAL_OBSERVED · 6 Pollutants)"]
        DS_METRLA["METR-LA Benchmark (Los Angeles)<br/>Zenodo 5146275 (BENCHMARK_CITY)<br/>207 Sensors · 7.09M Observations"]
        DS_NYCMTA["NYC MTA Ridership (BENCHMARK_CITY)<br/>386 Primary Cohort Stations · 8,759 UTC h<br/>(+ Kolkata GTFS Static: 733 Stops)"]
    end

    subgraph S2["B. Data Engineering, ML & XAI (src/urbanpulse)"]
        DE_ING["Ingestion & Validation Clients<br/>Retry, Throttling, SHA-256 Manifests"]
        DE_GEO["Geospatial, Raster & H3 (v4)<br/>141 Wards · Slope/TWI · H3 Res 7 & 8<br/>Geofabrik Road Extraction (ODbL)"]
        DE_TRAF["Traffic, AQ, Flood & Road Risk<br/>M3 METR-LA · M4 CAMS/OpenAQ<br/>M5 Terrain Index · M6 CASE_B Exposure"]
        DE_TRANS["Transit & XAI (src/urbanpulse/transit)<br/>M7 38 Causal Features · HGB (1–12h) / RF (24h)<br/>M8 Saabas Tree-Path & Perm. Importance"]
        DE_PARQ["Immutable Raw / Processed / Curated<br/>Parquet, GeoParquet & SHA-256 Artifacts"]
    end

    subgraph S3["C. Analytical Warehouse (DuckDB)"]
        WH_DB["urbanpulse.duckdb<br/>Unified Analytical Views"]
        WH_META["dataset_registry · ingestion_runs<br/>data_quality_results"]
        WH_NULL["NULL-Preserving Semantics<br/>Missing Flood/Accident Labels = NULL<br/>DST 2026-11-01T05:00Z Gap Preserved"]
    end

    subgraph S4["D. Backend Services & REST API (FastAPI)"]
        BE_EDA["EDA & Forecasting Services<br/>M2 EDA · M3 Traffic · M4 AQ · M5 Flood<br/>M6 Accidents · M7 Transit · M8 XAI"]
        BE_SVC["Read-Only DuckDB & Verified Cache<br/>Parameterized SQL · SHA-256 Model Checks<br/>Bounded LRU & Explanation Caches"]
        BE_API["FastAPI + Pydantic v2<br/>96 Route Decorators · 13 Routers<br/>X-Request-ID · Strict Validation & Rate Limit"]
    end

    subgraph S5["E. Frontend Application (React + TypeScript)"]
        FE_CORE["React 18 · TypeScript 5 (Strict) · Vite 5<br/>Tailwind CSS 3 · Lazy Code-Splitting<br/>AbortController API Client"]
        FE_VIZ["Recharts (Forecasts, EDI & XAI Charts)<br/>Leaflet (Ward, H3 & Sensor Maps)"]
    end

    subgraph S6["F. User-Facing Dashboard (14 Pages)"]
        UI_CORE["Overview · Exploratory Intel (5 Tabs)<br/>Geospatial · Weather · Air Quality<br/>Data Explorer · Quality & Lineage"]
        UI_ML["Traffic Intel · AQ Forecasting (+M4.9)<br/>Flood Susceptibility · Accident Intel (CASE_B)<br/>Transit Forecasting (+M8 XAI) · Scenario Simulator (M9)<br/>AI Urban Assistant (M10)"]
    end

    subgraph S7["G. MLOps, CI/CD & Production Deployment (Module 11)"]
        MLOPS["Experiment Tracker · SHA-256 Registry (111 Models)<br/>8-Stage Pipelines · DQ/MP Monitoring · Drift Detection<br/>GitHub Actions CI · Docker/Nginx · Admin Auth & Rate Limits"]
    end

    DS_ERA5 --> DE_ING
    DS_CAMS --> DE_ING
    DS_OPENAQ --> DE_ING
    DS_WARDS --> DE_GEO
    DS_DEM --> DE_GEO
    DS_OSM --> DE_GEO
    DS_METRLA --> DE_TRAF
    DS_NYCMTA --> DE_TRANS

    DE_ING --> DE_PARQ
    DE_GEO --> DE_PARQ
    DE_TRAF --> DE_PARQ
    DE_TRANS --> DE_PARQ

    DE_PARQ --> WH_DB
    DE_ING --> WH_META
    WH_DB --- WH_NULL
    WH_META --- WH_NULL

    WH_DB -->|"Read-Only SQL"| BE_EDA
    WH_META -->|"Read-Only SQL"| BE_EDA
    BE_EDA --> BE_SVC --> BE_API

    BE_API -->|"JSON / GeoJSON over HTTP"| FE_CORE
    FE_CORE --> FE_VIZ
    FE_VIZ --> UI_CORE
    FE_VIZ --> UI_ML

    BE_API -.-> FUT

    style S7 stroke-dasharray: 6 4,fill:#f8fafc,stroke:#94a3b8
```

### 2. End-to-End Analytical Workflow

```mermaid
flowchart LR
    A["Raw Data<br/>(Immutable + SHA-256)"] --> B["Ingestion<br/>(ERA5 / CAMS / OpenAQ / OSM / MTA)"]
    B --> C["Validation<br/>(Schema, Bounds, DST Gaps)"]
    C --> D["Feature & Spatial Prep<br/>(Wards, H3, Lags, Splits)"]
    D --> E["DuckDB Warehouse<br/>(Views + Registry + NULLs)"]
    E --> F["ML, XAI, Scenarios & Assistant<br/>(M3–M10 · SHA-256 Verified)"]
    F --> G["FastAPI<br/>(96 Routes · 13 Routers)"]
    G --> H["React Dashboard<br/>(14 Pages)"]
    H --> I["Honest Insights<br/>(Provenance & Caveats)"]
```

### 3. Repository Structure

```text
UrbanPulse-AI/
├── configs/cities/kolkata.yaml         # Declarative city bounds, CRS (EPSG:4326 / EPSG:32645), timezone
├── configs/cities/los_angeles.yaml     # METR-LA benchmark city configuration (M3)
├── data/                               # Local gitignored data lake & warehouse (preserved via .gitkeep)
│   ├── raw/                            # Immutable source payloads + Geofabrik OSM PBF + SHA-256 manifests
│   ├── processed/                      # Validated Parquet, GeoParquet, OSM roads & terrain/flood rasters
│   ├── curated/                        # Curated weather, AQ, flood, accident, traffic & transit features
│   ├── cache/                          # Local compute/HTTP cache
│   └── warehouses/urbanpulse.duckdb    # Unified analytical DuckDB database
├── artifacts/                          # Local gitignored model binaries & JSON reports (.gitkeep tracked)
├── src/urbanpulse/
│   ├── common/                         # CityConfig loader, JSON logger (run_id + secret redaction), provenance
│   ├── data_engineering/               # Module 1 schemas, validators, quality scoring, reproducible pipeline
│   ├── ingestion/                      # Open-Meteo ERA5 & OpenAQ v3 clients (retry, backoff, resumable)
│   ├── geospatial/                     # DataMeet KMC wards, OSM Overpass client, Copernicus GLO-30, H3 Res 7/8
│   ├── warehouse/                      # DuckDB warehouse builder, dataset registry, parameterized queries
│   ├── eda/                            # Module 2 EDA engine (stats, uni/bi/multivariate, temporal, spatial, anomalies)
│   ├── traffic/                        # Module 3 METR-LA ingestion, preprocessing, features, models, evaluation
│   ├── air_quality/                    # Module 4 CAMS forecasting + M4.9 OpenAQ multi-station validation
│   ├── flood/                          # Module 5 terrain engineering & RULE_BASED_INDEX susceptibility
│   ├── accidents/                      # Module 6 Geofabrik road network & CASE_B relative road exposure
│   ├── transit/                        # Module 7 NYC MTA / Kolkata GTFS + forecasting + Module 8 XAI engine
│   ├── simulation/                     # Module 9 non-causal what-if scenario simulation engine
│   └── assistant/                      # Module 10 knowledge prep, retrieval, 14 tools, router, generation & security
├── backend/app/                        # FastAPI app: schemas, services, 96 routes across 13 routers
├── frontend/                           # React 18 + TypeScript 5 + Vite 5 + Tailwind 3 + Recharts + Leaflet (14 pages)
├── scripts/                            # Reproducible CLI runners for M1–M10 ingestion, modelling, XAI & eval
├── tests/                              # 314 Pytest unit, security & real-warehouse integration tests
├── docs/                               # Architecture specs, module reports, and independent audit records
├── requirements.txt                    # Pinned compatible Python dependencies
├── requirements-lock.txt               # Exact verified Python environment freeze
├── pyproject.toml                      # Project metadata, Pytest, Ruff & MyPy configuration
└── LICENSE                             # MIT License (code & docs) + third-party data notice
```

---

## Completed Modules (Modules 1–10)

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

### Module 4 — Kolkata Air Quality Forecasting (`M4.1–M4.9` · M4.9 Ground-Truth Validation `COMPLETE`)

Built for **Kolkata, India** using `kolkata_air_quality_cams` (`MODEL_PREDICTED`, 744h Jan 2025 + 744h Mar 2025, ~45 km grid) aligned with `weather_observations` (`HISTORICAL`, 720h ERA5 overlap), paired with **`M4.9` multi-station ground-truth validation** against OpenAQ v3 station data ([M4 Plan](docs/MODULE_4_AIR_QUALITY_FORECASTING_PLAN.md) · [M4.9 Completion Report](docs/M4_9_COMPLETION_REPORT.md)):

- **`M4.2–M4.3` Data Engineering & Leakage-Safe Features**: Normalized UTC/`Asia/Kolkata` time series for `6` pollutants (`pm25`, `pm10`, `no2`, `so2`, `co`, `o3`), `35` causal features (`<= t`), chronological `521 / 111 / 112` splits, and explicit exclusion of `24h` horizon (`< 60` days coverage; `1h, 3h, 6h, 12h` supported).
- **`M4.4–M4.5` Baselines, ML Models & Uncertainty**: Persistence, Historical Average, Diurnal 24h Seasonal Naive, Ridge, Random Forest, and HistGradientBoosting (`72` SHA-256-verified `.joblib` models) with validation-calibrated 80% conformal intervals and top-10 feature importances. ML beat baselines in `3/24` tasks (`o3` `1h` `+10.67%`, `3h` `+25.41%`, `12h` `+5.47%`) and underperformed baselines in `21/24` short-window tasks.
- **`M4.6–M4.7` API & Dashboard**: `10` FastAPI endpoints under `/api/v1/aq-forecast/*` (including `GET /api/v1/aq-forecast/ground-truth`) and the lazy-loaded `AQ Forecasting` React page (`AirQualityForecasting.tsx`).
- **`M4.9` Multi-Station Ground-Truth Validation (`COMPLETE`)**: Hardened OpenAQ v3 ingestion (`openaq.py` + `http_client.py` with `Retry-After` backoff, `limit=1000`, resumable checkpointing) and ingested **`52,303` `REAL_OBSERVED` rows** (`52,007 VALID`, `296 WARNING`, `0` rejected; `µg/m³`) across all **`13` active 2025 stations** (`12` CPCB/WBPCB stations in Mar 2025 + `8172` US Diplomatic Post Jan–Mar 2025) and all **`6/6` pollutants**, yielding **`51,606` matched hourly pairs** and **`73` evaluated `(station_id, parameter)` pairs** (`4` retired `2016–2022` stations documented). Strict provenance separation (`REAL_OBSERVED` vs `MODEL_PREDICTED`) is preserved; `jan_2025_baseline` (`station 8172`, `n = 675`, `Bias = -40.34 µg/m³`, `r = 0.6833`) remains intact.

### Module 5 — Urban Flood Susceptibility Mapping (`M5.1–M5.8` · `RULE_BASED_INDEX`)

Implemented for **Kolkata, India** (`141` KMC wards, `195` H3 Res 7 cells, `1,365` H3 Res 8 cells) as a **transparent, rule-based terrain susceptibility index (`RULE_BASED_INDEX`, `0.0–1.0`) — NOT a trained flood prediction model or calibrated flood probability** ([M5 Final Report](docs/MODULE_5_FINAL_REPORT.md)):

- **Hydrological Terrain Engineering & EDA (`M5.2–M5.3`)**: Derived TPI, morphological sink depth (`mean = 2.111 m`), Laplacian curvature, and D8 TWI (`mean = 7.6499`) from `Copernicus DEM GLO-30` DSM; attached 2024 ERA5 city-wide rainfall context (`2,083.4 mm`); confirmed strong spatial clustering (Moran's I `0.59–0.74`, `p = 0.005`).
- **Rule-Based Index & Independent Evaluation (`M5.4–M5.5`)**: Combines 4 `5th–95th` percentile normalized factors (`inv_elevation 0.25`, `twi_norm 0.30`, `inv_slope 0.20`, `sink_norm 0.25`), independently verified (`max_diff = 0.0`) with exact additive factor shares (`TWI 28.02%`, `InvElev 26.11%`, `InvSlope 24.55%`, `Sink 21.32%`) and sensitivity analysis (`ρ = 0.8768–0.9994`).
- **Honest Data Limitations**: **Zero observed flood labels exist** (`observed_flood_label = 100% NULL`), and **OSM drainage (`kolkata_waterways`), roads (`kolkata_roads`), and land cover / imperviousness (`ESA WorldCover`) are `100% NULL`** (HAND is not computed).
- **API & Dashboard (`M5.6–M5.7`)**: `7` FastAPI endpoints under `/api/v1/flood/*` (`67` total routes) and the lazy-loaded `Flood Susceptibility` React page (`FloodSusceptibility.tsx`).

### Module 6 — Road Accident Intelligence (`M6.1–M6.8` · `CASE_B_RELATIVE_ROAD_RISK` · `CASE_A` `BLOCKED`)

Implemented for **Kolkata, India** (`141` KMC wards, `195` H3 Res 7 cells, `1,365` H3 Res 8 cells) with real Geofabrik OSM road-network acquisition and **`CASE_B_RELATIVE_ROAD_RISK`** structural exposure scoring ([M6 Road Network Completion Report](docs/M6_ROAD_NETWORK_COMPLETION_REPORT.md) · [M1–M6 Final Audit](docs/FINAL_M1_M6_AUDIT.md)):

- **Real Kolkata Road Network (`src/urbanpulse/accidents/road_network.py`)**: Resumable, MD5-verified download of Geofabrik Eastern Zone India (`eastern-zone-latest.osm.pbf`, `248,644,872` bytes, `ODbL`), streaming extraction, and clipping to `141` KMC wards yielded **`33,881` road segments (`4,125.424 km`)** registered as DuckDB view `kolkata_roads` (missing attributes strictly preserved as `NULL`).
- **`CASE_B_RELATIVE_ROAD_RISK` vs `CASE_A_HOTSPOT_DETECTION`**: Output is strictly tagged **`RELATIVE_ROAD_EXPOSURE_NOT_ACCIDENT_HOTSPOT`** (`0.35 * road_density + 0.35 * arterial_share + 0.30 * intersection_density`, populated across `141/141` wards). **`kolkata_accident_observations` remains `0` rows** (`UNAVAILABLE`), **`hotspot_z_score` remains `100% NULL`**, and **`CASE_A_HOTSPOT_DETECTION` is honestly `BLOCKED`** pending geocoded crash records from Kolkata Police / official agencies.
- **API & Dashboard (`M6.6–M6.7`)**: `10` cached FastAPI endpoints under `/api/v1/accidents/*` and the lazy-loaded `Accident Intelligence` React page (`AccidentIntelligence.tsx` with Leaflet Ward/H3 switcher, road-exposure metrics, `NULL` accident diagnostics, and 2024 ERA5 weather-hazard context).

### Module 7 — Public Transport Demand Forecasting (`M7.1–M7.6` · Complete & Audited)

Implements a dual-track architecture strictly separating an out-of-city **`BENCHMARK_CITY`** demand forecasting pipeline from **Kolkata static transit infrastructure** ([M7.4 Forecasting](docs/M7_4_TRANSIT_DEMAND_FORECASTING.md) · [M7.5 API & Dashboard](docs/M7_5_TRANSIT_API_DASHBOARD.md) · [M7.6 Live QA](docs/M7_6_TRANSIT_LIVE_QA.md)):

- **NYC MTA Benchmark Forecasting (`M7.2–M7.4`)**: `386`-station primary cohort (`>= 95%` coverage across `8,759` UTC hours; `DST_FALLBACK_UPSTREAM_COLLAPSED` preserves `2026-11-01T05:00:00Z` as an explicit gap without interpolation). Global chronological `70/15/15` splits with cross-split target masking, `38` causal features (`<= origin t`, including train-only station/borough encodings and causal `y(t+h-24h)` / `y(t+h-168h)` anchors), and `15` SHA-256-verified `.joblib` models (`HistGradientBoosting` selected for `1h–12h`, `RandomForest` selected for `24h` on validation RMSE). All selected ML models beat `Persistence` and corrected target-aligned `Seasonal Naive 24h / 168h` across all `5` horizons on untouched test data (`1h` Test RMSE `124.09` / R² `0.9780` vs `239.15`; `24h` Test RMSE `191.63` / R² `0.9470` vs `241.81`).
- **Kolkata Static GTFS Infrastructure (Strictly Separate)**: `733` GTFS stops mapped across `141` Kolkata wards (`WBTC / Kolkata GTFS Static Feed`, `forecasting_supported = false`). No Kolkata ridership predictions are generated or fabricated.
- **API, Dashboard & Live QA (`M7.5–M7.6`)**: `7` core transit endpoints under `/api/v1/transit/*` (`cities`, `stations`, `observations`, `forecast`, `models`, `kolkata-infrastructure`, `limitations`) with SHA-256 verification prior to deserialization (`MAX_PRED_DIFF = 0.0` vs M7.4), paired with the lazy-loaded `Transit Forecasting` React page (`TransitIntelligence.tsx`) verified and hardened across desktop (`1440×900`), tablet (`768×1024`), and mobile (`390×844`).

### Module 8 — Explainable AI (`M8.1–M8.6` · `FROZEN`)

Adds model-appropriate, CPU-fast, non-causal explainability strictly for the M7.4 **NYC MTA** transit demand models ([M8.1 Feasibility](docs/M8_1_XAI_FEASIBILITY_REPORT.md) · [M8.2 Engine](docs/M8_2_XAI_ENGINE.md) · [M8.3 API & Dashboard](docs/M8_3_XAI_API_DASHBOARD.md) · [M8.6 Freeze Verification](docs/M8_6_FINAL_VERIFICATION.md)):

- **Local Explanations (`src/urbanpulse/transit/explainability.py`)**: Pure-NumPy Saabas tree-path decomposition (zero new dependencies, `< 6 ms` CPU latency) for `HistGradientBoostingRegressor` (`1h–12h`, native `NaN` routing) and `SimpleImputer + RandomForestRegressor` (`24h`). Preserves unrounded `contribution` values in the API with M8.5 precision-aware display formatting (`±X.XX`, `±0.XXXX`, `~0.0000 (negligible)`, `0.00`), verified unrounded additive reconstruction diff `<= 2.501e-12`, and `0` direction mismatches.
- **Global Importance**: Validation-split `sklearn.inspection.permutation_importance` (`n=5,000` rows × `3` repeats, `random_state=42`, `neg_root_mean_squared_error`) across all `5` horizons without touching the test split.
- **API & Dashboard Integration**: `3` endpoints under `/api/v1/transit/*` (`POST /explain`, `GET /global-importance`, `GET /explain-metadata`) plus the synchronized Explainability panel in `TransitIntelligence.tsx` with explicit `Non-Causal Attribution Notice` and strict exclusion from the `Kolkata GTFS` tab.

### Module 9 — Urban What-if Scenario Analysis (`M9.1–M9.5` · `COMPLETE`)

Implements a read-only, non-causal model-based sensitivity engine reusing SHA-256-verified M7, M4, and M3 models without retraining ([M9.1 Feasibility](docs/M9_1_SCENARIO_FEASIBILITY_REPORT.md) · [M9.2 Engine](docs/M9_2_SCENARIO_ENGINE.md) · [M9.3 API](docs/M9_3_SCENARIO_API.md) · [M9.4 Dashboard](docs/M9_4_SCENARIO_DASHBOARD.md) · [M9.5 Audit](docs/M9_5_FINAL_INDEPENDENT_AUDIT.md) · [M9 Final Report](docs/M9_FINAL_COMPLETION_REPORT.md)):

- **Core Engine (`src/urbanpulse/simulation/`)**: Declarative scenario catalog with train-only empirical quantiles (`artifacts/reports/simulation/empirical_bounds.json`), physical vs empirical OOD tiering, pure non-mutating coupled feature recomputations (`precipitation`/`rain` phase coupling, `wind_u`/`wind_v` rotation, traffic diffs/rolling/congestion flags, sustained demand/pollutant windows), safe near-zero percentage deltas, and optional M8 local tree-path attribution shift comparisons (`nyc_transit` only).
- **Supported vs Blocked Scope**: `nyc_transit` (`PRIMARY`, `BENCHMARK_CITY`, `1–24h`), `kolkata_air_quality` (`LIMITED`, `MODEL_PREDICTED` CAMS `~45 km`, `1–12h`, weather-matched origins only, rainfall blocked), and `la_traffic` (`LIMITED`, `BENCHMARK_CITY` 2012 speed-only, `15–60m`, zero weather features). Explicitly blocks Kolkata transit demand, flood rainfall, accident hotspots, M4 rainfall/`24h`/`2025-01-31` NULL weather, M3 weather, static identity edits, and cross-domain cascades (`8` blocked catalog entries).
- **API & Dashboard**: `4` endpoints under `/api/v1/scenarios/*` (`GET /catalog`, `POST /simulate`, `POST /compare`, `GET /limitations`) with sanitized structured error responses, paired with the lazy-loaded `Scenario Simulator` React page (`ScenarioSimulator.tsx`) verified across `1440×900`, `768×1024`, and `390×844`.

### Module 10 — AI-Powered Urban Intelligence Assistant (`M10.1–M10.12` · Offline Core `COMPLETE` / Optional LLM & Dense Embeddings `PARTIAL`)

Implements a zero-cost-by-default, tool-first, 7-layer grounded urban intelligence assistant with deterministic routing, security hardening, and traceable citations ([Architecture & Usage](docs/M10_ARCHITECTURE_AND_USAGE.md) · [Independent Audit](docs/M10_INDEPENDENT_AUDIT.md) · [Security Audit](docs/M10_11_SECURITY_RELIABILITY_AUDIT.md) · [Completion Report](docs/M10_FINAL_COMPLETION_REPORT.md)):

- **Knowledge Store & Retrieval (`M10.3–M10.4`)**: Deterministic, fresh-clone-reproducible documentation ingestion (`114` tracked docs / `1,479` chunks in fresh-clone mode; `1,568` live local chunks) with `hybrid_lexical_rerank` (`lexical_only` default, `MRR = 0.8229`, `Hit@5 = 0.9583`, `NegRej = 1.00`). Runtime embedding outages degrade transparently to lexical mode.
- **14 Read-Only Tools, Routing & Grounded Generation (`M10.5–M10.8`)**: Strict Pydantic `extra="forbid"` allowlist tools over read-only DuckDB and M1–M9 services (zero raw SQL), deterministic 8-intent router with 9 refusal codes, loop-free single-pass orchestrator, immutable `EvidenceBundle`, `DeterministicProvider` default (`llm_used = false`), optional `httpx` LLM adapters, and `EvidenceValidator`. Passed `12/12` thresholds in the 36-case M10.8 benchmark (`0.0` deterministic hallucination rate, `latency_p95_ms = 438.79 ms`; live external LLM eval `SKIPPED_EXTERNAL_LLM_UNAVAILABLE`).
- **API, Dashboard & Hardening (`M10.9–M10.11`)**: `4` endpoints under `/api/v1/assistant/*`, the lazy-loaded `AI Assistant` page (`UrbanAssistant.tsx`), shared security primitives (`security.py`: redaction, direct/history prompt-injection blocking, untrusted doc sanitization, `<UNTRUSTED_EVIDENCE_DATA>` prompt isolation, response caps), and a single-process sliding-window rate limiter (`429 ASSISTANT_RATE_LIMITED` + `Retry-After`). Verified by `27/27` M10.11 security tests and live desktop/mobile browser QA.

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
| **OpenAQ Ground Air Quality** | `air_quality_observations` / `kolkata_m4_9_ground_truth_matched` | OpenAQ API v3 (upstream provider terms / CC BY 4.0) | `REAL_OBSERVED` | `52,303` rows (`13` active 2025 stations, `6/6` pollutants, `51,606` matched CAMS pairs) | `AVAILABLE` |
| **OSM Roads (Geofabrik Eastern Zone)** | `kolkata_roads` | OpenStreetMap Contributors via Geofabrik (ODbL) | `REAL_OBSERVED` | `33,881` segments (`4,125.424 km` clipped to `141` KMC wards) | `AVAILABLE` |
| **OSM Waterways** | `kolkata_waterways` | OpenStreetMap Contributors (ODbL) | `REAL_OBSERVED` | `0` rows (quality score `NULL`) | `UNAVAILABLE` |
| **METR-LA Traffic Speeds** (`metr_la`) | `metr_la_observations` / `sensors` | Caltrans PeMS / DCRNN via Zenodo 5146275 (CC BY 4.0) | `BENCHMARK_CITY` | `7,091,820` rows (`207` LA sensors, `34,260` 5-min steps; `8.08%` zero dropouts) | `AVAILABLE` |
| **PEMS-BAY Traffic Speeds** (`pems_bay`) | — | Caltrans PeMS / DCRNN via Zenodo 5146275 (CC BY 4.0) | `BENCHMARK_CITY` | `0` rows (`325` SF Bay sensors registered) | `UNAVAILABLE` |
| **NYC MTA Hourly Ridership** | `nyc_mta_features_{train,val,test}` | NY State Open Data / MTA + Open-Meteo ERA5 | `BENCHMARK_CITY` | `386` primary-cohort stations (`>=95%` coverage, `8,759` UTC h; `2026-11-01T05:00Z` DST gap) | `AVAILABLE` |
| **Kolkata GTFS Static Stops** | `kolkata_transit_stops` / `ward_summary` | WBTC / Kolkata GTFS Static Feed | `REAL_OBSERVED` | `733` stops across `141` wards (static supply only; `0` ridership records) | `STATIC_ONLY` |

### Availability Status Definitions

- **`AVAILABLE`**: Ingested, validated, and registered in DuckDB with verified non-zero records and intact provenance metadata.
- **`PARTIALLY_AVAILABLE`**: Spatial geometry and terrain layers are complete, but dependent OSM infrastructure columns (`road_length_km`, `waterway_length_km`) remain `NULL`; `registry_quality_score` is intentionally `NULL`.
- **`PENDING_CREDENTIALS`**: Adapter and schema are implemented, but live data ingestion requires user-supplied credentials (`OPENAQ_API_KEY`) that are not configured; `0` records and `NULL` quality score.
- **`UNAVAILABLE`**: Live extraction did not succeed (Overpass API timeouts on Kolkata's bounding box); `0` records and `NULL` quality score until an offline Geofabrik extract is ingested.

### Mandatory Data Integrity Disclosures

- **CAMS Air Quality is Model-Predicted**: `kolkata_air_quality_cams` (`MODEL_PREDICTED`) comes from ECMWF's ~45 km global atmospheric model, **not** ground-level CPCB/OpenAQ monitoring sensors; M4.9 compares both sources with strict provenance separation.
- **Kolkata Waterways Unavailable (`NULL`, Not `0.0`)**: Geofabrik OSM road extraction succeeded (`kolkata_roads`, `33,881` segments), while `kolkata_waterways` remains unavailable (`0` rows / `NULL`).
- **NYC Benchmark vs Kolkata Transit Separation**: M7/M8 demand forecasts and XAI attributions apply strictly to the `386`-station NYC MTA benchmark cohort and must never be interpreted as Kolkata passenger demand.
- **DST Collapsed Hour (`DST_FALLBACK_UPSTREAM_COLLAPSED`)**: Upstream NYC MTA and ERA5 sources collapse the November 1, 2026 fall-back hour; `2026-11-01T05:00:00Z` is preserved as an explicit gap without interpolation.
- **Non-Causal XAI**: M8 tree-path attributions describe associative model splits, not causal ridership effects.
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
- **Module 10 Assistant (Offline Default)**: `URBANPULSE_LLM_PROVIDER` (`deterministic`), `URBANPULSE_LLM_MODEL`, `URBANPULSE_LLM_BASE_URL`, `URBANPULSE_LLM_API_KEY` *(optional)*, `URBANPULSE_LLM_TIMEOUT_SECONDS`, `URBANPULSE_LLM_MAX_TOKENS`, `URBANPULSE_LLM_TEMPERATURE`, `URBANPULSE_ASSISTANT_TOOL_TIMEOUT_SECONDS`, `URBANPULSE_ASSISTANT_REQUEST_TIMEOUT_SECONDS`, `URBANPULSE_ASSISTANT_MAX_CONCURRENT_REQUESTS`, `URBANPULSE_ASSISTANT_RATE_LIMIT_PER_MINUTE`, `URBANPULSE_ASSISTANT_MAX_RESPONSE_CHARS`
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

### 5b. Reproducing Modules 6–9 (Kolkata Roads, Transit Benchmark, XAI & Empirical Bounds)

```powershell
# M6 — Acquire & clip Geofabrik Eastern Zone OSM roads to 141 KMC wards (~237 MiB PBF, ODbL)
.\.venv\Scripts\python.exe scripts\run_m6_2_acquire_kolkata_roads.py

# M7.2–M7.4 — NYC MTA + Kolkata GTFS engineering, EDA/features & 5-horizon forecasting models
.\.venv\Scripts\python.exe scripts\run_m7_2_transit_data_engineering.py
.\.venv\Scripts\python.exe scripts\run_m7_3_transit_eda_features.py
.\.venv\Scripts\python.exe scripts\run_m7_4_transit_modelling.py

# M8.2 — Precompute validation-split global permutation importance across all 5 horizons
.\.venv\Scripts\python.exe scripts\run_m8_2_transit_xai.py

# M9.2 — Generate train-only empirical quantile bounds (gitignored; handles missing/partial data gracefully)
.\.venv\Scripts\python.exe scripts\build_m9_empirical_bounds.py
```

*Note: `artifacts/reports/simulation/empirical_bounds.json` is intentionally gitignored. On a fresh clone before curated training Parquets are generated, `GET /api/v1/scenarios/catalog` still responds gracefully with `empirical_bounds_available: false` and enforces hard physical constraints while displaying regeneration instructions.*

### 5c. Reproducing Module 10 Assistant Knowledge Index & Evaluation

```powershell
# M10.3 — Build local documentation knowledge store (gitignored under data/cache/assistant/)
.\.venv\Scripts\python.exe scripts\run_m10_3_knowledge_prep.py

# M10.4 — Evaluate retrieval quality (Precision@K, Recall@K, MRR)
.\.venv\Scripts\python.exe scripts\run_m10_4_retrieval_eval.py

# M10.8 — Run 36-case grounding, routing, refusal & hallucination benchmark
.\.venv\Scripts\python.exe scripts\run_m10_8_evaluation.py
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

The FastAPI backend exposes **96 route-method pairs** across 13 router modules (zero duplicates), all emitting `X-Request-ID` headers and operating strictly read-only against `data/warehouses/urbanpulse.duckdb` for analytical queries. See [docs/API_REFERENCE.md](docs/API_REFERENCE.md) for the complete specification.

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
| **AQ Forecasting (M4)** | `/api/v1/aq-forecast/*` (10 endpoints) | `overview`, `pollutants`, `stations`, `observations`, `forecast` (`POST`), `actual-vs-predicted`, `evaluation`, `explainability`, `metadata`, `ground-truth` (M4.9 OpenAQ vs CAMS). |
| **Flood Susceptibility (M5)** | `/api/v1/flood/*` (7 endpoints) | `overview`, `wards`, `h3`, `features`, `distribution`, `contributions`, `methodology` (`RULE_BASED_INDEX`, `is_flood_probability=false`). |
| **Accident Intelligence (M6)** | `/api/v1/accidents/*` (10 endpoints) | `overview`, `coverage`, `records`, `wards`, `h3`, `hotspots`, `road-network`, `temporal`, `relationships`, `methodology` (`CASE_B_RELATIVE_ROAD_RISK`; `0` accident rows). |
| **Transit Forecasting & XAI (M7–M8)** | `/api/v1/transit/*` (10 endpoints) | `cities`, `stations`, `observations`, `forecast` (`POST`), `models`, `kolkata-infrastructure`, `limitations`, `explain` (`POST`), `global-importance`, `explain-metadata`. |
| **What-if Scenario Analysis (M9)** | `/api/v1/scenarios/*` (4 endpoints) | `catalog`, `simulate` (`POST`), `compare` (`POST`, 1–4 variants vs shared baseline), `limitations`. Non-causal model sensitivity estimates only. |
| **AI Urban Intelligence Assistant (M10)** | `/api/v1/assistant/*` (4 endpoints) | `status`, `capabilities`, `query` (`POST`), `docs/search` (`POST`). Deterministic offline default, 14 read-only tools, rate-limited & sanitized. |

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

### Results from the Latest Completed Verification Run (M11.10 Independent Audit)

*(Recorded from the verified M11.10 validation snapshot; represents actual observed results on the validated environment rather than a guarantee for modified environments.)*

| Layer | Check | Observed Result |
| --- | --- | --- |
| **Backend** | `pytest -q` (M1–M11.9 unit, security, MLOps & real-warehouse integration) | **`346 passed`**, `16 warnings` (exit `0`, `368.05s`) |
| **Backend** | `ruff check src backend tests scripts/ci_hygiene_check.py scripts/mlops_*.py` | **`All checks passed!`** (exit `0`) |
| **Backend** | `mypy src backend` | **`0` issues across `169` source files** (exit `0`) |
| **Backend** | `pip check` & `scripts/ci_hygiene_check.py` | **`No broken requirements` · Hygiene `PASS` (`437` tracked files, `0` secrets)** |
| **MLOps Registry** | `scripts/mlops_registry.py verify --all` | **`111/111 OK`** (`0` SHA-256 mismatches) |
| **Readiness Probe** | `GET /api/v1/ready` (`TestClient`) | **`HTTP 200` (`status: ready`, `duckdb_ok: true`, `3/3` model suites)** |
| **Frontend** | `vitest run` (`9` test files incl. `assistant.test.tsx`) | **`33 passed (33)`** across `9` test files (exit `0`) |
| **Frontend** | `tsc --noEmit` & `vite build` | **`0` TypeScript errors · `2213` modules built** |

**Known Technical Considerations**:
- `pytest` logs `1` upstream `StarletteDeprecationWarning`, `5` scikit-learn `UserWarning` (feature-name warning on `HistGradientBoostingRegressor`), and `5` `Pandas4Warning` (`Series.dt.dayofweek` deprecation in `src/urbanpulse/transit/features.py:95`).
- Running Vitest inside a restricted Windows sandbox may emit `EPERM` on `<USER_HOME>\package.json` during ESM scope lookup; running outside the sandbox exits `0` (`24/24` tests).
- `vite build` logs an informational chunk-size notice for the isolated lazy-loaded `recharts-vendor` bundle (`651.43 kB` uncompressed / `189.59 kB` gzipped).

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

### Current Limitations (Modules 1–10)

- **Assistant Optional Capabilities & Security Limits (`M10`)**: Runs offline deterministic templates and `lexical_only` retrieval by default (`external_llm_enabled = false`); optional external Tier 2 LLM adapters are un-evaluated live (`SKIPPED_EXTERNAL_LLM_UNAVAILABLE`) and dense embeddings are not bundled. Security hardening is defense-in-depth (NOT a guarantee of complete security): no authentication/RBAC layer exists on the local single-user API, the sliding-window rate limiter is single-process in-memory only, regex filters can be evaded by obfuscated payloads, and Python thread timeouts cannot forcibly kill blocked native DuckDB calls. Direct URL navigation to `/assistant` or `/scenarios` renders `Overview` until selected via sidebar (client-state SPA routing).

- **Scenario Sensitivity Is Non-Causal (`M9`)**: What-if outputs are `MODEL_BASED_SENSITIVITY_ESTIMATE` runs on historical models (NYC MTA, Kolkata CAMS Jan 2025, LA METR-LA 2012), never proven causal impacts; Kolkata transit demand, flood rainfall, accident hotspots, M4 rainfall/`24h`/`2025-01-31` NULL weather, M3 weather, and cross-domain cascades remain explicitly blocked. Empirical OOD bounds (`artifacts/reports/simulation/empirical_bounds.json`) are gitignored and regenerated via `scripts/build_m9_empirical_bounds.py`.

- **Kolkata Accident Labels Unavailable (`M6 CASE_A BLOCKED`)**: Real Geofabrik OSM roads are integrated (`33,881` segments / `4,125.424 km`) for `CASE_B_RELATIVE_ROAD_RISK` exposure, but `kolkata_accident_observations` remains `0` rows (`hotspot_z_score = 100% NULL`).
- **OSM Waterways & Flood Labels Unavailable (`M5`)**: `kolkata_waterways`, land-cover/imperviousness, and observed flood labels remain `NULL`; M5 is a rule-based terrain index (`RULE_BASED_INDEX`), not a flood probability model.
- **NYC Benchmark Scope (`M7`–`M8`)**: Transit demand forecasts and XAI attributions apply strictly to the `386`-station NYC MTA cohort. Kolkata GTFS contains static infrastructure topology only (`733` stops, `0` ridership records).
- **DST Collapsed Hour (`M7`)**: Upstream NYC MTA and ERA5 sources collapse `2026-11-01T05:00:00Z` (`DST_FALLBACK_UPSTREAM_COLLAPSED`); preserved as an explicit gap without interpolation.
- **Transit Statistical & XAI Caveats (`M7`–`M8`)**: Aggregate RMSE (`124.09–191.63`) is weighted toward high-volume Manhattan hubs, pooled `R²` (`0.9470–0.9780`) reflects cross-station variance, Saabas tree-path decomposition is path-order dependent (not Shapley coalition-averaged) and non-causal, and response `base_value`/`raw_prediction` scalars are rounded to 2 dp while `contribution` values remain unrounded.
- **Gridded Weather & CAMS Spatial Resolution**: ERA5 (~25 km) and CAMS (~45 km) are centroid-gridded series, not ward-level sensors; M4.9 documents multi-station bias against `13` OpenAQ v3 stations.
- **Legacy Ward Boundaries & DSM Bias**: DataMeet KMC boundaries represent 141 legacy wards; Copernicus GLO-30 reflects rooftop/canopy surface elevation (DSM).

### Future Development Roadmap (Planned — Not Yet Implemented)

| Module | Domain | Target Geographic Scope | Status |
| --- | --- | --- | --- |
| **Module 9** | What-If Scenario Simulation | Multi-City (non-causal sensitivity estimates with OOD bounds) | `Complete` |
| **Module 10** | Tool-Grounded AI Urban Intelligence Assistant | Multi-City (grounded strictly in real warehouse & model outputs) | `Complete (Offline Core) / Partial (External LLM & Dense Embeddings)` |
| **Module 11** | MLOps, CI/CD, Deployment & Hardening | Platform-Wide (SQLite/JSON tracking & registry, pipelines, monitoring, drift, Docker/Nginx, GitHub Actions CI) | `Complete (Local) / Partial (GitHub Runner & Live Cloud Deploy Pending)` |

---

## Documentation Index

- **Project Foundation**: [Project Vision](docs/PROJECT_VISION.md) · [System Architecture](docs/ARCHITECTURE.md) · [Modules](docs/MODULES.md) · [Development Roadmap](docs/DEVELOPMENT_ROADMAP.md)
- **Research & Methodology**: [Dataset Research](docs/DATASET_RESEARCH.md) · [Dataset Feasibility](docs/DATASET_FEASIBILITY.md) · [ML Strategy](docs/ML_STRATEGY.md) · [Evaluation Protocol](docs/EVALUATION_PROTOCOL.md)
- **Module 1 Engineering**: [Warehouse Architecture](docs/WAREHOUSE_ARCHITECTURE.md) · [API Architecture](docs/API_ARCHITECTURE.md) · [API Reference](docs/API_REFERENCE.md) · [Frontend Architecture](docs/FRONTEND_ARCHITECTURE.md) · [M1.7 Release Readiness](docs/M1_7_RELEASE_READINESS.md)
- **Module 2 Exploratory Intelligence**: [Module 2 Plan](docs/MODULE_2_EXPLORATORY_DATA_INTELLIGENCE_PLAN.md) · [M2.6 Report](docs/M2_6_IMPLEMENTATION.md) · [M2.7 Report](docs/M2_7_IMPLEMENTATION.md) · [M2.8 Report](docs/M2_8_IMPLEMENTATION.md) · [Verified Kolkata Findings](docs/MODULE_2_FINDINGS.md) · [M2.9 Final Validation](docs/M2_9_FINAL_VALIDATION.md)
- **Module 3 Traffic Forecasting**: [Module 3 Technical Documentation](docs/MODULE_3_TRAFFIC_FORECASTING.md)
- **Module 4 Air Quality Forecasting**: [M4 Plan](docs/MODULE_4_AIR_QUALITY_FORECASTING_PLAN.md) · [M4.3 Features & EDA](docs/MODULE_4_STAGE_3_FEATURES_AND_EDA.md) · [M4.4 Baselines](docs/MODULE_4_STAGE_4_BASELINES.md) · [M4.9 Ground-Truth Audit](docs/MODULE_4_STAGE_9_GROUND_TRUTH_AUDIT.md) · [M4.9 Validation Report](docs/M4_9_GROUND_TRUTH_VALIDATION_REPORT.md) · [M4.9 Checkpoint](docs/M4_9_FINAL_CHECKPOINT.md) · [M4.9 Completion Plan](docs/M4_9_COMPLETION_DATA_RECOVERY_PLAN.md) · [M4.9 Completion Report](docs/M4_9_COMPLETION_REPORT.md)
- **Module 5 Flood Susceptibility**: [M5 Data Audit](docs/MODULE_5_DATA_AUDIT.md) · [M5 Data Engineering](docs/MODULE_5_DATA_ENGINEERING.md) · [M5 EDA](docs/MODULE_5_EDA.md) · [M5 Modelling](docs/MODULE_5_MODELLING.md) · [M5 Evaluation](docs/MODULE_5_EVALUATION.md) · [M5 Final Report](docs/MODULE_5_FINAL_REPORT.md)
- **Module 6 Road Accident Intelligence**: [M6 Data Audit](docs/MODULE_6_DATA_AUDIT.md) · [M6 Data Engineering](docs/MODULE_6_DATA_ENGINEERING.md) · [M6 EDA](docs/MODULE_6_EDA.md) · [M6 Modelling](docs/MODULE_6_MODELLING.md) · [M6 Evaluation](docs/MODULE_6_EVALUATION.md) · [M6 Final Report](docs/MODULE_6_FINAL_REPORT.md) · [M6 Recovery Plan](docs/M6_COMPLETION_DATA_RECOVERY_PLAN.md) · [M6 Road Network Completion](docs/M6_ROAD_NETWORK_COMPLETION_REPORT.md) · [Final M1–M6 Audit](docs/FINAL_M1_M6_AUDIT.md)
- **Module 7 Transit Demand Forecasting**: [M7 Feasibility](docs/M7_DATA_FEASIBILITY_REPORT.md) · [M7.2 Engineering](docs/M7_2_TRANSIT_DATA_ENGINEERING.md) · [M7.2 Audit](docs/M7_2_INDEPENDENT_DATA_AUDIT.md) · [M7.2 DST Resolution](docs/M7_2_DST_RESOLUTION.md) · [M7.3 EDA & Features](docs/M7_3_TRANSIT_EDA_FEATURE_ENGINEERING.md) · [M7.3 Audit](docs/M7_3_INDEPENDENT_AUDIT.md) · [M7.4 Forecasting](docs/M7_4_TRANSIT_DEMAND_FORECASTING.md) · [M7.4 Audit](docs/M7_4_INDEPENDENT_AUDIT.md) · [M7.5 API & Dashboard](docs/M7_5_TRANSIT_API_DASHBOARD.md) · [M7.5 Audit](docs/M7_5_INDEPENDENT_AUDIT.md) · [M7.6 Live QA](docs/M7_6_TRANSIT_LIVE_QA.md) · [M7.6 Audit](docs/M7_6_INDEPENDENT_AUDIT.md)
- **Module 8 Explainable AI**: [M8.1 Feasibility](docs/M8_1_XAI_FEASIBILITY_REPORT.md) · [M8.2 Engine](docs/M8_2_XAI_ENGINE.md) · [M8.3 API & Dashboard](docs/M8_3_XAI_API_DASHBOARD.md) · [M8.4 Audit](docs/M8_4_INDEPENDENT_AUDIT.md) · [M8.5 Display Precision](docs/M8_5_XAI_DISPLAY_PRECISION.md) · [M8.6 Final Verification](docs/M8_6_FINAL_VERIFICATION.md)
- **Module 9 What-if Scenario Analysis**: [M9.1 Feasibility](docs/M9_1_SCENARIO_FEASIBILITY_REPORT.md) · [M9.2 Engine](docs/M9_2_SCENARIO_ENGINE.md) · [M9.3 API](docs/M9_3_SCENARIO_API.md) · [M9.4 Dashboard](docs/M9_4_SCENARIO_DASHBOARD.md) · [M9.5 Audit](docs/M9_5_FINAL_INDEPENDENT_AUDIT.md) · [M9 Final Completion Report](docs/M9_FINAL_COMPLETION_REPORT.md)
- **Module 10 AI Urban Intelligence Assistant**: [Architecture & Usage](docs/M10_ARCHITECTURE_AND_USAGE.md) · [M10.1 Feasibility](docs/M10_1_FEASIBILITY_REPORT.md) · [M10.2 Spec](docs/M10_2_SYSTEM_SPECIFICATION.md) · [M10.8 Eval](docs/M10_8_EVALUATION_REPORT.md) · [M10.11 Security Audit](docs/M10_11_SECURITY_RELIABILITY_AUDIT.md) · [M10.12 Independent Audit](docs/M10_INDEPENDENT_AUDIT.md) · [M10 Final Completion Report](docs/M10_FINAL_COMPLETION_REPORT.md)
- **Module 11 MLOps, CI/CD & Production Hardening**: [M11.1 Feasibility](docs/M11_1_FEASIBILITY_REPORT.md) · [M11.2 Experiment Tracking](docs/M11_2_EXPERIMENT_TRACKING.md) · [M11.3 Model Registry](docs/M11_3_MODEL_REGISTRY.md) · [M11.4 Pipelines](docs/M11_4_PIPELINE_ENGINEERING.md) · [M11.5 Monitoring](docs/M11_5_MONITORING.md) · [M11.6 Drift Detection](docs/M11_6_DRIFT_DETECTION.md) · [M11.7 CI/CD](docs/M11_7_CICD.md) · [M11.8 Deployment](docs/M11_8_DEPLOYMENT.md) · [M11.9 Production Hardening](docs/M11_9_PRODUCTION_HARDENING.md) · [M11.10 Independent Audit](docs/M11_INDEPENDENT_AUDIT.md) · [M11 Final Completion Report](docs/M11_FINAL_COMPLETION_REPORT.md)
- **Project-Wide Final Review & Demo**: [Final Project Audit (M1–M11)](docs/FINAL_PROJECT_AUDIT.md) · [Final Architecture](docs/FINAL_ARCHITECTURE.md) · [Final Data & Model Inventory](docs/FINAL_DATA_AND_MODEL_INVENTORY.md) · [Final Reproducibility & 5-Min Demo Guide](docs/FINAL_REPRODUCIBILITY_GUIDE.md)
- **Release Preparation**: [GitHub Upload Audit (M1–M8)](docs/GITHUB_UPLOAD_AUDIT_M1_M8.md)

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
- **OpenAQ** — Air quality station metadata and observations (subject to OpenAQ API v3 and upstream CPCB/WBPCB/station provider licenses).
- **NY State Open Data / MTA** — Subway Hourly Ridership benchmark dataset (`BENCHMARK_CITY`, New York City).
- **WBTC / Kolkata GTFS Static Feed** — Static stop and ward infrastructure topology only (no passenger ridership records).
