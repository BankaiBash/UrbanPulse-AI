# Module 7.4 — Independent Technical Audit (`docs/M7_4_INDEPENDENT_AUDIT.md`)

**Audit Date**: 2026-12-24  
**Scope**: Read-only technical audit of Module 7.4 (Transit Demand Forecasting Models — NYC MTA `386`-station primary cohort).  
**Final Decision**: **`APPROVED WITH DOCUMENTED LIMITATIONS`** (ready for M7.5).

---

## Executive Summary

| Audit Area | Status | Key Finding |
| --- | --- | --- |
| 1. Target & Feature Leakage | **PASS** | All `38` features are strictly `<= origin t`; `seasonal_anchor_24h` (`y(t+h-24h)`) and `seasonal_anchor_168h` (`y(t+h-168h)`) are strictly `<= t` for all `h <= 24`; `station_train_mean_ridership`, `borough_code`, `SimpleImputer`, and `StandardScaler` are fit on `train` only. |
| 2. Train / Val / Test Integrity | **PASS** | Global chronological `70/15/15` split (`0` duplicate `(station_complex_id, timestamp_utc)` rows, `0` cross-split target leaks at boundaries across all 5 horizons). Model selection used `val` RMSE only; `test` was evaluated once. |
| 3. Independent Metric Verification | **PASS** | Independent recalculation across all `6` models × `5` horizons on `test` matched `artifacts/reports/transit/m7_4_evaluation_report.json` to `0.0` diff in MAE, RMSE, and R² with identical `n_samples` per horizon. |
| 4. Model & Artifact Integrity | **PASS** | All `15` `.joblib` bundles matched `artifacts/models/transit/model_registry.json` SHA-256 digests (`15/15`), loaded cleanly, and matched exact `38`-feature ordering and documented hyperparameters (`random_seed = 42`, CPU-only). |
| 5. Statistical & Practical Interpretation | **WARNING** | Gains over `seasonal_naive_168h` are genuine (`383–385/386` stations improved on RMSE across all 5 horizons and all 5 boroughs), **but** pooled `R²` (`0.9470–0.9780`) is elevated by cross-station scale variance, and aggregate RMSE is heavily weighted by high-volume Manhattan hubs (`RMSE = 196.76` at `1h` vs Bronx `51.10`). Models are NYC benchmarks only and do not represent Kolkata. |

---

## 1. Target and Feature Leakage Audit — **PASS**

Inspected [`src/urbanpulse/transit/features.py`](../src/urbanpulse/transit/features.py) (`build_gap_aware_transit_features`, `compute_seasonal_naive_predictions`) and [`src/urbanpulse/transit/modelling.py`](../src/urbanpulse/transit/modelling.py) (`fit_train_encoders`, `prepare_horizon_matrix`, `_build_estimators`):

- **Targets (`target_{1,3,6,12,24}h`)**: Constructed via exact UTC shift `timestamp_utc - h` (`y(t + h)`), leaving `NaN` when the target hour is missing or equals the collapsed `2026-11-01T05:00:00Z` DST gap.
- **Seasonal Anchors (`seasonal_anchor_24h`, `seasonal_anchor_168h`)**: Computed as `y(t + h - 24h)` and `y(t + h - 168h)` using exact UTC lookups. For all `h in {1, 3, 6, 12, 24}`, `h - 24 <= 0` and `h - 168 <= -144`, so every anchor timestamp is strictly `<= t`.
- **Lags & Rolling Windows**: `ridership_lag_{1,2,3,6,12,24,168}h` and `transfers_lag_{1,24,168}h` use exact UTC `timestamp_utc + k` shifts. Rolling mean/std features (`ridership_roll_mean_3h`, `ridership_roll_std_3h`, `ridership_roll_mean_past_anchors`, `ridership_roll_std_past_anchors`) are computed strictly from past lags (`t-1..t-24`) with `skipna=False`.
- **Station & Borough Encodings**: `fit_train_encoders(train_df)` computes `station_train_mean_ridership` and `borough_code` strictly from `train_df` (`val` and `test` are mapped using frozen train dictionaries, with unseen values falling back to `global_mean` / `-1`).
- **Imputation & Scaling**: `SimpleImputer(strategy="median")` and `StandardScaler()` are inside `sklearn.pipeline.Pipeline` and fit strictly on `x_train` (`HistGradientBoostingRegressor` handles `NaN` natively).

---

## 2. Train / Validation / Test Integrity — **PASS**

Independently verified directly on `nyc_mta_features_{train,val,test}.parquet`:
- **Chronological Boundaries**:
  - `train` max: `2026-08-13T15:00:00+00:00` `<` `val` min: `2026-08-13T16:00:00+00:00`
  - `val` max: `2026-10-07T09:00:00+00:00` `<` `test` min: `2026-10-07T10:00:00+00:00`
- **Duplicates & Cohort**: `0` duplicate `(station_complex_id, timestamp_utc)` rows in `train`, `val`, or `test`; all three splits contain the exact same `386` stations.
- **Cross-Split Boundary Target Masking**: Confirmed `0` non-null targets crossing split boundaries (`(timestamp_utc + h) > split_max`) in `train` or `val` for all five horizons (`1h, 3h, 6h, 12h, 24h`).
- **History Windows**: `val` and `test` seasonal anchor lookups (`y(t + h - S)`) use `train_tail` and `val_tail` respectively, which are strictly `<= origin t`.

