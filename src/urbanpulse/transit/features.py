"""Module 7.3 — Gap-Aware, Leakage-Safe Transit Feature Engineering & Baselines."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from urbanpulse.common.config import get_paths
from urbanpulse.geospatial.storage import sha256_file, write_json
from urbanpulse.transit.data_loader import load_nyc_ridership_aligned

FORECAST_HORIZONS: tuple[int, ...] = (1, 3, 6, 12, 24)
RIDERSHIP_LAGS: tuple[int, ...] = (1, 2, 3, 6, 12, 24, 168)

# Verified US Federal Holidays falling within 2025-12-01..2026-11-30 (OPM calendar)
US_FEDERAL_HOLIDAYS_2025_2026: frozenset[str] = frozenset(
    {
        "2025-12-25",
        "2026-01-01",
        "2026-01-19",
        "2026-02-16",
        "2026-05-25",
        "2026-06-19",
        "2026-07-03",
        "2026-07-04",
        "2026-09-07",
        "2026-10-12",
        "2026-11-11",
        "2026-11-26",
    }
)


def _register_parquet_view(view_name: str, parquet_path: Path, *, root: Path | None = None) -> None:
    db_path = get_paths(root).warehouse_db
    db_path.parent.mkdir(parents=True, exist_ok=True)
    escaped = str(parquet_path.resolve()).replace("'", "''")
    con = duckdb.connect(str(db_path))
    try:
        con.execute(f"CREATE OR REPLACE VIEW {view_name} AS SELECT * FROM read_parquet('{escaped}')")
    finally:
        con.close()


def build_gap_aware_transit_features(df: pd.DataFrame) -> pd.DataFrame:
    """Build strictly causal (`<= t`) lag, rolling, calendar, weather & horizon target features.

    Uses exact UTC timestamp joins per `station_complex_id` so the collapsed
    2026-11-01T05:00:00Z DST gap and any missing station hours remain strictly NaN
    rather than shifting future/past observations across gaps.
    """
    work = df.copy()
    work["timestamp_utc"] = pd.to_datetime(work["timestamp_utc"], utc=True)
    work = work.sort_values(["station_complex_id", "timestamp_utc"]).reset_index(drop=True)

    # Exact UTC lookup table for gap-safe lags and targets
    lookup = work[["station_complex_id", "timestamp_utc", "ridership", "transfers"]].copy()

    for k in RIDERSHIP_LAGS:
        shifted = lookup[["station_complex_id", "timestamp_utc", "ridership"]].copy()
        shifted["timestamp_utc"] = shifted["timestamp_utc"] + pd.Timedelta(hours=k)
        shifted = shifted.rename(columns={"ridership": f"ridership_lag_{k}h"})
        work = work.merge(shifted, on=["station_complex_id", "timestamp_utc"], how="left")

    for k in (1, 24, 168):
        shifted_tr = lookup[["station_complex_id", "timestamp_utc", "transfers"]].copy()
        shifted_tr["timestamp_utc"] = shifted_tr["timestamp_utc"] + pd.Timedelta(hours=k)
        shifted_tr = shifted_tr.rename(columns={"transfers": f"transfers_lag_{k}h"})
        work = work.merge(shifted_tr, on=["station_complex_id", "timestamp_utc"], how="left")

    # Past-only rolling stats from exact causal lags (t-1..t-w) -> zero leakage of t or future
    lag1 = work["ridership_lag_1h"]
    lag2 = work["ridership_lag_2h"]
    lag3 = work["ridership_lag_3h"]
    lag6 = work["ridership_lag_6h"]
    lag12 = work["ridership_lag_12h"]
    lag24 = work["ridership_lag_24h"]

    roll3 = pd.concat([lag1, lag2, lag3], axis=1)
    work["ridership_roll_mean_3h"] = roll3.mean(axis=1, skipna=False)
    work["ridership_roll_std_3h"] = roll3.std(axis=1, ddof=1, skipna=False)

    roll24_approx = pd.concat([lag1, lag2, lag3, lag6, lag12, lag24], axis=1)
    work["ridership_roll_mean_past_anchors"] = roll24_approx.mean(axis=1, skipna=False)
    work["ridership_roll_std_past_anchors"] = roll24_approx.std(axis=1, ddof=1, skipna=False)

    # New York local calendar & verified US federal holiday features
    ts_ny = work["timestamp_utc"].dt.tz_convert("America/New_York")
    work["hour_local"] = ts_ny.dt.hour.astype("int8")
    work["day_of_week"] = ts_ny.dt.dayofweek.astype("int8")
    work["is_weekend"] = (work["day_of_week"] >= 5).astype("int8")
    work["month_local"] = ts_ny.dt.month.astype("int8")
    work["is_us_federal_holiday"] = ts_ny.dt.strftime("%Y-%m-%d").isin(US_FEDERAL_HOLIDAYS_2025_2026).astype("int8")
    work["hour_sin"] = np.sin(2.0 * np.pi * work["hour_local"] / 24.0).astype("float32")
    work["hour_cos"] = np.cos(2.0 * np.pi * work["hour_local"] / 24.0).astype("float32")
    work["dow_sin"] = np.sin(2.0 * np.pi * work["day_of_week"] / 7.0).astype("float32")
    work["dow_cos"] = np.cos(2.0 * np.pi * work["day_of_week"] / 7.0).astype("float32")

    # Exact UTC targets for horizons 1, 3, 6, 12, 24h
    for h in FORECAST_HORIZONS:
        tgt = lookup[["station_complex_id", "timestamp_utc", "ridership"]].copy()
        tgt["timestamp_utc"] = tgt["timestamp_utc"] - pd.Timedelta(hours=h)
        tgt = tgt.rename(columns={"ridership": f"target_{h}h"})
        work = work.merge(tgt, on=["station_complex_id", "timestamp_utc"], how="left")

    return work


def split_chronological_70_15_15(
    feat_df: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Split strictly by global sorted `timestamp_utc` (70% train / 15% val / 15% test)."""
    unique_ts = np.sort(feat_df["timestamp_utc"].unique())
    n_ts = len(unique_ts)
    train_end_idx = int(n_ts * 0.70)
    val_end_idx = int(n_ts * 0.85)

    train_cut = pd.Timestamp(unique_ts[train_end_idx - 1]) if train_end_idx > 0 else pd.Timestamp.min
    val_cut = pd.Timestamp(unique_ts[val_end_idx - 1]) if val_end_idx > 0 else pd.Timestamp.min
    if train_cut.tzinfo is None:
        train_cut = train_cut.tz_localize("UTC")
    if val_cut.tzinfo is None:
        val_cut = val_cut.tz_localize("UTC")

    train_df = feat_df[feat_df["timestamp_utc"] <= train_cut].copy()
    val_df = feat_df[(feat_df["timestamp_utc"] > train_cut) & (feat_df["timestamp_utc"] <= val_cut)].copy()
    test_df = feat_df[feat_df["timestamp_utc"] > val_cut].copy()

    # Prevent cross-split target leakage: mask targets in train/val that cross into next split
    for h in FORECAST_HORIZONS:
        tcol = f"target_{h}h"
        if not train_df.empty:
            cross_tr = (train_df["timestamp_utc"] + pd.Timedelta(hours=h)) > train_cut
            train_df.loc[cross_tr, tcol] = np.nan
        if not val_df.empty:
            cross_va = (val_df["timestamp_utc"] + pd.Timedelta(hours=h)) > val_cut
            val_df.loc[cross_va, tcol] = np.nan

    meta = {
        "total_timestamps": int(n_ts),
        "train_rows": int(len(train_df)),
        "val_rows": int(len(val_df)),
        "test_rows": int(len(test_df)),
        "train_start_utc": train_df["timestamp_utc"].min().isoformat() if not train_df.empty else None,
        "train_end_utc": train_df["timestamp_utc"].max().isoformat() if not train_df.empty else None,
        "val_start_utc": val_df["timestamp_utc"].min().isoformat() if not val_df.empty else None,
        "val_end_utc": val_df["timestamp_utc"].max().isoformat() if not val_df.empty else None,
        "test_start_utc": test_df["timestamp_utc"].min().isoformat() if not test_df.empty else None,
        "test_end_utc": test_df["timestamp_utc"].max().isoformat() if not test_df.empty else None,
    }
    return train_df, val_df, test_df, meta


