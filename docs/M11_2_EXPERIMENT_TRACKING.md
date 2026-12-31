# UrbanPulse AI — M11.2 Reproducible Training & Experiment Tracking

**Status:** Complete (verified locally; no commits or pushes performed)  
**Date:** 2026-12-30  
**Basis:** [M11.1 MLOps Feasibility Report](M11_1_FEASIBILITY_REPORT.md)

---

## 1. Selected Solution & Rationale

Following M11.1, UrbanPulse AI implements a **zero-daemon, zero-new-dependency local SQLite + immutable JSON experiment tracking ledger** under `src/urbanpulse/mlops/`:

- **Why not MLflow / W&B / Postgres as mandatory?** M11.1 noted that MLflow requires a heavier dependency tree and a separate UI server (`~300–500 MB` RAM) with Windows path quirks, while W&B introduces external SaaS lock-in. The built-in `sqlite3` + atomic JSON store runs natively on Windows 11 inside the existing `.venv`, adds **0** runtime dependencies, stores portable repo-relative POSIX paths, enforces append-only history with SHA-256 tamper-evidence, and leaves room for an optional MLflow exporter later.
- **Storage layout (local runtime artifacts, never committed):**
  - `artifacts/experiments/experiments.db` — indexed SQLite metadata ledger (`experiments` table, indexed by `task_key`, `module`, `domain`, `model_name`, `model_version`).
  - `artifacts/experiments/runs/<run_id>.json` — immutable, sorted, SHA-256-sealed JSON record per run (written atomically via temp file + `os.replace`).

> **Note:** Check `.gitignore` before committing if `artifacts/experiments/` is kept local — it sits under `artifacts/`, and only `.gitkeep` placeholders are tracked under `data/` and `artifacts/models|reports|mlruns`. Do **not** stage `artifacts/experiments/`.

---

## 2. Implementation Summary

### 2.1 Core Package (`src/urbanpulse/mlops/`)
- [schemas.py](../src/urbanpulse/mlops/schemas.py) — Strict Pydantic v2 models (`extra="forbid"`):
  - `ExperimentRecord` (identity, `model_version`, `task_key`, `status`, `is_backfill_import`, `random_seed`, `training_config`, `hyperparameters`, `train_metrics`, `val_metrics`, `test_metrics`, `baseline_comparison`, `artifacts`, `environment`, `reproduce_command`, `tags`, `notes`, `record_sha256`).
  - `DatasetMetadata` (dataset ID, city, epistemic `data_type`, `source_fingerprint_sha256`, split strategy/counts/cutoffs, sensor/station count).
  - `FeatureConfig` (ordered feature list, count, deterministic SHA-256 `feature_hash_sha256`, target/horizon, preprocessing steps).
  - `ExecutionEnvironment` (Python version, OS/arch, CPU count, exact installed versions of `16` core packages via `importlib.metadata`, short Git commit & dirty flag — **zero environment variables or credentials captured**).
  - `ArtifactRef` (role, normalized repo-relative POSIX path, SHA-256, size in bytes).
  - `ExperimentComparisonRow` / `ExperimentComparisonReport`.
- [tracker.py](../src/urbanpulse/mlops/tracker.py) — `ExperimentTracker`:
  - **Append-only immutability:** Duplicate `run_id` raises `FileExistsError` (unless `skip_if_exists=True` for idempotent backfill imports).
  - **Tamper-evidence:** `verify_run_integrity(run_id)` recomputes canonical SHA-256 digests and verifies agreement between SQLite and `runs/<run_id>.json`.
  - **Sensitive-data & path redaction:** `sanitize_tracking_payload()` recursively redacts credential-like keys (`api_key`, `secret`, `password`, `token`, `authorization`, `credential`, `private_key`, `access_key`, `cookie`), secret token patterns (`sk-...`, `gh[pousr]_...`, `AKIA...`, `AIza...`, `Bearer`/`Basic`, PEM blocks, `*_API_KEY=...`), and OS user home paths (`X:\Users\...`, `/Users/...`, `/home/...`). `normalize_relative_path()` converts absolute host paths into repo-relative POSIX paths.
  - **Cross-run comparison:** `compare_runs()` ranks runs on `train`, `val`, or `test` split for any metric (`lower_is_better` supported), computes `delta_vs_best` and `delta_vs_best_pct`, and emits `consistency_warnings` when compared runs differ in `task_key`, `source_fingerprint_sha256`, `feature_hash_sha256`, or `random_seed`.
