# UrbanPulse AI — M10.9 FastAPI Backend Integration Report

**Document Status:** Complete & Verified (No React UI Yet)  
**Date:** 2026-12-30  
**Repository:** `BankaiBash/UrbanPulse-AI`  
**Branch:** `main`  
**Baseline Commit:** `807141b`  
**Upstream Docs:** `docs/M10_2_SYSTEM_SPECIFICATION.md`, `docs/M10_8_EVALUATION_REPORT.md`

---

## 1. M10.8 Pre-Integration Fixes Resolved Before Wiring

All `4` defects reported by M10.8 were fixed cleanly prior to backend integration:

| Defect ID | Fix Applied |
| --- | --- |
| **FIX-1** (`SCEN02`, `SCEN03`) | Updated `src/urbanpulse/assistant/generator.py` to read `absolute_difference`, `percentage_difference`, and `unit` from M9 `ScenarioResult` (eliminating `delta None`). |
| **FIX-2** (`PRED02`, `MULTI03`) | Updated `src/urbanpulse/assistant/generator.py` and `tools.py` to read `requested_horizon_hours`, `selected_model`, and `unit` (`passengers/hour`) from M7 `TransitForecastResponse` (eliminating `?h horizon`). |
| **FIX-3** (`NUM04`) | Updated `src/urbanpulse/assistant/generator.py` to read `total_length_km` and `sample_size` from M6 `AccidentRoadNetworkResponse` (restoring `4125.424 km across 33881 segments`). |
| **FIX-4** (`NUM02`) | Added explicit `(UTC date filter)` labeling to `time_series_summary` prose and aligned `NUM02` benchmark expectations to the exact UTC 2024 window (`8,778` rows, mean `26.2046°C`; 6 IST-2024 hours fall on `2023-12-31 UTC`). |

---

## 2. Files Created / Modified

| Path | Change |
| --- | --- |
| `backend/app/core/settings.py` | Extended `AppSettings` with `URBANPULSE_LLM_*` (`SecretStr` API key, default `deterministic`) and `URBANPULSE_ASSISTANT_*` timeout/concurrency limits |
| `backend/app/schemas/assistant.py` | Strict Pydantic v2 API request/response contracts (`extra="forbid"`, history turn & character caps, `ToolTraceEntry`, status/capabilities schemas) |
| `backend/app/services/assistant_service.py` | Singleton engine factory, `threading.BoundedSemaphore` concurrency limit (`429`), `ThreadPoolExecutor` request timeout (`504`), graceful retrieval degradation, structured secret-safe logging (`log_event`) |
| `backend/app/api/assistant.py` | FastAPI router `/api/v1/assistant` (`4` endpoints) reusing existing `{"detail", "error_code", "details"}` error shape |
| `backend/app/main.py` | Registered `assistant_router` alongside the `12` existing routers (`13` total routers, `96` versioned `/api/v1/*` routes) |
| `docs/API_REFERENCE.md` | Documented `/api/v1/assistant/*` endpoints |
| `tests/integration/test_m10_9_assistant_api.py` | `5` comprehensive API integration tests covering success, fixes, invalid input, missing context, unsupported/adversarial refusals, DB/provider/retrieval failures, concurrency, `429` busy, and `504` timeout |
| `src/urbanpulse/assistant/generator.py` & `tools.py` | Applied `FIX-1`–`FIX-4` |
| `tests/fixtures/m10_8_assistant_benchmark.json` & `tests/test_m10_7_grounded_generation.py` | Updated `NUM02` UTC ground truth & `passengers/hour` unit assertion |

---

## 3. Endpoints (`/api/v1/assistant`)

| Method | Path | Purpose | Error Codes |
| --- | --- | --- | --- |
| `GET` | `/api/v1/assistant/status` | Non-sensitive runtime status (provider, docs chunk count, tool count, limits; zero secrets/paths) | `429`, `503`, `504` |
| `GET` | `/api/v1/assistant/capabilities` | `14` read-only tool specs, capability tiers, refusal codes, `raw_sql_allowed=false` | `429`, `503`, `504` |
| `POST` | `/api/v1/assistant/query` | Grounded assistant turn with context, provenance, citations, conflicts, limitations, tool traces, and validation metadata | `422`, `429`, `503`, `504` |
| `POST` | `/api/v1/assistant/docs/search` | Metadata-filterable passage search over indexed documentation | `422`, `429`, `503`, `504` |

*(Normal refusals, clarifications, missing artifacts, and LLM fallbacks return HTTP `200` with explicit `status` values so clients render rich grounded cards instead of generic error states.)*

---

## 4. Verification Results

- **M10.8 Re-Evaluation After `FIX-1`–`FIX-4` (`scripts/run_m10_8_evaluation.py`):** **`overall_verdict = PASS`** (`12 / 12` acceptance thresholds passed, `0` failures, `numerical_answer_correctness = 1.0`, `latency_p95_ms = 346.45 ms`).
- `pytest tests/integration/test_m10_9_assistant_api.py -v`: **`5 / 5 passed`** (verified inside full regression run below).
- Complete backend regression suite (`pytest -q`): **`287 passed, 16 warnings in 139.52s (0:02:19)`** (zero M1–M9 regressions; warnings are pre-existing upstream Starlette/sklearn/pandas warnings).
- `ruff check src backend tests scripts/run_m10_3_knowledge_prep.py scripts/run_m10_4_retrieval_eval.py scripts/run_m10_8_evaluation.py`: **`All checks passed!`**
- `mypy src backend`: **`Success: no issues found in 153 source files`**
- `python -m pip check`: **`No broken requirements found.`**
- Path hygiene scan across all M10.9 files: **`CLEAN_NO_PERSONAL_PATHS`**
