# UrbanPulse AI — M11.1 MLOps Feasibility and Architecture Audit

**Document Status:** Read-Only Feasibility & Architecture Audit (No Implementation Started)  
**Date:** 2026-12-30  
**Repository Baseline Commit:** `807141b` *(plus uncommitted, audited M10.1–M10.12 working tree)*  
**Target Environment:** Windows 11 local development (Python `3.13.6`, `requires-python >=3.12`, Node.js `v25.9.0`, CPU-first, zero GPU)

---

## 1. Executive Summary

UrbanPulse AI already possesses unusually strong **engineering hygiene** for a research/portfolio platform: deterministic random seeds (`seed=42`), SHA-256 dataset & model checksums, strict read-only DuckDB serving, structured JSON logging with `run_id` and secret redaction, `314` passing Pytest tests, `33` passing Vitest tests, clean Ruff/MyPy/`tsc`, and `108` persisted scikit-learn `.joblib` models (`101.76 MB`).

However, from a formal **MLOps lifecycle** standpoint, the repository operates at **Maturity Level ~1.5 (Ad-hoc / Script-Driven Reproducible ML)**. There is **zero** CI/CD workflow, **zero** containerization, **zero** automated scheduling/orchestration, **zero** unified model registry or promotion/rollback mechanism, **zero** live drift or model-performance monitoring, and **zero** Prometheus/metrics endpoint. Placeholder directories (`.github/workflows/`, `infra/docker/`, `infra/postgres/`, `configs/models/`, `artifacts/mlruns/`) exist solely as empty `.gitkeep` stubs.

**Recommendation:** Adopt a **lightweight, CPU-first, zero-heavy-infra MLOps stack** anchored around the existing Python/FastAPI/DuckDB/React codebase:
- **Unified SQLite/JSON Model Registry + Promotion & Rollback CLI** (or optional local **MLflow** file/SQLite backend if UI experiment browsing is desired — **never** PostgreSQL/Docker-mandatory for dev).
- **GitHub Actions CI/CD** (free, zero local overhead, runs Ruff, MyPy, Pytest, `tsc`, Vitest, `vite build`, secret/hygiene scan, and optional Docker image build).
- **Docker + Docker Compose** (single-host API + static frontend build via Nginx/Vite, with mounted read-only `data/` and `artifacts/` volumes — **no Kubernetes, no Kafka, no Airflow**).
- **Pure-Python / SciPy Statistical Drift & Data Quality Monitoring** (PSI, KS test, Wasserstein distance, missingness & schema-contract checks stored in DuckDB/JSON — **no heavy Spark/Great Expectations/Evidently daemon**).
- **Lightweight Prometheus-style `/metrics` endpoint** (or OpenTelemetry-ready counters using the already-installed `opentelemetry-api` + optional `prometheus_client`) plus enhanced `/ready` & `/live` probes.

---

## 2. Verified Current-State Inventory (As Inspected)

### 2.1 Artifacts, Warehouse & Infrastructure Footprint

