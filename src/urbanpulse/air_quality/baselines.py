"""Module 4.4 — Baseline Air Quality Forecasting Models & Validation Evaluation.

Implements strictly causal, reproducible baselines evaluated on the validation
split (keeping the held-out test split untouched until final evaluation):
  1. Persistence: y_hat(t+h) = y(t)
  2. Historical Average: per-station mean fitted exclusively on train
  3. Diurnal 24h Seasonal Naive: y(t+h-24h) (strictly <= t for h < 24),
     falling back to train-only per-(station_id, hour_of_day) mean at warm-up
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from urbanpulse.air_quality.data_engineering import CANONICAL_POLLUTANTS, sha256_file
from urbanpulse.air_quality.features import build_aq_feature_splits
from urbanpulse.common.config import get_paths

BASELINE_MODELS: tuple[str, ...] = (
    "persistence",
    "historical_average",
    "diurnal_seasonal_naive_24h",
)


def compute_aq_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    *,
    smape_eps: float = 1e-6,
) -> dict[str, Any]:
    """Compute MAE, RMSE, R^2 (where meaningful), and zero-safe sMAPE."""
    mask = np.isfinite(y_true) & np.isfinite(y_pred)
    yt = y_true[mask].astype("float64")
    yp = y_pred[mask].astype("float64")
    n = int(len(yt))
    if n == 0:
        return {
            "n_samples": 0,
            "mae": None,
            "rmse": None,
            "r2": None,
            "smape_pct": None,
            "smape_valid_samples": 0,
        }

    err = yp - yt
    mae = float(np.mean(np.abs(err)))
    rmse = float(math.sqrt(float(np.mean(err**2))))

    ss_tot = float(np.sum((yt - float(np.mean(yt))) ** 2))
    r2: float | None = None
    if ss_tot > 1e-12:
        ss_res = float(np.sum(err**2))
        r2 = round(1.0 - (ss_res / ss_tot), 4)

    denom = np.abs(yt) + np.abs(yp)
    smape_mask = denom > smape_eps
    smape_n = int(np.sum(smape_mask))
    smape_pct: float | None = None
    if smape_n > 0:
        smape_pct = round(
            float(np.mean(200.0 * np.abs(err[smape_mask]) / denom[smape_mask])),
            4,
        )

    return {
        "n_samples": n,
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "r2": r2,
        "smape_pct": smape_pct,
        "smape_valid_samples": smape_n,
    }


def predict_baselines_for_split(
    train_df: pd.DataFrame,
    eval_df: pd.DataFrame,
    *,
    horizon_hours: int,
) -> pd.DataFrame:
    """Generate Persistence, Historical Average, and 24h Diurnal Seasonal Naive predictions.

    All learned statistics (station means and station-hour means) are fitted
    strictly on `train_df`. For `diurnal_seasonal_naive_24h` at horizon `h < 24`,
    we use `y(t + h - 24h)` which is `24 - h` hours before `t` (strictly <= t),
    falling back to the train-only `(station_id, hour_of_day)` mean when the
    24h lookback is unavailable at the start of the split.
    """
    if horizon_hours < 1 or horizon_hours >= 24:
        raise ValueError(
            f"Diurnal 24h seasonal naive requires 1 <= horizon_hours < 24 (got {horizon_hours})."
        )

    # Fit train-only lookup tables
    station_means = train_df.groupby("station_id")["target_at_t"].mean().to_dict()
    global_train_mean = float(train_df["target_at_t"].mean())

    train_work = train_df.copy()
    train_work["_hour_ist"] = pd.to_datetime(train_work["timestamp_local"]).dt.hour
    station_hour_means = (
        train_work.groupby(["station_id", "_hour_ist"])["target_at_t"].mean().to_dict()
    )

    eval_work = eval_df.sort_values(["station_id", "timestamp_utc"]).reset_index(drop=True).copy()
    target_col = f"target_{horizon_hours}h"

    # 1. Persistence: y_hat(t+h) = y(t)
    pred_persistence = eval_work["target_at_t"].to_numpy(dtype="float64")

    # 2. Historical Average: train-only station mean
    pred_hist_avg = (
        eval_work["station_id"].map(station_means).fillna(global_train_mean).to_numpy(dtype="float64")
    )

    # 3. Diurnal 24h Seasonal Naive: y(t - (24 - h)) within eval_work per station,
    #    with train-only (station_id, target_hour) fallback for the first (24-h) warm-up steps
    lookback_steps = 24 - horizon_hours
    lag_series = eval_work.groupby("station_id", sort=False)["target_at_t"].shift(lookback_steps)
    target_hours = (pd.to_datetime(eval_work["timestamp_local"]).dt.hour + horizon_hours) % 24
    fallback_series = pd.Series(
        [
            station_hour_means.get((str(sid), int(hr)), station_means.get(str(sid), global_train_mean))
            for sid, hr in zip(eval_work["station_id"].tolist(), target_hours.tolist(), strict=True)
        ],
        index=eval_work.index,
        dtype="float64",
    )
    pred_seasonal = lag_series.fillna(fallback_series).to_numpy(dtype="float64")

    return pd.DataFrame(
        {
            "timestamp_utc": eval_work["timestamp_utc"],
            "timestamp_local": eval_work["timestamp_local"],
            "station_id": eval_work["station_id"],
            "horizon_hours": horizon_hours,
            "y_true": eval_work[target_col].to_numpy(dtype="float64"),
            "pred_persistence": pred_persistence,
            "pred_historical_average": pred_hist_avg,
            "pred_diurnal_seasonal_naive_24h": pred_seasonal,
        }
    )


def evaluate_aq_baselines(
    aligned_df: pd.DataFrame,
    *,
    pollutants: tuple[str, ...] = CANONICAL_POLLUTANTS,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Evaluate all 3 baselines on the validation split across supported pollutants & horizons.

    The held-out test split is kept strictly untouched during Stage 4.
    """
    all_pred_frames: list[pd.DataFrame] = []
    results: list[dict[str, Any]] = []
    meta_summary: dict[str, Any] = {}

    for pollutant in pollutants:
        if pollutant not in aligned_df.columns:
            continue
        train_df, val_df, test_df, split_meta = build_aq_feature_splits(
            aligned_df,
            target_pollutant=pollutant,
        )
        # Keep test_df untouched — record only its row count & boundary for auditability
        if not meta_summary:
            meta_summary = {
                "supported_horizons_hours": split_meta["supported_horizons_hours"],
                "unsupported_horizons_hours": split_meta["unsupported_horizons_hours"],
                "horizon_policy_note": split_meta["horizon_policy_note"],
                "split_cutoffs_utc": split_meta["split_cutoffs_utc"],
                "split_row_counts": split_meta["split_row_counts"],
                "test_partition_status": f"UNTOUCHED ({len(test_df)} rows reserved for final evaluation)",
            }

        for h in split_meta["supported_horizons_hours"]:
            pred_df = predict_baselines_for_split(train_df, val_df, horizon_hours=int(h))
            pred_df.insert(0, "pollutant", pollutant)
            all_pred_frames.append(pred_df)

            y_true = pred_df["y_true"].to_numpy(dtype="float64")
            for model_name, col_name in (
                ("persistence", "pred_persistence"),
                ("historical_average", "pred_historical_average"),
                ("diurnal_seasonal_naive_24h", "pred_diurnal_seasonal_naive_24h"),
            ):
                metrics = compute_aq_metrics(y_true, pred_df[col_name].to_numpy(dtype="float64"))
                results.append(
                    {
                        "pollutant": pollutant,
                        "unit": "µg/m³",
                        "horizon_hours": int(h),
                        "model": model_name,
                        "eval_split": "val",
                        **metrics,
                    }
                )

    combined_preds = pd.concat(all_pred_frames, ignore_index=True) if all_pred_frames else pd.DataFrame()
    report = {
        "pipeline_stage": "M4.4_baseline_air_quality_forecasting",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "eval_split": "val",
        **meta_summary,
        "results": results,
    }
    return combined_preds, report


