# M11.9 — Production Security, Reliability and Observability Audit

**Status:** COMPLETE (Hardened & Locally Verified; No Regulatory Certification Claimed)  
**Scope:** Threat model, security & reliability audit across 15 domains, implemented backend protections, dependency assessment, backup/recovery procedures, and automated security test suite.

> **Epistemic Disclaimer:** This audit documents concrete engineering controls verified by automated tests in the current repository. It is **not** a third-party penetration test, SOC 2 / ISO 27001 / GDPR compliance certification, or a guarantee of absolute security.

---

## 1. Threat Model (STRIDE Summary)

| Threat Category | Attack Vector in UrbanPulse AI | Mitigations Implemented | Residual Risk |
| --- | --- | --- | --- |
| **Spoofing / Unauthorized Ops** | Unauthenticated calls to `POST /api/v1/datasets/{id}/run` or `/upload` triggering external fetches or disk writes. | `require_admin_access()` (`backend/app/core/security.py`): constant-time `hmac.compare_digest` check on `X-Admin-API-Key`; fails closed (`HTTP 403`) in production if `URBANPULSE_ADMIN_API_KEY` is unset. | Single shared admin key; multi-user RBAC / OAuth2 is not implemented. |
| **Tampering (Model Artifacts)** | Maliciously modified `.joblib` pickle file achieving arbitrary code execution during `joblib.load()`. | `safe_load_verified_joblib()` enforces path containment inside `allowed_root` and verifies SHA-256 checksum **before** deserialization; M7/M8/M11.3 registries store SHA-256 hashes; production mounts `/app/artifacts/models:ro`. | Relies on integrity of the mounted `model_registry.json` / `.sha256` sidecars on the host volume. |
| **Information Disclosure** | Secret leaks in logs/errors, exposed `/docs`/`/openapi.json` in production, or tracked `.env` files. | `JsonFormatter` + `redact_secret_text()` scrub both credential keys and embedded token patterns (`Bearer`, `sk-...`, `ghp_...`, `AKIA...`, `AIza...`, PEM keys); production disables `/docs`, `/redoc`, `/openapi.json`; `ci_hygiene_check.py` blocks tracked secrets & personal paths; unhandled errors return sanitized `500` JSON without stack traces. | Application-level logs must still be stored with restricted host permissions. |
| **Denial of Service (Resource Exhaustion)** | Oversized JSON payloads, request floods, or runaway assistant tool execution. | Global middleware enforces `URBANPULSE_MAX_REQUEST_BODY_BYTES` (`1 MB`, `413 PayloadTooLarge`), upload cap (`25 MB`), per-IP sliding-window rate limit (`URBANPULSE_GLOBAL_RATE_LIMIT_PER_MINUTE`, `429` + `Retry-After`, exempting `/api/v1/health` & `/api/v1/ready`), M10 assistant concurrency/timeout caps, and Docker memory/CPU limits. | In-memory rate limiter is per-worker; edge/WAF rate limiting is recommended in front of Nginx for distributed DDoS. |
| **Injection (SQL / Prompt)** | SQL injection against DuckDB or prompt injection via retrieved documents in M10. | All DuckDB connections open `read_only=True` with parameterized queries (`?`); M10 enforces allowlisted tool routing outside the LLM and sanitizes untrusted retrieved text (`M10.11`). | New SQL queries added in future modules must continue using parameterized bindings. |

---

## 2. Audit Matrix Across All 15 Domains

