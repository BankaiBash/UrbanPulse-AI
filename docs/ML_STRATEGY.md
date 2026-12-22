# UrbanPulse AI — Machine Learning Strategy

This document defines the modeling blueprint for every predictive module (M3–M7), grounded in the real datasets identified in [DATASET_RESEARCH.md](DATASET_RESEARCH.md) and the quality rules in [EVALUATION_PROTOCOL.md](EVALUATION_PROTOCOL.md).

All models are designed to run efficiently on **CPU (Windows 11, Python 3.12)** with no GPU requirement.

---

## 1. Cross-Cutting Modeling Standards

- **Reproducibility**: Fixed random seeds, versioned feature pipelines, and JSON run manifests saved in `artifacts/models/<domain>/<run_id>/`.
- **No Unbeaten Baselines**: Every ML model is evaluated against at least one simple domain baseline on identical validation folds.
- **No Random K-Fold on Space/Time**: Chronological rolling-origin splits for time series; spatial block/group CV for geospatial risk mapping.
- **Leak-Free Feature Engineering**: Imputers, scalers, encoders, and target encodings fit strictly on training folds only.
- **Calibration & Uncertainty**: Report residual intervals (quantile models or empirical residual bands) where helpful, and check probability calibration for risk classifiers.

---

## 2. Module 3 — Traffic Congestion Forecasting

- **Dataset Scope**: Benchmark city (`METR-LA` or `PEMS-BAY`, California loop detectors — clearly labeled as benchmark).
- **Prediction Target**: Average traffic speed (mph) at sensor node `i` for forecast horizons `t+15m`, `t+30m`, and `t+60m` (and optionally derived congestion-severity band relative to free-flow sensor speed).
- **Input Features**:
  - Lagged speeds at node `i` (e.g., `t-5m` to `t-2h`, `t-1d`, `t-7d` where available)
  - Rolling mean/std/min speed windows ending at `t`
  - Neighbor-node lagged speeds via road-network adjacency graph (if graph distance matrix is loaded)
  - Calendar features: hour of day (cyclical sin/cos), day of week, weekend/holiday flag
  - Sensor-level static features (mean historical speed / highway metadata fit on train fold only)
- **Baseline Model**: Persistence (`ŷ_{t+h} = y_t`) and same-time-last-week seasonal naive.
- **Candidate ML Models**: Ridge / ElasticNet regression, LightGBM Regressor (CPU histogram mode), XGBoost Regressor (hist mode). Separate or horizon-conditioned models.
- **Evaluation Metrics**: MAE, RMSE, MAPE (masked where true speed near zero). Breakdown by peak vs. off-peak, weekday vs. weekend, and forecast horizon.
- **Train / Val / Test Strategy**: Strict chronological split (e.g., first 70% train, next 10% validation for tuning/early stopping, final 20% untouched test) + rolling-origin CV inside train/val.
- **Potential Data Leakage Risks**: Computing rolling windows using future speeds; calculating free-flow speed thresholds on the entire dataset; random shuffling of 5-min samples across train/test.
- **Expected Limitations**: Benchmark highways reflect California freeway dynamics rather than mixed-lane Kolkata arterial traffic; loop-detector outages require explicit gap handling.

---

## 3. Module 4 — Air Quality Forecasting

- **Dataset Scope**: **Kolkata, India** (`OpenAQ v3` / `CPCB CCR` ground stations + `Open-Meteo` hourly ERA5 weather; optional `CAMS` global AQ as exogenous baseline).
- **Prediction Target**: Station-level hourly **PM2.5** and **PM10** concentrations (`µg/m³`) at horizons `+6h`, `+24h`, and `+48h` (plus derived binary threshold exceedance / CPCB NAQI category where required pollutant inputs exist).
- **Input Features**:
  - Pollutant lags (`t-1h` to `t-72h`, `t-7d` where coverage permits) and rolling mean/max/std ending at `t`
  - Cross-pollutant lags (NO₂, SO₂, CO, O₃ where available on that station)
  - Weather covariates from Open-Meteo: temperature, relative humidity, dewpoint, wind speed/direction (u/v components), surface pressure, precipitation, boundary-layer proxy (radiation/cloud cover), solar duration
  - Calendar & seasonality: hour, day of week, month, cyclical encodings, festival/holiday indicators (post-monsoon/winter episodes)
  - Station static metadata (latitude/longitude, local road density from OSM)
