"""Module 4.3 — Leakage-Safe Air Quality Feature Engineering & Target Construction.

Builds strictly causal features (<= t) per station, determines supported
forecast horizons from actual temporal span, splits chronologically
(train/val/test), constructs split-isolated targets, and fits imputers/scalers
exclusively on training data.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

from urbanpulse.air_quality.data_engineering import CANONICAL_POLLUTANTS, sha256_file
from urbanpulse.air_quality.exploratory import run_aq_exploratory_analysis
from urbanpulse.common.config import get_paths
from urbanpulse.ingestion.storage import register_duckdb_view

ALL_CANDIDATE_HORIZONS: tuple[int, ...] = (1, 3, 6, 12, 24)
LAG_STEPS: tuple[int, ...] = (1, 2, 3, 6, 12, 24)
ROLL_WINDOWS: tuple[int, ...] = (3, 6, 12, 24)


def determine_supported_horizons(span_days: float) -> tuple[tuple[int, ...], tuple[int, ...], str]:
    """Determine supported horizons from actual temporal coverage without overclaiming.

    - < 60 days (e.g., 31-day Jan 2025 CAMS): 1h, 3h, 6h, 12h supported for
      prototype evaluation; 24h excluded because a 15% test split (~4.6 days)
      contains too few independent 24h cycles.
    - >= 60 days: 1h, 3h, 6h, 12h, 24h all supported.
    """
    if span_days < 2.0:
        return (), ALL_CANDIDATE_HORIZONS, "Dataset span < 2 days; insufficient for forecasting."
    if span_days < 60.0:
        return (
            (1, 3, 6, 12),
            (24,),
            f"Span is {span_days:.1f} days (< 60 days): 1h, 3h, 6h, 12h supported; 24h excluded as underpowered.",
        )
    return (
        ALL_CANDIDATE_HORIZONS,
        (),
        f"Span is {span_days:.1f} days (>= 60 days): 1h, 3h, 6h, 12h, 24h all supported.",
    )


def _imd_season_code(month: int) -> int:
    """Kolkata IMD meteorological season code: 0=Winter, 1=Pre-Monsoon, 2=Monsoon, 3=Post-Monsoon."""
    if month in (12, 1, 2):
        return 0
    if month in (3, 4, 5):
        return 1
    if month in (6, 7, 8, 9):
        return 2
    return 3


def compute_causal_aq_features(
    aligned_df: pd.DataFrame,
    *,
    target_pollutant: str = "pm25",
    include_weather: bool = True,
) -> tuple[pd.DataFrame, list[str]]:
    """Compute strictly causal predictors (available at timestamp t) per station."""
    if target_pollutant not in aligned_df.columns:
        raise ValueError(f"Target pollutant '{target_pollutant}' not found in dataset columns.")

    df = aligned_df.sort_values(["station_id", "timestamp_utc"]).reset_index(drop=True).copy()
    ts_local = pd.to_datetime(df["timestamp_local"])

    # 1. Current concentration at t
    df["target_at_t"] = pd.to_numeric(df[target_pollutant], errors="coerce").astype("float64")
    feature_cols: list[str] = ["target_at_t"]

    # 2. Historical pollutant lags (strictly <= t, grouped per station_id)
    grp_target = df.groupby("station_id", sort=False)["target_at_t"]
    for lag in LAG_STEPS:
        col = f"lag_{lag}h"
        df[col] = grp_target.shift(lag).astype("float64")
        feature_cols.append(col)

    # 3. Rolling mean & rolling std (strictly <= t, min_periods=1, ddof=0)
    for win in ROLL_WINDOWS:
        mean_col = f"roll_mean_{win}h"
        std_col = f"roll_std_{win}h"
        df[mean_col] = (
            grp_target.rolling(win, min_periods=1).mean().reset_index(level=0, drop=True).astype("float64")
        )
        df[std_col] = (
            grp_target.rolling(win, min_periods=1)
            .std(ddof=0)
            .reset_index(level=0, drop=True)
            .fillna(0.0)
            .astype("float64")
        )
        feature_cols.extend([mean_col, std_col])

    # 4. Time-of-day, day-of-week & seasonal/calendar features (Asia/Kolkata)
    hour = ts_local.dt.hour.astype("int64")
    dow = ts_local.dt.day_of_week.astype("int64")
    doy = ts_local.dt.day_of_year.astype("int64")
    month = ts_local.dt.month.astype("int64")

    df["hour_of_day"] = hour
    df["day_of_week"] = dow
    df["is_weekend"] = (dow >= 5).astype("int64")
    df["hour_sin"] = np.sin(2.0 * math.pi * hour / 24.0)
    df["hour_cos"] = np.cos(2.0 * math.pi * hour / 24.0)
    df["dow_sin"] = np.sin(2.0 * math.pi * dow / 7.0)
    df["dow_cos"] = np.cos(2.0 * math.pi * dow / 7.0)
    df["month"] = month
    df["day_of_year_sin"] = np.sin(2.0 * math.pi * doy / 366.0)
    df["day_of_year_cos"] = np.cos(2.0 * math.pi * doy / 366.0)
    df["imd_season_code"] = month.map(_imd_season_code).astype("int64")
    feature_cols.extend(
        [
            "hour_of_day",
            "day_of_week",
            "is_weekend",
            "hour_sin",
            "hour_cos",
            "dow_sin",
            "dow_cos",
            "month",
            "day_of_year_sin",
            "day_of_year_cos",
            "imd_season_code",
        ]
    )

    # 5. Meteorological predictors genuinely available at t (never future t+h)
    if include_weather:
        base_weather = [
            "temperature_2m",
            "relative_humidity_2m",
            "surface_pressure",
            "cloud_cover",
            "precipitation",
            "wind_speed_10m",
        ]
        avail_base = [c for c in base_weather if c in df.columns]
        if avail_base:
            df["weather_available_at_t"] = df[avail_base[0]].notna().astype("int64")
            feature_cols.append("weather_available_at_t")
            for c in avail_base:
                df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
                feature_cols.append(c)

            if "wind_speed_10m" in df.columns and "wind_direction_10m" in df.columns:
                wdir_rad = np.deg2rad(pd.to_numeric(df["wind_direction_10m"], errors="coerce"))
                wspd = pd.to_numeric(df["wind_speed_10m"], errors="coerce")
                # Meteorological wind vector components (u=eastward, v=northward)
                df["wind_u"] = (-wspd * np.sin(wdir_rad)).astype("float64")
                df["wind_v"] = (-wspd * np.cos(wdir_rad)).astype("float64")
                feature_cols.extend(["wind_u", "wind_v"])

    return df, feature_cols


def build_aq_feature_splits(
    aligned_df: pd.DataFrame,
    *,
    target_pollutant: str = "pm25",
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Generate leakage-safe chronological splits, split-isolated targets, and train-only scaling."""
    featured_df, feature_cols = compute_causal_aq_features(
        aligned_df,
        target_pollutant=target_pollutant,
        include_weather=True,
    )

    unique_ts = pd.Index(featured_df["timestamp_utc"].dropna().unique()).sort_values()
    n_ts = len(unique_ts)
    if n_ts < 12:
        raise ValueError(f"At least 12 unique hourly timestamps required (got {n_ts}).")

    span_days = float((unique_ts.max() - unique_ts.min()).total_seconds() / 86400.0)
    supported_horizons, unsupported_horizons, horizon_note = determine_supported_horizons(span_days)
    if not supported_horizons:
        raise ValueError(horizon_note)

    train_idx = max(0, min(n_ts - 3, int(round(n_ts * train_ratio)) - 1))
    val_idx = max(train_idx + 1, min(n_ts - 2, int(round(n_ts * (train_ratio + val_ratio))) - 1))
    train_cutoff = pd.Timestamp(unique_ts[train_idx])
    val_cutoff = pd.Timestamp(unique_ts[val_idx])

    train_df = featured_df.loc[featured_df["timestamp_utc"] <= train_cutoff].copy()
    val_df = featured_df.loc[
        (featured_df["timestamp_utc"] > train_cutoff) & (featured_df["timestamp_utc"] <= val_cutoff)
    ].copy()
    test_df = featured_df.loc[featured_df["timestamp_utc"] > val_cutoff].copy()

    # Construct targets independently within each split (prevents cross-split target leakage)
    target_cols: list[str] = []
    for h in supported_horizons:
        t_col = f"target_{h}h"
        target_cols.append(t_col)
        for split_df in (train_df, val_df, test_df):
            split_df[t_col] = (
                split_df.groupby("station_id", sort=False)["target_at_t"].shift(-h).astype("float64")
            )

    # Fit imputer + standard scaler strictly on TRAIN split only
    imputer = SimpleImputer(strategy="median")
    scaler = StandardScaler()

    train_x = imputer.fit_transform(train_df[feature_cols])
    val_x = imputer.transform(val_df[feature_cols])
    test_x = imputer.transform(test_df[feature_cols])

    train_scaled = scaler.fit_transform(train_x)
    val_scaled = scaler.transform(val_x)
    test_scaled = scaler.transform(test_x)

    scaled_cols = [f"{c}_scaled" for c in feature_cols]
    for idx_col, sc_name in enumerate(scaled_cols):
        train_df[sc_name] = train_scaled[:, idx_col]
        val_df[sc_name] = val_scaled[:, idx_col]
        test_df[sc_name] = test_scaled[:, idx_col]

    meta: dict[str, Any] = {
        "target_pollutant": target_pollutant,
        "supported_horizons_hours": list(supported_horizons),
        "unsupported_horizons_hours": list(unsupported_horizons),
        "horizon_policy_note": horizon_note,
        "feature_columns": feature_cols,
        "scaled_feature_columns": scaled_cols,
        "target_columns": target_cols,
        "split_cutoffs_utc": {
            "train_end_utc": train_cutoff.isoformat(),
            "val_end_utc": val_cutoff.isoformat(),
        },
        "split_row_counts": {
            "train": int(len(train_df)),
            "val": int(len(val_df)),
            "test": int(len(test_df)),
        },
        "train_only_imputer_medians": {
            col: round(float(val), 4)
            for col, val in zip(feature_cols, imputer.statistics_.tolist(), strict=True)
        },
    }
    return train_df.reset_index(drop=True), val_df.reset_index(drop=True), test_df.reset_index(drop=True), meta


