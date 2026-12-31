# UrbanPulse AI — M11.3 Model Versioning and Registry

**Status:** Complete (verified locally; no commits or pushes performed)  
**Date:** 2026-12-30  
**Builds on:** [M11.1 MLOps Feasibility Report](M11_1_FEASIBILITY_REPORT.md) · [M11.2 Experiment Tracking](M11_2_EXPERIMENT_TRACKING.md)

---

## 1. Architecture & Lifecycle State Machine

The unified Model Registry (`src/urbanpulse/mlops/registry.py`) consolidates all **`108` persisted `.joblib` models** across M3, M4, and M7 behind one immutable, SQLite-backed registry (`artifacts/registry/registry.db`) plus a deterministic, secret-free, portable JSON manifest (`artifacts/registry/manifest.json`). Existing M3/M4/M7 FastAPI prediction interfaces (`traffic_service`, `aq_forecast_service`, `transit_service`) remain completely unchanged and compatible.

```mermaid
stateDiagram-v2
    [*] --> experimental : register() (forced default)
    experimental --> validated : validate_version()<br/>(SHA-256 OK + val metrics + actor/reason)
    experimental --> rejected : reject_version()
    rejected --> validated : validate_version()
    validated --> production : promote_to_production()<br/>(approved=True + SHA-256 OK + baseline gate)
    production --> archived : superseded or rollback()
    archived --> production : rollback() or explicit re-promotion<br/>(SHA-256 OK + audit log)
```

### Mandatory Safety Guarantees
1. **No automatic production promotion:** `register()` **forces** initial status to `experimental` even if a caller passes `status=ModelStatus.PRODUCTION`.
2. **Immutable model versions:** Primary key `(model_key, version)` rejects duplicate registration with `FileExistsError`, preventing accidental replacement.
3. **Path containment & SHA-256 verification:** Only repo-relative POSIX paths inside `repo_root` are accepted (`..` escapes return `PATH_UNSAFE`). `verify_artifact()` and `load_model()` distinguish `OK`, `ARTIFACT_MISSING`, `CHECKSUM_MISMATCH`, and `PATH_UNSAFE`. Missing binaries never crash `list_models()` or `audit_all_artifacts()`.
4. **Explicit baseline gate:** `promote_to_production()` requires `approved=True`, `status in {validated, archived}`, intact SHA-256, and passing `beats_baseline_rmse` (unless explicit `override_baseline_gate=True` + non-empty `override_reason` are supplied and audited).
5. **Atomic rollback & append-only audit trail:** `registry_pointers` records both `production_*` and `previous_production_*` per `task_key`. Every state transition writes an immutable `PromotionEvent` row in `promotion_events`.
6. **Zero large binaries or secrets in Git:** Registry tracks metadata & checksums only; `.joblib` binaries remain in gitignored `artifacts/models/`. All free-form fields pass through `sanitize_tracking_payload()`.

---

## 2. Preserved Metadata Fields (Per Model Version)

Every `ModelVersionEntry` ([registry_schemas.py](../src/urbanpulse/mlops/registry_schemas.py)) records:
- `model_key`, `model_name`, `version`, `module`, `domain`, `task_key`, `model_type` (`baseline` / `ml`)
- `dataset` (`dataset_id`, `city_id`, `data_type`, `source_fingerprint_sha256`, `split_strategy`, `split_row_counts`, `split_cutoffs_utc`)
- `feature_schema` (`feature_count`, `feature_names`, `feature_hash_sha256`, `target_column`, `horizon`, `horizon_unit`, `preprocessing_steps`)
- `model_config_params` (hyperparameters & training configuration) + `random_seed`
- `trained_at_utc`, `registered_at_utc`, `approved_by`, `approved_at_utc`
- `val_metrics`, `test_metrics`, `baseline_comparison`
- `artifact_path` (repo-relative POSIX), `artifact_sha256`, `artifact_size_bytes`
- `dependencies` (`python_version`, `package_versions` for `16` core runtime libraries)
- `status` (`experimental` | `validated` | `production` | `archived` | `rejected`)
- `known_limitations`, `experiment_run_id`, and canonical `entry_sha256`

---

## 3. Synced Inventory & Checksum Hardening (108 / 108 Verified)

Fixed M11.1's missing-sidecar gap by generating `.sha256` sidecars for M3's `3` linear baseline binaries (`linear_regression_{15,30,60}m.joblib.sha256`) without altering the binaries, then synced all **`108` persisted models** as `experimental`:

