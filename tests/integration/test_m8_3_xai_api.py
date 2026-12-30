"""Integration tests for Module 8.3 Transit XAI FastAPI endpoints."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402

client = TestClient(app)


def test_transit_xai_metadata_and_global_importance_endpoints() -> None:
    meta = client.get("/api/v1/transit/explain-metadata")
    assert meta.status_code == 200
    mdata = meta.json()
    assert mdata["kolkata_explanations_supported"] is False
    assert mdata["supported_horizons"] == [1, 3, 6, 12, 24]
    assert mdata["feature_count"] == 38
    assert "not causal" in mdata["non_causal_disclaimer"].lower()

    gi = client.get("/api/v1/transit/global-importance")
    assert gi.status_code == 200
    gdata = gi.json()
    assert set(gdata["horizons"].keys()) == {"1h", "3h", "6h", "12h", "24h"}
    for h_key, h_val in gdata["horizons"].items():
        assert len(h_val["features"]) == 38, f"Expected 38 features for {h_key}"


def test_transit_explain_endpoint_all_horizons_and_errors() -> None:
    sid = client.get("/api/v1/transit/stations?limit=1").json()["stations"][0]["station_complex_id"]

    for h in (1, 3, 6, 12, 24):
        fc = client.post("/api/v1/transit/forecast", json={"station_complex_id": sid, "horizon_hours": h})
        assert fc.status_code == 200
        fdata = fc.json()

        exp = client.post(
            "/api/v1/transit/explain",
            json={
                "station_complex_id": sid,
                "horizon_hours": h,
                "origin_timestamp_utc": fdata["origin_timestamp_utc"],
            },
        )
        assert exp.status_code == 200
        edata = exp.json()
        assert edata["station_complex_id"] == sid
        assert edata["horizon_hours"] == h
        assert edata["feature_order_verified"] is True
        assert edata["feature_count"] == 38
        assert edata["clipped_prediction"] == fdata["predicted_ridership"]
        assert edata["reconstruction_error"] < 1e-4
        assert len(edata["contributions"]) == 38
        assert "C:\\" not in exp.text and "Traceback" not in exp.text

    # Invalid station -> 404
    bad_st = client.post("/api/v1/transit/explain", json={"station_complex_id": "NOPE_999", "horizon_hours": 1})
    assert bad_st.status_code == 404

    # Invalid horizon -> 400
    bad_h = client.post("/api/v1/transit/explain", json={"station_complex_id": sid, "horizon_hours": 7})
    assert bad_h.status_code == 400

    # Collapsed DST hour -> 400
    dst = client.post(
        "/api/v1/transit/explain",
        json={"station_complex_id": sid, "horizon_hours": 1, "origin_timestamp_utc": "2026-11-01T05:00:00Z"},
    )
    assert dst.status_code == 400