| Domain | Status | Evidence / Control |
| --- | --- | --- |
| 1. Authentication & Authorization | **Hardened** | `require_admin_access` protects `POST /api/v1/datasets/{id}/run` & `/upload` (fail-closed `403` in prod without key, `401` on invalid key). Read-only analytics routes remain public by design. |
| 2. API Security | **Hardened** | Production disables `/docs`, `/redoc`, `/openapi.json`; strict CORS config warnings; `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy` headers on all responses; Nginx `server_tokens off`. |
| 3. Secret Management | **Verified** | Zero secrets in tracked files (`scripts/ci_hygiene_check.py`); `SecretStr` in `AppSettings`; `.env*` excluded by `.gitignore` and `.dockerignore`. |
| 4. Input Validation | **Verified** | Typed Pydantic request/response schemas across all 13 routers; date/parameter/upload extension validation; upload 25 MB cap + JSON 1 MB cap. |
| 5. Rate Limiting | **Hardened** | Global `SlidingWindowRateLimiter` (`180/min` default, `429` + `Retry-After`, health/readiness exempt) + M10 assistant-specific rate & concurrency limiters. |
| 6. Dependency Vulnerabilities | **Partial (Offline)** | `pip check` clean (`0` broken requirements); versions constrained in `pyproject.toml` & `requirements.txt`; `frontend/package-lock.json` locked (`npm ci`). **Limitation:** Live CVE lookup (`pip-audit`, `npm audit`, GitHub Dependabot) requires internet/GitHub-hosted access and was not executed offline. |
| 7. Database Access | **Verified** | DuckDB opened `read_only=True` across all API routes (`backend/app/db/duckdb_client.py`); containerized volume mounted `:ro`. |
| 8. Model Artifact Integrity | **Hardened** | `safe_load_verified_joblib()` + M11.3 `ModelRegistry.verify_artifact()` (`111/111` verified SHA-256 checksums) + read-only container mount. |
| 9. Logging & Observability | **Hardened** | Structured single-line JSON logs with `X-Request-ID` / `run_id`, latency `duration_ms`, startup dependency summary, and key + value secret redaction (`logging_utils.py`). |
| 10. Error Handling | **Hardened** | Global exception handler logs `error_type` and returns sanitized JSON `500` without stack traces; `pipeline.py` `502` sanitized to prevent internal exception leakage. |
| 11. Health & Readiness | **Verified** | Separate `GET /api/v1/health` (liveness) and `GET /api/v1/ready` (readiness with `200 ready` / `200 degraded` / `503 not_ready` semantics). |
| 12. Resource Exhaustion | **Hardened** | Request body limits (`1 MB` JSON / `25 MB` upload), rate limiting, assistant timeouts (`10s` tool / `25s` request), Docker resource caps (`2G` backend, `256M` frontend). |
| 13. Deployment Config | **Verified** | Non-root container user (`urbanpulse`), read-only data/model mounts, `.dockerignore` excludes secrets/data/models (`M11.8`). |
| 14. Backup & Recovery | **Documented** | See Section 3 below (DuckDB/Parquet/model snapshots, checksum verification, Git-SHA container rollback). |
| 15. Monitoring & Alerting | **Implemented** | M11.5 batch data-quality & model-performance monitoring + M11.6 drift detection with SQLite/JSON history (`artifacts/monitoring/`, `artifacts/drift/`). External alerting webhooks (PagerDuty/Slack) require host infrastructure. |

---

## 3. Backup, Recovery & Incident Runbook

### What Requires Backup (Only ~820 MB Persistent State)
1. `data/warehouses/urbanpulse.duckdb` (`3.26 MB`) and `data/curated/` (`710.5 MB`) — reproducible from `scripts/run_*.py` (note: OpenAQ requires `OPENAQ_API_KEY`; Geofabrik OSM PBF is ~237 MB).
2. `artifacts/models/` (`101.76 MB`) and `artifacts/registry/` — reproducible via M3/M4/M7 training scripts + `scripts/mlops_registry.py sync`.
3. `artifacts/experiments/`, `artifacts/monitoring/`, `artifacts/drift/` — historical MLOps SQLite/JSON audit logs.

### Snapshot & Recovery Procedure
- **Backup (offline/quiesced copy):** Archive `data/warehouses`, `data/curated`, `artifacts/models`, and `artifacts/registry` to versioned encrypted object storage with SHA-256 manifest.
- **Recovery:**
  1. Restore the verified archive to the host volume.
  2. Run `python scripts/mlops_registry.py verify` to confirm 100% SHA-256 model integrity before starting the API.
  3. Start containers pinned to a known-good Git SHA (`URBANPULSE_IMAGE_TAG=<sha>`).
  4. Confirm `GET /api/v1/ready` returns `HTTP 200` (`status: ready`).
- **Secret Compromise Response:** Rotate `URBANPULSE_ADMIN_API_KEY`, `OPENAQ_API_KEY`, or `URBANPULSE_LLM_API_KEY` in the host secret manager and restart the backend container (`docker compose -f docker-compose.prod.yml restart backend`); no image rebuild is needed because secrets are never baked into images.

---

## 4. Security & Reliability Test Verification

Automated suite: `tests/test_m11_9_security_hardening.py` (also wired into `.github/workflows/ci.yml`):

1. `test_log_redacts_keys_and_embedded_secret_values` — Verifies key-based AND regex-based redaction of `Bearer`, `sk-proj-...`, `ghp_...`, and `AKIA...` tokens.
2. `test_protected_pipeline_endpoints_fail_closed_in_production_and_enforce_admin_key` — Verifies `403` fail-closed in production without key, `401` on missing/wrong `X-Admin-API-Key`, and normal routing with valid key.
3. `test_global_rate_limiting_and_payload_size_guards` — Verifies `413 PayloadTooLarge`, `429 RateLimitExceeded` with `Retry-After`, sliding-window recovery, and probe exemption for `/api/v1/health` and `/api/v1/ready`.
4. `test_safe_model_loader_enforces_path_containment_and_sha256` — Verifies valid checksum load, rejection of tampered `.joblib` before deserialization, and rejection of path traversal outside `allowed_root`.
