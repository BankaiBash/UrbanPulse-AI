# Module 4 — Kolkata Air Quality Forecasting: Architecture, Data Audit & Feasibility Plan

**Project:** UrbanPulse AI  
**Geographic Focus:** Kolkata, West Bengal, India (`EPSG:4326` / `EPSG:32645`, timezone `Asia/Kolkata`)  
**Stage:** M4.0 — Read-Only Audit, Architecture & Feasibility Assessment *(no models trained, no datasets/APIs/UI modified)*  
**Audit Date:** 2026-12-23  

---

## 1. Executive Summary

A read-only audit of `data/warehouses/urbanpulse.duckdb`, raw/processed Parquet files, manifests, ingestion adapters, EDA modules, and backend/frontend codebases confirms:

1. **Ground-truth Kolkata air quality observations (`OpenAQ v3` / `CPCB CCR`) are not yet ingested**: `air_quality_stations` and `air_quality_observations` both have **`0` rows** (`PENDING_CREDENTIALS` because `.env` is not present and `OPENAQ_API_KEY` is unconfigured).
2. **Existing Kolkata AQ data in the warehouse is `MODEL_PREDICTED` CAMS only**: `kolkata_air_quality_cams` contains **`744` hourly rows** (`2025-01-01 00:00` to `2025-01-31 23:00 IST`) from Open-Meteo Copernicus CAMS (`~45 km` global grid). It is **model-predicted**, winter-only (31 days), and **must not** be presented as ground-truth sensor measurements.
3. **Existing Kolkata meteorological data is split across two non-overlapping windows**:
   - `kolkata_weather_hourly` (ERA5 full-year 2024): **`8,784` hourly rows** (`2024-01-01` to `2024-12-31 IST`, `0` nulls, `0` gaps).
   - `weather_observations` (ERA5 Jan 2025 pilot): **`5,760` long rows** (`720` timestamps × `8` variables, `2025-01-01` to `2025-01-30 IST`). Overlaps `kolkata_air_quality_cams` for **`720` hours** (Jan 31 is absent from the pilot).
4. **Conclusion**: The existing ingestion, DuckDB warehouse, leakage-safe preprocessing/feature architecture (proven in Module 3), and FastAPI/React scaffolding are ready for Module 4, **but genuine Kolkata Air Quality Forecasting requires ingesting multi-month/multi-year ground-truth station data (`OpenAQ v3` with `OPENAQ_API_KEY` and/or `CPCB CCR` historical exports) aligned with a contiguous multi-season Open-Meteo ERA5 weather window**.

---

## 2. Data-Source Inventory (Verified Against Warehouse & Codebase)

