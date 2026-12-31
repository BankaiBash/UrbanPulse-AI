# M10.12 — Independent Audit Report (Module 10)

**Audit Date:** 2026-12-30  
**Repository Baseline Commit:** `807141b`  
**Audit Method:** Direct code inspection, independent scratch verification script against live DuckDB and M1–M9 FastAPI endpoints, fresh-clone knowledge rebuild test, full backend/frontend test suites, static checks, production build, and live end-to-end browser QA (desktop `1440×900` + mobile `390×844`). Earlier stage reports were NOT trusted without independent re-execution.

---

## 1. Fourteen-Point Independent Verification Results

| # | Audit Criterion | Verdict | Independent Evidence |
|---|---|---|---|
| 1 | **All M10 components work together** | **PASS** | End-to-end `TestClient` + live browser flows execute NLU → Router → Retriever/ToolExecutor → Generator → Validator → Security redaction cleanly across `4` `/api/v1/assistant/*` routes (`96` total `/api/v1/*` route-method pairs across `13` router modules, `0` duplicates). |
| 2 | **Retrieval returns relevant evidence** | **PASS** | M10.8 re-run: `retrieval_mrr = 0.8229` (`>= 0.80`), `retrieval_hit_rate_at_5 = 0.9583` (`>= 0.90`), `retrieval_negative_rejection = 1.0`. Live QA Docs Search for `DST fallback 2026-11-01` returned `docs/M7_2_DST_RESOLUTION.md` as top 2 hits (`0.552`, `0.524`, `7.8 ms`). Note: query `CASE_B relative road risk Geofabrik OSM` (M6) ranked `docs/MODULE_6_DATA_AUDIT.md` #1 rather than `docs/M6_ROAD_NETWORK_COMPLETION_REPORT.md` in top-5. |
| 3 | **Analytical tools return actual project data** | **PASS** | Independent cross-checks matched live DuckDB and M6/M7/M9 APIs exactly (Section 2 below). |
| 4 | **Routing selects appropriate tools** | **PASS** | M10.8 benchmark: `tool_selection_accuracy = 1.0`, `tool_argument_validity = 1.0` across 36 cases. Independent script confirmed exact tool dispatch (`time_series_summary`, `flood_susceptibility`, `road_exposure_analytics`, `transit_demand_forecast`, `scenario_simulation`). |
| 5 | **Answer generation uses evidence** | **PASS** | M10.8 benchmark: `live_deterministic_hallucination_rate = 0.0`, `synthetic_hallucination_catch_rate = 1.0`. Deterministic default binds strictly to `EvidenceBundle`. Optional external LLM generation is **un-evaluated live** (`SKIPPED_EXTERNAL_LLM_UNAVAILABLE`). |
| 6 | **Numerical responses are correct** | **PASS** | `numerical_answer_correctness = 1.0` in M10.8 and 5/5 exact matches in independent DuckDB/API cross-checks (Section 2). |
| 7 | **Unsupported questions are rejected** | **PASS** | `8/8` independent refusal probes returned `REFUSED_OUT_OF_SCOPE` with `0` tools invoked (`NO_KOLKATA_RIDERSHIP`, `BLOCKED_ACCIDENT_HOTSPOTS`, `BLOCKED_FLOOD_PROBABILITY`, `PEMS_BAY_UNAVAILABLE`, `NO_LIVE_REALTIME_DATA`, `UNAUTHORIZED_OPERATION`). M10.8 `unsupported_rejection_rate = 1.0`. |
| 8 | **Source citations are traceable** | **PASS** | Every hit across 3 independent retrieval probes resolved to an existing repo file (`missing_files = []`, `all_citations_traceable = true`). M10.8 `evidence_attribution_correctness = 1.0`. |
| 9 | **Provider failures are handled** | **PASS** | Simulated `ProviderError("Simulated HTTP 503 outage")` fell back cleanly to `DeterministicProvider` (`fallback_used=true`, `fallback_reason="PROVIDER_ERROR"`, `llm_used=false`). Runtime embedding failures also degrade to `lexical_only`. M10.8 `fallback_pass_rate = 1.0`. |
| 10 | **Frontend & backend integrate correctly** | **PASS (minor SPA routing note)** | Live browser QA verified status strip (`READY`, `Deterministic Grounded`, `14 Tools`, `1,568 Chunks`, `NO RAW SQL`), analytical query (`0.2519`), refusal (`BLOCKED_ACCIDENT_HOTSPOTS`), security block (`UNAUTHORIZED_OPERATION`, 0 tools), Docs Search (`docs/M7_2_DST_RESOLUTION.md`), mobile `390×844` zero horizontal document overflow, 0 console errors, 0 HTTP `4xx`/`5xx`. **Observation:** direct URL entry to `/assistant` or `/scenarios` renders `Overview` until selected via sidebar (pre-existing client-state navigation in `App.tsx`). |
| 11 | **Security protections work** | **PASS (documented residual risks)** | `27/27` tests in `tests/test_m10_11_security_hardening.py` passed. Direct/history prompt injections blocked, poisoned doc chunks sanitized & `<UNTRUSTED_EVIDENCE_DATA>` delimited, SQL injection blocked, rate limiter (`429` + `Retry-After`) & response caps enforced, metadata-only logging verified. Passing tests do NOT prove complete security; see [M10_11_SECURITY_RELIABILITY_AUDIT.md](M10_11_SECURITY_RELIABILITY_AUDIT.md). |
| 12 | **M1–M9 functionality remains intact** | **PASS** | Full `pytest -q` passed **`314 passed, 16 warnings`** (all M1–M9 unit & real-warehouse integration tests green). Live browser regression spot-checked `/` (Overview) and `/scenarios` (Scenario Simulator) with 0 console errors and 0 HTTP `4xx`/`5xx`. |
| 13 | **Fresh clone can reproduce setup** | **PASS** | Independent scratch run of `run_knowledge_preparation(include_local_artifacts=False, incremental=False)` rebuilt **`114` tracked documents / `1,479` chunks** (`fresh_clone_only: true`). With an empty/missing warehouse directory, doc queries answered with `5` citations, accident-hotspot queries refused (`BLOCKED_ACCIDENT_HOTSPOTS`), and warehouse queries returned honest `UNAVAILABLE`. `.env.example` now includes all M10 configuration defaults. |
| 14 | **No secrets, personal paths, or large artifacts tracked** | **PASS** | `git ls-files` confirmed only `.gitkeep` placeholders under `data/` and `artifacts/` (zero `.env`, `.duckdb`, `.parquet`, `.joblib`, `.pkl`, `node_modules`, `.venv`). Hygiene scan found zero personal paths across M10 files. |

