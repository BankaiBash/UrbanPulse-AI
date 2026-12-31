"""Module 3.5 — Advanced CPU-efficient traffic forecasting models (HistGradientBoosting & RandomForest)."""

from __future__ import annotations

import gc
import hashlib
import json
import logging
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.pipeline import Pipeline

from urbanpulse.common.config import get_paths
from urbanpulse.common.logging_utils import get_logger, log_event
from urbanpulse.ingestion.storage import write_manifest
from urbanpulse.traffic.baselines import DEFAULT_LINEAR_FEATURES, compute_regression_metrics
from urbanpulse.traffic.models import (
    AdvancedExperimentReport,
    AdvancedModelEvaluation,
    AdvancedModelTrainingConfig,
    BaselineComparisonEntry,
    FeatureImportanceEntry,
)
from urbanpulse.traffic.registry import get_traffic_dataset_spec

logger = get_logger("urbanpulse.traffic.advanced_models")

ADVANCED_MODEL_FEATURES: tuple[str, ...] = (
    "sensor_index",
    *DEFAULT_LINEAR_FEATURES,
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _save_trusted_model(model: Any, artifact_path: Path) -> str:
    """Persist a scikit-learn model via joblib and write its SHA-256 sidecar checksum."""
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, artifact_path, compress=3)
    digest = _sha256_file(artifact_path)
    artifact_path.with_suffix(artifact_path.suffix + ".sha256").write_text(
        digest, encoding="utf-8"
    )
    return digest


def load_trusted_traffic_model(
    artifact_path: Path,
    *,
    trusted_root: Path | None = None,
) -> Any:
    """Safely load a serialized traffic model only from inside the trusted artifacts directory.

    Verifies path containment and `.sha256` integrity sidecar before deserializing.
    """
    resolved = artifact_path.resolve()
    allowed_dir = (trusted_root or (get_paths().root / "artifacts" / "models" / "traffic")).resolve()
    try:
        resolved.relative_to(allowed_dir)
    except ValueError as exc:
        raise ValueError(
            f"Refusing to load model outside trusted directory '{allowed_dir}': {resolved}"
        ) from exc

    if not resolved.exists():
        raise FileNotFoundError(f"Model artifact not found: {resolved}")

    sidecar = resolved.with_suffix(resolved.suffix + ".sha256")
    if not sidecar.exists():
        raise ValueError(f"Missing integrity checksum sidecar for {resolved.name}.")
    expected = sidecar.read_text(encoding="utf-8").strip()
    actual = _sha256_file(resolved)
    if actual != expected:
        raise ValueError(
            f"Checksum mismatch for {resolved.name}: expected {expected}, got {actual}."
        )
    return joblib.load(resolved)


def _top_importances(names: list[str], scores: np.ndarray, top_k: int = 10) -> list[FeatureImportanceEntry]:
    pairs = sorted(
        zip(names, scores.tolist(), strict=True),
        key=lambda x: abs(x[1]),
        reverse=True,
    )[:top_k]
    return [FeatureImportanceEntry(feature=f, importance=round(float(v), 6)) for f, v in pairs]