| Asset | Actual Verified State | Size / Count |
|---|---|---|
| **Persisted ML Models (`artifacts/models/`)** | `108` `.joblib` files across **4 separate directory layouts** (`m3_4_baselines`: `3` LR models; `m3_5_advanced`: `6` HGB/RF; `kolkata_air_quality_cams/m4_5_advanced/models`: `72` Ridge/RF/HGB; `air_quality_observations/m4_5_advanced/models`: `12` PM2.5; `transit`: `15` Ridge/RF/HGB) | **`101.76 MB`** total |
| **Reports & Figures (`artifacts/reports/`)** | JSON evaluation reports + PNG figures across `accidents`, `air_quality`, `assistant`, `flood`, `geospatial`, `ingestion`, `pipelines`, `simulation`, `transit` | `46` files (`~2.6 MB`) |
| **Local Data Lake (`data/`)** | `raw` (`32` files, `400.08 MB`), `processed` (`24` files, `71.18 MB`), `curated` (`71` files, `710.50 MB`), `warehouses` (`2` files, `3.26 MB`), `cache` (`4` files, `0.81 MB`) | **`1,185.83 MB` (~1.16 GB)** |
| **DuckDB Warehouse (`urbanpulse.duckdb`)** | `61` tables/views; metadata tables: `dataset_registry` (`9` rows), `ingestion_runs` (`2` rows), `data_quality_results` (`9` rows), plus M3-only `traffic_{dataset_registry,feature_runs,preprocessing_runs,quality_reports}` | `3.26 MB` |
| **Training & Pipeline Scripts (`scripts/`)** | `30` standalone Python CLI scripts (`run_m1_*` through `run_m10_*`, `run_pipeline.py`, `build_warehouse.py`, `build_m9_empirical_bounds.py`) | Manual execution only |
| **Backend API (`backend/app/`)** | FastAPI `0.168.4`, Uvicorn `0.58.0`, **`96` route-method pairs** across `13` routers, `10` service modules, `GET /api/v1/health` (`duckdb_ok`), structured JSON logger (`src/urbanpulse/common/logging_utils.py`) | Single-process local |
| **Frontend (`frontend/`)** | React `18.3.1`, TypeScript `5.6.3`, Vite `5.4.11`, Vitest `2.1.8`, `14` pages, `9` test files (`33` tests) | Static SPA build (`dist/`) |
| **Locking & Packaging** | `pyproject.toml`, `requirements.txt`, `requirements-lock.txt` (`58` lines), `frontend/package-lock.json` | No `Dockerfile`, no `.dockerignore` |
| **Placeholder Directories** | `.github/workflows/.gitkeep`, `infra/docker/.gitkeep`, `infra/postgres/.gitkeep`, `configs/models/.gitkeep`, `artifacts/mlruns/.gitkeep` | **All empty stubs** |
| **Installed MLOps Packages** | `joblib 1.6.0`, `opentelemetry-api 1.46.2` *(transitive)*; **NONE** of `mlflow`, `dvc`, `optuna`, `evidently`, `prometheus_client`, `prefect`, `dagster`, `apscheduler`, `pandera`, `great_expectations`, `skops`, `slowapi`, `redis`, `sentry_sdk`, `structlog` | Minimal footprint |

### 2.2 Critical Real Defects Uncovered During M11.1 Audit

1. **Test-suite side effect mutates live model artifacts:** `tests/integration/test_m4_5_aq_advanced_warehouse.py` (line 13) invokes `run_m4_advanced_models(root=root)` directly against the live repo root, **re-training and overwriting all 72 `kolkata_air_quality_cams` `.joblib` models, `model_registry.json`, and `test_predictions.parquet` on every `pytest` run** (confirmed by `generated_at_utc: 2026-12-30T10:33:12Z`).
2. **Non-portable absolute host path in M3 metadata:** `artifacts/models/traffic/metr_la/m3_5_advanced/advanced_evaluation_report.json` stores `artifact_path` as an **absolute host filesystem path** (`Path(p).is_absolute() == True`), breaking artifact portability across machines and Docker containers.
3. **Inconsistent model registries & missing checksums on M3 baselines:**
   - **M3 (`m3_5_advanced`)**: sidecar `.sha256` files + `advanced_evaluation_report.json` (no `model_registry.json`).
   - **M3 (`m3_4_baselines`)**: `3` `linear_regression_*.joblib` files have **NO `.sha256` sidecar** and load with `trusted_sha_required=False`.
   - **M4 (`m4_5_advanced`)**: `model_registry.json` (`model_sha256` dict, `source_sha256`, `bundle_sha256`, `model_version="m4_5_aq_v1"`).
   - **M7 (`transit`)**: `model_registry.json` (`models[]` list with `sha256`, `train_samples`, `training_seconds` — **no `source_sha256`, no `model_version`, no promotion stage**).
4. **Inconsistent model caching across services:** `traffic_service.py` uses an **unbounded** `_MODEL_CACHE` dict keyed by `(resolved_path, mtime_ns)`, `aq_forecast_service.py` uses `@lru_cache(maxsize=72)` keyed by `(path, sha256)`, and `transit_service.py` uses bounded `lru_cache` with SHA-256 verification before `joblib.load`.
5. **Stale documentation/registry drift:** Earlier reports cited `93` models (`6 + 72 + 15`), overlooking the `12` `air_quality_observations` models and `3` `m3_4_baselines` `.joblib` models (`108` total on disk). Also `dataset_registry` in DuckDB only tracks `9` core M1/M2 datasets, while M3–M7 maintain separate tables or file manifests.

---

