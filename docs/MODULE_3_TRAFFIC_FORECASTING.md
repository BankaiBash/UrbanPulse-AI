# Module 3 — Traffic Congestion Forecasting (`M3.1–M3.10`)

**Primary Benchmark**: `metr_la` — Los Angeles County Highway Loop Detectors (`city_id = "los_angeles"`, `data_type = "BENCHMARK_CITY"`, `speed_unit = "mph"`)  
**Secondary Registered Benchmark**: `pems_bay` — San Francisco Bay Area (`UNAVAILABLE` until ingested)  
**Epistemic Boundary**: Kolkata, India has no open continuous corridor/highway speed feed. Module 3 explicitly isolates traffic forecasting to `BENCHMARK_CITY` (`los_angeles`) and never presents Los Angeles speeds as Kolkata traffic.

---

## 1. Module Architecture

```text
Zenodo 5146275 (METR-LA.csv, CC BY 4.0) + liyaguang/DCRNN (graph_sensor_locations.csv)
   │
   ▼  M3.1 Ingestion (src/urbanpulse/traffic/ingestion.py)
data/raw/traffic/metr_la/ (immutable CSVs + SHA-256/MD5 manifest)
   │
   ▼  Processed Parquet + DuckDB Views (metr_la_sensors, metr_la_observations, traffic_dataset_registry)
   │
   ▼  M3.2 Leakage-Safe Preprocessing (src/urbanpulse/traffic/preprocessing.py)
data/curated/traffic/metr_la/{train,val,test}.parquet + preprocessing_manifest.json
   │   (70% / 15% / 15% chronological splits; train-only imputer, IQR fences & scaler)
   ▼  M3.3 Feature Engineering (src/urbanpulse/traffic/features.py)
data/curated/traffic/metr_la/features_{train,val,test}.parquet + feature_manifest.json
   │   (35 strictly causal features <= t; 3 split-isolated targets: 15m, 30m, 60m)
   ├──► M3.4 Baselines (baselines.py): Persistence, Historical Average, Linear Regression
   └──► M3.5 Advanced Models (advanced_models.py): HistGradientBoosting, RandomForest
           │   (Selected strictly on validation RMSE; saved with .sha256 sidecars)
           ▼  M3.6 Held-Out Test Evaluation (evaluation.py)
        artifacts/models/traffic/metr_la/m3_6_evaluation/test_evaluation_summary.json
           │
           ▼  M3.7 FastAPI (/api/v1/traffic/*) ──► M3.8 React TrafficIntelligence.tsx
```

---

## 2. Dataset Source, Licensing & Inventory

