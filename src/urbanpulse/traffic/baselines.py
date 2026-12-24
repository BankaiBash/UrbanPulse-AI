"""Module 3.4 — Reproducible baseline traffic forecasting models (Persistence, Historical Avg, Linear Regression)."""

from __future__ import annotations

import gc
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
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from urbanpulse.common.config import get_paths
from urbanpulse.common.logging_utils import get_logger, log_event
from urbanpulse.ingestion.storage import write_manifest
from urbanpulse.traffic.models import (
    BaselineExperimentReport,
    BaselineTrainingConfig,
    HorizonModelEvaluation,
    RegressionMetrics,
)
from urbanpulse.traffic.registry import get_traffic_dataset_spec

logger = get_logger("urbanpulse.traffic.baselines")

DEFAULT_LINEAR_FEATURES: tuple[str, ...] = (
    "speed_at_t_mph",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
    "is_weekend",
    "speed_lag_1",
    "speed_lag_2",
    "speed_lag_3",
    "speed_lag_6",
    "speed_lag_12",
    "speed_lag_24",
    "speed_diff_1",
    "speed_diff_3",
    "speed_diff_6",
    "speed_diff_12",
    "speed_roll_mean_3",
    "speed_roll_std_3",
    "speed_roll_min_3",
    "speed_roll_max_3",
    "speed_roll_mean_6",
    "speed_roll_std_6",
    "speed_roll_min_6",
    "speed_roll_max_6",
    "speed_roll_mean_12",
    "speed_roll_std_12",
    "speed_roll_min_12",
    "speed_roll_max_12",
    "is_congested_at_t",
    "is_zero_speed_at_t",
    "congestion_rate_roll_12",
    "zero_speed_rate_roll_12",
)


def compute_regression_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> RegressionMetrics:
    """Compute MAE, RMSE, sMAPE (%), and R² on aligned finite arrays."""
    yt = np.asarray(y_true, dtype=np.float64)
    yp = np.asarray(y_pred, dtype=np.float64)
    if len(yt) == 0 or len(yt) != len(yp):
        raise ValueError("y_true and y_pred must be non-empty and equal length.")

    mae = float(mean_absolute_error(yt, yp))
    rmse = float(root_mean_squared_error(yt, yp))
    denom = np.abs(yt) + np.abs(yp)
    smape_terms = np.divide(
        200.0 * np.abs(yp - yt),
        denom,
        out=np.zeros_like(yt, dtype=np.float64),
        where=denom > 1e-8,
    )
    smape = float(np.mean(smape_terms))
    r2 = float(r2_score(yt, yp)) if np.var(yt) > 1e-12 else 0.0
    return RegressionMetrics(
        mae=round(mae, 4),
        rmse=round(rmse, 4),
        smape_pct=round(smape, 4),
        r2=round(r2, 4),
        sample_count=int(len(yt)),
    )


def fit_historical_average_lookup(
    train_df: pd.DataFrame,
    *,
    target_col: str = "speed_at_t_mph",
) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    """Fit hierarchical historical mean speed strictly on training data.

    Hierarchy: (sensor_id, hour_of_day, day_of_week) -> (sensor_id) -> global train mean.
    """
    valid = train_df.loc[train_df[target_col].notna(), ["sensor_id", "hour_of_day", "day_of_week", target_col]]
    global_mean = float(valid[target_col].mean()) if not valid.empty else 0.0
    sensor_mean = (
        valid.groupby("sensor_id", as_index=False)[target_col]
        .mean()
        .rename(columns={target_col: "sensor_mean_mph"})
    )
    slot_mean = (
        valid.groupby(["sensor_id", "hour_of_day", "day_of_week"], as_index=False)[target_col]
        .mean()
        .rename(columns={target_col: "hist_mean_mph"})
    )
    return slot_mean, sensor_mean, global_mean


def predict_historical_average(
    eval_df: pd.DataFrame,
    slot_mean: pd.DataFrame,
    sensor_mean: pd.DataFrame,
    global_mean: float,
) -> np.ndarray:
    """Predict speeds from pre-fitted training-only historical average tables."""
    keys = eval_df[["sensor_id", "hour_of_day", "day_of_week"]].copy()
    merged = keys.merge(slot_mean, on=["sensor_id", "hour_of_day", "day_of_week"], how="left")
    merged = merged.merge(sensor_mean, on="sensor_id", how="left")
    preds = merged["hist_mean_mph"].fillna(merged["sensor_mean_mph"]).fillna(global_mean)
    return preds.to_numpy(dtype=np.float64)