- **Baseline Model**: Persistence (`t`), 24h seasonal naive, and (if tested) raw CAMS global forecast comparison.
- **Candidate ML Models**: Ridge regression, Random Forest Regressor (compact), LightGBM Regressor (including quantile loss for uncertainty bands), XGBoost Regressor.
- **Evaluation Metrics**: MAE, RMSE, R², plus Macro-F1 / Balanced Accuracy on NAQI category exceedance. Breakdown by **season** (winter vs. monsoon vs. summer) and **station**.
- **Train / Val / Test Strategy**: Chronological multi-season split ensuring the test set spans both high-pollution (winter) and low-pollution (monsoon) regimes where history permits, plus expanding-window CV. Leave-one-station-out check as a secondary spatial generalization diagnostic.
- **Potential Data Leakage Risks**: Using *future* realized weather instead of available forecast weather (document clearly whether backtesting uses reanalysis weather as "perfect-meteo upper bound"); forward-filling long sensor outages across targets; fitting station means on full timeline.
- **Expected Limitations**: Sparse Kolkata station network limits neighborhood-level spatial precision; sensor drift/calibration changes and fireworks/dust storms create unmodeled spikes.

---

## 4. Module 5 — Flood Susceptibility Mapping

- **Dataset Scope**: **Kolkata, India** (`Copernicus DEM GLO-30`, `Open-Meteo` / `GPM IMERG` / `CHIRPS` rainfall, `OSM` waterways/roads/landuse, `DataMeet` KMC wards, plus audited observed flood/waterlogging labels from `kolkata-flood-mapping` or Sentinel-1 SAR).
- **Prediction Target**: Spatial flood/waterlogging susceptibility probability (`P(flooded | terrain, drainage, landcover, rainfall context)`) per grid cell or KMC ward polygon, mapped to calibrated risk tiers. *(Contingent on auditing valid binary labels in Module 1; otherwise fall back transparently to a documented unsupervised/heuristic index clearly labeled as `RULE_BASED_INDEX`, not ML.)*
- **Input Features**:
  - Terrain derivatives from Copernicus GLO-30: elevation, slope, curvature, local depression/sink depth, Topographic Wetness Index (TWI)
  - Drainage & hydrology proxies from OSM: distance to canals/rivers/Hooghly/wetlands, waterway density
  - Urban morphology from OSM: road density, impervious surface / built-up proxy, green/water fraction
  - Rainfall exposure features: extreme event accumulation / monsoon peak intensity (from Open-Meteo / CHIRPS / GPM)
- **Baseline Model**: Elevation-only logistic regression (or simple linear classifier).
- **Candidate ML Models**: Regularized Logistic Regression, Random Forest Classifier, LightGBM Classifier, XGBoost Classifier. Post-hoc probability calibration (Platt/isotonic on validation fold).
- **Evaluation Metrics**: ROC-AUC, PR-AUC (primary for class imbalance), Brier Score, Log Loss, calibration curve, and Top-Decile Recall.
- **Train / Val / Test Strategy**: **Spatial block cross-validation** (holding out contiguous geographic tiles or ward groups) to prevent spatial autocorrelation leakage.
- **Potential Data Leakage Risks**: Random pixel/cell split (adjacent pixels share nearly identical elevation and labels, inflating AUC artificially); using post-event SAR artifacts as input features; computing neighborhood statistics across train/test boundaries.
- **Expected Limitations**: Copernicus GLO-30 is a **DSM** (includes buildings/trees), biasing elevations in dense central Kolkata; missing underground KMC stormwater drainage pipe capacity and real-time pumping station states.

---

## 5. Module 6 — Accident Hotspot Detection

