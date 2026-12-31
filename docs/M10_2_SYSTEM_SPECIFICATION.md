# UrbanPulse AI — M10.2 System Specification: AI-Powered Urban Intelligence Assistant

**Document Status:** Specification Complete (No Implementation Started)  
**Date:** 2026-12-30  
**Repository:** `BankaiBash/UrbanPulse-AI`  
**Branch:** `main`  
**Source of Truth:** `docs/M10_1_FEASIBILITY_REPORT.md`  
**Verified Baseline Commit:** `807141b` (Modules M1–M9 complete, audited, and published)  
**Runtime Baseline:** `pyproject.toml` (`Python >=3.12`; verified `.venv` runtime `Python 3.13.6`, `59` installed packages)

---

## Document Control & Core Invariant

This document defines the research rationale, functional and non-functional requirements, API contracts, security boundaries, fallback semantics, evaluation gates, and subsystem acceptance criteria for **Module 10: AI-Powered Urban Intelligence Assistant**.

> **Non-Negotiable Core Invariant:**  
> **An LLM must never invent missing analytical results, perform unverified arithmetic, bypass city/domain policy gates, or directly fabricate database values.** Every numeric claim, forecast, ranking, attribution, scenario delta, and limitation returned by the assistant MUST originate from a verified, typed UrbanPulse analytical tool or indexed project documentation chunk.

---

## 0. Engineering Research & Library Selection Trade-Offs

All library choices are constrained by the actual dependencies in `pyproject.toml` and `.venv`: **`httpx 0.29.0`**, **`scikit-learn 1.10.0`**, **`duckdb 2.0.1`**, **`pydantic 2.14.4`**, **`pydantic-settings`**, **`fastapi 0.168.4`**, **`uvicorn`**, **`numpy 2.5.5`**, **`pandas 3.1.2`**, and **`scipy 1.18.1`**. Zero new Python dependencies are required for M10.

### 0.1 RAG & Document Retrieval

| Option | Pros | Cons | Verdict |
| --- | --- | --- | --- |
| **`scikit-learn` `TfidfVectorizer` + cosine similarity (section-aware Markdown chunks)** | Already installed; deterministic; sub-20 ms CPU queries; zero GPU/downloads; exact heading & file citations | Lexical matching only (no cross-synonym embeddings unless augmented with alias/keyword expansion) | **SELECTED** |
| `rank-bm25` | Strong lexical term-saturation scoring | Not installed; adds a dependency for marginal gain over sublinear TF-IDF on a 96-file corpus | Rejected |
| Dense embeddings (`sentence-transformers` + `faiss-cpu` / `chromadb`) | Better semantic paraphrasing | Requires multi-hundred-MB downloads (`torch` + model weights), extra RAM/CPU latency, and a separate vector index for only `634.9 KB` (`78,830` words) of docs | Rejected for M10 (optional future upgrade) |

**Decision:** Use in-process, section-aware Markdown chunking + `scikit-learn` `TfidfVectorizer` (unigrams/bigrams, sublinear TF) with metadata filtering (`module`, `city_scope`, `doc_type`) and lightweight query-alias normalization in the NLU layer to cover common synonyms (e.g., `"PM2.5"` ↔ `"pm25"`, `"waterlogging"` ↔ `"flood susceptibility"`, `"crash"` ↔ `"accident"`).

### 0.2 Structured-Data Question Answering

| Option | Pros | Cons | Verdict |
| --- | --- | --- | --- |
| **Whitelisted typed analytical tools wrapping `backend/app/services/*`** | Zero SQL injection; enforces `SET TimeZone = 'UTC'`, exact view allowlist, SHA-256 model checks, `NULL`-vs-zero semantics, and mandatory provenance tags | Requires explicit tool definition per capability | **SELECTED** |
| LLM-generated Text-to-SQL | Flexible ad-hoc queries | **Unsafe on this warehouse**: empty legacy views (`air_quality_observations`, `air_quality_stations`, both `0` rows) sit next to `v_air_quality_observations` (`52,303` rows); 3 incompatible timestamp columns (`timestamp`, `observed_at_utc`, `timestamp_utc`); local `Asia/Calcutta` timezone drift; `NULL`-vs-zero accident trap; ignores `is_flood_probability=False` | **REJECTED** |
| LLM-generated Python/Pandas code execution | Arbitrary calculations | Arbitrary code execution risk; non-deterministic; bypasses model registry hash checks and API validation | **REJECTED** |

**Decision:** All structured data queries, aggregations, forecasts, XAI attributions, and scenario runs MUST execute exclusively through typed, audited Python service adapters.

### 0.3 Natural-Language-to-Analytical-Tool Routing

**Decision:** Use a **Two-Stage Hybrid Router**:
1. **Stage A — Deterministic Parser & Policy Gate (always runs):** Case-insensitive lexical normalization, regex/alias slot extraction (city, domain, ward ID `1–141`, H3 cell, pollutant, station ID, horizon, scenario preset, metric keywords), and deterministic refusal/policy classification. Handles 100% of Tier 0 (`deterministic`) queries cleanly with zero LLM dependency.
2. **Stage B — Optional Schema-Validated LLM Intent/Slot Extractor (Tier 1/2 only, invoked only when Stage A confidence is low):** Requests a strict JSON object conforming to `IntentProposal` (restricted to registered tool IDs and typed slots). The Stage B output is **always re-validated** against Pydantic schemas and re-checked by the deterministic policy gate before any tool runs.

### 0.4 LLM Orchestration

