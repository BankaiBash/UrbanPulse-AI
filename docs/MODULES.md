# UrbanPulse AI — Module Definitions & Dependencies

This document specifies the responsibilities, inputs, outputs, interactive demonstration target, and dependencies for every module (Module 0 through Module 11).

---

## Module Dependency Graph

```mermaid
flowchart TD
    M0["M0: Project Foundation"]
    M1["M1: Urban Data Engineering"]
    M2["M2: Exploratory Data Intelligence"]
    M3["M3: Traffic Congestion Forecasting"]
    M4["M4: Air Quality Forecasting"]
    M5["M5: Flood Susceptibility Mapping"]
    M6["M6: Accident Hotspot Detection"]
    M7["M7: Public Transport Demand Forecasting"]
    M8["M8: Explainable AI (SHAP)"]
    M9["M9: What-If Scenario Simulation"]
    M10["M10: AI Urban Intelligence Assistant"]
    M11["M11: MLOps, Testing & Deployment"]

    M0 --> M1
    M1 --> M2
    M2 --> M3
    M2 --> M4
    M2 --> M5
    M2 --> M6
    M2 --> M7
    M3 --> M8
    M4 --> M8
    M5 --> M8
    M6 --> M8
    M7 --> M8
    M8 --> M9
    M3 --> M9
    M4 --> M9
    M5 --> M9
    M6 --> M9
    M7 --> M9
    M8 --> M10
    M9 --> M10
    M3 --> M10
    M4 --> M10
    M5 --> M10
    M6 --> M10
    M7 --> M10
    M1 --> M11
    M9 --> M11
    M10 --> M11
```

---

## Detailed Module Specifications

### Module 0 — Project Foundation
- **Purpose**: Establish repository layout, architecture, governance, documentation, and evaluation standards before writing application code.
- **Depends on**: None.
- **Outputs**: Folder hierarchy, `README.md`, `.gitignore`, and the five core `docs/` specifications.
- **Interactive Demo**: N/A (architecture review and approval gate).

---

### Module 1 — Urban Data Engineering
- **Purpose**: Build reliable, reproducible pipelines that ingest verified Kolkata datasets, validate quality, harmonize schemas/CRS/timezones, and materialize analytics-ready Parquet/GeoParquet tables and a DuckDB warehouse.
- **Depends on**: Module 0.
- **Key Responsibilities**:
  - Define `configs/cities/kolkata.yaml` and configuration schema.
  - Catalog verified real-world data sources with explicit licenses, URLs, update cadence, and provenance metadata.
  - Implement ingestion adapters, raw checksum manifests, and schema/range/CRS/missingness validators.
  - Materialize `data/interim/`, `data/processed/`, `data/geospatial/`, and DuckDB views.
- **Key Outputs**: Validated Parquet/GeoParquet tables, data catalog manifest, automated data-quality report.
- **Interactive Demo**: Reproducible CLI pipeline + interactive data catalog / quality profile viewer (record counts, spatial coverage, missingness, provenance badges).
- **Planned Dependencies**: `pandas`, `numpy`, `pyarrow`, `duckdb`, `geopandas`, `shapely`, `pydantic`, `pyyaml`, `pytest` (introduced only when needed).

---

### Module 2 — Exploratory Data Intelligence
- **Purpose**: Turn curated datasets into actionable spatio-temporal insights before modeling.
- **Depends on**: Module 1.
- **Key Responsibilities**:
  - Temporal profiling (hourly, weekday/weekend, seasonal, monsoon vs. dry-season patterns).
  - Spatial profiling (choropleths, density surfaces, coverage gaps, boundary checks).
  - Missingness, outlier, and station/sensor drift diagnostics.
  - Correlation and cross-domain hypothesis testing (e.g., rainfall vs. traffic/flooding, meteorology vs. AQI).
- **Key Outputs**: Structured analytical summaries, diagnostic tables, feature hypotheses for downstream ML modules.
- **Interactive Demo**: Interactive spatio-temporal explorer (Plotly charts + map overlays with filtering by zone, date range, and domain).

---

### Module 3 — Traffic Congestion Forecasting
- **Purpose**: Predict short-horizon road traffic congestion levels / travel-time indices across corridors or grid zones.
- **Depends on**: Modules 1–2 (and shared evaluation harness).
- **Key Responsibilities**:
  - Build lag, rolling, calendar, holiday, and weather-aligned features without target leakage.
  - Compare naive/seasonal baselines against linear/tree-based regressors or classifiers (Scikit-learn, LightGBM, XGBoost).
  - Time-series expanding/rolling-origin evaluation and peak vs. off-peak error breakdown.
- **Key Outputs**: Registered model artifact, corridor/zone forecast table, residual diagnostics.
- **Interactive Demo**: Horizon forecast map & corridor timeline comparing observed historical values vs. predicted values and error bands.

---

### Module 4 — Air Quality Forecasting
- **Purpose**: Forecast key air quality metrics (e.g., PM2.5, PM10, NO₂, or derived NAQI category where source inputs exist) using station observations and meteorological context.
- **Depends on**: Modules 1–2.
- **Key Responsibilities**:
  - Multi-horizon forecasting (e.g., +6h, +24h, +48h as supported by data resolution).
  - Seasonal stratification (winter inversion episodes vs. monsoon washout).
  - Explicit handling of missing sensor readings and station-level generalization checks.
- **Key Outputs**: Station/zone forecasts, threshold-exceedance probabilities, NAQI classification metrics.
- **Interactive Demo**: Live-style station forecast explorer with pollutant breakdown, historical vs. forecast curves, and official category thresholds.

---

