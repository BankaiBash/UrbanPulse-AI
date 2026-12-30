"""Module 7.2 — Reusable read-only data loaders for downstream M7 stages."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd

from urbanpulse.common.config import get_paths


def load_nyc_ridership_aligned(root: Path | None = None) -> pd.DataFrame:
    pq = get_paths(root).data_curated / "transit" / "nyc_mta_ridership_weather_aligned.parquet"
    if not pq.exists():
        raise FileNotFoundError(f"NYC aligned transit dataset not found: {pq}")
    return pd.read_parquet(pq)


def load_kolkata_transit_stops(root: Path | None = None) -> gpd.GeoDataFrame:
    pq = get_paths(root).data_curated / "transit" / "kolkata_transit_stops.parquet"
    if not pq.exists():
        raise FileNotFoundError(f"Kolkata transit stops dataset not found: {pq}")
    return gpd.read_parquet(pq)


def load_kolkata_transit_ward_summary(root: Path | None = None) -> gpd.GeoDataFrame:
    pq = get_paths(root).data_curated / "transit" / "kolkata_transit_ward_summary.parquet"
    if not pq.exists():
        raise FileNotFoundError(f"Kolkata transit ward summary not found: {pq}")
    return gpd.read_parquet(pq)
