# UrbanPulse AI — Development Roadmap

Development proceeds strictly **one module at a time**, with an explicit review and approval gate between stages. No module begins until the preceding gate is accepted.

---

## Phased Delivery Plan

| Phase | Module | Key Deliverables | Exit / Approval Gate |
| --- | --- | --- | --- |
| **Phase 0** | **M0: Project Foundation** | Repo structure, `README.md`, `.gitignore`, 5 core `docs/` specs | User approves architecture & module plan |
| **Phase 1** | **M1: Urban Data Engineering** | `configs/cities/kolkata.yaml`, verified source catalog, ingestion & validation pipelines, Parquet/GeoParquet + DuckDB warehouse | All ingested sources verified, provenance-tagged, and passing data-quality tests |
| **Phase 2** | **M2: Exploratory Data Intelligence** | Spatio-temporal profiling modules, cross-domain diagnostics, EDA interactive view | Insights documented; modeling feasibility confirmed per domain |
| **Phase 3** | **M3: Traffic Congestion Forecasting** | Feature pipeline, baseline + ML models, rolling-origin CV, API + interactive view | Beats baseline with documented peak/off-peak metrics |
| **Phase 4** | **M4: Air Quality Forecasting** | Multi-horizon AQI/pollutant models, seasonal evaluation, API + interactive view | Beats persistence/seasonal baselines; provenance labeled |
| **Phase 5** | **M5: Flood Susceptibility Mapping** | DEM/terrain/rainfall geospatial features, spatial CV, calibrated risk map | Validated spatial generalization; raster/vector layers verified |
| **Phase 6** | **M6: Accident Hotspot Detection** | Spatial clustering, risk scoring, exposure-aware evaluation, interactive map | Observed clusters clearly separated from predicted risk |
| **Phase 7** | **M7: Public Transport Demand Forecasting** | Station/route demand models, holiday/weather features, interactive view | Verified accuracy across peak/off-peak windows |
| **Phase 8** | **M8: Explainable AI (SHAP)** | Global & local SHAP explainers for M3–M7, explanation API + UI panels | Explanations faithful to registered models; sanity checks passed |
| **Phase 9** | **M9: What-If Scenario Simulation** | Bounded counterfactual engine, extrapolation warnings, side-by-side UI | All scenario outputs tagged `SIMULATED` with baseline deltas |
| **Phase 10** | **M10: AI Urban Intelligence Assistant** | Tool-grounded NL query service over real API/DB outputs, citation UI | Zero unsupported numeric claims; cites provenance & model versions |
| **Phase 11** | **M11: MLOps, Testing & Deployment** | MLflow tracking, drift checks, full CI workflows, Docker Compose setup | Green test suite; reproducible local containerized launch |

---

## Sequencing Rationale for Backend & Frontend

Rather than building an empty UI shell in Module 0, serving and presentation layers evolve incrementally alongside real data and models:

1. **Modules 1–2**: Python 3.12 data engineering & analytics core (`DuckDB` + `Parquet`). Lightweight interactive inspection (e.g., standalone Plotly HTML or minimal prototype) may be used to verify data quickly before committing to full frontend scaffolding.
2. **First Full-Stack Slice (around Module 2 or 3)**: Stand up the core **FastAPI** backend (`backend/`) and **React + TypeScript + Vite + Tailwind** command-centre shell (`frontend/`) with map canvas and provenance badges—immediately powered by real Kolkata data.
3. **Modules 4–10**: Plug each new module cleanly into the established FastAPI router and React navigation panel without rewriting the core shell.
4. **Module 11**: Containerize, automate CI checks, and document deployment procedures.

---

## Dependency Introduction Strategy

Dependencies are installed **only when a module needs them**:

- **M0**: None (documentation & structure only).
- **M1**: Core Python 3.12 data/geo stack (`pandas`, `numpy`, `pyarrow`, `duckdb`, `geopandas`, `shapely`, `pydantic`, `pyyaml`, `pytest`).
- **M2**: Visualization & stats (`plotly`, `scipy`).
- **M3–M4**: ML core (`scikit-learn`, `lightgbm`, `xgboost`, `joblib`).
- **M5**: Raster processing (`rasterio`).
- **M6**: Spatial statistics / clustering (`scikit-learn`, optional `libpysal`/`esda` only if justified).
- **M8**: Explainability (`shap`).
- **Serving slice**: `fastapi`, `uvicorn`, `sqlalchemy`, `psycopg` + React/TypeScript/Vite/Tailwind/MapLibre or Leaflet/Plotly on Node.
- **M11**: `mlflow`, Docker, GitHub Actions.

---

## Risk Register & Mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Incomplete or inconsistent public Kolkata data | High | Audit real data availability first in Module 1; adapt spatial/temporal granularity honestly instead of fabricating missing records |
| Spatial/temporal data leakage inflating metrics | High | Enforce shared splitters (rolling-origin time splits & spatial block CV) defined in `docs/EVALUATION_PROTOCOL.md` |
| Overfitting on small urban datasets | Medium | Always benchmark against simple baselines; prefer regularized/shallow tree models with cross-validation |
| CPU/RAM bottlenecks on Windows 11 laptop | Medium | Use Parquet/DuckDB streaming scans, float32 where safe, and bounded spatial grids |
| Confusing simulated scenarios with real forecasts | High | Enforce mandatory `data_type` provenance field in schemas and visible UI badges |
| Scope creep across 11 modules | Medium | Strict single-module execution with approval gates |