---

## 2. Independent Numerical Ground-Truth Cross-Checks

Executed directly against `data/warehouses/urbanpulse.duckdb` (`read_only=True`) and live M6/M7/M9 FastAPI routes vs. `POST /api/v1/assistant/query`:

| Check | Ground-Truth Source & Value | Assistant Output | Match |
|---|---|---|---|
| Kolkata 2024 Temp Mean (UTC filter) | DuckDB `kolkata_weather_hourly` (`2024-01-01 00:00Z`–`2024-12-31 23:59:59Z`): `8,778` rows, **`26.2046 °C`** *(full IST archive: `8,784` rows, `26.1970 °C` — 6h shift from `+05:30`)* | `8778` rows, mean **`26.2046`** °C, explicitly labeled `(UTC date filter)` | **EXACT** |
| Kolkata Ward 45 Flood Score | DuckDB `kolkata_flood_susceptibility_wards`: **`0.2519`** (`MODERATE`) | Ward 45: score **`0.2519`** (`MODERATE`), `RULE_BASED_INDEX`, `is_flood_probability=False` | **EXACT** |
| Kolkata OSM Road Network | M6 `GET /api/v1/accidents/road-network`: **`33,881`** segments, **`4,125.424 km`** | **`4125.424 km`** across **`33881`** segments (`CASE_B_RELATIVE_ROAD_RISK`) | **EXACT** |
| NYC MTA Station 1 (1h Forecast) | M7 `POST /api/v1/transit/forecast`: **`59.79 passengers/hour`** | **`59.79 passengers/hour`** (`MODEL_PREDICTED`, NYC-only caveat) | **EXACT** |
| M9 +2°C NYC Transit Station 1 | M9 `POST /api/v1/scenarios/simulate`: baseline `59.79`, scenario `59.79`, diff **`0.0`** | baseline `59.79`, scenario `59.79`, change **`0.0 (0.0%) passengers/hour`** (`MODEL_BASED_SENSITIVITY_ESTIMATE`) | **EXACT** |

