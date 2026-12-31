"""M11.9 — Production security, reliability, and observability test suite."""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import joblib
import pytest
from fastapi.testclient import TestClient

from app.core.security import SlidingWindowRateLimiter, safe_load_verified_joblib
from app.core.settings import get_settings
from app.main import create_app
from urbanpulse.common.logging_utils import JsonFormatter, redact_secret_text


def test_log_redacts_keys_and_embedded_secret_values() -> None:
    formatter = JsonFormatter()
    rec = logging.LogRecord(
        name="urbanpulse.security.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Upstream auth failed with Bearer eyJhbGciOiJIUzI1NiJ9.abcdef123456 and sk-proj-ABCDEFGHIJKLMNOPQRSTUVWXYZ1234",
        args=(),
        exc_info=None,
    )
    rec.extra_fields = {
        "api_key": "super-secret-value",
        "nested": {"token": "tok-12345", "note": "ghp_1234567890abcdefghijklmnop"},
        "safe_metric": 42,
    }
    raw = formatter.format(rec)
    parsed = json.loads(raw)
    assert "super-secret-value" not in raw
    assert "tok-12345" not in raw
    assert "eyJhbGciOiJIUzI1NiJ9" not in raw
    assert "sk-proj-ABCDEFGHIJKLMNOP" not in raw
    assert "ghp_1234567890" not in raw
    assert parsed["api_key"] == "***REDACTED***"
    assert parsed["nested"]["token"] == "***REDACTED***"
    assert parsed["nested"]["note"] == "***REDACTED***"
    assert parsed["safe_metric"] == 42
    assert redact_secret_text("AKIAIOSFODNN7EXAMPLE") == "***REDACTED***"


def test_protected_pipeline_endpoints_fail_closed_in_production_and_enforce_admin_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Production with NO admin key -> fail closed (403)
    monkeypatch.setenv("URBANPULSE_ENV", "production")
    monkeypatch.delenv("URBANPULSE_ADMIN_API_KEY", raising=False)
    get_settings.cache_clear()
    try:
        client = TestClient(create_app())
        r = client.post("/api/v1/datasets/kolkata_weather_hourly/run", json={"fetch_live": False})
        assert r.status_code == 403
        r_up = client.post(
            "/api/v1/datasets/kolkata_weather_hourly/upload",
            files={"file": ("test.csv", b"a,b\n1,2\n", "text/csv")},
        )
        assert r_up.status_code == 403
    finally:
        get_settings.cache_clear()

    # 2. Admin key configured -> missing/wrong key returns 401; valid key passes auth guard
    monkeypatch.setenv("URBANPULSE_ADMIN_API_KEY", "test-admin-secret-999")
    get_settings.cache_clear()
    try:
        client = TestClient(create_app())
        r_missing = client.post(
            "/api/v1/datasets/nonexistent_ds/run",
            json={"fetch_live": False},
        )
        assert r_missing.status_code == 401

        r_wrong = client.post(
            "/api/v1/datasets/nonexistent_ds/run",
            json={"fetch_live": False},
            headers={"X-Admin-API-Key": "wrong-key"},
        )
        assert r_wrong.status_code == 401

        # Valid key reaches route handler -> 404 for unknown dataset (NOT 401/403)
        r_ok = client.post(
            "/api/v1/datasets/nonexistent_ds/run",
            json={"fetch_live": False},
            headers={"X-Admin-API-Key": "test-admin-secret-999"},
        )
        assert r_ok.status_code == 404
    finally:
        get_settings.cache_clear()


def test_global_rate_limiting_and_payload_size_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("URBANPULSE_GLOBAL_RATE_LIMIT_PER_MINUTE", "10")
    monkeypatch.setenv("URBANPULSE_MAX_REQUEST_BODY_BYTES", "4096")
    get_settings.cache_clear()
    try:
        client = TestClient(create_app())

        # Oversized JSON payload -> 413
        big_resp = client.post(
            "/api/v1/assistant/query",
            content=b'{"query": "' + (b"x" * 5000) + b'"}',
            headers={"Content-Type": "application/json"},
        )
        assert big_resp.status_code == 413
        assert big_resp.json()["error_type"] == "PayloadTooLarge"

        # Exhaust per-client rate limit (10/min) -> 429 with Retry-After
        statuses = [client.get("/api/v1/config/cities").status_code for _ in range(12)]
        assert 429 in statuses

        # Health & readiness probes remain exempt from throttling
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/ready").status_code == 200
    finally:
        get_settings.cache_clear()

    # Direct unit test of SlidingWindowRateLimiter window recovery
    limiter = SlidingWindowRateLimiter(max_requests_per_minute=2)
    assert limiter.allow("10.0.0.1", now=100.0)[0] is True
    assert limiter.allow("10.0.0.1", now=101.0)[0] is True
    allowed, retry = limiter.allow("10.0.0.1", now=102.0)
    assert allowed is False and retry >= 1
    assert limiter.allow("10.0.0.1", now=161.0)[0] is True


def test_safe_model_loader_enforces_path_containment_and_sha256(tmp_path: Path) -> None:
    models_root = tmp_path / "models"
    models_root.mkdir()
    artifact = models_root / "demo.joblib"
    joblib.dump({"weights": [1.0, 2.0]}, artifact)
    expected_sha = hashlib.sha256(artifact.read_bytes()).hexdigest()

    # Valid path & checksum -> loads cleanly
    loaded = safe_load_verified_joblib(
        artifact, expected_sha256=expected_sha, allowed_root=models_root
    )
    assert loaded == {"weights": [1.0, 2.0]}

    # Tampered artifact -> rejected before deserialization
    artifact.write_bytes(b"tampered payload")
    with pytest.raises(ValueError, match="SHA-256 integrity mismatch"):
        safe_load_verified_joblib(artifact, expected_sha256=expected_sha, allowed_root=models_root)

    # Path traversal outside allowed_root -> rejected
    outside = tmp_path / "outside.joblib"
    joblib.dump({"x": 1}, outside)
    outside_sha = hashlib.sha256(outside.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="escapes allowed root"):
        safe_load_verified_joblib(outside, expected_sha256=outside_sha, allowed_root=models_root)
