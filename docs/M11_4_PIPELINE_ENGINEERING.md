# UrbanPulse AI — M11.4 Automated ML Pipeline Engineering

**Status:** Complete (verified locally; no commits or pushes performed)  
**Date:** 2026-12-30  
**Builds on:** [M11.1 Feasibility Report](M11_1_FEASIBILITY_REPORT.md) · [M11.2 Experiment Tracking](M11_2_EXPERIMENT_TRACKING.md) · [M11.3 Model Registry](M11_3_MODEL_REGISTRY.md)

---

## 1. Architecture Overview

Implemented a lightweight, zero-daemon, Windows-native **DAG Pipeline Runner** (`src/urbanpulse/mlops/pipeline.py`) with two representative **8-stage** UrbanPulse pipelines (`src/urbanpulse/mlops/pipelines.py`):

```mermaid
flowchart LR
    S1["1. data_validation<br/>(schema, nulls, SHA-256)"] --> S2["2. data_preparation<br/>(sorted snapshot, dedup)"]
    S2 --> S3["3. feature_engineering<br/>(chronological, zero-leakage)"]
    S3 --> S4["4. training<br/>(seed=42, CPU-only)"]
    S4 --> S5["5. validation<br/>(val RMSE selection)"]
    S5 --> S6["6. evaluation<br/>(untouched test vs baselines)"]
    S6 --> S7["7. artifact_generation<br/>(joblib + .sha256 verify)"]
    S7 --> S8["8. registry_integration<br/>(ExperimentTracker + ModelRegistry<br/>status=experimental ONLY)"]
```