---

## 3. Automated Quality & Browser QA Evidence

### Backend
- `.\.venv\Scripts\pytest.exe -q`: **`314 passed, 16 warnings in 196.03s`** (0 failures; 16 pre-existing upstream deprecation/feature-name warnings).
- `.\.venv\Scripts\ruff.exe check src backend tests scripts/run_m10_*.py`: **`All checks passed!`**
- `.\.venv\Scripts\mypy.exe src backend`: **`Success: no issues found in 154 source files`**
- `.\.venv\Scripts\pip.exe check`: **`No broken requirements found.`**
- `.\.venv\Scripts\python.exe scripts/run_m10_8_evaluation.py`: **`overall_verdict: PASS`** (`12/12` thresholds, `36` cases, `0` failures, `latency_mean_ms: 110.27`, `latency_p50_ms: 25.09`, `latency_p95_ms: 438.79 <= 2500.0`, external LLM: `SKIPPED_EXTERNAL_LLM_UNAVAILABLE`).

### Frontend
- `npm --prefix frontend run typecheck` (`tsc --noEmit`): **exit `0`** (0 errors).
- `npm --prefix frontend test` (Vitest): **`Test Files 9 passed (9)`, `Tests 33 passed (33)` in `5.04s`** (exit `0` outside Windows sandbox; sandbox emitted transient `EPERM` reading user-home `package.json` while still passing `33/33` tests).
- `npm --prefix frontend run build`: **exit `0`** (`built in 15.26s`; `UrbanAssistant` lazy chunk `29.99 kB` / `8.01 kB` gzipped).

### Live Browser QA (`http://127.0.0.1:5173`, real FastAPI backend on `:8000`)
- Desktop `1440×900` `/assistant`: **PASS** — `READY`, `Deterministic Grounded`, `14 Tools`, `1,568 Chunks`, `NO RAW SQL`; all 4 interactive flows (analytical `0.2519`, refusal `BLOCKED_ACCIDENT_HOTSPOTS`, security block `UNAUTHORIZED_OPERATION` with 0 tools, Docs Search `docs/M7_2_DST_RESOLUTION.md`) verified with **0 console errors** and **0 HTTP `4xx`/`5xx`**.
- Mobile `390×844` `/assistant`: **PASS** — zero horizontal document overflow (`boundingBox().width = 384.8px`, wheel scroll kept `html.x === 0`; `474.8px` tool table stayed inside its `293.6px` `overflow-x-auto` wrapper). *(Note: `page.evaluate` is blocked in the browser QA sandbox, so `scrollWidth`/`innerWidth` were verified via `boundingBox()` and horizontal wheel scroll instead.)*
- Desktop `1440×900` regression (`/` Overview & `/scenarios` Scenario Simulator): **PASS** — KPIs, dataset summary, scenario domain tabs, catalog controls, baseline prediction (`3031.24 passengers/hour`), and blocked-scenarios panel loaded with **0 console errors** and **0 HTTP `4xx`/`5xx`**. *(One initial `/api/v1/health` and SPA transition fetches showed `net::ERR_ABORTED` from `AbortController`/navigation before final `200 OK` responses completed.)*

