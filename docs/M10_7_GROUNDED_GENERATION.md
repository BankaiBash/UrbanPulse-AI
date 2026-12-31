# UrbanPulse AI — M10.7 Grounded Answer Generation Engine

**Document Status:** Complete & Verified (Generation Engine & Tests Only — No FastAPI Routes or React UI Yet)  
**Date:** 2026-12-30  
**Repository:** `BankaiBash/UrbanPulse-AI`  
**Branch:** `main`  
**Baseline Commit:** `807141b`  
**Upstream Docs:** `docs/M10_2_SYSTEM_SPECIFICATION.md`, `docs/M10_2_ARCHITECTURE.md`, `docs/M10_4_RETRIEVAL_REPORT.md`, `docs/M10_5_ANALYTICAL_TOOLS.md`, `docs/M10_6_ROUTING_ENGINE.md`

---

## 1. Architecture & Grounding Guarantee

M10.7 implements the **evidence assembly, provider-agnostic answer synthesis, post-generation `EvidenceValidator`, and honest fallback engine** connecting M10.4 retrieval, M10.5 analytical tools, and M10.6 routing into `UrbanPulseAssistantEngine`.

Core invariants:
1. **Evidence-Only Generation:** Every answer is synthesized strictly from an immutable `EvidenceBundle` built from verified M10.5 `ToolResult[]` and M10.4 `RetrievalResponse` passages.
2. **Explicit Epistemic Distinction:** Every response labels data types in plain language:
   - `REAL_OBSERVED` → *measured observations*
   - `MODEL_PREDICTED` → *model predictions*
   - `HISTORICAL_BACKTEST` → *historical backtest*
   - `RULE_BASED_INDEX` → *static rule-based index (not probability)*
   - `STATIC_INFRASTRUCTURE` → *static infrastructure data*
   - `MODEL_BASED_SENSITIVITY_ESTIMATE` → *non-causal scenario sensitivity estimate*
3. **Immutable Attribution:** `citations`, `provenance_badges`, `units`, `time_periods`, `conflicts`, `missing_notes`, `limitations`, and `ui_routes` are attached outside LLM prose so no model can erase them.
4. **Honest Fallback (Never Pretends an LLM Ran):** Whenever the configured LLM is unavailable, fails (timeout / HTTP error / malformed JSON), or fails `EvidenceValidator`, the engine degrades transparently to `DeterministicProvider` with `llm_used=False`, `fallback_used=True`, `executed_provider="deterministic"`, and an explicit `fallback_reason`.

---

## 2. Files Created / Updated

| Path | Role |
| --- | --- |
| `src/urbanpulse/assistant/generation_schemas.py` | `AssistantResponseStatus`, `ResponseVerbosity`, `ProviderId`, `Citation`, `ConflictNotice`, `EvidenceBundle`, `ProviderConfig` (`SecretStr`), `ProviderMeta`, `ValidationReport`, `GeneratedAnswer` |
| `src/urbanpulse/assistant/providers.py` | `LLMProvider` protocol, `DeterministicProvider` (`CONCISE` & `DETAILED` modes), and `httpx`-only adapters: `OllamaProvider`, `OpenAICompatibleProvider`, `GeminiProvider`, `AnthropicProvider` + `build_provider()` |
| `src/urbanpulse/assistant/validator.py` | `extract_authorized_numbers()` and `validate_answer()` (numeric grounding within rounding tolerance, forbidden claim scanner with negation awareness, cross-city misattribution check, attribution completeness) |
| `src/urbanpulse/assistant/generator.py` | `build_evidence_bundle()`, conflict detection (CAMS vs OpenAQ divergence, mixed tool availability, cross-source mean discrepancy), and `GroundedAnswerGenerator` |
| `src/urbanpulse/assistant/engine.py` | Unified `UrbanPulseAssistantEngine` facade (`ask()`, `from_workspace()`) |
| `src/urbanpulse/assistant/__init__.py` | Exported M10.7 public symbols alongside M10.3–M10.6 |
| `tests/test_m10_7_grounded_generation.py` | `6` test functions covering live concise/detailed evidence usage, missing & partial evidence, conflicting evidence, unsupported/ambiguous handling, fabricated numbers & forbidden claims, source attribution, and all 4 HTTP provider adapters + failure fallbacks |
| `docs/M10_7_GROUNDED_GENERATION.md` | This report |