| Dataset / View | Source & Adapter | `data_type` | Availability | Actual Rows | Temporal Coverage (IST) | Spatial Coverage |
| --- | --- | --- | --- | ---: | --- | --- |
| `air_quality_stations` | OpenAQ API v3 (`src/urbanpulse/ingestion/openaq.py`) | `REAL_OBSERVED` | `PENDING_CREDENTIALS` | `0` | None | Kolkata bbox (`22.40–22.72°N`, `88.20–88.50°E`) |
| `air_quality_observations` | OpenAQ API v3 (`openaq.py`) | `REAL_OBSERVED` | `PENDING_CREDENTIALS` | `0` | None | Point monitoring stations |
| `kolkata_air_quality_cams` | Open-Meteo AQ / Copernicus CAMS (`data/processed/kolkata/kolkata_air_quality_cams.parquet`) | `MODEL_PREDICTED` | `AVAILABLE` | `744` | `2025-01-01 00:00` → `2025-01-31 23:00` (31d) | Single ~45 km grid cell (`22.600°N, 88.400°E`) |
| `weather_observations` | Open-Meteo ERA5 (`open_meteo.py`) | `HISTORICAL` | `AVAILABLE` | `5,760` (`720` h × 8 vars) | `2025-01-01 00:00` → `2025-01-30 23:00` (30d) | Single ~25 km grid cell (`22.573°N, 88.364°E`) |
| `kolkata_weather_hourly` | Open-Meteo ERA5 (`kolkata_weather_hourly.parquet`) | `HISTORICAL` | `AVAILABLE` | `8,784` (`8,784` h × 13 vars) | `2024-01-01 00:00` → `2024-12-31 23:00` (366d) | Single ~25 km grid cell (`22.601°N, 88.318°E`) |
| `kolkata_wards` | DataMeet KMC Wards | `REAL_OBSERVED` | `AVAILABLE` | `141` | Static legacy snapshot | `186.573 km²` (141 KMC wards) |
| `kolkata_h3_res7` / `res8` | Derived H3 + Copernicus GLO-30 | `REAL_OBSERVED` | `PARTIALLY_AVAILABLE` | `195` / `1,365` | Static | Kolkata bbox (`road_length_km` / `waterway_length_km` = `NULL`) |
| `kolkata_roads` / `waterways` | OpenStreetMap Overpass API | `REAL_OBSERVED` | `UNAVAILABLE` | `0` | None | Overpass timed out in M1.3 |
| CPCB CCR Exports | Manual CPCB portal CSV | `REAL_OBSERVED` | `NOT_INGESTED` | `0` | — | Optional ground-truth backfill |

---

## 3. Dataset Quality Report (Kolkata AQ & Weather)

### 3.1 `kolkata_air_quality_cams` (`MODEL_PREDICTED`, `n = 744`)
- **Completeness & Cadence**: `0` nulls across all 9 pollutant/index columns; `744` distinct timestamps; `0` non-1h cadence gaps; `0` duplicates.
- **Summary Statistics (`µg/m³` except AQI)**:
  - `pm2_5`: min `40.0`, median `123.9`, mean `137.031`, max `363.2`, std `64.04` (`16` outlier flags)
  - `pm10`: min `41.9`, median `125.7`, mean `139.303`, max `366.9`, std `64.65` (`16` outlier flags)
  - `nitrogen_dioxide`: min `0.0`, median `25.25`, mean `30.841`, max `101.5`, std `22.91` (`2` outlier flags)
  - `sulphur_dioxide`: min `7.5`, median `29.75`, mean `33.685`, max `86.0`, std `14.96` (`11` outlier flags)
  - `carbon_monoxide`: min `320.0`, median `833.0`, mean `909.679`, max `2541.0`, std `378.57` (`30` outlier flags)
  - `ozone`: min `0.0`, median `83.0`, mean `104.145`, max `280.0`, std `66.41` (`0` outlier flags)
- **Outlier Semantics**: `113` rows have `has_quality_flag = True` (Tukey/statistical flags), including legitimate nocturnal winter boundary-layer inversion peaks (`363.2 µg/m³` on `2025-01-25 04:00 IST`). Outliers must **not** be deleted.
- **Multicollinearity**: In CAMS, `pm2_5` and `pm10` exhibit near-identity correlation (`r = +0.9997`, `VIF > 22,000`), reflecting shared coarse-grid aerosol parameterization rather than independent ground particle measurements.
- **Autocorrelation (ACF)**: Strong short-term persistence across all 6 pollutants (`lag-1h` `0.940–0.973`), strong `24h` diurnal cycle (`lag-24h`: `o3 = 0.946`, `no2 = 0.740`, `pm2_5 = 0.720`, `pm10 = 0.721`).