- **Dataset Scope**: Benchmark city (`NYC Motor Vehicle Collisions` or `UK STATS19` London subset — clearly labeled as benchmark). Macro Kolkata statistics from MoRTH/NCRB used for context only.
- **Prediction Target**:
  1. Unsupervised/statistical detection of historical spatial crash clusters (**observed hotspots**).
  2. Supervised short-horizon / spatial-cell risk score: probability or expected count of crashes (or severe/injury crashes) in spatial cell `g` and time window `w`.
- **Input Features**:
  - Historical crash counts in cell `g` across prior windows (lagged windows only)
  - Spatial lag: smoothed historical crash density in neighboring cells (strictly from prior period)
  - Road environment features (from OSM or STATS19): road class, intersection density, speed limit (where available)
  - Temporal features: hour band, weekday/weekend, month/season
  - Weather covariates (rain/visibility where aligned)
- **Baseline Model**: Historical Kernel Density Estimation (KDE) / prior-period crash count ranking.
- **Candidate ML Models**: Clustering (`DBSCAN` / KDE for hotspot delineation); Poisson/Tweedie LightGBM Regressor or Logistic/XGBoost Classifier for cell-window risk scoring.
- **Evaluation Metrics**: Hit Rate@k% area, Prediction Accuracy Index (PAI), PR-AUC (classification), Poisson deviance / MAE (counts). Temporal stability across holdout periods.
- **Train / Val / Test Strategy**: Strict **temporal holdout** (train on earlier years/months, validate on next period, test on most recent period) + spatial slice diagnostics.
- **Potential Data Leakage Risks**: Computing KDE/hotspot labels on the full timeline before splitting into train/test; leaking post-crash attributes (e.g., emergency response or final casualty counts) as inputs.
- **Expected Limitations**: Raw crash counts reflect **traffic exposure** (busy roads have more crashes even if safer per km); reporting bias exists across severity levels; **not Kolkata street data**.

---

## 6. Module 7 — Public Transport Demand Forecasting

- **Dataset Scope**: Benchmark city (`NYC MTA Subway Hourly Ridership` — clearly labeled as benchmark; optional `TfL NUMBAT` crowding analysis).
- **Prediction Target**: Hourly passenger ridership (entries/taps) per station complex `s` at horizons `+1h`, `+24h`, and `+168h` (next week).
- **Input Features**:
  - Station ridership lags (`t-1h` to `t-24h`, `t-168h`, `t-336h`) and rolling stats ending at `t`
  - Calendar features: hour, day of week, weekend, US/NY public holidays
  - Weather covariates (temperature, precipitation, wind)
  - Station static metadata (borough, transfer-hub indicator, historical scale fit on train fold)
- **Baseline Model**: Same-hour-last-week seasonal naive (`ŷ_t = y_{t-168h}`).
- **Candidate ML Models**: Ridge / Poisson regression, LightGBM Regressor (log-target or Tweedie/Poisson objective), XGBoost Regressor.
- **Evaluation Metrics**: MAE, RMSE, **WAPE** (weighted absolute percentage error — avoids blow-ups on low-ridership night hours). Breakdown by peak vs. off-peak, station tier, and holiday vs. normal weekday.
- **Train / Val / Test Strategy**: Chronological split with rolling-origin validation across multiple weeks and seasons.
- **Potential Data Leakage Risks**: Scaling or station-mean encoding across full timeline; including holiday/event flags derived from realized ridership anomalies; random splits mixing adjacent hours.
- **Expected Limitations**: Does not capture unscheduled service disruptions or fare-policy regime shifts cleanly; **not Kolkata Metro/WBTC data**.

---

## 7. Shared Evaluation & Selection Rules

1. Every trained model artifact must store: `data_type`, `source_dataset`, `city_id`, `train_date_range`, `val_date_range`, `test_date_range`, `feature_list`, `baseline_metrics`, and `model_metrics`.
2. Any model that fails to outperform its simple baseline on the primary metric is **not promoted** to the serving layer—it is retained only as a diagnostic finding.
3. Explainability (Module 8) uses **TreeSHAP** for LightGBM/XGBoost and **LinearSHAP** for linear baselines so explanations run quickly on CPU.
