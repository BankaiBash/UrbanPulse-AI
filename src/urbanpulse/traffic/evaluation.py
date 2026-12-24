"""Module 3.6 — Rigorous held-out test-set evaluation for traffic forecasting models."""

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
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error

from urbanpulse.common.config import get_paths
from urbanpulse.common.logging_utils import get_logger, log_event
from urbanpulse.ingestion.storage import write_manifest
from urbanpulse.traffic.advanced_models import ADVANCED_MODEL_FEATURES, load_trusted_traffic_model
from urbanpulse.traffic.baselines import DEFAULT_LINEAR_FEATURES, predict_historical_average
from urbanpulse.traffic.models import (
    DetailedTestMetrics,
    EvaluationConfig,
    HourlyMetricsEntry,
    ModelTestEvaluation,
    RegimeMetrics,
    ResidualStats,
    TestEvaluationSummary,
)
from urbanpulse.traffic.registry import get_traffic_dataset_spec

logger = get_logger("urbanpulse.traffic.evaluation")

CONGESTION_JUSTIFICATION = (
    "0.0 < speed < 25.0 mph: Highway Capacity Manual (HCM) / Caltrans District 7 breakdown-flow "
    "threshold (<40% of 65 mph free-flow speed), excluding 0.0 mph PeMS loop-detector dropouts."
)


def compute_detailed_test_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    *,
    mape_epsilon_mph: float = 5.0,
) -> DetailedTestMetrics:
    """Compute MAE, RMSE, R², sMAPE, and epsilon-guarded MAPE."""
    yt = np.asarray(y_true, dtype=np.float64)
    yp = np.asarray(y_pred, dtype=np.float64)
    if len(yt) == 0 or len(yt) != len(yp):
        raise ValueError("y_true and y_pred must be non-empty and equal length.")

    mae = float(mean_absolute_error(yt, yp))
    rmse = float(root_mean_squared_error(yt, yp))
    r2 = round(float(r2_score(yt, yp)), 4) if np.var(yt) > 1e-12 else None

    denom_smape = np.abs(yt) + np.abs(yp)
    smape_terms = np.divide(
        200.0 * np.abs(yp - yt),
        denom_smape,
        out=np.zeros_like(yt, dtype=np.float64),
        where=denom_smape > 1e-8,
    )
    smape = float(np.mean(smape_terms))

    valid_mape_mask = np.abs(yt) >= mape_epsilon_mph
    mape_n = int(np.sum(valid_mape_mask))
    excluded_n = int(len(yt) - mape_n)
    mape_val: float | None = None
    if mape_n > 0:
        mape_val = round(
            float(np.mean(np.abs(yt[valid_mape_mask] - yp[valid_mape_mask]) / np.abs(yt[valid_mape_mask]) * 100.0)),
            4,
        )

    return DetailedTestMetrics(
        mae=round(mae, 4),
        rmse=round(rmse, 4),
        r2=r2,
        smape_pct=round(smape, 4),
        mape_pct=mape_val,
        mape_epsilon_mph=mape_epsilon_mph,
        mape_sample_count=mape_n,
        mape_excluded_near_zero_count=excluded_n,
        sample_count=int(len(yt)),
    )


def compute_residual_stats(y_true: np.ndarray, y_pred: np.ndarray) -> ResidualStats:
    """Compute residual summary (`residual = y_true - y_pred`)."""
    res = np.asarray(y_true, dtype=np.float64) - np.asarray(y_pred, dtype=np.float64)
    p05, q1, med, q3, p95 = np.percentile(res, [5, 25, 50, 75, 95])
    return ResidualStats(
        mean_bias=round(float(np.mean(res)), 4),
        std=round(float(np.std(res, ddof=1)) if len(res) > 1 else 0.0, 4),
        median=round(float(med), 4),
        q1=round(float(q1), 4),
        q3=round(float(q3), 4),
        iqr=round(float(q3 - q1), 4),
        p05=round(float(p05), 4),
        p95=round(float(p95), 4),
        min_residual=round(float(np.min(res)), 4),
        max_residual=round(float(np.max(res)), 4),
    )


