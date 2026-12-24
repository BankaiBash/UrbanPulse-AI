"""Unit tests for Module 5.5 Flood Susceptibility Evaluation & Explainability."""

from __future__ import annotations

import geopandas as gpd
from shapely.geometry import Polygon

from urbanpulse.flood.evaluation import (
    compute_factor_contributions,
    compute_lofo_ranking_stability,
    independently_verify_scores,
)
from urbanpulse.flood.susceptibility import compute_susceptibility_index


def test_independent_verification_and_factor_decomposition() -> None:
    poly = Polygon([(88.3, 22.5), (88.31, 22.5), (88.31, 22.51), (88.3, 22.51)])
    gdf = gpd.GeoDataFrame(
        {
            "ward_id": ["w1", "w2", "w3", "w4"],
            "elevation_mean_m": [2.5, 5.0, 9.0, 14.0],
            "twi_mean": [10.0, 8.0, 6.5, 5.0],
            "slope_mean_deg": [0.5, 1.5, 3.0, 5.5],
            "sink_depth_mean_m": [3.5, 2.0, 1.0, 0.2],
            "geometry": [poly, poly, poly, poly],
        },
        crs="EPSG:4326",
    )
    scored = compute_susceptibility_index(gdf)

    ver = independently_verify_scores(scored)
    assert ver["exact_match_within_1e4"] is True
    assert ver["all_scores_in_0_1"] is True
    assert ver["all_tiers_match"] is True

    contrib_df, shares = compute_factor_contributions(scored)
    assert len(contrib_df) == 4
    total_share = sum(v["mean_share_pct"] for v in shares.values())
    assert 99.0 <= total_share <= 101.0

    lofo = compute_lofo_ranking_stability(scored)
    assert len(lofo) == 4
