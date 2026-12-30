"""Input validation, OOD tiering, and physical coherence checks for M9.2 scenarios."""

from __future__ import annotations

import math
from typing import Any

from urbanpulse.air_quality.data_engineering import CANONICAL_POLLUTANTS
from urbanpulse.simulation.catalog import (
    BLOCKED_DOMAINS,
    STATIC_IDENTITY_FEATURES,
    WEATHER_FEATURE_NAMES,
    get_domain_entry,
)
from urbanpulse.simulation.models import (
    BlockedScenarioError,
    DomainCatalogEntry,
    EmpiricalRange,
    PerturbationSpec,
    PlausibilityTier,
    ScenarioCatalog,
    ScenarioRequest,
    ScenarioValidationError,
    ScenarioWarning,
    VariableSpec,
)


def _worst_tier(current: PlausibilityTier, candidate: PlausibilityTier) -> PlausibilityTier:
    order: dict[PlausibilityTier, int] = {
        "IN_DISTRIBUTION": 0,
        "TAIL_DISTRIBUTION": 1,
        "OUT_OF_DISTRIBUTION": 2,
    }
    return candidate if order[candidate] > order[current] else current


def validate_scenario_request(
    request: ScenarioRequest,
    catalog: ScenarioCatalog,
    *,
    root: Any = None,
) -> DomainCatalogEntry:
    """Validate domain, horizon, pollutant, model name, and perturbation allowlist."""
    domain = request.domain.strip().lower()
    if domain in BLOCKED_DOMAINS:
        info = BLOCKED_DOMAINS[domain]
        raise BlockedScenarioError(
            f"Scenario domain '{domain}' is blocked: {info['reason']}",
            code="DOMAIN_BLOCKED",
            details={"domain": domain, "title": info["title"]},
        )

    catalog_map = {d.domain: d for d in catalog.domains}
    if domain not in catalog_map:
        raise ScenarioValidationError(
            f"Unsupported scenario domain '{request.domain}'. Supported domains: {sorted(catalog_map)}.",
            code="UNSUPPORTED_DOMAIN",
            details={"domain": request.domain, "supported_domains": sorted(catalog_map)},
        )

    # For Kolkata AQ, resolve pollutant-specific empirical bounds
    pollutant_norm: str | None = None
    if domain == "kolkata_air_quality":
        if not request.pollutant:
            raise ScenarioValidationError(
                "pollutant is required for domain 'kolkata_air_quality'.",
                code="POLLUTANT_REQUIRED",
                details={"supported_pollutants": list(CANONICAL_POLLUTANTS)},
            )
        pollutant_norm = request.pollutant.strip().lower()
        if pollutant_norm not in CANONICAL_POLLUTANTS:
            raise ScenarioValidationError(
                f"Unsupported pollutant '{request.pollutant}'. Expected one of {list(CANONICAL_POLLUTANTS)}.",
                code="UNSUPPORTED_POLLUTANT",
            )
        entry = get_domain_entry(domain, pollutant=pollutant_norm, root=root)
    else:
        entry = catalog_map[domain]
        if request.pollutant is not None:
            raise ScenarioValidationError(
                f"pollutant parameter is only supported for 'kolkata_air_quality', not '{domain}'.",
                code="UNEXPECTED_POLLUTANT",
            )

    if request.horizon not in entry.supported_horizons:
        if domain == "kolkata_air_quality" and request.horizon == 24:
            raise BlockedScenarioError(
                "Horizon 24h is blocked for Kolkata Air Quality because the 31-day Jan 2025 span is < 60 days.",
                code="HORIZON_BLOCKED",
                details={"domain": domain, "horizon": request.horizon, "supported_horizons": entry.supported_horizons},
            )
        raise ScenarioValidationError(
            f"Unsupported horizon {request.horizon} {entry.horizon_unit} for domain '{domain}'. "
            f"Supported: {entry.supported_horizons}.",
            code="UNSUPPORTED_HORIZON",
            details={"domain": domain, "horizon": request.horizon, "supported_horizons": entry.supported_horizons},
        )

    if request.model_name is not None and request.model_name.strip() not in entry.supported_models:
        raise ScenarioValidationError(
            f"Unsupported model_name '{request.model_name}' for domain '{domain}'. "
            f"Supported: {entry.supported_models}.",
            code="UNSUPPORTED_MODEL",
        )

    var_map = {v.name: v for v in entry.variables}
    seen_features: set[str] = set()
    for p in request.perturbations:
        fname = p.feature
        if fname in seen_features:
            raise ScenarioValidationError(
                f"Duplicate perturbation for feature '{fname}'. Provide at most one edit per feature.",
                code="DUPLICATE_FEATURE_EDIT",
                details={"feature": fname},
            )
        seen_features.add(fname)

        if fname in STATIC_IDENTITY_FEATURES:
            raise BlockedScenarioError(
                f"Editing static identity/metadata feature '{fname}' is prohibited.",
                code="STATIC_FEATURE_BLOCKED",
                details={"domain": domain, "feature": fname},
            )
        if domain == "kolkata_air_quality" and fname in {"precipitation", "rain"}:
            raise BlockedScenarioError(
                f"Feature '{fname}' is blocked for Kolkata Air Quality: January 2025 training "
                "precipitation is 100.0% zero (min=0.00, max=0.00 mm/h).",
                code="FEATURE_BLOCKED",
                details={"domain": domain, "feature": fname},
            )
        if domain == "la_traffic" and fname in WEATHER_FEATURE_NAMES:
            raise BlockedScenarioError(
                f"Weather feature '{fname}' is blocked for LA METR-LA Traffic: trained M3 models "
                "contain zero meteorological features.",
                code="FEATURE_BLOCKED",
                details={"domain": domain, "feature": fname},
            )
        if fname not in var_map:
            raise ScenarioValidationError(
                f"Feature '{fname}' is not editable in domain '{domain}'. "
                f"Editable features: {sorted(var_map)}.",
                code="UNSUPPORTED_FEATURE",
                details={"domain": domain, "feature": fname, "editable_features": sorted(var_map)},
            )

        vspec = var_map[fname]
        if p.op not in vspec.allowed_ops:
            raise ScenarioValidationError(
                f"Operation '{p.op}' is not allowed for feature '{fname}'. Allowed: {vspec.allowed_ops}.",
                code="UNSUPPORTED_OP",
                details={"feature": fname, "op": p.op, "allowed_ops": vspec.allowed_ops},
            )
        if fname == "is_us_federal_holiday" and p.value not in (0.0, 1.0):
            raise ScenarioValidationError(
                "is_us_federal_holiday must be set to exactly 0 or 1.",
                code="INVALID_BINARY_VALUE",
                details={"feature": fname, "value": p.value},
            )

    return entry