def _compute_regime_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    congestion_threshold_mph: float,
) -> list[RegimeMetrics]:
    regimes: list[tuple[Literal["congested", "free_flow", "zero_dropout"], np.ndarray]] = [
        ("congested", (y_true > 0.0) & (y_true < congestion_threshold_mph)),
        ("free_flow", y_true >= congestion_threshold_mph),
        ("zero_dropout", y_true == 0.0),
    ]
    out: list[RegimeMetrics] = []
    for name, mask in regimes:
        n = int(np.sum(mask))
        if n == 0:
            out.append(RegimeMetrics(regime=name, sample_count=0))
            continue
        yt_r = y_true[mask]
        yp_r = y_pred[mask]
        out.append(
            RegimeMetrics(
                regime=name,
                sample_count=n,
                mae=round(float(mean_absolute_error(yt_r, yp_r)), 4),
                rmse=round(float(root_mean_squared_error(yt_r, yp_r)), 4),
                mean_bias=round(float(np.mean(yt_r - yp_r)), 4),
            )
        )
    return out


def _compute_hourly_metrics(
    hours: np.ndarray,
    y_true: np.ndarray,
    y_pred: np.ndarray,
) -> list[HourlyMetricsEntry]:
    df_h = pd.DataFrame({"hour": hours, "yt": y_true, "yp": y_pred})
    df_h["abs_err"] = np.abs(df_h["yt"] - df_h["yp"])
    df_h["sq_err"] = (df_h["yt"] - df_h["yp"]) ** 2
    agg = df_h.groupby("hour", as_index=False).agg(
        sample_count=("yt", "count"),
        mae=("abs_err", "mean"),
        mse=("sq_err", "mean"),
    )
    entries: list[HourlyMetricsEntry] = []
    for _, row in agg.sort_values("hour").iterrows():
        entries.append(
            HourlyMetricsEntry(
                hour_of_day=int(row["hour"]),
                sample_count=int(row["sample_count"]),
                mae=round(float(row["mae"]), 4),
                rmse=round(float(np.sqrt(row["mse"])), 4),
            )
        )
    return entries