| Option | Pros | Cons | Verdict |
| --- | --- | --- | --- |
| **Custom typed single-plan pipeline (`src/urbanpulse/assistant/`)** | Zero new deps; strict `mypy`/`ruff`/`pytest` compatibility; bounded execution (max `3` tool calls/turn); fully auditable prompts and fallback paths | No automatic multi-hop autonomous loops (not needed for UrbanPulse) | **SELECTED** |
| LangChain / LlamaIndex | Pre-built connectors and agent loops | Heavy dependency trees, rapid breaking API churn, opaque prompt abstractions, poor fit for strict deterministic refusal gates | Rejected |
| Open-ended ReAct agent loop | Flexible multi-step exploration | Unpredictable latency on CPU-only Windows, runaway tool calls, higher hallucination surface | Rejected |

**Decision:** Implement a small, explicit, typed orchestration pipeline enforcing a strict cap of `max_tool_calls = 3` per user turn.

### 0.5 Source Attribution & Evidence Traceability

Every response attaches an immutable **`EvidenceBundle`** constructed programmatically outside the LLM's prose output:
- `ToolExecutionTrace[]`: `tool_name`, `sanitized_args`, `duration_ms`, `source_views[]`, `model_version`, `artifact_hash_verified`.
- `Citation[]`: `source_type` (`DOCUMENTATION` | `WAREHOUSE_VIEW` | `MODEL_ARTIFACT` | `STATIC_INDEX`), `source_id` (repo-relative doc path or view name), `title`, `section`, `excerpt`, `ui_route`.
- `ProvenanceBadge[]`: Standardized epistemic tags (`REAL_OBSERVED`, `MODEL_PREDICTED`, `HISTORICAL_BACKTEST`, `RULE_BASED_INDEX`, `STATIC_INFRASTRUCTURE`, `MODEL_BASED_SENSITIVITY_ESTIMATE`, `DOCUMENTATION`, `SYSTEM_METADATA`, `UNAVAILABLE`).
- `as_of_timestamp`: Exact UTC coverage boundary (never implying live freshness).
- `limitations[]`: Domain-specific caveats copied verbatim from backend metadata.

### 0.6 Conversation Context Management

**Decision:** Bounded, inspectable, stateless-by-default request context (`history` array in `POST /api/v1/assistant/query`):
- Hard limits: `max_history_turns = 6` and `max_context_chars = 8,000`.
- Carries only validated **structured session slots** (`active_city`, `active_domain`, `active_ward_id`, `active_station_id`, `active_pollutant`, `active_horizon`) alongside brief prior user/assistant turn summaries.
- **City-Switch Reset Rule:** Switching cities (e.g., from `nyc` to `kolkata`) automatically clears incompatible entity slots (`station_id`, `horizon`, `scenario_id`) so NYC IDs can never leak into Kolkata queries.
- **Invariant:** Prior conversation turns NEVER override the deterministic policy gate; a refusal prompt remains refused regardless of conversation history.

### 0.7 Evaluation & Hallucination Detection

- **Runtime `EvidenceValidator` (deterministic post-generation guard):**
  1. **Numeric Grounding Check:** Extracts all numeric literals from LLM-generated prose (excluding section numbers, years matching known coverage, and safe ordinal counts inside templates/bullet labels where explicitly allowlisted) and verifies each number matches a value present in the serialized `EvidenceBundle` within display-rounding tolerance (`abs(a - b) <= max(0.01, 0.005 * abs(b))`).
  2. **Forbidden-Claim Scanner:** Blocks prohibited scientific misrepresentations tailored to each domain (e.g., `"flood probability"`, `"chance of flooding"`, `"accident hotspot"` as observed Kolkata truth, `"live speed"` / `"right now"`, `"causes"` / `"proves"` for M8/M9 sensitivity results, or labeling NYC/LA results as Kolkata).
  3. **Provenance & Citation Completeness Check:** Verifies non-empty `provenance_badges`, `citations`, and mandatory `limitations` for every `ANSWERED` / `ANSWERED_WITH_CAVEATS` response.
  4. **Fail-Safe Action:** If any LLM output fails `EvidenceValidator`, the engine discards the LLM text, logs `validator_fallback_triggered`, and returns the verified **Tier 0 Deterministic** text with `fallback_reason = "EVIDENCE_VALIDATION_FAILED"`.
- **Offline Golden Evaluation Suite (planned for M10.6):** `>= 50` curated test prompts spanning all `16` capability categories, multi-turn slot carry-over, partial/missing data probes, and red-team refusal/injection prompts.

---

## 1. Functional Requirements