## 3. Current MLOps Maturity Assessment (Google MLOps Levels 0–2 Scale)

| # | Capability | Current State | Maturity | Gap Summary |
|---|---|---|---|---|
| 1 | **Experiment tracking** | Ad-hoc per-module JSON reports (`advanced_evaluation_report.json`, `m7_4_evaluation_report.json`); empty `artifacts/mlruns/`. | **Level 0–1 (Ad-hoc)** | No cross-run comparison UI/query layer, no immutable run history (overwritten on rerun). |
| 2 | **Model versioning** | Hardcoded stage strings (`m4_5_aq_v1`, `m7_4_*`); filenames overwritten in place. | **Level 0–1** | No immutable `v1/v2/...` artifact layout or semver/hash version IDs. |
| 3 | **Model registry** | 3 incompatible JSON/sidecar conventions; zero lifecycle stages (`candidate` / `staging` / `production` / `archived`). | **Level 1 (Fragmented)** | Needs one unified registry schema + loader across M3/M4/M7. |
| 4 | **Dataset versioning** | SHA-256 hashes in manifests & `source_sha256` fields; `data/` gitignored (`1.16 GB`). | **Level 1 (Local only)** | No remote object storage/checksum-verified snapshot restore or DVC-style pointer files. |
| 5 | **Reproducible training** | Fixed seeds (`42`), chronological splits, `requirements-lock.txt`, CLI runners. | **Level 1–2 (Strong locally)** | Broken across machines by absolute paths in M3 report, test-time artifact overwrite in M4.5, and missing `Dockerfile`. |
| 6 | **Automated model evaluation** | Module scripts evaluate held-out test sets and compare vs baselines; M10.8 has 36-case gate. | **Level 1 (Manual trigger)** | Not wired to CI or promotion gates (auto-reject regression vs champion). |
| 7 | **Pipeline orchestration** | 30 standalone CLI scripts run manually in sequence. | **Level 0** | No DAG runner, dependency graph, retry policy, or scheduled refresh. |
| 8 | **Data quality monitoring** | Strong ingestion-time validation + `data_quality_results` (`9` rows) + M2.6 profiler. | **Level 1 (Batch/M1–M2)** | Only covers batch ingestion; no unified schema/freshness/missingness monitor across M3–M7 & M10. |
| 9 | **Model performance monitoring** | Offline held-out test evaluation only. | **Level 0** | Zero rolling/realized error tracking when new ground truth arrives (e.g., OpenAQ vs CAMS). |
| 10 | **Data & concept drift** | None (M9 has train-only quantile OOD warnings per request, not longitudinal drift). | **Level 0** | No PSI/KS/Wasserstein drift detector comparing new windows to training reference baselines. |
| 11 | **API monitoring** | Structured `http_request` JSON log per request with `duration_ms` & `status_code`; basic `/api/v1/health`. | **Level 0–1** | No Prometheus `/metrics` endpoint, latency histograms, error-rate counters, `/live` vs `/ready` separation, or model-cache hit metrics. |
| 12 | **Logging & observability** | Clean `JsonFormatter` + `ContextVar` `run_id` + secret redaction (`logging_utils.py`); metadata-only M10 logs. | **Level 1–2 (Strong baseline)** | Stdout-only (no log rotation/aggregation config, no request tracing export, no alerting). |
| 13 | **CI/CD** | `.github/workflows/` empty (`.gitkeep` only). | **Level 0** | No automated PR checks for Ruff, MyPy, Pytest, `tsc`, Vitest, `vite build`, or secret scans. |
| 14 | **Deployment architecture** | Manual two-terminal Windows `uvicorn --reload` + `vite dev`. `infra/docker/` empty. | **Level 0** | No `Dockerfile`, `docker-compose.yml`, non-root runtime user, production ASGI config, or Nginx SPA container. |
| 15 | **Rollback strategies** | None (retraining overwrites `.joblib` files in place). | **Level 0** | Zero immutable backup versions, atomic symlink/manifest pointer flip, or smoke-tested rollback command. |

**Overall Maturity:** **Level 1 (Early / Fragmented MLOps)** — excellent scientific & data-engineering rigor on disk, minimal automated operationalization.

---

## 4. Tool & Library Comparison

