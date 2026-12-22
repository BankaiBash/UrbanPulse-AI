"""Integration tests for M1.2 FastAPI Weather, Air Quality & Ingestion endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_m1_2_weather_endpoints_schema():
    s = client.get("/api/v1/weather/summary")
    assert s.status_code == 200
    body = s.json()
    assert body["domain"] == "weather"
    assert "available" in body

    o = client.get("/api/v1/weather/observations?limit=5&offset=0")
    assert o.status_code == 200
    ob = o.json()
    assert ob["domain"] == "weather"
    assert isinstance(ob["rows"], list)


def test_m1_2_air_quality_endpoints_schema():
    assert client.get("/api/v1/air-quality/summary").status_code == 200
    assert client.get("/api/v1/air-quality/observations?limit=5").status_code == 200
    assert client.get("/api/v1/air-quality/stations").status_code == 200
    assert client.get("/api/v1/air-quality/sensors").status_code == 200


def test_m1_2_ingestion_runs_and_quality_endpoints():
    runs = client.get("/api/v1/ingestion/runs")
    assert runs.status_code == 200
    assert "items" in runs.json()

    qual = client.get("/api/v1/ingestion/quality")
    assert qual.status_code == 200
    assert "items" in qual.json()
