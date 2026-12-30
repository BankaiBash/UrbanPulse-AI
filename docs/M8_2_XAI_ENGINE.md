# Module 8.2 — Explainable AI (XAI) Engine Implementation

**Status**: COMPLETE  
**Scope**: Backend local and global XAI engine for the M7.4 NYC MTA `386`-station transit demand forecasting models (`1h, 3h, 6h, 12h, 24h`). Kolkata ridership explanations remain unsupported (`forecasting_supported: false`).

---

## 1. Methods Implemented

Implemented in [`src/urbanpulse/transit/explainability.py`](../src/urbanpulse/transit/explainability.py) with **zero new external dependencies**:

1. **Local Forecast Explanations (`explain_local_prediction`)**:
   - **Horizons `1h, 3h, 6h, 12h` (`HistGradientBoostingRegressor`)**: Pure-NumPy Saabas tree-path decomposition across `_predictors` and `_baseline_prediction`, preserving `NaN` routing via `missing_go_to_left`.
   - **Horizon `24h` (`Pipeline(SimpleImputer(median), RandomForestRegressor)`)**: Transforms the `38`-feature row with the exact train-fitted `SimpleImputer` and averages tree-path decompositions across all `50` trees.
   - **Outputs**: `feature`, `label`, `category`, `value`, `is_missing`, `contribution`, `relative_importance`, `direction` (`positive`/`negative`/`neutral`), non-causal `explanation`, `base_value`, `raw_prediction`, `clipped_prediction`, and `reconstruction_error`.
   - **Validation**: Verifies `ALL_MODEL_FEATURES` (`38`-feature) ordering, rejects unsupported estimator types (`TypeError`), and asserts `|raw_prediction - (base_value + sum(contributions))| <= 1e-4`.

2. **Global Feature Importance (`compute_global_permutation_importance`)**:
   - Executed via [`scripts/run_m8_2_transit_xai.py`](../scripts/run_m8_2_transit_xai.py) using `sklearn.inspection.permutation_importance` (`n_eval_samples=5000`, `n_repeats=3`, `random_state=42`, `neg_root_mean_squared_error`) strictly on `nyc_mta_features_val.parquet` (never touching `test`).
   - Persisted to `artifacts/reports/transit/m8_2_global_xai.json` with SHA-256 provenance.

3. **Backend Service & Caching**:
   - Added `TransitFeatureContribution`, `TransitExplainResponse`, `TransitGlobalImportanceItem`, `TransitGlobalImportanceHorizon`, and `TransitGlobalImportanceResponse` to [`backend/app/schemas/transit.py`](../backend/app/schemas/transit.py).
   - Added `explain_forecast()` (cached in `_EXPLAIN_CACHE` by `(station_complex_id, horizon_hours, origin_timestamp_utc, artifact_sha256)`) and `get_global_importance()` (cached via `@lru_cache`) in [`backend/app/services/transit_service.py`](../backend/app/services/transit_service.py), preserving SHA-256 verification and `2026-11-01T05:00:00Z` DST gap rejection.

---

## 2. Remaining Limitations
- Tree-path decomposition is path-order dependent (Saabas method), not Shapley coalition-averaged.
- Attributions are associative (non-causal) and reconcile to `raw_prediction` prior to `0.0` clipping.
- Applies strictly to the NYC MTA benchmark cohort; Kolkata ridership explanations are not supported.