def evaluate_baselines_on_frames(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    *,
    config: BaselineTrainingConfig | None = None,
    artifacts_dir: Path,
) -> BaselineExperimentReport:
    """Train and evaluate Persistence, Historical Average, and Linear Regression on train/val DataFrames."""
    t_start = time.perf_counter()
    cfg = config or BaselineTrainingConfig()
    spec = get_traffic_dataset_spec(cfg.dataset_id)
    run_id = f"m3_base_{uuid.uuid4().hex[:12]}"
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    np.random.seed(cfg.random_seed)

    # Optional deterministic sensor subset for practical CPU experimentation
    tr_sensors = sorted(train_df["sensor_id"].astype(str).unique())
    scope_label: Literal["FULL_NETWORK", "SENSOR_SUBSET"]
    if cfg.max_sensors is not None and cfg.max_sensors < len(tr_sensors):
        selected_sensors = set(tr_sensors[: cfg.max_sensors])
        tr_work = train_df.loc[train_df["sensor_id"].astype(str).isin(selected_sensors)].copy()
        va_work = val_df.loc[val_df["sensor_id"].astype(str).isin(selected_sensors)].copy()
        scope_label = "SENSOR_SUBSET"
    else:
        selected_sensors = set(tr_sensors)
        tr_work = train_df
        va_work = val_df
        scope_label = "FULL_NETWORK"

    feature_cols = [c for c in DEFAULT_LINEAR_FEATURES if c in tr_work.columns]
    if "speed_at_t_mph" not in feature_cols:
        raise ValueError("Required column 'speed_at_t_mph' missing from feature frames.")

    evaluations: list[HorizonModelEvaluation] = []

    # Fit historical average once on training speed_at_t_mph (zero leakage)
    t_ha = time.perf_counter()
    slot_mean, sensor_mean, global_mean = fit_historical_average_lookup(
        tr_work, target_col="speed_at_t_mph"
    )
    ha_fit_sec = round(time.perf_counter() - t_ha, 3)
    ha_artifact = artifacts_dir / "historical_average_lookup.parquet"
    slot_mean.to_parquet(ha_artifact, index=False)

    pers_artifact = artifacts_dir / "persistence_config.json"
    write_manifest(
        pers_artifact,
        {"model": "persistence", "formula": "y_hat(t+H) = speed_at_t_mph(t)", "seed": cfg.random_seed},
    )

    for h_min in cfg.horizons_minutes:
        t_col = f"target_speed_{h_min}m"
        if t_col not in tr_work.columns or t_col not in va_work.columns:
            raise ValueError(f"Target column '{t_col}' not found in feature splits.")

        # Identical aligned evaluation mask across all 3 models
        tr_mask = tr_work[t_col].notna() & tr_work["speed_at_t_mph"].notna()
        va_mask = va_work[t_col].notna() & va_work["speed_at_t_mph"].notna()
        if cfg.exclude_zero_speed_targets:
            tr_mask = tr_mask & (tr_work[t_col] > 0.0)
            va_mask = va_mask & (va_work[t_col] > 0.0)

        tr_h = tr_work.loc[tr_mask]
        va_h = va_work.loc[va_mask]
        y_val = va_h[t_col].to_numpy(dtype=np.float64)
        n_train = int(len(tr_h))

        # 1. Persistence baseline
        t0 = time.perf_counter()
        y_pred_pers = va_h["speed_at_t_mph"].to_numpy(dtype=np.float64)
        evaluations.append(
            HorizonModelEvaluation(
                model_name="persistence",
                horizon_minutes=h_min,
                target_column=t_col,
                eval_split="val",
                metrics=compute_regression_metrics(y_val, y_pred_pers),
                train_sample_count=n_train,
                fit_seconds=round(time.perf_counter() - t0, 3),
                artifact_path=str(pers_artifact),
            )
        )

        # 2. Historical average baseline
        y_pred_ha = predict_historical_average(va_h, slot_mean, sensor_mean, global_mean)
        evaluations.append(
            HorizonModelEvaluation(
                model_name="historical_average",
                horizon_minutes=h_min,
                target_column=t_col,
                eval_split="val",
                metrics=compute_regression_metrics(y_val, y_pred_ha),
                train_sample_count=n_train,
                fit_seconds=ha_fit_sec,
                artifact_path=str(ha_artifact),
            )
        )

        # 3. Linear regression baseline (SimpleImputer + StandardScaler + LinearRegression fitted on train only)
        t0 = time.perf_counter()
        x_tr = tr_h[feature_cols].to_numpy(dtype=np.float32)
        y_tr = tr_h[t_col].to_numpy(dtype=np.float32)
        x_va = va_h[feature_cols].to_numpy(dtype=np.float32)

        pipe = Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("regressor", LinearRegression()),
            ]
        )
        pipe.fit(x_tr, y_tr)
        lr_fit_sec = round(time.perf_counter() - t0, 3)

        lr_artifact = artifacts_dir / f"linear_regression_{h_min}m.joblib"
        joblib.dump(pipe, lr_artifact, compress=3)

        y_pred_lr = pipe.predict(x_va).astype(np.float64)
        evaluations.append(
            HorizonModelEvaluation(
                model_name="linear_regression",
                horizon_minutes=h_min,
                target_column=t_col,
                eval_split="val",
                metrics=compute_regression_metrics(y_val, y_pred_lr),
                train_sample_count=n_train,
                fit_seconds=lr_fit_sec,
                artifact_path=str(lr_artifact),
            )
        )
        del x_tr, y_tr, x_va
        gc.collect()

    warnings: list[str] = []
    if scope_label == "SENSOR_SUBSET":
        warnings.append(
            f"SENSOR_SUBSET experiment ({len(selected_sensors)} of {spec.expected_sensor_count} sensors); "
            "not directly comparable to full-network benchmarks."
        )

    report_path = artifacts_dir / "baseline_evaluation_report.json"
    report = BaselineExperimentReport(
        run_id=run_id,
        dataset_id=cfg.dataset_id,
        city_id=spec.city_id,
        data_type=spec.data_type,
        speed_unit=spec.speed_unit,
        experiment_scope=scope_label,
        sensor_count=len(selected_sensors),
        random_seed=cfg.random_seed,
        source_fingerprint_sha256="",
        eval_split="val",
        test_set_reserved=True,
        feature_columns_used=feature_cols,
        evaluations=evaluations,
        total_runtime_seconds=round(time.perf_counter() - t_start, 2),
        report_path=str(report_path),
        warnings=warnings,
    )
    write_manifest(report_path, report.model_dump())
    return report


