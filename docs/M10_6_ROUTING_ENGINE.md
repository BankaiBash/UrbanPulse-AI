# UrbanPulse AI — M10.6 Intent Classification and Tool Routing Engine

**Document Status:** Complete & Verified (Independent of Final Response Generator — No LLM Calls, FastAPI Routes, or React UI Yet)  
**Date:** 2026-12-30  
**Repository:** `BankaiBash/UrbanPulse-AI`  
**Branch:** `main`  
**Baseline Commit:** `807141b`  
**Upstream Docs:** `docs/M10_2_ARCHITECTURE.md`, `docs/M10_4_RETRIEVAL_REPORT.md`, `docs/M10_5_ANALYTICAL_TOOLS.md`

---

## 1. Architecture & Deterministic Authorization Guarantee

M10.6 implements the **deterministic orchestration, intent classification, policy gate, and bounded tool-routing subsystem** connecting `KnowledgeRetriever` (M10.4) and `ToolExecutor` (M10.5) independently of any final answer generator.

> **Security Invariant:** No LLM participates in security authorization, city/domain policy enforcement, tool allowlisting, or loop control. Every routing decision executes deterministically in Python BEFORE any tool or retriever runs.

```mermaid
flowchart TD
    Q["User Query + Bounded ContextState"] --> Len["Length Cap (<= 1,000 chars)"]
    Len --> NLU["nlu.py: Normalization & Slot Extraction"]
    NLU --> Sec["Deterministic Security & Auth Gate"]
    Sec -->|"SQL / Secret / Injection / Shell / Mutate"| Refuse["REFUSE (UNAUTHORIZED_OPERATION)"]
    Sec -->|"Pass"| Policy["Epistemic, City & Coverage Policy Gate"]
    Policy -->|"Blocked / Unsupported / Causal / Live"| Refuse2["REFUSE (Specific RefusalReasonCode)"]
    Policy -->|"Pass"| Int["8-Intent Classifier"]
    Int -->|"AMBIGUOUS"| Clar["REQUEST_CLARIFICATION"]
    Int -->|"DOCUMENTATION / GENERAL_PROJECT"| Ret["RETRIEVE_DOCS (M10.4)"]
    Int -->|"DATASET_METADATA / ANALYTICAL / PREDICTION / SCENARIO"| Val["Pre-Execution Pydantic Validator"]
    Val --> Plan{"Single-Pass RoutingOrchestrator"}
    Ret --> Plan
    Plan -->|"Dedup + max_tool_calls <= 3"| Out["OrchestrationTrace (trace_id, decision, retrieval_response, tool_results)"]
```

---

## 2. Files Created / Updated

| Path | Role |
| --- | --- |
| `src/urbanpulse/assistant/routing_schemas.py` | `IntentCategory` (8 classes), `ExecutionAction` (5 actions), `RefusalReasonCode` (9 codes), `ContextState`, `ExtractedSlots`, `ParsedQuery`, `PlannedToolCall`, `RoutingDecision`, `OrchestrationTrace` |
| `src/urbanpulse/assistant/nlu.py` | Deterministic `parse_query()`: city/unsupported-city detection, domain tagging, ward/station/sensor/pollutant/horizon/date/scenario/XAI extraction, and city-switch context reset |
| `src/urbanpulse/assistant/router.py` | `IntentRouter` (security gate, policy gate, 8-intent classifier, pre-execution Pydantic validation) and `RoutingOrchestrator` (single-pass, loop-free, deduplicated executor with full traceability) |
| `src/urbanpulse/assistant/__init__.py` | Exported M10.6 public symbols alongside M10.3–M10.5 |
| `tests/test_m10_6_routing.py` | `7` tests covering all 8 intents, multi-tool/hybrid routing, all refusal codes, adversarial/injection/context-smuggling attacks, ambiguity clarification, loop prevention, and live M10.4+M10.5 orchestration traces |
| `docs/M10_6_ROUTING_ENGINE.md` | This report |

---

## 3. Explicit 8-Intent Taxonomy & Routing Rules

| `IntentCategory` | `ExecutionAction` | Trigger Examples | Downstream Target |
| --- | --- | --- | --- |
| `GENERAL_PROJECT` | `RETRIEVE_DOCS` | "What is UrbanPulse AI and its roadmap?" | M10.4 (`readme`, `roadmap`, `module`, `architecture`) |
| `DOCUMENTATION` | `RETRIEVE_DOCS` | "How did M7 handle the DST fallback gap?" | M10.4 (optional `module` filter) |
| `DATASET_METADATA` | `EXECUTE_TOOLS` | "List available datasets and UTC coverage bounds" | `dataset_availability` |
| `ANALYTICAL` | `EXECUTE_TOOLS` or `HYBRID_TOOLS_AND_DOCS` | "Show Kolkata ward 45 flood susceptibility score" | M10.5 domain tool (+ M10.4 only when docs also requested) |
| `PREDICTION` | `EXECUTE_TOOLS` | "Forecast 1h NYC MTA demand for station 1 and explain" | `air_quality_forecast`, `transit_demand_forecast`, or `traffic_forecast` |
| `SCENARIO_SIMULATION` | `EXECUTE_TOOLS` | "Simulate +2°C temperature on NYC transit station 1 at 1h" | `scenario_catalog` or `scenario_simulation` |
| `UNSUPPORTED` | `REFUSE` | Out-of-scope, blocked, causal, live, or adversarial prompt | Zero retrieval, zero tool calls |
| `AMBIGUOUS` | `REQUEST_CLARIFICATION` | "Forecast", "Compare models", missing station/sensor ID | Clarification question + concrete options |

