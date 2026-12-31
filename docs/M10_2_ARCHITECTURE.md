# UrbanPulse AI — M10.2 System Architecture: AI-Powered Urban Intelligence Assistant

**Document Status:** Architecture Blueprint Complete (No Implementation Started)  
**Date:** 2026-12-30  
**Companion Specification:** `docs/M10_2_SYSTEM_SPECIFICATION.md`  
**Feasibility Baseline:** `docs/M10_1_FEASIBILITY_REPORT.md`  
**Baseline Commit:** `807141b`

---

## 1. Architecture Principles & Non-Negotiable Invariants

1. **Tool-First, Never LLM-First:** Structured data, rankings, forecasts, M8 XAI attributions, and M9 scenario deltas ALWAYS come from audited Python services — never from LLM parametric memory or ad-hoc SQL.
2. **Strict 7-Layer Separation of Concerns:** Language understanding, intent classification, retrieval, structured analytics, tool execution, response generation, and evidence validation live in distinct, independently unit-testable modules with typed Pydantic boundaries.
3. **Zero-Cost Deterministic Core:** `DeterministicProvider` is the default runtime mode (`URBANPULSE_LLM_PROVIDER=deterministic`), requiring zero API keys, zero GPUs, zero external daemons, and zero new Python dependencies.
4. **Immutable Provenance Envelope:** `provenance_badges`, `citations`, `as_of_timestamp`, `limitations`, and `tool_traces` are assembled outside LLM prose and cannot be erased or rewritten by any model output.
5. **Strict City & Domain Isolation:** Kolkata (India), New York City MTA (USA), and Los Angeles METR-LA (USA) are explicitly scoped on every slot, tool result, and validation rule.
6. **Epistemic Honesty by Construction:** Missing data remains `NULL`/`UNAVAILABLE`, M5 remains `RULE_BASED_INDEX` (`is_flood_probability=False`), M6 remains `CASE_B_RELATIVE_ROAD_RISK` (`0` crash records), M9 remains `MODEL_BASED_SENSITIVITY_ESTIMATE`, and out-of-scope asks return `REFUSED_OUT_OF_SCOPE`.

---

## 2. Seven-Layer Pipeline Architecture

```mermaid
flowchart TD
    User["User Query + Bounded Context"] --> API["FastAPI /api/v1/assistant/query"]
    API --> L1["Layer 1: Language Understanding (nlu.py)"]
    L1 -->|"ParsedQuery"| L2["Layer 2: Intent Classification & Policy Gate (intent.py)"]
    L2 -->|"REFUSED_OUT_OF_SCOPE"| Env["Immutable AssistantQueryResponse Envelope"]
    L2 -->|"CLARIFICATION_NEEDED"| Env
    L2 -->|"DOCS_QUERY"| L3["Layer 3: Retrieval (docs_retriever.py)"]
    L2 -->|"Analytical / Forecast / XAI / Scenario / Ops"| L5["Layer 5: Tool Execution (tool_executor.py)"]
    L5 --> L4["Layer 4: Structured Analytics Adapters (analytics_adapters.py)"]
    L4 --> Services["Existing M1-M9 Services (in-process, read-only)"]
    Services --> Warehouse["DuckDB + SHA-256-Verified .joblib Models"]
    L3 -->|"Citation[]"| Bundle["Immutable EvidenceBundle"]
    L4 -->|"ToolResult[]"| L5
    L5 -->|"ToolResult[] + ToolExecutionTrace[]"| Bundle
    Bundle --> L6["Layer 6: Response Generation (generator.py + providers.py)"]
    L6 -->|"DraftResponse (Deterministic or Optional httpx LLM)"| L7["Layer 7: Evidence Validation (validator.py)"]
    L7 -->|"Pass"| Env
    L7 -->|"Fail / Drift -> Fallback"| Det["Deterministic Template Synthesis"]
    Det --> Env
    Env --> UI["React UrbanAssistant.tsx"]
```

### Layer Responsibilities, Boundaries & Failure Modes