def train_and_evaluate_advanced_on_frames(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    *,
    config: AdvancedModelTrainingConfig | None = None,
    artifacts_dir: Path,
    baseline_report: dict[str, Any] | None = None,
) -> AdvancedExperimentReport:
    """Train RandomForest and HistGradientBoosting on train_df and evaluate strictly on val_df."""
    t_start = time.perf_counter()
    cfg = config or AdvancedModelTrainingConfig()
    spec = get_traffic_dataset_spec(cfg.dataset_id)
    run_id = f"m3_adv_{uuid.uuid4().hex[:12]}"
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    np.random.seed(cfg.random_seed)

    tr_sensors = sorted(train_df["sensor_id"].astype(str).unique())
    scope_label: Literal["FULL_NETWORK", "SENSOR_SUBSET"]
    if cfg.max_sensors is not None and cfg.max_sensors < len(tr_sensors):
        selected = set(tr_sensors[: cfg.max_sensors])
        tr_work = train_df.loc[train_df["sensor_id"].astype(str).isin(selected)].copy()
        va_work = val_df.loc[val_df["sensor_id"].astype(str).isin(selected)].copy()
        scope_label = "SENSOR_SUBSET"
    else:
        selected = set(tr_sensors)
        tr_work = train_df
        va_work = val_df
        scope_label = "FULL_NETWORK"

    feature_cols = [c for c in ADVANCED_MODEL_FEATURES if c in tr_work.columns]
    if "speed_at_t_mph" not in feature_cols:
        raise ValueError("Required feature 'speed_at_t_mph' missing from feature frames.")

    evaluations: list[AdvancedModelEvaluation] = []
    comparisons: list[BaselineComparisonEntry] = []

    for h_min in cfg.horizons_minutes:
        t_col = f"target_speed_{h_min}m"
        if t_col not in tr_work.columns or t_col not in va_work.columns:
            raise ValueError(f"Target column '{t_col}' missing from feature splits.")

        tr_mask = tr_work[t_col].notna() & tr_work["speed_at_t_mph"].notna()
        va_mask = va_work[t_col].notna() & va_work["speed_at_t_mph"].notna()

        tr_h = tr_work.loc[tr_mask]
        va_h = va_work.loc[va_mask]
        x_tr = tr_h[feature_cols].to_numpy(dtype=np.float32)
        y_tr = tr_h[t_col].to_numpy(dtype=np.float32)
        x_va = va_h[feature_cols].to_numpy(dtype=np.float32)
        y_va = va_h[t_col].to_numpy(dtype=np.float64)
        n_train = int(len(tr_h))

        # 1. HistGradientBoostingRegressor (handles NaNs and float32 natively)
        t0 = time.perf_counter()
        hgb_params: dict[str, Any] = {
            "max_iter": cfg.hgb_max_iter,
            "learning_rate": cfg.hgb_learning_rate,
            "max_leaf_nodes": cfg.hgb_max_leaf_nodes,
            "min_samples_leaf": cfg.hgb_min_samples_leaf,
            "early_stopping": True,
            "validation_fraction": 0.1,
            "n_iter_no_change": 10,
            "random_state": cfg.random_seed,
        }
        hgb = HistGradientBoostingRegressor(**hgb_params)
        hgb.fit(x_tr, y_tr)
        hgb_fit_s = round(time.perf_counter() - t0, 3)

        hgb_pred = hgb.predict(x_va).astype(np.float64)
        hgb_metrics = compute_regression_metrics(y_va, hgb_pred)

        hgb_imp: list[FeatureImportanceEntry] = []
        if cfg.compute_permutation_importance and len(x_va) > 0:
            rng = np.random.default_rng(cfg.random_seed)
            sub_n = min(cfg.importance_sample_size, len(x_va))
            idx = rng.choice(len(x_va), size=sub_n, replace=False)
            perm = permutation_importance(
                hgb,
                x_va[idx],
                y_va[idx],
                n_repeats=3,
                random_state=cfg.random_seed,
                n_jobs=1,
            )
            hgb_imp = _top_importances(feature_cols, perm.importances_mean)

        hgb_art = artifacts_dir / f"hist_gradient_boosting_{h_min}m.joblib"
        hgb_sha = _save_trusted_model(hgb, hgb_art)
        evaluations.append(
            AdvancedModelEvaluation(
                model_name="hist_gradient_boosting",
                horizon_minutes=h_min,
                target_column=t_col,
                eval_split="val",
                metrics=hgb_metrics,
                train_sample_count=n_train,
                fit_seconds=hgb_fit_s,
                hyperparameters=hgb_params,
                top_feature_importances=hgb_imp,
                artifact_path=str(hgb_art),
                artifact_sha256=hgb_sha,
            )
        )

        # 2. RandomForestRegressor (CPU-bounded via max_samples)
        t0 = time.perf_counter()
        effective_max_samples = (
            min(cfg.rf_max_samples, n_train) if cfg.rf_max_samples is not None else None
        )
        rf_params: dict[str, Any] = {
            "n_estimators": cfg.rf_n_estimators,
            "max_depth": cfg.rf_max_depth,
            "min_samples_leaf": cfg.rf_min_samples_leaf,
            "max_samples": effective_max_samples,
            "max_features": "sqrt",
            "n_jobs": -1,
            "random_state": cfg.random_seed,
        }
        rf_pipe = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("regressor", RandomForestRegressor(**rf_params)),
            ]
        )
        rf_pipe.fit(x_tr, y_tr)
        rf_fit_s = round(time.perf_counter() - t0, 3)

        rf_pred = rf_pipe.predict(x_va).astype(np.float64)
        rf_metrics = compute_regression_metrics(y_va, rf_pred)
        rf_est: RandomForestRegressor = rf_pipe.named_steps["regressor"]
        rf_imp = _top_importances(feature_cols, rf_est.feature_importances_)

        rf_art = artifacts_dir / f"random_forest_{h_min}m.joblib"
        rf_sha = _save_trusted_model(rf_pipe, rf_art)
        evaluations.append(
            AdvancedModelEvaluation(
                model_name="random_forest",
                horizon_minutes=h_min,
                target_column=t_col,
                eval_split="val",
                metrics=rf_metrics,
                train_sample_count=n_train,
                fit_seconds=rf_fit_s,
                hyperparameters=rf_params,
                top_feature_importances=rf_imp,
                artifact_path=str(rf_art),
                artifact_sha256=rf_sha,
            )
        )

        # Validation-only comparison against Module 3.4 baselines
        pers_rmse: float | None = None
        lr_rmse: float | None = None
        if baseline_report is not None:
            for ev in baseline_report.get("evaluations", []):
                if ev.get("horizon_minutes") == h_min:
                    if ev.get("model_name") == "persistence":
                        pers_rmse = float(ev["metrics"]["rmse"])
                    elif ev.get("model_name") == "linear_regression":
                        lr_rmse = float(ev["metrics"]["rmse"])
        else:
            pers_pred = va_h["speed_at_t_mph"].to_numpy(dtype=np.float64)
            pers_rmse = compute_regression_metrics(y_va, pers_pred).rmse

        candidates: dict[str, float] = {
            "hist_gradient_boosting": hgb_metrics.rmse,
            "random_forest": rf_metrics.rmse,
        }
        if pers_rmse is not None:
            candidates["persistence"] = pers_rmse
        if lr_rmse is not None:
            candidates["linear_regression"] = lr_rmse

        best_name = min(candidates, key=lambda k: candidates[k])
        best_rmse = candidates[best_name]
        imp_pct = (
            round((pers_rmse - best_rmse) / pers_rmse * 100.0, 2)
            if (pers_rmse is not None and pers_rmse > 0)
            else None
        )
        comparisons.append(
            BaselineComparisonEntry(
                horizon_minutes=h_min,
                best_model_by_rmse=best_name,
                best_val_rmse=best_rmse,
                persistence_val_rmse=pers_rmse,
                linear_regression_val_rmse=lr_rmse,
                rmse_improvement_vs_persistence_pct=imp_pct,
            )
        )

        del x_tr, y_tr, x_va, y_va
        gc.collect()

    warnings: list[str] = []
    if scope_label == "SENSOR_SUBSET":
        warnings.append(
            f"SENSOR_SUBSET experiment ({len(selected)} of {spec.expected_sensor_count} sensors)."
        )
    if cfg.rf_max_samples is not None:
        warnings.append(
            f"RandomForest used max_samples={cfg.rf_max_samples} per tree for CPU efficiency on Windows."
        )

    report_path = artifacts_dir / "advanced_evaluation_report.json"
    report = AdvancedExperimentReport(
        run_id=run_id,
        dataset_id=cfg.dataset_id,
        city_id=spec.city_id,
        data_type=spec.data_type,
        speed_unit=spec.speed_unit,
        experiment_scope=scope_label,
        sensor_count=len(selected),
        random_seed=cfg.random_seed,
        source_fingerprint_sha256="",
        eval_split="val",
        test_set_reserved=True,
        feature_columns_used=feature_cols,
        evaluations=evaluations,
        baseline_comparisons=comparisons,
        total_runtime_seconds=round(time.perf_counter() - t_start, 2),
        report_path=str(report_path),
        warnings=warnings,
    )
    write_manifest(report_path, report.model_dump())
    return report