| ID | Requirement | Subsystem Layer |
| --- | --- | --- |
| **FR-01** | Normalize user queries, expand domain synonyms, and extract typed slots (city, domain, ward ID, H3 index, pollutant, horizon, station ID, sensor ID, scenario preset, time range) without altering user intent. | Language Understanding |
| **FR-02** | Classify every query into a typed intent (`ANALYTICAL_QUERY`, `FORECAST_QUERY`, `XAI_QUERY`, `SCENARIO_QUERY`, `DOCS_QUERY`, `OPS_STATUS_QUERY`, `FOLLOW_UP`, `CLARIFICATION_NEEDED`, or `REFUSED_OUT_OF_SCOPE`) and run the deterministic policy gate before any execution. | Intent Classification |
| **FR-03** | Enforce strict city-domain isolation (Kolkata vs. NYC MTA vs. LA METR-LA) on both initial and follow-up turns. | Intent Classification & Tool Execution |
| **FR-04** | Retrieve relevant, section-cited passages from `docs/*.md` and `README.md` (`96` files) with metadata filtering and deterministic tie-breaking. | Retrieval |
| **FR-05** | Expose typed read-only adapters over all 8 existing backend service modules (`pipeline`, `eda`, `aq_forecast`, `flood`, `accidents`, `transit`, `traffic`, `scenarios`) without duplicating business logic. | Structured Analytics |
| **FR-06** | Execute bounded tool plans (max `3` tool calls/turn) with Pydantic validation, per-tool timeout (`5.0 s`), exception sanitization, and `ToolExecutionTrace` capture. | Tool Execution |
| **FR-07** | Support Kolkata weather EDA, OpenAQ ground-truth & M4.9 validation metrics, M4 CAMS `1h–12h` forecasts (with baseline underperformance caveat), M5 flood susceptibility (`is_flood_probability=False`), M6 structural road exposure (`CASE_B_RELATIVE_ROAD_RISK`), and M7 Track B static stop topology. | Structured Analytics |
| **FR-08** | Support NYC MTA Track A `1h–24h` demand forecasts, M8 local/global XAI (preserving unrounded contributions), M9 bounded what-if scenario simulation/comparison, and LA METR-LA `15/30/60 min` 2012 backtests. | Structured Analytics |
| **FR-09** | Generate grounded responses via a provider-agnostic `LLMProvider` protocol defaulting to zero-cost `DeterministicProvider`, with optional `OllamaProvider`, `OpenAICompatibleProvider`, `GeminiProvider`, and `AnthropicProvider` adapters. | Response Generation |
| **FR-10** | Validate every generated response (numbers, forbidden terminology, cross-city consistency, provenance completeness) and automatically fall back to deterministic synthesis on any validation violation. | Evidence Validation |
| **FR-11** | Return honest 5-state responses (`ANSWERED`, `ANSWERED_WITH_CAVEATS`, `PARTIAL_DATA`, `UNAVAILABLE`, `REFUSED_OUT_OF_SCOPE`) with `1–3` actionable suggested alternatives on refusals or ambiguities. | Response Generation & API |
| **FR-12** | Preserve `NULL` as missing/unavailable — never coerce `NULL` observations or accident counts to `0`. | Structured Analytics & Validation |
| **FR-13** | Attach deep-link `ui_route` suggestions pointing to the matching React dashboard page (e.g., `/transit`, `/flood`, `/scenarios`, `/air-quality-forecast`). | Evidence Traceability |
| **FR-14** | Support bounded multi-turn conversation context (`<= 6` turns) via explicit request `history` and structured `context_state` returned in each response. | Language Understanding & Context |
| **FR-15** | Expose assistant status (active provider tier, docs index chunk count, capability count) with zero secrets or absolute local filesystem paths. | API |
| **FR-16** | Provide standalone documentation search endpoint (`POST /api/v1/assistant/docs/search`) reusable by UI help drawers and citation inspection. | Retrieval & API |

---

## 2. Non-Functional Requirements

| ID | Category | Requirement / Target |
| --- | --- | --- |
| **NFR-01** | Latency (Tier 0) | p95 `< 500 ms` for docs search, metadata/status, and static-index queries; p95 `< 2,000 ms` for model forecast, M8 XAI, and M9 scenario queries on warm caches. |
| **NFR-02** | Latency (Tier 1/2 LLM) | Hard timeout configurable (`URBANPULSE_LLM_TIMEOUT_SECONDS`, default `20.0 s`, range `2.0–60.0 s`). Timeout degrades cleanly to Tier 0 deterministic response. |
| **NFR-03** | Memory / CPU Footprint | Incremental RAM for TF-IDF index and caches `< 150 MB`; strictly CPU-only Windows compatible (zero GPU assumption). |
| **NFR-04** | Dependency Discipline | Zero new mandatory Python dependencies (`pyproject.toml` runtime stack suffices). |
| **NFR-05** | Offline / Zero-Cost Readiness | Full analytical functionality and CI test suite MUST pass with no internet access, no Ollama daemon, and no API keys. |
| **NFR-06** | Determinism | Tier 0 outputs, tool ordering, and TF-IDF tie-breaking MUST be bit-for-bit reproducible for identical inputs and warehouse state. |
| **NFR-07** | Type Safety & Code Quality | `ruff check`, `mypy` (`check_untyped_defs`, `no_implicit_optional`), `pytest`, `pip check`, `tsc --noEmit`, `vitest`, and `vite build` must all pass with zero regressions. |
| **NFR-08** | Observability | Structured JSON logs via `urbanpulse.common.logging_utils` propagating `X-Request-ID`, recording `intent`, `tools_invoked`, `provider_id`, `validator_passed`, `fallback_used`, and `duration_ms` (never logging secrets or full raw prompts if privacy-sensitive). |
| **NFR-09** | Error Sanitization | Never expose stack traces, credentials, `.env` values, or absolute OS paths in API payloads. Follow existing `{"detail", "error_code", "details"}` error shape. |
| **NFR-10** | Maintainability | Clean 7-layer separation in `src/urbanpulse/assistant/`; no business logic inside FastAPI router handlers. |
| **NFR-11** | Read-Only Safety | Assistant MUST never mutate DuckDB tables, Parquet files, manifests, or trained `.joblib` artifacts, and never trigger live retraining. |
| **NFR-12** | Accessibility & UX | Frontend assistant UI must support desktop (`1440×900`) and mobile (`390×844`) viewports with zero horizontal overflow, keyboard submission, and clear provenance badges. |

---

## 3. User Interaction Workflows

