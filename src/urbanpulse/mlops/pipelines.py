"""M11.4 — Representative 8-stage UrbanPulse ML pipelines (M4 live AQ + M7 verify-only)."""

from __future__ import annotations

import json
import math
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from urbanpulse.air_quality.advanced_models import (
    ADVANCED_MODEL_NAMES,
    _build_estimator,
    save_trusted_aq_model,
)
from urbanpulse.air_quality.baselines import compute_aq_metrics, predict_baselines_for_split
from urbanpulse.air_quality.features import build_aq_feature_splits
from urbanpulse.mlops.adapters import _m4_default_hyperparameters
from urbanpulse.mlops.pipeline import PipelineContext, PipelineStage, StageOutcome
from urbanpulse.mlops.registry import ModelRegistry
from urbanpulse.mlops.registry_schemas import DependencyInfo, ModelStatus, ModelVersionEntry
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


def build_kolkata_aq_8stage_stages(
    *,
    pollutant: str = "pm25",
    horizon_hours: int = 1,
    models: tuple[str, ...] = ADVANCED_MODEL_NAMES,
    tracker_dir: Path | None = None,
    registry_dir: Path | None = None,
) -> list[PipelineStage]:
    """Build the 8-stage reproducible Kolkata AQ pipeline reusing M4 feature/eval logic."""

    def _data_validation(ctx: PipelineContext) -> StageOutcome:
        src = ctx.repo_root / "data" / "curated" / "air_quality" / "kolkata_aq_weather_aligned.parquet"
        if not src.exists():
            raise FileNotFoundError(f"Curated AQ Parquet missing: {src.name}")
        df = pd.read_parquet(src)
        required = {"station_id", "timestamp_utc", "timestamp_local", "dataset_id", "data_type", pollutant}
        missing_cols = sorted(required - set(df.columns))
        src_sha = sha256_file(src)
        null_rate = float(df[pollutant].isna().mean()) if pollutant in df.columns and len(df) else 1.0
        ctx.state["source_path"] = src
        ctx.state["source_sha256"] = src_sha
        ctx.state["raw_df"] = df
        return StageOutcome(
            outputs={
                "source_parquet": normalize_relative_path(src, ctx.repo_root),
                "dataset_id": str(df["dataset_id"].iloc[0]) if "dataset_id" in df.columns and len(df) else "unknown",
                "data_type": str(df["data_type"].iloc[0]) if "data_type" in df.columns and len(df) else "unknown",
                "row_count": int(len(df)),
                "missing_cols": missing_cols,
            },
            metrics={"target_null_rate": round(null_rate, 4)},
            validation_checks={
                "source_non_empty": len(df) > 0,
                "required_columns_present": len(missing_cols) == 0,
                "target_null_rate_below_50pct": null_rate < 0.5,
            },
            artifact_hashes={normalize_relative_path(src, ctx.repo_root): src_sha},
        )

    def _data_preparation(ctx: PipelineContext) -> StageOutcome:
        df: pd.DataFrame = ctx.state["raw_df"]
        prep_dir = ctx.run_dir / "02_data_preparation"
        prep_dir.mkdir(parents=True, exist_ok=True)
        snap = df.sort_values(["station_id", "timestamp_utc"]).drop_duplicates(
            subset=["station_id", "timestamp_utc"]
        ).reset_index(drop=True)
        snap_path = prep_dir / "aligned_snapshot.parquet"
        snap.to_parquet(snap_path, index=False)
        snap_sha = sha256_file(snap_path)
        ctx.state["prepared_df"] = snap
        ctx.state["snapshot_path"] = snap_path
        ctx.state["dataset_id"] = str(snap["dataset_id"].iloc[0])
        ctx.state["data_type"] = str(snap["data_type"].iloc[0])
        return StageOutcome(
            outputs={
                "snapshot_parquet": normalize_relative_path(snap_path, ctx.repo_root),
                "rows_in": int(len(df)),
                "rows_out": int(len(snap)),
                "duplicates_removed": int(len(df) - len(snap)),
            },
            validation_checks={"snapshot_non_empty": len(snap) > 0, "no_duplicate_keys": len(snap) == len(df)},
            artifact_hashes={normalize_relative_path(snap_path, ctx.repo_root): snap_sha},
        )

    def _feature_engineering(ctx: PipelineContext) -> StageOutcome:
        snap: pd.DataFrame = ctx.state["prepared_df"]
        feat_dir = ctx.run_dir / "03_feature_engineering"
        feat_dir.mkdir(parents=True, exist_ok=True)
        tr_df, va_df, te_df, split_meta = build_aq_feature_splits(snap, target_pollutant=pollutant)
        feat_cols: list[str] = split_meta["feature_columns"]
        target_col = f"target_{horizon_hours}h"
        supported = horizon_hours in split_meta["supported_horizons_hours"]

        # Explicit chronological leakage verification
        tr_max = pd.to_datetime(tr_df["timestamp_utc"]).max()
        va_min = pd.to_datetime(va_df["timestamp_utc"]).min()
        va_max = pd.to_datetime(va_df["timestamp_utc"]).max()
        te_min = pd.to_datetime(te_df["timestamp_utc"]).min()
        no_train_val_overlap = bool(tr_max < va_min)
        no_val_test_overlap = bool(va_max < te_min)

        schema_path = feat_dir / "feature_schema.json"
        schema_path.write_text(
            json.dumps(
                {
                    "pollutant": pollutant,
                    "horizon_hours": horizon_hours,
                    "target_column": target_col,
                    "feature_columns": feat_cols,
                    "split_row_counts": split_meta["split_row_counts"],
                    "split_cutoffs_utc": split_meta["split_cutoffs_utc"],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        ctx.state.update(
            {
                "train_df": tr_df,
                "val_df": va_df,
                "test_df": te_df,
                "split_meta": split_meta,
                "feature_cols": feat_cols,
                "target_col": target_col,
            }
        )
        return StageOutcome(
            outputs={
                "feature_count": len(feat_cols),
                "target_column": target_col,
                "split_row_counts": split_meta["split_row_counts"],
                "feature_schema_json": normalize_relative_path(schema_path, ctx.repo_root),
            },
            validation_checks={
                "horizon_supported": supported,
                "target_column_exists": target_col in tr_df.columns,
                "no_train_val_temporal_overlap": no_train_val_overlap,
                "no_val_test_temporal_overlap": no_val_test_overlap,
            },
            artifact_hashes={normalize_relative_path(schema_path, ctx.repo_root): sha256_file(schema_path)},
        )

    def _training(ctx: PipelineContext) -> StageOutcome:
        tr_df: pd.DataFrame = ctx.state["train_df"]
        feat_cols: list[str] = ctx.state["feature_cols"]
        target_col: str = ctx.state["target_col"]
        seed = ctx.config.random_seed

        tr_mask = tr_df[target_col].notna()
        tr_x = tr_df.loc[tr_mask, feat_cols]
        tr_y = tr_df.loc[tr_mask, target_col].to_numpy(dtype="float64")

        trained: dict[str, Any] = {}
        fit_times: dict[str, float] = {}
        for m_name in models:
            t0 = time.perf_counter()
            est = _build_estimator(m_name, random_seed=seed)
            est.fit(tr_x, tr_y)
            trained[m_name] = est
            fit_times[m_name] = round(time.perf_counter() - t0, 4)

        ctx.state["trained_estimators"] = trained
        ctx.state["fit_times"] = fit_times
        ctx.state["train_samples"] = int(len(tr_x))
        return StageOutcome(
            outputs={"models_trained": list(trained.keys()), "train_samples": int(len(tr_x)), "random_seed": seed},
            metrics={"fit_seconds": fit_times},
            validation_checks={"all_models_fitted": len(trained) == len(models), "train_samples_positive": len(tr_x) > 0},
        )

    def _validation(ctx: PipelineContext) -> StageOutcome:
        va_df: pd.DataFrame = ctx.state["val_df"]
        feat_cols: list[str] = ctx.state["feature_cols"]
        target_col: str = ctx.state["target_col"]
        trained: dict[str, Any] = ctx.state["trained_estimators"]

        va_mask = va_df[target_col].notna()
        va_x = va_df.loc[va_mask, feat_cols]
        va_y = va_df.loc[va_mask, target_col].to_numpy(dtype="float64")

        val_metrics_map: dict[str, dict[str, Any]] = {}
        all_finite = True
        for m_name, est in trained.items():
            preds = est.predict(va_x)
            if not np.all(np.isfinite(preds)):
                all_finite = False
            val_metrics_map[m_name] = compute_aq_metrics(va_y, preds)

        selected = min(
            val_metrics_map,
            key=lambda k: float(val_metrics_map[k]["rmse"])
            if val_metrics_map[k]["rmse"] is not None
            else float("inf"),
        )
        ctx.state["val_metrics_map"] = val_metrics_map
        ctx.state["selected_model"] = selected
        return StageOutcome(
            outputs={"selected_on_val": selected, "selection_criterion": "lowest_validation_rmse"},
            metrics=val_metrics_map,
            validation_checks={"predictions_all_finite": all_finite, "val_samples_positive": len(va_x) > 0},
        )

    def _evaluation(ctx: PipelineContext) -> StageOutcome:
        tr_df: pd.DataFrame = ctx.state["train_df"]
        te_df: pd.DataFrame = ctx.state["test_df"]
        feat_cols: list[str] = ctx.state["feature_cols"]
        target_col: str = ctx.state["target_col"]
        trained: dict[str, Any] = ctx.state["trained_estimators"]
        selected: str = ctx.state["selected_model"]

        te_mask = te_df[target_col].notna()
        te_x = te_df.loc[te_mask, feat_cols]
        te_y = te_df.loc[te_mask, target_col].to_numpy(dtype="float64")

        test_metrics_map: dict[str, dict[str, Any]] = {}
        for m_name, est in trained.items():
            test_metrics_map[m_name] = compute_aq_metrics(te_y, est.predict(te_x))

        base_df = predict_baselines_for_split(tr_df, te_df, horizon_hours=horizon_hours)
        base_valid = base_df.loc[np.isfinite(base_df["y_true"])].reset_index(drop=True)
        baseline_map: dict[str, dict[str, Any]] = {}
        best_base_name = ""
        best_base_rmse = float("inf")
        for b_name, b_col in (
            ("persistence", "pred_persistence"),
            ("historical_average", "pred_historical_average"),
            ("diurnal_seasonal_naive_24h", "pred_diurnal_seasonal_naive_24h"),
        ):
            bm = compute_aq_metrics(
                base_valid["y_true"].to_numpy(dtype="float64"),
                base_valid[b_col].to_numpy(dtype="float64"),
            )
            baseline_map[b_name] = bm
            if bm["rmse"] is not None and float(bm["rmse"]) < best_base_rmse:
                best_base_rmse = float(bm["rmse"])
                best_base_name = b_name

        sel_rmse = test_metrics_map[selected].get("rmse")
        beats = bool(sel_rmse is not None and float(sel_rmse) < best_base_rmse)
        if not beats:
            ctx.state.setdefault("notes", []).append(
                f"Honest disclosure: val-selected {selected} (test RMSE={sel_rmse}) "
                f"did not beat {best_base_name} (test RMSE={best_base_rmse})."
            )
        ctx.state["test_metrics_map"] = test_metrics_map
        ctx.state["baseline_map"] = baseline_map
        ctx.state["best_base_name"] = best_base_name
        ctx.state["best_base_rmse"] = best_base_rmse if math.isfinite(best_base_rmse) else None
        return StageOutcome(
            outputs={
                "selected_model": selected,
                "best_baseline_name": best_base_name,
                "best_baseline_test_rmse": ctx.state["best_base_rmse"],
                "selected_beats_best_baseline": beats,
            },
            metrics={"models": test_metrics_map, "baselines": baseline_map},
            validation_checks={"test_samples_positive": len(te_x) > 0, "baseline_evaluated": bool(best_base_name)},
        )

    def _artifact_generation(ctx: PipelineContext) -> StageOutcome:
        art_dir = ctx.run_dir / "07_artifacts"
        art_dir.mkdir(parents=True, exist_ok=True)
        trained: dict[str, Any] = ctx.state["trained_estimators"]
        saved_paths: dict[str, Path] = {}
        hashes: dict[str, str] = {}
        all_verified = True

        for m_name, est in trained.items():
            m_path = art_dir / f"{pollutant}_h{horizon_hours}_{m_name}.joblib"
            digest = save_trusted_aq_model(est, m_path)
            saved_paths[m_name] = m_path
            rel = normalize_relative_path(m_path, ctx.repo_root)
            hashes[rel] = digest
            if sha256_file(m_path) != digest:
                all_verified = False

        eval_path = art_dir / "evaluation_report.json"
        eval_payload = {
            "pipeline_name": ctx.config.pipeline_name,
            "run_id": ctx.config.run_id,
            "pollutant": pollutant,
            "horizon_hours": horizon_hours,
            "random_seed": ctx.config.random_seed,
            "selected_model": ctx.state["selected_model"],
            "val_metrics": ctx.state["val_metrics_map"],
            "test_metrics": ctx.state["test_metrics_map"],
            "baseline_metrics": ctx.state["baseline_map"],
        }
        eval_path.write_text(json.dumps(eval_payload, indent=2), encoding="utf-8")
        hashes[normalize_relative_path(eval_path, ctx.repo_root)] = sha256_file(eval_path)

        ctx.state["saved_model_paths"] = saved_paths
        ctx.state["eval_report_path"] = eval_path
        ctx.state["model_hashes"] = {m: sha256_file(p) for m, p in saved_paths.items()}
        return StageOutcome(
            outputs={
                "artifacts_dir": normalize_relative_path(art_dir, ctx.repo_root),
                "artifact_count": len(saved_paths),
            },
            validation_checks={"all_checksums_verified": all_verified},
            artifact_hashes=hashes,
        )

    def _registry_integration(ctx: PipelineContext) -> StageOutcome:
        tracker = ExperimentTracker(tracker_dir, repo_root=ctx.repo_root)
        registry = ModelRegistry(registry_dir, repo_root=ctx.repo_root)
        env = capture_environment(repo_root=ctx.repo_root)
        deps = DependencyInfo(python_version=env.python_version, package_versions=env.package_versions)
        now = datetime.now(UTC).isoformat()

        dataset_id = str(ctx.state["dataset_id"])
        data_type = str(ctx.state["data_type"])
        split_meta = ctx.state["split_meta"]
        feat_cfg = build_feature_config(
            ctx.state["feature_cols"],
            target_column=ctx.state["target_col"],
            horizon=horizon_hours,
            horizon_unit="hours",
            preprocessing_steps=["train_only_median_imputer", "train_only_standard_scaler_for_ridge"],
        )
        ds_meta = DatasetMetadata(
            dataset_id=dataset_id,
            city_id="kolkata",
            data_type=data_type,
            source_parquet=normalize_relative_path(ctx.state["source_path"], ctx.repo_root),
            source_fingerprint_sha256=ctx.state["source_sha256"],
            split_strategy="chronological",
            split_row_counts=dict(split_meta["split_row_counts"]),
            split_cutoffs_utc=dict(split_meta["split_cutoffs_utc"]),
        )
        best_base_name = str(ctx.state["best_base_name"])
        best_base_rmse = ctx.state["best_base_rmse"]

        reg_keys: list[str] = []
        exp_ids: list[str] = []
        for m_name in models:
            m_path: Path = ctx.state["saved_model_paths"][m_name]
            digest: str = ctx.state["model_hashes"][m_name]
            v_metrics = ctx.state["val_metrics_map"][m_name]
            t_metrics = ctx.state["test_metrics_map"][m_name]
            t_rmse = t_metrics.get("rmse")
            improv = (
                round(((float(best_base_rmse) - float(t_rmse)) / float(best_base_rmse)) * 100.0, 2)
                if isinstance(t_rmse, (int, float)) and isinstance(best_base_rmse, (int, float)) and best_base_rmse > 0
                else None
            )
            b_comp = BaselineComparison(
                baseline_name=best_base_name,
                eval_split="test",
                baseline_rmse=best_base_rmse,
                model_rmse=float(t_rmse) if isinstance(t_rmse, (int, float)) else None,
                rmse_improvement_pct=improv,
                beats_baseline_rmse=(float(t_rmse) < float(best_base_rmse))
                if isinstance(t_rmse, (int, float)) and isinstance(best_base_rmse, (int, float))
                else None,
            )
            exp_run_id = f"pipe_{ctx.config.run_id}_{m_name}"
            tracker.log_run(
                ExperimentRecord(
                    experiment_id=ctx.config.pipeline_name,
                    run_id=exp_run_id,
                    module=ctx.config.module,
                    domain=ctx.config.domain,
                    model_id=f"{dataset_id}_{pollutant}_h{horizon_hours}_{m_name}",
                    model_name=m_name,
                    model_version=ctx.config.model_version,
                    task_key=ctx.config.task_key,
                    status=ExperimentStatus.COMPLETED,
                    is_backfill_import=False,
                    started_at_utc=now,
                    finished_at_utc=now,
                    duration_seconds=ctx.state["fit_times"][m_name],
                    random_seed=ctx.config.random_seed,
                    training_config={"pipeline_run_id": ctx.config.run_id, "selected_on_val": ctx.state["selected_model"] == m_name},
                    hyperparameters=_m4_default_hyperparameters(m_name, ctx.config.random_seed),
                    dataset=ds_meta,
                    features=feat_cfg,
                    val_metrics=v_metrics,
                    test_metrics=t_metrics,
                    baseline_comparison=b_comp,
                    artifacts=[
                        ArtifactRef(
                            role="model",
                            relative_path=normalize_relative_path(m_path, ctx.repo_root),
                            sha256=digest,
                            size_bytes=m_path.stat().st_size,
                        )
                    ],
                    environment=env,
                    reproduce_command=(
                        f".\\.venv\\Scripts\\python.exe scripts\\mlops_pipeline.py run-aq-pm25 "
                        f"--pollutant {pollutant} --horizon {horizon_hours} --seed {ctx.config.random_seed}"
                    ),
                )
            )
            exp_ids.append(exp_run_id)

            model_key = f"pipeline:{dataset_id}:{pollutant}:{horizon_hours}h:{m_name}"
            entry = registry.register(
                ModelVersionEntry(
                    model_key=model_key,
                    model_name=m_name,
                    version=ctx.config.model_version,
                    module=ctx.config.module,
                    domain=ctx.config.domain,
                    task_key=ctx.config.task_key,
                    model_type="ml",
                    dataset=ds_meta,
                    feature_schema=feat_cfg,
                    model_config_params=_m4_default_hyperparameters(m_name, ctx.config.random_seed),
                    trained_at_utc=now,
                    random_seed=ctx.config.random_seed,
                    val_metrics=v_metrics,
                    test_metrics=t_metrics,
                    baseline_comparison=b_comp,
                    artifact_path=normalize_relative_path(m_path, ctx.repo_root),
                    artifact_sha256=digest,
                    artifact_size_bytes=m_path.stat().st_size,
                    dependencies=deps,
                    status=ModelStatus.EXPERIMENTAL,
                    known_limitations=[
                        "Registered automatically as experimental — NOT promoted to production.",
                        "Short Jan 2025 CAMS ~45 km window.",
                    ],
                    experiment_run_id=exp_run_id,
                    registered_at_utc=now,
                ),
                skip_if_exists=True,
                actor="mlops_pipeline",
            )
            reg_keys.append(f"{entry.model_key}@{entry.version}")

        registry.export_manifest()
        ctx.state["registered_model_keys"] = reg_keys
        ctx.state["experiment_run_ids"] = exp_ids
        all_experimental = all(
            registry.get(k.split("@")[0], k.split("@")[1]) is not None
            and registry.get(k.split("@")[0], k.split("@")[1]).status == ModelStatus.EXPERIMENTAL  # type: ignore[union-attr]
            for k in reg_keys
        )
        return StageOutcome(
            outputs={
                "registered_models": reg_keys,
                "experiment_run_ids": exp_ids,
                "all_registered_as_experimental": all_experimental,
            },
            validation_checks={"models_registered": len(reg_keys) == len(models), "none_auto_promoted": all_experimental},
        )

    return [
        PipelineStage("data_validation", (), _data_validation),
        PipelineStage("data_preparation", ("data_validation",), _data_preparation),
        PipelineStage("feature_engineering", ("data_preparation",), _feature_engineering),
        PipelineStage("training", ("feature_engineering",), _training),
        PipelineStage("validation", ("training",), _validation),
        PipelineStage("evaluation", ("validation",), _evaluation),
        PipelineStage("artifact_generation", ("evaluation",), _artifact_generation),
        PipelineStage("registry_integration", ("artifact_generation",), _registry_integration),
    ]


def build_nyc_mta_verify_8stage_stages(
    *,
    horizon_hours: int = 1,
    registry_dir: Path | None = None,
) -> list[PipelineStage]:
    """Build a non-retraining 8-stage verification DAG for persisted M7.4 NYC MTA models."""

    def _data_validation(ctx: PipelineContext) -> StageOutcome:
        val_pq = ctx.repo_root / "data" / "curated" / "transit" / "nyc_mta_features_val.parquet"
        test_pq = ctx.repo_root / "data" / "curated" / "transit" / "nyc_mta_features_test.parquet"
        ok = val_pq.exists() and test_pq.exists()
        hashes: dict[str, str] = {}
        if val_pq.exists():
            hashes[normalize_relative_path(val_pq, ctx.repo_root)] = sha256_file(val_pq)
        if test_pq.exists():
            hashes[normalize_relative_path(test_pq, ctx.repo_root)] = sha256_file(test_pq)
        return StageOutcome(
            outputs={"val_parquet_present": val_pq.exists(), "test_parquet_present": test_pq.exists()},
            validation_checks={"curated_splits_present": ok},
            artifact_hashes=hashes,
        )

    def _data_preparation(ctx: PipelineContext) -> StageOutcome:
        rep_path = ctx.repo_root / "artifacts" / "reports" / "transit" / "m7_4_evaluation_report.json"
        if not rep_path.exists():
            raise FileNotFoundError("m7_4_evaluation_report.json not found")
        rep = json.loads(rep_path.read_text(encoding="utf-8"))
        ctx.state["m7_report"] = rep
        return StageOutcome(
            outputs={"report_stage": rep.get("stage"), "horizon_hours": horizon_hours, "mode": "verify_only_no_retrain"},
            validation_checks={"horizon_supported": horizon_hours in rep.get("horizons_hours", [])},
        )

    def _feature_engineering(ctx: PipelineContext) -> StageOutcome:
        rep = ctx.state["m7_report"]
        feats = rep.get("feature_names", [])
        f_cfg = build_feature_config(feats, horizon=horizon_hours, horizon_unit="hours")
        ctx.state["m7_feature_hash"] = f_cfg.feature_hash_sha256
        return StageOutcome(
            outputs={"feature_count": f_cfg.feature_count, "feature_hash_sha256": f_cfg.feature_hash_sha256},
            validation_checks={"expected_38_features": f_cfg.feature_count == 38},
        )

    def _training(ctx: PipelineContext) -> StageOutcome:
        rep = ctx.state["m7_report"]
        entries = [m for m in rep.get("model_registry", []) if int(m["horizon_hours"]) == horizon_hours]
        ctx.state["m7_models"] = entries
        return StageOutcome(
            outputs={"retrained": False, "persisted_models_found": len(entries)},
            validation_checks={"three_models_available": len(entries) == 3},
        )

    def _validation(ctx: PipelineContext) -> StageOutcome:
        rep = ctx.state["m7_report"]
        sel = rep.get("selected_models", {}).get(f"{horizon_hours}h", {})
        return StageOutcome(
            outputs={"selected_model": sel.get("selected_model")},
            metrics=dict(sel.get("val_metrics", {})),
            validation_checks={"beats_all_baselines_on_val": bool(sel.get("beats_all_baselines_on_val"))},
        )

    def _evaluation(ctx: PipelineContext) -> StageOutcome:
        rep = ctx.state["m7_report"]
        sel = rep.get("selected_models", {}).get(f"{horizon_hours}h", {})
        return StageOutcome(
            outputs={"selected_model": sel.get("selected_model")},
            metrics=dict(sel.get("test_metrics", {})),
            validation_checks={"test_rmse_recorded": sel.get("test_metrics", {}).get("rmse") is not None},
        )

    def _artifact_generation(ctx: PipelineContext) -> StageOutcome:
        models_dir = ctx.repo_root / "artifacts" / "models" / "transit"
        hashes: dict[str, str] = {}
        all_ok = True
        for item in ctx.state["m7_models"]:
            p = models_dir / str(item["artifact_path"])
            if not p.exists():
                all_ok = False
                continue
            actual = sha256_file(p)
            hashes[normalize_relative_path(p, ctx.repo_root)] = actual
            if actual != str(item["sha256"]):
                all_ok = False
        return StageOutcome(
            outputs={"verified_binaries": len(hashes)},
            validation_checks={"all_m7_checksums_match": all_ok and len(hashes) == 3},
            artifact_hashes=hashes,
        )

    def _registry_integration(ctx: PipelineContext) -> StageOutcome:
        registry = ModelRegistry(registry_dir, repo_root=ctx.repo_root)
        matches = registry.list_models(module="M7", task_key=f"nyc_mta:{horizon_hours}h")
        ok = len(matches) == 3 and all(registry.verify_artifact(m.model_key, m.version).integrity_ok for m in matches)
        ctx.state["registered_model_keys"] = [f"{m.model_key}@{m.version}" for m in matches]
        return StageOutcome(
            outputs={"registry_entries_verified": len(matches)},
            validation_checks={"registry_entries_intact": ok},
        )

    return [
        PipelineStage("data_validation", (), _data_validation),
        PipelineStage("data_preparation", ("data_validation",), _data_preparation),
        PipelineStage("feature_engineering", ("data_preparation",), _feature_engineering),
        PipelineStage("training", ("feature_engineering",), _training),
        PipelineStage("validation", ("training",), _validation),
        PipelineStage("evaluation", ("validation",), _evaluation),
        PipelineStage("artifact_generation", ("evaluation",), _artifact_generation),
        PipelineStage("registry_integration", ("artifact_generation",), _registry_integration),
    ]
