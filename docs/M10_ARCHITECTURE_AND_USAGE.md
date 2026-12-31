# UrbanPulse AI — Module 10 Architecture & Usage Guide

**Status:** Implemented & Audited (Offline Deterministic Core `COMPLETE`; Optional External Tier 2 LLM & Dense Embeddings `PARTIAL`)  
**Baseline Commit:** `807141b`

---

## 1. Implemented Architecture

Module 10 is built as a **tool-first, 7-layer, zero-cost-by-default** urban intelligence assistant integrated into the existing UrbanPulse AI FastAPI backend and React dashboard.

```mermaid
flowchart TD
    User["User (React UI / REST API)"] --> API["FastAPI /api/v1/assistant/*<br/>(backend/app/api/assistant.py)"]
    API --> SVC["Assistant Service<br/>(rate limit, concurrency, timeout, history injection gate)<br/>backend/app/services/assistant_service.py"]
    SVC --> NLU["Layer 1: NLU & Slot Extraction<br/>src/urbanpulse/assistant/nlu.py"]
    NLU --> RTR["Layer 2: Deterministic Intent Router & Policy Gate<br/>src/urbanpulse/assistant/router.py"]
    RTR -->|"REFUSE / CLARIFY"| ENV["Sanitized JSON Response Envelope"]
    RTR -->|"RETRIEVE_DOCS / HYBRID"| RET["Layer 3: Lexical / Hybrid Retriever<br/>src/urbanpulse/assistant/retrieval.py"]
    RTR -->|"EXECUTE_TOOLS / HYBRID"| EXE["Layer 4–5: Typed Tool Registry & Executor<br/>src/urbanpulse/assistant/tools.py"]
    EXE --> DB["Read-Only DuckDB + M1–M9 Services<br/>src/urbanpulse/assistant/warehouse_queries.py"]
    RET -->|"sanitized excerpts (sanitize_untrusted_text)"| GEN["Layer 6: Grounded Generator & Providers<br/>generator.py + providers.py"]
    EXE -->|"ToolResult[]"| GEN
    GEN -->|"DeterministicProvider (default) or httpx LLM"| VAL["Layer 7: Evidence Validator + Security<br/>validator.py + security.py"]
    VAL -->|"redact_sensitive_text + max_answer_chars cap"| ENV
    ENV --> UI["React UrbanAssistant.tsx"]
```

### Actual Module File Map

- **Core Package (`src/urbanpulse/assistant/`)**:
  - `knowledge_schemas.py`, `knowledge_catalog.py`, `knowledge_prep.py` — Controlled, deterministic, incremental documentation ingestion & chunking (`data/cache/assistant/`, gitignored).
  - `retrieval_schemas.py`, `retrieval.py`, `retrieval_eval.py` — `KnowledgeRetriever` (`hybrid_lexical_rerank` default, `lexical_only`; runtime-safe fallback if an optional `EmbeddingBackend` crashes).
  - `tool_schemas.py`, `warehouse_queries.py`, `tools.py` — 14 strict read-only Pydantic tools (`extra="forbid"`), parameterized read-only DuckDB queries, `APPROVED_WAREHOUSE_VIEWS` / `DENYLISTED_WAREHOUSE_VIEWS`, zero raw SQL.
  - `routing_schemas.py`, `nlu.py`, `router.py` — Deterministic 8-intent classifier, 9 `RefusalReasonCode`s, pre-execution validation, single-pass loop-free `RoutingOrchestrator`, and `check_history_safety()`.
  - `generation_schemas.py`, `providers.py`, `validator.py`, `generator.py`, `engine.py` — Immutable `EvidenceBundle`, `DeterministicProvider` + 4 optional `httpx` adapters (`ollama`, `openai_compatible`, `gemini`, `anthropic`), `EvidenceValidator`, honest fallback (`llm_used=False`), and `UrbanPulseAssistantEngine`.
  - `security.py` — Shared pure-Python defense-in-depth utilities (`redact_sensitive_text`, `contains_injection_attempt`, `sanitize_untrusted_text`, `enforce_response_size_limit`).
  - `evaluation.py` — M10.8 benchmark & hallucination harness (36 cases across 9 categories).