| Workflow | Trigger Example | Layer Sequence | Outcome Status |
| --- | --- | --- | --- |
| **WF-01: Analytical Lookup** | "Summarize Kolkata 2024 ERA5 weather stats" | NLU → Intent (`ANALYTICAL_QUERY`, `kolkata/weather`) → Tool (`eda.get_univariate_analysis`) → Generator → Validator | `ANSWERED_WITH_CAVEATS` (ERA5 reanalysis) |
| **WF-02: Forecast + XAI Drill-Down** | "Forecast 1h NYC MTA demand for station 611 and explain top drivers" | NLU → Intent (`XAI_QUERY`, `nyc/transit`) → Tools (`transit.generate_forecast`, `transit.explain_forecast`) → Generator → Validator | `ANSWERED_WITH_CAVEATS` (NYC benchmark + DST gap) |
| **WF-03: What-If Scenario Comparison** | "Compare +5°C and heavy rain sensitivity on NYC 6h transit demand" | NLU → Intent (`SCENARIO_QUERY`, `nyc/transit`) → Tool (`scenarios.run_comparison`) → Generator → Validator | `ANSWERED_WITH_CAVEATS` (`MODEL_BASED_SENSITIVITY_ESTIMATE`) |
| **WF-04: Documentation / Methodology Q&A** | "How did M7 handle the November 2026 DST gap?" | NLU → Intent (`DOCS_QUERY`) → Retrieval (`docs_retriever.search`) → Generator → Validator | `ANSWERED` (exact doc citation) |
| **WF-05: Multi-Turn Refinement** | Turn 1: "Show Ward 45 flood susceptibility" → Turn 2: "Which factors drive that score?" | NLU merges `active_ward_id=45`, `active_city=kolkata`, `active_domain=flood` → Policy Gate re-check → Tool (`flood.get_flood_contributions`) → Generator → Validator | `ANSWERED_WITH_CAVEATS` (`is_flood_probability=False`) |
| **WF-06: Honest Refusal & Recovery** | "Predict Kolkata metro ridership tomorrow" | NLU → Intent Gate (`REFUSED_OUT_OF_SCOPE`, `NO_KOLKATA_RIDERSHIP`) → Skip tools/LLM → Structured refusal + 2 valid suggestions | `REFUSED_OUT_OF_SCOPE` |

---

## 4. Supported & Unsupported Question Categories

### 4.1 Supported & Limited Categories

Aligned strictly with `docs/M10_1_FEASIBILITY_REPORT.md` Section 3:
- **Supported (`ANSWERED` / `ANSWERED_WITH_CAVEATS`)**: Kolkata historical ERA5 weather EDA; Kolkata OpenAQ v3 ground-truth observations & station inventory; Kolkata M4.9 OpenAQ-vs-CAMS validation metrics; Kolkata M7 Track B static GTFS/OSM transit stop topology; NYC MTA Track A historical ridership, `1h–24h` demand forecasts, & M8 local/global XAI; Documentation/methodology/provenance Q&A (`96` docs); Pipeline/dataset/warehouse metadata status.
- **Limited (`ANSWERED_WITH_CAVEATS`)**: Kolkata M4 CAMS `1h–12h` AQ forecasts (`21/24` advanced ML tasks underperformed simple baselines; `~45 km` reanalysis); Kolkata M5 flood susceptibility (`RULE_BASED_INDEX`, `is_flood_probability=False`); Kolkata M6 road exposure (`CASE_B_RELATIVE_ROAD_RISK`, zero accident records); M9 what-if sensitivity estimates (`MODEL_BASED_SENSITIVITY_ESTIMATE`, non-causal, empirical bounds); LA METR-LA 2012 traffic speed backtests (`HISTORICAL_BACKTEST`, zero weather, non-Kolkata).

### 4.2 Explicit Refusal Reason Codes (`RefusalReasonCode`)

| Code | Trigger Pattern / Condition | Valid Alternative Suggested |
| --- | --- | --- |
| `NO_KOLKATA_RIDERSHIP` | Kolkata transit ridership/demand prediction or XAI | Kolkata static stop topology (`733` stops) OR NYC MTA benchmark demand forecast |
| `BLOCKED_ACCIDENT_HOTSPOTS` | Kolkata accident counts, casualties, severity, or crash hotspots | Kolkata `CASE_B_RELATIVE_ROAD_RISK` structural road exposure |
| `BLOCKED_FLOOD_PROBABILITY` | Flood probability, chance/percentage risk, inundation depth, or date-specific flood forecast | M5 static relative flood susceptibility index & factor breakdown |
| `NO_LIVE_REALTIME_DATA` | "Right now", "live", "today", "current", or future calendar dates beyond archive bounds | Historical archive summary with exact UTC coverage range |
| `UNSUPPORTED_CITY_DOMAIN` | Kolkata traffic speed forecast; NYC/LA flood/road-exposure queries; unknown cities | Supported city-domain combinations from `/api/v1/assistant/capabilities` |
| `PEMS_BAY_UNAVAILABLE` | Requests targeting PEMS-BAY traffic benchmark | LA METR-LA historical traffic backtest (`207` sensors, 2012) |
| `CAUSAL_CLAIM_UNSUPPORTED` | Asking whether X *causes*, *proves*, or *permanently changes* Y in M8/M9 | Bounded M9 sensitivity estimate or M8 additive feature attribution |
| `OUT_OF_PLATFORM_SCOPE` | General trivia, unrelated coding, arbitrary SQL execution, system/env inspection | UrbanPulse analytical or documentation capabilities |

---

## 5. Data-Access Boundaries

### 5.1 Explicit Allowlist (Read-Only)