Evaluated strictly against UrbanPulse AI's constraints: **Windows 11 dev**, **CPU-only**, **`1.16 GB` data / `102 MB` models**, **solo/small-team maintenance**, **open-source**, and **existing Python 3.12+/FastAPI/DuckDB/React stack**.

| Domain | Option | Fit | Windows Dev | Resources (RAM/Disk) | Maint. Burden | License | Recommendation |
|---|---|---|---|---|---|---|---|
| **Experiment Tracking & Registry** | **Unified JSON + SQLite Registry (`src/urbanpulse/mlops/`)** | High (matches M3–M10 style) | Excellent | Negligible (`<5 MB`) | Very low | In-repo MIT | **Primary Recommended** (zero extra server, atomic promotion/rollback) |
| | **MLflow (local SQLite + file store)** | High (industry standard UI) | Good (SQLite URI works; minor Windows path quirks) | Low–Med (`~300–500 MB` RAM for UI server; heavy dependency tree) | Medium | Apache 2.0 | **Optional add-on** (`pip install mlflow` as optional extra `[mlops]`, never mandatory runtime dep) |
| | Weights & Biases / Neptune | Low | Good | Cloud-hosted | Low | Proprietary / Freemium | **Reject** (external SaaS lock-in, conflicts with offline-first design) |
| **Dataset Versioning** | **SHA-256 Manifests + Snapshot CLI (current + hardened)** | High | Excellent | Negligible | Very low | In-repo MIT | **Primary Recommended** for local single-host repo |
| | **DVC (local/S3/GDrive remote)** | Good | Good | Low (`~100 MB` pkg) | Medium | Apache 2.0 | **Optional future** if multi-collaborator binary data sharing is needed (`1.16 GB` fits Git-free remote easily) |
| | Git LFS | Low | Good | Quotas / repo bloat | Low | Open | **Reject** (GitHub LFS free tier is `1 GB` storage/bandwidth — smaller than `1.16 GB` `data/`) |
| **Orchestration** | **Lightweight Python DAG Runner (`src/urbanpulse/mlops/pipeline.py`) + OS Task Scheduler / GitHub Actions cron** | High | Excellent | Negligible | Very low | In-repo MIT | **Primary Recommended** |
| | **Prefect (self-hosted local)** | Good | Good | Med (`~400–800 MB` RAM) | Medium | Apache 2.0 | **Optional future** only if continuous scheduled ingestion/retraining scales up |
| | Apache Airflow / Dagster | Very low | **Poor** (Airflow unsupported natively on Windows without WSL2/Docker) | High (`2–4+ GB` RAM, Postgres/scheduler/webserver) | High | Apache 2.0 | **Reject** (heavily over-engineered for 30 batch scripts) |
| **Data Quality & Drift** | **Pure Python + SciPy (`KS`, `PSI`, `Wasserstein`, schema/null contracts)** | Very high (`scipy`, `numpy`, `pandas` already installed!) | Excellent | Negligible (`0` new deps) | Very low | In-repo MIT | **Primary Recommended** |
| | Evidently AI | Medium | Good | Med–High (many transitive deps, heavy HTML reports) | Medium | Apache 2.0 | **Reject for core** (duplicates SciPy stats & React dashboard; heavy dependency churn) |
| | Great Expectations | Low | Fair | High (`~200+ MB` deps, verbose YAML suites) | High | Apache 2.0 | **Reject** (overkill over existing Pydantic + DuckDB checks) |
| **Model Serialization Security** | **SHA-256 Verified `joblib` (existing) + `skops` (optional)** | High | Excellent | Negligible | Low | BSD / MIT | **Keep SHA-256 `joblib`**, add mandatory checksums to M3 baselines; consider `skops` later if loading external models |
| **API Metrics & Observability** | **`prometheus_client` (`/metrics` endpoint) + existing `JsonFormatter`** | Very high | Excellent | Negligible (`<5 MB`) | Very low | Apache 2.0 | **Primary Recommended** |
| | OpenTelemetry SDK + Collector + Grafana/Loki/Tempo | Low (for solo/local) | Good | High (`1.5–3 GB` RAM stack) | High | Apache 2.0 | **Reject as mandatory**; keep `opentelemetry-api` hooks optional for cloud deployment |
| **CI/CD** | **GitHub Actions (`.github/workflows/`)** | Very high | N/A (runs on GitHub Ubuntu/Windows runners) | `0` local RAM | Low | Free for public repos | **Primary Recommended** |
| **Deployment** | **Docker + Docker Compose (Backend + Nginx Frontend, read-only volume mounts)** | Very high | Good (Docker Desktop / WSL2) | Low (`~512 MB–1.5 GB` container RAM) | Low | Apache 2.0 | **Primary Recommended** |
| | Kubernetes / Helm / Kubeflow | Very low | Poor locally | Very high (`4–16+ GB` RAM) | Very high | Apache 2.0 | **Reject** (zero justification for single-node CPU-first app) |
| **Distributed Rate Limiting (M10.11 follow-up)** | Keep bounded in-memory limiter for single-worker; optional **Redis** sidecar for multi-worker | Medium | Good (Docker) | Low (`~50 MB` RAM) | Low–Med | BSD / RSALv2 | **Optional** profile inside Compose only when `workers > 1` |

