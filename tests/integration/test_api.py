"""Integration tests for Module 1 FastAPI Data Pipeline Monitor endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_endpoint():
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["default_city"] == "kolkata"
    assert body["duckdb_ok"] is True
    assert "version" in body


def test_config_cities_endpoint_returns_kolkata_without_paths():
    resp = client.get("/api/v1/config/cities")
    assert resp.status_code == 200
    body = resp.json()
    assert body["default_city"] == "kolkata"
    assert body["count"] >= 1
    ids = {c["city_id"] for c in body["cities"]}
    assert "kolkata" in ids
    assert "los_angeles" in body["planned_benchmark_cities"]
    assert "new_york" in body["planned_benchmark_cities"]
    assert "london" in body["planned_benchmark_cities"]
    raw_text = resp.text.lower()
    assert "c:\\users" not in raw_text
    assert "onedrive" not in raw_text


def test_config_datasets_endpoint_hides_secrets_and_paths(monkeypatch):
    from app.core.settings import get_settings

    secret_value = "my-secret-openaq-token-98765"
    monkeypatch.setenv("OPENAQ_API_KEY", secret_value)
    get_settings.cache_clear()
    try:
        resp = client.get("/api/v1/config/datasets")
        assert resp.status_code == 200
        body = resp.json()
        assert body["count"] >= 3
        by_id = {d["dataset_id"]: d for d in body["datasets"]}
        assert "kolkata_weather_hourly" in by_id
        assert by_id["kolkata_air_quality_openaq"]["api_key_configured"] is True
        raw_text = resp.text.lower()
        assert "c:\\users" not in raw_text
        assert secret_value not in resp.text
    finally:
        get_settings.cache_clear()


def test_list_datasets_contains_kolkata_sources():
    resp = client.get("/api/v1/datasets")
    assert resp.status_code == 200
    datasets = resp.json()
    ids = {d["dataset_id"] for d in datasets}
    assert "kolkata_weather_hourly" in ids
    assert "kolkata_air_quality_cams" in ids
    assert "kolkata_air_quality_openaq" in ids


def test_unknown_dataset_returns_404():
    assert client.get("/api/v1/datasets/does_not_exist/report").status_code == 404
    assert client.get("/api/v1/datasets/does_not_exist/preview").status_code == 404
    assert (
        client.post(
            "/api/v1/datasets/does_not_exist/run",
            json={"fetch_live": False},
        ).status_code
        == 404
    )


def test_upload_rejects_invalid_extension():
    resp = client.post(
        "/api/v1/datasets/kolkata_weather_hourly/upload",
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert resp.status_code == 400
    assert "Unsupported file type" in resp.json()["detail"]


def test_upload_rejects_empty_file():
    resp = client.post(
        "/api/v1/datasets/kolkata_weather_hourly/upload",
        files={"file": ("empty.csv", b"", "text/csv")},
    )
    assert resp.status_code == 400
    assert "empty" in resp.json()["detail"].lower()
