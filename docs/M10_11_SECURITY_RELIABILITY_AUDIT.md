# M10.11 — Security, Reliability, and Performance Hardening Audit

> **Honest Scope Statement:** This audit documents deterministic defense-in-depth hardening implemented and verified across Module 10 (Urban Intelligence Assistant). **Passing automated tests does NOT prove that the system is completely secure or impenetrable.** Novel, obfuscated, encoded, or multi-step adversarial attacks, operational misconfigurations, and external-provider behaviors remain active risks documented explicitly in Section 5.

## 1. Executive Summary

- **Baseline commit:** `807141b` (working tree uncommitted; no new Python or npm dependencies added).
- **Protected scope:** All M1–M9 modules, DuckDB warehouse data, trained model artifacts, `.env`, `.gitignore`, and `pyproject.toml` were left untouched.
- **Key M10.11 additions:**
  - Centralized security primitives in `src/urbanpulse/assistant/security.py` (`redact_sensitive_text`, `contains_injection_attempt`, `sanitize_untrusted_text`, `enforce_response_size_limit`).
  - Raw-query and **history-turn** prompt-injection / role-spoofing blocking before routing (`src/urbanpulse/assistant/router.py`, `backend/app/services/assistant_service.py`).
  - **Untrusted retrieved document sanitization** (control chars, `<script>`/`<iframe>`, indirect injection directives, secret/path redaction) and explicit `<UNTRUSTED_EVIDENCE_DATA>...</UNTRUSTED_EVIDENCE_DATA>` prompt delimitation (`src/urbanpulse/assistant/generator.py`, `src/urbanpulse/assistant/providers.py`).
  - **Runtime embedding outage degradation** in `src/urbanpulse/assistant/retrieval.py` (catches exceptions from both `is_available()` and `embed_texts()` and falls back transparently to `hybrid_lexical_rerank` / `lexical_only`).
  - **Defense-in-depth secret/path redaction and response-size capping** across `generator.py`, `tools.py`, `providers.py`, `engine.py`, and `backend/app/api/assistant.py`.
  - **Per-client sliding-window rate limiter** (`SlidingWindowRateLimiter`, bounded to 1,024 client buckets with oldest-idle eviction) enforcing configurable `URBANPULSE_ASSISTANT_RATE_LIMIT_PER_MINUTE` (default `60`) with HTTP `429` (`ASSISTANT_RATE_LIMITED`) and `Retry-After` header.
  - **Dedicated 27-test security & reliability suite** (`tests/test_m10_11_security_hardening.py`).

## 2. Threat Model

### 2.1 Protected Assets
1. **Analytical Warehouse Integrity:** `data/warehouses/urbanpulse.duckdb` and curated Parquet files (must remain strictly read-only for the assistant).
2. **Trained Model Artifacts:** 93 persisted model artifacts with SHA-256 registry integrity checks.
3. **Secrets & Host Privacy:** `.env`, `OPENAQ_API_KEY`, `URBANPULSE_LLM_API_KEY`, provider tokens, and local OS user home paths.
4. **Scientific / Epistemic Integrity:** Preventing fabricated numbers, live-feed claims, Kolkata traffic/ridership hallucinations, flood probabilities, or accident-hotspot claims.
5. **Service Availability & Cost:** Bounding CPU, thread usage, request/response size, tool iterations, and per-client request frequency.

### 2.2 Trust Boundaries
```text
[Client HTTP Request: query, history, context_state]  <-- UNTRUSTED
        |
        v  (Boundary 1: Pydantic schemas, rate limiter, history/query security gates)
[FastAPI /api/v1/assistant/* & IntentRouter]          <-- AUTHORIZATION & POLICY (NO LLM)
        |
        +--> [KnowledgeRetriever / Docs Corpus]       <-- Boundary 2: UNTRUSTED content
        |          |  (sanitized & delimited before synthesis)
        |          v
        +--> [ToolExecutor / Read-Only DuckDB]        <-- Boundary 3: Strict allowlist + ? params
        |
        v
[GroundedAnswerGenerator / Optional Tier 2 LLM]       <-- Boundary 4: External provider (opt-in)
        |
        v  (EvidenceValidator + redact_sensitive_text + max_answer_chars cap)
[Sanitized JSON Response]
```