def run_m4_baselines(root: Path | None = None) -> dict[str, Any]:
    """Run Stage 4 baseline evaluation on curated data and persist predictions & metadata."""
    paths = get_paths(root)
    aligned_path = paths.data_curated / "air_quality" / "kolkata_aq_weather_aligned.parquet"
    if not aligned_path.exists():
        raise FileNotFoundError(f"Curated aligned AQ dataset not found: {aligned_path}")

    aligned_df = pd.read_parquet(aligned_path)
    dataset_id = str(aligned_df["dataset_id"].iloc[0])
    data_type = str(aligned_df["data_type"].iloc[0])
    source_sha = sha256_file(aligned_path)

    out_dir = paths.root / "artifacts" / "models" / "air_quality" / dataset_id / "m4_4_baselines"
    out_dir.mkdir(parents=True, exist_ok=True)

    preds_df, report = evaluate_aq_baselines(aligned_df)

    preds_path = out_dir / "baseline_val_predictions.parquet"
    preds_df.to_parquet(preds_path, index=False)

    report["city_id"] = "kolkata"
    report["dataset_id"] = dataset_id
    report["data_type"] = data_type
    report["source_parquet"] = str(aligned_path.relative_to(paths.root))
    report["source_sha256"] = source_sha
    report["predictions_parquet"] = str(preds_path.relative_to(paths.root))
    report["predictions_sha256"] = sha256_file(preds_path)

    report_path = out_dir / "baseline_evaluation_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    metadata = {
        "pipeline_stage": "M4.4_baseline_air_quality_forecasting",
        "generated_at_utc": report["generated_at_utc"],
        "city_id": "kolkata",
        "dataset_id": dataset_id,
        "data_type": data_type,
        "source_sha256": source_sha,
        "baselines_evaluated": list(BASELINE_MODELS),
        "test_partition_status": report["test_partition_status"],
        "report_path": str(report_path.relative_to(paths.root)),
        "predictions_path": str(preds_path.relative_to(paths.root)),
    }
    metadata_path = out_dir / "experiment_metadata.json"
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return report
