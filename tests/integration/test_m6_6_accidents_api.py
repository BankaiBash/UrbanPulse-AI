"""Integration tests for Module 6.6 Accident Intelligence FastAPI endpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_accidents_overview_coverage_records_and_methodology(client: TestClient) -> None:
    ov = client.get("/api/v1/accidents/overview")
    assert ov.status_code == 200
    ov_data = ov.json()
    assert ov_data["city_id"] == "kolkata"
    assert ov_data["modelling_case"] == "CASE_B_RELATIVE_ROAD_RISK"
    assert ov_data["availability_status"] == "UNAVAILABLE"
    assert ov_data["accidents_available"] is False
    assert ov_data["roads_available"] is True
    assert ov_data["supervised_ml_feasible"] is False
    assert ov_data["observation_count"] == 0
    assert ov_data["ward_count"] == 141
    assert ov_data["h3_res7_count"] == 195
    assert ov_data["h3_res8_count"] == 1365

    cov = client.get("/api/v1/accidents/coverage")
    assert cov.status_code == 200
    assert cov.json()["ward_count"] == 141

    rec = client.get("/api/v1/accidents/records", params={"limit": 10})
    assert rec.status_code == 200
    assert rec.json()["availability_status"] == "UNAVAILABLE"
    assert rec.json()["total_records"] == 0
    assert rec.json()["records"] == []

    meth = client.get("/api/v1/accidents/methodology")
    assert meth.status_code == 200
    assert meth.json()["modelling_case"] == "CASE_B_RELATIVE_ROAD_RISK"
    assert meth.json()["null_semantics_verified"] is True


def test_accidents_spatial_hotspots_roads_temporal_and_relationships(client: TestClient) -> None:
    wards = client.get("/api/v1/accidents/wards", params={"limit": 10})
    assert wards.status_code == 200
    w_data = wards.json()
    assert w_data["type"] == "FeatureCollection"
    assert w_data["availability_status"] == "UNAVAILABLE"
    assert w_data["pagination"]["total"] == 141
    assert w_data["pagination"]["returned"] == 10
    assert w_data["features"][0]["properties"]["hotspot_z_score"] is None
    assert w_data["features"][0]["properties"]["road_length_km"] is not None
    assert w_data["features"][0]["properties"]["relative_road_risk_index"] is not None

    h3 = client.get("/api/v1/accidents/h3", params={"resolution": 7, "limit": 20})
    assert h3.status_code == 200
    assert h3.json()["pagination"]["total"] == 195

    hot = client.get("/api/v1/accidents/hotspots")
    assert hot.status_code == 200
    assert hot.json()["statistical_significance_status"] == "UNAVAILABLE"
    assert hot.json()["output_type"] == "RELATIVE_ROAD_EXPOSURE_NOT_ACCIDENT_HOTSPOT"

    rn = client.get("/api/v1/accidents/road-network")
    assert rn.status_code == 200
    assert rn.json()["roads_available"] is True
    assert rn.json()["total_length_km"] > 4000.0

    tp = client.get("/api/v1/accidents/temporal")
    assert tp.status_code == 200
    assert tp.json()["availability_status"] == "UNAVAILABLE"
    assert tp.json()["sample_size"] == 0

    rel = client.get("/api/v1/accidents/relationships")
    assert rel.status_code == 200
    assert rel.json()["weather_context_status"] == "AVAILABLE_CONTEXT_ONLY"
    assert rel.json()["weather_sample_size"] == 8784
    assert rel.json()["traffic_relationship_status"] == "UNAVAILABLE"


def test_accidents_validation_errors_unavailable_and_m1_m5_preserved(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert client.get("/api/v1/accidents/wards", params={"ward_id": "999999"}).status_code == 404
    assert client.get("/api/v1/accidents/h3", params={"resolution": 9}).status_code == 400

    # Verify M1-M5 endpoints remain operational
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/traffic/overview").status_code == 200
    assert client.get("/api/v1/aq-forecast/overview").status_code == 200
    assert client.get("/api/v1/flood/overview").status_code == 200

    # Graceful 503 when artifacts are missing
    from app.services import accidents_service

    monkeypatch.setattr(accidents_service, "_reports_accidents_dir", lambda: Path("nonexistent_accidents_dir"))
    assert client.get("/api/v1/accidents/overview").status_code == 503
