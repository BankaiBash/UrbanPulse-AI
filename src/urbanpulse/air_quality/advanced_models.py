"""Module 4.5 — Advanced Machine Learning Air Quality Forecasting & Explainability.

Trains and compares Ridge Regression, Random Forest, and HistGradientBoosting
across all supported pollutants and horizons using strictly chronological
train/val/test partitions:
  - Preprocessing/scalers fitted exclusively on train
  - Model selection strictly on validation (val) RMSE
  - Final evaluation on the untouched test partition vs all baselines
  - Validation-calibrated empirical conformal 80% residual intervals
  - Feature importance (standardized coefficients, impurity, val permutation)
  - Trusted local joblib persistence with .sha256 integrity sidecars
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from urbanpulse.air_quality.baselines import compute_aq_metrics, predict_baselines_for_split
from urbanpulse.air_quality.data_engineering import CANONICAL_POLLUTANTS, sha256_file
from urbanpulse.air_quality.features import build_aq_feature_splits
from urbanpulse.common.config import get_paths

RANDOM_SEED = 42
MODEL_VERSION_TAG = "m4_5_aq_v1"
ADVANCED_MODEL_NAMES: tuple[str, ...] = (
    "ridge",
    "random_forest",
    "hist_gradient_boosting",
)


def _build_estimator(model_name: str, *, random_seed: int = RANDOM_SEED) -> Any:
    """Create a CPU-efficient scikit-learn estimator sized for hourly AQ datasets."""
    if model_name == "ridge":
        return Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("regressor", Ridge(alpha=10.0)),
            ]
        )
    if model_name == "random_forest":
        return Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                (
                    "regressor",
                    RandomForestRegressor(
                        n_estimators=100,
                        max_depth=8,
                        min_samples_leaf=5,
                        random_state=random_seed,
                        n_jobs=-1,
                    ),
                ),
            ]
        )
    if model_name == "hist_gradient_boosting":
        return HistGradientBoostingRegressor(
            max_iter=100,
            max_depth=4,
            learning_rate=0.05,
            min_samples_leaf=10,
            l2_regularization=1.0,
            random_state=random_seed,
        )
    raise ValueError(f"Unsupported model_name: {model_name}")


def _extract_feature_importance(
    model_name: str,
    estimator: Any,
    feature_cols: list[str],
    val_x: pd.DataFrame,
    val_y: np.ndarray,
) -> list[dict[str, Any]]:
    """Extract normalized feature importances without touching the held-out test set."""
    if model_name == "ridge":
        reg = estimator.named_steps["regressor"]
        raw_imp = np.abs(reg.coef_.astype("float64"))
        method = "standardized_abs_coef"
    elif model_name == "random_forest":
        reg = estimator.named_steps["regressor"]
        raw_imp = reg.feature_importances_.astype("float64")
        method = "gini_impurity_importance"
    else:
        perm = permutation_importance(
            estimator,
            val_x,
            val_y,
            scoring="neg_root_mean_squared_error",
            n_repeats=5,
            random_state=RANDOM_SEED,
            n_jobs=1,
        )
        raw_imp = np.maximum(0.0, perm.importances_mean.astype("float64"))
        method = "val_permutation_rmse"

    total = float(np.sum(raw_imp))
    norm_imp = raw_imp / total if total > 0.0 else np.zeros_like(raw_imp)
    pairs = sorted(
        zip(feature_cols, norm_imp.tolist(), strict=True),
        key=lambda item: float(item[1]),
        reverse=True,
    )
    return [
        {
            "feature": col,
            "importance": round(float(val), 6),
            "method": method,
        }
        for col, val in pairs[:10]
    ]


def _calibrate_conformal_interval(
    val_y_true: np.ndarray,
    val_y_pred: np.ndarray,
    *,
    alpha: float = 0.20,
) -> float | None:
    """Compute finite-sample split-conformal residual half-width from validation errors."""
    abs_err = np.abs(val_y_true - val_y_pred)
    abs_err = abs_err[np.isfinite(abs_err)]
    n = len(abs_err)
    if n < 10:
        return None
    q_level = min(1.0, ((1.0 - alpha) * (n + 1)) / n)
    return round(float(np.quantile(abs_err, q_level, method="higher")), 4)


def save_trusted_aq_model(estimator: Any, model_path: Path) -> str:
    """Persist a trained estimator with a `.sha256` sidecar file."""
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(estimator, model_path, compress=3)
    digest = sha256_file(model_path)
    model_path.with_suffix(".joblib.sha256").write_text(digest, encoding="utf-8")
    return digest


def load_trusted_aq_model(model_path: Path) -> Any:
    """Verify `.sha256` sidecar before loading a local joblib model artifact."""
    sidecar = model_path.with_suffix(".joblib.sha256")
    if not model_path.exists() or not sidecar.exists():
        raise FileNotFoundError(f"Missing model or SHA-256 sidecar: {model_path}")
    expected = sidecar.read_text(encoding="utf-8").strip()
    actual = sha256_file(model_path)
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch for {model_path}: expected {expected}, got {actual}")
    return joblib.load(model_path)


def train_and_evaluate_aq_models(
    aligned_df: pd.DataFrame,
    *,
    pollutants: tuple[str, ...] = CANONICAL_POLLUTANTS,
    models_dir: Path | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Train, validate, select, and test ML models across supported pollutants & horizons."""
    val_records: list[dict[str, Any]] = []
    test_records: list[dict[str, Any]] = []
    selections: list[dict[str, Any]] = []
    underperformance_findings: list[str] = []
    pred_frames: list[pd.DataFrame] = []
    split_summary: dict[str, Any] = {}

    for pollutant in pollutants:
        if pollutant not in aligned_df.columns:
            continue

        train_df, val_df, test_df, split_meta = build_aq_feature_splits(
            aligned_df,
            target_pollutant=pollutant,
        )
        feature_cols: list[str] = split_meta["feature_columns"]
        if not split_summary:
            split_summary = {
                "supported_horizons_hours": split_meta["supported_horizons_hours"],
                "unsupported_horizons_hours": split_meta["unsupported_horizons_hours"],
                "horizon_policy_note": split_meta["horizon_policy_note"],
                "split_cutoffs_utc": split_meta["split_cutoffs_utc"],
                "split_row_counts": split_meta["split_row_counts"],
                "feature_columns": feature_cols,
            }

        for h in split_meta["supported_horizons_hours"]:
            horizon = int(h)
            target_col = f"target_{horizon}h"

            tr_mask = train_df[target_col].notna()
            va_mask = val_df[target_col].notna()
            te_mask = test_df[target_col].notna()

            tr_x = train_df.loc[tr_mask, feature_cols]
            tr_y = train_df.loc[tr_mask, target_col].to_numpy(dtype="float64")
            va_x = val_df.loc[va_mask, feature_cols]
            va_y = val_df.loc[va_mask, target_col].to_numpy(dtype="float64")
            te_x = test_df.loc[te_mask, feature_cols]
            te_y = test_df.loc[te_mask, target_col].to_numpy(dtype="float64")

            # Compute test baselines on exact same valid test rows
            base_test = predict_baselines_for_split(train_df, test_df, horizon_hours=horizon)
            base_test_valid = base_test.loc[np.isfinite(base_test["y_true"])].reset_index(drop=True)

            best_val_rmse = float("inf")
            best_model_name = ""
            best_estimator: Any = None
            best_val_pred: np.ndarray | None = None
            best_test_pred: np.ndarray | None = None

            for m_name in ADVANCED_MODEL_NAMES:
                est = _build_estimator(m_name, random_seed=RANDOM_SEED)
                est.fit(tr_x, tr_y)

                va_pred = est.predict(va_x)
                va_metrics = compute_aq_metrics(va_y, va_pred)
                val_records.append(
                    {
                        "pollutant": pollutant,
                        "horizon_hours": horizon,
                        "model": m_name,
                        "eval_split": "val",
                        **va_metrics,
                    }
                )

                te_pred = est.predict(te_x)
                te_metrics = compute_aq_metrics(te_y, te_pred)
                test_records.append(
                    {
                        "pollutant": pollutant,
                        "horizon_hours": horizon,
                        "model": m_name,
                        "eval_split": "test",
                        **te_metrics,
                    }
                )

                va_rmse = va_metrics["rmse"]
                if va_rmse is not None and float(va_rmse) < best_val_rmse:
                    best_val_rmse = float(va_rmse)
                    best_model_name = m_name
                    best_estimator = est
                    best_val_pred = va_pred
                    best_test_pred = te_pred

                if models_dir is not None:
                    m_path = models_dir / f"{pollutant}_h{horizon}_{m_name}.joblib"
                    save_trusted_aq_model(est, m_path)

            # Evaluate all 3 baselines on the untouched test split
            baseline_test_metrics: dict[str, dict[str, Any]] = {}
            best_base_name = ""
            best_base_rmse = float("inf")
            for b_name, b_col in (
                ("persistence", "pred_persistence"),
                ("historical_average", "pred_historical_average"),
                ("diurnal_seasonal_naive_24h", "pred_diurnal_seasonal_naive_24h"),
            ):
                b_m = compute_aq_metrics(
                    base_test_valid["y_true"].to_numpy(dtype="float64"),
                    base_test_valid[b_col].to_numpy(dtype="float64"),
                )
                baseline_test_metrics[b_name] = b_m
                test_records.append(
                    {
                        "pollutant": pollutant,
                        "horizon_hours": horizon,
                        "model": b_name,
                        "eval_split": "test",
                        **b_m,
                    }
                )
                if b_m["rmse"] is not None and float(b_m["rmse"]) < best_base_rmse:
                    best_base_rmse = float(b_m["rmse"])
                    best_base_name = b_name

            assert best_val_pred is not None and best_test_pred is not None
            sel_test_metrics = compute_aq_metrics(te_y, best_test_pred)
            sel_rmse = float(sel_test_metrics["rmse"]) if sel_test_metrics["rmse"] is not None else float("inf")
            beats_best_baseline = sel_rmse < best_base_rmse
            rmse_improv_pct = (
                round(((best_base_rmse - sel_rmse) / best_base_rmse) * 100.0, 2)
                if math.isfinite(best_base_rmse) and best_base_rmse > 0.0
                else None
            )

            if not beats_best_baseline:
                underperformance_findings.append(
                    f"{pollutant} h={horizon}h: val-selected {best_model_name} "
                    f"(test RMSE={sel_rmse:.4f}) underperformed {best_base_name} "
                    f"(test RMSE={best_base_rmse:.4f}; {rmse_improv_pct}%)."
                )

            # Validation-calibrated 80% conformal interval & test empirical coverage
            q80_half = _calibrate_conformal_interval(va_y, best_val_pred, alpha=0.20)
            lower_80 = best_test_pred - q80_half if q80_half is not None else np.full_like(best_test_pred, np.nan)
            upper_80 = best_test_pred + q80_half if q80_half is not None else np.full_like(best_test_pred, np.nan)
            cov_80: float | None = None
            if q80_half is not None and len(te_y) > 0:
                covered = (te_y >= lower_80) & (te_y <= upper_80)
                cov_80 = round(float(np.mean(covered)) * 100.0, 2)

            top_features = _extract_feature_importance(
                best_model_name, best_estimator, feature_cols, va_x, va_y
            )

            selections.append(
                {
                    "pollutant": pollutant,
                    "horizon_hours": horizon,
                    "selected_model": best_model_name,
                    "val_rmse": round(best_val_rmse, 4),
                    "test_metrics": sel_test_metrics,
                    "best_baseline_name": best_base_name,
                    "best_baseline_test_rmse": round(best_base_rmse, 4),
                    "beats_best_baseline": beats_best_baseline,
                    "rmse_improvement_vs_best_baseline_pct": rmse_improv_pct,
                    "conformal_80_half_width": q80_half,
                    "test_conformal_80_coverage_pct": cov_80,
                    "top_features": top_features,
                }
            )

            te_meta_rows = test_df.loc[te_mask, ["timestamp_utc", "timestamp_local", "station_id"]].reset_index(
                drop=True
            )
            pred_frames.append(
                pd.DataFrame(
                    {
                        "pollutant": pollutant,
                        "horizon_hours": horizon,
                        "selected_model": best_model_name,
                        "timestamp_utc": te_meta_rows["timestamp_utc"],
                        "timestamp_local": te_meta_rows["timestamp_local"],
                        "station_id": te_meta_rows["station_id"],
                        "y_true": te_y,
                        "y_pred": best_test_pred,
                        "interval_80_lower": lower_80,
                        "interval_80_upper": upper_80,
                    }
                )
            )

    preds_df = pd.concat(pred_frames, ignore_index=True) if pred_frames else pd.DataFrame()
    report = {
        "pipeline_stage": "M4.5_advanced_air_quality_forecasting",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "model_version": MODEL_VERSION_TAG,
        "random_seed": RANDOM_SEED,
        "selection_criterion": "Lowest validation RMSE (test partition kept untouched until final evaluation)",
        **split_summary,
        "selections": selections,
        "validation_results": val_records,
        "test_results": test_records,
        "underperformance_findings": underperformance_findings,
    }
    return preds_df, report