- [adapters.py](../src/urbanpulse/mlops/adapters.py) — Representative importers (idempotent, **zero retraining**, honestly flagged `is_backfill_import=True` and `status="imported"`):
  - **M3 Traffic (`METR-LA`)**: `6` runs (`hist_gradient_boosting` & `random_forest` × `15m`, `30m`, `60m`), normalizing M3's absolute `artifact_path` to repo-relative POSIX.
  - **M4 Air Quality (`kolkata_air_quality_cams`)**: `12` runs (`ridge`, `random_forest`, `hist_gradient_boosting` × `pm25`, `o3` × `1h`, `12h`), including conformal coverage and honest underperformance flags.
  - **M7 Transit (`nyc_mta_hourly_ridership`)**: `6` runs (`ridge`, `random_forest`, `hist_gradient_boosting` × `1h`, `24h`), preserving `train_parquet_sha256`, 38-feature hash, train samples, fit time, and corrected `y(t + h - S)` baseline comparisons.
- [scripts/mlops_experiments.py](../scripts/mlops_experiments.py) — CLI supporting `import-representative`, `list`, `show`, `compare`, `verify`, and `run-m4-smoke`.

### 2.2 Training Pipeline Hooks & M11.1 Defect Fix
- [src/urbanpulse/air_quality/advanced_models.py](../src/urbanpulse/air_quality/advanced_models.py) — Added optional `output_dir`, `pollutants`, `track_experiment=False`, and `tracker_dir=None` parameters to `run_m4_advanced_models()` (zero breaking change). Live runs log `status="completed"` and `is_backfill_import=False`.
- [src/urbanpulse/traffic/advanced_models.py](../src/urbanpulse/traffic/advanced_models.py) — Added optional `track_experiment=False`, `tracker_dir=None` to `run_advanced_training()`.
- [src/urbanpulse/transit/modelling.py](../src/urbanpulse/transit/modelling.py) — Added optional `track_experiment=False`, `tracker_dir=None` to `run_m7_4_modelling()`.
- **Fixed confirmed M11.1 defect:** [tests/integration/test_m4_5_aq_advanced_warehouse.py](../tests/integration/test_m4_5_aq_advanced_warehouse.py) now passes `output_dir=tmp_path / "m4_5_advanced"` so running `pytest` no longer overwrites the live `artifacts/models/air_quality/kolkata_air_quality_cams/m4_5_advanced/` directory.

---

## 3. Imported Representative Experiments & Verified Comparisons

`import-representative` imported **`24` persisted runs** (`M3`: `6`, `M4`: `12`, `M7`: `6`) with zero retraining:

| Task Key | Model | Val RMSE | Test RMSE | Delta vs Best | Beats Baseline RMSE | Seed |
|---|---|---|---|---|---|---|
| `metr_la:15m` | **`random_forest`** | `9.3799` | **`8.9501`** | `0.00%` | `true` | `42` |
| `metr_la:15m` | `hist_gradient_boosting` | `9.5070` | `9.0723` | `+1.37%` | `true` | `42` |
| `kolkata_air_quality_cams:o3:1h` | **`ridge`** | `13.1905` | **`11.5998`** | `0.00%` | `true` | `42` |
| `kolkata_air_quality_cams:o3:1h` | `hist_gradient_boosting` | `12.3538` | `15.3910` | `+32.68%` | `true` | `42` |
| `kolkata_air_quality_cams:o3:1h` | `random_forest` | `17.2779` | `18.6369` | `+60.67%` | `false` | `42` |
| `nyc_mta:1h` | **`hist_gradient_boosting`** | `112.59` | **`124.09`** | `0.00%` | `true` | `42` |
| `nyc_mta:1h` | `random_forest` | `125.81` | `136.45` | `+9.96%` | `true` | `42` |
| `nyc_mta:1h` | `ridge` | `140.96` | `144.16` | `+16.17%` | `true` | `42` |

