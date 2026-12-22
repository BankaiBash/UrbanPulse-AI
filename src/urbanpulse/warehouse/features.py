"""Leak-free feature preparation utilities for downstream ML modules (no training here)."""

from __future__ import annotations

import numpy as np
import pandas as pd


def build_weather_calendar_features(
    df: pd.DataFrame,
    timestamp_col: str = "observed_at_local",
) -> pd.DataFrame:
    """Add deterministic calendar & cyclical features without target leakage."""
    out = df.copy()
    ts = pd.to_datetime(out[timestamp_col], errors="coerce")
    out["hour_of_day"] = ts.dt.hour
    out["day_of_week"] = ts.dt.day_of_week
    out["month"] = ts.dt.month
    out["is_weekend"] = (ts.dt.day_of_week >= 5).astype("Int64")
    out["hour_sin"] = np.sin(2.0 * np.pi * ts.dt.hour / 24.0).round(6)
    out["hour_cos"] = np.cos(2.0 * np.pi * ts.dt.hour / 24.0).round(6)
    return out


def build_past_rolling_features(
    df: pd.DataFrame,
    *,
    group_cols: list[str],
    timestamp_col: str = "observed_at_utc",
    value_col: str = "value",
    lags: tuple[int, ...] = (1, 6, 24),
    windows: tuple[int, ...] = (3, 6, 24),
) -> pd.DataFrame:
    """Generate strictly past-looking lag and rolling features (zero future leakage).

    Rolling windows always apply `.shift(1)` prior to aggregation so the current
    observation `t` is NEVER included in its own feature window.
    """
    out = df.copy()
    sort_cols = [*group_cols, timestamp_col]
    out = out.sort_values(sort_cols, kind="mergesort").reset_index(drop=True)
    out[f"{value_col}_is_available"] = out[value_col].notna()

    grouped = out.groupby(group_cols, sort=False)[value_col]
    for lag in lags:
        if lag <= 0:
            raise ValueError("Lag horizon must be strictly positive to prevent leakage.")
        out[f"{value_col}_lag_{lag}"] = grouped.shift(lag)

    shifted = grouped.shift(1)
    for win in windows:
        if win <= 0:
            raise ValueError("Rolling window must be strictly positive.")
        out[f"{value_col}_roll_mean_{win}"] = (
            shifted.groupby([out[c] for c in group_cols], sort=False)
            .rolling(win, min_periods=1)
            .mean()
            .reset_index(level=list(range(len(group_cols))), drop=True)
        )
    return out


def build_geospatial_cell_features(h3_df: pd.DataFrame) -> pd.DataFrame:
    """Prepare H3 cell features preserving NULL semantics for unavailable OSM data."""
    out = h3_df.copy()
    if "cell_area_km2" in out.columns:
        area = pd.to_numeric(out["cell_area_km2"], errors="coerce").replace(0, np.nan)
        if "road_length_km" in out.columns:
            roads = pd.to_numeric(out["road_length_km"], errors="coerce")
            out["road_density_km_per_km2"] = (roads / area).round(4)
        if "waterway_length_km" in out.columns:
            ww = pd.to_numeric(out["waterway_length_km"], errors="coerce")
            out["waterway_density_km_per_km2"] = (ww / area).round(4)
    return out
