"""Deterministic unit tests for M1.4 Warehouse, missing-data semantics & leak-free features."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from urbanpulse.warehouse.builder import build_warehouse
from urbanpulse.warehouse.features import (
    build_geospatial_cell_features,
    build_past_rolling_features,
    build_weather_calendar_features,
)
from urbanpulse.warehouse.queries import (
    get_dataset_registry,
    get_quality_results,
    get_warehouse_summary,
)


def _seed_kolkata(root: Path) -> None:
    cfg = root / "configs" / "cities"
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "kolkata.yaml").write_text(
        """city_id: kolkata
display_name: Kolkata, West Bengal, India
region: West Bengal
country: India
city_role: primary
timezone: Asia/Kolkata
storage_crs: EPSG:4326
metric_crs: EPSG:32645
center:
  latitude: 22.5726
  longitude: 88.3639
bounds:
  min_lat: 22.40
  max_lat: 22.72
  min_lon: 88.20
  max_lon: 88.50
reference_points: []
""",
        encoding="utf-8",
    )


def test_warehouse_builder_honest_unavailable_semantics(tmp_path: Path):
    _seed_kolkata(tmp_path)
    summary = build_warehouse("kolkata", root=tmp_path)
    assert summary["datasets_registered"] >= 8

    reg = {r["dataset_id"]: r for r in get_dataset_registry(root=tmp_path)}
    assert reg["kolkata_roads"]["availability_status"] == "UNAVAILABLE"
    assert reg["kolkata_waterways"]["availability_status"] == "UNAVAILABLE"
    assert reg["air_quality_observations"]["availability_status"] == "PENDING_CREDENTIALS"

    # Unavailable datasets must NEVER receive a disguised high quality score
    qual = {q["dataset_id"]: q for q in get_quality_results(root=tmp_path)}
    assert qual["kolkata_roads"]["quality_score"] is None
    assert qual["air_quality_observations"]["quality_score"] is None

    w_sum = get_warehouse_summary(root=tmp_path)
    assert w_sum["total_datasets"] == summary["datasets_registered"]


def test_feature_preparation_prevents_future_leakage():
    df = pd.DataFrame(
        {
            "station_id": ["s1"] * 4,
            "observed_at_utc": pd.date_range("2025-01-01", periods=4, freq="h", tz="UTC"),
            "observed_at_local": pd.date_range("2025-01-01", periods=4, freq="h", tz="Asia/Kolkata"),
            "value": [10.0, 20.0, 30.0, 100.0],
        }
    )
    cal = build_weather_calendar_features(df)
    assert "hour_of_day" in cal.columns
    assert "is_weekend" in cal.columns
    assert "hour_sin" in cal.columns

    feat = build_past_rolling_features(
        df, group_cols=["station_id"], lags=(1,), windows=(2,)
    )
    # Row 0 has no prior observation -> lag & rolling mean MUST be NaN
    assert pd.isna(feat.loc[0, "value_lag_1"])
    assert pd.isna(feat.loc[0, "value_roll_mean_2"])
    # Row 3 value is 100.0, so rolling mean MUST only use [20.0, 30.0] -> 25.0 (no leakage!)
    assert feat.loc[3, "value_lag_1"] == 30.0
    assert feat.loc[3, "value_roll_mean_2"] == pytest.approx(25.0)

    with pytest.raises(ValueError, match="strictly positive"):
        build_past_rolling_features(df, group_cols=["station_id"], lags=(0,))


def test_geospatial_cell_features_preserve_null_for_unavailable_osm():
    df = pd.DataFrame(
        {
            "h3_index": ["c1", "c2"],
            "cell_area_km2": [5.0, 5.0],
            "road_length_km": [None, 10.0],
            "waterway_length_km": [None, None],
        }
    )
    out = build_geospatial_cell_features(df)
    assert pd.isna(out.loc[0, "road_density_km_per_km2"])
    assert out.loc[1, "road_density_km_per_km2"] == pytest.approx(2.0)
    assert pd.isna(out.loc[0, "waterway_density_km_per_km2"])