| Group | Models Synced | Integrity Status | Initial Status |
|---|---|---|---|
| `m3_baselines` (`metr_la`, `linear_regression` `15m/30m/60m`) | `3` | `3/3 OK` *(sidecars added)* | `experimental` |
| `m3_advanced` (`metr_la`, `HGB` & `RF` `15m/30m/60m`) | `6` | `6/6 OK` *(abs. paths normalized)* | `experimental` |
| `m4_cams` (`kolkata_air_quality_cams`, `6` pollutants × `4` h × `3` ML) | `72` | `72/72 OK` | `experimental` |
| `m4_openaq` (`air_quality_observations`, `pm25` × `4` h × `3` ML) | `12` | `12/12 OK` | `experimental` |
| `m7_transit` (`nyc_mta`, `5` h × `3` ML) | `15` | `15/15 OK` | `experimental` |
| **Total** | **`108`** | **`108/108 OK`** | **`0` auto-promoted** |

---

## 4. CLI Usage & Reproducible Commands (Windows PowerShell)

```powershell
# 1. Write missing .sha256 sidecars for M3 linear baseline binaries
.\.venv\Scripts\python.exe scripts\mlops_registry.py ensure-sidecars

# 2. Idempotently sync all 108 persisted models as experimental + export manifest.json
.\.venv\Scripts\python.exe scripts\mlops_registry.py sync

# 3. Audit SHA-256 integrity of every registered artifact
.\.venv\Scripts\python.exe scripts\mlops_registry.py verify --all

# 4. List & compare models
.\.venv\Scripts\python.exe scripts\mlops_registry.py list --module M7 --status experimental
.\.venv\Scripts\python.exe scripts\mlops_registry.py compare --task-key nyc_mta:1h --split test

# 5. Explicit lifecycle transitions (never automatic)
.\.venv\Scripts\python.exe scripts\mlops_registry.py validate nyc_mta:1h:hist_gradient_boosting m7_4_v1 --actor reviewer --reason "Held-out RMSE 124.09 beats baselines"
.\.venv\Scripts\python.exe scripts\mlops_registry.py promote nyc_mta:1h:hist_gradient_boosting m7_4_v1 --actor reviewer --reason "Approved after validation" --approved

# 6. Rollback & audit log
.\.venv\Scripts\python.exe scripts\mlops_registry.py rollback nyc_mta:1h --actor ops --reason "Revert regression"
.\.venv\Scripts\python.exe scripts\mlops_registry.py audit-log --task-key nyc_mta:1h
```

---

## 5. Verification Results

| Check | Observed Result |
|---|---|
| `scripts/mlops_registry.py ensure-sidecars` | `3` missing `.sha256` sidecars written for M3 linear baselines |
| `scripts/mlops_registry.py sync` | **`108` models registered** as `experimental` (`0` in `production`) |
| `scripts/mlops_registry.py verify --all` | **`total_models: 108`, `status_counts: {"OK": 108}`, `all_ok: true`, `failures: []`** |
| `scripts/mlops_registry.py compare --task-key nyc_mta:1h --split test` | Ranked `hist_gradient_boosting` (`124.09`) > `random_forest` (`136.45`, `+9.96%`) > `ridge` (`144.16`, `+16.17%`), `0` warnings |
| `tests/test_m11_3_model_registry.py` (`4` tests) | Covers immutability, no-auto-production, state machine, approval & baseline gates, promotion, rollback, `ARTIFACT_MISSING`, `CHECKSUM_MISMATCH`, `PATH_UNSAFE`, full `108`-model sync, and deterministic `manifest_sha256` |
| `ruff check` | **`All checks passed!`** |
| `mypy src backend` | **`Success: no issues found in 161 source files`** |
| `pip check` | **`No broken requirements found.`** |

> **Git Hygiene Reminder:** Both `artifacts/experiments/` (M11.2) and `artifacts/registry/` (M11.3) sit outside `.gitignore`'s current `artifacts/models/*`, `artifacts/reports/*`, and `artifacts/mlruns/*` globs. Do **not** stage either directory for commit; add them to `.gitignore` when preparing a release commit.

---

## 6. Known Limitations & Next Step
- **Serving services still read module-specific registries:** Existing M3/M4/M7 FastAPI services were intentionally left unchanged to preserve 100% backward compatibility. Switching live API loading to `ModelRegistry.load_model(task_key=...)` is a clean opt-in follow-up once models are explicitly promoted.
- **Single-node local registry:** Backed by local SQLite (`registry.db`); multi-host deployments require a shared store or read-only volume mount of `artifacts/registry/`.
- **Next stage:** `M11.4` — Pipeline Orchestration & Monitoring (lightweight DAG runner + pure-Python SciPy data-quality and drift monitoring).