### 2.3 Adversary Profiles
- **Unauthenticated local/network caller:** Submits direct prompt injections, role-spoofing tokens, history-smuggled overrides, raw SQL payloads, oversized bodies, or rapid request floods.
- **Poisoned documentation contributor:** Injects indirect prompt-injection directives, HTML/script tags, or leaked credentials into an indexed markdown/JSON file.
- **Degraded/compromised upstream dependency:** External LLM API returns 5xx/timeouts or hallucinated prose; embedding backend crashes mid-request; DuckDB file is missing or unreadable; downstream exception strings include secrets or local paths.

## 3. Controls Matrix (15 Investigation Areas)

| # | Area (OWASP LLM / STRIDE) | Controls & Enforcement Location | Status |
|---|---|---|---|
| 1 | **Prompt injection — direct & history** (LLM01 / Elevation) | `contains_injection_attempt()` scans raw `query` (before normalization) and all client-supplied `history` turns in `IntentRouter.route()`, `IntentRouter.check_history_safety()`, and `assistant_service.handle_query()`. Blocks role tokens (`<\|im_start\|>`, `<<SYS>>`, `### SYSTEM:`), overrides (`ignore/disregard/forget previous`), policy bypasses, and prompt-exfil phrases deterministically before any retrieval or tool call. | Hardened & Tested |
| 2 | **Malicious retrieved documents** (LLM01 / Tampering) | `sanitize_untrusted_text()` strips control chars, `<script>`/`<iframe>`/`javascript:`, redacts secrets/paths, and replaces imperative injection segments with `[untrusted directive removed]`. `build_evidence_bundle()` records a neutralization note in `limitations`. `providers.py` wraps JSON evidence in `<UNTRUSTED_EVIDENCE_DATA>...</UNTRUSTED_EVIDENCE_DATA>` with explicit system instructions forbidding execution of embedded directives. | Hardened & Tested |
| 3 | **Unauthorized tool calls** (LLM06 / Elevation) | Zero LLM tool selection; deterministic `IntentRouter` + allowlist `AnalyticalToolRegistry` (14 read-only tools) + pre-execution Pydantic validation (`extra="forbid"`). Unregistered tools return `ToolStatus.UNSUPPORTED` (`UNKNOWN_TOOL`). | Enforced & Tested |
| 4 | **SQL injection** (Tampering / Info Disc.) | Zero raw-SQL tool exposed. `warehouse_queries.py` enforces `read_only=True` DuckDB connections, parameterized `?` bindings, `APPROVED_WAREHOUSE_VIEWS`, and `DENYLISTED_WAREHOUSE_VIEWS`. `router.py` blocks SQL keywords and `; --`. | Enforced & Tested |
| 5 | **Excessively expensive queries** (LLM10 / DoS) | `AssistantQueryRequest` caps `query <= 1000`, `history <= 6` turns / `8000` chars; `ToolExecutor` enforces `tool_timeout_seconds` (`10.0s` API default) and `max_calls_per_turn = 3`; `assistant_service` enforces `request_timeout_seconds` (`25.0s`) and `max_concurrent_requests = 8` (`BoundedSemaphore`). | Enforced & Tested |
| 6 | **Excessive tool loops** (LLM06 / DoS) | Single-pass `RoutingOrchestrator` has no feedback/retry loop, deduplicates repeated `(tool_name, sorted_arguments)` signatures, and caps execution at `max_tool_calls = 3` (`loop_prevented=True`). | Enforced & Tested |
| 7 | **Oversized requests & responses** (LLM10 / DoS) | Request validation returns HTTP `422`. `enforce_response_size_limit()` and `GroundedAnswerGenerator(max_answer_chars=...)` bound responses to `URBANPULSE_ASSISTANT_MAX_RESPONSE_CHARS` (default `8000`, range `500..32000`) and disclose truncation in `limitations`. | Hardened & Tested |
| 8 | **Sensitive info & path leakage** (LLM02 / Info Disc.) | `redact_sensitive_text()` scrubs PEM keys, `sk-...`, `gh[pousr]_...`, `AKIA...`, `AIza...`, `Bearer`/`Basic` tokens, explicit `*_API_KEY`/`PASSWORD`/`SECRET_KEY` assignments, Windows `X:\Users\...`, and POSIX `/Users/...` or `/home/...` paths. Applied to final answers, refusal/clarification/unavailable branches, `missing_notes`, tool error messages, HTTP error details, and `ProviderError` messages. | Hardened & Tested |
| 9 | **Cross-conversation leakage** (Info Disc.) | Assistant engine and FastAPI service are strictly stateless: zero server-side conversation memory or shared mutable user context. Verified with 6 concurrent alternating NYC and Kolkata requests. | Verified & Tested |
| 10 | **Untrusted source content** (LLM01 / Tampering) | Retrieved titles, headings, and excerpts are treated as untrusted data (sanitized, redacted, length-capped to 500 chars, and delimited inside `<UNTRUSTED_EVIDENCE_DATA>`). `citations` preserve source attribution without raw HTML/script payloads. | Hardened & Tested |
| 11 | **LLM provider outages** (Availability) | Default provider is offline `DeterministicProvider`. Optional HTTP providers enforce timeouts and raise `ProviderError`; `GroundedAnswerGenerator` degrades cleanly to `DeterministicProvider` (`llm_used=False`, `fallback_used=True`, `fallback_reason="PROVIDER_ERROR"`). | Enforced & Tested |
| 12 | **Embedding provider outages** (Availability) | `KnowledgeRetriever.embeddings_available` catches `is_available()` errors. `KnowledgeRetriever.search()` wraps `_score_dense()` in `try/except Exception` and degrades transparently to `hybrid_lexical_rerank` (`retrieval_mode="lexical_only"`, `embeddings_available=False`, `fallback_used=True`, warning emitted) while still returning valid lexical hits. | Hardened & Tested |
| 13 | **Database outages** (Availability) | Missing/unreadable DuckDB files return `ToolStatus.UNAVAILABLE` / `AssistantResponseStatus.UNAVAILABLE` (or `PARTIAL_DATA` if documentation hits remain), with zero unhandled 500 tracebacks and zero leaked filesystem paths. | Enforced & Tested |
| 14 | **Rate limiting & abuse** (LLM10 / DoS) | Thread-safe `SlidingWindowRateLimiter` keyed by `client_id` enforces `URBANPULSE_ASSISTANT_RATE_LIMIT_PER_MINUTE` (default `60`, range `1..600`, max `1024` bounded buckets with oldest-idle eviction). Returns HTTP `429` (`ASSISTANT_RATE_LIMITED`) with `Retry-After` header. | Hardened & Tested |
| 15 | **Logging & observability** (Repudiation / Privacy) | `assistant_service.py` emits structured operational metadata only (`request_id`, `trace_id`, `intent`, `status`, `provider_id`, `llm_used`, `fallback_used`, `tools_invoked`, `duration_ms`, `rule_matched`, truncated SHA-256 `client_hash`). Never logs raw `query`, `history`, API keys, or raw client IP. Verified via `caplog`. | Enforced & Tested |

