"""M11.8 — Production deployment configuration, readiness, and hardening tests."""

from __future__ import annotations

from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from app.api.config import compute_readiness
from app.core.settings import AppSettings, get_settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]


def test_production_vs_development_settings_and_docs_gating() -> None:
    dev = AppSettings(URBANPULSE_ENV="development")
    assert dev.is_production is False
    assert dev.docs_enabled is True

    prod = AppSettings(
        URBANPULSE_ENV="production",
        URBANPULSE_CORS_ORIGINS=["https://urbanpulse.example.com"],
        URBANPULSE_LOG_LEVEL="INFO",
    )
    assert prod.is_production is True
    assert prod.docs_enabled is False
    assert prod.validate_runtime_config() == []

    unsafe_prod = AppSettings(
        URBANPULSE_ENV="production",
        URBANPULSE_CORS_ORIGINS=["*"],
        URBANPULSE_ENABLE_DOCS=True,
        URBANPULSE_LOG_LEVEL="DEBUG",
        URBANPULSE_LLM_PROVIDER="openai_compatible",
    )
    warnings = unsafe_prod.validate_runtime_config()
    assert len(warnings) == 4


def test_production_disables_debug_docs_and_sets_security_headers(monkeypatch) -> None:
    monkeypatch.setenv("URBANPULSE_ENV", "production")
    monkeypatch.setenv("URBANPULSE_CORS_ORIGINS", '["https://urbanpulse.example.com"]')
    get_settings.cache_clear()
    try:
        prod_app = create_app()
        client = TestClient(prod_app)
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404
        assert client.get("/openapi.json").status_code == 404

        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.headers["X-Content-Type-Options"] == "nosniff"
        assert health.headers["X-Frame-Options"] == "DENY"
        assert "X-Request-ID" in health.headers
    finally:
        get_settings.cache_clear()


def test_readiness_handles_missing_optional_models_and_strict_duckdb_mode(tmp_path: Path) -> None:
    # 1. Missing optional models & DB with require_duckdb_on_readiness=False -> 200 degraded
    cfg_degraded = AppSettings(
        URBANPULSE_ENV="production",
        URBANPULSE_CORS_ORIGINS=["https://urbanpulse.example.com"],
        URBANPULSE_DUCKDB_PATH=tmp_path / "missing.duckdb",
        URBANPULSE_MODELS_DIR=tmp_path / "no_models",
        URBANPULSE_DATA_CURATED_DIR=tmp_path / "no_curated",
        URBANPULSE_DATA_PROCESSED_DIR=tmp_path / "no_processed",
        URBANPULSE_REQUIRE_DUCKDB_ON_READINESS=False,
    )
    rep_deg, code_deg = compute_readiness(cfg_degraded)
    assert code_deg == 200
    assert rep_deg.status == "degraded"
    assert rep_deg.duckdb_ok is False
    assert all(v is False for v in rep_deg.models_available.values())
    assert rep_deg.llm_ready is True

    # 2. Same missing DB with require_duckdb_on_readiness=True -> 503 not_ready
    cfg_strict = AppSettings(
        URBANPULSE_ENV="production",
        URBANPULSE_CORS_ORIGINS=["https://urbanpulse.example.com"],
        URBANPULSE_DUCKDB_PATH=tmp_path / "missing.duckdb",
        URBANPULSE_MODELS_DIR=tmp_path / "no_models",
        URBANPULSE_REQUIRE_DUCKDB_ON_READINESS=True,
    )
    rep_fail, code_fail = compute_readiness(cfg_strict)
    assert code_fail == 503
    assert rep_fail.status == "not_ready"


def test_deployment_artifacts_exist_and_follow_security_hygiene() -> None:
    for rel in (
        "Dockerfile.backend",
        "Dockerfile.frontend",
        "deploy/nginx.conf",
        "docker-compose.prod.yml",
        ".dockerignore",
        ".env.production.example",
    ):
        assert (ROOT / rel).is_file(), f"Missing deployment file: {rel}"

    backend_df = (ROOT / "Dockerfile.backend").read_text(encoding="utf-8")
    assert "USER urbanpulse" in backend_df
    assert "HEALTHCHECK" in backend_df
    assert "URBANPULSE_ENABLE_DOCS=false" in backend_df

    compose = yaml.safe_load((ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8"))
    assert {"backend", "frontend"} <= set(compose["services"].keys())
    assert compose["services"]["backend"]["volumes"] == [
        "./data:/app/data:ro",
        "./artifacts/models:/app/artifacts/models:ro",
        "./artifacts/reports:/app/artifacts/reports:ro",
    ]
    assert compose["services"]["frontend"]["depends_on"]["backend"]["condition"] == "service_healthy"

    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    for excluded in (".env", "data/warehouses", "artifacts/models", "*.duckdb", "*.joblib"):
        assert excluded in dockerignore
