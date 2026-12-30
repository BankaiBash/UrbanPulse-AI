# Module 8.1 — Explainable AI (XAI) Feasibility and Architecture Audit

**Audit Date**: 2026-12-24  
**Scope**: READ-ONLY feasibility and architecture design for Module 8 (Explainable AI for M7.4/M7.5 NYC MTA Transit Demand Forecasting).  
**Final Decision**: **`READY WITH LIMITATIONS`**

---

## 1. Existing Architecture Findings

Inspected `artifacts/models/transit/model_registry.json`, `artifacts/reports/transit/m7_4_evaluation_report.json`, [`src/urbanpulse/transit/modelling.py`](../src/urbanpulse/transit/modelling.py), [`backend/app/services/transit_service.py`](../backend/app/services/transit_service.py), and [`frontend/src/pages/TransitIntelligence.tsx`](../frontend/src/pages/TransitIntelligence.tsx):

- **Selected Production Models (5 Horizons, 38 Causal Features)**:
  - `1h`, `3h`, `6h`, `12h`: `HistGradientBoostingRegressor` (`200` trees, `max_depth=8`, `~320 KB` each `.joblib`, native `NaN` handling).
  - `24h`: `Pipeline(SimpleImputer(strategy="median"), RandomForestRegressor(n_estimators=50, max_depth=16, max_samples=200_000, min_samples_leaf=5))` (`~14.1 MB` `.joblib`).
- **Feature Ordering & Inference**: Exact `38`-feature tuple `ALL_MODEL_FEATURES` is stored in every `.joblib` bundle and enforced on load after SHA-256 verification.
- **Kolkata Separation**: Kolkata has static GTFS topology only (`733` stops across `141` wards, `forecasting_supported: false`); XAI applies **strictly** to the `386`-station NYC MTA benchmark cohort and must never generate Kolkata ridership explanations.

---

## 2. Installed Environment & Explanation Method Compatibility

Checked `.venv` package versions:
- `Python`: `3.13.6`
- `scikit-learn`: `1.10.0`
- `numpy`: `2.5.5`
- `scipy`: `1.18.1`
- `joblib`: `1.6.0`
- `shap`: **NOT INSTALLED**
- `lime`: **NOT INSTALLED**

### Method Compatibility by Model Type

| Method | `HistGradientBoostingRegressor` (`1h–12h`) | `RandomForestRegressor` Pipeline (`24h`) | Notes |
| --- | --- | --- | --- |
| **SHAP `TreeExplainer`** | **Unavailable** (`shap` not installed; Python `3.13.6` + NumPy `2.5.5` compatibility risk with `shap`/`numba`) | **Unavailable** (`shap` not installed) | Avoid adding fragile binary dependencies unless pinned and verified. |
| **Native Tree-Path Decomposition (Saabas / TreeInterpreter-style in NumPy)** | **Supported** via `est._predictors[i][0].nodes` + `est._baseline_prediction` (handles `NaN` via `missing_go_to_left`) | **Supported** via `imputer.transform(x)` + `tree_.children_left/right/feature/threshold/value` | **Zero new dependencies**, `< 6 ms` per request, exact additive reconstruction (`~1e-12`). |
| **`sklearn.inspection.permutation_importance`** | **Supported** (global importance on `val` split) | **Supported** (global importance on `val` split) | Uniformly measures RMSE degradation across both model families without touching `test`. |
| **Model-Intrinsic `.feature_importances_`** | **Not supported** (`AttributeError` on `HistGradientBoostingRegressor`) | Supported (MDI impurity) | Cannot be used uniformly across all 5 horizons; use `permutation_importance` instead. |
| **LIME / KernelSHAP** | Slow per-request perturbation (`100s–1000s` of model calls per request) | Slow per-request perturbation | Unsuitable for interactive API latency on CPU. |

---

## 3. Computational Feasibility (Windows CPU-Only Benchmarks)

Executed read-only benchmarks on the actual persisted M7.4 models (`m7_4_hist_gradient_boosting_h1.joblib` and `m7_4_random_forest_h24.joblib`):
- **Local Tree-Path Decomposition**:
  - `HistGradientBoostingRegressor` (`h=1h`, `200` trees): **`4.44 ms`** per single-row explanation; `actual = 1666.855331`, `reconstructed = 1666.855331`, **`|diff| = 9.09e-13`**.
  - `RandomForestRegressor` (`h=24h`, `50` trees): **`5.12 ms`** per single-row explanation; `actual = 1303.292400`, `reconstructed = 1303.292400`, **`|diff| = 2.27e-13`**.
