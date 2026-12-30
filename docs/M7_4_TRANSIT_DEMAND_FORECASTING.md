# Module 7.4 — Transit Demand Forecasting Models (NYC MTA Benchmark)

**Status**: COMPLETE  
**Benchmark Scope**: NYC MTA hourly subway ridership (`386`-station primary cohort, `>= 95%` hourly coverage). **Does not represent Kolkata transit demand** (Kolkata GTFS provides static schedule/topology only in M7.1–M7.2).

---

## 1. Pre-Modelling Baseline Alignment Correction (M7.3 Audit Resolution)

Before training ML models, `evaluate_validation_baselines()` in [`src/urbanpulse/transit/features.py`](../src/urbanpulse/transit/features.py) was corrected so that for forecast origin `t`, horizon `h`, and seasonal period `S`:
- **Persistence**: `y(t)`
- **Seasonal Naive 24h**: exact UTC lookup `y(t + h - 24h)` (equals Persistence identically at `h = 24`)
- **Seasonal Naive 168h**: exact UTC lookup `y(t + h - 168h)`

All baselines and ML models are evaluated on **identical eligible rows per horizon** (preserving missing hours and the `2026-11-01T05:00:00Z` `DST_FALLBACK_UPSTREAM_COLLAPSED` gap without interpolation). [`docs/M7_3_TRANSIT_EDA_FEATURE_ENGINEERING.md`](M7_3_TRANSIT_EDA_FEATURE_ENGINEERING.md) has been updated with a transparent correction note; [`docs/M7_3_INDEPENDENT_AUDIT.md`](M7_3_INDEPENDENT_AUDIT.md) remains unmodified.

---

## 2. Leakage-Safe Modelling Architecture

Implemented in [`src/urbanpulse/transit/modelling.py`](../src/urbanpulse/transit/modelling.py) and executed via [`scripts/run_m7_4_transit_modelling.py`](../scripts/run_m7_4_transit_modelling.py):
- **38 Causal Features** (`<= origin t`): M7.3 ridership/transfer lags & rolling stats, `America/New_York` calendar + cyclical encodings + OPM US Federal Holidays, aligned ERA5 weather, station coordinates, train-only `station_train_mean_ridership` and `borough_code`, plus exact causal target-hour seasonal anchors `seasonal_anchor_24h = y(t + h - 24h)` and `seasonal_anchor_168h = y(t + h - 168h)` (strictly `<= t` for all `h <= 24`).
- **Models Compared** (`random_seed = 42`):
  1. `persistence_t`: `y(t)`
  2. `seasonal_naive_24h`: `y(t + h - 24h)`
  3. `seasonal_naive_168h`: `y(t + h - 168h)`
  4. `ridge`: `SimpleImputer(median)` + `StandardScaler` + `Ridge(alpha=10.0)`
  5. `random_forest`: `SimpleImputer(median)` + `RandomForestRegressor(n_estimators=50, max_depth=16, max_samples=200_000, min_samples_leaf=5)`
  6. `hist_gradient_boosting`: `HistGradientBoostingRegressor(max_iter=200, max_depth=8, learning_rate=0.08, min_samples_leaf=20)` (`xgboost` was not installed in `.venv`)
- **Selection & Evaluation Protocol**: Models were trained strictly on `nyc_mta_features_train.parquet`, selected per horizon by **lowest validation RMSE** on `nyc_mta_features_val.parquet`, and evaluated once on untouched `nyc_mta_features_test.parquet`.

---

## 3. Validation & Untouched Test Results

### Validation Split (`nyc_mta_features_val.parquet`, MAE / RMSE / R²)

| Horizon | `n_val` | Persistence `y(t)` | Seasonal Naive 24h | Seasonal Naive 168h | Ridge | Random Forest | HistGradientBoosting |
| --- | ---: | --- | --- | --- | --- | --- | --- |
| **1h** | `493,819` | `119.22` / `329.70` / `0.8260` | `95.40` / `312.69` / `0.8435` | `52.64` / `198.86` / `0.9367` | `43.80` / `140.96` / `0.9682` | `34.90` / `125.81` / `0.9747` | **`37.33` / `112.59` / `0.9797`** |
| **3h** | `492,271` | `271.09` / `664.06` / `0.2954` | `95.57` / `313.14` / `0.8433` | `52.69` / `199.11` / `0.9366` | `58.37` / `180.40` / `0.9480` | `43.05` / `156.31` / `0.9610` | **`44.98` / `147.12` / `0.9654`** |
| **6h** | `490,555` | `383.50` / `854.91` / `-0.1760` | `95.41` / `313.04` / `0.8423` | `52.57` / `198.78` / `0.9364` | `62.45` / `185.61` / `0.9446` | `44.09` / `157.64` / `0.9600` | **`47.43` / `153.75` / `0.9620`** |
| **12h** | `488,202` | `480.63` / `991.21` / `-0.5815` | `95.79` / `313.39` / `0.8419` | `52.65` / `199.16` / `0.9362` | `62.83` / `190.41` / `0.9416` | `48.22` / `169.00` / `0.9540` | **`50.61` / `160.90` / `0.9583`** |
| **24h** | `486,387` | `95.94` / `313.57` / `0.8420` | `95.94` / `313.57` / `0.8420` | `52.95` / `199.69` / `0.9359` | `58.58` / `186.94` / `0.9438` | **`47.99` / `173.31` / `0.9517`** | `51.81` / `176.74` / `0.9498` |

### Selected Models — Untouched Test Split (`nyc_mta_features_test.parquet`)

| Horizon | Selected Model | `n_test` | Test MAE | Test RMSE | Test R² | Best Baseline Test RMSE (`seasonal_naive_168h`) | Station Median / P90 RMSE |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| **1h** | `hist_gradient_boosting` | `492,883` | `43.37` | `124.09` | `0.9780` | `239.15` | `46.55` / `149.61` |
| **3h** | `hist_gradient_boosting` | `491,564` | `56.41` | `162.23` | `0.9624` | `240.36` | `60.51` / `215.89` |
| **6h** | `hist_gradient_boosting` | `490,079` | `58.59` | `167.96` | `0.9597` | `240.59` | `62.00` / `222.55` |
| **12h** | `hist_gradient_boosting` | `487,705` | `63.36` | `183.60` | `0.9514` | `240.62` | `70.10` / `235.57` |
| **24h** | `random_forest` | `485,699` | `56.75` | `191.63` | `0.9470` | `241.81` | `62.52` / `224.34` |

Every selected ML model beat all three baselines on both validation and untouched test splits across all five horizons.

---

## 4. Persisted Artifacts

- **Trained Models (`15` `.joblib` bundles + SHA-256 registry)**: `artifacts/models/transit/model_registry.json`
- **Full Evaluation Report (Aggregate + Station-Level)**: `artifacts/reports/transit/m7_4_evaluation_report.json`
- **Tests**: [`tests/unit/test_m7_4_transit_modelling.py`](../tests/unit/test_m7_4_transit_modelling.py), [`tests/integration/test_m7_4_transit_modelling_warehouse.py`](../tests/integration/test_m7_4_transit_modelling_warehouse.py)
