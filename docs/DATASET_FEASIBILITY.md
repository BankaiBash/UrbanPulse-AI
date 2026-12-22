# UrbanPulse AI — Dataset Feasibility Assessment

This assessment honestly classifies every UrbanPulse AI module based on verified public data availability for **Kolkata, India**, and recommends the optimal implementation sequence.

---

## 1. Module Feasibility Matrix

| Module | Domain | Classification | Primary Data Source | Geographic Scope | Key Gap / Risk |
| --- | --- | --- | --- | --- | --- |
| **M1** | Urban Data Engineering | **Feasible with verified public data** | OpenAQ v3, CPCB CCR, Open-Meteo Archive, OpenStreetMap, Copernicus DEM GLO-30, DataMeet KMC Wards | **Kolkata, India** | OpenAQ API key setup; manual CPCB bulk export if deeper history needed |
| **M2** | Exploratory Data Intelligence | **Feasible with verified public data** | Curated M1 Kolkata datasets | **Kolkata, India** | Station missingness & KMC legacy ward boundary updates (141 wards) |
| **M3** | Traffic Congestion Forecasting | **Requires alternative dataset** | `METR-LA` / `PEMS-BAY` (Caltrans PeMS benchmark) | **Alternative City (California, USA)** | No open continuous city-wide traffic speed feed for Kolkata |
| **M4** | Air Quality Forecasting | **Feasible with verified public data** | OpenAQ v3 / CPCB CCR + Open-Meteo ERA5 weather (+ optional CAMS) | **Kolkata, India** | Sparse station count for city-wide interpolation; sensor outages |
| **M5** | Flood Susceptibility Mapping | **Feasible with limitations** | Copernicus DEM GLO-30 + Open-Meteo/GPM/CHIRPS rainfall + OSM drainage/landuse + verified flood records (pending repo audit) | **Kolkata, India** | **DSM vs. DTM** building-height bias; no official KMC street-waterlogging telemetry |
| **M6** | Accident Hotspot Detection | **Requires alternative dataset** | `NYC Motor Vehicle Collisions` or `UK STATS19` (macro context: MoRTH/NCRB Kolkata) | **Alternative City (NYC or London)** | Official Kolkata data lacks coordinates; synthetic Kaggle points rejected as fake truth |
| **M7** | Public Transport Demand Forecasting | **Requires alternative dataset** | `NYC MTA Subway Hourly Ridership` (or `TfL NUMBAT`) | **Alternative City (NYC or London)** | No open Kolkata Metro/WBTC daily or hourly ridership dataset or maintained GTFS |
| **M8** | Explainable AI (SHAP) | **Feasible with verified public data** | Trained models from M3–M7 | Multi-city (matches source model) | Must audit explanations for spurious proxies & extrapolation |
| **M9** | What-If Scenario Simulation | **Feasible with verified public data** | Trained models from M3–M7 + bounds checks | Multi-city (matches source model) | Must visibly tag all outputs `SIMULATED` and flag out-of-distribution inputs |
| **M10** | AI Urban Intelligence Assistant | **Feasible with verified public data** | Tool-grounded queries over M1–M9 real outputs | Multi-city | Requires strict citation rules to prevent hallucinated statistics |
| **M11** | MLOps, Testing & Deployment | **Feasible with verified public data** | Entire pipeline + MLflow + Pytest + Docker | Platform-wide | Local Windows 11 Docker setup to be verified in M11 |

---

## 2. Recommended Hybrid Portfolio Strategy (Honest & Impressive)

Rather than forcing fake/synthetic data to pretend Kolkata has open feeds it does not publish, UrbanPulse AI should adopt a **transparent two-tier city architecture**:

1. **Primary City — Kolkata, India** (Modules 1, 2, 4, and 5):
   - Air Quality Forecasting (`OpenAQ v3` / `CPCB CCR` + `Open-Meteo` hourly weather)
   - Flood Susceptibility & Terrain Intelligence (`Copernicus DEM GLO-30` + `Open-Meteo` / `GPM` / `CHIRPS` + `OSM` drainage/roads + `DataMeet` KMC wards + audited research flood labels)
   - Urban Geospatial & Environmental EDA (combining real weather, AQI, road network, waterways, elevation, and macro MoRTH/NCRB stats)
