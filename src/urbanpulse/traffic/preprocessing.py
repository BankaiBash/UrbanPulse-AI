"""Module 3.2 — Leakage-safe traffic data preprocessing, chronological splitting & manifest generation."""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from urbanpulse.common.config import get_paths
from urbanpulse.common.logging_utils import get_logger, log_event
from urbanpulse.ingestion.storage import write_manifest, write_quality_report
from urbanpulse.traffic.models import (
    SplitSummary,
    TrafficPreprocessingConfig,
    TrafficPreprocessingResult,
)
from urbanpulse.traffic.registry import get_traffic_dataset_spec

logger = get_logger("urbanpulse.traffic.preprocessing")


def _compute_split_cutoffs(
    sorted_timestamps: pd.Series,
    cfg: TrafficPreprocessingConfig,
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Compute strictly chronological train/val/test timestamp cutoffs."""
    unique_ts = pd.Index(sorted_timestamps.dropna().unique()).sort_values()
    n_ts = len(unique_ts)
    if n_ts < 3:
        raise ValueError(
            f"At least 3 unique timestamps are required for train/val/test splitting (got {n_ts})."
        )
    train_idx = max(0, min(n_ts - 3, int(round(n_ts * cfg.train_ratio)) - 1))
    val_idx = max(train_idx + 1, min(n_ts - 2, int(round(n_ts * (cfg.train_ratio + cfg.val_ratio))) - 1))
    return pd.Timestamp(unique_ts[train_idx]), pd.Timestamp(unique_ts[val_idx])


def _apply_causal_missing_strategy(
    df: pd.DataFrame,
    cfg: TrafficPreprocessingConfig,
    train_mask: pd.Series,
) -> tuple[pd.Series, dict[str, Any]]:
    """Impute missing speeds strictly without future leakage; fit learned stats on train only."""
    raw_speed = df["speed_clean_mph"].astype("float32")
    strategy = cfg.missing_value_strategy
    fit_params: dict[str, Any] = {"strategy": strategy}

    if strategy == "preserve_null":
        return raw_speed.copy(), fit_params

    if strategy == "past_ffill":
        # Strictly forward-fill from past observations within each sensor (never bfill from future)
        filled = df.groupby("sensor_id", sort=False)["speed_clean_mph"].ffill(
            limit=cfg.max_ffill_steps
        )
        fit_params["max_ffill_steps"] = cfg.max_ffill_steps
        return filled.astype("float32"), fit_params

    if strategy == "past_rolling_mean":
        shifted = df.groupby("sensor_id", sort=False)["speed_clean_mph"].shift(1)
        win = cfg.rolling_windows[-1]
        past_mean = (
            shifted.groupby(df["sensor_id"], sort=False)
            .rolling(win, min_periods=1)
            .mean()
            .reset_index(level=0, drop=True)
        )
        filled = raw_speed.where(raw_speed.notna(), past_mean.astype("float32"))
        fit_params["past_rolling_window"] = win
        return filled.astype("float32"), fit_params

    # train_sensor_median: fit per-sensor median and global fallback strictly on train_mask
    train_df = df.loc[train_mask]
    sensor_medians_ser = train_df.groupby("sensor_id")["speed_clean_mph"].median()
    global_median = float(train_df["speed_clean_mph"].median())
    if not np.isfinite(global_median):
        global_median = 0.0
    mapped_med = df["sensor_id"].map(sensor_medians_ser).fillna(global_median).astype("float32")
    filled = raw_speed.where(raw_speed.notna(), mapped_med)
    fit_params["global_train_median_mph"] = round(global_median, 4)
    fit_params["sensor_medians_fitted"] = int(sensor_medians_ser.notna().sum())
    return filled.astype("float32"), fit_params


def preprocess_traffic_frame(
    df: pd.DataFrame,
    config: TrafficPreprocessingConfig | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Run deterministic, leakage-safe preprocessing on a normalized traffic DataFrame.

    Returns `(train_df, val_df, test_df, metadata_dict)`.
    """
    cfg = config or TrafficPreprocessingConfig()
    spec = get_traffic_dataset_spec(cfg.dataset_id)

    if df.empty:
        raise ValueError("Input traffic DataFrame is empty.")

    work = df.copy()
    total_raw_rows = int(len(work))

    # 1. Timestamp normalization & validation
    work["timestamp_utc"] = pd.to_datetime(work["timestamp_utc"], utc=True, errors="coerce")
    invalid_ts = int(work["timestamp_utc"].isna().sum())
    if invalid_ts > 0:
        work = work.loc[work["timestamp_utc"].notna()].copy()

    work["sensor_id"] = work["sensor_id"].astype(str).str.strip()
    if "timestamp_local" not in work.columns or work["timestamp_local"].isna().any():
        work["timestamp_local"] = work["timestamp_utc"].dt.tz_convert(spec.timezone)
    else:
        work["timestamp_local"] = pd.to_datetime(work["timestamp_local"], utc=True, errors="coerce").dt.tz_convert(
            spec.timezone
        )

    # 2. Sensor-grouped chronological ordering & duplicate detection
    work = work.sort_values(["sensor_id", "timestamp_utc"], kind="mergesort").reset_index(drop=True)
    dup_mask = work.duplicated(subset=["sensor_id", "timestamp_utc"], keep="first")
    dup_removed = int(dup_mask.sum())
    if dup_removed > 0:
        work = work.loc[~dup_mask].reset_index(drop=True)

    # 3. Irregular sampling detection across unique timestamps
    unique_ts = work["timestamp_utc"].drop_duplicates().sort_values()
    expected_step = cfg.sampling_interval_minutes * 60
    diffs = unique_ts.diff().dropna().dt.total_seconds()
    missing_intervals = int((diffs > expected_step * 1.1).sum())

    # 4. Invalid speeds, missing values & explicit zero-speed policy
    speed_num = pd.to_numeric(work["speed_mph"], errors="coerce").astype("float32")
    invalid_speed_mask = speed_num.notna() & (
        (speed_num < cfg.min_valid_speed_mph) | (speed_num > cfg.max_valid_speed_mph)
    )
    invalid_speed_count = int(invalid_speed_mask.sum())
    work["is_invalid_speed"] = invalid_speed_mask
    work["is_zero_speed"] = speed_num.eq(0.0).fillna(False)

    clean_speed = speed_num.where(~invalid_speed_mask, np.nan)
    if cfg.treat_zero_as_missing:
        clean_speed = clean_speed.where(~work["is_zero_speed"], np.nan)
    work["speed_clean_mph"] = clean_speed.astype("float32")

    # Preserve original unit & provenance
    if "unit" not in work.columns:
        work["unit"] = spec.speed_unit
    if "city_id" not in work.columns:
        work["city_id"] = spec.city_id
    if "dataset_id" not in work.columns:
        work["dataset_id"] = spec.dataset_id
    if "data_type" not in work.columns:
        work["data_type"] = spec.data_type.value

    # 5. Chronological train/val/test split boundaries
    train_end_ts, val_end_ts = _compute_split_cutoffs(work["timestamp_utc"], cfg)
    train_mask = work["timestamp_utc"] <= train_end_ts
    val_mask = (work["timestamp_utc"] > train_end_ts) & (work["timestamp_utc"] <= val_end_ts)
    test_mask = work["timestamp_utc"] > val_end_ts

    # 6. Leakage-safe missing value treatment
    work["speed_processed_mph"], imputer_params = _apply_causal_missing_strategy(
        work, cfg, train_mask
    )
    work["is_imputed"] = work["speed_clean_mph"].isna() & work["speed_processed_mph"].notna()

    # 7. Outlier & congestion diagnostics fitted strictly on TRAIN split (never deletes rows)
    train_valid_speeds = work.loc[train_mask, "speed_processed_mph"].dropna().to_numpy(dtype=np.float64)
    if len(train_valid_speeds) >= 4:
        q1 = float(np.percentile(train_valid_speeds, 25))
        q3 = float(np.percentile(train_valid_speeds, 75))
        iqr = q3 - q1
        lower_fence = q1 - cfg.iqr_multiplier * iqr
        upper_fence = q3 + cfg.iqr_multiplier * iqr
    else:
        q1, q3, iqr, lower_fence, upper_fence = 0.0, 0.0, 0.0, -np.inf, np.inf

    work["is_outlier_iqr"] = work["speed_processed_mph"].notna() & (
        (work["speed_processed_mph"] < lower_fence) | (work["speed_processed_mph"] > upper_fence)
    )
    work["is_congestion_event"] = (
        work["speed_processed_mph"].notna()
        & (work["speed_processed_mph"] > 0.0)
        & (work["speed_processed_mph"] < cfg.congestion_threshold_mph)
    )

    # 8. Strictly causal past-looking lag, rolling & calendar features (grouped by sensor)
    grouped = work.groupby("sensor_id", sort=False)["speed_processed_mph"]
    feature_cols: list[str] = []
    for lag in cfg.lags:
        col = f"speed_lag_{lag}"
        work[col] = grouped.shift(lag).astype("float32")
        feature_cols.append(col)

    shifted_1 = grouped.shift(1)
    for win in cfg.rolling_windows:
        col = f"speed_roll_mean_{win}"
        work[col] = (
            shifted_1.groupby(work["sensor_id"], sort=False)
            .rolling(win, min_periods=1)
            .mean()
            .reset_index(level=0, drop=True)
            .astype("float32")
        )
        feature_cols.append(col)

    ts_loc = work["timestamp_local"]
    work["hour_of_day"] = ts_loc.dt.hour.astype("int16")
    work["day_of_week"] = ts_loc.dt.day_of_week.astype("int16")
    work["is_weekend"] = (ts_loc.dt.day_of_week >= 5).astype("bool")
    work["hour_sin"] = np.sin(2.0 * np.pi * work["hour_of_day"] / 24.0).astype("float32")
    work["hour_cos"] = np.cos(2.0 * np.pi * work["hour_of_day"] / 24.0).astype("float32")

    # 9. Learned feature standardization fitted EXCLUSIVELY on train_mask
    scaler_params: dict[str, dict[str, float]] = {}
    for col in feature_cols:
        train_vals = work.loc[train_mask, col].dropna().to_numpy(dtype=np.float64)
        mean_val = float(np.mean(train_vals)) if len(train_vals) > 0 else 0.0
        std_val = float(np.std(train_vals, ddof=0)) if len(train_vals) > 0 else 1.0
        if std_val <= 1e-12:
            std_val = 1.0
        scaler_params[col] = {"mean": round(mean_val, 6), "std": round(std_val, 6)}
        work[f"{col}_z"] = ((work[col] - mean_val) / std_val).astype("float32")

    train_df = work.loc[train_mask].reset_index(drop=True)
    val_df = work.loc[val_mask].reset_index(drop=True)
    test_df = work.loc[test_mask].reset_index(drop=True)

    metadata: dict[str, Any] = {
        "total_raw_rows": total_raw_rows,
        "invalid_timestamps_removed": invalid_ts,
        "duplicate_rows_removed": dup_removed,
        "invalid_speed_rows_flagged": invalid_speed_count,
        "missing_timestamp_intervals": missing_intervals,
        "sensor_count": int(work["sensor_id"].nunique()),
        "train_end_utc": train_end_ts.isoformat(),
        "val_end_utc": val_end_ts.isoformat(),
        "imputer_params": imputer_params,
        "outlier_fences_train_only": {
            "q1": round(q1, 4),
            "q3": round(q3, 4),
            "iqr": round(iqr, 4),
            "lower_fence": round(lower_fence, 4) if np.isfinite(lower_fence) else None,
            "upper_fence": round(upper_fence, 4) if np.isfinite(upper_fence) else None,
        },
        "scaler_params_train_only": scaler_params,
        "scaler_feature_names": feature_cols,
    }
    return train_df, val_df, test_df, metadata


def _build_split_summary(
    name: str,
    split_df: pd.DataFrame,
    parquet_path: Path,
) -> SplitSummary:
    ts = split_df["timestamp_utc"]
    return SplitSummary(
        split_name=name,  # type: ignore[arg-type]
        timestamp_count=int(ts.nunique()),
        row_count=int(len(split_df)),
        start_utc=ts.min().isoformat() if not split_df.empty else "",
        end_utc=ts.max().isoformat() if not split_df.empty else "",
        imputed_count=int(split_df["is_imputed"].sum()),
        remaining_null_count=int(split_df["speed_processed_mph"].isna().sum()),
        iqr_outlier_count=int(split_df["is_outlier_iqr"].sum()),
        congestion_event_count=int(split_df["is_congestion_event"].sum()),
        parquet_path=str(parquet_path),
    )


def _register_preprocessed_duckdb(
    *,
    db_path: Path,
    dataset_id: str,
    train_pq: Path,
    val_pq: Path,
    test_pq: Path,
    result: TrafficPreprocessingResult,
) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    try:
        for suffix, pq in (("train", train_pq), ("val", val_pq), ("test", test_pq)):
            esc = str(pq.resolve()).replace("'", "''")
            con.execute(
                f"CREATE OR REPLACE VIEW {dataset_id}_{suffix} AS SELECT * FROM read_parquet('{esc}')"
            )

        con.execute(
            """
            CREATE TABLE IF NOT EXISTS traffic_preprocessing_runs (
                run_id VARCHAR PRIMARY KEY,
                dataset_id VARCHAR,
                city_id VARCHAR,
                data_type VARCHAR,
                missing_value_strategy VARCHAR,
                treat_zero_as_missing BOOLEAN,
                train_rows BIGINT,
                val_rows BIGINT,
                test_rows BIGINT,
                manifest_path VARCHAR,
                created_at_utc VARCHAR
            )
            """
        )
        con.execute(
            "INSERT INTO traffic_preprocessing_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                result.run_id,
                result.dataset_id,
                result.city_id,
                result.data_type.value,
                result.missing_value_strategy,
                result.treat_zero_as_missing,
                result.train_summary.row_count,
                result.val_summary.row_count,
                result.test_summary.row_count,
                result.manifest_path,
                datetime.now(UTC).isoformat(),
            ],
        )
    finally:
        con.close()


