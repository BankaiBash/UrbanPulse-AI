"""Module 3.3 — Leakage-safe traffic forecasting feature engineering (15/30/60-min horizons)."""

from __future__ import annotations

import gc
import json
import logging
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import duckdb
import numpy as np
import pandas as pd

from urbanpulse.common.config import get_paths
from urbanpulse.common.logging_utils import get_logger, log_event
from urbanpulse.ingestion.storage import write_manifest
from urbanpulse.traffic.models import (
    FeatureSplitSummary,
    TrafficFeatureConfig,
    TrafficFeatureResult,
)
from urbanpulse.traffic.registry import get_traffic_dataset_spec

logger = get_logger("urbanpulse.traffic.features")


def build_traffic_features_frame(
    df: pd.DataFrame,
    config: TrafficFeatureConfig | None = None,
    *,
    sensor_index_map: dict[str, int] | None = None,
) -> tuple[pd.DataFrame, list[str], list[str]]:
    """Build leakage-safe forecasting features and explicit horizon targets on a single split.

    Every feature at prediction time `t` uses strictly observations `<= t` within the same
    `sensor_id`. Forecast targets `target_speed_{h}m` are computed strictly within this
    split via negative shift so future split boundaries are never crossed.
    """
    cfg = config or TrafficFeatureConfig()
    spec = get_traffic_dataset_spec(cfg.dataset_id)

    if df.empty:
        raise ValueError("Input split DataFrame is empty.")

    work = df.copy()
    work["timestamp_utc"] = pd.to_datetime(work["timestamp_utc"], utc=True, errors="coerce")
    if "timestamp_local" not in work.columns:
        work["timestamp_local"] = work["timestamp_utc"].dt.tz_convert(spec.timezone)
    else:
        work["timestamp_local"] = pd.to_datetime(
            work["timestamp_local"], utc=True, errors="coerce"
        ).dt.tz_convert(spec.timezone)

    work["sensor_id"] = work["sensor_id"].astype(str).str.strip()
    work = work.sort_values(["sensor_id", "timestamp_utc"], kind="mergesort").reset_index(drop=True)

    speed_col = "speed_processed_mph" if "speed_processed_mph" in work.columns else "speed_mph"
    speed = pd.to_numeric(work[speed_col], errors="coerce").astype("float32")
    work["speed_at_t_mph"] = speed

    # Sensor identity encoding (deterministic integer index)
    if sensor_index_map is None:
        unique_sensors = sorted(work["sensor_id"].unique())
        s_map = {sid: idx for idx, sid in enumerate(unique_sensors)}
    else:
        s_map = sensor_index_map
    work["sensor_index"] = work["sensor_id"].map(s_map).fillna(-1).astype("int32")

    # Calendar & cyclical encodings
    ts_loc = work["timestamp_local"]
    hour = ts_loc.dt.hour.astype("int16")
    dow = ts_loc.dt.day_of_week.astype("int16")
    work["hour_of_day"] = hour
    work["day_of_week"] = dow
    work["is_weekend"] = (dow >= 5).astype("int8")
    work["hour_sin"] = np.sin(2.0 * np.pi * hour / 24.0).astype("float32")
    work["hour_cos"] = np.cos(2.0 * np.pi * hour / 24.0).astype("float32")
    work["dow_sin"] = np.sin(2.0 * np.pi * dow / 7.0).astype("float32")
    work["dow_cos"] = np.cos(2.0 * np.pi * dow / 7.0).astype("float32")

    feature_cols: list[str] = [
        "sensor_index",
        "speed_at_t_mph",
        "hour_of_day",
        "day_of_week",
        "is_weekend",
        "hour_sin",
        "hour_cos",
        "dow_sin",
        "dow_cos",
    ]

    grouped_speed = work.groupby("sensor_id", sort=False)["speed_at_t_mph"]

    # Historical speed lags (strictly past: t - k)
    for lag in cfg.lags:
        col = f"speed_lag_{lag}"
        work[col] = grouped_speed.shift(lag).astype("float32")
        feature_cols.append(col)

    # Historical speed changes (momentum: speed(t) - speed(t - k))
    for dl in cfg.diff_lags:
        col = f"speed_diff_{dl}"
        lag_series = work[f"speed_lag_{dl}"] if dl in cfg.lags else grouped_speed.shift(dl)
        work[col] = (speed - lag_series).astype("float32")
        feature_cols.append(col)

    # Rolling statistics over past windows ending at prediction time t (strictly <= t)
    for win in cfg.rolling_windows:
        roller = grouped_speed.rolling(win, min_periods=1)
        m_col = f"speed_roll_mean_{win}"
        s_col = f"speed_roll_std_{win}"
        mn_col = f"speed_roll_min_{win}"
        mx_col = f"speed_roll_max_{win}"

        work[m_col] = roller.mean().reset_index(level=0, drop=True).astype("float32")
        # ddof=0 avoids NaN when min_periods=1 has 1 observation at start of series
        work[s_col] = roller.std(ddof=0).reset_index(level=0, drop=True).fillna(0.0).astype("float32")
        work[mn_col] = roller.min().reset_index(level=0, drop=True).astype("float32")
        work[mx_col] = roller.max().reset_index(level=0, drop=True).astype("float32")
        feature_cols.extend([m_col, s_col, mn_col, mx_col])

    # Historical congestion & dropout indicators (strictly <= t)
    work["is_congested_at_t"] = (
        speed.notna() & (speed > 0.0) & (speed < cfg.congestion_threshold_mph)
    ).astype("int8")
    work["is_zero_speed_at_t"] = (speed.notna() & speed.eq(0.0)).astype("int8")

    hist_win = max(cfg.rolling_windows)
    work[f"congestion_rate_roll_{hist_win}"] = (
        work.groupby("sensor_id", sort=False)["is_congested_at_t"]
        .rolling(hist_win, min_periods=1)
        .mean()
        .reset_index(level=0, drop=True)
        .astype("float32")
    )
    work[f"zero_speed_rate_roll_{hist_win}"] = (
        work.groupby("sensor_id", sort=False)["is_zero_speed_at_t"]
        .rolling(hist_win, min_periods=1)
        .mean()
        .reset_index(level=0, drop=True)
        .astype("float32")
    )
    feature_cols.extend(
        [
            "is_congested_at_t",
            "is_zero_speed_at_t",
            f"congestion_rate_roll_{hist_win}",
            f"zero_speed_rate_roll_{hist_win}",
        ]
    )

    # Explicit forecast targets (strictly within this split — zero cross-split leakage)
    target_cols: list[str] = []
    for h_min in cfg.horizons_minutes:
        steps = h_min // cfg.sampling_interval_minutes
        t_col = f"target_speed_{h_min}m"
        work[t_col] = grouped_speed.shift(-steps).astype("float32")
        target_cols.append(t_col)

    # Preserve provenance & units
    if "unit" not in work.columns:
        work["unit"] = spec.speed_unit
    if "city_id" not in work.columns:
        work["city_id"] = spec.city_id
    if "dataset_id" not in work.columns:
        work["dataset_id"] = spec.dataset_id
    if "data_type" not in work.columns:
        work["data_type"] = spec.data_type.value

    keep_cols = [
        "timestamp_utc",
        "timestamp_local",
        "sensor_id",
        "city_id",
        "dataset_id",
        "data_type",
        "unit",
        *feature_cols,
        *target_cols,
    ]
    out = work[keep_cols].copy()
    return out, feature_cols, target_cols