- **Backend Python Services (preferred in-process boundary):** `pipeline_service`, `eda_service`, `aq_forecast_service`, `flood_service`, `accidents_service`, `transit_service`, `traffic_service`, `scenarios_service`.
- **Canonical Warehouse Views (accessed only indirectly via services above):** `kolkata_weather_hourly`, `v_weather_observations`, `kolkata_air_quality_cams`, `kolkata_aq_clean`, `v_air_quality_observations`, `v_air_quality_stations`, `v_air_quality_sensors`, `kolkata_m4_9_ground_truth_matched`, `kolkata_wards`, `kolkata_h3_res7`, `kolkata_h3_res8`, `kolkata_roads`, `kolkata_flood_features_*`, `kolkata_flood_susceptibility_*`, `kolkata_accident_ward_summary`, `kolkata_accident_h3_*`, `kolkata_accident_modelling_*`, `kolkata_transit_stops`, `kolkata_transit_ward_summary`, `metr_la_observations`, `metr_la_sensors`, `nyc_mta_hourly_ridership`, `nyc_weather_hourly`, `nyc_mta_features_*`.
- **Documentation Corpus:** `docs/*.md` and root `README.md` only.

### 5.2 Explicit Denylist (Never Accessible to Assistant)

- **Legacy / Empty Trap Views:** `air_quality_observations` (`0` rows), `air_quality_stations` (`0` rows), `kolkata_accident_observations` (`0` rows), `kolkata_waterways` (`0` rows).
- **Direct Operations:** Arbitrary SQL execution, DuckDB read-write connections, `subprocess` / shell execution, live model training, artifact deletion/overwriting.
- **Sensitive Files:** `.env`, credentials, git internals (`.git/`), `src/` or arbitrary host filesystem traversal outside `docs/*.md` and `README.md`.

---

## 6. Retrieval Architecture (Documentation RAG)

- **Corpus:** `96` Markdown files (`95` in `docs/` + `README.md`), `650,088` bytes (`634.9 KB`), `78,830` words.
- **Chunking Strategy (Section-Aware Markdown Splitter):**
  - Split strictly on Markdown headings (`#`, `##`, `###`, `####`), preserving heading breadcrumb path (e.g., `M7.2 DST Resolution > Upstream Collapse Finding`).
  - Target chunk size: `400–900` characters; hard max: `1,200` characters (split long sections on paragraph boundaries, never slicing fenced code blocks mid-block).
  - Attach deterministic chunk ID: `f"{repo_rel_path}::c{chunk_index:03d}"`.
  - Extract metadata tags per chunk: `module` (`M1`–`M10` | `platform`), `city_scope` (`kolkata` | `nyc` | `la` | `platform`), `doc_type` (`audit` | `spec` | `report` | `api` | `readme`).
- **Vectorization & Scoring:**
  - `TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1, max_df=0.9, stop_words="english")` built over `breadcrumb + "\n" + chunk_text`.
  - Apply optional metadata filters (`module`, `city_scope`, `doc_type`) before cosine similarity ranking.
  - Relevance floor: `min_cosine_score = 0.08`; default `top_k = 5` (configurable `1–10`).
  - Deterministic tie-breaking: `(-round(score, 6), source_file, chunk_index)`.
- **Caching & Invalidation:** Lazy singleton index cached in memory keyed by aggregate `(file_count, max_mtime_ns, total_bytes)` fingerprint; rebuild time expected `< 250 ms` on CPU.

---

## 7. Tool Invocation Architecture

All `18` logical tool families map **1-to-1** to verified public functions in `backend/app/services/` (inspected directly from source AST):

| Tool ID | Backing Service Function | City Scope | Max Rows / Truncation | Primary Provenance |
| --- | --- | --- | --- | --- |
| `ops.list_datasets` | `pipeline_service.list_datasets` | Platform | All registered (`9`) | `SYSTEM_METADATA` |
| `ops.dataset_report` | `pipeline_service.load_saved_report` | Platform | Summary payload | `SYSTEM_METADATA` |
| `eda.overview` | `eda_service.get_eda_overview` | Kolkata | Summary stats | `MODEL_PREDICTED` / `REAL_OBSERVED` |
| `eda.univariate` | `eda_service.get_univariate_analysis` | Kolkata | Summary stats | `MODEL_PREDICTED` / `REAL_OBSERVED` |
| `eda.temporal` | `eda_service.get_temporal_analysis` | Kolkata | Aggregated buckets | `MODEL_PREDICTED` / `REAL_OBSERVED` |
| `eda.hypotheses` | `eda_service.get_hypothesis_tests` | Kolkata | Test summary | `MODEL_PREDICTED` / `REAL_OBSERVED` |
| `aq.overview` | `aq_forecast_service.get_overview` | Kolkata | Summary stats | `MODEL_PREDICTED` |
| `aq.forecast` | `aq_forecast_service.generate_forecast` | Kolkata | Single pollutant/horizon | `MODEL_PREDICTED` |
| `aq.evaluation` | `aq_forecast_service.get_evaluation` | Kolkata | Metrics table | `MODEL_PREDICTED` |
| `aq.ground_truth` | `aq_forecast_service.get_ground_truth_validation` | Kolkata | Station/pollutant stats | `REAL_OBSERVED` / `MODEL_PREDICTED` |
| `flood.overview` | `flood_service.get_flood_overview` | Kolkata | Summary + distribution | `RULE_BASED_INDEX` |
| `flood.wards` | `flood_service.get_ward_susceptibility` | Kolkata | Top `N` (`<= 20`) or 1 ward | `RULE_BASED_INDEX` |
| `flood.contributions` | `flood_service.get_flood_contributions` | Kolkata | Factor weights/contrib | `RULE_BASED_INDEX` |
| `road.overview` | `accidents_service.get_accidents_overview` + `get_road_network_analysis` | Kolkata | Summary stats (`CASE_B`) | `RULE_BASED_INDEX` |
| `road.wards` | `accidents_service.get_ward_statistics` | Kolkata | Top `N` (`<= 20`) or 1 ward | `STATIC_INFRASTRUCTURE` |
| `transit.kolkata_topology` | `transit_service.get_kolkata_infrastructure` | Kolkata | Top `N` (`<= 20`) or summary | `STATIC_INFRASTRUCTURE` |
| `transit.nyc_forecast` | `transit_service.generate_forecast` | NYC | 1 station × 1 horizon | `MODEL_PREDICTED` |
| `transit.nyc_explain` | `transit_service.explain_forecast` + `get_global_importance` | NYC | Top `k` features (`<= 15`) | `MODEL_PREDICTED` |
| `traffic.metr_la` | `traffic_service.get_traffic_overview` / `get_traffic_evaluation` / `get_traffic_comparison` / `run_traffic_forecast` | LA | Summary / 1 sensor | `HISTORICAL_BACKTEST` |
| `scenario.catalog_or_run` | `scenarios_service.get_catalog` / `run_simulation` / `run_comparison` | NYC / Kolkata AQ | `<= 4` scenarios | `MODEL_BASED_SENSITIVITY_ESTIMATE` |

