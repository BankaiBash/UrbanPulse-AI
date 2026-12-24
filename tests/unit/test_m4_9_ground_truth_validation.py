"""Unit tests for Module 4.9 Ground-Truth Validation & Data-Source Separation."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from urbanpulse.air_quality.ground_truth_validation import (
    evaluate_cams_against_stations,
    run_ground_truth_validation,
)
from urbanpulse.common.provenance import DataType


def test_missing_credentials_returns_blocked_without_fabrication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENAQ_API_KEY", raising=False)
    res = run_ground_truth_validation(root=tmp_path)
    assert res["classification"] == "BLOCKED"
    assert res["openaq_api_key_configured"] is False
    assert res["openaq_rows_found"] == 0
    assert res["comparisons"] == []


def test_provenance_separation_and_cams_vs_station_metrics() -> None:
    ts = pd.date_range("2025-01-01T00:00:00Z", periods=30, freq="1h")
    cams_df = pd.DataFrame(
        {
            "timestamp_utc": ts,
            "station_id": ["cams_grid_kolkata"] * 30,
            "station_name": ["Kolkata CAMS"] * 30,
            "latitude": [22.6] * 30,
            "longitude": [88.4] * 30,
            "data_type": [DataType.MODEL_PREDICTED.value] * 30,
            "parameter": ["pm25"] * 30,
            "value": np.linspace(100.0, 158.0, 30) + 10.0,
        }
    )
    station_df = pd.DataFrame(
        {
            "timestamp_utc": list(ts) * 2,
            "station_id": ["stn_near"] * 30 + ["stn_far"] * 30,
            "station_name": ["Jadavpur"] * 30 + ["Distant City"] * 30,
            "latitude": [22.4955] * 30 + [28.6139] * 30,
            "longitude": [88.3709] * 30 + [77.2090] * 30,
            "data_type": [DataType.REAL_OBSERVED.value] * 60,
            "parameter": ["pm25"] * 60,
            "value": list(np.linspace(100.0, 158.0, 30)) * 2,
        }
    )

    out = evaluate_cams_against_stations(cams_df, station_df, max_distance_km=50.0, min_samples=24)
    assert out["status"] == "COMPLETE"
    assert out["evaluated_pairs"] == 1

    near = next(c for c in out["comparisons"] if c["station_id"] == "stn_near")
    far = next(c for c in out["comparisons"] if c["station_id"] == "stn_far")
    assert near["status"] == "EVALUATED"
    assert near["mae"] == pytest.approx(10.0)
    assert near["rmse"] == pytest.approx(10.0)
    assert near["bias_cams_minus_station"] == pytest.approx(10.0)
    assert near["pearson_r"] == pytest.approx(1.0)
    assert near["spearman_rho"] == pytest.approx(1.0)
    assert far["status"] == "SKIPPED_DISTANCE_EXCEEDED"

    # Mixing provenance must fail loudly
    bad_station = station_df.copy()
    bad_station["data_type"] = DataType.MODEL_PREDICTED.value
    with pytest.raises(ValueError, match="REAL_OBSERVED"):
        evaluate_cams_against_stations(cams_df, bad_station)
