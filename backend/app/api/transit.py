"""Module 7.5 — FastAPI router for Transit Demand Forecasting (/api/v1/transit)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, HTTPException, Query

from app.schemas.transit import (
    TransitCitiesResponse,
    TransitExplainMetadataResponse,
    TransitExplainResponse,
    TransitForecastRequest,
    TransitForecastResponse,
    TransitGlobalImportanceResponse,
    TransitKolkataInfrastructureResponse,
    TransitLimitationsResponse,
    TransitModelsResponse,
    TransitObservationsResponse,
    TransitStationsResponse,
)
from app.services import transit_service

router = APIRouter(prefix="/api/v1/transit", tags=["transit-forecasting"])


def _execute_transit[T](fn: Callable[[], T]) -> T:
    """Translate domain, registry, and artifact integrity errors into clean HTTP statuses."""
    try:
        return fn()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail="Required transit warehouse dataset or persisted model artifact is unavailable.",
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/cities", response_model=TransitCitiesResponse, summary="Available Transit Cities & Datasets")
def transit_cities() -> TransitCitiesResponse:
    return _execute_transit(transit_service.get_cities)


@router.get("/stations", response_model=TransitStationsResponse, summary="NYC MTA Primary Cohort Stations & Boroughs")
def transit_stations(
    borough: str | None = Query(default=None, max_length=64),
    search: str | None = Query(default=None, max_length=80),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=500, ge=1, le=500),
) -> TransitStationsResponse:
    return _execute_transit(
        lambda: transit_service.get_stations(
            borough=borough,
            search=search,
            offset=offset,
            limit=limit,
        )
    )


@router.get(
    "/observations",
    response_model=TransitObservationsResponse,
    summary="Station-Level Historical Hourly Ridership",
)
def transit_observations(
    station_complex_id: str = Query(..., min_length=1, max_length=32),
    start_date: str | None = Query(default=None, description="Inclusive ISO-8601 UTC start timestamp/date."),
    end_date: str | None = Query(default=None, description="Inclusive ISO-8601 UTC end timestamp/date."),
    limit: int = Query(default=168, ge=1, le=720),
) -> TransitObservationsResponse:
    return _execute_transit(
        lambda: transit_service.get_observations(
            station_complex_id=station_complex_id,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        )
    )


@router.post(
    "/forecast",
    response_model=TransitForecastResponse,
    summary="Generate Station-Level Transit Demand Forecast (1h, 3h, 6h, 12h, 24h)",
)
def transit_forecast(request: TransitForecastRequest) -> TransitForecastResponse:
    return _execute_transit(lambda: transit_service.generate_forecast(request))


@router.get("/models", response_model=TransitModelsResponse, summary="M7.4 Model Registry & Performance")
def transit_models() -> TransitModelsResponse:
    return _execute_transit(transit_service.get_models_summary)


@router.get(
    "/kolkata-infrastructure",
    response_model=TransitKolkataInfrastructureResponse,
    summary="Kolkata Static GTFS Infrastructure (No Forecasting)",
)
def transit_kolkata_infrastructure() -> TransitKolkataInfrastructureResponse:
    return _execute_transit(transit_service.get_kolkata_infrastructure)


@router.get(
    "/limitations",
    response_model=TransitLimitationsResponse,
    summary="Transit Data Coverage & Documented Limitations",
)
def transit_limitations() -> TransitLimitationsResponse:
    return _execute_transit(transit_service.get_limitations)


@router.post(
    "/explain",
    response_model=TransitExplainResponse,
    summary="Local Feature Attribution for Station-Level Transit Forecast",
)
def transit_explain(request: TransitForecastRequest) -> TransitExplainResponse:
    return _execute_transit(lambda: transit_service.explain_forecast(request))


@router.get(
    "/global-importance",
    response_model=TransitGlobalImportanceResponse,
    summary="Global Validation Permutation Importance by Horizon",
)
def transit_global_importance() -> TransitGlobalImportanceResponse:
    return _execute_transit(transit_service.get_global_importance)


@router.get(
    "/explain-metadata",
    response_model=TransitExplainMetadataResponse,
    summary="Supported XAI Methods, Horizons & Limitations",
)
def transit_explain_metadata() -> TransitExplainMetadataResponse:
    return _execute_transit(transit_service.get_explain_metadata)