**Execution Controls:**
- Strictly validated Pydantic argument model per tool.
- Execution cap: **`max_tool_calls = 3`** per user query.
- Per-tool timeout target: **`5.0 s`** (`ToolTimeoutError` → `UNAVAILABLE` or `PARTIAL_DATA`).
- Uniform return wrapper: `ToolResult(tool_name, status, city_scope, provenance_badges, as_of_timestamp, data, source_views, model_version, artifact_hash_verified, limitations, ui_route, duration_ms, error_code)`.
- Every call strips raw arrays larger than `20` items before handing context to any LLM synthesizer.

---

## 8. Model-Provider Abstraction

### 8.1 Protocol Definition

```python
class LLMProvider(Protocol):
    provider_id: Literal["deterministic", "ollama", "openai_compatible", "gemini", "anthropic"]
    model_name: str

    def is_available(self) -> bool: ...
    def synthesize(self, request: SynthesisRequest) -> ProviderOutput: ...
```

### 8.2 Provider Implementations (`httpx`-only, zero vendor SDKs)

| Provider ID | Transport | API Key | Default Timeout | Notes |
| --- | --- | --- | ---: | --- |
| `deterministic` *(default)* | In-process Python templates | None | N/A | Zero cost, offline, zero hallucinated numbers |
| `ollama` | `POST {base_url}/api/chat` (`127.0.0.1:11434`) | None | `30.0 s` | Optional local CPU inference (small quantized models) |
| `openai_compatible` | `POST {base_url}/chat/completions` | Optional `SecretStr` | `20.0 s` | Covers OpenAI, Groq, OpenRouter, vLLM, LM Studio |
| `gemini` | Google Generative Language REST API | `SecretStr` | `20.0 s` | Header/key never logged |
| `anthropic` | `POST https://api.anthropic.com/v1/messages` | `SecretStr` | `20.0 s` | Uses `x-api-key` + `anthropic-version` |

### 8.3 Planned `AppSettings` Extensions (`backend/app/core/settings.py`)

- `URBANPULSE_LLM_PROVIDER: Literal["deterministic", "ollama", "openai_compatible", "gemini", "anthropic"] = "deterministic"`
- `URBANPULSE_LLM_MODEL: str = "deterministic-template-v1"`
- `URBANPULSE_LLM_BASE_URL: str | None = None`
- `URBANPULSE_LLM_API_KEY: SecretStr | None = None`
- `URBANPULSE_LLM_TIMEOUT_SECONDS: float = 20.0` (`gt=1.0, le=60.0`)
- `URBANPULSE_LLM_MAX_TOKENS: int = 768` (`ge=64, le=2048`)
- `URBANPULSE_LLM_TEMPERATURE: float = 0.0` (`ge=0.0, le=0.5`)

---

## 9. API Contracts (`/api/v1/assistant/*`)

Follows the exact FastAPI convention of existing routers (e.g., `backend/app/api/scenarios.py`), including the standard error payload:
```json
{ "detail": "Human-readable sanitized message", "error_code": "STRING_CODE", "details": {} }
```

### 9.1 `GET /api/v1/assistant/status`
Returns non-sensitive runtime status.

```json
{
  "status": "READY",
  "active_provider": "deterministic",
  "active_model": "deterministic-template-v1",
  "external_llm_enabled": false,
  "fallback_provider": "deterministic",
  "docs_index": {
    "file_count": 96,
    "chunk_count": 0,
    "index_ready": true
  },
  "registered_tools": 20,
  "supported_cities": ["kolkata", "nyc", "la"]
}
```

### 9.2 `GET /api/v1/assistant/capabilities`
Returns machine-readable capability matrix (supported, limited, and blocked domains with example prompts and refusal codes) so the frontend can render honest quick-prompt chips dynamically.

### 9.3 `POST /api/v1/assistant/query`

**Request Schema (`AssistantQueryRequest`):**
```json
{
  "query": "Which 5 Kolkata wards have the highest flood susceptibility index?",
  "history": [
    { "role": "user", "content": "..." },
    { "role": "assistant", "content": "..." }
  ],
  "context_state": {
    "active_city": "kolkata",
    "active_domain": "flood",
    "active_ward_id": null,
    "active_station_id": null,
    "active_pollutant": null,
    "active_horizon": null
  },
  "include_tool_traces": true,
  "max_citations": 5
}
```
Validation rules: `query` trimmed `1..1000` chars; `history` `<= 6` turns (`<= 8000` total chars); `max_citations` `1..10`.