### 3.2 Meteorological Datasets (`HISTORICAL`)
- **`kolkata_weather_hourly` (2024, `n = 8,784`)**: `0` nulls, `0` non-1h gaps, `2,289` rows flagged for natural meteorological extremes (e.g., `43.9 °C` heatwave, Cyclone Remal `978.1 hPa` / `44.0 km/h`). Covers all 4 IMD Kolkata seasons (Winter, Pre-Monsoon, Monsoon, Post-Monsoon). Exact collinearity: `precipitation == rain` (must drop one in linear/VIF-sensitive models); high thermal collinearity (`apparent_temperature`, `temperature_2m`, `dewpoint_2m`).
- **`weather_observations` (Jan 2025 pilot, `n = 5,760` long / `720` hours)**: `0` nulls, `100.0` M1 quality score, `720` exact hourly join matches with `kolkata_air_quality_cams` (missing `2025-01-31`).

### 3.3 Ground-Truth `OpenAQ v3` (`air_quality_observations`)
- **Current State**: `0` rows (`PENDING_CREDENTIALS`). Quality score is intentionally `NULL` in `data_quality_results`.
- **Existing Validation Rules (`src/urbanpulse/ingestion/quality.py`)**: Already enforce `INVALID` for bad timestamps, duplicate `observation_id`, negative pollutant concentrations, and invalid coordinates; `WARNING` for nulls, unexpected units, and out-of-bbox coordinates.

---

## 4. Forecasting Feasibility Report

### 4.1 Can Existing Data Support Genuine Kolkata Air Quality Forecasting?
- **No — not yet without ground-truth ingestion.** Training only on `kolkata_air_quality_cams` (`744` hours, `MODEL_PREDICTED`) would merely fit a surrogate model to a 31-day global NWP output, not real Kolkata station air quality.
- **Yes — once ground-truth station data is ingested.** `OpenAQ v3` (via `OPENAQ_API_KEY`) and/or `CPCB CCR` exports provide genuine Kolkata station measurements (`REAL_OBSERVED`), and `Open-Meteo ERA5` provides gap-free historical meteorology (`no API key`) for any matching historical range (e.g., full-year 2024 or 2024–2025).

### 4.2 Combining Station-Level and City-Level Data Legitimately
| Combination | Legitimate? | Required Methodological Guardrails |
| --- | --- | --- |
| **Station AQ (`OpenAQ`/`CPCB`) + City Weather (`ERA5`)** | **Yes (Standard)** | Document ERA5 as ~25 km synoptic/mesoscale weather (not street micro-climate). In backtesting, explicitly disclose that historical ERA5 reanalysis represents a *perfect-meteo upper bound* unless weather forecast archives are used. |
| **Station AQ (`OpenAQ`/`CPCB`) + City CAMS (`MODEL_PREDICTED`)** | **Yes (As Feature/Baseline Only)** | CAMS may be used strictly as an exogenous baseline or input covariate, **never** concatenated into the ground-truth target series or displayed as observed station data. |
| **Station AQ (`OpenAQ`) + KMC Wards / H3 Grid** | **Bounded Only** | Map stations to their containing ward/H3 cell. **Never** spatially interpolate 7–10 stations into synthetic ward-level concentrations across all 141 wards. |
| **`kolkata_weather_hourly` (2024) + `cams_jan_2025` (2025)** | **No** | Zero temporal overlap (`0` matching hours). Fetch a contiguous ERA5 window matching the ingested AQ timeline. |

---

## 5. Supported Pollutant & Horizon Matrix