def _register_features_duckdb(
    *,
    db_path: Path,
    dataset_id: str,
    split_parquets: dict[str, Path],
    result: TrafficFeatureResult,
) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    try:
        for split_name, pq_path in split_parquets.items():
            esc = str(pq_path.resolve()).replace("'", "''")
            con.execute(
                f"CREATE OR REPLACE VIEW {dataset_id}_features_{split_name} AS SELECT * FROM read_parquet('{esc}')"
            )

        con.execute(
            """
            CREATE TABLE IF NOT EXISTS traffic_feature_runs (
                run_id VARCHAR PRIMARY KEY,
                dataset_id VARCHAR,
                city_id VARCHAR,
                data_type VARCHAR,
                feature_count INTEGER,
                target_count INTEGER,
                train_rows BIGINT,
                val_rows BIGINT,
                test_rows BIGINT,
                manifest_path VARCHAR,
                created_at_utc VARCHAR
            )
            """
        )
        con.execute(
            "INSERT INTO traffic_feature_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                result.run_id,
                result.dataset_id,
                result.city_id,
                result.data_type.value,
                len(result.feature_columns),
                len(result.target_columns),
                result.train_summary.row_count,
                result.val_summary.row_count,
                result.test_summary.row_count,
                result.manifest_path,
                datetime.now(UTC).isoformat(),
            ],
        )
    finally:
        con.close()