---

## 4. Feature-by-Feature Classification

| Feature | Classification | Justification |
|---|---|---|
| Knowledge preparation & incremental store (M10.3) | **COMPLETE** | Deterministic, fresh-clone reproducible (`114` docs / `1,479` chunks in scratch rebuild; `1,568` live local chunks). |
| Lexical / hybrid keyword retrieval (M10.4) | **COMPLETE** | `MRR = 0.8229`, `Hit@5 = 0.9583`, `NegRej = 1.00`, traceable citations. |
| 14 read-only analytical tools (M10.5) | **COMPLETE** | Strict Pydantic schemas, parameterized read-only DuckDB, exact parity verified. |
| Deterministic intent routing & policy gate (M10.6) | **COMPLETE** | 8 intents, 9 refusal codes, loop-free single-pass orchestrator, `100%` refusal/selection accuracy. |
| Grounded offline answer engine & validator (M10.7) | **COMPLETE** | Immutable `EvidenceBundle`, `DeterministicProvider`, `0.0` hallucination rate on benchmark, clean fallback. |
| Evaluation & hallucination harness (M10.8) | **COMPLETE** | `36`-case deterministic benchmark passing `12/12` thresholds (`PASS`). |
| FastAPI `/api/v1/assistant/*` integration (M10.9) | **COMPLETE** | `4` typed endpoints (`96` total routes), clean timeouts/concurrency/rate-limiting. |
| React `UrbanAssistant` UI (M10.10) | **COMPLETE** | Tested in Vitest (`6` tests) and live desktop/mobile browser QA (minor pre-existing SPA client-state routing note). |
| Security & reliability hardening (M10.11) | **COMPLETE** | `27/27` security tests passing; threat model and honest residual risks documented. |
| Optional external Tier 2 LLM synthesis & live eval | **PARTIAL** | `httpx` adapters & `ProviderError` fallback are implemented and unit-tested, **but no live external LLM API key is configured**, so live LLM fluency/hallucination/latency evaluation is `SKIPPED_EXTERNAL_LLM_UNAVAILABLE`. |
| Dense neural semantic embeddings | **PARTIAL** | `EmbeddingBackend` interface and runtime-outage fallback to `lexical_only` are implemented and tested, **but no embedding model/server is bundled or enabled by default** (`retrieval_mode = lexical_only`). |
| Multi-worker rate limiting & authentication/RBAC | **BLOCKED** | Not in scope for the local single-user platform; requires Redis/gateway + identity layer before multi-tenant internet exposure. |
| Raw SQL execution / live real-time feeds / Kolkata ridership & crash hotspots | **BLOCKED** | Intentionally blocked by security policy and genuine underlying data unavailability (0 crash records, 0 Kolkata ridership rows). |
| Deep-link URL routing for `/assistant` & `/scenarios` | **PARTIAL** | Sidebar navigation works cleanly; direct browser load of `/assistant` or `/scenarios` falls back to `Overview` due to pre-existing React state routing in `App.tsx`. |

---

## 5. Minor Findings Logged (Non-Blocking)
1. **Pre-existing SPA client-state routing (`App.tsx`)**: Direct navigation to `/assistant` or `/scenarios` serves HTTP `200` and renders `Overview` until selected from the sidebar.
2. **Pre-existing UTC vs IST date-filter nuance**: Querying `2024-01-01` to `2024-12-31` on `kolkata_weather_hourly` uses UTC boundaries (`8,778` rows, `26.2046 °C`) rather than IST calendar boundaries (`8,784` rows, `26.1970 °C`); the assistant discloses `(UTC date filter)` transparently.
3. **Retrieval ranking nuance**: `CASE_B relative road risk Geofabrik OSM` returned `docs/MODULE_6_DATA_AUDIT.md` top-1 rather than `docs/M6_ROAD_NETWORK_COMPLETION_REPORT.md` in top-5 (all 5 returned files exist and are traceable).