- **Global Permutation Importance (`5,000` validation rows, `3` repeats, `neg_root_mean_squared_error`, `n_jobs=-1`)**:
  - `HistGradientBoostingRegressor` (`h=1h`): **`7.37 s`** (Top 3 indices: `[0, 37, 36]` → `ridership`, `seasonal_anchor_168h`, `seasonal_anchor_24h`).
  - `RandomForestRegressor` (`h=24h`): **`10.52 s`** (Top 3 indices: `[37, 0, 36]` → `seasonal_anchor_168h`, `ridership`, `seasonal_anchor_24h`).
  - Precomputing all `5` horizons offline into `artifacts/reports/transit/m8_2_global_xai.json` takes `< 45 s` total and enables `< 5 ms` cached API responses.

---

## 4. Recommended Implementation Architecture

1. **Core XAI Engine (`src/urbanpulse/transit/explainability.py`)**:
   - **Local Explanations (On-Demand)**: Pure-NumPy tree-path contribution decomposition (`explain_local_prediction(bundle, x_row)`) returning `base_value`, `raw_prediction`, `clipped_prediction`, `reconstruction_error`, and all `38` signed feature contributions (`positive` and `negative` drivers) + grouped feature categories (Recent Ridership, Seasonal Anchors, Calendar/Holiday, Weather, Station Metadata).
   - **Global Explanations (Precomputed Offline)**: `sklearn.inspection.permutation_importance` on a stratified/chronological sample of `nyc_mta_features_val.parquet` (never touching `test`), persisted with SHA-256 provenance under `artifacts/reports/transit/m8_2_global_xai.json`.
2. **Backend API (`/api/v1/transit/explain`)**:
   - `POST /api/v1/transit/explain`: Accepts `TransitForecastRequest` (`station_complex_id`, `horizon_hours`, optional `origin_timestamp_utc`), reuses `transit_service`'s verified model cache and `prepare_horizon_matrix()`, and returns top positive/negative local drivers, `base_value`, `reconstruction_error`, `missing_features`, and limitations.
   - `GET /api/v1/transit/global-importance`: Returns precomputed permutation importance per horizon (`1h–24h`) with `val` sample count and standard deviations.
3. **Frontend Dashboard (`TransitIntelligence.tsx`)**:
   - Add an **Explainability** section below the forecast chart/tables showing:
     - **Local Forecast Drivers** (horizontal diverging bar chart of top positive/negative feature contributions for the selected station, origin, and horizon).
     - **Global Model Importance** (bar chart of validation permutation importance with error bars for the selected horizon).
     - Explicit disclosures: associative (non-causal) feature attributions, path-dependent Saabas approximation vs Shapley values, and NYC-only benchmark scope.

---

## 5. Validation & Testing Plan

1. **Feature Ordering & Input Parity**: Assert `len(contributions) == 38` and exact alignment with `ALL_MODEL_FEATURES` and `prepare_horizon_matrix()` outputs.
2. **Additive Reconstruction Check**: Assert `abs((base_value + sum(contributions)) - raw_prediction) < 1e-6` for both `HistGradientBoostingRegressor` and `RandomForestRegressor` across normal and `NaN`-containing rows (e.g., adjacent to the `2026-11-01T05:00:00Z` DST gap).
3. **Leakage & Split Integrity**: Global permutation importance must be computed strictly on `nyc_mta_features_val.parquet` (never `test`).
4. **API & Frontend Tests**: Unit tests for HGB/RF tree-path decomposition and `NaN` routing, integration tests for `/api/v1/transit/explain` and `/global-importance` (including `400`/`404`/DST rejection), and Vitest component tests.

---

## 6. Risks and Limitations

1. **Path-Dependent Attribution (Saabas vs TreeSHAP)**: Native tree-path decomposition is exact-additive (`~1e-12`) and fast (`~5 ms`), but unlike Shapley values it is order-dependent along individual tree paths and should be labeled as *tree-path feature attribution*, not Shapley values.
2. **Non-Causality**: Attributions reflect associative model splits, not causal ridership effects.
3. **Clipping Boundary**: Forecasts are clipped at `0.0`; if `raw_prediction < 0`, `base_value + sum(contributions)` equals `raw_prediction` prior to clipping.
4. **NYC Benchmark Only**: No ridership explanations exist or may be generated for Kolkata.

---

## 7. Exact Implementation Stages

- **M8.2**: Implement `src/urbanpulse/transit/explainability.py`, offline global permutation importance script + artifact, and unit/integration tests.
- **M8.3**: Integrate `/api/v1/transit/explain` and `/api/v1/transit/global-importance` into FastAPI + `TransitIntelligence.tsx` dashboard, run full verification and live browser QA.

**Final Decision**: **`READY WITH LIMITATIONS`**