def apply_and_validate_scalar(
    base_value: float | None,
    spec: PerturbationSpec,
    var_spec: VariableSpec,
) -> float:
    """Compute perturbed scalar value and enforce finiteness and physical constraints."""
    if not math.isfinite(spec.value):
        raise ScenarioValidationError(
            f"Perturbation value for '{spec.feature}' must be finite.",
            code="NON_FINITE_VALUE",
            details={"feature": spec.feature},
        )

    if spec.op in ("delta", "pct_delta"):
        if base_value is None or not math.isfinite(base_value):
            raise ScenarioValidationError(
                f"Cannot apply '{spec.op}' to missing baseline value for '{spec.feature}'.",
                code="MISSING_BASELINE_FEATURE",
                details={"feature": spec.feature, "op": spec.op},
            )
        if spec.op == "delta":
            new_val = float(base_value) + float(spec.value)
        else:
            new_val = float(base_value) * (1.0 + float(spec.value) / 100.0)
    else:
        new_val = float(spec.value)

    if not math.isfinite(new_val):
        raise ScenarioValidationError(
            f"Resulting value for '{spec.feature}' is non-finite.",
            code="NON_FINITE_VALUE",
            details={"feature": spec.feature},
        )

    if new_val < var_spec.physical_min or new_val > var_spec.physical_max:
        raise ScenarioValidationError(
            f"Scenario value {new_val:.4f} {var_spec.unit} for '{spec.feature}' violates physical "
            f"bounds [{var_spec.physical_min}, {var_spec.physical_max}] {var_spec.unit}.",
            code="PHYSICAL_BOUNDS_VIOLATION",
            details={
                "feature": spec.feature,
                "value": round(new_val, 4),
                "physical_min": var_spec.physical_min,
                "physical_max": var_spec.physical_max,
                "unit": var_spec.unit,
            },
        )
    return new_val