def evaluate_models_on_test_frame(
    test_df: pd.DataFrame,
    *,
    models_by_horizon: dict[int, dict[str, Any]],
    ha_lookup_df: pd.DataFrame | None = None,
    validation_selected_models: dict[int, str] | None = None,
    config: EvaluationConfig | None = None,
    artifacts_dir: Path,
) -> TestEvaluationSummary:
    """Evaluate persistence, historical average, linear regression, HGB, and RF on a test frame."""
    t_start = time.perf_counter()
    cfg = config or EvaluationConfig()
    spec = get_traffic_dataset_spec(cfg.dataset_id)
    run_id = f"m3_eval_{uuid.uuid4().hex[:12]}"
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    sensors = sorted(test_df["sensor_id"].astype(str).unique())
    scope_label: Literal["FULL_NETWORK", "SENSOR_SUBSET"]
    if cfg.max_sensors is not None and cfg.max_sensors < len(sensors):
        selected_sensors = set(sensors[: cfg.max_sensors])
        work = test_df.loc[test_df["sensor_id"].astype(str).isin(selected_sensors)].copy()
        scope_label = "SENSOR_SUBSET"
    else:
        selected_sensors = set(sensors)
        work = test_df
        scope_label = "FULL_NETWORK"

    lin_cols = [c for c in DEFAULT_LINEAR_FEATURES if c in work.columns]
    adv_cols = [c for c in ADVANCED_MODEL_FEATURES if c in work.columns]

    # Precompute fallback sensor/global means from ha_lookup if supplied
    ha_sensor_mean = pd.DataFrame(columns=["sensor_id", "sensor_mean_mph"])
    ha_global_mean = 0.0
    if ha_lookup_df is not None and not ha_lookup_df.empty:
        ha_global_mean = float(ha_lookup_df["hist_mean_mph"].mean())
        ha_sensor_mean = (
            ha_lookup_df.groupby("sensor_id", as_index=False)["hist_mean_mph"]
            .mean()
            .rename(columns={"hist_mean_mph": "sensor_mean_mph"})
        )

    evaluations: list[ModelTestEvaluation] = []
    per_sensor_rows: list[pd.DataFrame] = []
    hourly_rows: list[dict[str, Any]] = []
    series_rows: list[pd.DataFrame] = []
    underperf_findings: list[str] = []
    val_sel_str: dict[str, str] = {}
    test_best_rmse: dict[str, str] = {}
    test_best_mae: dict[str, str] = {}

    sample_sensor_ids = sorted(selected_sensors)[: cfg.series_sample_sensors]

    for h_min in cfg.horizons_minutes:
        t_col = f"target_speed_{h_min}m"
        if t_col not in work.columns:
            raise ValueError(f"Target column '{t_col}' missing from test DataFrame.")

        mask = work[t_col].notna() & work["speed_at_t_mph"].notna()
        df_h = work.loc[mask]
        y_true = df_h[t_col].to_numpy(dtype=np.float64)
        hours = df_h["hour_of_day"].to_numpy(dtype=np.int16)
        sensor_arr = df_h["sensor_id"].astype(str).to_numpy()

        # Collect predictions on identical test samples
        preds_map: dict[str, np.ndarray] = {
            "persistence": df_h["speed_at_t_mph"].to_numpy(dtype=np.float64)
        }
        if ha_lookup_df is not None and not ha_lookup_df.empty:
            preds_map["historical_average"] = predict_historical_average(
                df_h, ha_lookup_df, ha_sensor_mean, ha_global_mean
            )

        h_models = models_by_horizon.get(h_min, {})
        if "linear_regression" in h_models:
            x_lin = df_h[lin_cols].to_numpy(dtype=np.float32)
            preds_map["linear_regression"] = h_models["linear_regression"].predict(x_lin).astype(np.float64)
            del x_lin
        if "hist_gradient_boosting" in h_models:
            x_adv = df_h[adv_cols].to_numpy(dtype=np.float32)
            preds_map["hist_gradient_boosting"] = h_models["hist_gradient_boosting"].predict(x_adv).astype(np.float64)
            del x_adv
        if "random_forest" in h_models:
            x_adv = df_h[adv_cols].to_numpy(dtype=np.float32)
            preds_map["random_forest"] = h_models["random_forest"].predict(x_adv).astype(np.float64)
            del x_adv

        pers_metrics = compute_detailed_test_metrics(
            y_true, preds_map["persistence"], mape_epsilon_mph=cfg.mape_epsilon_mph
        )
        sel_model = (validation_selected_models or {}).get(h_min, "random_forest")
        val_sel_str[f"{h_min}m"] = sel_model

        horizon_rmse: dict[str, float] = {}
        horizon_mae: dict[str, float] = {}

        model_order: tuple[
            Literal[
                "persistence",
                "historical_average",
                "linear_regression",
                "hist_gradient_boosting",
                "random_forest",
            ],
            ...,
        ] = (
            "persistence",
            "historical_average",
            "linear_regression",
            "hist_gradient_boosting",
            "random_forest",
        )

        for m_name in model_order:
            if m_name not in preds_map:
                continue
            yp = preds_map[m_name]
            det = (
                pers_metrics
                if m_name == "persistence"
                else compute_detailed_test_metrics(y_true, yp, mape_epsilon_mph=cfg.mape_epsilon_mph)
            )
            mae_imp = round((pers_metrics.mae - det.mae) / pers_metrics.mae * 100.0, 2) if pers_metrics.mae > 0 else 0.0
            rmse_imp = round((pers_metrics.rmse - det.rmse) / pers_metrics.rmse * 100.0, 2) if pers_metrics.rmse > 0 else 0.0
            worse_mae = m_name != "persistence" and det.mae > pers_metrics.mae
            worse_rmse = m_name != "persistence" and det.rmse > pers_metrics.rmse

            if worse_mae or worse_rmse:
                underperf_findings.append(
                    f"Horizon {h_min}m — {m_name} underperformed persistence on test set "
                    f"(MAE {det.mae:.4f} vs {pers_metrics.mae:.4f}; RMSE {det.rmse:.4f} vs {pers_metrics.rmse:.4f})."
                )

            horizon_rmse[m_name] = det.rmse
            horizon_mae[m_name] = det.mae

            hourly = _compute_hourly_metrics(hours, y_true, yp)
            for he in hourly:
                hourly_rows.append(
                    {
                        "horizon_minutes": h_min,
                        "model_name": m_name,
                        "hour_of_day": he.hour_of_day,
                        "sample_count": he.sample_count,
                        "mae": he.mae,
                        "rmse": he.rmse,
                    }
                )

            # Per-sensor metrics (saved to Parquet)
            s_df = pd.DataFrame(
                {
                    "sensor_id": sensor_arr,
                    "abs_err": np.abs(y_true - yp),
                    "sq_err": (y_true - yp) ** 2,
                    "res": y_true - yp,
                }
            )
            s_agg = s_df.groupby("sensor_id", as_index=False).agg(
                sample_count=("abs_err", "count"),
                mae=("abs_err", "mean"),
                mse=("sq_err", "mean"),
                mean_bias=("res", "mean"),
            )
            s_agg["rmse"] = np.sqrt(s_agg["mse"])
            s_agg["horizon_minutes"] = h_min
            s_agg["model_name"] = m_name
            per_sensor_rows.append(
                s_agg[["horizon_minutes", "model_name", "sensor_id", "sample_count", "mae", "rmse", "mean_bias"]]
            )

            evaluations.append(
                ModelTestEvaluation(
                    model_name=m_name,
                    horizon_minutes=h_min,
                    is_validation_selected=(m_name == sel_model),
                    metrics=det,
                    mae_improvement_vs_persistence_pct=mae_imp,
                    rmse_improvement_vs_persistence_pct=rmse_imp,
                    underperforms_persistence_mae=worse_mae,
                    underperforms_persistence_rmse=worse_rmse,
                    residuals=compute_residual_stats(y_true, yp),
                    regime_metrics=_compute_regime_metrics(y_true, yp, cfg.congestion_threshold_mph),
                    hourly_metrics=hourly,
                )
            )

        test_best_rmse[f"{h_min}m"] = min(horizon_rmse, key=lambda k: horizon_rmse[k])
        test_best_mae[f"{h_min}m"] = min(horizon_mae, key=lambda k: horizon_mae[k])

        # Actual-vs-predicted sample for representative sensors (max 500 points per sensor)
        samp_mask = df_h["sensor_id"].astype(str).isin(sample_sensor_ids)
        if samp_mask.any():
            sub_df = df_h.loc[samp_mask, ["timestamp_utc", "timestamp_local", "sensor_id"]].copy()
            sub_df["horizon_minutes"] = h_min
            sub_df["actual_speed_mph"] = y_true[samp_mask.to_numpy()]
            for model_key, yp in preds_map.items():
                sub_df[f"pred_{model_key}_mph"] = yp[samp_mask.to_numpy()]
            series_rows.append(sub_df.groupby("sensor_id", sort=False).head(300))

        del df_h, preds_map
        gc.collect()

    per_sensor_pq = artifacts_dir / "test_per_sensor_metrics.parquet"
    hourly_pq = artifacts_dir / "test_hourly_metrics.parquet"
    avp_pq = artifacts_dir / "test_actual_vs_predicted.parquet"

    pd.concat(per_sensor_rows, ignore_index=True).to_parquet(per_sensor_pq, index=False)
    pd.DataFrame(hourly_rows).to_parquet(hourly_pq, index=False)
    if series_rows:
        pd.concat(series_rows, ignore_index=True).to_parquet(avp_pq, index=False)
    else:
        pd.DataFrame().to_parquet(avp_pq, index=False)

    report_path = artifacts_dir / "test_evaluation_summary.json"
    summary = TestEvaluationSummary(
        run_id=run_id,
        dataset_id=cfg.dataset_id,
        city_id=spec.city_id,
        data_type=spec.data_type,
        speed_unit=spec.speed_unit,
        experiment_scope=scope_label,
        sensor_count=len(selected_sensors),
        eval_split="test",
        source_fingerprint_sha256="",
        congestion_threshold_mph=cfg.congestion_threshold_mph,
        congestion_threshold_justification=CONGESTION_JUSTIFICATION,
        mape_epsilon_mph=cfg.mape_epsilon_mph,
        validation_selected_models=val_sel_str,
        test_best_models_by_rmse=test_best_rmse,
        test_best_models_by_mae=test_best_mae,
        evaluations=evaluations,
        underperformance_findings=underperf_findings,
        per_sensor_parquet=str(per_sensor_pq),
        hourly_parquet=str(hourly_pq),
        actual_vs_predicted_parquet=str(avp_pq),
        report_path=str(report_path),
        total_runtime_seconds=round(time.perf_counter() - t_start, 2),
        warnings=(
            [f"SENSOR_SUBSET evaluation ({len(selected_sensors)} sensors)."]
            if scope_label == "SENSOR_SUBSET"
            else []
        ),
    )
    write_manifest(report_path, summary.model_dump())
    return summary


