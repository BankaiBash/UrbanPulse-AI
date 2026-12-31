# M11.8 — Production Deployment Architecture and Implementation

**Status:** CONFIGURED & LOCALLY VALIDATED (Not Live-Deployed — No Authorized Cloud Account/Credentials Configured)  
**Scope:** Production-safe backend hardening, liveness/readiness probes, multi-stage Dockerfiles, Nginx reverse proxy, production Compose orchestration, secret-injection templates, and documented manual deployment & rollback procedures.

---

## 1. Architecture Decision Based on Actual Application Requirements

Inspection of the live UrbanPulse AI codebase and local data footprint established the following concrete runtime constraints:

| Component | Observed Footprint / Requirement | Architectural Consequence |
| --- | --- | --- |
| **Backend (`FastAPI` + `Uvicorn`)** | Python `3.12+`, `duckdb`, `geopandas`, `shapely`, `rasterio`, `pyproj`, `h3`, `scikit-learn`, `scipy` (native C/GDAL/GEOS/PROJ dependencies). | **Containerized long-running server** (`Dockerfile.backend`); unsuitable for stateless serverless functions due to native geospatial binaries, cold-start model loading, and local DuckDB/Parquet access. |
| **Warehouse (`DuckDB` + `Parquet`)** | `data/warehouses/urbanpulse.duckdb` (`3.26 MB`) + `data/curated/` (`710.5 MB`). Opened `read_only=True` per request. | Mount external persistent volume read-only at `/app/data:ro`; never bake private datasets into Docker image layers. |
| **Trained Models & Reports** | `artifacts/models/` (`101.76 MB`, `108` `.joblib` + `.sha256` sidecars) + `artifacts/reports/` (`3.32 MB`). | Mount read-only at `/app/artifacts/models:ro` and `/app/artifacts/reports:ro`. Missing optional models degrade gracefully rather than crashing startup. |
| **Frontend (`React` + `Vite`)** | Static SPA (`dist/` ~`980 KB` JS/CSS across code-split chunks) calling `VITE_API_BASE_URL` (default `/api/v1`). | Multi-stage `Dockerfile.frontend` (`node:20-alpine` → `nginx:1.27-alpine`) serving static assets and proxying `/api/` to `backend:8000`; alternatively deployable as static files to any CDN/static host. |
| **Total Persistent Storage** | ~`820 MB` curated data + models (`2 GB`–`5 GB` volume recommended for headroom). | Single modest persistent disk / host volume; zero external managed database server required. |

---

## 2. Production Hardening Implemented in Application Code

### Dev vs Production Separation (`backend/app/core/settings.py`)

- `URBANPULSE_ENV=production` automatically sets `is_production = True` and disables interactive debug interfaces (`docs_enabled = False` → `/docs`, `/redoc`, and `/openapi.json` return `HTTP 404` unless explicitly overridden with `URBANPULSE_ENABLE_DOCS=true`).
- All storage roots (`URBANPULSE_DATA_*`, `URBANPULSE_DUCKDB_PATH`, `URBANPULSE_MODELS_DIR`, `URBANPULSE_REPORTS_DIR`) are environment-driven with zero hardcoded personal paths.
- `ensure_directories()` tolerates read-only volume mounts (`OSError` caught safely when running with `:ro` mounts in production).
- `validate_runtime_config()` audits production posture (flags wildcard `*` or `localhost` CORS, enabled OpenAPI docs in production, `DEBUG` logging in production, or remote LLM providers missing `URBANPULSE_LLM_API_KEY`).

### Health, Readiness & Security Headers (`backend/app/api/config.py`, `backend/app/main.py`)

- **Liveness (`GET /api/v1/health`):** Backward-compatible `HTTP 200` liveness probe returning `status`, `service`, `version`, `environment`, `default_city`, and `duckdb_ok`.
- **Readiness (`GET /api/v1/ready`):** Validates DuckDB connectivity, optional model availability (`traffic`, `air_quality`, `transit`), optional curated datasets (`kolkata_weather`, `kolkata_air_quality`, `nyc_mta_transit`), LLM provider readiness, `docs_enabled`, and `config_warnings` — without exposing filesystem paths or secrets:
  - `200 ready` — DuckDB healthy and all optional model suites present.
  - `200 degraded` — Optional models/datasets absent and `URBANPULSE_REQUIRE_DUCKDB_ON_READINESS=false` (default), allowing graceful degraded operation.
  - `503 not_ready` — `URBANPULSE_REQUIRE_DUCKDB_ON_READINESS=true` and DuckDB is unreachable.
