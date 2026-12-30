"""Integration tests for Module 6.3 Exploratory Accident & Road-Network Analysis."""

from __future__ import annotations

import json
from pathlib import Path

from urbanpulse.accidents.exploratory import run_m6_exploratory_analysis


def test_m6_3_exploratory_analysis_end_to_end() -> None:
    root = Path(__file__).resolve().parents[2]
    report = run_m6_exploratory_analysis(root=root)

    assert report["accident_observations_available"] is False
    assert report["road_network_available"] is True
    assert report["road_network_summary"]["status"] == "AVAILABLE"
    assert report["road_network_summary"]["sample_size"] > 30000
    assert report["temporal_patterns"]["status"] == "UNAVAILABLE"
    assert report["severity_distribution"]["status"] == "UNAVAILABLE"
    assert report["kde_hotspots"]["status"] == "UNAVAILABLE"
    assert report["accident_morans_i_wards"]["status"] == "UNAVAILABLE"
    assert report["accident_getis_ord_gi_star_wards"]["status"] == "UNAVAILABLE"
    assert report["traffic_congestion_relationship"]["status"] == "UNAVAILABLE"

    assert report["spatial_grid_readiness"]["ward_count"] == 141
    assert report["spatial_grid_readiness"]["h3_res7_cells"] == 195
    assert report["spatial_grid_readiness"]["h3_res8_cells"] == 1365
    assert report["weather_hazard_context_2024"]["sample_size"] == 8784

    report_path = root / "artifacts" / "reports" / "accidents" / "m6_3_eda_report.json"
    assert report_path.exists()
    loaded = json.loads(report_path.read_text(encoding="utf-8"))
    assert loaded["stage"] == "M6_3_Exploratory_Accident_and_Road_Network_Analysis"

    for fig_rel in report["figures"].values():
        fig_path = root / fig_rel
        assert fig_path.exists()
        assert "<svg" in fig_path.read_text(encoding="utf-8")
