"""M11.2 — Adapters integrating existing M3, M4, and M7 persisted runs into ExperimentTracker.

Imports representative persisted evaluation reports and model artifacts without
artificially retraining every model. Every imported record is honestly flagged
with ``is_backfill_import=True`` and ``status=ExperimentStatus.IMPORTED``.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from urbanpulse.common.config import get_repo_root
from urbanpulse.mlops.schemas import (
    ArtifactRef,
    BaselineComparison,
    DatasetMetadata,
    ExperimentRecord,
    ExperimentStatus,
)
from urbanpulse.mlops.tracker import (
    ExperimentTracker,
    build_feature_config,
    capture_environment,
    normalize_relative_path,
    sha256_file,
)


def _artifact_ref(role: str, path: Path, root: Path, *, sha_override: str | None = None) -> ArtifactRef:
    rel = normalize_relative_path(path, root)
    size: int | None = path.stat().st_size if path.exists() else None
    digest = sha_override or (sha256_file(path) if path.exists() else None)
    return ArtifactRef(role=role, relative_path=rel, sha256=digest, size_bytes=size)


def _m4_default_hyperparameters(model_name: str, random_seed: int) -> dict[str, Any]:
    if model_name == "ridge":
        return {"imputer": "median", "scaler": "StandardScaler", "alpha": 10.0}
    if model_name == "random_forest":
        return {
            "imputer": "median",
            "n_estimators": 100,
            "max_depth": 8,
            "min_samples_leaf": 5,
            "random_state": random_seed,
            "n_jobs": -1,
        }
    if model_name == "hist_gradient_boosting":
        return {
            "max_iter": 100,
            "max_depth": 4,
            "learning_rate": 0.05,
            "min_samples_leaf": 10,
            "l2_regularization": 1.0,
            "random_state": random_seed,
        }
    return {}


def _m7_default_hyperparameters(model_name: str, random_seed: int) -> dict[str, Any]:
    if model_name == "ridge":
        return {"imputer": "median", "scaler": "StandardScaler", "alpha": 10.0, "random_state": random_seed}
    if model_name == "random_forest":
        return {
            "imputer": "median",
            "n_estimators": 50,
            "max_depth": 16,
            "max_samples": 200000,
            "min_samples_leaf": 5,
            "random_state": random_seed,
            "n_jobs": -1,
        }
    if model_name == "hist_gradient_boosting":
        return {
            "max_iter": 200,
            "max_depth": 8,
            "learning_rate": 0.08,
            "min_samples_leaf": 20,
            "random_state": random_seed,
        }
    return {}


def import_m3_traffic_experiments(
    tracker: ExperimentTracker,
    *,
    root: Path | None = None,
    horizons_minutes: tuple[int, ...] = (15, 30, 60),
) -> list[str]:
    """Import representative M3 METR-LA persisted runs (HGB & RF across horizons)."""
    repo_root = (root or get_repo_root()).resolve()
    adv_dir = repo_root / "artifacts" / "models" / "traffic" / "metr_la" / "m3_5_advanced"
    eval_dir = repo_root / "artifacts" / "models" / "traffic" / "metr_la" / "m3_6_evaluation"
    adv_report_path = adv_dir / "advanced_evaluation_report.json"
    test_report_path = eval_dir / "test_evaluation_summary.json"
    if not adv_report_path.exists() or not test_report_path.exists():
        return []

    adv = json.loads(adv_report_path.read_text(encoding="utf-8"))
    test_sum = json.loads(test_report_path.read_text(encoding="utf-8"))
    env = capture_environment(repo_root=repo_root)
    now_utc = datetime.now(UTC).isoformat()

    test_lookup: dict[tuple[str, int], dict[str, Any]] = {
        (str(e["model_name"]), int(e["horizon_minutes"])): e for e in test_sum.get("evaluations", [])
    }
    base_lookup: dict[int, dict[str, Any]] = {}
    for e in test_sum.get("evaluations", []):
        if e.get("model_name") == "persistence":
            base_lookup[int(e["horizon_minutes"])] = e

    imported: list[str] = []
    for entry in adv.get("evaluations", []):
        h_min = int(entry["horizon_minutes"])
        if h_min not in horizons_minutes:
            continue
        m_name = str(entry["model_name"])
        run_id = f"m3_{adv.get('run_id', 'metr_la')}_{m_name}_{h_min}m"
        model_file = adv_dir / f"{m_name}_{h_min}m.joblib"
        test_entry = test_lookup.get((m_name, h_min), {})
        pers_entry = base_lookup.get(h_min, {})

        t_metrics = dict(test_entry.get("metrics", {}))
        p_metrics = dict(pers_entry.get("metrics", {}))
        b_comp: BaselineComparison | None = None
        if p_metrics:
            b_comp = BaselineComparison(
                baseline_name="persistence",
                eval_split="test",
                baseline_mae=p_metrics.get("mae"),
                baseline_rmse=p_metrics.get("rmse"),
                model_mae=t_metrics.get("mae"),
                model_rmse=t_metrics.get("rmse"),
                rmse_improvement_pct=test_entry.get("rmse_improvement_vs_persistence_pct"),
                beats_baseline_rmse=(not test_entry.get("underperforms_persistence_rmse"))
                if test_entry.get("underperforms_persistence_rmse") is not None
                else None,
            )

        artifacts = [
            _artifact_ref("model", model_file, repo_root),
            _artifact_ref("validation_report", adv_report_path, repo_root),
            _artifact_ref("test_evaluation", test_report_path, repo_root),
        ]

        rec = ExperimentRecord(
            experiment_id="m3_metr_la_traffic",
            run_id=run_id,
            module="M3",
            domain="traffic",
            model_id=f"metr_la_{m_name}_{h_min}m",
            model_name=m_name,
            model_version="m3_5_v1",
            task_key=f"metr_la:{h_min}m",
            status=ExperimentStatus.IMPORTED,
            is_backfill_import=True,
            started_at_utc=now_utc,
            finished_at_utc=now_utc,
            duration_seconds=entry.get("fit_seconds"),
            random_seed=adv.get("random_seed"),
            training_config={
                "experiment_scope": adv.get("experiment_scope"),
                "eval_split_for_selection": adv.get("eval_split"),
                "test_set_reserved": adv.get("test_set_reserved"),
                "speed_unit": adv.get("speed_unit"),
                "congestion_threshold_mph": test_sum.get("congestion_threshold_mph"),
                "mape_epsilon_mph": test_sum.get("mape_epsilon_mph"),
                "train_sample_count": entry.get("train_sample_count"),
            },
            hyperparameters=dict(entry.get("hyperparameters", {})),
            dataset=DatasetMetadata(
                dataset_id=str(adv.get("dataset_id", "metr_la")),
                city_id=str(adv.get("city_id", "los_angeles")),
                data_type=str(adv.get("data_type", "BENCHMARK_CITY")),
                source_fingerprint_sha256=adv.get("source_fingerprint_sha256"),
                split_strategy="chronological_70_15_15",
                sensor_or_station_count=adv.get("sensor_count"),
                notes=["Historical Los Angeles highway benchmark (NOT Kolkata)."],
            ),
            features=build_feature_config(
                adv.get("feature_columns_used", []),
                target_column=entry.get("target_column"),
                horizon=h_min,
                horizon_unit="minutes",
                preprocessing_steps=["float32_cast", "native_nan_handling_or_median_imputer"],
            ),
            val_metrics=dict(entry.get("metrics", {})),
            test_metrics=t_metrics,
            baseline_comparison=b_comp,
            artifacts=artifacts,
            environment=env,
            reproduce_command=r".\.venv\Scripts\python.exe scripts\run_m3_5_advanced.py --dataset metr_la --seed 42",
            tags={
                "benchmark_city": "los_angeles",
                "selected_on_val": str(bool(test_entry.get("is_validation_selected", False))).lower(),
            },
            notes=[
                "Backfill-imported from persisted M3.5/M3.6 artifacts (no retraining performed).",
                "Absolute artifact path in source M3.5 report normalized to repo-relative POSIX path.",
            ],
        )
        tracker.log_run(rec, skip_if_exists=True)
        imported.append(run_id)
    return imported


def import_m4_aq_experiments(
    tracker: ExperimentTracker,
    *,
    root: Path | None = None,
    dataset_id: str = "kolkata_air_quality_cams",
    pollutants: tuple[str, ...] = ("pm25", "o3"),
    horizons_hours: tuple[int, ...] = (1, 12),
) -> list[str]:
    """Import representative M4.5 Kolkata AQ persisted runs (pm25 & o3, 1h & 12h)."""
    repo_root = (root or get_repo_root()).resolve()
    out_dir = repo_root / "artifacts" / "models" / "air_quality" / dataset_id / "m4_5_advanced"
    report_path = out_dir / "advanced_evaluation_report.json"
    registry_path = out_dir / "model_registry.json"
    if not report_path.exists() or not registry_path.exists():
        return []

    report = json.loads(report_path.read_text(encoding="utf-8"))
    reg = json.loads(registry_path.read_text(encoding="utf-8"))
    env = capture_environment(repo_root=repo_root)
    seed = int(report.get("random_seed", 42))
    model_sha_map: dict[str, str] = reg.get("model_sha256", {})

    val_lookup: dict[tuple[str, int, str], dict[str, Any]] = {
        (str(r["pollutant"]), int(r["horizon_hours"]), str(r["model"])): r
        for r in report.get("validation_results", [])
    }
    test_lookup: dict[tuple[str, int, str], dict[str, Any]] = {
        (str(r["pollutant"]), int(r["horizon_hours"]), str(r["model"])): r
        for r in report.get("test_results", [])
    }
    sel_lookup: dict[tuple[str, int], dict[str, Any]] = {
        (str(s["pollutant"]), int(s["horizon_hours"])): s for s in report.get("selections", [])
    }

    imported: list[str] = []
    for pollutant in pollutants:
        for h in horizons_hours:
            sel = sel_lookup.get((pollutant, h))
            if sel is None:
                continue
            best_base_name = str(sel.get("best_baseline_name", "persistence"))
            best_base_rmse = sel.get("best_baseline_test_rmse")
            for m_name in ("ridge", "random_forest", "hist_gradient_boosting"):
                v_row = val_lookup.get((pollutant, h, m_name), {})
                t_row = test_lookup.get((pollutant, h, m_name), {})
                if not v_row and not t_row:
                    continue
                fname = f"{pollutant}_h{h}_{m_name}.joblib"
                model_path = out_dir / "models" / fname
                run_id = f"m4_{dataset_id}_{pollutant}_h{h}_{m_name}_{report.get('model_version', 'v1')}"

                def _clean_metrics(row: dict[str, Any]) -> dict[str, float | int | str | None]:
                    keys = ("n_samples", "mae", "rmse", "r2", "smape_pct", "smape_valid_samples")
                    return {k: row[k] for k in keys if k in row}

                t_metrics = _clean_metrics(t_row)
                v_metrics = _clean_metrics(v_row)
                t_rmse = t_metrics.get("rmse")
                improv_pct: float | None = None
                beats_base: bool | None = None
                if isinstance(t_rmse, (int, float)) and isinstance(best_base_rmse, (int, float)) and best_base_rmse > 0:
                    improv_pct = round(((best_base_rmse - t_rmse) / best_base_rmse) * 100.0, 2)
                    beats_base = bool(t_rmse < best_base_rmse)

                is_selected = sel.get("selected_model") == m_name
                if is_selected and sel.get("test_conformal_80_coverage_pct") is not None:
                    t_metrics["conformal_80_coverage_pct"] = sel["test_conformal_80_coverage_pct"]

                rec = ExperimentRecord(
                    experiment_id=f"m4_{dataset_id}",
                    run_id=run_id,
                    module="M4",
                    domain="air_quality",
                    model_id=f"{dataset_id}_{pollutant}_h{h}_{m_name}",
                    model_name=m_name,
                    model_version=str(report.get("model_version", "m4_5_aq_v1")),
                    task_key=f"{dataset_id}:{pollutant}:{h}h",
                    status=ExperimentStatus.IMPORTED,
                    is_backfill_import=True,
                    started_at_utc=str(report.get("generated_at_utc", datetime.now(UTC).isoformat())),
                    finished_at_utc=str(report.get("generated_at_utc", datetime.now(UTC).isoformat())),
                    random_seed=seed,
                    training_config={
                        "selection_criterion": report.get("selection_criterion"),
                        "supported_horizons_hours": report.get("supported_horizons_hours"),
                        "unsupported_horizons_hours": report.get("unsupported_horizons_hours"),
                        "selected_on_val": is_selected,
                    },
                    hyperparameters=_m4_default_hyperparameters(m_name, seed),
                    dataset=DatasetMetadata(
                        dataset_id=dataset_id,
                        city_id=str(report.get("city_id", "kolkata")),
                        data_type=str(report.get("data_type", "MODEL_PREDICTED")),
                        source_parquet=normalize_relative_path(report.get("source_parquet", ""), repo_root),
                        source_fingerprint_sha256=report.get("source_sha256"),
                        split_strategy="chronological",
                        split_row_counts=dict(report.get("split_row_counts", {})),
                        split_cutoffs_utc=dict(report.get("split_cutoffs_utc", {})),
                        notes=[str(report.get("horizon_policy_note", ""))] if report.get("horizon_policy_note") else [],
                    ),
                    features=build_feature_config(
                        report.get("feature_columns", []),
                        target_column=f"target_{h}h",
                        horizon=h,
                        horizon_unit="hours",
                        preprocessing_steps=["train_only_median_imputer", "train_only_standard_scaler_for_ridge"],
                    ),
                    val_metrics=v_metrics,
                    test_metrics=t_metrics,
                    baseline_comparison=BaselineComparison(
                        baseline_name=best_base_name,
                        eval_split="test",
                        baseline_rmse=best_base_rmse,
                        model_rmse=float(t_rmse) if isinstance(t_rmse, (int, float)) else None,
                        rmse_improvement_pct=improv_pct,
                        beats_baseline_rmse=beats_base,
                    ),
                    artifacts=[
                        _artifact_ref("model", model_path, repo_root, sha_override=model_sha_map.get(fname)),
                        _artifact_ref("registry", registry_path, repo_root),
                        _artifact_ref("evaluation_report", report_path, repo_root),
                    ],
                    environment=env,
                    reproduce_command=r".\.venv\Scripts\python.exe scripts\run_m4_5_advanced.py",
                    tags={"pollutant": pollutant, "selected_on_val": str(is_selected).lower()},
                    notes=["Backfill-imported from persisted M4.5 artifacts (no retraining performed)."],
                )
                tracker.log_run(rec, skip_if_exists=True)
                imported.append(run_id)
    return imported


def import_m7_transit_experiments(
    tracker: ExperimentTracker,
    *,
    root: Path | None = None,
    horizons_hours: tuple[int, ...] = (1, 24),
) -> list[str]:
    """Import representative M7.4 NYC MTA persisted runs (1h & 24h, all 3 ML models)."""
    repo_root = (root or get_repo_root()).resolve()
    models_dir = repo_root / "artifacts" / "models" / "transit"
    report_path = repo_root / "artifacts" / "reports" / "transit" / "m7_4_evaluation_report.json"
    registry_path = models_dir / "model_registry.json"
    if not report_path.exists() or not registry_path.exists():
        return []

    report = json.loads(report_path.read_text(encoding="utf-8"))
    reg = json.loads(registry_path.read_text(encoding="utf-8"))
    env = capture_environment(repo_root=repo_root)
    seed = int(report.get("random_seed", 42))

    reg_lookup: dict[tuple[int, str], dict[str, Any]] = {
        (int(m["horizon_hours"]), str(m["model"])): m for m in reg.get("models", [])
    }
    val_lookup: dict[tuple[int, str], dict[str, Any]] = {
        (int(r["horizon_hours"]), str(r["model"])): r for r in report.get("validation_results", [])
    }
    test_lookup: dict[tuple[int, str], dict[str, Any]] = {
        (int(r["horizon_hours"]), str(r["model"])): r for r in report.get("test_results", [])
    }
    sel_map: dict[str, dict[str, Any]] = report.get("selected_models", {})
    fps: dict[str, str] = report.get("dataset_fingerprints", {})

    imported: list[str] = []
    for h in horizons_hours:
        sel = sel_map.get(f"{h}h", {})
        best_base_name = str(sel.get("best_baseline", "seasonal_naive_168h"))
        best_base_val_rmse = sel.get("best_baseline_val_rmse")
        for m_name in ("ridge", "random_forest", "hist_gradient_boosting"):
            v_row = val_lookup.get((h, m_name))
            t_row = test_lookup.get((h, m_name))
            r_row = reg_lookup.get((h, m_name))
            if not v_row or not t_row or not r_row:
                continue

            model_path = models_dir / str(r_row["artifact_path"])
            run_id = f"m7_nyc_mta_h{h}_{m_name}_v1"

            def _pick(row: dict[str, Any]) -> dict[str, float | int | str | None]:
                keys = ("n_samples", "mae", "rmse", "r2")
                return {k: row[k] for k in keys if k in row}

            v_metrics = _pick(v_row)
            t_metrics = _pick(t_row)
            v_rmse = v_metrics.get("rmse")
            improv_pct: float | None = None
            beats_base: bool | None = None
            if (
                isinstance(v_rmse, (int, float))
                and isinstance(best_base_val_rmse, (int, float))
                and best_base_val_rmse > 0
            ):
                improv_pct = round(((best_base_val_rmse - v_rmse) / best_base_val_rmse) * 100.0, 2)
                beats_base = bool(v_rmse < best_base_val_rmse)

            is_selected = sel.get("selected_model") == m_name
            rec = ExperimentRecord(
                experiment_id="m7_nyc_mta_transit",
                run_id=run_id,
                module="M7",
                domain="transit",
                model_id=f"nyc_mta_{m_name}_h{h}",
                model_name=m_name,
                model_version="m7_4_v1",
                task_key=f"nyc_mta:{h}h",
                status=ExperimentStatus.IMPORTED,
                is_backfill_import=True,
                started_at_utc=str(report.get("generated_at_utc", datetime.now(UTC).isoformat())),
                finished_at_utc=str(report.get("generated_at_utc", datetime.now(UTC).isoformat())),
                duration_seconds=r_row.get("training_seconds"),
                random_seed=seed,
                training_config={
                    "selection_criterion": "lowest_validation_rmse",
                    "train_samples": r_row.get("train_samples"),
                    "selected_on_val": is_selected,
                    "seasonal_naive_formula": "y(t + h - S)",
                },
                hyperparameters=_m7_default_hyperparameters(m_name, seed),
                dataset=DatasetMetadata(
                    dataset_id="nyc_mta_hourly_ridership",
                    city_id="nyc",
                    data_type="BENCHMARK_CITY",
                    source_fingerprint_sha256=(
                        fps.get("train_parquet_sha256")
                        or fps.get("train_sha256")
                        or fps.get("nyc_mta_features_train.parquet")
                    ),
                    split_strategy="global_chronological_70_15_15",
                    sensor_or_station_count=386,
                    notes=[
                        str(report.get("benchmark_scope", "NYC MTA benchmark only (NOT Kolkata).")),
                        "DST_FALLBACK_UPSTREAM_COLLAPSED preserved at 2026-11-01T05:00:00Z.",
                    ],
                ),
                features=build_feature_config(
                    report.get("feature_names", []),
                    target_column=f"target_ridership_{h}h",
                    horizon=h,
                    horizon_unit="hours",
                    preprocessing_steps=["train_only_station_borough_encoders", "median_imputer_or_native_nan"],
                ),
                val_metrics=v_metrics,
                test_metrics=t_metrics,
                baseline_comparison=BaselineComparison(
                    baseline_name=best_base_name,
                    eval_split="val",
                    baseline_rmse=best_base_val_rmse,
                    model_rmse=float(v_rmse) if isinstance(v_rmse, (int, float)) else None,
                    rmse_improvement_pct=improv_pct,
                    beats_baseline_rmse=beats_base,
                ),
                artifacts=[
                    _artifact_ref("model", model_path, repo_root, sha_override=str(r_row["sha256"])),
                    _artifact_ref("registry", registry_path, repo_root),
                    _artifact_ref("evaluation_report", report_path, repo_root),
                ],
                environment=env,
                reproduce_command=r".\.venv\Scripts\python.exe scripts\run_m7_4_transit_modelling.py",
                tags={"benchmark_city": "nyc", "selected_on_val": str(is_selected).lower()},
                notes=["Backfill-imported from persisted M7.4 artifacts (no retraining performed)."],
            )
            tracker.log_run(rec, skip_if_exists=True)
            imported.append(run_id)
    return imported


def import_representative_experiments(
    tracker: ExperimentTracker,
    *,
    root: Path | None = None,
) -> dict[str, list[str]]:
    """Idempotently import representative persisted runs across M3, M4, and M7."""
    return {
        "M3": import_m3_traffic_experiments(tracker, root=root),
        "M4": import_m4_aq_experiments(tracker, root=root),
        "M7": import_m7_transit_experiments(tracker, root=root),
    }