def run_m4_advanced_models(
    root: Path | None = None,
    *,
    output_dir: Path | None = None,
    pollutants: tuple[str, ...] = CANONICAL_POLLUTANTS,
    track_experiment: bool = False,
    tracker_dir: Path | None = None,
) -> dict[str, Any]:
    """Run full M4.5 training, validation selection, test evaluation, and artifact persistence.

    When ``output_dir`` is provided (e.g., from tests or reproducible smoke runs),
    live artifacts under ``artifacts/models/air_quality/...`` are left untouched.
    """
    paths = get_paths(root)
    aligned_path = paths.data_curated / "air_quality" / "kolkata_aq_weather_aligned.parquet"
    if not aligned_path.exists():
        raise FileNotFoundError(f"Curated aligned AQ dataset not found: {aligned_path}")

    aligned_df = pd.read_parquet(aligned_path)
    dataset_id = str(aligned_df["dataset_id"].iloc[0])
    data_type = str(aligned_df["data_type"].iloc[0])
    source_sha = sha256_file(aligned_path)

    out_dir = (
        output_dir.resolve()
        if output_dir is not None
        else paths.root / "artifacts" / "models" / "air_quality" / dataset_id / "m4_5_advanced"
    )
    models_dir = out_dir / "models"
    out_dir.mkdir(parents=True, exist_ok=True)
    models_dir.mkdir(parents=True, exist_ok=True)

    preds_df, report = train_and_evaluate_aq_models(
        aligned_df,
        pollutants=pollutants,
        models_dir=models_dir,
    )

    preds_path = out_dir / "test_predictions.parquet"
    preds_df.to_parquet(preds_path, index=False)

    try:
        preds_rel = str(preds_path.relative_to(paths.root))
    except ValueError:
        preds_rel = preds_path.name

    report["city_id"] = "kolkata"
    report["dataset_id"] = dataset_id
    report["data_type"] = data_type
    report["source_parquet"] = str(aligned_path.relative_to(paths.root))
    report["source_sha256"] = source_sha
    report["test_predictions_parquet"] = preds_rel
    report["test_predictions_sha256"] = sha256_file(preds_path)

    report_path = out_dir / "advanced_evaluation_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Compute deterministic fingerprint of model directory manifest
    model_hashes = {
        p.name: sha256_file(p)
        for p in sorted(models_dir.glob("*.joblib"))
    }
    meta = {
        "pipeline_stage": "M4.5_advanced_air_quality_forecasting",
        "generated_at_utc": report["generated_at_utc"],
        "model_version": MODEL_VERSION_TAG,
        "city_id": "kolkata",
        "dataset_id": dataset_id,
        "data_type": data_type,
        "source_sha256": source_sha,
        "trained_model_count": len(model_hashes),
        "model_sha256": model_hashes,
        "bundle_sha256": hashlib.sha256(
            json.dumps(model_hashes, sort_keys=True).encode("utf-8")
        ).hexdigest(),
    }
    (out_dir / "model_registry.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    if track_experiment:
        from urbanpulse.mlops.adapters import _m4_default_hyperparameters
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
        )

        tracker = ExperimentTracker(tracker_dir, repo_root=paths.root)
        env = capture_environment(repo_root=paths.root)
        run_ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        val_lookup = {
            (str(r["pollutant"]), int(r["horizon_hours"]), str(r["model"])): r
            for r in report.get("validation_results", [])
        }
        test_lookup = {
            (str(r["pollutant"]), int(r["horizon_hours"]), str(r["model"])): r
            for r in report.get("test_results", [])
        }
        for sel in report.get("selections", []):
            pol = str(sel["pollutant"])
            h = int(sel["horizon_hours"])
            best_base_name = str(sel.get("best_baseline_name", "persistence"))
            best_base_rmse = sel.get("best_baseline_test_rmse")
            for m_name in ADVANCED_MODEL_NAMES:
                v_row = val_lookup.get((pol, h, m_name), {})
                t_row = test_lookup.get((pol, h, m_name), {})
                m_path = models_dir / f"{pol}_h{h}_{m_name}.joblib"
                t_rmse = t_row.get("rmse")
                improv_pct = (
                    round(((float(best_base_rmse) - float(t_rmse)) / float(best_base_rmse)) * 100.0, 2)
                    if isinstance(t_rmse, (int, float))
                    and isinstance(best_base_rmse, (int, float))
                    and best_base_rmse > 0
                    else None
                )
                rec = ExperimentRecord(
                    experiment_id=f"m4_{dataset_id}",
                    run_id=f"m4_live_{run_ts}_{pol}_h{h}_{m_name}_{MODEL_VERSION_TAG}",
                    module="M4",
                    domain="air_quality",
                    model_id=f"{dataset_id}_{pol}_h{h}_{m_name}",
                    model_name=m_name,
                    model_version=MODEL_VERSION_TAG,
                    task_key=f"{dataset_id}:{pol}:{h}h",
                    status=ExperimentStatus.COMPLETED,
                    is_backfill_import=False,
                    started_at_utc=report["generated_at_utc"],
                    finished_at_utc=datetime.now(UTC).isoformat(),
                    random_seed=RANDOM_SEED,
                    training_config={
                        "selection_criterion": report.get("selection_criterion"),
                        "selected_on_val": sel.get("selected_model") == m_name,
                        "isolated_output_dir": output_dir is not None,
                    },
                    hyperparameters=_m4_default_hyperparameters(m_name, RANDOM_SEED),
                    dataset=DatasetMetadata(
                        dataset_id=dataset_id,
                        city_id="kolkata",
                        data_type=data_type,
                        source_parquet=normalize_relative_path(aligned_path, paths.root),
                        source_fingerprint_sha256=source_sha,
                        split_strategy="chronological",
                        split_row_counts=dict(report.get("split_row_counts", {})),
                        split_cutoffs_utc=dict(report.get("split_cutoffs_utc", {})),
                    ),
                    features=build_feature_config(
                        report.get("feature_columns", []),
                        target_column=f"target_{h}h",
                        horizon=h,
                        horizon_unit="hours",
                        preprocessing_steps=["train_only_median_imputer", "train_only_standard_scaler_for_ridge"],
                    ),
                    val_metrics={k: v_row[k] for k in ("n_samples", "mae", "rmse", "r2", "smape_pct") if k in v_row},
                    test_metrics={k: t_row[k] for k in ("n_samples", "mae", "rmse", "r2", "smape_pct") if k in t_row},
                    baseline_comparison=BaselineComparison(
                        baseline_name=best_base_name,
                        eval_split="test",
                        baseline_rmse=best_base_rmse,
                        model_rmse=float(t_rmse) if isinstance(t_rmse, (int, float)) else None,
                        rmse_improvement_pct=improv_pct,
                        beats_baseline_rmse=(float(t_rmse) < float(best_base_rmse))
                        if isinstance(t_rmse, (int, float)) and isinstance(best_base_rmse, (int, float))
                        else None,
                    ),
                    artifacts=[
                        ArtifactRef(
                            role="model",
                            relative_path=normalize_relative_path(m_path, paths.root),
                            sha256=model_hashes.get(m_path.name),
                            size_bytes=m_path.stat().st_size if m_path.exists() else None,
                        ),
                        ArtifactRef(
                            role="evaluation_report",
                            relative_path=normalize_relative_path(report_path, paths.root),
                            sha256=sha256_file(report_path),
                            size_bytes=report_path.stat().st_size,
                        ),
                    ],
                    environment=env,
                    reproduce_command=r".\.venv\Scripts\python.exe scripts\run_m4_5_advanced.py",
                    tags={"pollutant": pol, "mode": "live_training"},
                )
                tracker.log_run(rec)
    return report