### 5.1 Pollutant Feasibility
| Pollutant | Unit | Current Warehouse Status | Feasibility with **Currently Stored Data Only** | Feasibility **After Ground-Truth Ingestion (`OpenAQ v3` / `CPCB`)** |
| --- | --- | --- | --- | --- |
| **PM2.5** | `µg/m³` | CAMS only (`744`h `MODEL_PREDICTED`); OpenAQ `0` | Prototype surrogate only (winter-only, not ground truth) | **Primary Target (High)** — universally monitored at CPCB/WBPCB Kolkata stations |
| **PM10** | `µg/m³` | CAMS only (`744`h `MODEL_PREDICTED`); OpenAQ `0` | Prototype surrogate only (`r = 0.9997` with PM2.5 in CAMS) | **Primary Target (High)** — widely monitored; distinct coarse-dust/construction signal on ground |
| **NO2** | `µg/m³` | CAMS only (`744`h `MODEL_PREDICTED`); OpenAQ `0` | Prototype surrogate only | **Secondary Target (Medium-High)** — subject to per-station sensor coverage & missingness |
| **O3** | `µg/m³` | CAMS only (`744`h `MODEL_PREDICTED`); OpenAQ `0` | Prototype surrogate only (strong diurnal photochemistry `acf24=0.946`) | **Secondary Target (Medium-High)** — subject to station availability & daytime solar radiation |
| **CO** | `µg/m³` / `mg/m³` | CAMS only (`744`h `MODEL_PREDICTED`); OpenAQ `0` | Prototype surrogate only | **Conditional (Medium)** — unit harmonization (`mg/m³` vs `µg/m³`) required on OpenAQ/CPCB |
| **SO2** | `µg/m³` | CAMS only (`744`h `MODEL_PREDICTED`); OpenAQ `0` | Prototype surrogate only | **Conditional (Low-Medium)** — often near detection limits with higher station missingness |

### 5.2 Forecast Horizon Feasibility (`1h`, `3h`, `6h`, `12h`, `24h`)
| Horizon | Cadence Support | Current 31-Day CAMS (`744`h) | Multi-Season Ground Truth (`≥ 6–12` Months Hourly) | Modeling Notes |
| --- | --- | --- | --- | --- |
| **+1h** | Supported (`1h`) | Mechanics testable (`~111` test h), winter-only | **Fully Supported** | Strong AR persistence (`acf1 > 0.94`); tough persistence baseline |
| **+3h** | Supported (`1h`) | Mechanics testable (`~111` test h), winter-only | **Fully Supported** | Captures morning/evening rush & inversion onset |
| **+6h** | Supported (`1h`) | Mechanics testable (`~111` test h), winter-only | **Fully Supported** | Weather + diurnal radiation transitions add skill over persistence |
| **+12h** | Supported (`1h`) | Marginal (`~111` test h, <5 days) | **Fully Supported** | Day↔night boundary-layer regime shifts |
| **+24h** | Supported (`1h`) | **Not Reliable** (~4.6 test days; too few daily cycles) | **Fully Supported** | Requires seasonal coverage + `t-24h`/`t-48h`/`t-72h` lags |

---

## 6. Identified Data Limitations

1. **Missing Ground-Truth AQ Data**: `OPENAQ_API_KEY` is unconfigured (`0` OpenAQ rows); `CPCB CCR` is not ingested.
2. **Temporal Mismatch & Short AQ Window**: `kolkata_air_quality_cams` covers only Jan 2025 (`744`h), while `kolkata_weather_hourly` covers 2024 (`8,784`h) and `weather_observations` covers Jan 1–30, 2025 (`720`h).
3. **Coarse Spatial Resolution of Exogenous Grids**: ERA5 (`~25 km`) and CAMS (`~45 km`) are single-point city averages; they cannot resolve hyperlocal traffic-corridor or industrial micro-plumes.
4. **Unavailable OSM Road/Landuse Context**: `kolkata_roads` and `kolkata_waterways` are `UNAVAILABLE` (`NULL`), preventing road-density static station features until Overpass/Geofabrik ingestion succeeds.
5. **Reanalysis vs. Operational Forecast Weather**: Using historical ERA5 at target time `t+h` during backtesting measures skill under *observed* meteorology rather than noisy NWP weather forecasts; this must be labeled explicitly, or only `t`-known weather + lagged weather used for strict causal operational mode.
6. **Station Sparsity & Outages**: Real CPCB/OpenAQ stations have missing hours, calibration shifts, and episodic spikes (Diwali fireworks, stubble/biomass burning) that must be handled with gap-aware lag creation (never forward-filling long outages across targets).

---

## 7. M4 Architecture & Implementation Roadmap

