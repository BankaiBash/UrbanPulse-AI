"""Unit tests for Module 6.4 accident hotspot detection and modelling."""

from __future__ import annotations

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

from urbanpulse.accidents.modelling import (
    compute_relative_road_risk_index,
    detect_historical_hotspots,
    select_modelling_case,
)


def test_select_modelling_case() -> None:
    assert select_modelling_case(accidents_available=True, roads_available=True) == "CASE_A_HOTSPOT_DETECTION"
    assert select_modelling_case(accidents_available=False, roads_available=True) == "CASE_B_RELATIVE_ROAD_RISK"
    assert select_modelling_case(accidents_available=False, roads_available=False) == "CASE_C_INSUFFICIENT_DATA"


def test_case_a_hotspot_detection_distinguishes_gi_star_and_dbscan() -> None:
    rows = []
    idx = 0
    for i in range(3):
        for j in range(3):
            cnt = 30.0 if (i <= 1 and j <= 1) else 1.0
            rows.append({"zone_id": f"Z{idx}", "accident_count": cnt, "geometry": box(88.34 + i * 0.01, 22.55 + j * 0.01, 88.35 + i * 0.01, 22.56 + j * 0.01)})
            idx += 1
    zones = gpd.GeoDataFrame(rows, crs="EPSG:4326")

    # 6 tightly clustered points inside (88.345, 22.555)
    pts = pd.DataFrame(
        [
            {"accident_id": f"A{k}", "latitude": 22.555 + k * 0.0001, "longitude": 88.345 + k * 0.0001, "is_valid_spatial": True}
            for k in range(6)
        ]
    )
    out, meta = detect_historical_hotspots(pts, zones, id_col="zone_id", dbscan_eps_m=300.0, dbscan_min_samples=5)
    assert meta["case"] == "CASE_A_HOTSPOT_DETECTION"
    assert meta["dbscan_cluster_count"] == 1
    assert "hotspot_z_score" in out.columns
    assert "raw_count_rank" in out.columns
    assert (out["output_type"] == "OBSERVED_ACCIDENT_HOTSPOT").all()


def test_case_b_relative_road_risk_index_never_claims_hotspots() -> None:
    zones = gpd.GeoDataFrame(
        [
            {
                "ward_id": "W1",
                "road_density_km_per_km2": 10.0,
                "road_length_km": 20.0,
                "arterial_road_length_km": 10.0,
                "intersection_density_per_km2": 30.0,
                "geometry": box(88.35, 22.56, 88.36, 22.57),
            },
            {
                "ward_id": "W2",
                "road_density_km_per_km2": 2.0,
                "road_length_km": 4.0,
                "arterial_road_length_km": 0.0,
                "intersection_density_per_km2": 5.0,
                "geometry": box(88.36, 22.56, 88.37, 22.57),
            },
        ],
        crs="EPSG:4326",
    )
    out, meta = compute_relative_road_risk_index(zones)
    assert meta["output_type"] == "RELATIVE_ROAD_EXPOSURE_NOT_ACCIDENT_HOTSPOT"
    assert (out["output_type"] == "RELATIVE_ROAD_EXPOSURE_NOT_ACCIDENT_HOTSPOT").all()
    assert float(out.loc[0, "relative_road_risk_index"]) == 1.0
    assert float(out.loc[1, "relative_road_risk_index"]) == 0.0