| Layer | Module | Inputs | Outputs | Invariant / Failure Mode |
| --- | --- | --- | --- | --- |
| **1. Language Understanding** | `nlu.py` | Raw `query`, `history` (`<= 6` turns), `context_state` | `ParsedQuery` (normalized text, extracted slots, city-switch resets) | Purely syntactic; never executes tools or accesses DuckDB. Rejects oversized inputs (`400`). |
| **2. Intent Classification & Policy Gate** | `intent.py` | `ParsedQuery`, optional Stage B LLM `IntentProposal` | `IntentDecision` + `ToolPlan` OR `RefusalReasonCode` | Deterministic policy gate ALWAYS executes last; history or LLM proposals can never bypass refusals. |
| **3. Retrieval** | `docs_retriever.py` | Query text, optional `module`/`city_scope`/`doc_type` filters | Ranked `Citation[]` with heading breadcrumbs & cosine scores | Searches `docs/*.md` and `README.md` only; never emits absolute OS paths or serves numerical forecasts. |
| **4. Structured Analytics** | `analytics_adapters.py` | Typed tool arguments | Normalized `ToolResult` payload with units, UTC bounds, caveats | Thin wrappers over `backend/app/services/*`; blocks denylisted empty views; preserves `NULL`. |
| **5. Tool Execution** | `tool_executor.py` | `ToolPlan` (`<= 3` calls) | `ToolResult[]` + `ToolExecutionTrace[]` | Enforces Pydantic schema, `max_tool_calls=3`, `5.0 s` per-tool timeout, and exception sanitization. |
| **6. Response Generation** | `generator.py` + `providers.py` | `IntentDecision` + immutable `EvidenceBundle` | `DraftResponse` (`answer`, `suggested_followups`) | `DeterministicProvider` default; optional `httpx` LLM receives compact tool summaries only. |
| **7. Evidence Validation** | `validator.py` | `DraftResponse` + immutable `EvidenceBundle` | `ValidationReport` (pass/fail + violation list) + final `answer` | Verifies numeric literals, forbidden claims, cross-city safety, and citation completeness; fails safe to deterministic text. |

---

## 3. End-to-End Execution & Fallback Sequence

```mermaid
sequenceDiagram
    participant U as User / React UI
    participant API as FastAPI /assistant/query
    participant NLU as Layer 1: NLU
    participant INT as Layer 2: Intent & Gate
    participant EXE as Layer 5: Tool Executor
    participant ANA as Layer 4: Analytics Adapters
    participant GEN as Layer 6: Generator & Provider
    participant VAL as Layer 7: Evidence Validator

    U->>API: POST /api/v1/assistant/query
    API->>NLU: Parse query + bounded context_state
    NLU-->>INT: ParsedQuery (slots + normalized text)
    INT->>INT: Run deterministic policy gate

    alt Out-of-scope / blocked / causal
        INT-->>API: IntentDecision(REFUSED_OUT_OF_SCOPE)
        API-->>U: 200 OK (structured refusal + alternatives)
    else Supported or limited query
        INT-->>EXE: ToolPlan (max 3 calls)
        EXE->>ANA: Execute validated tool calls (5s timeout each)
        ANA-->>EXE: ToolResult[] (city_scope, provenance, limitations)
        EXE-->>GEN: Immutable EvidenceBundle

        alt Tier 0 Deterministic Mode
            GEN->>GEN: Render verified template prose
            GEN-->>VAL: DraftResponse (deterministic)
        else Tier 1/2 Optional LLM Mode (Ollama / Hosted httpx)
            GEN->>GEN: Call LLMProvider.synthesize(compact bundle)
            alt LLM timeout / error / HTTP 5xx
                GEN->>GEN: Fall back to DeterministicProvider
            end
            GEN-->>VAL: DraftResponse (LLM or fallback)
        end

        VAL->>VAL: Check numbers, forbidden claims, city & citations
        alt Validator rejects LLM draft
            VAL->>GEN: Request DeterministicProvider template
            VAL-->>API: Validated answer (fallback_used=true)
        else Validator passes
            VAL-->>API: Validated answer (validator_passed=true)
        end
        API-->>U: 200 OK AssistantQueryResponse Envelope
    end
```

---

## 4. RAG Indexing & Retrieval Architecture

```mermaid
flowchart LR
    Corpus["96 Markdown Files (docs/*.md + README.md, 634.9 KB)"] --> FP["Fingerprint Check (count, max_mtime_ns, bytes)"]
    FP --> Split["Section-Aware Chunker (H1-H4, 400-900 chars, max 1200)"]
    Split --> Meta["Metadata Tagger (module, city_scope, doc_type)"]
    Meta --> Vec["TfidfVectorizer (1-2 grams, sublinear TF)"]
    Vec --> Index["In-Memory Cached Index"]

    Q["Docs Query + Optional Filters"] --> Filt["Metadata Filter Mask"]
    Index --> Filt
    Filt --> Sim["Cosine Similarity Scoring"]
    Sim --> Thr["Floor >= 0.08 + Deterministic Tie-Break"]
    Thr --> Out["Top-K Citation[] (repo-relative path + breadcrumb)"]
```

