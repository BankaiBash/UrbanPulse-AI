"""Comprehensive unit and integration tests for Module 9.2 Scenario Simulation Engine."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from app.schemas.aq_forecast import AQForecastRequest
from app.schemas.traffic import TrafficForecastRequest
from app.schemas.transit import TransitForecastRequest
from app.services import aq_forecast_service, traffic_service, transit_service
from urbanpulse.common.config import get_paths
from urbanpulse.geospatial.storage import sha256_file
from urbanpulse.simulation import (
    BlockedScenarioError,
    ModelIntegrityError,
    PerturbationSpec,
    ScenarioArtifactUnavailableError,
    ScenarioCompareRequest,
    ScenarioEntityNotFoundError,
    ScenarioRequest,
    ScenarioValidationError,
    ScenarioVariantSpec,
    clear_bounds_cache,
    clear_simulation_caches,
    compare_scenarios,
    compute_safe_pct_change,
    get_domain_entry,
    get_scenario_catalog,
    load_empirical_bounds,
    load_verified_aq_estimator,
    load_verified_traffic_estimator,
    load_verified_transit_bundle,
    simulate_multi_horizon_transit,
    simulate_scenario,
)
from urbanpulse.simulation.transforms import (
    apply_kolkata_aq_perturbations,
    apply_la_traffic_perturbations,
    apply_nyc_transit_perturbations,
)
from urbanpulse.traffic.advanced_models import ADVANCED_MODEL_FEATURES
from urbanpulse.transit.modelling import ALL_MODEL_FEATURES


def _make_sample_nyc_row(**overrides: float) -> pd.DataFrame:
    base: dict[str, float] = {col: 10.0 for col in ALL_MODEL_FEATURES}
    base.update(
        {
            "ridership": 500.0,
            "transfers": 20.0,
            "ridership_lag_1h": 450.0,
            "ridership_lag_2h": 420.0,
            "ridership_lag_3h": 400.0,
            "ridership_lag_6h": 350.0,
            "ridership_lag_12h": 300.0,
            "ridership_lag_24h": 480.0,
            "ridership_lag_168h": 490.0,
            "transfers_lag_1h": 18.0,
            "transfers_lag_24h": 19.0,
            "transfers_lag_168h": 21.0,
            "ridership_roll_mean_3h": float(np.mean([450.0, 420.0, 400.0])),
            "ridership_roll_std_3h": float(np.std([450.0, 420.0, 400.0], ddof=1)),
            "ridership_roll_mean_past_anchors": float(np.mean([450.0, 420.0, 400.0, 350.0, 300.0, 480.0])),
            "ridership_roll_std_past_anchors": float(np.std([450.0, 420.0, 400.0, 350.0, 300.0, 480.0], ddof=1)),
            "hour_local": 14.0,
            "day_of_week": 2.0,
            "is_weekend": 0.0,
            "month_local": 6.0,
            "is_us_federal_holiday": 0.0,
            "temperature_2m": 20.0,
            "relative_humidity_2m": 60.0,
            "precipitation": 0.0,
            "rain": 0.0,
            "wind_speed_10m": 10.0,
            "cloud_cover": 50.0,
            "weather_code": 3.0,
            "latitude": 40.75,
            "longitude": -73.98,
            "station_train_mean_ridership": 600.0,
            "borough_code": 2.0,
            "seasonal_anchor_24h": 510.0,
            "seasonal_anchor_168h": 505.0,
        }
    )
    base.update(overrides)
    return pd.DataFrame([{col: np.float32(base[col]) for col in ALL_MODEL_FEATURES}])


def _make_sample_aq_row() -> tuple[pd.DataFrame, list[str], np.ndarray]:
    cols = [
        "target_at_t",
        "lag_1h",
        "lag_2h",
        "lag_3h",
        "lag_6h",
        "lag_12h",
        "lag_24h",
        "roll_mean_3h",
        "roll_std_3h",
        "roll_mean_6h",
        "roll_std_6h",
        "roll_mean_12h",
        "roll_std_12h",
        "roll_mean_24h",
        "roll_std_24h",
        "weather_available_at_t",
        "temperature_2m",
        "relative_humidity_2m",
        "surface_pressure",
        "cloud_cover",
        "precipitation",
        "wind_speed_10m",
        "wind_u",
        "wind_v",
    ]
    trailing = np.linspace(100.0, 124.0, 25, dtype=np.float64)
    wdir_rad = math.radians(270.0)
    wspd = 8.0
    row: dict[str, float] = {
        "target_at_t": float(trailing[-1]),
        "lag_1h": float(trailing[-2]),
        "lag_2h": float(trailing[-3]),
        "lag_3h": float(trailing[-4]),
        "lag_6h": float(trailing[-7]),
        "lag_12h": float(trailing[-13]),
        "lag_24h": float(trailing[-25]),
        "weather_available_at_t": 1.0,
        "temperature_2m": 18.0,
        "relative_humidity_2m": 80.0,
        "surface_pressure": 1014.0,
        "cloud_cover": 10.0,
        "precipitation": 0.0,
        "wind_speed_10m": wspd,
        "wind_u": float(-wspd * math.sin(wdir_rad)),
        "wind_v": float(-wspd * math.cos(wdir_rad)),
    }
    for win in (3, 6, 12, 24):
        tail = trailing[-win:]
        row[f"roll_mean_{win}h"] = float(np.mean(tail))
        row[f"roll_std_{win}h"] = float(np.std(tail, ddof=0))
    return pd.DataFrame([row], columns=cols), cols, trailing


def _make_sample_traffic_row() -> tuple[pd.DataFrame, np.ndarray]:
    trailing = np.full(25, 60.0, dtype=np.float64)
    row: dict[str, float] = {col: 0.0 for col in ADVANCED_MODEL_FEATURES}
    row.update(
        {
            "sensor_index": 5.0,
            "speed_at_t_mph": 60.0,
            "speed_lag_1": 60.0,
            "speed_lag_2": 60.0,
            "speed_lag_3": 60.0,
            "speed_lag_6": 60.0,
            "speed_lag_12": 60.0,
            "speed_lag_24": 60.0,
            "speed_roll_mean_3": 60.0,
            "speed_roll_min_3": 60.0,
            "speed_roll_max_3": 60.0,
            "speed_roll_mean_6": 60.0,
            "speed_roll_min_6": 60.0,
            "speed_roll_max_6": 60.0,
            "speed_roll_mean_12": 60.0,
            "speed_roll_min_12": 60.0,
            "speed_roll_max_12": 60.0,
            "is_congested_at_t": 0.0,
            "is_zero_speed_at_t": 0.0,
            "congestion_rate_roll_12": 0.0,
            "zero_speed_rate_roll_12": 0.0,
        }
    )
    return pd.DataFrame([row], columns=list(ADVANCED_MODEL_FEATURES)), trailing


# 1. Catalog & empirical bounds integrity
def test_catalog_and_empirical_bounds_integrity() -> None:
    bounds = load_empirical_bounds()
    assert "train" in bounds["leakage_policy"].lower()
    assert bounds["domains"]["kolkata_air_quality"]["features"]["precipitation"]["max"] == 0.0
    assert bounds["domains"]["kolkata_air_quality"]["features"]["precipitation"]["zero_pct"] == 100.0
    assert bounds["domains"]["nyc_transit"]["split_row_count"] == 2337002
    assert bounds["domains"]["la_traffic"]["split_row_count"] == 4964274

    catalog = get_scenario_catalog()
    assert [d.domain for d in catalog.domains] == [
        "nyc_transit",
        "kolkata_air_quality",
        "la_traffic",
    ]
    assert len(catalog.blocked_scenarios) == 8
    assert "not proven causal" in catalog.estimation_disclaimer.lower()


# 2. Baseline parity with existing services
@pytest.mark.parametrize("horizon", [1, 3, 6, 12, 24])
def test_nyc_transit_baseline_parity_all_horizons(horizon: int) -> None:
    svc = transit_service.generate_forecast(
        TransitForecastRequest(station_complex_id="611", horizon_hours=horizon)
    )
    res = simulate_scenario(
        ScenarioRequest(
            domain="nyc_transit",
            entity_id="611",
            horizon=horizon,
            origin_timestamp_utc=svc.origin_timestamp_utc,
            perturbations=[],
        )
    )
    assert res.baseline_prediction == pytest.approx(svc.predicted_ridership, abs=0.01)
    assert res.scenario_prediction == res.baseline_prediction
    assert res.absolute_difference == 0.0
    assert res.percentage_difference == 0.0
    assert res.changed_features == []
    assert res.provenance.artifact_sha256 == svc.artifact_sha256
    assert "New York City" in res.city_label
    assert res.estimation_type == "MODEL_BASED_SENSITIVITY_ESTIMATE"


def test_kolkata_aq_baseline_parity_with_service() -> None:
    svc = aq_forecast_service.generate_forecast(
        AQForecastRequest(pollutant="pm25", horizon_hours=1, origin_index=0)
    )
    res = simulate_scenario(
        ScenarioRequest(
            domain="kolkata_air_quality",
            entity_id="cams_grid_kolkata",
            pollutant="pm25",
            horizon=1,
            origin_timestamp_utc=svc.origin_timestamp_utc,
            perturbations=[PerturbationSpec(feature="temperature_2m", op="delta", value=0.0)],
        )
    )
    assert res.baseline_prediction == pytest.approx(svc.predicted_value, abs=1e-4)
    assert res.scenario_prediction == pytest.approx(svc.predicted_value, abs=1e-4)
    assert res.absolute_difference == 0.0
    assert res.changed_features == []
    assert res.provenance.artifact_sha256 == svc.artifact_sha256
    assert res.data_type == "MODEL_PREDICTED"


@pytest.mark.parametrize("horizon", [15, 30, 60])
def test_la_traffic_baseline_parity_with_service(horizon: int) -> None:
    svc = traffic_service.run_traffic_forecast(
        TrafficForecastRequest(
            dataset_id="metr_la",
            sensor_id="716328",
            horizon_minutes=horizon,
            model_name="random_forest",
        )
    )
    res = simulate_scenario(
        ScenarioRequest(
            domain="la_traffic",
            entity_id="716328",
            horizon=horizon,
            model_name="random_forest",
            origin_timestamp_utc=svc.origin_timestamp_utc,
            perturbations=[],
        )
    )
    assert res.baseline_prediction == pytest.approx(svc.predicted_speed_mph, abs=1e-3)
    assert res.scenario_prediction == res.baseline_prediction
    assert res.absolute_difference == 0.0
    assert res.percentage_difference == 0.0
    assert res.changed_features == []
    assert "Los Angeles" in res.city_label


# 3. Coupled feature recomputation & non-mutation
def test_nyc_precipitation_rain_phase_coupling_and_immutability() -> None:
    entry = get_domain_entry("nyc_transit")
    base_warm = _make_sample_nyc_row(temperature_2m=15.0, precipitation=0.0, rain=0.0)
    snapshot = base_warm.copy(deep=True)

    scen_warm, changed_w, tier_w, _ = apply_nyc_transit_perturbations(
        base_warm,
        [PerturbationSpec(feature="precipitation", op="delta", value=2.5)],
        mode="origin_only",
        catalog_entry=entry,
    )
    pd.testing.assert_frame_equal(base_warm, snapshot)  # no mutation
    assert float(scen_warm["rain"].iloc[0]) == pytest.approx(2.5)
    origins = {c.feature: c.origin for c in changed_w}
    assert origins["precipitation"] == "user_perturbed"
    assert origins["rain"] == "derived_recomputed"
    assert tier_w == "TAIL_DISTRIBUTION"

    # Below freezing: precipitation stays snow, coupled rain = 0.0
    base_cold = _make_sample_nyc_row(temperature_2m=-3.0, precipitation=0.0, rain=0.0)
    scen_cold, _, _, warns_c = apply_nyc_transit_perturbations(
        base_cold,
        [PerturbationSpec(feature="precipitation", op="delta", value=2.0)],
        mode="origin_only",
        catalog_entry=entry,
    )
    assert float(scen_cold["precipitation"].iloc[0]) == pytest.approx(2.0)
    assert float(scen_cold["rain"].iloc[0]) == 0.0
    assert any(w.code == "PRECIPITATION_PHASE_SNOW" for w in warns_c)

    # Reject explicit rain > precipitation
    with pytest.raises(ScenarioValidationError):
        apply_nyc_transit_perturbations(
            base_warm,
            [
                PerturbationSpec(feature="precipitation", op="set", value=1.0),
                PerturbationSpec(feature="rain", op="set", value=3.0),
            ],
            mode="origin_only",
            catalog_entry=entry,
        )


def test_nyc_sustained_demand_and_holiday_toggle() -> None:
    entry = get_domain_entry("nyc_transit")
    base = _make_sample_nyc_row()
    scen, changed, _, _ = apply_nyc_transit_perturbations(
        base,
        [
            PerturbationSpec(feature="ridership", op="pct_delta", value=20.0),
            PerturbationSpec(feature="is_us_federal_holiday", op="set", value=1.0),
        ],
        mode="sustained_window",
        catalog_entry=entry,
    )
    assert float(scen["ridership"].iloc[0]) == pytest.approx(600.0)
    assert float(scen["ridership_lag_1h"].iloc[0]) == pytest.approx(540.0)
    assert float(scen["ridership_roll_mean_3h"].iloc[0]) == pytest.approx(
        np.mean([540.0, 504.0, 480.0]), rel=1e-4
    )
    assert float(scen["is_us_federal_holiday"].iloc[0]) == 1.0
    assert any(c.origin == "derived_recomputed" and c.feature == "ridership_roll_mean_3h" for c in changed)


def test_kolkata_aq_wind_vector_and_rolling_recomputation() -> None:
    entry = get_domain_entry("kolkata_air_quality", pollutant="pm25")
    x_base, fcols, trailing = _make_sample_aq_row()
    snapshot = x_base.copy(deep=True)
    wdir_deg = 270.0

    x_scen, changed, _, _ = apply_kolkata_aq_perturbations(
        trailing,
        wdir_deg,
        x_base,
        fcols,
        perturbations=[
            PerturbationSpec(feature="wind_speed_10m", op="delta", value=4.0),
            PerturbationSpec(feature="target_at_t", op="pct_delta", value=20.0),
        ],
        mode="origin_only",
        catalog_entry=entry,
    )
    pd.testing.assert_frame_equal(x_base, snapshot)  # no mutation

    new_wspd = float(x_scen["wind_speed_10m"].iloc[0])
    u = float(x_scen["wind_u"].iloc[0])
    v = float(x_scen["wind_v"].iloc[0])
    assert math.hypot(u, v) == pytest.approx(new_wspd, abs=1e-6)
    recovered_deg = (math.degrees(math.atan2(-u, -v)) + 360.0) % 360.0
    assert recovered_deg == pytest.approx(wdir_deg, abs=1e-4)

    mod = trailing.copy()
    mod[-1] = trailing[-1] * 1.2
    assert float(x_scen["roll_mean_3h"].iloc[0]) == pytest.approx(float(np.mean(mod[-3:])), abs=1e-6)
    assert float(x_scen["roll_std_24h"].iloc[0]) == pytest.approx(float(np.std(mod[-24:], ddof=0)), abs=1e-6)
    assert any(c.feature == "wind_u" and c.origin == "derived_recomputed" for c in changed)
    assert any(c.feature == "roll_mean_24h" and c.origin == "derived_recomputed" for c in changed)


def test_la_traffic_origin_only_and_sustained_recomputation() -> None:
    entry = get_domain_entry("la_traffic")
    x_base, trailing = _make_sample_traffic_row()
    snapshot = x_base.copy(deep=True)

    # Origin-only drop from 60 -> 20 mph (enters congestion band 0 < v < 25)
    x_orig, changed_o, _, _ = apply_la_traffic_perturbations(
        trailing,
        x_base,
        perturbations=[PerturbationSpec(feature="speed_at_t_mph", op="delta", value=-40.0)],
        mode="origin_only",
        catalog_entry=entry,
    )
    pd.testing.assert_frame_equal(x_base, snapshot)
    assert float(x_orig["speed_at_t_mph"].iloc[0]) == pytest.approx(20.0)
    assert float(x_orig["speed_diff_1"].iloc[0]) == pytest.approx(-40.0)
    assert int(x_orig["is_congested_at_t"].iloc[0]) == 1
    assert float(x_orig["congestion_rate_roll_12"].iloc[0]) == pytest.approx(1.0 / 12.0, abs=1e-5)
    assert any(c.feature == "is_congested_at_t" and c.origin == "derived_recomputed" for c in changed_o)

    # Sustained window drop: all trailing 12 steps become congested
    x_sust, _, _, _ = apply_la_traffic_perturbations(
        trailing,
        x_base,
        perturbations=[PerturbationSpec(feature="speed_at_t_mph", op="delta", value=-40.0)],
        mode="sustained_window",
        catalog_entry=entry,
    )
    assert float(x_sust["speed_roll_mean_12"].iloc[0]) == pytest.approx(20.0)
    assert float(x_sust["congestion_rate_roll_12"].iloc[0]) == pytest.approx(1.0)
    assert float(x_sust["speed_diff_1"].iloc[0]) == pytest.approx(0.0)


# 4. Blocked domains, unsupported features, invalid values, and missing origins
@pytest.mark.parametrize(
    "blocked_domain",
    ["kolkata_transit", "kolkata_flood", "kolkata_accidents", "kolkata_traffic", "cross_domain"],
)
def test_blocked_domains_rejected(blocked_domain: str) -> None:
    with pytest.raises(BlockedScenarioError):
        simulate_scenario(
            ScenarioRequest(
                domain=blocked_domain,
                entity_id="any",
                horizon=1,
                perturbations=[],
            )
        )


def test_unsupported_features_horizons_and_non_finite_rejected() -> None:
    # M4 rainfall blocked
    with pytest.raises(BlockedScenarioError):
        simulate_scenario(
            ScenarioRequest(
                domain="kolkata_air_quality",
                entity_id="cams_grid_kolkata",
                pollutant="pm25",
                horizon=1,
                perturbations=[PerturbationSpec(feature="precipitation", op="delta", value=2.0)],
            )
        )
    # M4 24h blocked
    with pytest.raises(BlockedScenarioError):
        simulate_scenario(
            ScenarioRequest(
                domain="kolkata_air_quality",
                entity_id="cams_grid_kolkata",
                pollutant="pm25",
                horizon=24,
                perturbations=[],
            )
        )
    # M4 2025-01-31 missing-weather origin rejected for weather edit
    with pytest.raises(ScenarioValidationError) as exc_info:
        simulate_scenario(
            ScenarioRequest(
                domain="kolkata_air_quality",
                entity_id="cams_grid_kolkata",
                pollutant="pm25",
                horizon=1,
                origin_timestamp_utc="2025-01-31T11:30:00+00:00",
                perturbations=[PerturbationSpec(feature="temperature_2m", op="delta", value=3.0)],
            )
        )
    assert exc_info.value.code == "MISSING_WEATHER_ORIGIN"

    # M3 weather blocked
    with pytest.raises(BlockedScenarioError):
        simulate_scenario(
            ScenarioRequest(
                domain="la_traffic",
                entity_id="716328",
                horizon=15,
                perturbations=[PerturbationSpec(feature="temperature_2m", op="delta", value=5.0)],
            )
        )
    # Static identity feature blocked
    with pytest.raises(BlockedScenarioError):
        simulate_scenario(
            ScenarioRequest(
                domain="nyc_transit",
                entity_id="611",
                horizon=1,
                perturbations=[PerturbationSpec(feature="latitude", op="delta", value=0.1)],
            )
        )
    # DST gap origin rejected
    with pytest.raises(ScenarioValidationError) as dst_exc:
        simulate_scenario(
            ScenarioRequest(
                domain="nyc_transit",
                entity_id="611",
                horizon=1,
                origin_timestamp_utc="2026-11-01T05:00:00+00:00",
                perturbations=[],
            )
        )
    assert dst_exc.value.code == "DST_GAP_ORIGIN"

    # Physical bounds violation (RH > 100%)
    with pytest.raises(ScenarioValidationError) as pb_exc:
        simulate_scenario(
            ScenarioRequest(
                domain="nyc_transit",
                entity_id="611",
                horizon=1,
                perturbations=[PerturbationSpec(feature="relative_humidity_2m", op="set", value=120.0)],
            )
        )
    assert pb_exc.value.code == "PHYSICAL_BOUNDS_VIOLATION"

    # Non-finite perturbation rejected by Pydantic
    with pytest.raises(ValidationError):
        PerturbationSpec(feature="temperature_2m", op="delta", value=float("nan"))
    with pytest.raises(ValidationError):
        PerturbationSpec(feature="temperature_2m", op="delta", value=float("inf"))

    # Unknown entity
    with pytest.raises(ScenarioEntityNotFoundError):
        simulate_scenario(
            ScenarioRequest(domain="nyc_transit", entity_id="nonexistent_99999", horizon=1)
        )


# 5. OOD warnings, physical coherence, and zero-sentinel warning
def test_ood_and_coherence_warnings() -> None:
    nyc_entry = get_domain_entry("nyc_transit")
    base = _make_sample_nyc_row(precipitation=0.0, cloud_cover=5.0, relative_humidity_2m=30.0, weather_code=0.0)
    _, _, tier, warns = apply_nyc_transit_perturbations(
        base,
        [PerturbationSpec(feature="precipitation", op="set", value=25.0)],
        mode="origin_only",
        catalog_entry=nyc_entry,
    )
    assert tier == "OUT_OF_DISTRIBUTION"
    codes = {w.code for w in warns}
    assert "OUT_OF_DISTRIBUTION" in codes
    assert "PHYSICAL_COHERENCE_WARNING" in codes

    # LA zero-speed sentinel warning
    tr_entry = get_domain_entry("la_traffic")
    xb, tr = _make_sample_traffic_row()
    _, _, _, tr_warns = apply_la_traffic_perturbations(
        tr,
        xb,
        perturbations=[PerturbationSpec(feature="speed_at_t_mph", op="set", value=0.0)],
        mode="origin_only",
        catalog_entry=tr_entry,
    )
    assert any(w.code == "METR_LA_ZERO_SENTINEL" for w in tr_warns)


# 6. Safe percentage delta edge cases
def test_safe_percentage_delta_edge_cases() -> None:
    pct, note = compute_safe_pct_change(0.0, 10.0, threshold=1.0)
    assert pct is None and note is not None and "PERCENTAGE_UNDEFINED_NEAR_ZERO" in note

    pct_small, note_small = compute_safe_pct_change(0.3, 1.0, threshold=0.5)
    assert pct_small is None and note_small is not None

    pct_ok, note_ok = compute_safe_pct_change(100.0, 115.0, threshold=1.0)
    assert pct_ok == 15.0 and note_ok is None

    pct_neg, _ = compute_safe_pct_change(200.0, 150.0, threshold=1.0)
    assert pct_neg == -25.0

    with pytest.raises(ScenarioValidationError):
        compute_safe_pct_change(float("nan"), 10.0, threshold=1.0)


# 7. Model hash integrity enforcement (isolated tmp_path copies)
def test_model_hash_verification_rejects_tampered_artifacts(tmp_path: Path) -> None:
    repo = get_paths().root
    clear_simulation_caches()

    # Tampered M7 bundle
    m7_dst = tmp_path / "artifacts" / "models" / "transit"
    m7_dst.mkdir(parents=True)
    reg = json.loads((repo / "artifacts" / "models" / "transit" / "model_registry.json").read_text())
    (m7_dst / "model_registry.json").write_text(json.dumps(reg), encoding="utf-8")
    (m7_dst / "m7_4_hist_gradient_boosting_h1.joblib").write_bytes(b"corrupted_bytes")
    with pytest.raises(ModelIntegrityError):
        load_verified_transit_bundle("hist_gradient_boosting", 1, root=tmp_path)

    # Tampered M4 bundle
    m4_dst = tmp_path / "artifacts" / "models" / "air_quality" / "kolkata_air_quality_cams" / "m4_5_advanced"
    (m4_dst / "models").mkdir(parents=True)
    m4_reg = json.loads(
        (repo / "artifacts" / "models" / "air_quality" / "kolkata_air_quality_cams" / "m4_5_advanced" / "model_registry.json").read_text()
    )
    (m4_dst / "model_registry.json").write_text(json.dumps(m4_reg), encoding="utf-8")
    (m4_dst / "models" / "pm25_h1_ridge.joblib").write_bytes(b"corrupted")
    (m4_dst / "models" / "pm25_h1_ridge.joblib.sha256").write_text("deadbeef", encoding="utf-8")
    with pytest.raises(ModelIntegrityError):
        load_verified_aq_estimator("pm25", 1, "ridge", root=tmp_path)

    # Tampered M3 bundle
    m3_dst = tmp_path / "artifacts" / "models" / "traffic" / "metr_la" / "m3_5_advanced"
    m3_dst.mkdir(parents=True)
    (m3_dst / "random_forest_15m.joblib").write_bytes(b"corrupted")
    (m3_dst / "random_forest_15m.joblib.sha256").write_text("deadbeef", encoding="utf-8")
    with pytest.raises(ModelIntegrityError):
        load_verified_traffic_estimator("random_forest", 15, root=tmp_path)

    # Missing bounds artifact raises ScenarioArtifactUnavailableError
    clear_bounds_cache()
    with pytest.raises(ScenarioArtifactUnavailableError):
        load_empirical_bounds(root=tmp_path)


# 8. M8 XAI attribution reconstruction & multi-horizon runner
@pytest.mark.parametrize("horizon", [1, 24])
def test_nyc_transit_xai_comparison_reconstruction(horizon: int) -> None:
    res = simulate_scenario(
        ScenarioRequest(
            domain="nyc_transit",
            entity_id="611",
            horizon=horizon,
            include_xai=True,
            perturbations=[
                PerturbationSpec(feature="relative_humidity_2m", op="delta", value=15.0),
                PerturbationSpec(feature="wind_speed_10m", op="delta", value=8.0),
            ],
        )
    )
    assert res.xai_comparison is not None
    xai = res.xai_comparison
    assert xai.feature_count == 38
    assert xai.baseline_reconstruction_error < 1e-4
    assert xai.scenario_reconstruction_error < 1e-4
    assert len(xai.top_shifts) == 12


def test_multi_horizon_transit_helper_and_artifact_hash_invariance() -> None:
    repo = get_paths().root
    reg_path = repo / "artifacts" / "models" / "transit" / "model_registry.json"
    reg = json.loads(reg_path.read_text(encoding="utf-8"))
    results = simulate_multi_horizon_transit(
        station_complex_id="611",
        perturbations=[PerturbationSpec(feature="temperature_2m", op="delta", value=4.0)],
    )
    assert [r.horizon for r in results] == [1, 3, 6, 12, 24]
    for m in reg["models"]:
        if m["model"] in {"hist_gradient_boosting", "random_forest"}:
            fp = repo / "artifacts" / "models" / "transit" / m["artifact_path"]
            assert sha256_file(fp) == m["sha256"]


def test_baseline_features_and_shared_baseline_comparison() -> None:
    cmp_res = compare_scenarios(
        ScenarioCompareRequest(
            domain="nyc_transit",
            entity_id="611",
            horizon=6,
            include_xai=False,
            scenarios=[
                ScenarioVariantSpec(
                    name="Baseline Copy",
                    perturbations=[],
                ),
                ScenarioVariantSpec(
                    name="Moderate Rain",
                    perturbations=[PerturbationSpec(feature="precipitation", op="delta", value=2.0)],
                ),
                ScenarioVariantSpec(
                    name="Cool & Windy",
                    perturbations=[
                        PerturbationSpec(feature="temperature_2m", op="delta", value=-5.0),
                        PerturbationSpec(feature="wind_speed_10m", op="delta", value=8.0),
                    ],
                ),
            ],
        )
    )
    assert len(cmp_res.comparisons) == 3
    assert "temperature_2m" in cmp_res.baseline_features
    assert "ridership" in cmp_res.baseline_features
    assert cmp_res.comparisons[0].result.absolute_difference == 0.0
    for item in cmp_res.comparisons:
        assert item.result.baseline_prediction == cmp_res.baseline_prediction
        assert item.result.provenance.origin_timestamp_utc == cmp_res.provenance.origin_timestamp_utc
        assert item.result.provenance.artifact_sha256 == cmp_res.provenance.artifact_sha256

    with pytest.raises(ScenarioValidationError) as dup_exc:
        compare_scenarios(
            ScenarioCompareRequest(
                domain="la_traffic",
                entity_id="716328",
                horizon=15,
                scenarios=[
                    ScenarioVariantSpec(name="Shock A", perturbations=[]),
                    ScenarioVariantSpec(name="shock a", perturbations=[]),
                ],
            )
        )
    assert dup_exc.value.code == "DUPLICATE_VARIANT_NAME"


def test_reproducibility_graceful_missing_empirical_bounds(tmp_path: Path) -> None:
    import importlib.util

    from urbanpulse.simulation.validators import assess_distribution_and_coherence

    # 1. Fresh/empty root: script succeeds gracefully marking all 3 domains UNAVAILABLE
    spec = importlib.util.spec_from_file_location(
        "build_m9_empirical_bounds",
        get_paths().root / "scripts" / "build_m9_empirical_bounds.py",
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    payload = mod.build_empirical_bounds(root=tmp_path)
    for dname in ("nyc_transit", "kolkata_air_quality", "la_traffic"):
        assert payload["domains"][dname]["status"] == "UNAVAILABLE"
        assert payload["domains"][dname]["features"] == {}

    # 2. Catalog gracefully degrades when empirical_bounds.json is absent or partial
    empty_root = tmp_path / "fresh_clone"
    empty_root.mkdir()
    clear_bounds_cache()
    cat_missing = get_scenario_catalog(root=empty_root)
    assert cat_missing.empirical_bounds_available is False
    assert cat_missing.empirical_bounds_note is not None
    assert "build_m9_empirical_bounds.py" in cat_missing.empirical_bounds_note
    for d in cat_missing.domains:
        for v in d.variables:
            assert v.empirical_range is None

    # 3. Partial artifact (all UNAVAILABLE) also reports empirical_bounds_available=False
    cat_partial = get_scenario_catalog(root=tmp_path)
    assert cat_partial.empirical_bounds_available is False
    assert cat_partial.empirical_bounds_note is not None
    assert "nyc_transit" in cat_partial.empirical_bounds_note

    # 4. Validator emits EMPIRICAL_BOUNDS_UNAVAILABLE warning instead of fabricating OOD tier
    nyc_entry = next(d for d in cat_missing.domains if d.domain == "nyc_transit")
    var_map = {v.name: v for v in nyc_entry.variables}
    _, warns = assess_distribution_and_coherence(
        domain="nyc_transit",
        perturbed_values={"temperature_2m": 22.0},
        full_scenario_row={"temperature_2m": 22.0},
        var_map=var_map,
    )
    assert any(w.code == "EMPIRICAL_BOUNDS_UNAVAILABLE" for w in warns)
