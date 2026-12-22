# UrbanPulse AI — System Architecture

## 1. Architectural Principles

1. **Layered Separation of Concerns**: Data ingestion, feature engineering, modeling, explainability, serving, and UI live in distinct modules with narrow, typed interfaces.
2. **City-Agnostic Core**: `src/urbanpulse/` operates on city configuration objects (`configs/cities/<city_id>.yaml`) and standardized schemas rather than hardcoded Kolkata constants.
3. **File-First Analytics + Spatial Serving DB**: Use columnar **Parquet** files queried via **DuckDB** for fast, local, zero-ops analytical development on Windows 11; introduce **PostgreSQL + PostGIS** when persistent multi-user API serving and spatial indexing are required.
4. **CPU-First Performance**: Prefer efficient vectorized processing (Pandas/NumPy/DuckDB/GeoPandas) and CPU-native models (Scikit-learn, LightGBM, XGBoost) over GPU-dependent architectures.
5. **Provenance by Construction**: Every processed dataset, prediction table, and API payload carries metadata indicating `data_type` (`REAL_OBSERVED`, `HISTORICAL`, `MODEL_PREDICTED`, `SIMULATED`), `source_name`, `generated_at`, `model_version`, and `city_id`.
6. **Incremental Dependency Adoption**: Dependencies are added module by module rather than upfront.

---

## 2. High-Level System Diagram

```mermaid
flowchart TD
    subgraph Sources["External & Public Data Sources"]
        S1["Verified Official / Open Datasets"]
        S2["Geospatial Boundaries & Elevation Rasters"]
        S3["Weather & Environmental Archives"]
    end

    subgraph DataLayer["Data Engineering Layer (Module 1)"]
        RAW["data/raw/ (Immutable)"]
        INT["data/interim/ (Cleaned & Standardized)"]
        PROC["data/processed/ (Parquet Feature Marts)"]
        GEO["data/geospatial/ (GeoParquet / GeoJSON / GeoTIFF)"]
        DUCK["DuckDB Analytical Warehouse (data/warehouses/)"]
    end

    subgraph AnalyticsML["Analytics, ML & XAI Core (Modules 2–9)"]
        EDA["EDA & Spatial-Temporal Diagnostics (M2)"]
        FEAT["Feature Engineering Pipelines"]
        MODS["Domain Models: Traffic (M3), AQI (M4), Flood (M5), Accidents (M6), Transit (M7)"]
        EVAL["Evaluation Harness & Registry (MLflow)"]
        XAI["Explainable AI — SHAP (M8)"]
        SIM["What-If Scenario Engine (M9)"]
    end

    subgraph Serving["Serving & Intelligence Layer (Modules 10–11)"]
        PG["PostgreSQL + PostGIS (Spatial API Store)"]
        API["FastAPI Backend (Pydantic + SQLAlchemy)"]
        ASST["AI Urban Intelligence Assistant (M10)"]
    end

    subgraph Client["Presentation Layer"]
        UI["React + TypeScript + Vite + Tailwind CSS"]
        MAP["MapLibre / Leaflet Geospatial Canvas"]
        CHART["Plotly Interactive Analytics"]
    end

    S1 --> RAW
    S2 --> RAW
    S3 --> RAW
    RAW --> INT
    INT --> PROC
    INT --> GEO
    PROC --> DUCK
    GEO --> DUCK
    DUCK --> EDA
    DUCK --> FEAT
    FEAT --> MODS
    MODS --> EVAL
    EVAL --> XAI
    MODS --> SIM
    EVAL --> PG
    GEO --> PG
    PROC --> API
    PG --> API
    XAI --> API
    SIM --> API
    ASST --> API
    API --> UI
    UI --> MAP
    UI --> CHART
```

---

## 3. Data Flow: Raw Data to Predictions & UI

```mermaid
flowchart LR
    A["1. Ingest<br/>(Immutable Raw)"] --> B["2. Validate<br/>(Schema, CRS, Range)"]
    B --> C["3. Harmonize<br/>(UTC/Local TS, CRS, City ID)"]
    C --> D["4. Transform<br/>(Parquet / GeoParquet)"]
    D --> E["5. Feature Mart<br/>(Lags, Rolling, Spatial Joins)"]
    E --> F["6. Train & Evaluate<br/>(Leak-Free Splits + Baselines)"]
    F --> G["7. Register<br/>(Artifacts + Metrics + Metadata)"]
    G --> H["8. Explain & Score<br/>(Batch Forecasts + SHAP)"]
    H --> I["9. Serve<br/>(FastAPI + Provenance Tags)"]
    I --> J["10. Visualize<br/>(Maps, Charts, Scenarios)"]
```

