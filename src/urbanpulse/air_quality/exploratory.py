"""Module 4.3 — Air Quality Exploratory Data Analysis on Validated Stage 2 Data."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from urbanpulse.air_quality.data_engineering import CANONICAL_POLLUTANTS
from urbanpulse.common.config import get_paths


def compute_pollutant_descriptive_stats(
    aligned_df: pd.DataFrame,
    pollutants: tuple[str, ...] = CANONICAL_POLLUTANTS,
) -> dict[str, dict[str, Any]]:
    """Compute descriptive statistics for each canonical pollutant without imputation."""
    out: dict[str, dict[str, Any]] = {}
    for p in pollutants:
        if p not in aligned_df.columns:
            continue
        ser = pd.to_numeric(aligned_df[p], errors="coerce")
        valid = ser.dropna()
        n_total = int(len(ser))
        n_valid = int(len(valid))
        n_miss = n_total - n_valid
        if n_valid == 0:
            out[p] = {
                "count_total": n_total,
                "count_valid": 0,
                "count_missing": n_miss,
                "missing_pct": 100.0 if n_total else 0.0,
            }
            continue
        q25, q50, q75 = np.percentile(valid, [25.0, 50.0, 75.0])
        out[p] = {
            "unit": "µg/m³",
            "count_total": n_total,
            "count_valid": n_valid,
            "count_missing": n_miss,
            "missing_pct": round((n_miss / n_total) * 100.0, 2) if n_total else 0.0,
            "mean": round(float(valid.mean()), 4),
            "std": round(float(valid.std(ddof=1)), 4) if n_valid > 1 else 0.0,
            "min": round(float(valid.min()), 4),
            "q25": round(float(q25), 4),
            "median": round(float(q50), 4),
            "q75": round(float(q75), 4),
            "iqr": round(float(q75 - q25), 4),
            "max": round(float(valid.max()), 4),
            "skewness": round(float(stats.skew(valid, bias=False)), 4) if n_valid > 2 else None,
            "kurtosis_excess": round(float(stats.kurtosis(valid, bias=False)), 4) if n_valid > 3 else None,
        }
    return out


def compute_temporal_patterns(
    aligned_df: pd.DataFrame,
    pollutants: tuple[str, ...] = CANONICAL_POLLUTANTS,
) -> dict[str, Any]:
    """Compute hourly diurnal, daily, monthly (where complete), and seasonal support diagnostics."""
    df = aligned_df.copy()
    ts_local = pd.to_datetime(df["timestamp_local"])
    df["hour_ist"] = ts_local.dt.hour
    df["date_ist"] = ts_local.dt.date.astype(str)
    df["month_ist"] = ts_local.dt.strftime("%Y-%m")

    span_days = float(
        (pd.to_datetime(df["timestamp_utc"]).max() - pd.to_datetime(df["timestamp_utc"]).min()).total_seconds()
        / 86400.0
    )
    distinct_months = sorted(df["month_ist"].unique().tolist())

    diurnal: dict[str, list[dict[str, Any]]] = {}
    daily: dict[str, list[dict[str, Any]]] = {}
    for p in pollutants:
        if p not in df.columns:
            continue
        h_grp = df.groupby("hour_ist")[p].agg(["count", "mean", "median", "std"]).reset_index()
        diurnal[p] = [
            {
                "hour_ist": int(r["hour_ist"]),
                "count": int(r["count"]),
                "mean": round(float(r["mean"]), 3) if pd.notna(r["mean"]) else None,
                "median": round(float(r["median"]), 3) if pd.notna(r["median"]) else None,
                "std": round(float(r["std"]), 3) if pd.notna(r["std"]) else None,
            }
            for _, r in h_grp.iterrows()
        ]
        d_grp = df.groupby("date_ist")[p].agg(["count", "mean", "min", "max"]).reset_index()
        daily[p] = [
            {
                "date_ist": str(r["date_ist"]),
                "count": int(r["count"]),
                "mean": round(float(r["mean"]), 3) if pd.notna(r["mean"]) else None,
                "min": round(float(r["min"]), 3) if pd.notna(r["min"]) else None,
                "max": round(float(r["max"]), 3) if pd.notna(r["max"]) else None,
            }
            for _, r in d_grp.iterrows()
        ]

    seasonal_supported = span_days >= 180.0
    return {
        "temporal_span_days": round(span_days, 2),
        "distinct_months": distinct_months,
        "seasonal_comparison_supported": seasonal_supported,
        "seasonal_note": (
            "Multi-season comparison supported."
            if seasonal_supported
            else f"Seasonal comparisons suppressed: dataset spans {span_days:.1f} days ({distinct_months}), winter-only."
        ),
        "monthly_comparison_supported": len(distinct_months) >= 2,
        "diurnal_profiles_ist": diurnal,
        "daily_summaries_ist": daily,
    }


def compute_pollutant_correlations(
    aligned_df: pd.DataFrame,
    pollutants: tuple[str, ...] = CANONICAL_POLLUTANTS,
) -> dict[str, dict[str, dict[str, float | None]]]:
    """Compute pairwise Pearson and Spearman correlations across pollutants."""
    cols = [p for p in pollutants if p in aligned_df.columns]
    pearson_df = aligned_df[cols].corr(method="pearson")
    spearman_df = aligned_df[cols].corr(method="spearman")

    def _to_dict(mat: pd.DataFrame) -> dict[str, dict[str, float | None]]:
        res: dict[str, dict[str, float | None]] = {}
        for r in mat.index:
            res[str(r)] = {
                str(c): (round(float(mat.loc[r, c]), 4) if pd.notna(mat.loc[r, c]) else None)
                for c in mat.columns
            }
        return res

    return {
        "pearson": _to_dict(pearson_df),
        "spearman": _to_dict(spearman_df),
    }


def compute_weather_pollutant_relationships(
    aligned_df: pd.DataFrame,
    pollutants: tuple[str, ...] = CANONICAL_POLLUTANTS,
) -> dict[str, Any]:
    """Analyze correlations between pollutants and genuinely aligned ERA5 weather variables."""
    weather_vars = [
        "temperature_2m",
        "relative_humidity_2m",
        "surface_pressure",
        "cloud_cover",
        "wind_speed_10m",
        "precipitation",
    ]
    avail_weather = [w for w in weather_vars if w in aligned_df.columns]
    if not avail_weather:
        return {"matched_rows": 0, "relationships": {}, "note": "No aligned weather columns present."}

    valid_weather_mask = aligned_df[avail_weather[0]].notna()
    sub = aligned_df.loc[valid_weather_mask].copy()
    matched_rows = int(len(sub))
    if matched_rows < 10:
        return {"matched_rows": matched_rows, "relationships": {}, "note": "Insufficient aligned weather rows."}

    relationships: dict[str, dict[str, dict[str, float | int | None]]] = {}
    for p in pollutants:
        if p not in sub.columns:
            continue
        relationships[p] = {}
        for w in avail_weather:
            pair = sub[[p, w]].dropna()
            n = int(len(pair))
            if n < 10 or float(pair[w].std()) == 0.0 or float(pair[p].std()) == 0.0:
                relationships[p][w] = {"n": n, "pearson_r": None, "spearman_rho": None}
                continue
            r_val, _ = stats.pearsonr(pair[p], pair[w])
            rho_val, _ = stats.spearmanr(pair[p], pair[w])
            relationships[p][w] = {
                "n": n,
                "pearson_r": round(float(r_val), 4),
                "spearman_rho": round(float(rho_val), 4),
            }

    return {
        "matched_rows": matched_rows,
        "unmatched_rows_excluded": int(len(aligned_df) - matched_rows),
        "weather_variables": avail_weather,
        "relationships": relationships,
        "note": "Computed strictly on exact hourly UTC-matched rows; 2025-01-31 NULL weather rows excluded.",
    }


def compute_missingness_and_quality_viz_payload(
    clean_long_df: pd.DataFrame,
    aligned_df: pd.DataFrame,
) -> dict[str, Any]:
    """Build structured visualization payloads for missingness and quality flags."""
    flag_counts = (
        clean_long_df.groupby(["parameter", "quality_flag"])
        .size()
        .reset_index(name="count")
        .to_dict(orient="records")
    )
    weather_missing = {
        col: int(aligned_df[col].isna().sum())
        for col in [
            "temperature_2m",
            "relative_humidity_2m",
            "surface_pressure",
            "cloud_cover",
            "wind_speed_10m",
            "wind_direction_10m",
            "precipitation",
        ]
        if col in aligned_df.columns
    }
    return {
        "pollutant_quality_flag_breakdown": flag_counts,
        "weather_aligned_missing_counts": weather_missing,
        "total_aligned_rows": int(len(aligned_df)),
    }


def run_aq_exploratory_analysis(root: Path | None = None) -> dict[str, Any]:
    """Run full M4.3 EDA on Stage 2 curated datasets and return structured report."""
    paths = get_paths(root)
    curated_dir = paths.data_curated / "air_quality"
    clean_long_df = pd.read_parquet(curated_dir / "kolkata_aq_clean_long.parquet")
    aligned_df = pd.read_parquet(curated_dir / "kolkata_aq_weather_aligned.parquet")

    data_type = str(aligned_df["data_type"].iloc[0]) if not aligned_df.empty else "UNKNOWN"
    dataset_id = str(aligned_df["dataset_id"].iloc[0]) if not aligned_df.empty else "UNKNOWN"

    return {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "city_id": "kolkata",
        "dataset_id": dataset_id,
        "data_type": data_type,
        "descriptive_statistics": compute_pollutant_descriptive_stats(aligned_df),
        "temporal_patterns": compute_temporal_patterns(aligned_df),
        "pollutant_correlations": compute_pollutant_correlations(aligned_df),
        "weather_pollutant_relationships": compute_weather_pollutant_relationships(aligned_df),
        "missingness_and_quality_viz": compute_missingness_and_quality_viz_payload(
            clean_long_df, aligned_df
        ),
    }