def run_baseline_training(
    config: BaselineTrainingConfig | None = None,
    *,
    root: Path | None = None,
) -> BaselineExperimentReport:
    """Load curated M3.3 train/val feature Parquets (test reserved!) and run baseline experiments."""
    cfg = config or BaselineTrainingConfig()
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

    # Load only required columns to minimize RAM on Windows CPU
    req_cols = [
        "sensor_id",
        "hour_of_day",
        "day_of_week",
        *DEFAULT_LINEAR_FEATURES,
        *(f"target_speed_{h}m" for h in cfg.horizons_minutes),
    ]
    # Deduplicate preserving order
    req_cols = list(dict.fromkeys(req_cols))
    train_df = pd.read_parquet(train_pq, columns=req_cols)
    val_df = pd.read_parquet(val_pq, columns=req_cols)

    artifacts_dir = paths.root / "artifacts" / "models" / "traffic" / cfg.dataset_id / "m3_4_baselines"
    report = evaluate_baselines_on_frames(
        train_df, val_df, config=cfg, artifacts_dir=artifacts_dir
    )
    report.source_fingerprint_sha256 = src_fp
    report_path = Path(report.report_path)
    write_manifest(report_path, report.model_dump())

    log_event(
        logger,
        logging.INFO,
        "traffic_baselines_complete",
        run_id=report.run_id,
        dataset_id=report.dataset_id,
        scope=report.experiment_scope,
        sensors=report.sensor_count,
        runtime_s=report.total_runtime_seconds,
        generated_at=datetime.now(UTC).isoformat(),
    )
    return report
