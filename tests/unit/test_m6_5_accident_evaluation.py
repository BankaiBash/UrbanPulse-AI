"""Unit tests for Module 6.5 hotspot evaluation and explainability."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
from shapely.geometry import box

from urbanpulse.accidents.evaluation import (
    apply_benjamini_hochberg_fdr,
    evaluate_hotspot_outputs,
    evaluate_road_risk_sensitivity,
)


def test_benjamini_hochberg_fdr() -> None:
    p = np.array([0.001, 0.01, 0.04, 0.25, 0.80])
    res = apply_benjamini_hochberg_fdr(p, alpha=0.05)
    assert res["significant_count"] == 2  # 0.001*5/1=0.005, 0.01*5/2=0.025, 0.04*5/3=0.0667 (>0.05)
    assert res["adjusted_p_values"][0] <= res["adjusted_p_values"][1]


def test_evaluate_hotspot_outputs_conservation_and_fdr() -> None:
    gdf = gpd.GeoDataFrame(
        [
            {"ward_id": "W1", "modelling_case": "CASE_A_HOTSPOT_DETECTION", "accident_count": 10, "hotspot_p_value": 0.001, "geometry": box(0, 0, 1, 1)},
            {"ward_id": "W2", "modelling_case": "CASE_A_HOTSPOT_DETECTION", "accident_count": 5, "hotspot_p_value": 0.04, "geometry": box(1, 0, 2, 1)},
            {"ward_id": "W3", "modelling_case": "CASE_A_HOTSPOT_DETECTION", "accident_count": 1, "hotspot_p_value": 0.60, "geometry": box(2, 0, 3, 1)},
        ],
        crs="EPSG:4326",
    )
    res = evaluate_hotspot_outputs(gdf, expected_total_accidents=16)
    assert res["status"] == "AVAILABLE"
    assert res["aggregation_conserved"] is True
    assert res["uncorrected_p05_count"] == 2
    assert res["fdr_bh_p05_count"] == 1


def test_evaluate_road_risk_sensitivity_spearman() -> None:
    gdf = gpd.GeoDataFrame(
        [
            {"ward_id": "W1", "road_data_available": True, "road_density_km_per_km2": 12.0, "road_length_km": 24.0, "arterial_road_length_km": 12.0, "intersection_density_per_km2": 30.0, "geometry": box(0, 0, 1, 1)},
            {"ward_id": "W2", "road_data_available": True, "road_density_km_per_km2": 6.0, "road_length_km": 12.0, "arterial_road_length_km": 3.0, "intersection_density_per_km2": 15.0, "geometry": box(1, 0, 2, 1)},
            {"ward_id": "W3", "road_data_available": True, "road_density_km_per_km2": 2.0, "road_length_km": 4.0, "arterial_road_length_km": 0.0, "intersection_density_per_km2": 4.0, "geometry": box(2, 0, 3, 1)},
        ],
        crs="EPSG:4326",
    )
    res = evaluate_road_risk_sensitivity(gdf)
    assert res["status"] == "AVAILABLE"
    assert res["spearman_rank_stability"]["equal_weights"] >= 0.99