- **FastAPI Backend (`backend/app/`)**:
  - `api/assistant.py` — 4 endpoints under `/api/v1/assistant/*`.
  - `schemas/assistant.py` — Strict request/response schemas (`query <= 1000`, `history <= 6 turns / 8000 chars`, `extra="forbid"`).
  - `services/assistant_service.py` — Singleton engine cache, `SlidingWindowRateLimiter`, concurrency semaphore, wall-clock timeout, history injection gate, and metadata-only structured logging.
  - `core/settings.py` — M10 & M10.11 configuration keys.
- **React Frontend (`frontend/src/`)**:
  - `pages/UrbanAssistant.tsx` — Dedicated assistant workspace (runtime status bar, conversation view, citations, tool traces, limitations, docs search panel, responsive layout).
  - `types/assistant.ts` & `api/client.ts` — Typed client methods for all 4 assistant endpoints.
  - `App.tsx` — Sidebar navigation entry (`AI Assistant`).
- **CLI Scripts (`scripts/`)**:
  - `run_m10_3_knowledge_prep.py` — Build/refresh local knowledge store.
  - `run_m10_4_retrieval_eval.py` — Evaluate retrieval strategies (`Precision@K`, `Recall@K`, `MRR`).
  - `run_m10_8_evaluation.py` — Run 36-case grounding, routing, refusal, and hallucination benchmark.

---

## 2. The 14 Read-Only Analytical Tools

| # | Tool Name | City Scope | Domain | Notes |
|---|---|---|---|---|
| 1 | `dataset_availability` | `kolkata`, `nyc`, `la` | `metadata` | Lists approved datasets, row counts, and UTC bounds |
| 2 | `time_series_summary` | `kolkata`, `nyc`, `la` | `analytical` | Descriptive stats (`mean`, `median`, `min`, `max`, `p95`) with UTC date filters |
| 3 | `weather_eda_summary` | `kolkata` | `weather` | ERA5 meteorological summary stats |
| 4 | `air_quality_analytics` | `kolkata` | `air_quality` | CAMS overview & M4.9 OpenAQ ground-truth validation |
| 5 | `air_quality_forecast` | `kolkata` | `air_quality_forecast` | Persisted M4 CAMS 1h/3h/6h/12h forecasts (`24h` blocked) |
| 6 | `traffic_analytics` | `la` | `traffic` | METR-LA 2012 benchmark overview & sensors |
| 7 | `traffic_forecast` | `la` | `traffic_forecast` | METR-LA 15/30/60-min `HISTORICAL_BACKTEST` (`PEMS-BAY` blocked) |
| 8 | `transit_analytics` | `nyc`, `kolkata` | `transit` | NYC MTA stations or Kolkata static GTFS topology (`733` stops, zero ridership) |
| 9 | `transit_demand_forecast` | `nyc` | `transit_forecast` | NYC MTA 1–24h forecasts + optional M8 XAI (`kolkata` refused) |
| 10 | `model_evaluation_summary` | `kolkata`, `nyc`, `la` | `evaluation` | Frozen validation/test metrics for M3/M4/M7 |
| 11 | `flood_susceptibility` | `kolkata` | `flood` | M5 static `RULE_BASED_INDEX` (`is_flood_probability=False`) |
| 12 | `road_exposure_analytics` | `kolkata` | `road_exposure` | M6 `CASE_B_RELATIVE_ROAD_RISK` + OSM road length (`CASE_A` blocked) |
| 13 | `scenario_catalog` | `nyc`, `kolkata`, `la` | `scenarios` | M9 supported variables, empirical bounds, and blocked scenarios |
| 14 | `scenario_simulation` | `nyc`, `kolkata`, `la` | `scenarios` | Bounded non-causal `MODEL_BASED_SENSITIVITY_ESTIMATE` |

---

## 3. Configuration & Environment Variables

All defaults in `.env.example` run **100% offline with zero API keys**:

