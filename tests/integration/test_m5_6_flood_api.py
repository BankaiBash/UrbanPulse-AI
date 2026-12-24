"""Integration tests for Module 5.6 Flood Susceptibility FastAPI endpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_flood_overview_distribution_and_methodology(client: TestClient) -> None:
    ov = client.get("/api/v1/flood/overview")
    assert ov.status_code == 200
    ov_data = ov.json()
    assert ov_data["city_id"] == "kolkata"
    assert ov_data["approach"] == "RULE_BASED_INDEX"
    assert ov_data["is_flood_probability"] is False
    assert ov_data["ward_count"] == 141
    assert ov_data["h3_res7_count"] == 195
    assert ov_data["h3_res8_count"] == 1365

    dist = client.get("/api/v1/flood/distribution")
    assert dist.status_code == 200
    assert len(dist.json()["levels"]) == 3

    meth = client.get("/api/v1/flood/methodology")
    assert meth.status_code == 200
    m_data = meth.json()
    assert m_data["is_flood_probability"] is False
    assert len(m_data["sensitivity_analysis_wards"]) == 4
    assert len(m_data["lofo_ranking_stability_wards"]) == 4


def test_flood_wards_h3_features_and_contributions(client: TestClient) -> None:
    wards = client.get("/api/v1/flood/wards", params={"limit": 10})
    assert wards.status_code == 200
    w_data = wards.json()
    assert w_data["type"] == "FeatureCollection"
    assert w_data["pagination"]["total"] == 141
    assert w_data["pagination"]["returned"] == 10
    assert w_data["features"][0]["properties"]["waterway_length_km"] is None

    h3 = client.get("/api/v1/flood/h3", params={"resolution": 7, "limit": 20})
    assert h3.status_code == 200
    assert h3.json()["pagination"]["total"] == 195

    feats = client.get("/api/v1/flood/features", params={"level": "h3_res8", "limit": 15})
    assert feats.status_code == 200
    assert feats.json()["pagination"]["total"] == 1365

    contrib = client.get("/api/v1/flood/contributions", params={"limit": 5})
    assert contrib.status_code == 200
    assert len(contrib.json()["items"]) == 5


def test_flood_validation_errors_unavailable_and_m3_m4_preserved(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert client.get("/api/v1/flood/wards", params={"tier": "BOGUS"}).status_code == 400
    assert client.get("/api/v1/flood/wards", params={"ward_id": "999999"}).status_code == 404
    assert client.get("/api/v1/flood/h3", params={"resolution": 9}).status_code == 400
    assert client.get("/api/v1/flood/features", params={"level": "bad"}).status_code == 400

    # Preserved M3 traffic & M4 air-quality endpoints
    assert client.get("/api/v1/traffic/overview").status_code == 200
    assert client.get("/api/v1/aq-forecast/overview").status_code == 200

    # Graceful 503 when flood artifacts are missing
    from app.services import flood_service

    monkeypatch.setattr(flood_service, "_reports_flood_dir", lambda: Path("nonexistent_flood_dir"))
    assert client.get("/api/v1/flood/overview").status_code == 503
