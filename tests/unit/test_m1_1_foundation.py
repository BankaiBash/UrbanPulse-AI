"""Unit tests for M1.1 Backend Foundation: settings, city registry, directories, logging."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.settings import AppSettings
from app.main import create_app
from urbanpulse.common.config import CityBounds, list_city_configs, load_city_config
from urbanpulse.common.logging_utils import JsonFormatter, set_run_id


def test_app_startup_and_lifespan_health():
    app = create_app()
    with TestClient(app) as client:
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["default_city"] == "kolkata"
        assert data["duckdb_ok"] is True


def test_settings_defaults_and_validation(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("URBANPULSE_CITY", "  Kolkata ")
    monkeypatch.setenv("URBANPULSE_ENV", "production")
    settings = AppSettings()
    assert settings.default_city == "kolkata"
    assert settings.environment == "production"

    with pytest.raises(ValidationError):
        AppSettings(URBANPULSE_API_PORT=99999)

    with pytest.raises(ValidationError):
        AppSettings(URBANPULSE_CITY="   ")


def test_ensure_directories_creates_required_data_layout(tmp_path: Path):
    settings = AppSettings(
        URBANPULSE_DATA_RAW_DIR=Path("data/raw"),
        URBANPULSE_DATA_PROCESSED_DIR=Path("data/processed"),
        URBANPULSE_DATA_CURATED_DIR=Path("data/curated"),
        URBANPULSE_DATA_CACHE_DIR=Path("data/cache"),
        URBANPULSE_DUCKDB_PATH=Path("data/warehouses/test.duckdb"),
    )
    created = settings.ensure_directories(root=tmp_path)
    assert set(created.keys()) == {"raw", "processed", "curated", "cache", "warehouse"}
    for path in created.values():
        assert path.exists() and path.is_dir()


def test_city_registry_loads_kolkata_and_validates_bounds():
    kolkata = load_city_config("kolkata")
    assert kolkata.city_id == "kolkata"
    assert kolkata.region == "West Bengal"
    assert kolkata.timezone == "Asia/Kolkata"
    assert kolkata.storage_crs == "EPSG:4326"
    assert kolkata.metric_crs == "EPSG:32645"
    assert kolkata.admin_boundary is not None
    assert kolkata.admin_boundary.known_unit_count == 141

    all_cities = list_city_configs()
    assert any(c.city_id == "kolkata" for c in all_cities)

    with pytest.raises(ValidationError):
        CityBounds(min_lat=23.0, max_lat=22.0, min_lon=88.0, max_lon=89.0)


def test_load_unknown_city_raises_file_not_found():
    with pytest.raises(FileNotFoundError):
        load_city_config("atlantis_does_not_exist")


def test_structured_logging_includes_run_id_and_redacts_secrets():
    formatter = JsonFormatter()
    set_run_id("run-m1-test-001")
    try:
        record = logging.LogRecord(
            name="urbanpulse.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="config_loaded",
            args=(),
            exc_info=None,
        )
        record.extra_fields = {
            "city": "kolkata",
            "api_key": "super-secret-value",
            "nested": {"auth_token": "abc123", "ok": "visible"},
        }
        parsed = json.loads(formatter.format(record))
        assert parsed["module"] == "urbanpulse.test"
        assert parsed["level"] == "INFO"
        assert parsed["run_id"] == "run-m1-test-001"
        assert parsed["city"] == "kolkata"
        assert parsed["api_key"] == "***REDACTED***"
        assert parsed["nested"]["auth_token"] == "***REDACTED***"
        assert parsed["nested"]["ok"] == "visible"
    finally:
        set_run_id(None)