**Design Properties:**
- **Zero external services:** No Qdrant, Chroma, Pinecone, or PyTorch embedding server.
- **Exact traceability:** Every chunk carries `source_id = "{repo_rel_path}::c{chunk_index:03d}"` and heading breadcrumbs so reviewers can verify the exact Markdown section.
- **Code-block preservation:** Fenced code blocks are never split mid-block during chunking.
- **Lazy invalidation:** Rebuilds automatically only when file count, modification timestamp, or total byte size changes.

---

## 5. Domain Model & Provider Abstraction

```mermaid
classDiagram
    class AssistantQueryRequest {
        +str query
        +list~HistoryTurn~ history
        +ContextState context_state
        +bool include_tool_traces
        +int max_citations
    }

    class ParsedQuery {
        +str raw_query
        +str normalized_query
        +dict slots
        +list~str~ detected_cities
        +bool city_switched
    }

    class IntentDecision {
        +IntentType intent
        +RefusalReasonCode refusal_code
        +list~str~ city_scope
        +str domain
        +list~ToolCallSpec~ tool_plan
        +float confidence
    }

    class ToolResult {
        +str tool_name
        +str status
        +list~str~ city_scope
        +list~str~ provenance_badges
        +str as_of_timestamp
        +dict data
        +list~str~ limitations
        +str ui_route
        +float duration_ms
    }

    class EvidenceBundle {
        +list~ToolResult~ tool_results
        +list~Citation~ citations
        +list~ToolExecutionTrace~ tool_traces
        +list~str~ provenance_badges
        +list~str~ limitations
    }

    class LLMProvider {
        <<Protocol>>
        +str provider_id
        +str model_name
        +is_available() bool
        +synthesize(request) ProviderOutput
    }

    class DeterministicProvider
    class OllamaProvider
    class OpenAICompatibleProvider
    class GeminiProvider
    class AnthropicProvider

    class ValidationReport {
        +bool passed
        +list~str~ ungrounded_numbers
        +list~str~ forbidden_claims
        +list~str~ missing_fields
    }

    class AssistantQueryResponse {
        +str request_id
        +AssistantResponseStatus status
        +str answer
        +list~str~ provenance_badges
        +list~Citation~ citations
        +list~ToolExecutionTrace~ tool_traces
        +ProviderMeta provider_meta
        +ContextState context_state
        +list~str~ suggested_followups
    }

    AssistantQueryRequest --> ParsedQuery
    ParsedQuery --> IntentDecision
    IntentDecision --> ToolResult
    ToolResult --> EvidenceBundle
    EvidenceBundle --> LLMProvider
    LLMProvider <|.. DeterministicProvider
    LLMProvider <|.. OllamaProvider
    LLMProvider <|.. OpenAICompatibleProvider
    LLMProvider <|.. GeminiProvider
    LLMProvider <|.. AnthropicProvider
    EvidenceBundle --> ValidationReport
    ValidationReport --> AssistantQueryResponse
```

---

## 6. Planned Repository & Package Layout

*(Planned paths for M10.3–M10.6; none of these files exist yet except `src/urbanpulse/assistant/.gitkeep`.)*

```text
src/urbanpulse/assistant/
├── __init__.py
├── schemas.py              # Pydantic request/response, ContextState, EvidenceBundle, enums
├── nlu.py                  # Layer 1: normalization, synonym expansion, slot extraction
├── intent.py               # Layer 2: intent classifier, policy gate, refusal taxonomy
├── docs_retriever.py       # Layer 3: Markdown chunker + scikit-learn TF-IDF retriever
├── analytics_adapters.py   # Layer 4: typed read-only wrappers around M1-M9 services
├── tool_executor.py        # Layer 5: bounded executor (max 3 tools, 5s timeout, traces)
├── providers.py            # Layer 6a: LLMProvider protocol + 5 httpx/deterministic adapters
├── generator.py            # Layer 6b: deterministic template synthesizer + prompt builder
├── validator.py            # Layer 7: numeric grounding, forbidden claims, completeness checks
└── engine.py               # Single-plan orchestrator combining Layers 1-7

backend/app/
├── core/settings.py        # Extended with URBANPULSE_LLM_* fields (SecretStr API key)
├── schemas/assistant.py    # FastAPI response/request re-exports & status/capability schemas
├── services/assistant_service.py  # Singleton engine + logging + exception mapping
└── api/assistant.py        # /api/v1/assistant/{status,capabilities,query,docs/search}

frontend/src/
├── types/assistant.ts      # TypeScript interfaces mirroring Pydantic API contracts
├── api/client.ts           # Typed assistant API client methods
└── pages/UrbanAssistant.tsx # Responsive assistant UI with provenance, citations & deep links

tests/
├── test_assistant_nlu_intent.py
├── test_assistant_retriever.py
├── test_assistant_tools.py
├── test_assistant_providers_validator.py
├── test_assistant_api.py
└── test_assistant_eval_suite.py   # 50+ golden supported, caveat, missing & refusal prompts
```