def run_m4_eda_and_features(
    root: Path | None = None,
    *,
    target_pollutant: str = "pm25",
) -> dict[str, Any]:
    """Run Stage 3 EDA + feature engineering and persist Parquet, manifests, and DuckDB views."""
    if target_pollutant not in CANONICAL_POLLUTANTS:
        raise ValueError(f"Unsupported pollutant '{target_pollutant}'. Expected one of {CANONICAL_POLLUTANTS}.")

    paths = get_paths(root)
    curated_dir = paths.data_curated / "air_quality"
    reports_dir = paths.root / "artifacts" / "reports" / "air_quality"
    reports_dir.mkdir(parents=True, exist_ok=True)

    aligned_path = curated_dir / "kolkata_aq_weather_aligned.parquet"
    aligned_df = pd.read_parquet(aligned_path)

    eda_report = run_aq_exploratory_analysis(root=root)
    eda_report_path = reports_dir / "m4_3_eda_report.json"
    eda_report_path.write_text(json.dumps(eda_report, indent=2), encoding="utf-8")

    train_df, val_df, test_df, meta = build_aq_feature_splits(
        aligned_df, target_pollutant=target_pollutant
    )

    train_path = curated_dir / f"features_{target_pollutant}_train.parquet"
    val_path = curated_dir / f"features_{target_pollutant}_val.parquet"
    test_path = curated_dir / f"features_{target_pollutant}_test.parquet"
    train_df.to_parquet(train_path, index=False)
    val_df.to_parquet(val_path, index=False)
    test_df.to_parquet(test_path, index=False)

    register_duckdb_view(f"kolkata_aq_features_{target_pollutant}_train", train_path, root=root)
    register_duckdb_view(f"kolkata_aq_features_{target_pollutant}_val", val_path, root=root)
    register_duckdb_view(f"kolkata_aq_features_{target_pollutant}_test", test_path, root=root)

    manifest = {
        "pipeline_stage": "M4.3_eda_and_feature_engineering",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "city_id": "kolkata",
        "source_dataset_id": str(aligned_df["dataset_id"].iloc[0]),
        "source_data_type": str(aligned_df["data_type"].iloc[0]),
        "source_parquet": str(aligned_path.relative_to(paths.root)),
        "source_sha256": sha256_file(aligned_path),
        "eda_report_path": str(eda_report_path.relative_to(paths.root)),
        "output_parquets": {
            "train": str(train_path.relative_to(paths.root)),
            "val": str(val_path.relative_to(paths.root)),
            "test": str(test_path.relative_to(paths.root)),
        },
        "output_sha256": {
            "train": sha256_file(train_path),
            "val": sha256_file(val_path),
            "test": sha256_file(test_path),
        },
        **meta,
    }
    manifest_path = curated_dir / f"feature_manifest_{target_pollutant}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