### Core Engine Modules
- [pipeline_schemas.py](../src/urbanpulse/mlops/pipeline_schemas.py) — Strict Pydantic v2 models (`StageStatus`, `StageResult`, `PipelineConfig`, `PipelineRunReport`).
- [pipeline.py](../src/urbanpulse/mlops/pipeline.py) — `MLPipelineRunner` + `resolve_execution_order()` (Kahn's topological sort with deterministic tie-breaking, duplicate/missing-dep/cycle detection):
  - **Hard isolation guardrail:** Refuses any `run_dir` inside live `artifacts/models/` (`PermissionError`).
  - **Safe reruns:** Rejects duplicate `run_id` manifests (`FileExistsError`); every run writes into `artifacts/pipelines/<pipeline_name>/<run_id>/`.
  - **Intermediate validation:** Any `False` entry in `validation_checks` fails the stage cleanly.
  - **Upstream failure propagation:** Transitive downstream stages are marked `skipped_upstream_failed`; independent branches continue.
  - **Structured JSON logging & secret redaction:** Reuses `urbanpulse.common.logging_utils` with `run_id` bound via `ContextVar` and sanitizes stage errors/outputs via `sanitize_tracking_payload` / `redact_tracking_string`.
  - **Tamper-evidenced manifest:** Writes `pipeline_manifest.json` atomically (`os.replace`) with canonical `manifest_sha256` on both pass and fail.
- [pipelines.py](../src/urbanpulse/mlops/pipelines.py) — Two representative 8-stage pipelines:
  1. **`kolkata_aq_pm25_1h` (live end-to-end training):** Reuses M4 `build_aq_feature_splits`, `_build_estimator`, `compute_aq_metrics`, `predict_baselines_for_split`, and `save_trusted_aq_model`. Enforces zero temporal overlap (`max(train_ts) < min(val_ts)` and `max(val_ts) < min(test_ts)`), evaluates against all 3 causal baselines, writes SHA-256-verified `.joblib` binaries inside `run_dir/07_artifacts/`, logs to `ExperimentTracker`, and registers all 3 models into `ModelRegistry` strictly as **`experimental`** (never auto-promoted).
  2. **`nyc_mta_1h_verify` (non-retraining verification DAG):** Proves the same 8-stage DAG spans M7 without unnecessarily retraining 2.3M-row NYC MTA models (`retrained: false`). Verifies curated Parquet hashes, 38-feature schema hash, val/test metrics, binary SHA-256 checksums, and registry entries.
- [scripts/mlops_pipeline.py](../scripts/mlops_pipeline.py) — CLI (`run-aq-pm25`, `run-nyc-verify`, `list`).

---

## 2. Demonstrated Live End-to-End Pipeline Runs

| Pipeline | Run ID | Status | Duration | Stages | Key Observed Output |
|---|---|---|---|---|---|
| `kolkata_aq_pm25_1h` | `demo_aq_pm25_h1_v1` | **`succeeded`** | **`1.0344 s`** | `8/8 succeeded` | `production_artifacts_untouched: true`; registered 3 models (`ridge`, `random_forest`, `hist_gradient_boosting` @ `m11_4_demo_v1`) as **`experimental`**; honestly disclosed val-selected `ridge` (test RMSE `10.2281`) did not beat `persistence` (`10.2213`). `manifest_sha256`: `7ddcc5c8...63bdb`. |
| `nyc_mta_1h_verify` | `demo_nyc_verify_h1_v1` | **`succeeded`** | **`0.1518 s`** | `8/8 succeeded` | `retrained: false`; `production_artifacts_untouched: true`; verified 38-feature hash, `h1` val RMSE `112.59` / test RMSE `124.09`, and 3/3 M7.4 `.joblib` SHA-256 checksums. `manifest_sha256`: `03632ee3...5662f`. |

*(Total models now verified in local `ModelRegistry`: **`111/111 OK`** — `108` synced baseline/M3/M4/M7 models + `3` isolated `m11_4_demo_v1` pipeline models, **zero** auto-promoted to `production`.)*

---

## 3. Reproducible CLI Commands (Windows PowerShell)

```powershell
# 1. Run live 8-stage Kolkata AQ pipeline (isolated under artifacts/pipelines/)
.\.venv\Scripts\python.exe scripts\mlops_pipeline.py run-aq-pm25 --pollutant pm25 --horizon 1 --seed 42

# 2. Run non-retraining 8-stage verification DAG for persisted M7.4 NYC MTA models
.\.venv\Scripts\python.exe scripts\mlops_pipeline.py run-nyc-verify --horizon 1

# 3. List all persisted pipeline run manifests
.\.venv\Scripts\python.exe scripts\mlops_pipeline.py list

# 4. Verify integrity of all registered models (including pipeline outputs)
.\.venv\Scripts\python.exe scripts\mlops_registry.py verify --all
```

---

## 4. Verification Results

| Check | Result |
|---|---|
| `scripts/mlops_pipeline.py run-aq-pm25` (`demo_aq_pm25_h1_v1`) | **`8/8` stages `succeeded` in `1.0344 s`** |
| `scripts/mlops_pipeline.py run-nyc-verify` (`demo_nyc_verify_h1_v1`) | **`8/8` stages `succeeded` in `0.1518 s`** (`retrained: false`) |
| `tests/test_m11_4_pipeline.py` (`4` tests) | Covers DAG cycle/dup/missing-dep errors, `artifacts/models/` write block, upstream-failure skipping, secret redaction, end-to-end M4 reproducibility (`seed=42`), isolation, and M7 verify-only DAG |
| `ruff check` | **`All checks passed!`** |
| `mypy src backend` | **`Success: no issues found in 164 source files`** |
| `pip check` | **`No broken requirements found.`** |

> **Git Hygiene Note:** `artifacts/pipelines/` (along with `artifacts/experiments/` and `artifacts/registry/`) is currently untracked outside `.gitignore`. Do **not** stage those generated runtime directories for commit.

---

## 5. Limitations & Next Step
- **Single-process synchronous DAG execution:** Ideal for CPU-first batch workflows; does not distribute workers across machines or run a built-in cron daemon (invoke via OS Task Scheduler or GitHub Actions schedule when needed).
- **Representative scope first:** Live retraining DAG currently targets M4 hourly AQ (`pm25`–`o3`, `1h`–`12h`), while M7 uses a verify-only DAG to avoid unnecessary 2.3M-row retraining. Expanding to M3/M7 full retraining DAGs is straightforward using the same `PipelineStage` contract.
- **Next stage:** `M11.5` — Data Quality, Model Performance & Drift Monitoring (pure-Python SciPy `PSI`, `KS`, `Wasserstein`, schema/null checks, and rolling error monitoring for M4.9 OpenAQ vs CAMS).