| Variable | Default | Purpose |
|---|---|---|
| `URBANPULSE_LLM_PROVIDER` | `deterministic` | `deterministic`, `ollama`, `openai_compatible`, `gemini`, or `anthropic` |
| `URBANPULSE_LLM_MODEL` | `deterministic-template-v1` | Model identifier for selected provider |
| `URBANPULSE_LLM_BASE_URL` | *(empty)* | Optional base URL for Ollama / OpenAI-compatible server |
| `URBANPULSE_LLM_API_KEY` | *(empty)* | Optional secret key (`SecretStr`, never logged or returned) |
| `URBANPULSE_LLM_TIMEOUT_SECONDS` | `20` | HTTP timeout for optional external LLM calls (`0.5–120s`) |
| `URBANPULSE_LLM_MAX_TOKENS` | `768` | Output token cap (`64–2048`) |
| `URBANPULSE_LLM_TEMPERATURE` | `0.0` | Sampling temperature (`0.0–0.5`) |
| `URBANPULSE_ASSISTANT_TOOL_TIMEOUT_SECONDS` | `10` | Per-tool execution timeout (`0.5–60s`) |
| `URBANPULSE_ASSISTANT_REQUEST_TIMEOUT_SECONDS` | `25` | End-to-end request wall-clock timeout (`1–120s`) |
| `URBANPULSE_ASSISTANT_MAX_CONCURRENT_REQUESTS` | `8` | Bounded concurrent assistant request semaphore (`1–64`) |
| `URBANPULSE_ASSISTANT_RATE_LIMIT_PER_MINUTE` | `60` | Per-client sliding-window limit (`1–600`, single-process) |
| `URBANPULSE_ASSISTANT_MAX_RESPONSE_CHARS` | `8000` | Maximum returned answer character count (`500–32000`) |

---

## 4. Fresh-Clone Setup & Reproduction (Windows PowerShell)

```powershell
# 1. Build the local documentation knowledge store (gitignored under data/cache/assistant/)
.\.venv\Scripts\python.exe scripts\run_m10_3_knowledge_prep.py

#    Optional: fresh-clone-only mode (excludes gitignored local artifact reports)
.\.venv\Scripts\python.exe scripts\run_m10_3_knowledge_prep.py --fresh-clone-only --no-incremental

# 2. Evaluate retrieval quality (optional)
.\.venv\Scripts\python.exe scripts\run_m10_4_retrieval_eval.py

# 3. Run the 36-case grounding & hallucination benchmark
.\.venv\Scripts\python.exe scripts\run_m10_8_evaluation.py

# 4. Start backend & frontend (two terminals)
$env:PYTHONPATH = "src;backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

npm --prefix frontend run dev
```

*(Note: On a fresh clone without the DuckDB warehouse or trained `.joblib` models, documentation search and policy refusals work immediately while warehouse/model queries return honest `UNAVAILABLE` states.)*

---

## 5. API Usage Examples (PowerShell)

```powershell
# Runtime status (no secrets or paths)
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/assistant/status"

# Grounded analytical query
$body = @{ query = "Show Kolkata ward 45 flood susceptibility score"; verbosity = "detailed" } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/assistant/query" -ContentType "application/json" -Body $body

# Documentation passage search
$docBody = @{ query = "DST fallback 2026-11-01"; module = "M7"; top_k = 3 } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/assistant/docs/search" -ContentType "application/json" -Body $docBody
```

---

## 6. Dashboard Usage & Epistemic Boundaries

- Open `http://127.0.0.1:5173` and click **`AI Assistant`** in the left sidebar (note: the SPA currently routes views via React state rather than browser pathname, so refreshing or directly visiting `/assistant` lands on `Overview` until selected from the sidebar).
- Review the runtime badge strip (`READY`, `Deterministic Grounded`, `14 Tools`, chunk count, `NO RAW SQL`).
- Each answer clearly distinguishes provenance badges (`REAL_OBSERVED`, `MODEL_PREDICTED`, `HISTORICAL_BACKTEST`, `RULE_BASED_INDEX`, `STATIC_INFRASTRUCTURE`, `MODEL_BASED_SENSITIVITY_ESTIMATE`), lists inline source citations, exposes read-only tool traces, and surfaces data limitations and conflicts.
- Use the **Docs Search** panel to retrieve section-level passages filtered by module/city.
- Security boundaries and remaining risks are documented in [M10_11_SECURITY_RELIABILITY_AUDIT.md](M10_11_SECURITY_RELIABILITY_AUDIT.md).