def run_advanced_training(
    config: AdvancedModelTrainingConfig | None = None,
    *,
    root: Path | None = None,
    track_experiment: bool = False,
    tracker_dir: Path | None = None,
) -> AdvancedExperimentReport:
    """Load curated M3.3 train/val Parquets (test set reserved!) and train M3.5 models."""
    cfg = config or AdvancedModelTrainingConfig()
    paths = get_paths(root)
    curated_dir = paths.data_curated / "traffic" / cfg.dataset_id
    train_pq = curated_dir / "features_train.parquet"
    val_pq = curated_dir / "features_val.parquet"
    if not train_pq.exists() or not val_pq.exists():
        raise FileNotFoundError(
            f"Feature Parquet files not found under {curated_dir}. Run Module 3.3 first."
        )

    feat_manifest_path = curated_dir / "feature_manifest.json"
    src_fp = ""
    if feat_manifest_path.exists():
        fm: dict[str, Any] = json.loads(feat_manifest_path.read_text(encoding="utf-8"))
        src_fp = str(fm.get("source_fingerprint_sha256", ""))

    baseline_report: dict[str, Any] | None = None
    base_report_path = (
        paths.root / "artifacts" / "models" / "traffic" / cfg.dataset_id / "m3_4_baselines" / "baseline_evaluation_report.json"
    )
    if base_report_path.exists() and cfg.max_sensors is None:
        baseline_report = json.loads(base_report_path.read_text(encoding="utf-8"))

    req_cols = list(
        dict.fromkeys(
            [
                "sensor_id",
                *ADVANCED_MODEL_FEATURES,
                *(f"target_speed_{h}m" for h in cfg.horizons_minutes),
            ]
        )
    )
    train_df = pd.read_parquet(train_pq, columns=req_cols)
    val_df = pd.read_parquet(val_pq, columns=req_cols)

    artifacts_dir = paths.root / "artifacts" / "models" / "traffic" / cfg.dataset_id / "m3_5_advanced"
    report = train_and_evaluate_advanced_on_frames(
        train_df,
        val_df,
        config=cfg,
        artifacts_dir=artifacts_dir,
        baseline_report=baseline_report,
    )
    report.source_fingerprint_sha256 = src_fp
    write_manifest(Path(report.report_path), report.model_dump())

    log_event(
        logger,
        logging.INFO,
        "traffic_advanced_models_complete",
        run_id=report.run_id,
        dataset_id=report.dataset_id,
        scope=report.experiment_scope,
        sensors=report.sensor_count,
        runtime_s=report.total_runtime_seconds,
        generated_at=datetime.now(UTC).isoformat(),
    )
    if track_experiment:
        from urbanpulse.mlops.adapters import import_m3_traffic_experiments
        from urbanpulse.mlops.tracker import ExperimentTracker

        import_m3_traffic_experiments(ExperimentTracker(tracker_dir, repo_root=paths.root), root=paths.root)
    return report