---

## 5. Proposed Lightweight MLOps Architecture

```mermaid
flowchart TB
    subgraph CI["A. CI/CD — GitHub Actions (.github/workflows/)"]
        GH_PR["ci.yml (on push / PR)<br/>Ruff · MyPy · Pytest (unit + isolated)<br/>tsc · Vitest · vite build · Secret/Path Scan"]
        GH_DK["docker.yml (on tag / main)<br/>Build & smoke-test API + Web images"]
    end

    subgraph CORE["B. In-Repo Lightweight MLOps Layer (src/urbanpulse/mlops/)"]
        REG["Unified Model Registry (registry.json + SQLite index)<br/>Immutable versions · SHA-256 · source_sha256<br/>Stages: candidate -> staging -> production -> archived"]
        EVAL["Automated Evaluation & Promotion Gate<br/>Champion vs Challenger RMSE/MAE + persistence floor<br/>Blocks regression & enforces split/leakage checks"]
        DRIFT["Data Quality & Drift Monitor (SciPy/NumPy)<br/>PSI · KS-test · Wasserstein · Null/Schema contracts<br/>Baseline snapshots + longitudinal history JSON/DuckDB"]
        PIPE["DAG Runner & Rollback CLI (scripts/mlops_cli.py)<br/>Resumable steps · run manifest · atomic pointer swap"]
    end

    subgraph RUN["C. Hardened Runtime (Docker Compose / Local Windows)"]
        API["FastAPI + Uvicorn (non-root)<br/>/health · /live · /ready · /metrics (Prometheus)<br/>Unified SHA-256 ModelLoader (bounded LRU)<br/>Structured JSON Logs (run_id, redacted)"]
        WEB["React Production Build (Nginx)<br/>SPA fallback + /api proxy<br/>(+ optional MLOps Health/Drift view)"]
        VOL["Mounted Volumes (no baking 1.2 GB into image)<br/>data/ (ro for API) · artifacts/models/ (ro for API)"]
    end

    GH_PR --> GH_DK
    PIPE --> REG
    PIPE --> EVAL --> REG
    DRIFT --> VOL
    REG -->|"atomic production pointer"| API
    VOL --> API
    WEB -->|"HTTP /api/v1"| API
```

### Key Design Principles
1. **Zero mandatory external daemons for local Windows development:** Every MLOps primitive runs cleanly inside `.venv` on Windows 11 with existing dependencies (plus at most `prometheus_client` as a tiny ~30 KB optional/runtime dependency).
2. **One unified registry contract across M3, M4, and M7:** Normalizes all `108` `.joblib` models behind a single Pydantic schema (`model_id`, `module`, `version`, `stage`, `relative_artifact_path`, `sha256`, `dataset_fingerprint_sha256`, `feature_schema_version`, `train_split_window`, `metrics`, `promoted_at_utc`, `previous_production_version`), fixing M3's absolute-path bug and adding checksums to M3's `3` baseline models.
3. **Immutable artifacts & atomic rollback:** Training writes to `artifacts/models/<domain>/<version_id>/` (never overwrites `production` in place). Promotion validates SHA-256 + champion-vs-challenger gate + smoke-predict check, then atomically updates the `production` pointer via write-temp-then-`os.replace`. Rollback restores `previous_production_version` in `< 1 s`.
4. **Zero-downtime read-only warehouse safety:** Serving API mounts `data/` and `artifacts/models/` read-only; batch ingestion/training pipelines write to staged snapshots and refresh DuckDB atomically.
5. **Opt-in MLflow profile (`pyproject.toml` `[project.optional-dependencies] mlops`):** Not required for CI, Docker, or core usage; keeps core install fast and lightweight.