All three comparisons reported `consistency_warnings: []` (matching dataset fingerprint, feature hash, and random seed across compared models).

---

## 4. Documented Reproduction Commands (Windows PowerShell)

```powershell
# 1. Import representative M3, M4, and M7 persisted runs (idempotent, zero retraining)
.\.venv\Scripts\python.exe scripts\mlops_experiments.py import-representative

# 2. List tracked runs (filterable by --module, --domain, --task-key, --model-name)
.\.venv\Scripts\python.exe scripts\mlops_experiments.py list --module M4

# 3. Inspect a single immutable record
.\.venv\Scripts\python.exe scripts\mlops_experiments.py show m7_nyc_mta_h1_hist_gradient_boosting_v1

# 4. Compare runs on validation or held-out test metrics
.\.venv\Scripts\python.exe scripts\mlops_experiments.py compare --task-key nyc_mta:1h --split test --metric rmse
.\.venv\Scripts\python.exe scripts\mlops_experiments.py compare --task-key kolkata_air_quality_cams:o3:1h --split test --metric rmse
.\.venv\Scripts\python.exe scripts\mlops_experiments.py compare --task-key metr_la:15m --split test --metric rmse

# 5. Verify SHA-256 tamper-evidence between SQLite and JSON file
.\.venv\Scripts\python.exe scripts\mlops_experiments.py verify m7_nyc_mta_h1_hist_gradient_boosting_v1

# 6. Optional live reproducible smoke run (isolated output dir; does NOT overwrite live models)
.\.venv\Scripts\python.exe scripts\mlops_experiments.py run-m4-smoke --output-dir artifacts\experiments\smoke_m4
```

---

## 5. Verification Results

| Check | Result |
|---|---|
| `tests/test_m11_2_experiment_tracking.py` (6 tests) + `tests/integration/test_m4_5_aq_advanced_warehouse.py` (1 isolated test) | **`7 passed in 47.69s`** (includes immutability, tamper detection, secret/path redaction, drift warnings, idempotent M3/M4/M7 import, and live M4 `pm25` seed-42 reproducibility check) |
| `ruff check` (all M11.2 files + touched M3/M4/M7/test files) | **`All checks passed!`** |
| `mypy src backend` | **`Success: no issues found in 158 source files`** |
| `pip check` | **`No broken requirements found.`** |
| CLI `import-representative` & `compare` | **`24` runs imported** (`M3`: `6`, `M4`: `12`, `M7`: `6`); zero consistency warnings |
| CLI `verify m7_nyc_mta_h1_hist_gradient_boosting_v1` | **`integrity_ok: true`** (`db_digest_ok: true`, `file_digest_ok: true`) |

---

## 6. Known Limitations & Next Step
- **Local single-host ledger:** `experiments.db` + `runs/*.json` is designed for local reproducible tracking; multi-user team sharing would require a centralized remote store or optional MLflow server.
- **Backfill vs live fields:** Imported M4.5 historical reports did not record per-model `fit_seconds` (`duration_seconds: null`); future live runs record full `started_at_utc` / `finished_at_utc`.
- **Hyperparameter source for backfilled M4/M7 runs:** Backfilled M4/M7 evaluation JSONs did not serialize estimator hyperparameter dicts, so adapters populate the exact documented defaults from `advanced_models._build_estimator` and `transit/modelling.py`.
- **Git exclusion reminder:** `artifacts/experiments/` is a local generated directory — confirm it is ignored or excluded before any commit.
- **Recommended next stage:** `M11.3` — Unified Model Registry (normalizing all `108` `.joblib` models, adding `.sha256` sidecars to M3's `3` linear baselines, lifecycle stages, atomic promotion/rollback CLI, and automated champion-vs-challenger evaluation gate).