### 3.1 Compliance With the 10 Mandatory Requirements
1. Retrieved content treated as untrusted data — `sanitize_untrusted_text()` + `build_evidence_bundle()`.
2. Instructions separated from evidence — `<UNTRUSTED_EVIDENCE_DATA>` tags + hardened `_SYSTEM_INSTRUCTION`.
3. Authorization enforced outside the LLM — deterministic `IntentRouter` and `assistant_service` history gate.
4. Restricted database access — `read_only=True`, `?` parameterized queries, approved/denylisted view sets, zero raw SQL.
5. Every tool argument validated — Pydantic `extra="forbid"` schemas verified both pre-execution and inside `ToolExecutor`.
6. Execution and response limits set — timeouts, concurrency semaphore, batch/loop caps, rate limiter, `max_answer_chars`.
7. No unnecessary sensitive conversation storage — stateless API; client supplies bounded history (max 6 turns / 8,000 chars).
8. No secrets in logs or errors — metadata-only logging + `redact_sensitive_text()` across error paths.
9. Graceful fallback mechanisms — deterministic LLM fallback, lexical retrieval fallback, unavailable DB/artifact handling.
10. Existing API reliability preserved — zero breaking changes to M1–M9 or M10.3–M10.10 contracts (`314/314` tests pass).