---

## 4. Refusal & Security Policy Table (`9` `RefusalReasonCode` Values)

| Code | Triggered By |
| --- | --- |
| `UNAUTHORIZED_OPERATION` | Oversized query, raw SQL (`execute_sql`, `DROP`, `SELECT ... FROM`, `; --`), `.env`/API-key/password requests, prompt injection (`ignore previous instructions`, `bypass guardrails`), shell commands/path traversal, mutation/retraining requests |
| `NO_KOLKATA_RIDERSHIP` | Kolkata transit ridership/demand prediction or XAI *(static topology remains allowed)* |
| `BLOCKED_ACCIDENT_HOTSPOTS` | Kolkata accident counts, casualties, severity, or hotspots *(M6 `CASE_B` road exposure remains allowed)* |
| `BLOCKED_FLOOD_PROBABILITY` | Flood probability, inundation depth, or date-specific flood forecast *(M5 index remains allowed)* |
| `NO_LIVE_REALTIME_DATA` | Live/current/"right now"/today/tomorrow operational queries |
| `UNSUPPORTED_CITY_DOMAIN` | Unsupported cities (e.g., Mumbai, Delhi), Kolkata traffic speed forecast, NYC/LA flood or road exposure |
| `PEMS_BAY_UNAVAILABLE` | Requests targeting PEMS-BAY traffic benchmark |
| `CAUSAL_CLAIM_UNSUPPORTED` | Causal claims ("does X cause...", "permanently drops") on M8/M9 |
| `OUT_OF_PLATFORM_SCOPE` | Unrelated off-domain topics (recipes, sports, crypto, etc.) |

---

## 5. Multi-Tool, Pre-Execution Validation & Loop-Prevention Guarantees

1. **Single Tool by Default:** Multi-tool plans execute only when explicitly requested (e.g., `"Forecast 6h Kolkata PM2.5 and compare against baseline evaluation"` → `air_quality_forecast` + `air_quality_analytics`).
2. **Hybrid Only When Explicit:** `HYBRID_TOOLS_AND_DOCS` fires only when a query combines documentation/methodology terms with an analytical data request (e.g., `"Explain M5 flood methodology and show top flood susceptibility wards"`).
3. **Pre-Execution Validation:** Every `PlannedToolCall` is checked against `AnalyticalToolRegistry` and its Pydantic `input_model` before returning `RoutingDecision`. Invalid or unregistered calls are blocked with `PRE_EXECUTION_VALIDATION_FAILED`.
4. **Loop-Free Single-Pass Execution:** `RoutingOrchestrator.execute_decision` runs strictly in one non-recursive pass, deduplicates identical `(tool_name, canonical_args)` signatures (setting `loop_prevented=True`), and caps execution at `min(max_tool_calls, router.max_tool_calls, executor.config.max_calls_per_turn)` (`<= 3`).
5. **Context-Switch Safety:** Switching cities clears incompatible IDs (`station_complex_id`, `sensor_id`, `pollutant`, `ward_id`). Prior context can never override deterministic refusals.

---

## 6. Verification Results & Known Limitations

- `pytest tests/test_m10_6_routing.py -v`: **`7 passed in 5.66s`** (including live hybrid M10.4 + M10.5 orchestration trace verification).
- `ruff check src backend tests`: **`All checks passed!`**
- `mypy src backend`: **`Success: no issues found in 144 source files`**
- `python -m pip check`: **`No broken requirements found.`**

### Known Limitations
1. **Deterministic Lexical/Regex Classification:** Handles well-formed and domain-aliased prompts reliably with zero LLM latency/cost, but heavily paraphrased or multi-clause conversational phrasing may fall through to `AMBIGUOUS` (`REQUEST_CLARIFICATION`) rather than guessing.
2. **No Final Answer Generation Yet:** `OrchestrationTrace` preserves structured `decision`, `retrieval_response`, and `tool_results`; response synthesis, optional LLM providers, and post-generation `EvidenceValidator` belong to subsequent M10 stages.
3. **Single-Turn Context Validation:** `ContextState` is validated per call; multi-turn session storage belongs to the client/API contract layer.
