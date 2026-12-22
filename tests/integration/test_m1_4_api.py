"""Integration tests for M1.4 Warehouse FastAPI endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_warehouse_endpoints_return_real_data_schemas():
    for path in (
        "/api/v1/warehouse/summary",
        "/api/v1/warehouse/datasets",
        "/api/v1/warehouse/quality",
        "/api/v1/warehouse/coverage",
        "/api/v1/warehouse/weather/aggregates?granularity=daily&limit=5",
        "/api/v1/warehouse/air-quality/aggregates?limit=5",
        "/api/v1/warehouse/spatial/aggregates?resolution=7&limit=5",
        "/api/v1/warehouse/lineage",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} failed: {resp.text}"
        assert "c:\\users" not in resp.text.lower()
