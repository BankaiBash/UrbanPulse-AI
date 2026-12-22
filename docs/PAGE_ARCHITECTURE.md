# UrbanPulse AI — Page & Navigation Architecture

This document defines the navigation hierarchy, layout blueprint, core widgets, and data bindings for all **12 planned application pages**.

> **Scope Note**: No pages are implemented yet. This specification guides incremental full-stack builds as each module reaches readiness.

---

## 1. Global Navigation Structure

### Persistent Left Rail (`220px` expanded / `56px` collapsed)

Grouped logically into 4 concise operational categories:

- **Overview**
  1. `Command Centre` *(Default landing view)*
- **Data & Exploration**
  2. `Data Pipeline Monitor` *(M1)*
  3. `Exploratory Analytics` *(M2)*
- **Urban Intelligence**
  4. `Air Quality Intelligence` *(M4 — Primary Kolkata)*
  5. `Flood Intelligence` *(M5 — Primary Kolkata)*
  6. `Traffic Intelligence` *(M3 — Benchmark City)*
  7. `Accident Hotspots` *(M6 — Benchmark City)*
  8. `Transport Demand` *(M7 — Benchmark City)*
- **AI, Simulation & MLOps**
  9. `Model Laboratory` *(M3–M8)*
  10. `Scenario Simulator` *(M9)*
  11. `AI Intelligence Assistant` *(M10)*
  12. `Model Monitoring` *(M11)*

### Global Top Context Bar (`48px`)
- Active page title & concise subtitle/domain tag
- **City Selector** (`Kolkata, IN` default; switches transparently to clearly labeled `Benchmark City` views for M3/M6/M7)
- Active **Date / Time Window** picker
- Active **Provenance Badge strip** (dynamically reflects visible layers)
- Compact `Export` action button

---

## 2. Detailed Page Specifications

### Page 1 — Command Centre
- **Layout**: Full-bleed **map-first** workspace (70% map, 30% docked right summary/inspector rail, optional bottom playback bar).
- **Primary Visual**: Interactive dark city map with toggleable domain overlays (AQI stations, elevation/flood layer, roads/waterways, ward boundaries).
- **Key Panels**: Compact domain status strip (only real metrics from loaded modules), selected zone/station inspector, quick launch links to deep-dive pages, dynamic insight summary.
- **Responsive**: On mobile, full-width map (`55vh`) + draggable bottom sheet.
- **Dependencies**: FastAPI summary + spatial layers (starts useful from M2/M4 onward).

### Page 2 — Data Pipeline Monitor
- **Layout**: Analytical grid (top KPI health strip → horizontal DAG stage diagram → column-level quality table).
- **Primary Visual**: Data cleaning pipeline visualization (`raw` → `interim` → `processed` → `DuckDB`).
- **Key Panels**: Source catalog with license/update notes, record count waterfall, schema/CRS/range check matrix (`PASS`/`WARN`/`FAIL`), missingness heatmap per column.
- **Provenance**: `REAL_OBSERVED` / `HISTORICAL` pipeline metadata.
- **Connected Demo**: Demo #8 (Data Cleaning Pipeline Visualization), Demo #10 (Report Export).

### Page 3 — Exploratory Analytics
- **Layout**: Split workspace (linked mini-map + filter bar at top/left, multi-chart Plotly grid right).
- **Primary Visual**: Temporal profiles (hourly/weekday/seasonal), spatial choropleths, distribution/outlier diagnostics, cross-variable correlation matrix.
- **Key Panels**: Dynamic statistical insight cards (with exact `n` and date range), missingness calendar, raw-data preview table.
- **Connected Demo**: Demo #3 (Layer Switching), Demo #9 (Dynamic Statistical Insights), Demo #10 (Export).

### Page 4 — Air Quality Intelligence *(Hero Kolkata ML Page)*
- **Layout**: Map-first (station locations + interpolated/layer context) + right prediction inspector + lower time-series comparison tray.
- **Primary Visual**: Kolkata monitoring stations colored by real PM2.5/PM10/NAQI status with forecast playback.
- **Key Panels**: Station forecast vs. actual curve (+6h/+24h/+48h + baseline + uncertainty band), pollutant breakdown bar, CPCB NAQI category reference strip, seasonal error slice, local SHAP driver card.
- **Provenance**: `REAL_OBSERVED` / `HISTORICAL` + `MODEL_PREDICTED`.
- **Connected Demos**: #1, #2, #3, #4, #6.

### Page 5 — Flood Intelligence *(Hero Kolkata Geospatial Page)*
- **Layout**: Map-first with floating raster/vector layer controls + right terrain/risk inspector.
- **Primary Visual**: Multi-layer geospatial map (Copernicus GLO-30 DEM elevation, slope/TWI, OSM canals/drainage, KMC ward/grid susceptibility tiers).
- **Key Panels**: Risk tier legend (with **DSM vs. DTM** methodological caveat badge), rainfall event context, spatial CV diagnostics, calibration/PR-AUC summary, local SHAP terrain drivers (when supervised labels are verified).
- **Provenance**: Explicitly distinguishes `REAL_OBSERVED` terrain/rain from `MODEL_PREDICTED` (or `RULE_BASED_INDEX` if fallback).
- **Connected Demos**: #3, #6, #10.