def classify_value_against_empirical(
    value: float,
    er: EmpiricalRange | None,
) -> PlausibilityTier:
    """Classify a scalar against train-only [p5, p95] and [min, max] empirical bounds."""
    if er is None:
        return "IN_DISTRIBUTION"
    if value < er.min or value > er.max:
        return "OUT_OF_DISTRIBUTION"
    if value < er.p5 or value > er.p95:
        return "TAIL_DISTRIBUTION"
    return "IN_DISTRIBUTION"


def assess_distribution_and_coherence(
    *,
    domain: str,
    perturbed_values: dict[str, float],
    full_scenario_row: dict[str, float | None],
    var_map: dict[str, VariableSpec],
    station_train_mean: float | None = None,
    aq_beats_baseline: bool | None = None,
) -> tuple[PlausibilityTier, list[ScenarioWarning]]:
    """Evaluate empirical OOD tiers and joint physical coherence warnings."""
    tier: PlausibilityTier = "IN_DISTRIBUTION"
    warnings: list[ScenarioWarning] = []

    for fname, val in perturbed_values.items():
        vspec = var_map.get(fname)
        if vspec is None or fname == "is_us_federal_holiday":
            continue
        if vspec.empirical_range is None:
            warnings.append(
                ScenarioWarning(
                    code="EMPIRICAL_BOUNDS_UNAVAILABLE",
                    severity="WARNING",
                    feature=fname,
                    message=(
                        f"Empirical training bounds are unavailable for '{fname}'. "
                        "Physical bounds were enforced, but out-of-distribution quantile "
                        "classification could not be evaluated."
                    ),
                )
            )
            continue
        er = vspec.empirical_range
        f_tier = classify_value_against_empirical(val, er)
        tier = _worst_tier(tier, f_tier)
        if f_tier == "OUT_OF_DISTRIBUTION":
            warnings.append(
                ScenarioWarning(
                    code="OUT_OF_DISTRIBUTION",
                    severity="OOD",
                    feature=fname,
                    message=(
                        f"{fname}={val:.2f} {vspec.unit} lies outside training support "
                        f"[{er.min:.2f}, {er.max:.2f}] {vspec.unit}. Tree models may flatten to "
                        "boundary leaves and linear models may extrapolate unsafely."
                    ),
                )
            )
        elif f_tier == "TAIL_DISTRIBUTION":
            warnings.append(
                ScenarioWarning(
                    code="TAIL_DISTRIBUTION",
                    severity="WARNING",
                    feature=fname,
                    message=(
                        f"{fname}={val:.2f} {vspec.unit} lies in the empirical training tail "
                        f"(outside p5-p95 [{er.p5:.2f}, {er.p95:.2f}] {vspec.unit})."
                    ),
                )
            )

    # Joint physical coherence checks per domain
    if domain == "nyc_transit":
        precip = full_scenario_row.get("precipitation")
        rain = full_scenario_row.get("rain")
        temp = full_scenario_row.get("temperature_2m")
        cloud = full_scenario_row.get("cloud_cover")
        rh = full_scenario_row.get("relative_humidity_2m")
        wcode = full_scenario_row.get("weather_code")
        rider = full_scenario_row.get("ridership")

        if precip is not None and precip > 1.0:
            if cloud is not None and cloud < 20.0:
                warnings.append(
                    ScenarioWarning(
                        code="PHYSICAL_COHERENCE_WARNING",
                        severity="WARNING",
                        feature="cloud_cover",
                        message=(
                            f"Heavy precipitation ({precip:.2f} mm/h) combined with low cloud cover "
                            f"({cloud:.1f}%) is physically unlikely."
                        ),
                    )
                )
            if rh is not None and rh < 40.0:
                warnings.append(
                    ScenarioWarning(
                        code="PHYSICAL_COHERENCE_WARNING",
                        severity="WARNING",
                        feature="relative_humidity_2m",
                        message=(
                            f"Precipitation ({precip:.2f} mm/h) combined with dry relative humidity "
                            f"({rh:.1f}%) is physically unlikely."
                        ),
                    )
                )
        if precip is not None and precip > 0.0 and wcode == 0.0:
            warnings.append(
                ScenarioWarning(
                    code="PHYSICAL_COHERENCE_WARNING",
                    severity="INFO",
                    feature="weather_code",
                    message=(
                        "Precipitation > 0 mm/h while WMO weather_code remains 0 (clear sky); "
                        "weather_code is held fixed at baseline."
                    ),
                )
            )
        if rain is not None and rain > 0.0 and temp is not None and temp <= 0.0:
            warnings.append(
                ScenarioWarning(
                    code="PHYSICAL_COHERENCE_WARNING",
                    severity="WARNING",
                    feature="rain",
                    message=(
                        f"Liquid rain ({rain:.2f} mm/h) combined with freezing temperature "
                        f"({temp:.1f}°C) is physically inconsistent."
                    ),
                )
            )
        if (
            "ridership" in perturbed_values
            and rider is not None
            and station_train_mean is not None
            and station_train_mean > 0.0
            and rider > 3.0 * station_train_mean
        ):
            tier = _worst_tier(tier, "OUT_OF_DISTRIBUTION")
            warnings.append(
                ScenarioWarning(
                    code="STATION_SCALE_OOD",
                    severity="OOD",
                    feature="ridership",
                    message=(
                        f"ridership={rider:.1f} pax/hr exceeds 3x this station's training mean "
                        f"({station_train_mean:.1f} pax/hr)."
                    ),
                )
            )

    elif domain == "la_traffic":
        spd = full_scenario_row.get("speed_at_t_mph")
        if "speed_at_t_mph" in perturbed_values and spd is not None and spd == 0.0:
            warnings.append(
                ScenarioWarning(
                    code="METR_LA_ZERO_SENTINEL",
                    severity="WARNING",
                    feature="speed_at_t_mph",
                    message=(
                        "speed_at_t_mph=0.0 mph is an ambiguous METR-LA sensor-dropout or gridlock "
                        "sentinel (7.09% of train rows); interpret results with caution."
                    ),
                )
            )

    elif domain == "kolkata_air_quality":
        if aq_beats_baseline is False:
            warnings.append(
                ScenarioWarning(
                    code="MODEL_UNDERPERFORMS_BASELINE",
                    severity="WARNING",
                    feature=None,
                    message=(
                        "The selected M4 model underperformed simple persistence/diurnal baselines "
                        "on held-out test RMSE for this (pollutant, horizon) pair."
                    ),
                )
            )

    return tier, warnings


def validate_origin_timestamp_utc(raw_ts: str) -> Any:
    """Parse an ISO-8601 origin timestamp into a UTC pandas Timestamp."""
    import pandas as pd

    try:
        ts = pd.Timestamp(raw_ts)
    except Exception as exc:
        raise ScenarioValidationError(
            f"Invalid origin_timestamp_utc '{raw_ts}'. Expected ISO-8601 UTC timestamp.",
            code="INVALID_TIMESTAMP",
        ) from exc
    if ts.tzinfo is None:
        return ts.tz_localize("UTC")
    return ts.tz_convert("UTC")
