# Module 7.5 — Independent Technical Audit (`docs/M7_5_INDEPENDENT_AUDIT.md`)

**Audit Date**: 2026-12-24  
**Scope**: Read-only technical audit of Module 7.5 (Transit Forecasting API and Dashboard Integration).  
**Final Decision**: **`APPROVED WITH DOCUMENTED LIMITATIONS`** (ready for M7.6).

---

## Executive Summary

| Audit Area | Status | Key Finding |
| --- | --- | --- |
| 1. Prediction Parity (M7.4 vs M7.5 API) | **PASS** | `45` parity comparisons across `5` boroughs × `5` horizons × `2` origins (including `2026-11-01T04:00:00Z` adjacent to the DST gap): `MAX_PRED_DIFF = 0.0`, `MAX_S24_DIFF = 0.0`, `MAX_S168_DIFF = 0.0`. |
| 2. Forecast Timestamp & Feature Availability | **PASS** | Origin timestamp is explicit; all lags and seasonal anchors (`y(t+h-24h)`, `y(t+h-168h)`) use exact UTC lookups `<= origin_ts`; missing values remain `NaN`/`null`; `2026-11-01T05:00:00Z` DST gap returns `400`. |
| 3. Model Registry & Artifact Security | **PASS** | All `15/15` `.joblib` SHA-256 digests are verified against `artifacts/models/transit/model_registry.json` before `joblib.load()`, `ALL_MODEL_FEATURES` (`38` features) is asserted, bundles are cached in `_MODEL_CACHE`, and no model path can be supplied by API callers. |
| 4. API Correctness | **PASS** | All `7` `/api/v1/transit/*` endpoints return typed schemas (`200`), invalid horizons and DST/missing origins return `400`, unknown stations return `404`, and `0` local paths or stack traces are exposed. |
| 5. Frontend Correctness | **PASS** | NYC benchmark forecasting and Kolkata static GTFS (`forecasting_supported: false`) are strictly separated; held-out actuals are labeled `Actual (Held-Out)`, no fake confidence intervals are shown, and `tsc && vite build` passed with `0` errors. |
| 6. Vitest `EPERM` Investigation | **PASS (Env Issue)** | Confirmed `frontend/node_modules/jsdom/package.json` exists. Inside the Windows sandbox, Vitest's ESM scope lookup traverses up to `<USER_HOME>\package.json` (`EPERM`), causing exit `1` despite `24/24` passing tests. Outside the sandbox, `vitest run` exits `0` (`7/7` files, `24/24` tests in `4.13s`). |
| 7. Reproducibility & Test Coverage | **WARNING** | Backend integration tests ([`test_m7_5_transit_api.py`](../tests/integration/test_m7_5_transit_api.py)) cover the real prediction path end-to-end, while [`transit.test.tsx`](../frontend/src/test/transit.test.tsx) mocks `urbanPulseApi` and live browser QA has not been executed yet. |

---

## 1. Prediction Parity Verification — **PASS**

Independently compared the original M7.4 inference path (`prepare_horizon_matrix(te, h, encoders, history_df=va_tail)` + `bundle["estimator"].predict(...)`) against `POST /api/v1/transit/forecast` via FastAPI `TestClient` across **5 stations** (one per NYC borough: `Manhattan`, `Brooklyn`, `Queens`, `Bronx`, `Staten Island`), **5 horizons** (`1h, 3h, 6h, 12h, 24h`), and **2 origins** (`2026-11-15T14:00:00Z` and `2026-11-01T04:00:00Z` immediately preceding the collapsed DST hour):
- **Total comparisons**: `45`
- **Maximum absolute ML prediction difference (`|M7.4 - M7.5 API|`)**: **`0.0`**
- **Maximum `seasonal_naive_24h` difference**: **`0.0`**
- **Maximum `seasonal_naive_168h` difference**: **`0.0`**
- **Feature ordering**: `tuple(bundle["feature_names"]) == ALL_MODEL_FEATURES` (`38` features) verified on every loaded model.