---

## 3. Provider-Agnostic LLM Interface (`httpx`-Only, Zero New Dependencies)

| `ProviderId` | Endpoint | Auth | Notes |
| --- | --- | --- | --- |
| `deterministic` *(default)* | In-process Python templates | None | Zero cost, offline, `llm_used=False`, zero fabricated numbers |
| `ollama` | `POST {base_url}/api/chat` (`127.0.0.1:11434`) | None | Optional local CPU inference |
| `openai_compatible` | `POST {base_url}/chat/completions` | Optional `Bearer` (`SecretStr`) | OpenAI, Groq, OpenRouter, vLLM, LM Studio |
| `gemini` | `POST {base_url}/models/{model}:generateContent` | `x-goog-api-key` (`SecretStr`) | Google Gemini REST |
| `anthropic` | `POST {base_url}/v1/messages` | `x-api-key` (`SecretStr`) | Anthropic Messages REST |

---

## 4. `EvidenceValidator` & Fallback Semantics

| Condition | Action | `llm_used` | `fallback_used` | `fallback_reason` |
| --- | --- | --- | --- | --- |
| `provider_id == "deterministic"` | Template prose from `EvidenceBundle` | `false` | `false` | `null` |
| Provider `is_available() == False` | Deterministic fallback | `false` | `true` | `PROVIDER_UNAVAILABLE` |
| HTTP 5xx / timeout / empty / bad JSON | Deterministic fallback | `false` | `true` | `PROVIDER_ERROR` |
| Ungrounded number, forbidden claim, or cross-city error | Reject LLM text; emit deterministic fallback | `false` | `true` | `EVIDENCE_VALIDATION_FAILED` |
| Valid grounded LLM output | Emit validated LLM text + immutable provenance | `true` | `false` | `null` |

Checked forbidden claim classes (ignoring honest negations such as `"not a calibrated flood probability"` or `"not Kolkata"`):
- Non-negated flood probability claims
- Non-negated observed accident hotspot / crash count claims
- Non-negated causal proof claims (`causes a permanent`, `proves that ... causes`, `causally`)
- Non-negated live/real-time claims
- Cross-city misattribution (e.g., citing Kolkata as the subject of strictly `nyc` or `la` evidence)

---

## 5. Verification Results & Known Limitations

- `pytest tests/test_m10_3_knowledge_prep.py tests/test_m10_4_retrieval.py tests/test_m10_5_analytical_tools.py tests/test_m10_6_routing.py tests/test_m10_7_grounded_generation.py -v`: **`30 passed, 1 warning in 15.27s`** (pre-existing M8 HGB sklearn feature-name warning).
- `ruff check src backend tests`: **`All checks passed!`**
- `mypy src backend`: **`Success: no issues found in 149 source files`**
- `python -m pip check`: **`No broken requirements found.`**

### Known Limitations
1. **Regex-Based Claim & Numeric Validator:** Catches ungrounded numeric literals and explicit forbidden/causal/cross-city phrases reliably, but nuanced semantic paraphrasing errors inside a live LLM response would benefit from additional adversarial evaluation in the final M10 audit.
2. **Template Fact Extraction Coverage:** Concise deterministic templates cover the core M1–M9 tool schemas directly and fall back to compact scalar key/value formatting for auxiliary/stub payloads.
3. **No HTTP API or Frontend UI Yet:** `UrbanPulseAssistantEngine` is standalone and ready for FastAPI `/api/v1/assistant/*` and React UI integration in the next M10 stage.
