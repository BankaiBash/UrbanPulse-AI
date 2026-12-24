"""Integration tests for Module 3.7 Traffic Forecasting FastAPI endpoints (/api/v1/traffic)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


def test_openapi_registers_all_8_traffic_routes_and_preserves_m1_m2(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    paths = set(schema["paths"].keys())
    expected = {
        "/api/v1/traffic/overview",
        "/api/v1/traffic/sensors",
        "/api/v1/traffic/observations",
        "/api/v1/traffic/forecast",
        "/api/v1/traffic/models",
        "/api/v1/traffic/evaluation",
        "/api/v1/traffic/comparison",
        "/api/v1/traffic/actual-vs-predicted",
    }
    assert expected.issubset(paths)
    assert len(paths) >= 51  # 43 M1/M2 routes + 8 M3.7 traffic routes (+ M4+ routes)

    # M1 & M2 regression sanity check
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/eda/overview").status_code == 200


def test_traffic_endpoints_valid_flows_and_numerical_forecast(client: TestClient) -> None:
    # 1. Overview
    ov = client.get("/api/v1/traffic/overview", params={"dataset_id": "metr_la"})
    assert ov.status_code == 200
    assert "X-Request-ID" in ov.headers
    ov_data = ov.json()
    assert ov_data["city_id"] == "los_angeles"
    assert ov_data["data_type"] == "BENCHMARK_CITY"
    assert ov_data["availability_status"] == "AVAILABLE"
    assert ov_data["sensor_count"] == 207

    # 2. Sensors
    sen = client.get("/api/v1/traffic/sensors", params={"dataset_id": "metr_la", "limit": 10})
    assert sen.status_code == 200
    sen_data = sen.json()
    assert sen_data["pagination"]["total"] == 207
    assert len(sen_data["sensors"]) == 10
    first_sensor_id = sen_data["sensors"][0]["sensor_id"]

    # 3. Historical observations
    obs = client.get(
        "/api/v1/traffic/observations",
        params={"dataset_id": "metr_la", "sensor_id": first_sensor_id, "limit": 20},
    )
    assert obs.status_code == 200
    obs_data = obs.json()
    assert obs_data["speed_unit"] == "mph"
    assert len(obs_data["observations"]) == 20

    # 4. Models inventory
    mods = client.get("/api/v1/traffic/models", params={"dataset_id": "metr_la"})
    assert mods.status_code == 200
    assert mods.json()["availability_status"] == "AVAILABLE"
    assert len(mods.json()["models"]) == 15  # 5 models x 3 horizons

    # 5. Forecast (persistence exactness + random_forest trusted artifact)
    fc_pers = client.post(
        "/api/v1/traffic/forecast",
        json={
            "dataset_id": "metr_la",
            "sensor_id": first_sensor_id,
            "horizon_minutes": 15,
            "model_name": "persistence",
        },
    )
    assert fc_pers.status_code == 200
    pers_data = fc_pers.json()
    assert pers_data["forecast_mode"] == "HISTORICAL_BACKTEST"
    assert pers_data["data_type"] == "BENCHMARK_CITY"
    assert pers_data["predicted_speed_mph"] == pytest.approx(pers_data["current_speed_mph"], abs=1e-3)

    fc_rf = client.post(
        "/api/v1/traffic/forecast",
        json={
            "dataset_id": "metr_la",
            "sensor_id": first_sensor_id,
            "horizon_minutes": 15,
            "model_name": "random_forest",
            "origin_timestamp_utc": pers_data["origin_timestamp_utc"],
        },
    )
    assert fc_rf.status_code == 200
    rf_data = fc_rf.json()
    assert rf_data["model_version"].startswith("m3_5_random_forest_")
    if rf_data["actual_speed_mph"] is not None:
        assert rf_data["absolute_error_mph"] == pytest.approx(
            abs(rf_data["actual_speed_mph"] - rf_data["predicted_speed_mph"]), abs=1e-2
        )

    # 6. Evaluation & Comparison & Actual vs Predicted
    ev = client.get("/api/v1/traffic/evaluation", params={"dataset_id": "metr_la"})
    assert ev.status_code == 200
    assert ev.json()["availability_status"] == "AVAILABLE"

    cmp_r = client.get(
        "/api/v1/traffic/comparison",
        params={"dataset_id": "metr_la", "horizon_minutes": 15},
    )
    assert cmp_r.status_code == 200
    assert len(cmp_r.json()["comparisons"]) == 5

    avp = client.get(
        "/api/v1/traffic/actual-vs-predicted",
        params={"dataset_id": "metr_la", "horizon_minutes": 15, "limit": 25},
    )
    assert avp.status_code == 200
    assert len(avp.json()["points"]) == 25


def test_traffic_validation_errors_and_honest_unavailable_states(client: TestClient) -> None:
    # SQL injection / unknown dataset -> 400
    r_bad_ds = client.get("/api/v1/traffic/overview", params={"dataset_id": "metr_la; DROP TABLE x"})
    assert r_bad_ds.status_code == 400

    # Unknown sensor -> 404
    r_bad_sen = client.get(
        "/api/v1/traffic/observations",
        params={"dataset_id": "metr_la", "sensor_id": "NONEXISTENT_SENSOR"},
    )
    assert r_bad_sen.status_code == 404

    # Invalid date range -> 400
    r_bad_dt = client.get(
        "/api/v1/traffic/observations",
        params={
            "dataset_id": "metr_la",
            "sensor_id": "773869",
            "start_date": "2012-06-10",
            "end_date": "2012-05-01",
        },
    )
    assert r_bad_dt.status_code == 400

    # Invalid horizon / limit -> 422
    assert client.get("/api/v1/traffic/sensors", params={"limit": 9999}).status_code == 422
    assert (
        client.post(
            "/api/v1/traffic/forecast",
            json={"dataset_id": "metr_la", "sensor_id": "773869", "horizon_minutes": 20},
        ).status_code
        == 422
    )

    # Un-ingested benchmark dataset (pems_bay) -> honest UNAVAILABLE, never fabricated
    pems_ov = client.get("/api/v1/traffic/overview", params={"dataset_id": "pems_bay"})
    assert pems_ov.status_code == 200
    assert pems_ov.json()["availability_status"] == "UNAVAILABLE"

    pems_fc = client.post(
        "/api/v1/traffic/forecast",
        json={"dataset_id": "pems_bay", "sensor_id": "400001", "horizon_minutes": 15},
    )
    assert pems_fc.status_code == 503
