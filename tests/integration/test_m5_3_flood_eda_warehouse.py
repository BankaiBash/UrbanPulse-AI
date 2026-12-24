"""Integration tests for Module 5.3 Flood Exploratory Spatial Analysis."""

from __future__ import annotations

from pathlib import Path

from urbanpulse.flood.exploratory import run_m5_exploratory_analysis


def test_m5_3_flood_eda_end_to_end() -> None:
    root = Path(__file__).resolve().parents[2]
    report = run_m5_exploratory_analysis(root=root)

    assert report["hydrological_computability"]["d8_twi_computed"] is True
    assert report["hydrological_computability"]["hand_computed"] is False
    assert report["maup_distributions"]["wards"]["elevation_mean_m"]["count"] == 141
    assert report["maup_distributions"]["h3_res7"]["twi_mean"]["count"] == 195
    assert report["maup_distributions"]["h3_res8"]["sink_depth_mean_m"]["count"] == 1365

    assert report["missing_data_audit"]["waterway_length_km"]["wards_null_count"] == 141
    assert report["missing_data_audit"]["observed_flood_label"]["h3_res8_null_count"] == 1365
    assert report["rainfall_seasonality_2024"]["annual_total_mm"] == 2083.4
    assert report["morans_i_wards"]["elevation_mean_m"]["morans_i"] > 0.5

    for fig_path in report["figures"].values():
        assert Path(fig_path).exists()