def compute_seasonal_naive_predictions(
    eval_df: pd.DataFrame,
    horizon_hours: int,
    seasonal_period_hours: int,
    history_df: pd.DataFrame | None = None,
) -> pd.Series:
    """Compute exact UTC target-aligned seasonal naive y(t + h - S) predictions."""
    cols = ["station_complex_id", "timestamp_utc", "ridership"]
    if history_df is not None and not history_df.empty:
        lookup_df = pd.concat([history_df[cols], eval_df[cols]], ignore_index=True)
    else:
        lookup_df = eval_df[cols].copy()

    lookup_df["station_complex_id"] = lookup_df["station_complex_id"].astype(str)
    lookup_df["timestamp_utc"] = pd.to_datetime(lookup_df["timestamp_utc"], utc=True)
    lookup_df = lookup_df.drop_duplicates(
        subset=["station_complex_id", "timestamp_utc"], keep="last"
    ).rename(columns={"timestamp_utc": "_ref_ts", "ridership": "_pred"})

    ref_df = pd.DataFrame(
        {
            "station_complex_id": eval_df["station_complex_id"].astype(str).to_numpy(),
            "_ref_ts": (
                pd.to_datetime(eval_df["timestamp_utc"], utc=True)
                + pd.Timedelta(hours=horizon_hours - seasonal_period_hours)
            ).to_numpy(),
        }
    )
    merged = ref_df.merge(lookup_df, on=["station_complex_id", "_ref_ts"], how="left")
    return pd.Series(merged["_pred"].to_numpy(dtype=np.float64), index=eval_df.index)


