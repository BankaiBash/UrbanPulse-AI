"""Integration tests for Module 7.5 Transit Forecasting FastAPI endpoints."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402

client = TestClient(app)


def test_transit_cities_stations_models_kolkata_and_limitations() -> None:
    cities = client.get("/api/v1/transit/cities")
    assert cities.status_code == 200
    cdata = cities.json()
    assert cdata["kolkata_forecasting_supported"] is False
    assert len(cdata["cities"]) == 2

    stations = client.get("/api/v1/transit/stations?borough=Manhattan&limit=5")
    assert stations.status_code == 200
    sdata = stations.json()
    assert sdata["total"] > 0
    assert len(sdata["stations"]) <= 5

    models = client.get("/api/v1/transit/models")
    assert models.status_code == 200
    mdata = models.json()
    assert mdata["feature_count"] == 38
    assert len(mdata["model_registry"]) == 15

    kolkata = client.get("/api/v1/transit/kolkata-infrastructure")
    assert kolkata.status_code == 200
    kdata = kolkata.json()
    assert kdata["forecasting_supported"] is False
    assert kdata["stop_count"] > 0

    lims = client.get("/api/v1/transit/limitations")
    assert lims.status_code == 200
    assert "DST_FALLBACK_UPSTREAM_COLLAPSED" in lims.json()["dst_limitation"]


def test_transit_observations_forecast_and_error_handling() -> None:
    stations = client.get("/api/v1/transit/stations?limit=1").json()["stations"]
    sid = stations[0]["station_complex_id"]

    obs = client.get(f"/api/v1/transit/observations?station_complex_id={sid}&limit=24")
    assert obs.status_code == 200
    assert len(obs.json()["observations"]) == 24

    fc = client.post("/api/v1/transit/forecast", json={"station_complex_id": sid, "horizon_hours": 1})
    assert fc.status_code == 200
    fdata = fc.json()
    assert fdata["station_complex_id"] == sid
    assert len(fdata["multi_horizon_forecasts"]) == 5
    assert fdata["selected_model"] == "hist_gradient_boosting"

    # Collapsed DST hour must be rejected cleanly (400), never fabricated
    dst_fc = client.post(
        "/api/v1/transit/forecast",
        json={
            "station_complex_id": sid,
            "horizon_hours": 1,
            "origin_timestamp_utc": "2026-11-01T05:00:00Z",
        },
    )
    assert dst_fc.status_code == 400

    # Invalid station -> 404
    bad_station = client.post(
        "/api/v1/transit/forecast",
        json={"station_complex_id": "NONEXISTENT_9999", "horizon_hours": 1},
    )
    assert bad_station.status_code == 404

    # Invalid horizon -> 400
    bad_h = client.post(
        "/api/v1/transit/forecast",
        json={"station_complex_id": sid, "horizon_hours": 5},
    )
    assert bad_h.status_code == 400