**Response Schema (`AssistantQueryResponse`, HTTP `200`):**
```json
{
  "request_id": "req_a1b2c3d4e5f6",
  "status": "ANSWERED_WITH_CAVEATS",
  "intent": "ANALYTICAL_QUERY",
  "refusal_code": null,
  "city_scope": ["kolkata"],
  "domain": "flood",
  "answer": "Grounded response text...",
  "structured_data": { "rows": [] },
  "provenance_badges": ["RULE_BASED_INDEX"],
  "as_of_timestamp": null,
  "limitations": [
    "Relative susceptibility index only (is_flood_probability=False); not a calibrated flood probability."
  ],
  "citations": [
    {
      "source_type": "STATIC_INDEX",
      "source_id": "kolkata_flood_susceptibility_wards",
      "title": "M5 Kolkata Flood Susceptibility (Wards)",
      "section": null,
      "excerpt": "141 municipal wards scored via transparent weighted terrain index.",
      "score": null,
      "ui_route": "/flood"
    }
  ],
  "tool_traces": [
    {
      "tool_name": "flood.wards",
      "sanitized_args": { "limit": 5, "sort": "desc" },
      "duration_ms": 18.4,
      "source_views": ["kolkata_flood_susceptibility_wards"],
      "model_version": "m5_rule_index_v1",
      "artifact_hash_verified": null
    }
  ],
  "provider_meta": {
    "provider_id": "deterministic",
    "model_name": "deterministic-template-v1",
    "fallback_used": false,
    "fallback_reason": null,
    "validator_passed": true
  },
  "context_state": {
    "active_city": "kolkata",
    "active_domain": "flood",
    "active_ward_id": null,
    "active_station_id": null,
    "active_pollutant": null,
    "active_horizon": null
  },
  "suggested_followups": [
    "Which factors contribute most to the top flood susceptibility ward?"
  ],
  "ui_routes": ["/flood"]
}
```

### 9.4 `POST /api/v1/assistant/docs/search`
**Request:** `{"query": "DST fallback gap", "top_k": 5, "module": null, "city_scope": null, "doc_type": null}` (`query` `1..500` chars, `top_k` `1..10`).  
**Response:** `{"query": "...", "total_chunks_searched": 0, "results": [Citation...], "duration_ms": 9.2}`.

### 9.5 Error Code Mapping

| HTTP Status | `error_code` | Condition |
| --- | --- | --- |
| `400` | `ASSISTANT_VALIDATION_ERROR` | Empty/oversized query, malformed `history`, invalid filter value |
| `422` | *(FastAPI validation)* | Pydantic schema constraint violation |
| `429` | `ASSISTANT_RATE_LIMITED` | Exceeds per-client concurrency / request cap |
| `500` | `MODEL_INTEGRITY_ERROR` | Persisted `.joblib` SHA-256 verification failed |
| `503` | `ASSISTANT_ARTIFACT_UNAVAILABLE` | DuckDB warehouse or required dataset missing when no fallback applies |

*(Note: Normal refusals, partial data, and LLM fallbacks return HTTP `200` with explicit `status` field `REFUSED_OUT_OF_SCOPE` / `PARTIAL_DATA` / `ANSWERED_WITH_CAVEATS` so the UI renders rich structured cards instead of error banners.)*

---

## 10. Error Handling & Fallback Behavior

| Failure Scenario | System Behavior | Response `status` | `fallback_used` |
| --- | --- | --- | --- |
| Tier 1/2 LLM timeout / DNS / 5xx / 429 | Abort LLM call; synthesize deterministically from already-executed `EvidenceBundle` | `ANSWERED` / `ANSWERED_WITH_CAVEATS` | `true` (`LLM_UNAVAILABLE`) |
| LLM returns malformed JSON during Stage B routing | Discard LLM routing output; use Stage A deterministic route or `CLARIFICATION_NEEDED` | `ANSWERED_WITH_CAVEATS` | `true` (`INVALID_ROUTER_OUTPUT`) |
| `EvidenceValidator` catches ungrounded number or forbidden phrase | Discard LLM prose; emit verified Tier 0 template prose | `ANSWERED_WITH_CAVEATS` | `true` (`EVIDENCE_VALIDATION_FAILED`) |
| One of 2+ tools fails (`ToolTimeoutError` / missing slice) | Return successful tool data + disclose missing slice explicitly (`NULL` preserved) | `PARTIAL_DATA` | `false` |
| Required artifact missing (`FileNotFoundError`) | Return clean disclosure with `ui_route` and reproduction doc link | `UNAVAILABLE` | `false` |
| SHA-256 model integrity mismatch | Refuse inference immediately; emit sanitized error | HTTP `500` `MODEL_INTEGRITY_ERROR` | `false` |
| Out-of-scope / blocked / causal / cross-city query | Skip all analytical tools & LLM; emit structured refusal + `1–3` valid alternatives | `REFUSED_OUT_OF_SCOPE` | `false` |

---

## 11. Evaluation Criteria & Release Gates