---

## 3. Independent Metric Verification — **PASS**

Loaded all `15` persisted `.joblib` models and independently recomputed `MAE`, `RMSE`, `R²`, and `n_samples` on `nyc_mta_features_test.parquet` across all `6` models × `5` horizons (`30` evaluations total):
- **Maximum discrepancy vs `artifacts/reports/transit/m7_4_evaluation_report.json`**: `MAE diff = 0.0`, `RMSE diff = 0.0`, `R² diff = 0.0`.
- **Identical Eligible Rows**: Verified identical `n_test` across all 6 models per horizon (`1h: 492,883`, `3h: 491,564`, `6h: 490,079`, `12h: 487,705`, `24h: 485,699`). Slight count decreases at longer horizons are expected due to end-of-dataset target masking and the `2026-11-01T05:00:00Z` DST gap.
- **Why ML Models Beat `seasonal_naive_168h` Strongly**: Confirmed genuine predictive signal rather than leakage or misalignment. `seasonal_naive_168h` uses only `y(t + h - 168h)`, which degrades on US Federal Holidays (`2026-09-07`, `2026-10-12`, `2026-11-11`, `2026-11-26`), weather shifts, and recent demand level changes; tree models combine `seasonal_anchor_168h`, `seasonal_anchor_24h`, recent `ridership(t)`/lags, holiday/calendar features, and weather.

---

## 4. Model & Artifact Integrity — **PASS**

- **Registry & Checksums**: All `15/15` `.joblib` files in `artifacts/models/transit/` matched their SHA-256 hashes in `artifacts/models/transit/model_registry.json`.
- **Feature Ordering & Config**: Every bundle stores `feature_names == ALL_MODEL_FEATURES` (`38` features), `encoders`, and `random_seed = 42`, and matches the documented CPU-only scikit-learn configurations (`Ridge(alpha=10.0)`, `RandomForestRegressor(n_estimators=50, max_depth=16, max_samples=200_000, min_samples_leaf=5)`, `HistGradientBoostingRegressor(max_iter=200, max_depth=8, learning_rate=0.08, min_samples_leaf=20)`).
- **Selection Criterion**: Selected models (`hist_gradient_boosting` for `1h, 3h, 6h, 12h`; `random_forest` for `24h`) were chosen strictly by lowest `val` RMSE.

---

## 5. Statistical & Practical Interpretation — **WARNING**

Independent per-station and per-borough test diagnostics for the selected models vs `seasonal_naive_168h`:

| Horizon | Selected Model | Unweighted Station MAE (`ML` vs `s168`) | Unweighted Station RMSE (`ML` vs `s168`) | Stations Beating `s168` (MAE / RMSE) |
| --- | --- | ---: | ---: | ---: |
| **1h** | `hist_gradient_boosting` | `43.06` vs `68.18` | `77.09` vs `148.77` | `384 / 386` \| `385 / 386` |
| **3h** | `hist_gradient_boosting` | `56.00` vs `68.38` | `103.98` vs `149.45` | `384 / 386` \| `385 / 386` |
| **6h** | `hist_gradient_boosting` | `58.19` vs `68.35` | `108.10` vs `149.41` | `376 / 386` \| `383 / 386` |
| **12h** | `hist_gradient_boosting` | `62.92` vs `68.41` | `118.77` vs `149.58` | `348 / 386` \| `383 / 386` |
| **24h** | `random_forest` | `56.38` vs `69.01` | `116.26` vs `150.54` | `385 / 386` \| `384 / 386` |

- **Borough Stability (`1h` / `24h` Test MAE & RMSE)**: Selected models beat `seasonal_naive_168h` in all 5 boroughs (e.g., at `1h`: Bronx `19.22 / 51.10` vs `28.66 / 82.60`, Brooklyn `28.96 / 75.50` vs `45.97 / 143.36`, Manhattan `79.38 / 196.76` vs `126.71 / 379.15`, Queens `33.19 / 85.13` vs `52.25 / 175.69`, Staten Island `44.81 / 80.19` vs `59.52 / 127.44`).
- **Documented Limitations**:
  1. Aggregate RMSE (`124.09–191.63`) is heavily driven by high-volume Manhattan hubs compared to unweighted station mean RMSE (`77.09–116.26`).
  2. Pooled `R²` (`0.9470–0.9780`) reflects both temporal accuracy and cross-station volume variance across `386` heterogeneous stations.
  3. At `h=12h`, `38/386` stations had slightly higher MAE than `seasonal_naive_168h` (`348/386` won on MAE, `383/386` won on RMSE).
  4. **NYC Benchmark Only**: These models do **not** represent Kolkata passenger demand.

---

## 6. Final Audit Decision

**`APPROVED WITH DOCUMENTED LIMITATIONS`** — M7.4 is scientifically sound, leakage-free, and reproducible, and is cleared to proceed to **M7.5**.
