"""Module 9.3 — FastAPI router for Urban What-if Scenario Analysis (/api/v1/scenarios)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from app.schemas.scenarios import (
    ScenarioCatalog,
    ScenarioCompareRequest,
    ScenarioCompareResult,
    ScenarioLimitationsResponse,
    ScenarioRequest,
    ScenarioResult,
)
from app.services import scenarios_service
from urbanpulse.simulation.models import (
    BlockedScenarioError,
    ModelIntegrityError,
    ScenarioArtifactUnavailableError,
    ScenarioEntityNotFoundError,
    ScenarioValidationError,
)

router = APIRouter(prefix="/api/v1/scenarios", tags=["what-if-scenarios"])


def _error_response(
    status_code: int,
    *,
    detail: str,
    error_code: str,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "detail": detail,
            "error_code": error_code,
            "details": details or {},
        },
    )


def _execute_scenarios[T](fn: Callable[[], T]) -> T | JSONResponse:
    """Map structured M9.2 engine exceptions to sanitized HTTP error responses."""
    try:
        return fn()
    except BlockedScenarioError as exc:
        return _error_response(
            400,
            detail=exc.message,
            error_code=exc.code,
            details=exc.details,
        )
    except ScenarioValidationError as exc:
        return _error_response(
            400,
            detail=exc.message,
            error_code=exc.code,
            details=exc.details,
        )
    except ScenarioEntityNotFoundError as exc:
        return _error_response(
            404,
            detail=exc.message,
            error_code=exc.code,
            details=exc.details,
        )
    except ScenarioArtifactUnavailableError as exc:
        return _error_response(
            503,
            detail="Required scenario dataset or persisted model artifact is currently unavailable.",
            error_code=exc.code,
            details={},
        )
    except ModelIntegrityError as exc:
        return _error_response(
            500,
            detail="Persisted model artifact integrity check failed; refusing to run simulation.",
            error_code=exc.code,
            details={},
        )


@router.get(
    "/catalog",
    response_model=ScenarioCatalog,
    summary="Scenario Catalog, Supported Variables, Empirical Ranges & Blocked Scenarios",
)
def scenarios_catalog(
    pollutant: str = Query(
        default="pm25",
        min_length=1,
        max_length=16,
        description="Pollutant for Kolkata AQ empirical bounds (pm25, pm10, no2, so2, co, o3).",
    ),
) -> ScenarioCatalog | JSONResponse:
    return _execute_scenarios(lambda: scenarios_service.get_catalog(pollutant=pollutant))


@router.post(
    "/simulate",
    response_model=ScenarioResult,
    summary="Run Single Baseline-vs-Scenario Model Sensitivity Estimate",
)
def scenarios_simulate(request: ScenarioRequest) -> ScenarioResult | JSONResponse:
    return _execute_scenarios(lambda: scenarios_service.run_simulation(request))


@router.post(
    "/compare",
    response_model=ScenarioCompareResult,
    summary="Compare Up to 4 Named Scenarios Against One Shared Baseline",
)
def scenarios_compare(request: ScenarioCompareRequest) -> ScenarioCompareResult | JSONResponse:
    return _execute_scenarios(lambda: scenarios_service.run_comparison(request))


@router.get(
    "/limitations",
    response_model=ScenarioLimitationsResponse,
    summary="Scenario Scientific Limitations & Non-Causality Disclosures",
)
def scenarios_limitations() -> ScenarioLimitationsResponse | JSONResponse:
    return _execute_scenarios(scenarios_service.get_limitations)
