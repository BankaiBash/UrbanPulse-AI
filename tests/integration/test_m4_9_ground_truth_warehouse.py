"""Integration tests for Module 4.9 Multi-Station Ground-Truth Validation."""

from __future__ import annotations

import json
from pathlib import Path

from urbanpulse.air_quality.ground_truth_validation import run_ground_truth_validation


def test_m4_9_ground_truth_validation_with_ingested_openaq() -> None:
    root = Path(__file__).resolve().parents[2]
    res = run_ground_truth_validation(root=root, save_report=True)

    assert res["classification"] == "COMPLETE"
    assert res["openaq_api_key_configured"] is True
    assert res["openaq_rows_found"] >= 52000
    assert res["matched_timeseries_rows"] >= 51000
    assert res["stations_discovered_count"] == 17
    assert res["station_count"] == 13
    assert res["active_stations_without_observations"] == []
    assert len(res["retired_stations_without_2025_data"]) == 4
    assert res["evaluated_pollutants"] == ["co", "no2", "o3", "pm10", "pm25", "so2"]
    assert res["unobserved_pollutants"] == []
    assert res["evaluated_pairs"] == 73

    # Verify Jan 2025 baseline is preserved
    jan = res["jan_2025_baseline"]
    assert jan["evaluated_pairs"] == 1
    assert jan["comparisons"][0]["station_id"] == "8172"
    assert jan["comparisons"][0]["n_matched_hours"] == 675

    report_path = Path(res["report_path"])
    assert report_path.exists()
    persisted = json.loads(report_path.read_text(encoding="utf-8"))
    assert persisted["classification"] == "COMPLETE"