---

## 6. Infrastructure Requirements

| Environment | CPU | RAM | Disk | OS / Runtime | Network |
|---|---|---|---|---|---|
| **Local Windows Dev (Current + M11 Core)** | 4+ cores (CPU-only) | `8 GB` min (`16 GB` recommended for M3/M7 full-cohort training) | `~5 GB` free (`1.16 GB` data + `102 MB` models + `.venv` + `node_modules`) | Windows 11, Python `3.12+`, Node.js `20+` | Optional (offline inference & M10 deterministic default) |
| **Single-Host Docker Deployment** | 2–4 vCPUs | `2–4 GB` RAM (`~512 MB` idle API + `~100 MB` Nginx + headroom for sklearn/DuckDB queries) | `~4–6 GB` (images ~`1–1.5 GB` + mounted `data/` & `artifacts/`) | Linux container (`python:3.12-slim` + `nginx:alpine`) | Outbound only if fetching live external feeds or Tier 2 LLM |
| **GitHub Actions CI** | Hosted `2`-vCPU runner | Hosted `7 GB` RAM | Hosted `14 GB` SSD | `ubuntu-latest` (unit/static/frontend/docker) | Standard package install (no live external API keys required) |
| **Optional Multi-Worker / Redis / MLflow** | 4 vCPUs | `+1 GB` RAM | `+1 GB` disk | Compose optional `--profile monitoring` / `--profile mlops` | Internal Docker bridge network |

*No GPU is required anywhere in M1–M11.*

---

## 7. Risk Register