def generate_traffic_features(
    config: TrafficFeatureConfig | None = None,
    *,
    root: Path | None = None,
) -> TrafficFeatureResult:
    """Generate and persist Module 3.3 feature matrices split-by-split to keep memory low."""
    t0 = time.perf_counter()
    cfg = config or TrafficFeatureConfig()
    spec = get_traffic_dataset_spec(cfg.dataset_id)
    paths = get_paths(root)
    run_id = f"m3_feat_{uuid.uuid4().hex[:12]}"

    curated_dir = paths.data_curated / "traffic" / cfg.dataset_id
    prep_manifest_path = curated_dir / "preprocessing_manifest.json"
    prep_fingerprint = ""
    if prep_manifest_path.exists():
        pm = json.loads(prep_manifest_path.read_text(encoding="utf-8"))
        prep_fingerprint = str(pm.get("source_fingerprint_sha256", ""))

    # Load deterministic sensor_index_map from M3.1 sensors Parquet if available
    sensors_pq = paths.data_processed / "traffic" / cfg.dataset_id / f"{cfg.dataset_id}_sensors.parquet"
    sensor_map: dict[str, int] | None = None
    if sensors_pq.exists():
        sdf = pd.read_parquet(sensors_pq, columns=["sensor_id", "sensor_index"])
        sensor_map = {
            str(r["sensor_id"]): int(r["sensor_index"])
            for _, r in sdf.iterrows()
        }

    split_summaries: dict[str, FeatureSplitSummary] = {}
    split_parquets: dict[str, Path] = {}
    feature_cols: list[str] = []
    target_cols: list[str] = []

    split_names: tuple[Literal["train", "val", "test"], ...] = ("train", "val", "test")
    for split_name in split_names:
        in_pq = curated_dir / f"{split_name}.parquet"
        if not in_pq.exists():
            raise FileNotFoundError(
                f"Preprocessed split not found: {in_pq}. Run Module 3.2 preprocessing first."
            )
        split_df = pd.read_parquet(in_pq)
        feat_df, f_cols, t_cols = build_traffic_features_frame(
            split_df, cfg, sensor_index_map=sensor_map
        )
        del split_df
        gc.collect()

        feature_cols = f_cols
        target_cols = t_cols

        out_pq = curated_dir / f"features_{split_name}.parquet"
        feat_df.to_parquet(out_pq, index=False, compression="zstd")
        split_parquets[split_name] = out_pq

        valid_targets = {tc: int(feat_df[tc].notna().sum()) for tc in target_cols}
        split_summaries[split_name] = FeatureSplitSummary(
            split_name=split_name,
            row_count=int(len(feat_df)),
            column_count=int(len(feat_df.columns)),
            valid_target_counts=valid_targets,
            parquet_path=str(out_pq),
        )
        del feat_df
        gc.collect()

    warnings = [
        "Forecast targets are computed strictly within each split; the final 3/6/12 timestamps per sensor "
        "in each split have NaN targets for 15/30/60-min horizons to prevent cross-split leakage.",
        "Initial timestamps per sensor have NaN for longer historical lags (e.g., speed_lag_24) where prior history is absent.",
    ]

    manifest_path = curated_dir / "feature_manifest.json"
    manifest_payload: dict[str, Any] = {
        "run_id": run_id,
        "dataset_id": cfg.dataset_id,
        "city_id": spec.city_id,
        "data_type": spec.data_type.value,
        "speed_unit": spec.speed_unit,
        "source_fingerprint_sha256": prep_fingerprint,
        "config": cfg.model_dump(),
        "feature_columns": feature_cols,
        "target_columns": target_cols,
        "splits": {k: v.model_dump() for k, v in split_summaries.items()},
        "warnings": warnings,
        "generated_at_utc": datetime.now(UTC).isoformat(),
    }
    write_manifest(manifest_path, manifest_payload)

    result = TrafficFeatureResult(
        run_id=run_id,
        dataset_id=cfg.dataset_id,
        city_id=spec.city_id,
        data_type=spec.data_type,
        speed_unit=spec.speed_unit,
        horizons_minutes=list(cfg.horizons_minutes),
        feature_columns=feature_cols,
        target_columns=target_cols,
        train_summary=split_summaries["train"],
        val_summary=split_summaries["val"],
        test_summary=split_summaries["test"],
        manifest_path=str(manifest_path),
        duckdb_registered=True,
        warnings=warnings,
    )

    _register_features_duckdb(
        db_path=paths.warehouse_db,
        dataset_id=cfg.dataset_id,
        split_parquets=split_parquets,
        result=result,
    )

    log_event(
        logger,
        logging.INFO,
        "traffic_features_complete",
        run_id=run_id,
        dataset_id=cfg.dataset_id,
        features=len(feature_cols),
        targets=len(target_cols),
        duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
    )
    return result
