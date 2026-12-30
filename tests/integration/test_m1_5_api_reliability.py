"""Comprehensive M1.5 integration tests for API contracts, validation, NULL semantics & OpenAPI."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_openapi_schema_has_all_expected_route_groups():
    schema = app.openapi()
    paths = set(schema["paths"].keys())
    assert len(paths) >= 34

    expected = {
        "/api/v1/health",
        "/api/v1/config/cities",
        "/api/v1/config/datasets",
        "/api/v1/weather/summary",
        "/api/v1/weather/observations",
        "/api/v1/air-quality/summary",
        "/api/v1/air-quality/observations",
        "/api/v1/air-quality/stations",
        "/api/v1/air-quality/sensors",
        "/api/v1/ingestion/runs",
        "/api/v1/ingestion/quality",
        "/api/v1/geospatial/summary",
        "/api/v1/geospatial/wards",
        "/api/v1/geospatial/wards/{ward_id}",
        "/api/v1/geospatial/roads/summary",
        "/api/v1/geospatial/waterways/summary",
        "/api/v1/geospatial/elevation/summary",
        "/api/v1/geospatial/h3",
        "/api/v1/geospatial/quality",
        "/api/v1/warehouse/summary",
        "/api/v1/warehouse/datasets",
        "/api/v1/warehouse/quality",
        "/api/v1/warehouse/coverage",
        "/api/v1/warehouse/weather/aggregates",
        "/api/v1/warehouse/air-quality/aggregates",
        "/api/v1/warehouse/spatial/aggregates",
        "/api/v1/warehouse/lineage",
    }
    assert expected.issubset(paths)


def test_request_id_header_and_health_read_only():
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.headers.get("X-Request-ID", "").startswith("req_")
    body = resp.json()
    assert body["status"] == "ok"
    assert body["duckdb_ok"] is True


def test_weather_aggregates_daily_and_monthly():
    daily = client.get(
        "/api/v1/warehouse/weather/aggregates?granularity=daily&parameter=temperature_2m&start_date=2025-01-01&end_date=2025-01-05&limit=10"
    )
    assert daily.status_code == 200
    assert daily.json()["count"] == 5

    bad_range = client.get(
        "/api/v1/warehouse/weather/aggregates?granularity=daily&start_date=2025-02-01&end_date=2025-01-01"
    )
    assert bad_range.status_code == 400

    monthly = client.get("/api/v1/warehouse/weather/aggregates?granularity=monthly&limit=10")
    assert monthly.status_code == 200
    assert monthly.json()["count"] > 0


def test_h3_res8_returns_all_1365_cells_without_truncation():
    resp = client.get("/api/v1/geospatial/h3?resolution=8&limit=2000")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1365
    assert len(body["features"]) == 1365


def test_warehouse_quality_covers_all_9_registered_datasets():
    resp = client.get("/api/v1/warehouse/quality")
    assert resp.status_code == 200
    assert resp.json()["count"] == 9


def test_air_quality_honestly_unavailable_without_openaq_key():
    resp = client.get("/api/v1/air-quality/summary")
    assert resp.status_code == 200
    body = resp.json()

    obs = client.get("/api/v1/air-quality/observations?limit=5")
    assert obs.status_code == 200
    if body["available"] is False:
        assert body["record_count"] == 0
        assert obs.json()["total"] == 0
        assert obs.json()["rows"] == []
    else:
        assert body["record_count"] > 0
        assert obs.json()["total"] == body["record_count"]
        assert len(obs.json()["rows"]) > 0


def test_spatial_aggregates_res7_and_res8_preserve_null_osm():
    for res in (7, 8):
        resp = client.get(f"/api/v1/warehouse/spatial/aggregates?resolution={res}&limit=5")
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 5
        for cell in items:
            assert cell["resolution"] == res
            assert cell["road_data_available"] is False
            assert cell["waterway_data_available"] is False
            assert cell["road_length_km"] is None
            assert cell["waterway_length_km"] is None
            assert cell["elevation_data_available"] is True
            assert cell["elevation_mean_m"] is not None


def test_invalid_query_parameters_return_400_or_422():
    # Invalid date format -> 400
    assert client.get("/api/v1/weather/observations?start_date=not-a-date").status_code == 400
    # Reversed date range -> 400
    assert client.get("/api/v1/weather/observations?start_date=2025-02-01&end_date=2025-01-01").status_code == 400
    assert client.get("/api/v1/air-quality/observations?start_date=2025-02-01&end_date=2025-01-01").status_code == 400
    # Invalid H3 resolution -> 422
    assert client.get("/api/v1/geospatial/h3?resolution=10").status_code == 422
    assert client.get("/api/v1/warehouse/spatial/aggregates?resolution=6").status_code == 422
    # Invalid granularity -> 422
    assert client.get("/api/v1/warehouse/weather/aggregates?granularity=yearly").status_code == 422
    # Pagination out of bounds -> 422
    assert client.get("/api/v1/weather/observations?limit=5000").status_code == 422
    assert client.get("/api/v1/weather/observations?offset=-1").status_code == 422


def test_missing_osm_summaries_return_404():
    roads_resp = client.get("/api/v1/geospatial/roads/summary")
    assert roads_resp.status_code == 200
    assert client.get("/api/v1/geospatial/waterways/summary").status_code == 404


def test_warehouse_registry_statuses_are_honest():
    resp = client.get("/api/v1/warehouse/datasets")
    assert resp.status_code == 200
    by_id = {d["dataset_id"]: d for d in resp.json()["items"]}
    assert by_id["weather_observations"]["availability_status"] == "AVAILABLE"
    assert by_id["kolkata_wards"]["availability_status"] == "AVAILABLE"
    assert by_id["kolkata_elevation"]["availability_status"] == "AVAILABLE"
    assert by_id["kolkata_h3_res7"]["availability_status"] == "PARTIALLY_AVAILABLE"
    assert by_id["kolkata_h3_res8"]["availability_status"] == "PARTIALLY_AVAILABLE"
    assert by_id["air_quality_observations"]["availability_status"] == "PENDING_CREDENTIALS"
    assert by_id["kolkata_roads"]["availability_status"] == "UNAVAILABLE"
    assert by_id["kolkata_waterways"]["availability_status"] == "UNAVAILABLE"