### Page 6 — Traffic Intelligence *(Benchmark City — Clear Banner)*
- **Layout**: Map-first highway sensor network + right corridor inspector + bottom time playback bar.
- **Primary Visual**: Sensor-node speed/congestion map with animated playback (`METR-LA` / `PEMS-BAY`).
- **Banner**: Persistent `BENCHMARK CITY — NOT KOLKATA` chip in top context bar.
- **Key Panels**: Horizon forecast vs. actual curve (`+15m`/`+30m`/`+60m`), peak vs. off-peak error breakdown, sensor adjacency context, SHAP drivers.
- **Connected Demos**: #1, #2, #4, #6.

### Page 7 — Accident Hotspots *(Benchmark City — Clear Banner)*
- **Layout**: Map-first density & cluster view + right filter/cluster inspector.
- **Primary Visual**: Toggle between **Observed Historical Clusters** (KDE/DBSCAN) and **Model-Estimated Risk Cells** (`NYC Collisions` or `UK STATS19`).
- **Banner**: Persistent `BENCHMARK CITY — NOT KOLKATA` chip (with optional read-only Kolkata macro MoRTH/NCRB comparison note).
- **Key Panels**: Hit Rate@k% & PAI summary, time-of-day distribution, severity/contributing-factor breakdown.
- **Connected Demos**: #1, #3, #9.

### Page 8 — Transport Demand *(Benchmark City — Clear Banner)*
- **Layout**: Map-first station network + right station demand inspector + bottom weekly playback bar.
- **Primary Visual**: Station-complex ridership map (`NYC MTA Subway Hourly Ridership`).
- **Banner**: Persistent `BENCHMARK CITY — NOT KOLKATA` chip.
- **Key Panels**: Actual vs. predicted ridership (`+1h`/`+24h`/`+168h` vs. same-hour-last-week baseline), WAPE by station tier and peak/off-peak, holiday effect slice.
- **Connected Demos**: #1, #2, #4, #6.

### Page 9 — Model Laboratory
- **Layout**: Structured 12-column analytical workbench (domain selector header → benchmark table → evaluation & SHAP split grid).
- **Primary Visual**: Cross-model benchmark chart (baseline vs. candidate models), residual diagnostics (predicted vs. actual scatter, error distribution, calibration curve), global & local SHAP panels.
- **Key Panels**: Run metadata manifest (train/val/test dates, split method, feature list, git/artifact ID), promotion status badge (`PROMOTED` vs. `DIAGNOSTIC ONLY`).
- **Connected Demos**: #4, #5, #6, #10.

### Page 10 — Scenario Simulator
- **Layout**: Left control rail (bounded *what-if* sliders + scenario presets) + main split/delta visualization (map + comparative charts).
- **Primary Visual**: Side-by-side `Baseline` vs. `Simulated` map/chart with diverging delta ramp.
- **Key Panels**: Prominent **`SIMULATED`** provenance banner, extrapolation warning chips when inputs leave training support, net delta KPI strip, attribution of which slider drove the change.
- **Connected Demos**: #7, #10.

### Page 11 — AI Intelligence Assistant
- **Layout**: Dual-pane briefing layout (left conversational query thread, right evidence & citation inspector showing live SQL/API tool outputs and embedded mini-charts).
- **Visual Style**: Restrained enterprise analyst interface — **no robot avatars, sparkles, or glowing chat bubbles**.
- **Rules**: Every factual answer displays linked citations (`source_dataset`, `model_version`, `data_type`, `timestamp`) and refuses queries outside loaded data coverage.
- **Connected Demos**: #9, #10.

### Page 12 — Model Monitoring
- **Layout**: Analytical grid (top health summary → drift timelines → latency/error logs).
- **Primary Visual**: Feature distribution drift (PSI / KS statistics), rolling out-of-sample error vs. baseline, data freshness & sensor outage timeline.
- **Key Panels**: MLflow run links, automated quality check history, retraining trigger status (read-only indicators until automated pipelines are approved).
- **Connected Demos**: #5, #10.

---

## 3. Incremental Build Plan (When Frontend Starts)

1. **Shell & Design Tokens First**: Build the deep navy layout shell, left rail, top context bar, provenance badges, and reusable empty/loading/error components (no fake data).
2. **First Data-Backed Pages**: Implement `Data Pipeline Monitor` (M1) + `Exploratory Analytics` (M2) + minimal `Command Centre` map centered on Kolkata.
3. **Hero Kolkata ML Pages**: `Air Quality Intelligence` (M4) → `Model Laboratory` (SHAP/Benchmarks) → `Flood Intelligence` (M5).
4. **Benchmark Multi-City Pages**: `Accident Hotspots` (M6) → `Transport Demand` (M7) → `Traffic Intelligence` (M3).
5. **Decision & Ops Layer**: `Scenario Simulator` (M9) → `AI Intelligence Assistant` (M10) → `Model Monitoring` (M11).