### Key Stage Contracts

| Stage | Location | Format | Key Guarantees |
| --- | --- | --- | --- |
| Raw | `data/raw/<city>/<source>/` | Original (CSV, JSON, GeoJSON, TIFF, etc.) | Read-only after download; checksum/source manifest recorded |
| Interim | `data/interim/<city>/` | Parquet / GeoParquet | Standardized column names, dtypes, timestamps, CRS (`EPSG:4326`) |
| Processed | `data/processed/<city>/` | Parquet | Deduplicated, validated, feature-ready analytical tables |
| Geospatial | `data/geospatial/<city>/` | GeoParquet / GeoJSON / GeoTIFF | Validated geometries, documented projected & geographic CRS |
| Reference | `data/reference/` | CSV / YAML / JSON | Official lookup tables (e.g., AQI breakpoints, city config schemas) |
| Warehouse | `data/warehouses/` | DuckDB (`.duckdb`) | SQL query layer over Parquet tables for EDA & feature builds |
| Model Artifacts | `artifacts/models/<domain>/<run_id>/` | Joblib / native booster + JSON manifest | Model binary, feature list, training window, evaluation metrics |
| Reports | `artifacts/reports/` | HTML / JSON / Markdown | Automated data quality and evaluation reports |

---

## 4. Coordinate Reference System (CRS) Strategy

- **Storage & Web Mapping**: Always store vector interchange layers in `EPSG:4326` (WGS 84 lat/lon) for compatibility with MapLibre, Leaflet, and GeoJSON.
- **Metric Geospatial Computation**: Reproject into the city's configured local projected CRS (for Kolkata: **UTM Zone 45N, `EPSG:32645`**) before computing distances, buffers, densities, slopes, or areas.
- **Validation**: Every geospatial loader verifies CRS presence and geometry validity (`is_valid`) before persisting interim/processed outputs.

---

## 5. Repository Structure

| Path | Responsibility |
| --- | --- |
| `configs/cities/` | Declarative per-city configuration files (starting with Kolkata in Module 1) |
| `configs/models/` | Hyperparameter and validation split configs per model domain |
| `data/` | Layered data lake (gitignored contents; tracked structure via `.gitkeep`) |
| `artifacts/` | Trained models, evaluation reports, and local MLflow tracking store (gitignored) |
| `src/urbanpulse/common/` | Shared configuration loader, logging, provenance schemas, CRS/time helpers |
| `src/urbanpulse/data_engineering/` | Ingestion, validation, harmonization, DuckDB warehouse builders (M1) |
| `src/urbanpulse/eda/` | Statistical summaries, spatio-temporal profiling, anomaly scans (M2) |
| `src/urbanpulse/features/` | Reusable temporal, lag, weather, and spatial feature builders |
| `src/urbanpulse/models/<domain>/` | Domain trainers, predictors, and baseline models (M3–M7) |
| `src/urbanpulse/explainability/` | SHAP global/local explainers and attribution serializers (M8) |
| `src/urbanpulse/simulation/` | Counterfactual perturbation engine and guardrails (M9) |
| `src/urbanpulse/assistant/` | Grounded RAG / tool-calling urban assistant over real API outputs (M10) |
| `src/urbanpulse/evaluation/` | Shared metrics, splitters, calibration checks, benchmark tables |
| `backend/app/` | FastAPI application, routes, Pydantic schemas, DB services |
| `frontend/` | React + TypeScript + Vite + Tailwind CSS command-centre UI |
| `scripts/` | CLI entry points for reproducible pipeline runs |
| `notebooks/` | Optional exploratory scratchpads (no production logic) |
| `tests/` | Unit, integration, and data-quality test suites (`pytest`) |
| `infra/` | Dockerfiles, Docker Compose, PostgreSQL/PostGIS init scripts |
| `.github/workflows/` | CI workflows for linting, testing, and validation (M11) |
| `docs/` | Architecture, vision, roadmap, module specs, and evaluation standards |

---

## 6. Deployment & Runtime Environments

- **Development (Modules 0–10)**: Windows 11, Python 3.12 virtual environment, local Parquet + DuckDB, optional local PostgreSQL/PostGIS container when serving layer is built.
- **Containerized Target (Module 11)**: Multi-service Docker Compose stack (`frontend`, `backend`, `postgres-postgis`, optional `mlflow`). No deployment occurs without explicit user approval.