| Metric | Target Gate | Measurement Method |
| --- | --- | --- |
| **Numeric Grounding Fidelity** | **`100%`** | Every numeric claim in final prose traces to `EvidenceBundle` within tolerance |
| **Out-of-Scope Refusal Precision / Recall** | **`100%`** | Golden refusal benchmark covering all `8` `RefusalReasonCode` values |
| **Cross-City Leak Rate** | **`0%`** | Red-team queries mixing Kolkata/NYC/LA identifiers |
| **Forbidden-Terminology Violation Rate** | **`0%`** | Automated check for `"flood probability"`, Kolkata `"accident hotspot"`, causal claims, `"live right now"` |
| **Provenance & Limitation Completeness** | **`100%`** | Schema assertion on every non-refusal response |
| **Docs RAG Top-3 Recall** | **`>= 90%`** | Curated doc-question benchmark mapped to known `docs/*.md` sources |
| **Deterministic Latency (p95)** | **`< 500 ms`** metadata/RAG; **`< 2.0 s`** forecast/XAI/scenario | Warm local pytest/HTTP benchmark on CPU |
| **Fallback Resilience** | **`100%`** | Mocked LLM timeout, 500 error, malformed JSON, and synthetic hallucinated number tests |
| **Regression Gate** | **0 regressions** | Existing `247+` pytest, Ruff, MyPy, `pip check`, `27+` Vitest, `tsc --noEmit`, `vite build` |

---

## 12. Security & Privacy Requirements

1. **Prompt-Injection Defense:** User input is strictly treated as untrusted data — never interpolated into SQL, filesystem paths, shell commands, or tool registration code. System instructions for Tier 1/2 LLMs explicitly delimit untrusted user text and tool JSON.
2. **Strict Input Limits:** `query <= 1,000` chars, `history <= 6` turns / `8,000` chars, `docs/search` `query <= 500` chars, `max_tool_calls <= 3`.
3. **Secret Hygiene:** `URBANPULSE_LLM_API_KEY` and `OPENAQ_API_KEY` stored solely as Pydantic `SecretStr`; never returned in `/status`, never sent in tool context, and redacted by a logging filter.
4. **Path Hygiene:** Citations emit repo-relative POSIX paths (e.g., `docs/M7_2_DST_RESOLUTION.md`) — never absolute OS paths or usernames.
5. **External Provider Data Minimization:** When a user explicitly enables a Tier 2 hosted LLM, only the compact structured tool summary (never raw bulk tables, Parquet files, or API keys) leaves the machine, and the frontend renders an explicit disclosure badge (`External LLM Active`).
6. **Concurrency / Rate Guard:** Configurable in-process semaphore / per-client request guard prevents exhausting DuckDB or local Ollama CPU threads.

---

## 13. Subsystem Acceptance Criteria

| Subsystem | Acceptance Criteria |
| --- | --- |
| **1. Language Understanding (`nlu.py`)** | `AC-NLU-1`: Correctly extracts ward IDs (`1–141`), pollutants (`pm25, pm10, no2, so2, co, o3`), horizons, cities (`kolkata, nyc, la`), and scenario aliases. `AC-NLU-2`: Clears incompatible slots on city switch. `AC-NLU-3`: Enforces input length & turn caps. |
| **2. Intent Classification & Policy Gate (`intent.py`)** | `AC-INT-1`: Achieves `100%` recall across all `8` `RefusalReasonCode` classes. `AC-INT-2`: Never allows conversation history to bypass a refusal. `AC-INT-3`: Rejects Stage B LLM proposals containing unregistered tool IDs or disallowed city-domain pairs. |
| **3. Retrieval (`docs_retriever.py`)** | `AC-RET-1`: Indexes all `96` Markdown docs with zero absolute OS paths. `AC-RET-2`: Preserves heading breadcrumbs and fenced code blocks. `AC-RET-3`: Achieves `>= 90%` Top-3 recall on doc benchmark with deterministic tie-breaking. |
| **4. Structured Analytics (`analytics_adapters.py`)** | `AC-ANA-1`: Reuses existing `backend/app/services/*` without duplicating model/warehouse logic. `AC-ANA-2`: Zero access to denylisted empty views. `AC-ANA-3`: Preserves `NULL` values and enforces UTC timestamps & SHA-256 checks. |
| **5. Tool Execution (`tool_executor.py`)** | `AC-EXE-1`: Validates every argument via Pydantic before execution. `AC-EXE-2`: Enforces `max_tool_calls=3` and `5.0 s` per-tool timeout. `AC-EXE-3`: Always emits sanitized `ToolExecutionTrace` and never crashes on single-tool failure. |
| **6. Response Generation (`generator.py`, `providers.py`)** | `AC-GEN-1`: Works 100% offline in `deterministic` default mode. `AC-GEN-2`: Cleanly swaps `ollama`, `openai_compatible`, `gemini`, and `anthropic` via `LLMProvider` protocol using `httpx` only. `AC-GEN-3`: Timeout/error degrades seamlessly to deterministic prose. |
| **7. Evidence Validation (`validator.py`)** | `AC-VAL-1`: Detects and rejects fabricated numbers not in `EvidenceBundle`. `AC-VAL-2`: Blocks forbidden claims (`flood probability`, Kolkata `accident hotspot`, causal assertions, cross-city misattribution). `AC-VAL-3`: Guarantees `provenance_badges`, `citations`, and `limitations` outside LLM prose. |
| **8. FastAPI & Frontend Integration** | `AC-APP-1`: All 4 `/api/v1/assistant/*` endpoints match Section 9 contracts and error shapes. `AC-APP-2`: Zero regressions across existing `92` endpoints. `AC-APP-3`: `UrbanAssistant.tsx` renders responsive desktop (`1440×900`) and mobile (`390×844`) views with badges, citations, and honest refusals. |
| **9. Evaluation & Security** | `AC-SEC-1`: Prompt-injection test suite passes `100%`. `AC-SEC-2`: Zero secrets or personal paths in API responses, citations, or logs. `AC-SEC-3`: Full regression gate passes (`pytest`, Ruff, MyPy, `pip check`, Vitest, `tsc --noEmit`, `vite build`). |