| Property | Verified Value |
| --- | --- |
| **Dataset ID** | `metr_la` (primary) · `pems_bay` (registered secondary, `UNAVAILABLE`) |
| **Observations Source** | [Zenodo Record 5146275 (`METR-LA.csv`)](https://zenodo.org/api/records/5146275/files/METR-LA.csv/content) (`72,802,450` bytes, MD5 `d3adaa79856bf610f25558fc242c7190`) |
| **Sensor Metadata Source** | [liyaguang/DCRNN `graph_sensor_locations.csv`](https://raw.githubusercontent.com/liyaguang/DCRNN/master/data/sensor_graph/graph_sensor_locations.csv) (`6,341` bytes) |
| **License** | `CC BY 4.0` (Zenodo mirror 5146275; underlying Caltrans PeMS public data) |
| **Sensor Count** | **`207`** matched loop-detector sensors (`0` duplicate IDs, `0` invalid California coordinates) |
| **Timestamps** | **`34,260`** unique 5-minute intervals (`2012-03-01T08:00:00+00:00` → `2012-06-28T06:55:00+00:00`; `12` duplicate timestamps removed, `0` missing intervals) |
| **Total Observations** | **`7,091,820`** rows (`min = 0.0`, `max = 70.0`, `mean = 53.736 mph`) |
| **Missing & Zero-Speeds** | `0` `NaN` rows (`0.0%`); **`573,020` zero-speed (`0.0 mph`) readings (`8.08%`)** preserved and flagged (`is_zero_speed = True`) |
| **Dataset Fingerprint (SHA-256)** | `25bbd6a3c57521bb8aa7ea745475315863e3de47f5a00865e641581af0a48b52` |

---

## 3. Preprocessing, Chronological Splitting & Leakage Prevention

- **Chronological Splits (`M3.2`)**: Sorted by `["sensor_id", "timestamp_utc"]` and split strictly by global timestamp cutoffs:
  - **Train (`70%`)**: `23,982` timestamps · `4,964,274` rows (`2012-03-01T08:00:00Z` → `2012-05-23T14:25:00Z`)
  - **Validation (`15%`)**: `5,139` timestamps · `1,063,773` rows (`2012-05-23T14:30:00Z` → `2012-06-10T10:40:00Z`)
  - **Test (`15%`)**: `5,139` timestamps · `1,063,773` rows (`2012-06-10T10:45:00Z` → `2012-06-28T06:55:00Z`)
- **Zero-Speed Policy**: `treat_zero_as_missing = False` by default so `0.0 mph` readings are never silently deleted or imputed unless explicitly configured for DCRNN dropout masking.
- **Train-Only Learned Transforms**: `SimpleImputer`, `StandardScaler`, and Tukey `1.5×` IQR outlier fences are fitted **exclusively on the `train` split**.
- **Feature Engineering (`M3.3`, `35` features + `3` targets)**:
  - **Sensor & Current State (`2`)**: `sensor_index`, `speed_at_t_mph`
  - **Calendar & Cyclical (`7`)**: `hour_of_day`, `day_of_week`, `is_weekend`, `hour_sin`, `hour_cos`, `dow_sin`, `dow_cos` (`America/Los_Angeles`)
  - **Historical Speed Lags (`6`)**: `speed_lag_{1,2,3,6,12,24}` (`5`–`120` min prior)
  - **Speed Changes (`4`)**: `speed_diff_{1,3,6,12}`
  - **Rolling Window Stats (`12`)**: `speed_roll_{mean,std,min,max}_{3,6,12}` (`15`, `30`, `60` min, `min_periods=1`, `ddof=0`, strictly $\le t$)
  - **Congestion & Dropout Indicators (`4`)**: `is_congested_at_t` (`0 < speed < 25 mph`), `is_zero_speed_at_t`, `congestion_rate_roll_12`, `zero_speed_rate_roll_12`
  - **Explicit Targets (`3`)**: `target_speed_15m` (`+3` steps), `target_speed_30m` (`+6` steps), `target_speed_60m` (`+12` steps) computed **within each split independently** so the tail `3/6/12` timestamps of `train` and `val` never peek into the next split.

---

## 4. Training, Evaluation Methodology & Actual Held-Out Test Results

- **Model Selection Discipline (`M3.4–M3.5`)**: All models trained on `features_train.parquet` (`random_seed = 42`) and compared strictly on `features_val.parquet`. **`random_forest`** (`n_estimators=60`, `max_depth=14`, `min_samples_leaf=20`, `max_samples=200,000` per tree for CPU efficiency) achieved the lowest validation RMSE across all three horizons and was frozen before touching `features_test.parquet`.
- **Held-Out Test Results (`M3.6`, `FULL_NETWORK`, `207` sensors, `n = 1,061,289–1,063,152`)**:
  - **Congestion Threshold**: `0.0 < speed < 25.0 mph` (HCM / Caltrans breakdown-flow threshold `<40%` of `65 mph` free-flow speed, excluding `0.0 mph` dropouts).
  - **MAPE Guard**: Excludes `|y_true| < 5.0 mph` (`132,648` rows excluded at 15m).

| Horizon | Model | MAE (`mph`) | RMSE (`mph`) | $R^2$ | MAPE (`%`) | RMSE vs Persistence | Congested MAE | Free-Flow MAE |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **15m** | Persistence | **`3.8785`** | `9.4994` | `0.8278` | `8.9981` | `0.00%` | **`7.1297`** | `3.7342` |
| **15m** | Historical Average | `13.2790` | `21.9594` | `0.0796` | `16.7748` | `-131.17%` | `15.6169` | `6.8234` |
| **15m** | Linear Regression | `4.3526` | `9.1639` | `0.8397` | `9.3399` | `+3.53%` | `8.9539` | `3.5747` |
| **15m** | HistGradientBoosting | `4.1470` | `9.0723` | `0.8429` | **`8.9078`** | `+4.50%` | `8.6625` | `3.3946` |
| **15m** | **RandomForest** *(Selected)* | `4.1305` | **`8.9501`** | **`0.8471`** | `8.9501` | **`+5.78%`** | `8.7786` | **`3.3944`** |
| **30m** | Persistence | **`5.0562`** | `12.1524` | `0.7182` | **`11.5643`** | `0.00%` | **`10.1801`** | `4.6165` |
| **30m** | Historical Average | `13.4005` | `22.0692` | `0.0706` | `17.1301` | `-81.60%` | `16.1230` | `6.9284` |
| **30m** | Linear Regression | `5.9168` | `11.6146` | `0.7426` | `12.5635` | `+4.43%` | `13.6343` | `4.5348` |
| **30m** | HistGradientBoosting | `5.4755` | `11.2950` | `0.7566` | `11.7003` | `+7.06%` | `12.7327` | **`4.2009`** |
| **30m** | **RandomForest** *(Selected)* | `5.5932` | **`11.2813`** | **`0.7572`** | `12.0140` | **`+7.17%`** | `13.2534` | `4.2949` |
| **60m** | Persistence | **`7.0724`** | `15.8029` | `0.5238` | `15.8773` | `0.00%` | **`15.3299`** | `6.1082` |
| **60m** | Historical Average | `13.8366` | `22.4474` | `0.0391` | `18.4803` | `-42.05%` | `18.0968` | `7.3100` |
| **60m** | Linear Regression | `8.4211` | `14.7794` | `0.5835` | `17.6307` | `+6.48%` | `20.9045` | `6.0782` |
| **60m** | HistGradientBoosting | `7.5531` | `14.3283` | `0.6085` | **`15.4784`** | `+9.33%` | `17.5776` | **`5.4667`** |
| **60m** | **RandomForest** *(Selected)* | `7.8024` | **`14.1796`** | **`0.6166`** | `16.4121` | **`+10.27%`** | `19.3854` | `5.6541` |

- **Honest Underperformance Findings**: While `RandomForest` beats all baselines on RMSE and $R^2$ across every horizon, **Persistence achieves lower overall MAE and congested-regime MAE** because L2-trained models shrink toward conditional means (including `0.0 mph` PeMS dropouts) without spatial graph neighbor features.

---

## 5. Artifact Management & Trusted Loading

All trained models and evaluation reports are stored outside Git under `artifacts/models/traffic/metr_la/`:
- `m3_4_baselines/`: `persistence_config.json`, `historical_average_lookup.parquet`, `linear_regression_{15,30,60}m.joblib`, `baseline_evaluation_report.json`.
- `m3_5_advanced/`: `hist_gradient_boosting_{15,30,60}m.joblib` + `.sha256`, `random_forest_{15,30,60}m.joblib` + `.sha256`, `advanced_evaluation_report.json`.
- `m3_6_evaluation/`: `test_evaluation_summary.json`, `test_per_sensor_metrics.parquet`, `test_hourly_metrics.parquet`, `test_actual_vs_predicted.parquet`.

`load_trusted_traffic_model()` enforces path containment inside `artifacts/models/traffic/` and verifies the `.sha256` sidecar checksum before `joblib.load()`.

---

## 6. Reproducible Windows PowerShell Pipeline Commands

```powershell
# M3.1 — Download & ingest METR-LA into Parquet + DuckDB
.\.venv\Scripts\python.exe scripts\run_m3_1_traffic.py ingest --dataset metr_la --download

# M3.2 — Leakage-safe preprocessing & chronological 70/15/15 splits
.\.venv\Scripts\python.exe scripts\run_m3_2_preprocess.py --dataset metr_la

# M3.3 — 35 causal features & split-isolated 15/30/60-min targets
.\.venv\Scripts\python.exe scripts\run_m3_3_features.py --dataset metr_la

# M3.4 — Train & validate baseline models (test set reserved)
.\.venv\Scripts\python.exe scripts\run_m3_4_baselines.py --dataset metr_la

# M3.5 — Train & validate HistGradientBoosting & RandomForest (test set reserved)
.\.venv\Scripts\python.exe scripts\run_m3_5_advanced.py --dataset metr_la

# M3.6 — Freeze validation winner & evaluate all 5 models on held-out test set
.\.venv\Scripts\python.exe scripts\run_m3_6_evaluate.py --dataset metr_la
```

---

## 7. API Endpoints & Dashboard

- **API (`/api/v1/traffic/*`)**: `overview`, `sensors`, `observations`, `forecast` (`POST`, tagged `HISTORICAL_BACKTEST`), `models`, `evaluation`, `comparison`, `actual-vs-predicted`.
- **Dashboard (`TrafficIntelligence.tsx`)**: Lazy-loaded page with `BENCHMARK_CITY` Los Angeles disclosure banner, dataset switcher (`metr_la` / un-ingested `pems_bay`), horizon/model/sensor selectors, Leaflet sensor map (`207` coordinates), historical & backtest forecast charts, congestion regime breakdown, actual-vs-predicted chart, and model comparison table.

---

## 8. Limitations & Future Improvements

1. **Benchmark City Only**: `metr_la` represents 2012 Los Angeles freeways, not Kolkata.
2. **Unmasked PeMS Dropouts**: `0.0 mph` readings (`8.08%`) remain in default evaluation; `treat_zero_as_missing=True` and `exclude_zero_speed_targets=True` are available for DCRNN-masked benchmarking.
3. **No Spatial Graph Edges**: Current tabular models do not pass messages across upstream/downstream road adjacency (`adj_mx`); adding spatial lag features or graph models is a natural future enhancement.
4. **Interactive Browser QA Pending**: Automated backend/frontend tests and Vite production build passed; interactive browser QA on `Traffic Intelligence` was canceled during M3.8 and remains pending.