### Module 5 — Flood Susceptibility Mapping
- **Purpose**: Estimate spatial flood/waterlogging susceptibility across Kolkata using real geospatial layers (elevation/DEM, terrain derivatives, rainfall, land cover, drainage proximity, and documented historical waterlogging records if verified).
- **Depends on**: Modules 1–2.
- **Key Responsibilities**:
  - Raster-to-vector feature extraction (`rasterio`, `geopandas`, `shapely`).
  - Spatial cross-validation (block/ward splits) to prevent geographic autocorrelation leakage.
  - Probability calibration and ranking evaluation (ROC-AUC, PR-AUC, Brier score, top-k recall).
- **Key Outputs**: Gridded/ward susceptibility GeoParquet + GeoJSON layers with calibrated risk tiers.
- **Interactive Demo**: Interactive risk map with layer toggles (elevation, slope, rainfall intensity, susceptibility score, historical records) and zone inspection.

---

### Module 6 — Accident Hotspot Detection
- **Purpose**: Identify statistically significant road accident hotspots and predict elevated-risk zones/time windows.
- **Depends on**: Modules 1–2.
- **Key Responsibilities**:
  - Spatial point-pattern analysis (e.g., Kernel Density Estimation, Getis-Ord Gi* or DBSCAN clustering where appropriate).
  - Exposure-aware normalization (where road length or traffic proxies are available).
  - Risk-scoring model evaluated with spatial/temporal holdouts and precision@k / hit-rate metrics.
- **Key Outputs**: Hotspot cluster polygons, risk scores by segment/grid/time window, contributing road-environment summaries.
- **Interactive Demo**: Hotspot map distinguishing *observed historical clusters* from *model-estimated risk zones*, filterable by time of day and severity (if present in source data).

---

### Module 7 — Public Transport Demand Forecasting
- **Purpose**: Forecast ridership or service demand across available public transport modes/corridors/stations.
- **Depends on**: Modules 1–2 (optional enrichment from M3 traffic signals).
- **Key Responsibilities**:
  - Station/route-level temporal demand features (weekday/weekend, holidays, weather, events).
  - Baseline vs. gradient-boosted demand forecasting models with peak-hour accuracy checks.
  - Identification of capacity-stress windows (clearly flagged relative to real or stated capacity assumptions).
- **Key Outputs**: Route/station demand forecast tables, error metrics by peak/off-peak and route tier.
- **Interactive Demo**: Route/station demand dashboard showing historical ridership vs. predicted demand and peak-load windows.

---

### Module 8 — Explainable AI (SHAP)
- **Purpose**: Provide transparent, model-faithful global and local explanations across all predictive modules (M3–M7).
- **Depends on**: Modules 3–7.
- **Key Responsibilities**:
  - Compute global feature importance and dependence relationships using SHAP.
  - Compute local prediction explanations (waterfall / force contributions) per zone, station, or timestamp.
  - Surface sanity checks (detecting spurious proxies or leakage indicators).
- **Key Outputs**: Serialized SHAP explanation tables/payloads served via API.
- **Interactive Demo**: Click any zone/station/forecast point to inspect top positive and negative risk drivers alongside global summary plots.

---

### Module 9 — What-If Scenario Simulation
- **Purpose**: Enable planners to run controlled counterfactual perturbations (e.g., +20% rainfall, traffic demand shift, emission reduction) through trained models (M3–M7) and compare baseline vs. scenario outcomes.
- **Depends on**: Modules 3–8.
- **Key Responsibilities**:
  - Enforce domain plausibility bounds so inputs do not extrapolate blindly outside training support.
  - Flag extrapolation warnings whenever perturbations fall outside observed historical quantiles.
  - Label every output explicitly as `SIMULATED` with baseline delta metrics.
- **Key Outputs**: Scenario comparison engine, delta maps, sensitivity curves, extrapolation warnings.
- **Interactive Demo**: Interactive slider-based command-centre panel showing side-by-side baseline vs. simulated maps/charts and delta attribution.

---

### Module 10 — AI Urban Intelligence Assistant
- **Purpose**: Provide a natural-language query interface grounded strictly in UrbanPulse AI's real data warehouse, registered model outputs, SHAP explanations, and simulation results.
- **Depends on**: Modules 3–9.
- **Key Responsibilities**:
  - Use structured tool-calling / retrieval over real backend endpoints—no hallucinated statistics.
  - Cite the exact dataset, model version, timestamp, and provenance badge (`REAL_OBSERVED`, `HISTORICAL`, `MODEL_PREDICTED`, `SIMULATED`) in every answer.
  - Clearly refuse or flag questions outside available data coverage.
- **Key Outputs**: Grounded query API and chat/briefing panel inside the command-centre UI.
- **Interactive Demo**: Ask analytical questions (e.g., comparing high-risk zones or explaining a forecast spike) and inspect cited source records and chart triggers.

---

### Module 11 — MLOps, Testing & Deployment
- **Purpose**: Harden the complete platform for reproducibility, automated quality gates, observability, and containerized execution.
- **Depends on**: Modules 1–10.
- **Key Responsibilities**:
  - MLflow experiment tracking and model registry integration.
  - Data/prediction drift monitoring stubs and scheduled re-evaluation pipelines.
  - Comprehensive `pytest` suite (unit, integration, data quality, API contract).
  - Docker Compose orchestration (`frontend`, `backend`, `postgres-postgis`, optional `mlflow`) and GitHub Actions CI workflows.
- **Key Outputs**: Reproducible CI/CD definitions, container setup, operational runbook.
- **Interactive Demo**: Passing test/validation pipeline, MLflow run comparison UI, and locally running containerized stack (no cloud deployment without approval).
