"""Integration tests verifying all 9 M2.7 /api/v1/eda endpoints against the real DuckDB warehouse."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.eda_service import clear_eda_cache, get_eda_cache_stats
from urbanpulse.common.config import get_paths

client = TestClient(app)

EXPECTED_EDA_PATHS = {
    "/api/v1/eda/overview",
    "/api/v1/eda/univariate",
    "/api/v1/eda/bivariate",
    "/api/v1/eda/multivariate",
    "/api/v1/eda/temporal",
    "/api/v1/eda/geospatial",
    "/api/v1/eda/anomalies",
    "/api/v1/eda/hypothesis-tests",
    "/api/v1/eda/quality-intelligence",
}


def test_openapi_schema_registers_all_9_eda_routes_without_duplicates():
    schema = app.openapi()
    paths = set(schema["paths"].keys())
    assert EXPECTED_EDA_PATHS.issubset(paths)

    # Confirm zero duplicate (method, path) registrations across entire app
    seen: set[tuple[str, str]] = set()
    for route in app.routes:
        route_path = getattr(route, "path", None)
        methods = getattr(route, "methods", None) or set()
        for m in methods:
            if m in {"HEAD", "OPTIONS"}:
                continue
            key = (m, str(route_path))
            assert key not in seen, f"Duplicate route detected: {key}"
            seen.add(key)

    # Confirm existing M1 routes remain untouched
    assert "/api/v1/health" in paths
    assert "/api/v1/warehouse/summary" in paths
    assert client.get("/api/v1/health").status_code == 200


def test_eda_overview_univariate_bivariate_multivariate_endpoints():
    clear_eda_cache()

    # 1. Overview
    r_ov = client.get("/api/v1/eda/overview", params={"weather_scope": "pilot_jan_2025"})
    assert r_ov.status_code == 200
    assert r_ov.headers.get("X-Request-ID", "").startswith("req_")
    ov = r_ov.json()
    assert ov["selected_weather_scope"] == "pilot_jan_2025"
    assert len(ov["scopes"]) == 6
    assert any(d["status"] == "PENDING_CREDENTIALS" for d in ov["unavailable_domains"])

    # 2. Univariate (pilot ERA5 + circular wind + CAMS MODEL_PREDICTED)
    r_uni = client.get("/api/v1/eda/univariate", params={"scope": "pilot_jan_2025", "variable": "wind_direction_10m"})
    assert r_uni.status_code == 200
    uni = r_uni.json()
    assert uni["provenance"]["data_type"] == "HISTORICAL"
    assert uni["circular"] is not None
    assert uni["descriptive"]["valid_count"] == 720

    r_cams_uni = client.get("/api/v1/eda/univariate", params={"scope": "cams_jan_2025", "variable": "pm2_5"})
    assert r_cams_uni.status_code == 200
    assert r_cams_uni.json()["provenance"]["data_type"] == "MODEL_PREDICTED"

    # 3. Bivariate with date filter & scatter cap
    r_biv = client.get(
        "/api/v1/eda/bivariate",
        params={
            "scope": "pilot_jan_2025",
            "x_var": "temperature_2m",
            "y_var": "relative_humidity_2m",
            "max_points": 120,
            "start_date": "2025-01-01",
            "end_date": "2025-01-10",
        },
    )
    assert r_biv.status_code == 200
    biv = r_biv.json()
    assert biv["sample_size"] == 240
    assert biv["scatter"]["displayed_pairs"] == 120
    assert biv["scatter"]["downsampled"] is True
    assert biv["pearson_r"] < 0.0

    # 4. Multivariate (correlation matrix, VIF, PCA)
    r_multi = client.get(
        "/api/v1/eda/multivariate",
        params={"scope": "cams_jan_2025", "method": "spearman", "max_scores": 80},
    )
    assert r_multi.status_code == 200
    multi = r_multi.json()
    assert multi["provenance"]["data_type"] == "MODEL_PREDICTED"
    assert multi["correlation_matrix"]["method"] == "spearman"
    assert multi["vif"]["sample_size_used"] == 744
    assert multi["pca"]["scores_displayed"] <= 80


def test_eda_temporal_geospatial_anomalies_hypothesis_and_quality_endpoints():
    # 5. Temporal (pilot suppresses seasonal; full_year_2024 enables seasonal + daily pagination)
    r_tp = client.get(
        "/api/v1/eda/temporal",
        params={"scope": "pilot_jan_2025", "variable": "temperature_2m", "max_lag": 24},
    )
    assert r_tp.status_code == 200
    tp = r_tp.json()
    assert tp["seasonal"]["supported"] is False
    assert tp["acf"]["max_lag"] == 24
    assert tp["monthly"]["rows"][0]["is_complete"] is False  # 720/744 Jan 2025 pilot

    r_t24 = client.get(
        "/api/v1/eda/temporal",
        params={
            "scope": "full_year_2024",
            "variable": "temperature_2m",
            "daily_offset": 10,
            "daily_limit": 25,
        },
    )
    assert r_t24.status_code == 200
    t24 = r_t24.json()
    assert t24["seasonal"]["supported"] is True
    assert len(t24["seasonal"]["seasons"]) == 4
    assert t24["daily_pagination"] == {"offset": 10, "limit": 25, "total": 366, "returned": 25}
    assert len(t24["daily"]["rows"]) == 25

    # 6. Geospatial (wards paginated + h3_res8 NULL OSM road_length_km suppression)
    r_geo_w = client.get(
        "/api/v1/eda/geospatial",
        params={"level": "wards", "metric": "elevation_mean_m", "offset": 5, "limit": 20, "permutations": 99},
    )
    assert r_geo_w.status_code == 200
    gw = r_geo_w.json()
    assert gw["records_pagination"] == {"offset": 5, "limit": 20, "total": 141, "returned": 20}
    assert gw["morans_i"]["computed"] is True
    assert gw["morans_i"]["morans_i"] > 0.5

    r_geo_null = client.get(
        "/api/v1/eda/geospatial",
        params={
            "level": "h3_res8",
            "metric": "road_length_km",
            "include_resolution_comparison": True,
            "permutations": 99,
        },
    )
    assert r_geo_null.status_code == 200
    gn = r_geo_null.json()
    assert gn["morans_i"]["computed"] is False
    assert gn["morans_i"]["morans_i"] is None
    assert gn["h3_summary"]["road_length_null_cells"] == 1365
    assert gn["h3_comparison"]["cell_count_ratio_r8_to_r7"] == pytest.approx(7.0, abs=0.05)

    # 7. Anomalies (consensus filter + pagination + non-error label + NULL road_length_km)
    r_anom = client.get(
        "/api/v1/eda/anomalies",
        params={
            "scope": "full_year_2024",
            "variable": "temperature_2m",
            "method": "consensus",
            "offset": 0,
            "limit": 10,
        },
    )
    assert r_anom.status_code == 200
    an = r_anom.json()
    assert an["method_filter"] == "consensus"
    assert an["pagination"]["total"] == 21
    assert an["pagination"]["returned"] == 10
    assert all(rec["is_consensus"] and rec["label"] == "Statistical Anomaly (Inspect)" for rec in an["result"]["anomalies"])

    r_anom_null = client.get(
        "/api/v1/eda/anomalies",
        params={"scope": "h3_res8", "variable": "road_length_km"},
    )
    assert r_anom_null.status_code == 200
    assert r_anom_null.json()["result"]["valid_count"] == 0
    assert r_anom_null.json()["result"]["anomalies"] == []

    # 8. Hypothesis tests
    r_hyp = client.get("/api/v1/eda/hypothesis-tests", params={"weather_scope": "pilot_jan_2025"})
    assert r_hyp.status_code == 200
    hyp = r_hyp.json()
    assert len(hyp["tests"]) == 4
    seas_card = next(t for t in hyp["tests"] if t["test_id"].startswith("seasonal_kruskal"))
    assert seas_card["supported"] is False

    # 9. Quality intelligence (NULL preservation on unavailable & partial datasets)
    r_qi = client.get("/api/v1/eda/quality-intelligence")
    assert r_qi.status_code == 200
    qi = r_qi.json()
    assert qi["total_datasets"] == 11
    by_id = {d["dataset_id"]: d for d in qi["datasets"]}
    assert by_id["air_quality_observations"]["registry_quality_score"] is None
    assert by_id["kolkata_roads"]["registry_quality_score"] is None
    assert by_id["kolkata_h3_res8"]["registry_quality_score"] is None
    assert by_id["kolkata_air_quality_cams"]["data_type"] == "MODEL_PREDICTED"


def test_eda_validation_empty_slice_cache_and_read_only_db_guarantees():
    db_path = get_paths().warehouse_db
    before_stat = (db_path.stat().st_mtime_ns, db_path.stat().st_size)

    clear_eda_cache()
    assert get_eda_cache_stats()["size"] == 0

    # Invalid scope, SQL injection attempt, unknown variable, reversed dates, date filter on spatial scope
    assert client.get("/api/v1/eda/univariate", params={"scope": "invalid_scope"}).status_code == 400
    assert client.get("/api/v1/eda/univariate", params={"scope": "weather_observations; DROP TABLE dataset_registry;--"}).status_code == 400
    assert client.get("/api/v1/eda/univariate", params={"scope": "pilot_jan_2025", "variable": "nonexistent_var"}).status_code == 400
    assert client.get(
        "/api/v1/eda/temporal",
        params={"scope": "pilot_jan_2025", "variable": "temperature_2m", "start_date": "2025-01-20", "end_date": "2025-01-05"},
    ).status_code == 400
    assert client.get(
        "/api/v1/eda/univariate",
        params={"scope": "wards", "variable": "area_km2", "start_date": "2025-01-01"},
    ).status_code == 400
    assert client.get("/api/v1/eda/geospatial", params={"level": "invalid_level"}).status_code == 422
    assert client.get("/api/v1/eda/anomalies", params={"limit": 9999}).status_code == 422

    # Invalid calls must NEVER pollute cache!
    assert get_eda_cache_stats()["size"] == 0

    # Empty date-range slice returns 200 gracefully (never 500!)
    r_empty = client.get(
        "/api/v1/eda/temporal",
        params={"scope": "pilot_jan_2025", "variable": "temperature_2m", "start_date": "2020-01-01", "end_date": "2020-01-02"},
    )
    assert r_empty.status_code == 200
    assert r_empty.json()["diurnal"]["sample_count"] == 0

    # Cache hit verification on repeat valid call
    r1 = client.get("/api/v1/eda/univariate", params={"scope": "pilot_jan_2025", "variable": "temperature_2m"})
    stats_after_1 = get_eda_cache_stats()
    r2 = client.get("/api/v1/eda/univariate", params={"scope": "pilot_jan_2025", "variable": "temperature_2m"})
    stats_after_2 = get_eda_cache_stats()
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json() == r2.json()
    assert stats_after_2["hits"] == stats_after_1["hits"] + 1
    assert stats_after_2["size"] == stats_after_1["size"]

    # Confirm DuckDB warehouse was accessed strictly read-only (zero modification)
    after_stat = (db_path.stat().st_mtime_ns, db_path.stat().st_size)
    assert after_stat == before_stat