def run_test_evaluation(
    config: EvaluationConfig | None = None,
    *,
    root: Path | None = None,
) -> TestEvaluationSummary:
    """Load untouched test Parquet + frozen M3.4/M3.5 models and execute Module 3.6 evaluation."""
    cfg = config or EvaluationConfig()
    paths = get_paths(root)
    curated_dir = paths.data_curated / "traffic" / cfg.dataset_id
    test_pq = curated_dir / "features_test.parquet"
    if not test_pq.exists():
        raise FileNotFoundError(f"Test feature Parquet not found: {test_pq}")

    src_fp = ""
    fm_path = curated_dir / "feature_manifest.json"
    if fm_path.exists():
        src_fp = str(json.loads(fm_path.read_text(encoding="utf-8")).get("source_fingerprint_sha256", ""))

    base_dir = paths.root / "artifacts" / "models" / "traffic" / cfg.dataset_id / "m3_4_baselines"
    adv_dir = paths.root / "artifacts" / "models" / "traffic" / cfg.dataset_id / "m3_5_advanced"

    ha_lookup: pd.DataFrame | None = None
    ha_pq = base_dir / "historical_average_lookup.parquet"
    if ha_pq.exists():
        ha_lookup = pd.read_parquet(ha_pq)

    val_selected: dict[int, str] = {}
    adv_report_path = adv_dir / "advanced_evaluation_report.json"
    if adv_report_path.exists():
        adv_rep = json.loads(adv_report_path.read_text(encoding="utf-8"))
        for comp in adv_rep.get("baseline_comparisons", []):
            val_selected[int(comp["horizon_minutes"])] = str(comp["best_model_by_rmse"])

    models_by_h: dict[int, dict[str, Any]] = {}
    for h_min in cfg.horizons_minutes:
        models_by_h[h_min] = {}
        lr_path = base_dir / f"linear_regression_{h_min}m.joblib"
        if lr_path.exists():
            models_by_h[h_min]["linear_regression"] = joblib.load(lr_path)
        hgb_path = adv_dir / f"hist_gradient_boosting_{h_min}m.joblib"
        if hgb_path.exists():
            models_by_h[h_min]["hist_gradient_boosting"] = load_trusted_traffic_model(hgb_path)
        rf_path = adv_dir / f"random_forest_{h_min}m.joblib"
        if rf_path.exists():
            models_by_h[h_min]["random_forest"] = load_trusted_traffic_model(rf_path)

    req_cols = list(
        dict.fromkeys(
            [
                "timestamp_utc",
                "timestamp_local",
                "sensor_id",
                "hour_of_day",
                "day_of_week",
                *ADVANCED_MODEL_FEATURES,
                *(f"target_speed_{h}m" for h in cfg.horizons_minutes),
            ]
        )
    )
    test_df = pd.read_parquet(test_pq, columns=req_cols)

    eval_dir = paths.root / "artifacts" / "models" / "traffic" / cfg.dataset_id / "m3_6_evaluation"
    summary = evaluate_models_on_test_frame(
        test_df,
        models_by_horizon=models_by_h,
        ha_lookup_df=ha_lookup,
        validation_selected_models=val_selected,
        config=cfg,
        artifacts_dir=eval_dir,
    )
    summary.source_fingerprint_sha256 = src_fp
    write_manifest(Path(summary.report_path), summary.model_dump())

    log_event(
        logger,
        logging.INFO,
        "traffic_test_evaluation_complete",
        run_id=summary.run_id,
        dataset_id=summary.dataset_id,
        scope=summary.experiment_scope,
        sensors=summary.sensor_count,
        runtime_s=summary.total_runtime_seconds,
        generated_at=datetime.now(UTC).isoformat(),
    )
    return summary
