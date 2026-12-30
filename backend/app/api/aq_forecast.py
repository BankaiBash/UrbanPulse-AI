"""Module 4.6 — FastAPI router for Kolkata Air Quality Forecasting (/api/v1/aq-forecast)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, HTTPException, Query

from app.schemas.aq_forecast import (
    AQActualVsPredictedResponse,
    AQEvaluationResponse,
    AQExplainabilityResponse,
    AQForecastRequest,
    AQForecastResponse,
    AQGroundTruthValidationResponse,
    AQMetadataResponse,
    AQObservationsResponse,
    AQOverviewResponse,
    AQPollutantsResponse,
    AQStationsResponse,
)
from app.services import aq_forecast_service

router = APIRouter(prefix="/api/v1/aq-forecast", tags=["air-quality-forecasting"])


def _execute_aq[T](fn: Callable[[], T]) -> T:
    """Translate domain/lookup errors into clean HTTP responses without leaking internals."""
    try:
        return fn()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail="Required air-quality warehouse or persisted model artifact is currently unavailable.",
        ) from exc


@router.get("/overview", response_model=AQOverviewResponse, summary="Kolkata AQ Forecasting Overview")
def aq_overview() -> AQOverviewResponse:
    return _execute_aq(aq_forecast_service.get_overview)


@router.get("/pollutants", response_model=AQPollutantsResponse, summary="Available Pollutants & Horizons")
def aq_pollutants() -> AQPollutantsResponse:
    return _execute_aq(aq_forecast_service.get_pollutants)


@router.get("/stations", response_model=AQStationsResponse, summary="Available Stations & Spatial Areas")
def aq_stations() -> AQStationsResponse:
    return _execute_aq(aq_forecast_service.get_stations)


@router.get("/observations", response_model=AQObservationsResponse, summary="Historical AQ Observations")
def aq_observations(
    pollutant: str = Query(default="pm25", min_length=1, max_length=16),
    station_id: str = Query(default="cams_grid_kolkata", min_length=1, max_length=64),
    start_date: str | None = Query(default=None, description="Inclusive ISO start date (YYYY-MM-DD)."),
    end_date: str | None = Query(default=None, description="Inclusive ISO end date (YYYY-MM-DD)."),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
) -> AQObservationsResponse:
    return _execute_aq(
        lambda: aq_forecast_service.get_observations(
            pollutant=pollutant,
            station_id=station_id,
            start_date=start_date,
            end_date=end_date,
            offset=offset,
            limit=limit,
        )
    )


@router.post("/forecast", response_model=AQForecastResponse, summary="Generate AQ Forecast (Historical Backtest)")
def aq_forecast(request: AQForecastRequest) -> AQForecastResponse:
    return _execute_aq(lambda: aq_forecast_service.generate_forecast(request))


@router.get(
    "/actual-vs-predicted",
    response_model=AQActualVsPredictedResponse,
    summary="Held-Out Test Actual vs Predicted Series",
)
def aq_actual_vs_predicted(
    pollutant: str = Query(default="pm25", min_length=1, max_length=16),
    horizon_hours: int = Query(default=1, ge=1, le=168),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
) -> AQActualVsPredictedResponse:
    return _execute_aq(
        lambda: aq_forecast_service.get_actual_vs_predicted(
            pollutant=pollutant,
            horizon_hours=horizon_hours,
            offset=offset,
            limit=limit,
        )
    )


@router.get("/evaluation", response_model=AQEvaluationResponse, summary="Model Comparison & Test Metrics")
def aq_evaluation() -> AQEvaluationResponse:
    return _execute_aq(aq_forecast_service.get_evaluation)


@router.get("/explainability", response_model=AQExplainabilityResponse, summary="Feature Importance & Explainability")
def aq_explainability(
    pollutant: str = Query(default="pm25", min_length=1, max_length=16),
    horizon_hours: int = Query(default=1, ge=1, le=168),
) -> AQExplainabilityResponse:
    return _execute_aq(
        lambda: aq_forecast_service.get_explainability(pollutant=pollutant, horizon_hours=horizon_hours)
    )


@router.get("/metadata", response_model=AQMetadataResponse, summary="Data Provenance & Model Registry Metadata")
def aq_metadata() -> AQMetadataResponse:
    return _execute_aq(aq_forecast_service.get_metadata)


@router.get(
    "/ground-truth",
    response_model=AQGroundTruthValidationResponse,
    summary="M4.9 Multi-Station OpenAQ vs. CAMS Ground-Truth Validation",
)
def aq_ground_truth(
    station_id: str | None = Query(default=None, description="Optional evaluated OpenAQ station ID."),
    pollutant: str = Query(default="pm25", min_length=1, max_length=16),
    limit: int = Query(default=168, ge=24, le=500),
) -> AQGroundTruthValidationResponse:
    return _execute_aq(
        lambda: aq_forecast_service.get_ground_truth_validation(
            station_id=station_id,
            pollutant=pollutant,
            limit=limit,
        )
    )
