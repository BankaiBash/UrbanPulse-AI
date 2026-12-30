"""Integration tests for Module 4.6 Air Quality Forecasting FastAPI endpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_aq_forecast_overview_pollutants_stations_and_metadata(client: TestClient) -> None:
    ov = client.get("/api/v1/aq-forecast/overview")
    assert ov.status_code == 200
    ov_data = ov.json()
    assert ov_data["city_id"] == "kolkata"
    assert ov_data["data_type"] == "MODEL_PREDICTED"
    assert ov_data["openaq_status"] in {"PENDING_CREDENTIALS", "AVAILABLE"}
    assert ov_data["supported_horizons_hours"] == [1, 3, 6, 12]
    assert ov_data["unsupported_horizons_hours"] == [24]
    assert ov_data["models_available_count"] == 72

    pol = client.get("/api/v1/aq-forecast/pollutants")
    assert pol.status_code == 200
    params = {p["parameter"] for p in pol.json()["pollutants"]}
    assert params == {"pm25", "pm10", "no2", "so2", "co", "o3"}

    stn = client.get("/api/v1/aq-forecast/stations")
    assert stn.status_code == 200
    assert stn.json()["stations"][0]["station_id"] == "cams_grid_kolkata"

    meta = client.get("/api/v1/aq-forecast/metadata")
    assert meta.status_code == 200
    assert meta.json()["model_registry"]["trained_model_count"] == 72


def test_aq_forecast_observations_and_validation_errors(client: TestClient) -> None:
    obs = client.get(
        "/api/v1/aq-forecast/observations",
        params={"pollutant": "pm25", "start_date": "2025-01-01", "end_date": "2025-01-02", "limit": 10},
    )
    assert obs.status_code == 200
    body = obs.json()
    assert body["unit"] == "µg/m³"
    assert body["data_type"] == "MODEL_PREDICTED"
    assert body["pagination"]["total"] == 48
    assert body["pagination"]["returned"] == 10

    # Invalid pollutant -> 400
    bad_pol = client.get("/api/v1/aq-forecast/observations", params={"pollutant": "methane"})
    assert bad_pol.status_code == 400

    # Unknown station -> 404
    bad_stn = client.get("/api/v1/aq-forecast/observations", params={"station_id": "nonexistent"})
    assert bad_stn.status_code == 404


def test_aq_forecast_generation_unsupported_horizon_and_missing_artifact(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Successful forecast (val-selected model)
    res = client.post(
        "/api/v1/aq-forecast/forecast",
        json={"pollutant": "o3", "horizon_hours": 3, "station_id": "cams_grid_kolkata"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["forecast_mode"] == "HISTORICAL_BACKTEST"
    assert data["data_type"] == "MODEL_PREDICTED"
    assert data["unit"] == "µg/m³"
    assert data["is_val_selected_model"] is True
    assert len(data["artifact_sha256"]) == 64
    assert data["conformal_80_lower"] is not None
    assert data["conformal_80_upper"] is not None

    # Unsupported 24h horizon -> 400
    bad_h = client.post(
        "/api/v1/aq-forecast/forecast",
        json={"pollutant": "pm25", "horizon_hours": 24},
    )
    assert bad_h.status_code == 400
    assert "24h" in bad_h.json()["detail"]

    # Invalid model name -> 400
    bad_m = client.post(
        "/api/v1/aq-forecast/forecast",
        json={"pollutant": "pm25", "horizon_hours": 1, "model_name": "lstm_magic"},
    )
    assert bad_m.status_code == 400

    # Missing persisted artifact -> graceful 503
    from app.services import aq_forecast_service

    monkeypatch.setattr(aq_forecast_service, "_artifacts_dir", lambda _ds="": Path("nonexistent_dir"))
    missing = client.post(
        "/api/v1/aq-forecast/forecast",
        json={"pollutant": "pm25", "horizon_hours": 1},
    )
    assert missing.status_code == 503


def test_aq_forecast_evaluation_avp_and_explainability(client: TestClient) -> None:
    ev = client.get("/api/v1/aq-forecast/evaluation")
    assert ev.status_code == 200
    ev_data = ev.json()
    assert len(ev_data["selections"]) == 24
    assert len(ev_data["underperformance_findings"]) > 0

    avp = client.get(
        "/api/v1/aq-forecast/actual-vs-predicted",
        params={"pollutant": "pm25", "horizon_hours": 1, "limit": 20},
    )
    assert avp.status_code == 200
    assert avp.json()["pagination"]["returned"] == 20

    exp = client.get(
        "/api/v1/aq-forecast/explainability",
        params={"pollutant": "o3", "horizon_hours": 3},
    )
    assert exp.status_code == 200
    assert len(exp.json()["top_features"]) == 10


def test_aq_ground_truth_validation_endpoint(client: TestClient) -> None:
    res = client.get("/api/v1/aq-forecast/ground-truth", params={"station_id": "10633", "pollutant": "pm25", "limit": 48})
    assert res.status_code == 200
    data = res.json()
    assert data["classification"] == "COMPLETE"
    assert data["station_count"] == 13
    assert data["evaluated_pairs"] == 73
    assert data["selected_station_id"] == "10633"
    assert len(data["timeseries"]) == 48
    assert client.get("/api/v1/aq-forecast/ground-truth", params={"station_id": "nonexistent"}).status_code == 404
