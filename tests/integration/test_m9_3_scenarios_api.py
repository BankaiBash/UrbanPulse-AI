"""Integration tests for Module 9.3 Scenario Analysis FastAPI endpoints (/api/v1/scenarios)."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from urbanpulse.simulation.models import ModelIntegrityError, ScenarioArtifactUnavailableError

client = TestClient(app)


def _assert_no_local_paths(text: str) -> None:
    lower = text.lower()
    assert "c:\\users" not in lower
    assert "c:/users" not in lower
    assert "abhikhya" not in lower


def test_scenarios_catalog_and_limitations_endpoints() -> None:
    resp = client.get("/api/v1/scenarios/catalog")
    assert resp.status_code == 200
    data = resp.json()
    _assert_no_local_paths(resp.text)
    assert [d["domain"] for d in data["domains"]] == [
        "nyc_transit",
        "kolkata_air_quality",
        "la_traffic",
    ]
    assert len(data["blocked_scenarios"]) == 8
    assert "not proven causal" in data["estimation_disclaimer"].lower()

    # Pollutant-specific bounds query
    o3_resp = client.get("/api/v1/scenarios/catalog?pollutant=o3")
    assert o3_resp.status_code == 200
    aq_entry = next(d for d in o3_resp.json()["domains"] if d["domain"] == "kolkata_air_quality")
    tgt_var = next(v for v in aq_entry["variables"] if v["name"] == "target_at_t")
    assert tgt_var["empirical_range"]["max"] == 276.0

    # Invalid pollutant query
    bad_pol = client.get("/api/v1/scenarios/catalog?pollutant=benzene")
    assert bad_pol.status_code == 400
    assert bad_pol.json()["error_code"] == "UNSUPPORTED_POLLUTANT"

    # Limitations endpoint
    lim_resp = client.get("/api/v1/scenarios/limitations")
    assert lim_resp.status_code == 200
    lim_data = lim_resp.json()
    assert len(lim_data["domains"]) == 3
    assert len(lim_data["blocked_scenarios"]) == 8
    _assert_no_local_paths(lim_resp.text)


def test_simulate_all_domains_and_baseline_parity_vs_existing_apis() -> None:
    # 1. NYC Transit parity vs /api/v1/transit/forecast
    t_resp = client.post(
        "/api/v1/transit/forecast",
        json={"station_complex_id": "611", "horizon_hours": 1},
    )
    assert t_resp.status_code == 200
    t_json = t_resp.json()

    s_nyc = client.post(
        "/api/v1/scenarios/simulate",
        json={
            "domain": "nyc_transit",
            "entity_id": "611",
            "horizon": 1,
            "origin_timestamp_utc": t_json["origin_timestamp_utc"],
            "include_xai": True,
            "perturbations": [],
        },
    )
    assert s_nyc.status_code == 200
    nyc = s_nyc.json()
    _assert_no_local_paths(s_nyc.text)
    assert nyc["baseline_prediction"] == pytest.approx(t_json["predicted_ridership"], abs=0.01)
    assert nyc["absolute_difference"] == 0.0
    assert nyc["xai_comparison"] is not None
    assert nyc["xai_comparison"]["baseline_reconstruction_error"] < 1e-4

    # 2. Kolkata AQ parity vs /api/v1/aq-forecast/forecast
    aq_resp = client.post(
        "/api/v1/aq-forecast/forecast",
        json={
            "pollutant": "pm25",
            "horizon_hours": 1,
            "station_id": "cams_grid_kolkata",
            "origin_index": 0,
        },
    )
    assert aq_resp.status_code == 200
    aq_json = aq_resp.json()

    s_aq = client.post(
        "/api/v1/scenarios/simulate",
        json={
            "domain": "kolkata_air_quality",
            "entity_id": "cams_grid_kolkata",
            "pollutant": "pm25",
            "horizon": 1,
            "origin_timestamp_utc": aq_json["origin_timestamp_utc"],
            "perturbations": [{"feature": "wind_speed_10m", "op": "delta", "value": 3.0}],
        },
    )
    assert s_aq.status_code == 200
    aq = s_aq.json()
    _assert_no_local_paths(s_aq.text)
    assert aq["baseline_prediction"] == pytest.approx(aq_json["predicted_value"], abs=1e-4)
    assert aq["data_type"] == "MODEL_PREDICTED"
    assert any(
        c["feature"] in {"wind_u", "wind_v"} and c["origin"] == "derived_recomputed"
        for c in aq["changed_features"]
    )

    # 3. LA Traffic parity vs /api/v1/traffic/forecast
    tr_resp = client.post(
        "/api/v1/traffic/forecast",
        json={
            "dataset_id": "metr_la",
            "sensor_id": "716328",
            "horizon_minutes": 30,
            "model_name": "random_forest",
        },
    )
    assert tr_resp.status_code == 200
    tr_json = tr_resp.json()

    s_tr = client.post(
        "/api/v1/scenarios/simulate",
        json={
            "domain": "la_traffic",
            "entity_id": "716328",
            "horizon": 30,
            "model_name": "random_forest",
            "origin_timestamp_utc": tr_json["origin_timestamp_utc"],
            "mode": "sustained_window",
            "perturbations": [{"feature": "speed_at_t_mph", "op": "delta", "value": -15.0}],
        },
    )
    assert s_tr.status_code == 200
    tr = s_tr.json()
    _assert_no_local_paths(s_tr.text)
    assert tr["baseline_prediction"] == pytest.approx(tr_json["predicted_speed_mph"], abs=1e-3)
    assert "Los Angeles" in tr["city_label"]
    assert len(tr["changed_features"]) >= 5


def test_compare_endpoint_consistency_and_limits() -> None:
    resp = client.post(
        "/api/v1/scenarios/compare",
        json={
            "domain": "nyc_transit",
            "entity_id": "611",
            "horizon": 6,
            "scenarios": [
                {"name": "Base", "perturbations": []},
                {
                    "name": "Rain + Wind",
                    "perturbations": [
                        {"feature": "precipitation", "op": "delta", "value": 2.0},
                        {"feature": "wind_speed_10m", "op": "delta", "value": 6.0},
                    ],
                },
                {
                    "name": "Warm Day",
                    "perturbations": [{"feature": "temperature_2m", "op": "delta", "value": 5.0}],
                },
            ],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["comparisons"]) == 3
    for item in body["comparisons"]:
        assert item["result"]["baseline_prediction"] == body["baseline_prediction"]
        assert item["result"]["provenance"]["origin_timestamp_utc"] == body["provenance"]["origin_timestamp_utc"]
        assert item["result"]["provenance"]["artifact_sha256"] == body["provenance"]["artifact_sha256"]

    # Reject > 4 scenarios (422)
    too_many = client.post(
        "/api/v1/scenarios/compare",
        json={
            "domain": "la_traffic",
            "entity_id": "716328",
            "horizon": 15,
            "scenarios": [{"name": f"V{i}", "perturbations": []} for i in range(5)],
        },
    )
    assert too_many.status_code == 422

    # Reject duplicate variant names (400)
    dup = client.post(
        "/api/v1/scenarios/compare",
        json={
            "domain": "la_traffic",
            "entity_id": "716328",
            "horizon": 15,
            "scenarios": [
                {"name": "Same", "perturbations": []},
                {"name": "Same", "perturbations": []},
            ],
        },
    )
    assert dup.status_code == 400
    assert dup.json()["error_code"] == "DUPLICATE_VARIANT_NAME"


def test_structured_errors_and_sanitized_failures() -> None:
    # Blocked domain (400)
    r_blk = client.post(
        "/api/v1/scenarios/simulate",
        json={"domain": "kolkata_flood", "entity_id": "ward_1", "horizon": 1, "perturbations": []},
    )
    assert r_blk.status_code == 400
    assert r_blk.json()["error_code"] == "DOMAIN_BLOCKED"

    # M4 rainfall blocked (400)
    r_rain = client.post(
        "/api/v1/scenarios/simulate",
        json={
            "domain": "kolkata_air_quality",
            "entity_id": "cams_grid_kolkata",
            "pollutant": "pm25",
            "horizon": 1,
            "perturbations": [{"feature": "precipitation", "op": "delta", "value": 2.0}],
        },
    )
    assert r_rain.status_code == 400
    assert r_rain.json()["error_code"] == "FEATURE_BLOCKED"

    # M4 2025-01-31 missing-weather origin (400)
    r_nw = client.post(
        "/api/v1/scenarios/simulate",
        json={
            "domain": "kolkata_air_quality",
            "entity_id": "cams_grid_kolkata",
            "pollutant": "pm25",
            "horizon": 1,
            "origin_timestamp_utc": "2025-01-31T11:30:00+00:00",
            "perturbations": [{"feature": "temperature_2m", "op": "delta", "value": 3.0}],
        },
    )
    assert r_nw.status_code == 400
    assert r_nw.json()["error_code"] == "MISSING_WEATHER_ORIGIN"

    # M3 weather blocked (400)
    r_m3w = client.post(
        "/api/v1/scenarios/simulate",
        json={
            "domain": "la_traffic",
            "entity_id": "716328",
            "horizon": 15,
            "perturbations": [{"feature": "temperature_2m", "op": "delta", "value": 4.0}],
        },
    )
    assert r_m3w.status_code == 400
    assert r_m3w.json()["error_code"] == "FEATURE_BLOCKED"

    # DST gap origin (400)
    r_dst = client.post(
        "/api/v1/scenarios/simulate",
        json={
            "domain": "nyc_transit",
            "entity_id": "611",
            "horizon": 1,
            "origin_timestamp_utc": "2026-11-01T05:00:00+00:00",
            "perturbations": [],
        },
    )
    assert r_dst.status_code == 400
    assert r_dst.json()["error_code"] == "DST_GAP_ORIGIN"

    # Unknown entity (404)
    r_404 = client.post(
        "/api/v1/scenarios/simulate",
        json={"domain": "nyc_transit", "entity_id": "missing_99999", "horizon": 1, "perturbations": []},
    )
    assert r_404.status_code == 404
    assert r_404.json()["error_code"] == "ENTITY_NOT_FOUND"

    # Extra unknown field rejected by Pydantic (422)
    r_422 = client.post(
        "/api/v1/scenarios/simulate",
        json={"domain": "nyc_transit", "entity_id": "611", "horizon": 1, "evil_key": True},
    )
    assert r_422.status_code == 422

    # Mocked ModelIntegrityError -> sanitized 500 without paths
    with patch(
        "app.services.scenarios_service.simulate_scenario",
        side_effect=ModelIntegrityError("SHA-256 mismatch at C:\\secret\\model.joblib"),
    ):
        r_500 = client.post(
            "/api/v1/scenarios/simulate",
            json={"domain": "nyc_transit", "entity_id": "611", "horizon": 1, "perturbations": []},
        )
    assert r_500.status_code == 500
    assert r_500.json()["error_code"] == "MODEL_INTEGRITY_ERROR"
    _assert_no_local_paths(r_500.text)

    # Mocked ScenarioArtifactUnavailableError -> sanitized 503 without paths
    with patch(
        "app.services.scenarios_service.simulate_scenario",
        side_effect=ScenarioArtifactUnavailableError("Missing C:\\Users\\secret\\file.parquet"),
    ):
        r_503 = client.post(
            "/api/v1/scenarios/simulate",
            json={"domain": "nyc_transit", "entity_id": "611", "horizon": 1, "perturbations": []},
        )
    assert r_503.status_code == 503
    assert r_503.json()["error_code"] == "ARTIFACT_UNAVAILABLE"
    _assert_no_local_paths(r_503.text)


def test_catalog_and_limitations_graceful_when_empirical_bounds_missing() -> None:
    with patch("urbanpulse.simulation.catalog.load_empirical_bounds_optional", return_value=None):
        cat_resp = client.get("/api/v1/scenarios/catalog")
        assert cat_resp.status_code == 200
        cat_json = cat_resp.json()
        assert cat_json["empirical_bounds_available"] is False
        assert "build_m9_empirical_bounds.py" in (cat_json["empirical_bounds_note"] or "")
        for d in cat_json["domains"]:
            for v in d["variables"]:
                assert v["empirical_range"] is None
        _assert_no_local_paths(cat_resp.text)

        lim_resp = client.get("/api/v1/scenarios/limitations")
        assert lim_resp.status_code == 200
        assert len(lim_resp.json()["blocked_scenarios"]) == 8
        _assert_no_local_paths(lim_resp.text)
