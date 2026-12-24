"""Integration tests for Module 4.9 Ground-Truth Validation against ingested OpenAQ data."""

from __future__ import annotations

import json
from pathlib import Path

from urbanpulse.air_quality.ground_truth_validation import run_ground_truth_validation


def test_m4_9_ground_truth_validation_with_ingested_openaq() -> None:
    root = Path(__file__).resolve().parents[2]
    res = run_ground_truth_validation(root=root, save_report=True)

    assert res["classification"] == "PARTIAL"
    assert res["openaq_api_key_configured"] is True
    assert res["openaq_rows_found"] == 744
    assert res["stations_discovered_count"] == 17
    assert res["station_count"] == 1
    assert res["stations_with_observations"] == ["8172"]
    assert len(res["stations_without_observations"]) == 16
    assert res["evaluated_pollutants"] == ["pm25"]
    assert res["unobserved_pollutants"] == ["pm10", "no2", "so2", "co", "o3"]

    assert res["evaluated_pairs"] == 1
    comp = res["comparisons"][0]
    assert comp["station_id"] == "8172"
    assert comp["parameter"] == "pm25"
    assert comp["distance_to_cams_km"] <= 50.0
    assert comp["n_matched_hours"] == 675
    assert comp["bias_cams_minus_station"] < 0.0
    assert 0.5 < comp["pearson_r"] < 1.0

    report_path = Path(res["report_path"])
    assert report_path.exists()
    persisted = json.loads(report_path.read_text(encoding="utf-8"))
    assert persisted["classification"] == "PARTIAL"
