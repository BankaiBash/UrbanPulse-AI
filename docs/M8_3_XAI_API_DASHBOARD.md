# Module 8.3 — Explainable AI API and Dashboard Integration

**Status**: COMPLETE  
**Scope**: Exposes the M8.2 NYC MTA transit XAI engine through `/api/v1/transit/*` and integrates local + global Explainability into `TransitIntelligence.tsx`, keeping Kolkata strictly static infrastructure-only.

---

## 1. Backend XAI Endpoints (`/api/v1/transit/`)

Implemented in [`backend/app/api/transit.py`](../backend/app/api/transit.py), [`backend/app/services/transit_service.py`](../backend/app/services/transit_service.py), and [`backend/app/schemas/transit.py`](../backend/app/schemas/transit.py):

- `POST /api/v1/transit/explain`: Accepts `TransitForecastRequest` (`station_complex_id`, `horizon_hours`, optional `origin_timestamp_utc`) and returns `TransitExplainResponse` (`selected_model`, `method`, `base_value`, `raw_prediction`, `clipped_prediction`, `reconstruction_error`, `feature_order_verified`, `missing_features`, and all `38` ranked `contributions`). Rejects invalid horizons (`400`), unknown stations (`404`), collapsed DST `2026-11-01T05:00:00Z` origins (`400`), and SHA-256 mismatches (`500`).
- `GET /api/v1/transit/global-importance`: Returns cached validation-set permutation importance (`importance_rmse_delta`, `importance_std`, `relative_importance`) for all `5` horizons (`1h, 3h, 6h, 12h, 24h`) from `artifacts/reports/transit/m8_2_global_xai.json`.
- `GET /api/v1/transit/explain-metadata`: Returns `supported_horizons`, `supported_methods_by_horizon`, `feature_count: 38`, `kolkata_explanations_supported: false`, `non_causal_disclaimer`, and `limitations`.

---

## 2. Frontend Dashboard (`TransitIntelligence.tsx`)

Extended [`frontend/src/pages/TransitIntelligence.tsx`](../frontend/src/pages/TransitIntelligence.tsx), [`frontend/src/types/transit.ts`](../frontend/src/types/transit.ts), and [`frontend/src/api/client.ts`](../frontend/src/api/client.ts):
- **Synchronized Local Explanation**: Clears stale explanations on station/horizon change and fetches `postTransitExplain` using the exact `origin_timestamp_utc` of the displayed forecast.
- **Visualizations & Tables**: Diverging horizontal Recharts `BarChart` (`#2563eb` positive / `#e11d48` negative) + ranked top-10 driver table with origin values (`Missing (NaN)` preserved), contributions, share %, and plain-language associative interpretations.
- **Global Importance View**: Horizontal Recharts `BarChart` of top-10 validation permutation importance features for the active horizon.
- **Non-Causal & Kolkata Separation**: Displays an explicit `Non-Causal Attribution Notice` and renders Explainability solely on the `NYC MTA (Forecasting Benchmark)` tab.

---

## 3. Verification Results

- `ruff check src backend tests`: **All checks passed**
- `mypy src backend`: **0 issues**
- `pip check`: **No broken requirements**
- `pytest -q`: **213 passed** (including [`test_m8_3_xai_api.py`](../tests/integration/test_m8_3_xai_api.py))
- `vitest run`: **7 test files passed (`24/24` tests)**
- `tsc --noEmit` & `vite build`: **0 TypeScript errors**, production bundle built cleanly
