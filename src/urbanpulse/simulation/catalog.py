"""Declarative scenario catalog defining supported variables, bounds, and blocked domains."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from urbanpulse.air_quality.data_engineering import CANONICAL_POLLUTANTS
from urbanpulse.simulation.bounds import get_feature_empirical_range, load_empirical_bounds_optional
from urbanpulse.simulation.models import (
    BlockedScenarioSpec,
    DomainCatalogEntry,
    ScenarioCatalog,
    VariableSpec,
)

ESTIMATION_DISCLAIMER = (
    "All scenario outputs are model-based sensitivity estimates computed from historical "
    "correlations, not proven causal effects or real-world counterfactual guarantees."
)

BLOCKED_DOMAINS: dict[str, dict[str, str]] = {
    "kolkata_transit": {
        "title": "Kolkata Transit Demand What-if",
        "reason": (
            "Kolkata GTFS provides static stop and ward supply topology only (733 stops, 141 wards). "
            "Zero historical passenger ridership observations exist; demand forecasting and what-if "
            "simulations are unsupported."
        ),
    },
    "kolkata_flood": {
        "title": "Kolkata Flood / Waterlogging Rainfall What-if",
        "reason": (
            "M5 is a static 4-factor Copernicus GLO-30 DSM terrain susceptibility index "
            "(RULE_BASED_INDEX, is_flood_probability=False). Rainfall columns are uniform city-centroid "
            "metadata and do not enter the index formula; no hydrological runoff model or flood labels exist."
        ),
    },
    "kolkata_accidents": {
        "title": "Kolkata Accident Hotspot / Weather-Crash What-if",
        "reason": (
            "M6 CASE_A_HOTSPOT_DETECTION is blocked (0 geocoded crash records). "
            "CASE_B_RELATIVE_ROAD_RISK is a static OSM structural road-exposure index with no "
            "weather, traffic, or crash inputs."
        ),
    },
    "kolkata_traffic": {
        "title": "Kolkata Traffic Speed What-if",
        "reason": (
            "No historical traffic speed telemetry exists for Kolkata. "
            "M3 METR-LA models represent Los Angeles County (2012) highways only."
        ),
    },
    "cross_domain": {
        "title": "Cross-Domain Coupled Urban Cascades",
        "reason": (
            "Available datasets span disjoint cities, eras, and measurement regimes "
            "(LA 2012, Kolkata Jan 2025, NYC 2025-2026). Linking shocks across domains is scientifically invalid."
        ),
    },
}

STATIC_IDENTITY_FEATURES: frozenset[str] = frozenset(
    {
        "latitude",
        "longitude",
        "borough_code",
        "station_train_mean_ridership",
        "sensor_index",
        "station_complex_id",
        "station_id",
        "sensor_id",
    }
)

WEATHER_FEATURE_NAMES: frozenset[str] = frozenset(
    {
        "temperature_2m",
        "relative_humidity_2m",
        "precipitation",
        "rain",
        "wind_speed_10m",
        "wind_direction_10m",
        "wind_u",
        "wind_v",
        "cloud_cover",
        "surface_pressure",
        "weather_code",
    }
)

POLLUTANT_PHYSICAL_CAPS: dict[str, float] = {
    "pm25": 2000.0,
    "pm10": 5000.0,
    "no2": 1000.0,
    "so2": 1000.0,
    "co": 20000.0,
    "o3": 1000.0,
}

BLOCKED_SCENARIO_SPECS: tuple[BlockedScenarioSpec, ...] = (
    BlockedScenarioSpec(
        scenario_id="kolkata_transit_demand",
        domain="kolkata_transit",
        title="Kolkata Transit Demand What-if",
        reason=BLOCKED_DOMAINS["kolkata_transit"]["reason"],
        missing_requirements=["Historical observed hourly Kolkata passenger/ridership series"],
    ),
    BlockedScenarioSpec(
        scenario_id="kolkata_flood_rainfall",
        domain="kolkata_flood",
        title="Kolkata Flood / Waterlogging Rainfall What-if",
        reason=BLOCKED_DOMAINS["kolkata_flood"]["reason"],
        missing_requirements=[
            "Observed historical flood/waterlogging labels",
            "Stormwater drainage and OSM waterway network",
            "Hydrological runoff / inundation model",
        ],
    ),
    BlockedScenarioSpec(
        scenario_id="kolkata_accident_hotspots",
        domain="kolkata_accidents",
        title="Kolkata Accident Hotspot / Weather-Crash What-if",
        reason=BLOCKED_DOMAINS["kolkata_accidents"]["reason"],
        missing_requirements=["Geocoded timestamped Kolkata road crash records"],
    ),
    BlockedScenarioSpec(
        scenario_id="la_traffic_weather",
        domain="la_traffic",
        title="Weather Scenarios on LA METR-LA Traffic",
        reason=(
            "Trained M3 METR-LA models contain zero meteorological features "
            "(33 speed, lag, rolling, calendar, and sensor features only)."
        ),
        missing_requirements=["Spatially and temporally matched Los Angeles 2012 weather series + retrained models"],
    ),
    BlockedScenarioSpec(
        scenario_id="kolkata_aq_rainfall",
        domain="kolkata_air_quality",
        title="Rainfall Scenarios on Kolkata Air Quality",
        reason=(
            "January 2025 Kolkata training precipitation is 100.0% zero (min=0.00, max=0.00 mm/h across "
            "521 train rows; 96.24% zero across all 744 rows, max=0.10 mm/h). Any non-trivial rain shock "
            "is severely out-of-distribution."
        ),
        missing_requirements=["Multi-season monsoon + dry-season Kolkata AQ and weather training coverage"],
    ),
    BlockedScenarioSpec(
        scenario_id="kolkata_aq_24h_and_null_weather",
        domain="kolkata_air_quality",
        title="Kolkata AQ 24h Horizon & 2025-01-31 Missing-Weather Scenarios",
        reason=(
            "The 24h horizon is excluded because the 31-day Jan 2025 span is < 60 days. "
            "The final 24 hours (2025-01-31 IST) have NULL weather (weather_available_at_t=0), "
            "preventing valid weather perturbations."
        ),
        missing_requirements=[">= 60 days historical AQ coverage", "Complete weather observations for 2025-01-31 IST"],
    ),
    BlockedScenarioSpec(
        scenario_id="cross_domain_cascades",
        domain="cross_domain",
        title="Cross-Domain Coupled Cascades (Rain -> Traffic -> AQ -> Transit)",
        reason=BLOCKED_DOMAINS["cross_domain"]["reason"],
        missing_requirements=["Same-city, overlapping-era multi-domain observational dataset"],
    ),
    BlockedScenarioSpec(
        scenario_id="static_identity_manipulation",
        domain="all_domains",
        title="Static Identity & Metadata Manipulation",
        reason=(
            "Perturbing latitude, longitude, borough_code, station_train_mean_ridership, or sensor_index "
            "creates physically incoherent hybrid entities and is disallowed."
        ),
        missing_requirements=["Not applicable (intentionally prohibited for scientific integrity)"],
    ),
)

NYC_TRANSIT_LIMITATIONS: tuple[str, ...] = (
    ESTIMATION_DISCLAIMER,
    "NYC MTA 386-station benchmark cohort only — predictions do NOT represent Kolkata transit demand.",
    "Weather features collectively account for < 1.0% of global validation RMSE importance across all 5 horizons; autoregressive and calendar features dominate.",
    "Tree-based models (HistGradientBoosting 1h-12h, RandomForest 24h) can produce exact 0.00 flat-leaf responses and non-monotonic sign reversals across horizons.",
    "DST_FALLBACK_UPSTREAM_COLLAPSED: 2026-11-01T05:00:00Z is preserved as an explicit gap and rejected as a scenario origin.",
)

KOLKATA_AQ_LIMITATIONS: tuple[str, ...] = (
    ESTIMATION_DISCLAIMER,
    "Active dataset is Copernicus CAMS (MODEL_PREDICTED, ~45 km grid), not ground-station telemetry; M4.9 OpenAQ validation documented systematic grid bias.",
    "January 2025 winter-only training window (521 train rows); 24h horizon is excluded.",
    "Advanced ML models underperformed simple baselines on 21 of 24 (pollutant, horizon) tasks (only o3 at 1h, 3h, and 12h beat baselines).",
    "Precipitation scenarios are blocked (100% zero in training split); weather perturbations on 2025-01-31 (NULL weather) are rejected.",
)

LA_TRAFFIC_LIMITATIONS: tuple[str, ...] = (
    ESTIMATION_DISCLAIMER,
    "METR-LA (Los Angeles County, 2012) highway benchmark only — predictions do NOT represent Kolkata traffic.",
    "Contains zero meteorological features; speed/congestion state perturbations only.",
    "In METR-LA, speed=0.0 mph is an ambiguous sensor-dropout or gridlock sentinel (7.09% of train rows).",
)


def _build_nyc_entry(bounds: dict[str, Any]) -> DomainCatalogEntry:
    def _er(col: str) -> Any:
        return get_feature_empirical_range(bounds, "nyc_transit", col)

    variables = [
        VariableSpec(
            name="temperature_2m",
            label="Temperature (2m)",
            unit="°C",
            physical_min=-40.0,
            physical_max=55.0,
            empirical_range=_er("temperature_2m"),
            coupled_outputs=["rain"],
            support_level="FEASIBLE",
            notes="If precipitation > 0 and temperature crosses 0°C, rain phase coupling is applied or warned.",
        ),
        VariableSpec(
            name="precipitation",
            label="Total Precipitation",
            unit="mm/h",
            physical_min=0.0,
            physical_max=100.0,
            empirical_range=_er("precipitation"),
            coupled_outputs=["rain"],
            support_level="FEASIBLE",
            notes="Coupled with rain: rain=precipitation when T > 2°C, rain=0 when T <= 0°C (snow regime).",
        ),
        VariableSpec(
            name="rain",
            label="Liquid Rain",
            unit="mm/h",
            physical_min=0.0,
            physical_max=100.0,
            empirical_range=_er("rain"),
            coupled_outputs=["precipitation"],
            support_level="FEASIBLE",
            notes="Physically bounded by 0 <= rain <= precipitation; raises precipitation if edited alone above baseline.",
        ),
        VariableSpec(
            name="wind_speed_10m",
            label="Wind Speed (10m)",
            unit="km/h",
            physical_min=0.0,
            physical_max=120.0,
            empirical_range=_er("wind_speed_10m"),
            support_level="FEASIBLE",
            notes="Non-negative meteorological wind speed.",
        ),
        VariableSpec(
            name="relative_humidity_2m",
            label="Relative Humidity (2m)",
            unit="%",
            physical_min=0.0,
            physical_max=100.0,
            empirical_range=_er("relative_humidity_2m"),
            support_level="FEASIBLE",
            notes="Hard physical bounds [0, 100] %.",
        ),
        VariableSpec(
            name="cloud_cover",
            label="Cloud Cover",
            unit="%",
            physical_min=0.0,
            physical_max=100.0,
            empirical_range=_er("cloud_cover"),
            support_level="FEASIBLE",
            notes="Checked jointly against precipitation for physical coherence warnings.",
        ),
        VariableSpec(
            name="ridership",
            label="Current Ridership at Origin",
            unit="pax/hr",
            physical_min=0.0,
            physical_max=100000.0,
            empirical_range=_er("ridership"),
            coupled_outputs=[
                "ridership_lag_1h",
                "ridership_lag_2h",
                "ridership_lag_3h",
                "ridership_lag_6h",
                "ridership_lag_12h",
                "ridership_lag_24h",
                "ridership_roll_mean_3h",
                "ridership_roll_std_3h",
                "ridership_roll_mean_past_anchors",
                "ridership_roll_std_past_anchors",
            ],
            support_level="FEASIBLE",
            notes="origin_only modifies t only (lags/rolling stats use < t); sustained_window scales lags 1-24h and recomputes rolling stats.",
        ),
        VariableSpec(
            name="transfers",
            label="Current Transfers at Origin",
            unit="transfers/hr",
            physical_min=0.0,
            physical_max=20000.0,
            empirical_range=_er("transfers"),
            coupled_outputs=["transfers_lag_1h", "transfers_lag_24h"],
            support_level="FEASIBLE",
            notes="origin_only modifies t only; sustained_window scales transfers_lag_1h and transfers_lag_24h.",
        ),
        VariableSpec(
            name="is_us_federal_holiday",
            label="US Federal Holiday Flag",
            unit="flag",
            physical_min=0.0,
            physical_max=1.0,
            empirical_range=_er("is_us_federal_holiday"),
            allowed_ops=["set"],
            support_level="FEASIBLE",
            notes="Binary calendar toggle (0 or 1); allowed op is 'set' only.",
        ),
    ]
    return DomainCatalogEntry(
        domain="nyc_transit",
        display_name="NYC MTA Transit Demand",
        city_label="New York City (Benchmark)",
        data_type="BENCHMARK_CITY",
        support_tier="PRIMARY",
        horizon_unit="hours",
        supported_horizons=[1, 3, 6, 12, 24],
        supported_models=["hist_gradient_boosting", "random_forest", "ridge"],
        xai_supported=True,
        variables=variables,
        limitations=list(NYC_TRANSIT_LIMITATIONS),
    )


def _build_kolkata_aq_entry(bounds: dict[str, Any], *, pollutant: str = "pm25") -> DomainCatalogEntry:
    p = pollutant.strip().lower()
    if p not in CANONICAL_POLLUTANTS:
        p = "pm25"

    def _er(col: str) -> Any:
        return get_feature_empirical_range(bounds, "kolkata_air_quality", col)

    variables = [
        VariableSpec(
            name="temperature_2m",
            label="Temperature (2m)",
            unit="°C",
            physical_min=-10.0,
            physical_max=55.0,
            empirical_range=_er("temperature_2m"),
            support_level="LIMITED",
            notes="Requires weather_available_at_t == 1 (excludes 2025-01-31 IST). Jan 2025 winter training range.",
        ),
        VariableSpec(
            name="relative_humidity_2m",
            label="Relative Humidity (2m)",
            unit="%",
            physical_min=0.0,
            physical_max=100.0,
            empirical_range=_er("relative_humidity_2m"),
            support_level="LIMITED",
            notes="Hard physical bounds [0, 100] %. Requires weather_available_at_t == 1.",
        ),
        VariableSpec(
            name="wind_speed_10m",
            label="Wind Speed (10m)",
            unit="km/h",
            physical_min=0.0,
            physical_max=120.0,
            empirical_range=_er("wind_speed_10m"),
            coupled_outputs=["wind_u", "wind_v"],
            support_level="LIMITED",
            notes="Recomputes wind_u and wind_v preserving original wind_direction_10m. Requires weather_available_at_t == 1.",
        ),
        VariableSpec(
            name="target_at_t",
            label=f"Current {p.upper()} Concentration",
            unit="µg/m³",
            physical_min=0.0,
            physical_max=POLLUTANT_PHYSICAL_CAPS[p],
            empirical_range=_er(p),
            coupled_outputs=[
                "roll_mean_3h",
                "roll_std_3h",
                "roll_mean_6h",
                "roll_std_6h",
                "roll_mean_12h",
                "roll_std_12h",
                "roll_mean_24h",
                "roll_std_24h",
                "lag_1h",
                "lag_2h",
                "lag_3h",
                "lag_6h",
                "lag_12h",
                "lag_24h",
            ],
            support_level="LIMITED",
            notes="Recomputes trailing rolling mean/std (3-24h, inclusive of t). In sustained_window mode also shifts trailing 24h lags.",
        ),
    ]
    return DomainCatalogEntry(
        domain="kolkata_air_quality",
        display_name="Kolkata Air Quality (CAMS Prototype)",
        city_label="Kolkata, West Bengal, India",
        data_type="MODEL_PREDICTED",
        support_tier="LIMITED",
        horizon_unit="hours",
        supported_horizons=[1, 3, 6, 12],
        supported_models=["ridge", "random_forest", "hist_gradient_boosting"],
        pollutants=list(CANONICAL_POLLUTANTS),
        xai_supported=False,
        variables=variables,
        limitations=list(KOLKATA_AQ_LIMITATIONS),
    )


def _build_la_traffic_entry(bounds: dict[str, Any]) -> DomainCatalogEntry:
    variables = [
        VariableSpec(
            name="speed_at_t_mph",
            label="Traffic Speed at Origin",
            unit="mph",
            physical_min=0.0,
            physical_max=75.0,
            empirical_range=get_feature_empirical_range(bounds, "la_traffic", "speed_at_t_mph"),
            coupled_outputs=[
                "speed_diff_1",
                "speed_diff_3",
                "speed_diff_6",
                "speed_diff_12",
                "speed_roll_mean_3",
                "speed_roll_std_3",
                "speed_roll_min_3",
                "speed_roll_max_3",
                "speed_roll_mean_6",
                "speed_roll_std_6",
                "speed_roll_min_6",
                "speed_roll_max_6",
                "speed_roll_mean_12",
                "speed_roll_std_12",
                "speed_roll_min_12",
                "speed_roll_max_12",
                "is_congested_at_t",
                "is_zero_speed_at_t",
                "congestion_rate_roll_12",
                "zero_speed_rate_roll_12",
            ],
            support_level="LIMITED",
            notes=(
                "Recomputes diffs, rolling stats, and congestion/zero-speed flags from strictly causal "
                "trailing sensor history. 0.0 mph is an ambiguous dropout/gridlock sentinel."
            ),
        ),
    ]
    return DomainCatalogEntry(
        domain="la_traffic",
        display_name="Los Angeles Highway Traffic (METR-LA)",
        city_label="Los Angeles County (METR-LA Benchmark)",
        data_type="BENCHMARK_CITY",
        support_tier="LIMITED",
        horizon_unit="minutes",
        supported_horizons=[15, 30, 60],
        supported_models=["random_forest", "hist_gradient_boosting", "linear_regression"],
        xai_supported=False,
        variables=variables,
        limitations=list(LA_TRAFFIC_LIMITATIONS),
    )


def get_scenario_catalog(*, pollutant: str = "pm25", root: Path | None = None) -> ScenarioCatalog:
    """Return the complete declarative scenario catalog enriched with train-only bounds."""
    raw_bounds = load_empirical_bounds_optional(root=root)
    bounds: dict[str, Any] = raw_bounds if raw_bounds is not None else {}
    unavailable_domains = [
        name
        for name in ("nyc_transit", "kolkata_air_quality", "la_traffic")
        if bounds.get("domains", {}).get(name, {}).get("status") == "UNAVAILABLE"
    ]
    if raw_bounds is None:
        bounds_available = False
        bounds_note: str | None = (
            "Empirical training bounds are unavailable "
            "(artifacts/reports/simulation/empirical_bounds.json not generated). "
            "Run 'python scripts/build_m9_empirical_bounds.py' after regenerating curated "
            "training datasets; physical bounds remain enforced."
        )
    elif unavailable_domains:
        bounds_available = False
        bounds_note = (
            f"Empirical training bounds are unavailable for domain(s): "
            f"{', '.join(unavailable_domains)}. Physical bounds remain enforced; "
            "re-run scripts/build_m9_empirical_bounds.py once those training datasets exist."
        )
    else:
        bounds_available = True
        bounds_note = None

    return ScenarioCatalog(
        generated_at_utc=datetime.now(UTC).isoformat(),
        estimation_disclaimer=ESTIMATION_DISCLAIMER,
        empirical_bounds_available=bounds_available,
        empirical_bounds_note=bounds_note,
        domains=[
            _build_nyc_entry(bounds),
            _build_kolkata_aq_entry(bounds, pollutant=pollutant),
            _build_la_traffic_entry(bounds),
        ],
        blocked_scenarios=list(BLOCKED_SCENARIO_SPECS),
    )


def get_domain_entry(
    domain: str,
    *,
    pollutant: str | None = None,
    root: Path | None = None,
) -> DomainCatalogEntry:
    """Look up a single supported domain entry from the scenario catalog."""
    catalog = get_scenario_catalog(pollutant=pollutant or "pm25", root=root)
    for entry in catalog.domains:
        if entry.domain == domain:
            return entry
    raise KeyError(f"Domain '{domain}' is not a supported scenario domain.")