| ID | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| **R1** | **CI tests fail without `1.16 GB` gitignored `data/` & `102 MB` models** | High | High | Split Pytest into `-m "not warehouse"` (runs on fresh clone in CI with synthetic fixtures) vs `-m warehouse` (runs locally / nightly when data is mounted). |
| **R2** | **Non-isolated test overwrites live M4.5 models (`test_m4_5_aq_advanced_warehouse.py`)** | **Confirmed Active** | High | Fix immediately in M11.2 by redirecting test output to `tmp_path` (or making it read-only like M3/M7 tests). |
| **R3** | **Absolute host paths in M3 evaluation report break Docker & cross-machine loading** | **Confirmed Active** | High | Store repo-relative POSIX paths inside unified registry (`artifacts/models/...`) and resolve via `repo_root` at runtime. |
| **R4** | **Pickle / `joblib` deserialization supply-chain risk** | Medium | Critical | Enforce SHA-256 verification for **all** `108` `.joblib` models (including M3's `3` linear baseline models), mount `artifacts/` read-only, never load user-uploaded binaries. |
| **R5** | **DuckDB single-writer locking during concurrent API + batch refresh** | Medium | Medium | Serve API strictly `read_only=True`; write new warehouse to `urbanpulse.duckdb.staging` and atomically swap during maintenance/refresh (or retry with brief backoff). |
| **R6** | **Heavyweight MLOps stack bloat on Windows** | Medium | Medium | Avoid Airflow, Kubeflow, Kubernetes, Great Expectations, and mandatory MLflow/Postgres servers; use optional Compose profiles only. |
| **R7** | **M10 single-process rate limiter & unauthenticated API exposed publicly** | Medium | High | Keep default binding `127.0.0.1`; document reverse-proxy TLS + Auth/RBAC + optional Redis rate limiter prerequisite before any internet exposure. |
| **R8** | **Uncontrolled retraining degrades live performance (e.g., M4 AQ 21/24 tasks where baselines win)** | High | Medium | Automated promotion gate compares challenger vs champion AND persistence/naive baselines; never auto-promote without passing gate. |
| **R9** | **Silent data/concept drift (e.g., OpenAQ/CAMS seasonal shift, DST gaps)** | High | Medium | Longitudinal PSI/KS drift checks against train-only reference profiles; flag drift visibly without coercing missing/DST hours to zero. |
| **R10** | **Secret leakage in Docker layers or CI logs** | Low | Critical | Strict `.dockerignore` excluding `.env`, `data/`, `artifacts/`, `.git/`, `node_modules/`; pass secrets only at runtime via env vars; run CI secret/path scan. |

---

## 8. Recommended Implementation Sequence (M11.2–M11.8)

| Phase | Scope | Key Deliverables | Risk / Effort |
|---|---|---|---|
| **M11.2 — Foundations, Defect Fixes & Unified Registry** | Fix `test_m4_5_aq_advanced_warehouse.py` artifact mutation; normalize M3 absolute paths to repo-relative POSIX; add SHA-256 sidecars to M3's 3 linear baselines; build `src/urbanpulse/mlops/registry.py` + Pydantic schema unifying all `108` models with stages (`candidate`/`staging`/`production`/`archived`), atomic promote/rollback CLI, and bounded unified `ModelLoader`. | `src/urbanpulse/mlops/{schemas,registry,loader}.py`, `scripts/mlops_registry.py`, fixed M4.5 test, unit tests | Low / Medium |
| **M11.3 — Experiment Tracking, Versioning & Automated Evaluation Gate** | Immutable versioned run directories, run-comparison metadata ledger (SQLite/JSON; optional `[mlops]` MLflow adapter hook), dataset-fingerprint snapshots, and automated champion-vs-challenger evaluation gate enforcing baseline beats & leakage checks. | `src/urbanpulse/mlops/{tracking,eval_gate,dataset_versioning}.py`, tests | Low / Medium |
| **M11.4 — Pipeline Orchestration & Monitoring (Drift + Quality)** | Lightweight Python DAG runner with retries/resumability across M1–M10 steps; pure-Python SciPy data-quality & drift engine (`PSI`, `KS`, `Wasserstein`, schema/null contracts, rolling realized-error tracking for M4.9 OpenAQ vs CAMS). | `src/urbanpulse/mlops/{pipeline,monitoring,drift}.py`, `scripts/mlops_monitor.py`, tests | Low / Medium |
| **M11.5 — API Observability & Metrics** | Add `/api/v1/health/live`, `/api/v1/health/ready`, Prometheus `/metrics` (`prometheus_client` — request count/latency histogram by route & status, M10 rate-limit hits, model cache hits/misses, inference latency), and read-only `/api/v1/mlops/*` summary endpoints (registry, latest drift/quality, runs). | `backend/app/api/mlops.py`, `backend/app/core/metrics.py`, API tests | Low |
| **M11.6 — Containerization & Deployment Blueprint** | Production multi-stage `Dockerfile.backend` (`python:3.12-slim`, non-root user), `Dockerfile.frontend` (`node:20-alpine` → `nginx:alpine`), `.dockerignore`, `docker-compose.yml` (ro mounts for `data/` & `artifacts/`), optional `--profile mlops` / `--profile redis` overrides, and Windows/Linux deployment guide. | `infra/docker/{Dockerfile.backend,Dockerfile.frontend,nginx.conf,docker-compose.yml}`, `.dockerignore` | Medium |
| **M11.7 — GitHub Actions CI/CD** | `.github/workflows/ci.yml` (Ruff, MyPy, unit Pytest without `1.16 GB` data, `tsc`, Vitest, `vite build`, secret/personal-path hygiene check) and `.github/workflows/docker.yml` (image build & `/health/live` smoke test). Add `warehouse` pytest marker in `pyproject.toml`. | `.github/workflows/{ci,docker}.yml`, `pyproject.toml` markers | Low |
| **M11.8 — Rollback Verification, MLOps Audit & Final Gate** | Run real promote → degrade → rollback drill on an isolated copy; verify zero regression across all M1–M10 tests, CI-equivalent offline checks, Docker smoke test (if Docker available locally), and produce `docs/M11_FINAL_COMPLETION_REPORT.md` + updated README. | Drill script/tests, `docs/M11_FINAL_COMPLETION_REPORT.md`, README update | Low |

---

## 9. Explicit Non-Goals (Out of Scope Without New Justification)
- Kubernetes, Helm, Kubeflow, Ray, Apache Spark, Kafka, or Apache Airflow.
- Mandatory cloud GPU pipelines or deep-learning serving frameworks (Triton/TorchServe).
- Mandatory managed SaaS trackers (W&B, Neptune, Datadog) or always-on Postgres/Grafana stacks on local Windows dev machines.
- Automatic unreviewed promotion of retrained models directly into `production`.
