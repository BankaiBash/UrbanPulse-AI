# M11.7 — CI/CD and Automated Quality Gates

**Status:** COMPLETE (Validated Locally; GitHub-Hosted Execution Pending Push)  
**Scope:** GitHub Actions pull-request quality gates, separate manual release dry-run validation (no automatic deployment), portable repository hygiene & secret scanning, and documented local equivalents.

---

## 1. Workflow Architecture

Two strictly separated GitHub Actions workflows live under `.github/workflows/`:

| Workflow | Trigger | Permissions | Purpose | Auto-Deploy? |
| --- | --- | --- | --- | :---: |
| `.github/workflows/ci.yml` | `pull_request` (`main`), `push` (`main`), `workflow_dispatch` | `contents: read` | Automated quality gates across repository hygiene, Python backend, and React frontend. | **No** |
| `.github/workflows/release-validation.yml` | `workflow_dispatch` only | `contents: read` | Manual release dry-run: dependency consistency, hygiene gate, and production frontend build. | **No** |

### Jobs in `.github/workflows/ci.yml`

1. **`repo-hygiene` (`ubuntu-latest`, Python 3.12):**
   - Runs `python scripts/ci_hygiene_check.py`.
   - Verifies zero forbidden tracked files (`.env*`, `*.duckdb`, `*.parquet`, `*.joblib`, `*.pbf`, `node_modules/`, `.venv/`, `artifacts/experiments|registry|pipelines|monitoring|drift/`).
   - Scans tracked text files for leaked secret patterns (PEM private keys, OpenAI/Anthropic keys, GitHub tokens, AWS keys, Google API keys) and hardcoded personal Windows paths.
   - Validates YAML syntax and `jobs` structure for all `.github/workflows/*.yml` files.
2. **`backend-quality` (`ubuntu-latest`, Python 3.12):**
   - Sets non-secret CI env vars (`URBANPULSE_ENV=ci`, `URBANPULSE_LOG_LEVEL=WARNING`, `URBANPULSE_LLM_PROVIDER=deterministic`, `PYTHONPATH=src:backend`).
   - Installs dependencies from `requirements.txt` with pip caching and runs `python -m pip check`.
   - Runs `ruff check src backend tests scripts/ci_hygiene_check.py scripts/mlops_*.py`.
   - Runs `mypy src backend`.
   - Runs warehouse-independent unit and MLOps tests (`pytest` filtered to exclude tests that require local gitignored DuckDB/Parquet/joblib artifacts).
   - Runs a live FastAPI `TestClient` smoke check against `GET /api/v1/health` (`HTTP 200`, `status == "ok"`).
3. **`frontend-quality` (`ubuntu-latest`, Node.js 20):**
   - Uses `npm ci` against `frontend/package-lock.json` for deterministic lockfile installs.
   - Runs `npm run typecheck` (`tsc --noEmit`), `npm test` (`vitest run`), and `npm run build` (`tsc && vite build`).
   - *Note on frontend linting:* `frontend/package.json` enforces strict TypeScript compilation (`tsc --noEmit`) rather than ESLint (ESLint is not installed in the repository).

### Security & Artifact Hygiene Guarantees

- Least-privilege `permissions: contents: read` on every workflow.
- Zero `upload-artifact` steps (never uploads private datasets, local DuckDB warehouses, or `.joblib` models).
- Zero automatic deployment steps in either workflow.
- No secrets printed to logs; CI runs with `URBANPULSE_LLM_PROVIDER=deterministic` and requires zero external API keys.
- Concurrency group cancels superseded PR runs (`cancel-in-progress: true`) to avoid wasteful CI minutes.

---

## 2. Local Equivalents (Windows PowerShell)

Every automated CI gate can be run locally before opening a pull request:

```powershell
# 1. Repository hygiene, secret scan, and workflow YAML validation
.\.venv\Scripts\python.exe scripts\ci_hygiene_check.py

# 2. Dependency consistency
.\.venv\Scripts\pip.exe check

# 3. Backend lint & static typecheck
.\.venv\Scripts\ruff.exe check src backend tests scripts/ci_hygiene_check.py scripts/mlops_*.py
.\.venv\Scripts\mypy.exe src backend

# 4. Warehouse-independent CI pytest subset
.\.venv\Scripts\pytest.exe tests/unit `
  tests/test_m10_4_retrieval.py `
  tests/test_m10_6_routing.py `
  tests/test_m10_7_grounded_generation.py `
  tests/test_m11_2_experiment_tracking.py `
  tests/test_m11_3_model_registry.py `
  tests/test_m11_4_pipeline.py `
  tests/test_m11_5_monitoring.py `
  tests/test_m11_6_drift.py `
  tests/test_m11_7_cicd.py `
  -k "not real_workspace and not live_tracked and not live_evidence and not real_project and not kolkata_aq_8stage and not nyc_mta_verify and not import_representative and not real_batch" `
  -q

# 5. FastAPI health smoke test
.\.venv\Scripts\python.exe -c "import sys; sys.path[:0]=['src','backend']; from fastapi.testclient import TestClient; from app.main import app; c=TestClient(app); r=c.get('/api/v1/health'); assert r.status_code==200; print(r.json())"

# 6. Frontend strict typecheck, Vitest suite, and Vite production build
Set-Location frontend
npm run typecheck
npm test
npm run build
Set-Location ..
```

---

## 3. Local Validation Results vs GitHub-Hosted Verification

### Verified Locally

| Gate | Command / Test | Result |
| --- | --- | --- |
| Hygiene & Secret Scan | `python scripts/ci_hygiene_check.py` | **PASS** (`437` tracked files checked, `2` workflows validated, `0` forbidden/secret/path/YAML errors) |
| Workflow Schema & Policy Tests | `pytest tests/test_m11_7_cicd.py -v` | **PASS** (`3/3` passed) |
| Dependency Consistency | `pip check` | **PASS** (`No broken requirements found`) |
| Backend Lint | `ruff check src backend tests scripts/ci_hygiene_check.py scripts/mlops_*.py` | **PASS** (`All checks passed`) |
| Backend Typecheck | `mypy src backend` | **PASS** (`Success: no issues found in 168 source files`) |
| Backend CI Pytest Filter | `pytest ... -k "..." -q` | **PASS** (`164+` warehouse-independent tests passed; `0` failures) |
| FastAPI Health Smoke | `GET /api/v1/health` via `TestClient` | **PASS** (`HTTP 200`, `{"status": "ok", ...}`) |
| Frontend Typecheck | `npm run typecheck` | **PASS** (`0` TypeScript errors) |
| Frontend Unit/UI Tests | `npm test` | **PASS** (`9` files, `33/33` tests passed) |
| Frontend Production Build | `npm run build` | **PASS** (`2213` modules transformed, built cleanly) |

### Requires GitHub-Hosted Execution (Cannot Be Proven Locally)

- Actual execution on GitHub-hosted `ubuntu-latest` runners with Python `3.12` and Node `20`.
- `actions/checkout@v4`, `actions/setup-python@v5` pip cache, and `actions/setup-node@v4` npm cache behavior.
- Fresh-clone verification confirming zero hidden reliance on local gitignored `data/` or `artifacts/` files.
- GitHub repository branch-protection rule enforcement on `main`.
