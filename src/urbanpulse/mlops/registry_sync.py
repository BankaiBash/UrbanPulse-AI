"""M11.3 — Idempotent sync of all 108 persisted M3, M4, and M7 models into ModelRegistry."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from urbanpulse.common.config import get_repo_root
from urbanpulse.mlops.adapters import _m4_default_hyperparameters, _m7_default_hyperparameters
from urbanpulse.mlops.registry import ModelRegistry
from urbanpulse.mlops.registry_schemas import DependencyInfo, ModelStatus, ModelVersionEntry
from urbanpulse.mlops.schemas import BaselineComparison, DatasetMetadata
from urbanpulse.mlops.tracker import (
    build_feature_config,
    capture_environment,
    normalize_relative_path,
    sha256_file,
)


def _dependency_snapshot(repo_root: Path) -> DependencyInfo:
    env = capture_environment(repo_root=repo_root, include_git=False)
    return DependencyInfo(python_version=env.python_version, package_versions=env.package_versions)


def ensure_m3_baseline_sidecars(*, root: Path | None = None) -> list[str]:
    """Write missing ``.sha256`` sidecars for M3 linear baseline ``.joblib`` files (read-only on binaries)."""
    repo_root = (root or get_repo_root()).resolve()
    base_dir = repo_root / "artifacts" / "models" / "traffic" / "metr_la" / "m3_4_baselines"
    if not base_dir.exists():
        return []
    written: list[str] = []
    for model_path in sorted(base_dir.glob("*.joblib")):
        sidecar = model_path.with_suffix(model_path.suffix + ".sha256")
        if not sidecar.exists():
            sidecar.write_text(sha256_file(model_path), encoding="utf-8")
            written.append(normalize_relative_path(sidecar, repo_root))
    return written


def _sync_m3_baselines(registry: ModelRegistry, repo_root: Path, deps: DependencyInfo, now: str) -> int:
    base_dir = repo_root / "artifacts" / "models" / "traffic" / "metr_la" / "m3_4_baselines"
    report_path = base_dir / "baseline_evaluation_report.json"
    eval_path = repo_root / "artifacts" / "models" / "traffic" / "metr_la" / "m3_6_evaluation" / "test_evaluation_summary.json"
    if not report_path.exists():
        return 0
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    test_rep = json.loads(eval_path.read_text(encoding="utf-8")) if eval_path.exists() else {}
    test_lookup: dict[tuple[str, int], dict[str, Any]] = {
        (str(e["model_name"]), int(e["horizon_minutes"])): e for e in test_rep.get("evaluations", [])
    }
    pers_lookup: dict[int, dict[str, Any]] = {
        int(e["horizon_minutes"]): e
        for e in test_rep.get("evaluations", [])
        if e.get("model_name") == "persistence"
    }
    count = 0
    for ev in rep.get("evaluations", []):
        if ev.get("model_name") != "linear_regression":
            continue
        h = int(ev["horizon_minutes"])
        m_path = base_dir / f"linear_regression_{h}m.joblib"
        if not m_path.exists():
            continue
        sidecar = m_path.with_suffix(m_path.suffix + ".sha256")
        digest = sidecar.read_text(encoding="utf-8").strip() if sidecar.exists() else sha256_file(m_path)
        t_entry = test_lookup.get(("linear_regression", h), {})
        p_entry = pers_lookup.get(h, {})
        t_metrics = dict(t_entry.get("metrics", {}))
        p_metrics = dict(p_entry.get("metrics", {}))
        b_comp = (
            BaselineComparison(
                baseline_name="persistence",
                eval_split="test",
                baseline_mae=p_metrics.get("mae"),
                baseline_rmse=p_metrics.get("rmse"),
                model_mae=t_metrics.get("mae"),
                model_rmse=t_metrics.get("rmse"),
                rmse_improvement_pct=t_entry.get("rmse_improvement_vs_persistence_pct"),
                beats_baseline_rmse=(not t_entry.get("underperforms_persistence_rmse"))
                if t_entry.get("underperforms_persistence_rmse") is not None
                else None,
            )
            if p_metrics
            else None
        )
        entry = ModelVersionEntry(
            model_key=f"metr_la:{h}m:linear_regression",
            model_name="linear_regression",
            version="m3_4_v1",
            module="M3",
            domain="traffic",
            task_key=f"metr_la:{h}m",
            model_type="baseline",
            dataset=DatasetMetadata(
                dataset_id="metr_la",
                city_id="los_angeles",
                data_type="BENCHMARK_CITY",
                source_fingerprint_sha256=rep.get("source_fingerprint_sha256"),
                split_strategy="chronological_70_15_15",
                sensor_or_station_count=rep.get("sensor_count"),
            ),
            feature_schema=build_feature_config(
                rep.get("feature_columns_used", []),
                target_column=ev.get("target_column"),
                horizon=h,
                horizon_unit="minutes",
            ),
            model_config_params={"estimator": "LinearRegression", "train_sample_count": ev.get("train_sample_count")},
            trained_at_utc=now,
            random_seed=rep.get("random_seed"),
            val_metrics=dict(ev.get("metrics", {})),
            test_metrics=t_metrics,
            baseline_comparison=b_comp,
            artifact_path=normalize_relative_path(m_path, repo_root),
            artifact_sha256=digest,
            artifact_size_bytes=m_path.stat().st_size,
            dependencies=deps,
            status=ModelStatus.EXPERIMENTAL,
            known_limitations=[
                "Historical 2012 Los Angeles METR-LA benchmark ONLY (NOT Kolkata).",
                "Baseline linear model; registered as experimental until explicit review.",
            ],
            registered_at_utc=now,
        )
        registry.register(entry, skip_if_exists=True, actor="registry_sync")
        count += 1
    return count


def _sync_m3_advanced(registry: ModelRegistry, repo_root: Path, deps: DependencyInfo, now: str) -> int:
    adv_dir = repo_root / "artifacts" / "models" / "traffic" / "metr_la" / "m3_5_advanced"
    report_path = adv_dir / "advanced_evaluation_report.json"
    eval_path = repo_root / "artifacts" / "models" / "traffic" / "metr_la" / "m3_6_evaluation" / "test_evaluation_summary.json"
    if not report_path.exists():
        return 0
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    test_rep = json.loads(eval_path.read_text(encoding="utf-8")) if eval_path.exists() else {}
    test_lookup: dict[tuple[str, int], dict[str, Any]] = {
        (str(e["model_name"]), int(e["horizon_minutes"])): e for e in test_rep.get("evaluations", [])
    }
    pers_lookup: dict[int, dict[str, Any]] = {
        int(e["horizon_minutes"]): e
        for e in test_rep.get("evaluations", [])
        if e.get("model_name") == "persistence"
    }
    count = 0
    for ev in rep.get("evaluations", []):
        m_name = str(ev["model_name"])
        h = int(ev["horizon_minutes"])
        m_path = adv_dir / f"{m_name}_{h}m.joblib"
        if not m_path.exists():
            continue
        sidecar = m_path.with_suffix(m_path.suffix + ".sha256")
        digest = sidecar.read_text(encoding="utf-8").strip() if sidecar.exists() else sha256_file(m_path)
        t_entry = test_lookup.get((m_name, h), {})
        p_entry = pers_lookup.get(h, {})
        t_metrics = dict(t_entry.get("metrics", {}))
        p_metrics = dict(p_entry.get("metrics", {}))
        b_comp = (
            BaselineComparison(
                baseline_name="persistence",
                eval_split="test",
                baseline_mae=p_metrics.get("mae"),
                baseline_rmse=p_metrics.get("rmse"),
                model_mae=t_metrics.get("mae"),
                model_rmse=t_metrics.get("rmse"),
                rmse_improvement_pct=t_entry.get("rmse_improvement_vs_persistence_pct"),
                beats_baseline_rmse=(not t_entry.get("underperforms_persistence_rmse"))
                if t_entry.get("underperforms_persistence_rmse") is not None
                else None,
            )
            if p_metrics
            else None
        )
        entry = ModelVersionEntry(
            model_key=f"metr_la:{h}m:{m_name}",
            model_name=m_name,
            version="m3_5_v1",
            module="M3",
            domain="traffic",
            task_key=f"metr_la:{h}m",
            model_type="ml",
            dataset=DatasetMetadata(
                dataset_id="metr_la",
                city_id="los_angeles",
                data_type="BENCHMARK_CITY",
                source_fingerprint_sha256=rep.get("source_fingerprint_sha256"),
                split_strategy="chronological_70_15_15",
                sensor_or_station_count=rep.get("sensor_count"),
            ),
            feature_schema=build_feature_config(
                rep.get("feature_columns_used", []),
                target_column=ev.get("target_column"),
                horizon=h,
                horizon_unit="minutes",
            ),
            model_config_params=dict(ev.get("hyperparameters", {})),
            trained_at_utc=now,
            random_seed=rep.get("random_seed"),
            val_metrics=dict(ev.get("metrics", {})),
            test_metrics=t_metrics,
            baseline_comparison=b_comp,
            artifact_path=normalize_relative_path(m_path, repo_root),
            artifact_sha256=digest,
            artifact_size_bytes=m_path.stat().st_size,
            dependencies=deps,
            status=ModelStatus.EXPERIMENTAL,
            known_limitations=[
                "Historical 2012 Los Angeles METR-LA benchmark ONLY (NOT Kolkata).",
                "Persistence retains lower overall MAE and congested (<25 mph) MAE.",
            ],
            experiment_run_id=f"m3_{rep.get('run_id', 'metr_la')}_{m_name}_{h}m",
            registered_at_utc=now,
        )
        registry.register(entry, skip_if_exists=True, actor="registry_sync")
        count += 1
    return count


def _sync_m4_dataset(
    registry: ModelRegistry,
    repo_root: Path,
    dataset_id: str,
    deps: DependencyInfo,
    now: str,
) -> int:
    out_dir = repo_root / "artifacts" / "models" / "air_quality" / dataset_id / "m4_5_advanced"
    report_path = out_dir / "advanced_evaluation_report.json"
    reg_path = out_dir / "model_registry.json"
    if not report_path.exists() or not reg_path.exists():
        return 0
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    model_sha: dict[str, str] = reg.get("model_sha256", {})
    seed = int(rep.get("random_seed", 42))
    version = str(rep.get("model_version", "m4_5_aq_v1"))

    val_lookup = {
        (str(r["pollutant"]), int(r["horizon_hours"]), str(r["model"])): r
        for r in rep.get("validation_results", [])
    }
    test_lookup = {
        (str(r["pollutant"]), int(r["horizon_hours"]), str(r["model"])): r
        for r in rep.get("test_results", [])
    }
    sel_lookup = {(str(s["pollutant"]), int(s["horizon_hours"])): s for s in rep.get("selections", [])}

    count = 0
    for fname, digest in sorted(model_sha.items()):
        m_path = out_dir / "models" / fname
        if not m_path.exists():
            continue
        # Filename pattern: {pollutant}_h{horizon}_{model_name}.joblib
        stem = fname.removesuffix(".joblib")
        parts = stem.split("_", 2)
        if len(parts) != 3 or not parts[1].startswith("h"):
            continue
        pollutant = parts[0]
        h = int(parts[1][1:])
        m_name = parts[2]
        v_row = val_lookup.get((pollutant, h, m_name), {})
        t_row = test_lookup.get((pollutant, h, m_name), {})
        sel = sel_lookup.get((pollutant, h), {})
        best_base_name = str(sel.get("best_baseline_name", "persistence"))
        best_base_rmse = sel.get("best_baseline_test_rmse")
        t_metrics = {k: t_row[k] for k in ("n_samples", "mae", "rmse", "r2", "smape_pct") if k in t_row}
        v_metrics = {k: v_row[k] for k in ("n_samples", "mae", "rmse", "r2", "smape_pct") if k in v_row}
        t_rmse = t_metrics.get("rmse")
        beats = (
            bool(float(t_rmse) < float(best_base_rmse))
            if isinstance(t_rmse, (int, float)) and isinstance(best_base_rmse, (int, float))
            else None
        )
        improv = (
            round(((float(best_base_rmse) - float(t_rmse)) / float(best_base_rmse)) * 100.0, 2)
            if isinstance(t_rmse, (int, float)) and isinstance(best_base_rmse, (int, float)) and best_base_rmse > 0
            else None
        )
        entry = ModelVersionEntry(
            model_key=f"{dataset_id}:{pollutant}:{h}h:{m_name}",
            model_name=m_name,
            version=version,
            module="M4",
            domain="air_quality",
            task_key=f"{dataset_id}:{pollutant}:{h}h",
            model_type="ml",
            dataset=DatasetMetadata(
                dataset_id=dataset_id,
                city_id=str(rep.get("city_id", "kolkata")),
                data_type=str(rep.get("data_type", "MODEL_PREDICTED")),
                source_parquet=normalize_relative_path(rep.get("source_parquet", ""), repo_root),
                source_fingerprint_sha256=rep.get("source_sha256"),
                split_strategy="chronological",
                split_row_counts=dict(rep.get("split_row_counts", {})),
                split_cutoffs_utc=dict(rep.get("split_cutoffs_utc", {})),
            ),
            feature_schema=build_feature_config(
                rep.get("feature_columns", []),
                target_column=f"target_{h}h",
                horizon=h,
                horizon_unit="hours",
                preprocessing_steps=["train_only_median_imputer", "train_only_standard_scaler_for_ridge"],
            ),
            model_config_params=_m4_default_hyperparameters(m_name, seed),
            trained_at_utc=str(rep.get("generated_at_utc", now)),
            random_seed=seed,
            val_metrics=v_metrics,
            test_metrics=t_metrics,
            baseline_comparison=BaselineComparison(
                baseline_name=best_base_name,
                eval_split="test",
                baseline_rmse=best_base_rmse,
                model_rmse=float(t_rmse) if isinstance(t_rmse, (int, float)) else None,
                rmse_improvement_pct=improv,
                beats_baseline_rmse=beats,
            ),
            artifact_path=normalize_relative_path(m_path, repo_root),
            artifact_sha256=digest,
            artifact_size_bytes=m_path.stat().st_size,
            dependencies=deps,
            status=ModelStatus.EXPERIMENTAL,
            known_limitations=[
                "Short historical window (Jan 2025 only, ~31 days; 24h horizon excluded).",
                "ML models underperformed baselines in most short-window tasks.",
                "CAMS ~45 km model-predicted grid (not point sensor) for kolkata_air_quality_cams.",
            ],
            experiment_run_id=f"m4_{dataset_id}_{pollutant}_h{h}_{m_name}_{version}",
            registered_at_utc=now,
        )
        registry.register(entry, skip_if_exists=True, actor="registry_sync")
        count += 1
    return count


def _sync_m7_transit(registry: ModelRegistry, repo_root: Path, deps: DependencyInfo, now: str) -> int:
    models_dir = repo_root / "artifacts" / "models" / "transit"
    reg_path = models_dir / "model_registry.json"
    rep_path = repo_root / "artifacts" / "reports" / "transit" / "m7_4_evaluation_report.json"
    if not reg_path.exists() or not rep_path.exists():
        return 0
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    rep = json.loads(rep_path.read_text(encoding="utf-8"))
    seed = int(rep.get("random_seed", 42))
    fps: dict[str, str] = rep.get("dataset_fingerprints", {})
    val_lookup = {(int(r["horizon_hours"]), str(r["model"])): r for r in rep.get("validation_results", [])}
    test_lookup = {(int(r["horizon_hours"]), str(r["model"])): r for r in rep.get("test_results", [])}
    sel_map = rep.get("selected_models", {})

    count = 0
    for item in reg.get("models", []):
        h = int(item["horizon_hours"])
        m_name = str(item["model"])
        m_path = models_dir / str(item["artifact_path"])
        if not m_path.exists():
            continue
        v_row = val_lookup.get((h, m_name), {})
        t_row = test_lookup.get((h, m_name), {})
        sel = sel_map.get(f"{h}h", {})
        best_base = str(sel.get("best_baseline", "seasonal_naive_168h"))
        best_base_val_rmse = sel.get("best_baseline_val_rmse")
        v_metrics = {k: v_row[k] for k in ("n_samples", "mae", "rmse", "r2") if k in v_row}
        t_metrics = {k: t_row[k] for k in ("n_samples", "mae", "rmse", "r2") if k in t_row}
        v_rmse = v_metrics.get("rmse")
        beats = (
            bool(float(v_rmse) < float(best_base_val_rmse))
            if isinstance(v_rmse, (int, float)) and isinstance(best_base_val_rmse, (int, float))
            else None
        )
        improv = (
            round(((float(best_base_val_rmse) - float(v_rmse)) / float(best_base_val_rmse)) * 100.0, 2)
            if isinstance(v_rmse, (int, float)) and isinstance(best_base_val_rmse, (int, float)) and best_base_val_rmse > 0
            else None
        )
        entry = ModelVersionEntry(
            model_key=f"nyc_mta:{h}h:{m_name}",
            model_name=m_name,
            version="m7_4_v1",
            module="M7",
            domain="transit",
            task_key=f"nyc_mta:{h}h",
            model_type="ml",
            dataset=DatasetMetadata(
                dataset_id="nyc_mta_hourly_ridership",
                city_id="nyc",
                data_type="BENCHMARK_CITY",
                source_fingerprint_sha256=fps.get("train_parquet_sha256"),
                split_strategy="global_chronological_70_15_15",
                sensor_or_station_count=386,
            ),
            feature_schema=build_feature_config(
                rep.get("feature_names", []),
                target_column=f"target_ridership_{h}h",
                horizon=h,
                horizon_unit="hours",
                preprocessing_steps=["train_only_station_borough_encoders", "median_imputer_or_native_nan"],
            ),
            model_config_params=_m7_default_hyperparameters(m_name, seed),
            trained_at_utc=str(rep.get("generated_at_utc", now)),
            random_seed=seed,
            val_metrics=v_metrics,
            test_metrics=t_metrics,
            baseline_comparison=BaselineComparison(
                baseline_name=best_base,
                eval_split="val",
                baseline_rmse=best_base_val_rmse,
                model_rmse=float(v_rmse) if isinstance(v_rmse, (int, float)) else None,
                rmse_improvement_pct=improv,
                beats_baseline_rmse=beats,
            ),
            artifact_path=normalize_relative_path(m_path, repo_root),
            artifact_sha256=str(item["sha256"]),
            artifact_size_bytes=m_path.stat().st_size,
            dependencies=deps,
            status=ModelStatus.EXPERIMENTAL,
            known_limitations=[
                "NYC MTA 386-station benchmark ONLY (does NOT represent Kolkata).",
                "Upstream DST fall-back collapse at 2026-11-01T05:00:00Z preserved as explicit gap.",
            ],
            experiment_run_id=f"m7_nyc_mta_h{h}_{m_name}_v1",
            registered_at_utc=now,
        )
        registry.register(entry, skip_if_exists=True, actor="registry_sync")
        count += 1
    return count


def sync_existing_models_to_registry(
    registry: ModelRegistry,
    *,
    root: Path | None = None,
    export_manifest: bool = True,
) -> dict[str, int]:
    """Idempotently register all 108 persisted M3/M4/M7 `.joblib` models as ``experimental``."""
    repo_root = (root or get_repo_root()).resolve()
    deps = _dependency_snapshot(repo_root)
    now = datetime.now(UTC).isoformat()

    counts = {
        "m3_baselines": _sync_m3_baselines(registry, repo_root, deps, now),
        "m3_advanced": _sync_m3_advanced(registry, repo_root, deps, now),
        "m4_cams": _sync_m4_dataset(registry, repo_root, "kolkata_air_quality_cams", deps, now),
        "m4_openaq": _sync_m4_dataset(registry, repo_root, "air_quality_observations", deps, now),
        "m7_transit": _sync_m7_transit(registry, repo_root, deps, now),
    }
    counts["total"] = sum(counts.values())
    if export_manifest:
        registry.export_manifest()
    return counts
