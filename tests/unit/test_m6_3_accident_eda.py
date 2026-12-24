"""Unit tests for Module 6.3 exploratory accident and spatial statistics."""

from __future__ import annotations

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

from urbanpulse.accidents.exploratory import (
    analyze_accident_severity,
    analyze_accident_temporal_patterns,
    compute_getis_ord_gi_star,
    compute_kde_hotspots,
)


def test_unavailable_states_when_empty() -> None:
    empty_df = pd.DataFrame()
    assert analyze_accident_temporal_patterns(empty_df)["status"] == "UNAVAILABLE"
    assert analyze_accident_severity(empty_df)["status"] == "UNAVAILABLE"
    assert compute_kde_hotspots(empty_df)["status"] == "UNAVAILABLE"


def test_temporal_severity_and_kde_on_valid_fixture() -> None:
    df = pd.DataFrame(
        [
            {"timestamp_local": "2024-06-15 18:10:00+05:30", "latitude": 22.570, "longitude": 88.360, "is_valid_spatial": True, "severity": "FATAL", "fatalities": 1, "injuries": 0},
            {"timestamp_local": "2024-06-15 18:45:00+05:30", "latitude": 22.571, "longitude": 88.361, "is_valid_spatial": True, "severity": "MINOR_INJURY", "fatalities": 0, "injuries": 2},
            {"timestamp_local": "2024-06-16 09:15:00+05:30", "latitude": 22.572, "longitude": 88.362, "is_valid_spatial": True, "severity": "MINOR_INJURY", "fatalities": 0, "injuries": 1},
            {"timestamp_local": "2024-07-01 21:00:00+05:30", "latitude": 22.550, "longitude": 88.350, "is_valid_spatial": True, "severity": "NON_INJURY", "fatalities": 0, "injuries": 0},
            {"timestamp_local": "2024-07-02 22:00:00+05:30", "latitude": 22.569, "longitude": 88.359, "is_valid_spatial": True, "severity": "FATAL", "fatalities": 2, "injuries": 1},
        ]
    )
    temp = analyze_accident_temporal_patterns(df)
    assert temp["status"] == "AVAILABLE"
    assert temp["sample_size"] == 5
    assert temp["by_hour_local"][18] == 2

    sev = analyze_accident_severity(df)
    assert sev["status"] == "AVAILABLE"
    assert sev["total_fatalities"] == 3
    assert sev["total_injuries"] == 4

    kde = compute_kde_hotspots(df, grid_size=10)
    assert kde["status"] == "AVAILABLE"
    assert kde["sample_size"] == 5
    assert kde["max_density"] > 0.0


def test_getis_ord_gi_star_detects_spatial_cluster_and_handles_nulls() -> None:
    # 3x3 grid with high cluster in corner (0,0)-(1,1)
    rows = []
    idx = 0
    for i in range(3):
        for j in range(3):
            val = 50.0 if (i <= 1 and j <= 1) else 1.0
            rows.append({"zone_id": f"Z{idx}", "val": val, "geometry": box(i, j, i + 1, j + 1)})
            idx += 1
    gdf = gpd.GeoDataFrame(rows, crs="EPSG:4326")
    res = compute_getis_ord_gi_star(gdf, value_col="val", id_col="zone_id")
    assert res["status"] == "AVAILABLE"
    assert res["sample_size"] == 9
    assert res["max_z_score"] > 1.5

    null_gdf = gdf.copy()
    null_gdf["val"] = None
    assert compute_getis_ord_gi_star(null_gdf, value_col="val", id_col="zone_id")["status"] == "UNAVAILABLE"
