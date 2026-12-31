# UrbanPulse AI — Final Reproducibility & Technical Demo Guide

This guide covers fresh-clone setup, full verification commands, and a structured **5-minute technical demonstration** for recruiters and engineering reviewers.

---

## 1. Fresh-Clone Setup (Windows PowerShell)

```powershell
# 1. Clone & create Python 3.12+ virtual environment
git clone https://github.com/BankaiBash/UrbanPulse-AI.git
cd UrbanPulse-AI
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install locked Python & Node dependencies
python -m pip install -r requirements.txt
Copy-Item .env.example .env
Copy-Item frontend\.env.example frontend\.env
Set-Location frontend; npm ci; Set-Location ..
```

### Quick Verification (Works Immediately on a Fresh Clone Without Local Data)

```powershell
# Repository hygiene, secret scan, and GitHub Actions YAML validation
.\.venv\Scripts\python.exe scripts\ci_hygiene_check.py

# Static checks (0 errors expected)
.\.venv\Scripts\ruff.exe check src backend tests scripts/ci_hygiene_check.py scripts/mlops_*.py
.\.venv\Scripts\mypy.exe src backend
.\.venv\Scripts\pip.exe check

# Warehouse-independent backend & MLOps unit tests
.\.venv\Scripts\pytest.exe tests/unit tests/test_m11_2_experiment_tracking.py tests/test_m11_3_model_registry.py tests/test_m11_4_pipeline.py tests/test_m11_5_monitoring.py tests/test_m11_6_drift.py tests/test_m11_7_cicd.py tests/test_m11_8_deployment.py tests/test_m11_9_security_hardening.py -k "not real_workspace and not live_tracked and not live_evidence and not real_project and not kolkata_aq_8stage and not nyc_mta_verify and not import_representative and not real_batch" -q

# Frontend strict typecheck, Vitest suite, and Vite production build
Set-Location frontend; npm run typecheck; npm test; npm run build; Set-Location ..
```

---

## 2. Optional Full Data & Model Reconstruction

To populate the full ~820 MB local DuckDB warehouse and trained models from public sources, run the scripts documented in `README.md` (`run_pipeline.py`, `run_m1_2_ingestion.py`, `run_m1_3_geospatial.py`, `build_warehouse.py`, `run_m3_*`, `run_m6_2_acquire_kolkata_roads.py`, `run_m7_*`, `run_m8_2_transit_xai.py`, `build_m9_empirical_bounds.py`, `run_m10_3_knowledge_prep.py`), then verify MLOps integrity:

```powershell
.\.venv\Scripts\python.exe scripts\mlops_registry.py verify --all
.\.venv\Scripts\python.exe scripts\mlops_monitor.py run-batch
.\.venv\Scripts\python.exe scripts\mlops_drift.py run-suite
.\.venv\Scripts\python.exe scripts\run_m10_8_evaluation.py
.\.venv\Scripts\pytest.exe -q
```

---

## 3. Running Locally (Dev Mode)

**Terminal 1 — FastAPI Backend (`http://127.0.0.1:8000`):**
```powershell
$env:PYTHONPATH = "src;backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — React Dashboard (`http://127.0.0.1:5173`):**
```powershell
Set-Location frontend
npm run dev
```

*(For production-style containerized deployment with Nginx, read-only volume mounts, disabled `/docs`, and `X-Admin-API-Key` protection, follow `docs/M11_8_DEPLOYMENT.md`.)*

---

## 4. 5-Minute Recruiter / Technical Demo Walkthrough

1. **System Readiness & Epistemic Architecture (30 s):**
   - Open `http://127.0.0.1:8000/api/v1/ready` to show live DuckDB health, 3/3 model suites, 3/3 curated datasets, and zero config warnings (note that `/docs` auto-disables in `URBANPULSE_ENV=production`).
2. **Kolkata Geospatial, Flood & Road Exposure Integrity (60 s):**
   - Open `http://127.0.0.1:5173` → **Flood Susceptibility** (show 141 KMC wards & H3 Res 7/8 `RULE_BASED_INDEX` with explicit "not a flood probability" badge) and **Accident Intelligence** (show 33,881 real OSM road segments under `CASE_B_RELATIVE_ROAD_RISK` while `0` accident rows remain honestly `NULL`).
3. **Air Quality Ground-Truth Honesty (45 s):**
   - Open **AQ Forecasting** → show Kolkata CAMS forecasts + **M4.9 Ground-Truth Validation** comparing 13 real OpenAQ v3 stations against CAMS ~45 km gridded estimates.
4. **NYC MTA Transit Forecasting, XAI & What-If Scenarios (75 s):**
   - Open **Transit Intelligence** → switch horizons (`1h`–`24h`), inspect Saabas local feature contributions & global permutation importance, and switch to the **Kolkata GTFS** tab to show strict separation of static infrastructure (`0` ridership).
   - Open **Scenario Simulator** → apply a `+2°C` temperature perturbation on NYC MTA and highlight the `MODEL_BASED_SENSITIVITY_ESTIMATE` non-causal disclosure and OOD warning bounds.
5. **Grounded AI Urban Assistant & MLOps Rigor (90 s):**
   - Open **Urban Assistant** → ask `"Show average Kolkata temperature between 2024-05-01 and 2024-05-31"` (tool-backed numerical answer + source citations), then ask `"Predict Kolkata accident hotspots for tomorrow"` (honest refusal with `0%` hallucination).
   - In terminal, show `scripts/mlops_registry.py verify --all` (`111/111 OK`), `scripts/mlops_drift.py run-suite` (showing the large-$N$ practical effect-size guard keeping NYC ridership `stable`), and `.github/workflows/ci.yml`.
