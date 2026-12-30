# Module 8.4 — Independent Explainable AI (XAI) Audit (`docs/M8_4_INDEPENDENT_AUDIT.md`)

**Audit Date**: 2026-12-24  
**Scope**: Read-only independent audit of Module 8 (M8.1–M8.3 Explainable AI engine, API, and dashboard integration).  
**Final Decision**: **`APPROVED WITH DOCUMENTED LIMITATIONS`**

---

## 1. Scope & Files Inspected

- Documentation: [`M8_1_XAI_FEASIBILITY_REPORT.md`](M8_1_XAI_FEASIBILITY_REPORT.md), [`M8_2_XAI_ENGINE.md`](M8_2_XAI_ENGINE.md), [`M8_3_XAI_API_DASHBOARD.md`](M8_3_XAI_API_DASHBOARD.md), [`M7_4_INDEPENDENT_AUDIT.md`](M7_4_INDEPENDENT_AUDIT.md), [`M7_5_INDEPENDENT_AUDIT.md`](M7_5_INDEPENDENT_AUDIT.md)
- Implementation & Tests: [`src/urbanpulse/transit/explainability.py`](../src/urbanpulse/transit/explainability.py), [`backend/app/api/transit.py`](../backend/app/api/transit.py), [`backend/app/services/transit_service.py`](../backend/app/services/transit_service.py), [`backend/app/schemas/transit.py`](../backend/app/schemas/transit.py), [`frontend/src/pages/TransitIntelligence.tsx`](../frontend/src/pages/TransitIntelligence.tsx), [`tests/unit/test_m8_2_xai_engine.py`](../tests/unit/test_m8_2_xai_engine.py), [`tests/integration/test_m8_2_xai_service.py`](../tests/integration/test_m8_2_xai_service.py), [`tests/integration/test_m8_3_xai_api.py`](../tests/integration/test_m8_3_xai_api.py), [`frontend/src/test/transit.test.tsx`](../frontend/src/test/transit.test.tsx)

---

## 2. Mathematical & Prediction Consistency Verification — **PASS**

Independently tested `POST /api/v1/transit/forecast` vs `POST /api/v1/transit/explain` across `5` stations (one per NYC borough) × `5` horizons (`1h, 3h, 6h, 12h, 24h`) × `2` origins (`2026-11-15T14:00:00Z` and `2026-11-01T04:00:00Z` adjacent to the DST gap):

- **Parity & Consistency**: `45` valid pairs + `5` missing-origin pairs (both endpoints returned `400` identically).
  - `MAX_PRED_CONSISTENCY_DIFF` (`|forecast.predicted_ridership - explain.clipped_prediction|`): **`0.0`**
  - `MAX_ROUNDED_RECON_DIFF` (`|(base_value + sum(rounded_contributions)) - raw_prediction|`): **`0.0400`** (expected from 2-decimal rounding across 38 terms; unrounded `reconstruction_error` is `< 1e-11`)
  - `MAX_REL_SUM_ERR` (`|sum(relative_importance) - 1.0|`): **`0.0004`**
- **Feature Ordering**: All `45` responses verified `feature_count == 38`, `feature_order_verified == True`, and `{c.feature} == set(ALL_MODEL_FEATURES)`.
- **Global Permutation Importance**: Computed strictly on `nyc_mta_features_val.parquet` (`n=5,000` rows, `3` repeats, `random_state=42`, `neg_root_mean_squared_error`) across all `5` horizons in `artifacts/reports/transit/m8_2_global_xai.json`.
- **Minor Rounding Edge Case Observed**: When an unrounded contribution lies in `(-0.005, -1e-6)` (or `(1e-6, 0.005)`), `direction` is `"negative"` (or `"positive"`) while `round(c_val, 2)` prints `0.0`. No impact on ranking or reconstruction.

---

## 3. API & Live UI Verification — **PASS**

- **API Endpoints**: Verified `POST /api/v1/transit/explain`, `GET /api/v1/transit/global-importance`, and `GET /api/v1/transit/explain-metadata` (`200 OK`, `404` unknown station, `400` invalid horizon / DST `2026-11-01T05:00:00Z`, zero filesystem paths or tracebacks leaked).
- **Live Browser QA (`1440×900` & `390×844`)**:
  - *Desktop (`1440×900`)*: Browser QA subagent (`2c9a721b-7ac6-4601-be96-3271c7a4903c`) verified `0` console errors, `200 OK` on `/explain`, `/global-importance`, and `/explain-metadata`, `Non-Causal Attribution Notice`, horizon switch (`1h` `hist_gradient_boosting` → `24h` `random_forest` with matching `83.83` and `94.15 pax/hr` forecasts), station switch (`Manhattan` → `1 Av (L)`, `392.72 pax/hr`), and complete absence of Explainability on the `Kolkata GTFS` tab.
  - *Mobile (`390×844`)*: Directly verified via screenshot `final_step_24.png` — `Global Feature Importance (24h — random_forest)` bar chart and `Local Forecast Drivers` table render cleanly inside the mobile layout with `0px` page horizontal overflow (table scrolls horizontally inside its `overflow-x-auto` card).

---

## 4. Security, Integrity & Regression Verification — **PASS**

- **Model Registry & Checksums**: Independently verified `15/15` `.joblib` SHA-256 digests against `artifacts/models/transit/model_registry.json`; M7.4 models and datasets were untouched.
- **No `.env`, Secret, or Git Changes**: No secrets exposed, no `.env` modified, no commits, pushes, or M9 work started.
- **Final Verification Suite**:
  - `ruff check src backend tests`: **All checks passed**
  - `mypy src backend`: **0 issues across 121 source files**
  - `pip check`: **No broken requirements**
  - `pytest -q`: **213 passed**
  - `vitest run`: **7 test files passed (`24/24` tests, exit `0`)**
  - `tsc --noEmit` & `vite build`: **0 TypeScript errors**, production bundle built cleanly

---

## 5. Evidence Gaps & Known Limitations

1. **Evidence Gap**: Desktop (`1440×900`) and Kolkata-tab browser checks are supported by the live browser QA subagent's session report, while `final_step_24.png` is the saved visual PNG artifact (mobile `390×844`).
2. **Methodological Limitations**: Saabas tree-path decomposition is path-order dependent (not Shapley coalition-averaged), attributions are associative (non-causal) and reconcile to `raw_prediction` before `0.0` clipping, and explanations apply strictly to the `386`-station NYC MTA benchmark cohort (never Kolkata).

**Final Audit Decision**: **`APPROVED WITH DOCUMENTED LIMITATIONS`**