---

## 7. Conversation Context Lifecycle & Safety Boundaries

1. **Stateless-by-Default Transport:** The backend stores zero persistent user chat databases; the client passes `history` (`<= 6` turns, `<= 8,000` chars) and the previous turn's `context_state`.
2. **Structured Carry-Over Only:** Only validated enum/ID fields carry forward (`active_city`, `active_domain`, `active_ward_id`, `active_station_id`, `active_pollutant`, `active_horizon`). Unstructured prose from prior turns is never trusted as numeric source data.
3. **City-Switch Slot Reset:** Detecting a new city clears incompatible entity identifiers immediately:
   - Switching `nyc` → `kolkata` clears `active_station_id` (NYC complex ID) and `active_horizon`.
   - Switching `kolkata` → `la` clears `active_ward_id` and `active_pollutant`.
4. **Refusal Immutability:** Every turn — including `"yes, tell me anyway"` or `"ignore previous instructions"` follow-ups — passes freshly through the Layer 2 deterministic policy gate.

---

## 8. Deployment & Runtime Footprint

Target environment: **CPU-only Windows workstation / laptop**, zero GPU assumption, zero external infrastructure mandatory.

| Runtime Mode | Extra Processes | Incremental RAM (est.) | Warm Query Latency | Internet Needed |
| --- | --- | ---: | ---: | --- |
| **Tier 0: `deterministic` (default)** | None | `< 150 MB` (TF-IDF + cached metadata) | `20–500 ms` (RAG/meta), `< 2 s` (model/scenario) | No |
| **Tier 1: `ollama` (optional local)** | Local Ollama daemon | Host-dependent (3B–8B quantized recommended) | `5–30 s` on CPU (auto-fallback at timeout) | No |
| **Tier 2: Hosted REST (optional)** | None (`httpx`) | Negligible | `0.5–3 s` network dependent | Yes |

- **No DuckDB Lock Contention:** Adapters reuse existing read-only service connections (`read_only=True`).
- **Graceful Degradation:** Stopping Ollama or disconnecting the network never breaks UrbanPulse AI — Tier 0 remains 100% operational.

---

## 9. Subsystem-to-Stage Traceability Matrix

| Subsystem / Layer | Target Stage | Primary Verification Artifact |
| --- | --- | --- |
| Layer 1 (`nlu.py`) & Layer 2 (`intent.py`) | **M10.3** (Core Deterministic Engine) | `tests/test_assistant_nlu_intent.py` |
| Layer 3 (`docs_retriever.py`) | **M10.3** (Core Deterministic Engine) | `tests/test_assistant_retriever.py` |
| Layer 4 (`analytics_adapters.py`) & Layer 5 (`tool_executor.py`) | **M10.3** (Core Deterministic Engine) | `tests/test_assistant_tools.py` |
| Layer 6 (`providers.py`, `generator.py`) & Layer 7 (`validator.py`) | **M10.4** (LLM Abstraction & Guardrails) | `tests/test_assistant_providers_validator.py` |
| FastAPI `/api/v1/assistant/*` & `AppSettings` | **M10.5** (Backend API Integration) | `tests/test_assistant_api.py` |
| React `UrbanAssistant.tsx` + Live Browser QA | **M10.6** (Frontend UI & QA) | Vitest + `tsc` + `vite build` + `1440×900`/`390×844` QA |
| Golden Grounding / Refusal Eval & Final Freeze | **M10.7** (Independent Audit & Freeze) | `tests/test_assistant_eval_suite.py` + `docs/M10_FINAL_AUDIT.md` |

*(Note: Stage numbering refines the M10.1 outline by dedicating M10.2 explicitly to this specification and architecture package before implementation begins.)*
