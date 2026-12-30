"""Module 9.3 — Pydantic schemas for Urban What-if Scenario Analysis API (/api/v1/scenarios)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from urbanpulse.simulation.models import (
    BlockedScenarioSpec,
    HorizonUnit,
    ScenarioCatalog,
    ScenarioCompareRequest,
    ScenarioCompareResult,
    ScenarioDomain,
    ScenarioRequest,
    ScenarioResult,
)


class DomainLimitationEntry(BaseModel):
    """Domain-level scientific limitation and provenance scope entry."""

    domain: ScenarioDomain
    display_name: str
    city_label: str
    data_type: str
    support_tier: str
    horizon_unit: HorizonUnit
    supported_horizons: list[int]
    xai_supported: bool
    limitations: list[str]


class ScenarioLimitationsResponse(BaseModel):
    """Machine-readable scientific limitations and blocked-scenario transparency report."""

    estimation_disclaimer: str
    domains: list[DomainLimitationEntry]
    blocked_scenarios: list[BlockedScenarioSpec] = Field(default_factory=list)


__all__ = [
    "DomainLimitationEntry",
    "ScenarioCatalog",
    "ScenarioCompareRequest",
    "ScenarioCompareResult",
    "ScenarioLimitationsResponse",
    "ScenarioRequest",
    "ScenarioResult",
]
