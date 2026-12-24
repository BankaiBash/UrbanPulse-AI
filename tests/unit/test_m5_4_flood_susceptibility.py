"""Unit tests for Module 5.4 Relative Flood Susceptibility Index."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import Polygon

from urbanpulse.flood.susceptibility import (
    assign_susceptibility_tier,
    compute_susceptibility_index,
    run_weight_sensitivity_analysis,
)


def _synthetic_units() -> gpd.GeoDataFrame:
    poly = Polygon([(88.3, 22.5), (88.31, 22.5), (88.31, 22.51), (88.3, 22.51)])
    return gpd.GeoDataFrame(
        {
            "ward_id": ["low_basin", "mid", "high_ridge", "missing_unit"],
            "elevation_mean_m": [2.0, 6.0, 15.0, np.nan],
            "twi_mean": [10.0, 7.5, 5.0, np.nan],
            "slope_mean_deg": [0.5, 2.0, 6.0, np.nan],
            "sink_depth_mean_m": [4.0, 1.5, 0.1, 2.0],  # only 0.25 weight available -> INSUFFICIENT_DATA
            "geometry": [poly, poly, poly, poly],
        },
        crs="EPSG:4326",
    )


def test_susceptibility_index_ordering_tiers_and_missing_handling() -> None:
    gdf = _synthetic_units()
    scored = compute_susceptibility_index(gdf)

    assert bool(scored["is_flood_probability"].iloc[0]) is False
    assert scored["provenance_class"].iloc[0] == "RULE_BASED_INDEX"

    # Low basin must score higher than high ridge
    assert float(scored.iloc[0]["susceptibility_score"]) > float(scored.iloc[2]["susceptibility_score"])
    assert scored.iloc[0]["susceptibility_tier"] == "VERY_HIGH"
    assert scored.iloc[2]["susceptibility_tier"] == "LOW"

    # Unit with only 0.25 weight (< 0.50 threshold) must be NULL / INSUFFICIENT_DATA
    assert pd_isna(scored.iloc[3]["susceptibility_score"])
    assert scored.iloc[3]["susceptibility_tier"] == "INSUFFICIENT_DATA"
    assert assign_susceptibility_tier(0.49) == "MODERATE"


def pd_isna(v: object) -> bool:
    return v is None or (isinstance(v, float) and np.isnan(v))


def test_weight_sensitivity_analysis() -> None:
    gdf = _synthetic_units().iloc[:3].copy()
    sens = run_weight_sensitivity_analysis(gdf)
    assert len(sens) == 4
    for row in sens:
        assert row["spearman_rho_vs_baseline"] == pytest.approx(1.0)