def preprocess_traffic_dataset(
    config: TrafficPreprocessingConfig | None = None,
    *,
    root: Path | None = None,
) -> TrafficPreprocessingResult:
    """Execute Module 3.2 preprocessing on an ingested M3.1 traffic Parquet dataset."""
    t0 = time.perf_counter()
    cfg = config or TrafficPreprocessingConfig()
    spec = get_traffic_dataset_spec(cfg.dataset_id)
    paths = get_paths(root)
    run_id = f"m3_prep_{uuid.uuid4().hex[:12]}"

    obs_pq = paths.data_processed / "traffic" / cfg.dataset_id / f"{cfg.dataset_id}_observations.parquet"
    if not obs_pq.exists():
        raise FileNotFoundError(
            f"Ingested observations Parquet not found: {obs_pq}. Run Module 3.1 ingestion first."
        )

    src_manifest_path = paths.data_processed / "traffic" / cfg.dataset_id / "manifest.json"
    src_fingerprint = ""
    if src_manifest_path.exists():
        src_manifest = json.loads(src_manifest_path.read_text(encoding="utf-8"))
        src_fingerprint = str(src_manifest.get("dataset_fingerprint_sha256", ""))

    raw_df = pd.read_parquet(obs_pq)
    train_df, val_df, test_df, meta = preprocess_traffic_frame(raw_df, cfg)

    curated_dir = paths.data_curated / "traffic" / cfg.dataset_id
    curated_dir.mkdir(parents=True, exist_ok=True)
    train_pq = curated_dir / "train.parquet"
    val_pq = curated_dir / "val.parquet"
    test_pq = curated_dir / "test.parquet"

    train_df.to_parquet(train_pq, index=False, compression="zstd")
    val_df.to_parquet(val_pq, index=False, compression="zstd")
    test_df.to_parquet(test_pq, index=False, compression="zstd")

    train_sum = _build_split_summary("train", train_df, train_pq)
    val_sum = _build_split_summary("val", val_df, val_pq)
    test_sum = _build_split_summary("test", test_df, test_pq)

    warnings: list[str] = []
    if not cfg.treat_zero_as_missing:
        warnings.append(
            "Zero-speed observations (0.0 mph) preserved as observed speeds (treat_zero_as_missing=False). "
            "Set treat_zero_as_missing=True if aligning with DCRNN zero-dropout masking."
        )
    if meta["invalid_speed_rows_flagged"] > 0:
        warnings.append(
            f"Flagged {meta['invalid_speed_rows_flagged']} out-of-range speed observation(s) and set to NaN before imputation."
        )

    manifest_path = curated_dir / "preprocessing_manifest.json"
    manifest_payload = {
        "run_id": run_id,
        "dataset_id": cfg.dataset_id,
        "city_id": spec.city_id,
        "data_type": spec.data_type.value,
        "speed_unit": spec.speed_unit,
        "source_fingerprint_sha256": src_fingerprint,
        "config": cfg.model_dump(),
        "metadata": meta,
        "splits": {
            "train": train_sum.model_dump(),
            "val": val_sum.model_dump(),
            "test": test_sum.model_dump(),
        },
        "warnings": warnings,
        "generated_at_utc": datetime.now(UTC).isoformat(),
    }
    write_manifest(manifest_path, manifest_payload)
    report_path = write_quality_report("traffic", f"{cfg.dataset_id}_preprocessing", manifest_payload, root=root)

    result = TrafficPreprocessingResult(
        run_id=run_id,
        dataset_id=cfg.dataset_id,
        city_id=spec.city_id,
        data_type=spec.data_type,
        speed_unit=spec.speed_unit,
        missing_value_strategy=cfg.missing_value_strategy,
        treat_zero_as_missing=cfg.treat_zero_as_missing,
        sensor_count=meta["sensor_count"],
        total_raw_rows=meta["total_raw_rows"],
        duplicate_rows_removed=meta["duplicate_rows_removed"],
        invalid_speed_rows_flagged=meta["invalid_speed_rows_flagged"],
        missing_timestamp_intervals=meta["missing_timestamp_intervals"],
        train_summary=train_sum,
        val_summary=val_sum,
        test_summary=test_sum,
        scaler_feature_names=meta["scaler_feature_names"],
        manifest_path=str(manifest_path),
        report_path=str(report_path),
        duckdb_registered=True,
        warnings=warnings,
    )

    _register_preprocessed_duckdb(
        db_path=paths.warehouse_db,
        dataset_id=cfg.dataset_id,
        train_pq=train_pq,
        val_pq=val_pq,
        test_pq=test_pq,
        result=result,
    )

    log_event(
        logger,
        logging.INFO,
        "traffic_preprocessing_complete",
        run_id=run_id,
        dataset_id=cfg.dataset_id,
        train_rows=train_sum.row_count,
        val_rows=val_sum.row_count,
        test_rows=test_sum.row_count,
        duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
    )
    return result
