"""Integration tests for M1.3 Geospatial FastAPI endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_geospatial_summary_endpoint():
    resp = client.get("/api/v1/geospatial/summary")
    assert resp.status_code == 200
    body = resp.json()
    assert body["city_id"] == "kolkata"
    assert body["storage_crs"] == "EPSG:4326"
    assert body["metric_crs"] == "EPSG:32645"
    assert "c:\\users" not in resp.text.lower()


def test_geospatial_wards_and_quality_endpoints():
    w_resp = client.get("/api/v1/geospatial/wards?limit=5")
    assert w_resp.status_code in {200, 404}
    if w_resp.status_code == 200:
        fc = w_resp.json()
        assert fc["type"] == "FeatureCollection"
        assert len(fc["features"]) <= 5

    q_resp = client.get("/api/v1/geospatial/quality")
    assert q_resp.status_code == 200
    assert "reports" in q_resp.json()


def test_geospatial_unknown_ward_returns_404():
    resp = client.get("/api/v1/geospatial/wards/does_not_exist_9999")
    assert resp.status_code == 404
