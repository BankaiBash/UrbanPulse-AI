"""Module 9.3 — Thin service layer delegating to the M9.2 scenario simulation engine."""

from __future__ import annotations

from pathlib import Path

from app.schemas.scenarios import (
    DomainLimitationEntry,
    ScenarioCatalog,
    ScenarioCompareRequest,
    ScenarioCompareResult,
    ScenarioLimitationsResponse,
    ScenarioRequest,
    ScenarioResult,
)
from urbanpulse.air_quality.data_engineering import CANONICAL_POLLUTANTS
from urbanpulse.simulation import (
    compare_scenarios,
    get_scenario_catalog,
    simulate_scenario,
)
from urbanpulse.simulation.models import ScenarioValidationError


def get_catalog(
    *,
    pollutant: str = "pm25",
    root: Path | None = None,
) -> ScenarioCatalog:
    """Return the declarative scenario catalog enriched with train-only empirical ranges."""
    p = pollutant.strip().lower()
    if p not in CANONICAL_POLLUTANTS:
        raise ScenarioValidationError(
            f"Unsupported pollutant '{pollutant}'. Expected one of {list(CANONICAL_POLLUTANTS)}.",
            code="UNSUPPORTED_POLLUTANT",
            details={"supported_pollutants": list(CANONICAL_POLLUTANTS)},
        )
    return get_scenario_catalog(pollutant=p, root=root)


def run_simulation(
    request: ScenarioRequest,
    *,
    root: Path | None = None,
) -> ScenarioResult:
    """Execute a validated single-scenario sensitivity run via the M9.2 engine."""
    return simulate_scenario(request, root=root)


def run_comparison(
    request: ScenarioCompareRequest,
    *,
    root: Path | None = None,
) -> ScenarioCompareResult:
    """Execute a shared-baseline multi-scenario comparison via the M9.2 engine."""
    return compare_scenarios(request, root=root)


def get_limitations(*, root: Path | None = None) -> ScenarioLimitationsResponse:
    """Return scientific limitations, non-causality notice, and blocked scenarios."""
    catalog = get_scenario_catalog(root=root)
    return ScenarioLimitationsResponse(
        estimation_disclaimer=catalog.estimation_disclaimer,
        domains=[
            DomainLimitationEntry(
                domain=d.domain,
                display_name=d.display_name,
                city_label=d.city_label,
                data_type=d.data_type,
                support_tier=d.support_tier,
                horizon_unit=d.horizon_unit,
                supported_horizons=d.supported_horizons,
                xai_supported=d.xai_supported,
                limitations=d.limitations,
            )
            for d in catalog.domains
        ],
        blocked_scenarios=catalog.blocked_scenarios,
    )