### 7.1 Proposed Architecture (Reusing M1–M3 Patterns)
```text
Ground-Truth AQ (OpenAQ v3 / CPCB CCR) ──┐
                                         ├──► M4.1 Multi-Season Ingestion & Alignment
City Weather (Open-Meteo ERA5, contiguous)┘     (DuckDB views + provenance + quality checks)
                                         │
                                         ▼  M4.2 Gap-Aware Preprocessing & Chronological Splits
                                            (Per-station grouping, train-only scalers/imputers)
                                         │
                                         ▼  M4.3 Leakage-Safe Feature Engineering
                                            (Pollutant lags/rolling, weather + u/v wind, calendar)
                                         │
                                         ├──► M4.4 Baselines: Persistence, 24h Seasonal Naive, Ridge
                                         └──► M4.5 ML Models: RandomForest, HistGB / LightGBM (+ Quantile)
                                                 │  (Selected strictly on validation RMSE/MAE)
                                                 ▼  M4.6 Held-Out Test & Seasonal/Station Evaluation
                                                 │  (MAE, RMSE, R², NAQI exceedance F1, .sha256 sidecars)
                                                 ▼  M4.7 FastAPI (/api/v1/air-quality/forecast*)
                                                 ▼  M4.8 React AirQualityIntelligence.tsx Upgrade
```

### 7.2 Phased Implementation Roadmap
- **M4.1 — Ground-Truth AQ & Contiguous Weather Ingestion**:
  - Configure `OPENAQ_API_KEY` (or ingest verified `CPCB CCR` CSVs via a dedicated adapter) for **≥ 12 months** (e.g., `2024-01-01` to `2024-12-31` or `2024-01-01` to `2025-01-31`) across active Kolkata stations, plus matching `Open-Meteo ERA5` hourly weather.
  - Clearly enforce `REAL_OBSERVED` vs `MODEL_PREDICTED` (`CAMS`) provenance tags in DuckDB.
- **M4.2 — Gap-Aware Preprocessing & Chronological Splitting**:
  - Group by `(station_id, parameter)`, preserve missing gaps without silent interpolation across multi-hour outages, convert wind speed/direction to `(u, v)` components, drop `rain` duplicate of `precipitation`, and create chronological `train / val / test` splits spanning distinct Kolkata seasons.
- **M4.3 — Leakage-Safe Feature Engineering**:
  - Build causal pollutant lags (`1, 2, 3, 6, 12, 24, 48, 72h`), rolling stats (`3, 6, 12, 24h`), cross-pollutant lags where co-located, weather covariates, and cyclical IST calendar features for horizons `1h, 3h, 6h, 12h, 24h` (and `1h/3h/6h/12h` if history is short).
- **M4.4 & M4.5 — Baseline & Advanced CPU Models**:
  - Implement Persistence, 24h Seasonal Naive, Ridge Regression, RandomForest, and HistGradientBoosting (plus optional quantile bands for uncertainty). Select strictly on validation metrics.
- **M4.6 — Held-Out Evaluation & Seasonal/Station Diagnostics**:
  - Evaluate on untouched test split overall, per-station, per-horizon, and per-IMD season (Winter vs. Pre-Monsoon vs. Monsoon vs. Post-Monsoon), plus CPCB NAQI threshold exceedance metrics. Report any horizon/station where ML underperforms baselines.
- **M4.7 & M4.8 — FastAPI & Frontend Integration**:
  - Extend `/api/v1/air-quality/*` with read-only model, evaluation, comparison, and `HISTORICAL_BACKTEST` forecast endpoints (preserving `PENDING_CREDENTIALS` / `UNAVAILABLE` states when unconfigured).
  - Upgrade `AirQualityIntelligence.tsx` with Kolkata station map, pollutant/horizon selectors, actual-vs-predicted & multi-horizon charts, and honest provenance badges.
- **M4.9 & M4.10 — Final Audit, Numerical Verification & Documentation**.