2. **Clearly Labeled Benchmark Cities** (Modules 3, 6, and 7):
   - **Module 3 (Traffic)**: `METR-LA` or `PEMS-BAY` (California highway loop detectors)
   - **Module 6 (Accidents)**: `NYC Motor Vehicle Collisions` (New York City) or `UK STATS19` (London)
   - **Module 7 (Public Transport)**: `NYC MTA Subway Hourly Ridership` (New York City)

This directly demonstrates the platform's **multi-city architecture**, keeps **100% real data with zero fabrication**, and is far more defensible in senior engineering and data science interviews than hiding behind synthetic Kaggle CSVs.

---

## 3. Recommended First Implementation Target

### First Data Engineering & Modeling Pair: **Kolkata Air Quality + Historical Weather**
- **Datasets**:
  1. `Open-Meteo Historical Weather API` (`ERA5`/`ERA5-Land`, **no API key**, gap-free hourly series)
  2. `OpenAQ API v3` (Kolkata CPCB/WBPCB stations, free API key) — with `CPCB CCR` manual CSV export as ground-truth fallback/backfill
  3. `OpenStreetMap` road network + `DataMeet` KMC ward boundaries (for immediate geospatial context on maps)

### Why This Should Go First
1. **100% Real Kolkata Data**: Directly anchors the platform on its initial target city.
2. **Zero Fabrication Risk**: Official monitoring stations + CC BY 4.0 reanalysis weather.
3. **High Visual & Analytical Payoff**: Kolkata exhibits dramatic, interpretable seasonal air-quality swings (winter inversions vs. monsoon washout) driven by wind speed, humidity, pressure, rainfall, and rush-hour cycles—ideal for forecasting, error diagnostics, **SHAP explainability**, and *what-if* weather/emission scenarios.
4. **Fast CPU-First Iteration**: Compact tabular Parquet files fit comfortably in DuckDB on Windows 11 with zero GPU requirements.
5. **Reuses Core Infrastructure**: The same `Open-Meteo`, `OSM`, and `DataMeet` KMC ward layers immediately support **Module 2 (EDA)** and **Module 5 (Flood Susceptibility)**.

---

## 4. Prioritized Module Rollout (Value vs. Data Readiness)

1. **Priority 1 (Immediate)**: **Module 1** (Data Engineering for Kolkata Weather + AQI + OSM/Wards + DEM) → **Module 2** (Kolkata EDA & Spatial Diagnostics)
2. **Priority 2 (Hero Kolkata ML Demo)**: **Module 4** (Kolkata Air Quality Forecasting) + early **Module 8** SHAP explanation slice
3. **Priority 3 (Hero Kolkata Geospatial ML Demo)**: **Module 5** (Kolkata Flood Susceptibility Mapping — contingent on auditing observed waterlogging labels inside `kolkata-flood-mapping` or Sentinel-1 SAR)
4. **Priority 4 (Benchmark Multi-City ML Demos)**: **Module 6** (NYC/London Accident Hotspots) → **Module 7** (NYC MTA Transit Demand) → **Module 3** (METR-LA / PEMS-BAY Traffic Speed)
5. **Priority 5 (Decision-Support & Platform Completion)**: Full **Module 8** (SHAP) → **Module 9** (What-If Simulation) → **Module 10** (AI Assistant) → **Module 11** (MLOps, CI/CD & Docker)

---

## 5. Key Risks Before Starting Module 1

1. **OpenAQ v3 Station Completeness**: Must inspect live station IDs, active dates, and missingness fractions in Kolkata after creating a free OpenAQ API key.
2. **Flood Label Ground Truth**: Must inspect `romit-basak/kolkata-flood-mapping` and/or Sentinel-1 SAR event footprints before committing to supervised flood classification vs. terrain-weighted susceptibility indexing.
3. **Multi-City UX Clarity**: Whenever Modules 3, 6, or 7 render a benchmark city, the UI must prominently display a city-switch banner (`BENCHMARK CITY — NOT KOLKATA`) alongside the provenance badge (`REAL_OBSERVED` / `HISTORICAL` / `MODEL_PREDICTED`).