## 4. Verification Results

All checks ran locally in Windows PowerShell using the repository `.venv` (no network calls, no external LLM invoked):

| Check | Command | Observed Result |
|---|---|---|
| M10.11 Security & Reliability Suite | `.\.venv\Scripts\pytest.exe tests/test_m10_11_security_hardening.py -v` | Covered inside full suite (`27/27` passed) |
| Full Backend Regression Suite (M1–M10.11) | `.\.venv\Scripts\pytest.exe -q` | **`314 passed, 16 warnings in 196.03s`** (0 failures; previous baseline was `287 passed`, +`27` new M10.11 tests) |
| Linting | `.\.venv\Scripts\ruff.exe check src backend tests scripts/run_m10_*.py` | **`All checks passed!`** |
| Static Type Checking | `.\.venv\Scripts\mypy.exe src backend` | **`Success: no issues found in 154 source files`** |
| Dependency Integrity | `.\.venv\Scripts\pip.exe check` | **`No broken requirements found.`** |
| M10.8 Grounding & Hallucination Benchmark Re-verification | `.\.venv\Scripts\python.exe scripts/run_m10_8_evaluation.py` | **`overall_verdict: PASS`** (`12/12` thresholds, `0` pre-integration failures, `36` cases; `latency_mean_ms: 110.27`, `latency_p50_ms: 25.09`, `latency_p95_ms: 438.79 <= 2500.0`) |

> Note: The 16 warnings in `pytest -q` are pre-existing upstream deprecations/warnings (`StarletteDeprecationWarning` for `httpx`, scikit-learn feature-name warning on `HistGradientBoostingRegressor`, and `Pandas4Warning` for `Series.dt.dayofweek` in M7.3/M7.4). None originate from M10.11 code.

## 5. Remaining Risks, Limitations & Production Prerequisites

The following risks are **NOT** eliminated by M10.11 and must be addressed before exposing UrbanPulse AI beyond a trusted local workstation:

1. **No authentication, tenant isolation, or RBAC:** The local single-user API does not verify user identity or API keys. `client_id` relies on direct socket peer IP (`request.client.host`), which can be collapsed behind an unconfigured reverse proxy or bypassed by distributed clients.
2. **Single-process in-memory rate limiter:** `SlidingWindowRateLimiter` protects a single Uvicorn worker process only. Multi-worker or horizontally scaled deployments require a shared backing store (e.g., Redis) or edge/API-gateway rate limiting.
3. **Evasion limits of regex-based detection and redaction:** `contains_injection_attempt()`, `sanitize_untrusted_text()`, and `redact_sensitive_text()` catch common patterns deterministically, but can be evaded by novel phrasing, character obfuscation, homoglyphs, Base64/hex encoding, multilingual prompts, or non-standard secret formats.
4. **Non-preemptive Python thread timeouts:** `ThreadPoolExecutor` timeouts bound HTTP response latency for the caller, but Python cannot forcibly terminate a blocked native C/DuckDB call already running in a worker thread. Under sustained slow native calls, orphaned threads can still consume memory/CPU until they exit naturally.
5. **External Tier 2 LLM privacy & semantic risks (when opted in):** When `URBANPULSE_LLM_PROVIDER` is changed from `deterministic` to an external hosted provider, compacted evidence payloads leave the local machine. While numeric/forbidden-claim validation (`EvidenceValidator`) checks outputs, subtle non-numeric semantic distortions remain possible. Live external-LLM evaluations were skipped (`SKIPPED_EXTERNAL_LLM_UNAVAILABLE`) because no external provider is configured.
6. **No fuzzing or independent penetration test:** No automated adversarial fuzzing campaign, DAST scan, or third-party penetration test has been executed against the application.