- **Startup Validation:** `lifespan()` runs `compute_readiness()` and emits a structured JSON `api_startup` log event recording readiness status and warning count.
- **Security Headers:** Every response carries `X-Request-ID`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: strict-origin-when-cross-origin`.

---

## 3. Deployment Artifacts Created

| Artifact | Purpose |
| --- | --- |
| `Dockerfile.backend` | Multi-stage `python:3.12-slim` image, compiles wheels, runs as non-root `urbanpulse` user, disables OpenAPI docs by default, `HEALTHCHECK` against `/api/v1/health`, Uvicorn with `--proxy-headers`. |
| `Dockerfile.frontend` | Multi-stage `node:20-alpine` (`npm ci && npm run typecheck && npm run build`) → `nginx:1.27-alpine` with `HEALTHCHECK` on `/healthz`. |
| `deploy/nginx.conf` | Nginx config on port `8080`, `server_tokens off`, gzip, security headers, 30-day immutable asset caching, `/api/` reverse proxy to `backend:8000`, SPA fallback. |
| `docker-compose.prod.yml` | Production-style composition with resource limits (`backend`: `2.0 CPU / 2G RAM`; `frontend`: `0.5 CPU / 256M RAM`), healthchecks, `depends_on: service_healthy`, read-only `./data` and `./artifacts` volume mounts, and `.env.production` injection. |
| `.dockerignore` | Excludes `.git`, `.env*`, `.venv`, `node_modules`, `data/*`, `artifacts/*`, `*.duckdb`, `*.parquet`, `*.joblib`, `*.pbf` so images never leak secrets or private datasets. |
| `.env.production.example` | Production environment template (strict CORS placeholder, `URBANPULSE_ENV=production`, `URBANPULSE_ENABLE_DOCS=false`, deterministic LLM default, blank secret placeholders). |
| `tests/test_m11_8_deployment.py` | Automated tests for dev/prod separation, `/docs` 404 in production, security headers, `/api/v1/ready` degraded vs `503` modes, and Dockerfile/Compose/`.dockerignore` security hygiene. |

---

## 4. What Was Deployed vs Configured

- **Configured & Locally Verified:**
  - All backend production hardening (`settings.py`, `config.py`, `main.py`, `security.py`, `/api/v1/ready`) tested live with FastAPI `TestClient` (`4/4` tests in `tests/test_m11_8_deployment.py` + `4/4` in `tests/test_m11_9_security_hardening.py`, Ruff `0`, MyPy `0`, `ci_hygiene_check.py` `PASS`).
  - Live `/api/v1/ready` probe verified against local workspace: `HTTP 200` (`status: "ready"`, `duckdb_ok: true`, `models_available: {traffic: true, air_quality: true, transit: true}`, `optional_datasets_available: {kolkata_weather: true, kolkata_air_quality: true, nyc_mta_transit: true}`).
  - Production operational auth (`URBANPULSE_ADMIN_API_KEY` fail-closed in production), global rate limiting (`URBANPULSE_GLOBAL_RATE_LIMIT_PER_MINUTE`), and JSON payload cap (`URBANPULSE_MAX_REQUEST_BODY_BYTES`) wired into `.env.production.example` and verified (see `docs/M11_9_PRODUCTION_HARDENING.md`).
  - Dockerfiles, Nginx config, Compose YAML, `.dockerignore`, and `.env.production.example` authored and structurally validated.
- **Not Live-Deployed (Honest Status):**
  - No cloud hosting CLI (`vercel`, `flyctl`, `railway`, `render`) or authorized production server credentials are configured in this environment.
  - Local Docker Engine image build/run was not executed as a live deployment; container builds and cloud deployment must be executed manually on an authorized host using the exact steps below.

---

## 5. Manual Deployment & Rollback Procedure

### A. Self-Hosted / VM Deployment (Docker Compose)

1. Provision a Linux host with Docker Engine + Compose v2 (`>= 2 vCPU`, `>= 4 GB RAM`, `>= 5 GB` disk) and place verified `data/` and `artifacts/` directories on the persistent disk.
2. Create `.env.production` from `.env.production.example` (never commit it) and set:
   - `URBANPULSE_CORS_ORIGINS=["https://your-domain.example.com"]`
   - `URBANPULSE_REQUIRE_DUCKDB_ON_READINESS=true` (when full warehouse is mounted)
   - `OPENAQ_API_KEY` / `URBANPULSE_LLM_API_KEY` via host secret manager (optional; leave blank for offline deterministic mode).
3. Tag and deploy an immutable release image:
   ```bash
   export URBANPULSE_IMAGE_TAG=$(git rev-parse --short HEAD)
   docker compose -f docker-compose.prod.yml --env-file .env.production build
   docker compose -f docker-compose.prod.yml --env-file .env.production up -d
   ```
4. Verify post-deploy health & readiness:
   ```bash
   curl -fsS http://127.0.0.1:8080/healthz
   curl -fsS http://127.0.0.1:8080/api/v1/health
   curl -fsS http://127.0.0.1:8080/api/v1/ready
   # Confirm interactive docs are disabled (expect 404):
   curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/docs
   ```
5. Terminate TLS in front of port `8080` using Caddy, Traefik, Nginx, or a cloud load balancer.

### B. Rollback Procedure

Because images are tagged by Git SHA (`URBANPULSE_IMAGE_TAG`) and data/models are mounted read-only:

1. Identify the last known-good image tag (e.g., `PREV_TAG=<previous_git_sha>`).
2. Roll back containers without modifying data volumes:
   ```bash
   export URBANPULSE_IMAGE_TAG=<previous_git_sha>
   docker compose -f docker-compose.prod.yml --env-file .env.production up -d --no-build
   ```
3. Re-verify `GET /api/v1/ready` returns `HTTP 200` (`status: ready`).
4. If a model artifact update caused an issue, roll back the model version in the local M11.3 registry (`scripts/mlops_registry.py rollback ...`) and restart the backend container (`docker compose -f docker-compose.prod.yml restart backend`).