---

## 2. Forecast Timestamp & Feature Availability — **PASS**

Inspected [`backend/app/services/transit_service.py`](../backend/app/services/transit_service.py):
- `generate_forecast()` queries `hist_df` strictly for `timestamp_utc >= origin_ts - 168h` and `timestamp_utc <= origin_ts`.
- `actual_lookup` (fetched separately for `> origin_ts`) is used **only** to populate `actual_ridership` (`Actual (Held-Out)`) in the response and is never passed into `prepare_horizon_matrix()`.
- Missing observations at `origin_ts` or requests targeting `2026-11-01T05:00:00Z` raise `ValueError` (`HTTP 400`), preventing zero-filling or fabrication.

---

## 3. Model Registry & Artifact Security — **PASS**

- `load_verified_model()` resolves `model_name` and `horizon_hours` exclusively from `artifacts/models/transit/model_registry.json`; API callers cannot pass arbitrary model names or filesystem paths.
- SHA-256 verification (`sha256_file(artifact_path) == expected_sha`) executes **before** `joblib.load(artifact_path)`.
- Verified bundles are cached in `_MODEL_CACHE` keyed by `(model_name, horizon_hours, expected_sha)`.
- Corrupted artifacts raise `RuntimeError` (`HTTP 500`), missing artifacts raise `FileNotFoundError` (`HTTP 503`), and [`test_m7_5_transit_api_service.py`](../tests/unit/test_m7_5_transit_api_service.py) verifies corruption rejection.

---

## 4. API Correctness — **PASS**

All `7` endpoints under `/api/v1/transit/` were tested via `TestClient(app)`:
- `GET /cities`, `GET /stations`, `GET /observations`, `POST /forecast`, `GET /models`, `GET /kolkata-infrastructure`, `GET /limitations` all returned `200` with zero `C:\` path or local username leaks.
- Error handling verified: unknown station `POST /forecast` -> `404`, unknown station `GET /observations` -> `404`, invalid horizon (`7`) -> `400`, collapsed DST origin (`2026-11-01T05:00:00Z`) -> `400`, with zero `Traceback` or local path exposure.

---

## 5. Frontend Correctness & Vitest `EPERM` Investigation — **PASS**

- **UI & Separation**: [`TransitIntelligence.tsx`](../frontend/src/pages/TransitIntelligence.tsx) separates `NYC MTA (Forecasting Benchmark)` from `Kolkata GTFS (Static Infrastructure)` via explicit tabs, uses `connectNulls={false}` on observed ridership, labels held-out actuals as `Actual (Held-Out)`, displays corrected `Seasonal Naive 168h` values, and displays no fabricated confidence intervals.
- **Vitest `EPERM` Diagnosis**: `frontend/node_modules/jsdom/package.json` is present. Inside the Windows sandbox, Vitest's ESM scope resolver attempts to read `<USER_HOME>\package.json` above the workspace root (`EPERM`), causing exit `1` despite passing all `24/24` tests. Running `.\node_modules\.bin\vitest.cmd run` outside the sandbox confirmed **`Test Files 7 passed (7), Tests 24 passed (24)` with exit code `0` in `4.13s`**.

---

## 6. Remaining Limitations & Recommended Next Steps (M7.6)

1. **No Live Browser QA Yet**: M7.5 frontend verification used Vitest (`24/24` mocked API) and `tsc && vite build`; live browser QA against the running FastAPI + Vite servers (desktop `1440x900` and mobile `390x844`) should be executed in **M7.6**.
2. **NYC Benchmark Scope**: All transit demand forecasts apply strictly to the `386`-station NYC MTA cohort, not Kolkata.

**Final Decision**: **`APPROVED WITH DOCUMENTED LIMITATIONS`** — cleared for **M7.6**.