def evaluate_validation_baselines(
    val_df: pd.DataFrame,
    history_df: pd.DataFrame | None = None,
) -> list[dict[str, Any]]:
    """Evaluate non-learned Persistence y(t) & Seasonal-Naive y(t + h - S) baselines on val."""
    results: list[dict[str, Any]] = []
    for h in FORECAST_HORIZONS:
        tcol = f"target_{h}h"
        pred_s24 = compute_seasonal_naive_predictions(val_df, h, 24, history_df=history_df)
        pred_s168 = compute_seasonal_naive_predictions(val_df, h, 168, history_df=history_df)

        eval_frame = pd.DataFrame(
            {
                "y": val_df[tcol].to_numpy(dtype=np.float64),
                "persistence_t": val_df["ridership"].to_numpy(dtype=np.float64),
                "seasonal_naive_24h": pred_s24.to_numpy(dtype=np.float64),
                "seasonal_naive_168h": pred_s168.to_numpy(dtype=np.float64),
            }
        ).dropna()
        if eval_frame.empty:
            continue

        y = eval_frame["y"].to_numpy(dtype=np.float64)
        for bname, formula in (
            ("persistence_t", "y(t)"),
            ("seasonal_naive_24h", "y(t + h - 24h)"),
            ("seasonal_naive_168h", "y(t + h - 168h)"),
        ):
            p = eval_frame[bname].to_numpy(dtype=np.float64)
            diff = p - y
            results.append(
                {
                    "horizon_hours": h,
                    "baseline": bname,
                    "formula": formula,
                    "n_val_samples": int(len(eval_frame)),
                    "mae": round(float(np.mean(np.abs(diff))), 2),
                    "rmse": round(float(np.sqrt(np.mean(diff**2))), 2),
                }
            )
    return results


def run_m7_feature_engineering(*, root: Path | None = None) -> dict[str, Any]:
    """Execute Module 7.3 feature engineering on >=95% coverage NYC MTA primary cohort."""
    paths = get_paths(root)
    curated_dir = paths.data_curated / "transit"
    curated_dir.mkdir(parents=True, exist_ok=True)

    df = load_nyc_ridership_aligned(root=root)
    expected_hours = int(df["timestamp_utc"].nunique())
    counts = df.groupby("station_complex_id")["ridership"].count()
    primary_ids = set(counts[counts >= 0.95 * expected_hours].index.astype(str))
    cohort_df = df[df["station_complex_id"].astype(str).isin(primary_ids)].copy()

    feat_df = build_gap_aware_transit_features(cohort_df)
    train_df, val_df, test_df, split_meta = split_chronological_70_15_15(feat_df)
    val_baselines = evaluate_validation_baselines(val_df, history_df=train_df)

    outputs: dict[str, Any] = {}
    for split_name, sdf in (("train", train_df), ("val", val_df), ("test", test_df)):
        pq = curated_dir / f"nyc_mta_features_{split_name}.parquet"
        sdf.to_parquet(pq, index=False)
        view_name = f"nyc_mta_features_{split_name}"
        _register_parquet_view(view_name, pq, root=root)
        outputs[split_name] = {
            "row_count": int(len(sdf)),
            "parquet": str(pq.relative_to(paths.root)),
            "sha256": sha256_file(pq),
            "duckdb_view": view_name,
        }

    manifest = {
        "stage": "M7_3_Transit_Feature_Engineering",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "primary_cohort_stations": int(len(primary_ids)),
        "excluded_lower_coverage_stations": int(df["station_complex_id"].nunique() - len(primary_ids)),
        "horizons_hours": list(FORECAST_HORIZONS),
        "ridership_lags_hours": list(RIDERSHIP_LAGS),
        "dst_gap_policy": "Exact UTC timestamp joins; 2026-11-01T05:00:00Z DST_FALLBACK_UPSTREAM_COLLAPSED preserved as NaN gap without interpolation.",
        "splits": split_meta,
        "validation_baselines": val_baselines,
        "outputs": outputs,
    }
    write_json(curated_dir / "feature_manifest.json", manifest)
    return manifest
