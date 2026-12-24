"""Module 3.7 — FastAPI router for Traffic Forecasting & Evaluation (/api/v1/traffic)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, HTTPException, Query

from app.schemas.traffic import (
    TrafficActualVsPredictedResponse,
    TrafficComparisonResponse,
    TrafficEvaluationResponse,
    TrafficForecastRequest,
    TrafficForecastResponse,
    TrafficModelsResponse,
    TrafficObservationsResponse,
    TrafficOverviewResponse,
    TrafficSensorsResponse,
)
from app.services import traffic_service

router = APIRouter(prefix="/api/v1/traffic", tags=["traffic"])


def _execute_traffic[T](fn: Callable[[], T]) -> T:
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
            detail="Required traffic warehouse or model artifact is currently unavailable.",
        ) from exc


@router.get(
    "/overview",
    response_model=TrafficOverviewResponse,
    summary="Traffic Benchmark Overview",
    description="Returns traffic dataset registry metadata, provenance (BENCHMARK_CITY), and availability status.",
)
def traffic_overview(
    dataset_id: str = Query(default="metr_la", min_length=1, max_length=64),
) -> TrafficOverviewResponse:
    return _execute_traffic(lambda: traffic_service.get_traffic_overview(dataset_id))


@router.get(
    "/sensors",
    response_model=TrafficSensorsResponse,
    summary="Traffic Sensor Inventory",
    description="Returns paginated highway loop-detector sensors and coordinates.",
)
def traffic_sensors(
    dataset_id: str = Query(default="metr_la", min_length=1, max_length=64),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=500),
) -> TrafficSensorsResponse:
    return _execute_traffic(
        lambda: traffic_service.get_traffic_sensors(dataset_id, offset=offset, limit=limit)
    )


@router.get(
    "/observations",
    response_model=TrafficObservationsResponse,
    summary="Historical Traffic Observations",
    description="Returns paginated historical speed observations for a validated sensor and optional date range.",
)
def traffic_observations(
    dataset_id: str = Query(default="metr_la", min_length=1, max_length=64),
    sensor_id: str = Query(..., min_length=1, max_length=64),
    start_date: str | None = Query(default=None, description="Inclusive ISO start date (YYYY-MM-DD)."),
    end_date: str | None = Query(default=None, description="Inclusive ISO end date (YYYY-MM-DD)."),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
) -> TrafficObservationsResponse:
    return _execute_traffic(
        lambda: traffic_service.get_traffic_observations(
            dataset_id,
            sensor_id=sensor_id,
            start_date=start_date,
            end_date=end_date,
            offset=offset,
            limit=limit,
        )
    )


@router.post(
    "/forecast",
    response_model=TrafficForecastResponse,
    summary="Traffic Speed Forecast (Historical Backtest)",
    description=(
        "Generates a 15-, 30-, or 60-minute traffic speed forecast from a trusted local model "
        "and archived feature record, explicitly tagged as HISTORICAL_BACKTEST."
    ),
)
def traffic_forecast(req: TrafficForecastRequest) -> TrafficForecastResponse:
    return _execute_traffic(lambda: traffic_service.run_traffic_forecast(req))


@router.get(
    "/models",
    response_model=TrafficModelsResponse,
    summary="Traffic Model Availability",
    description="Lists trained baseline and advanced traffic forecasting models with SHA-256 integrity status.",
)
def traffic_models(
    dataset_id: str = Query(default="metr_la", min_length=1, max_length=64),
) -> TrafficModelsResponse:
    return _execute_traffic(lambda: traffic_service.get_traffic_models(dataset_id))


@router.get(
    "/evaluation",
    response_model=TrafficEvaluationResponse,
    summary="Held-Out Test Evaluation Metrics",
    description="Returns complete Module 3.6 test-set evaluation metrics, regime slices, and residual statistics.",
)
def traffic_evaluation(
    dataset_id: str = Query(default="metr_la", min_length=1, max_length=64),
) -> TrafficEvaluationResponse:
    return _execute_traffic(lambda: traffic_service.get_traffic_evaluation(dataset_id))


@router.get(
    "/comparison",
    response_model=TrafficComparisonResponse,
    summary="Traffic Model Comparison",
    description="Compares all evaluated models against Persistence and Historical Average baselines on the test set.",
)
def traffic_comparison(
    dataset_id: str = Query(default="metr_la", min_length=1, max_length=64),
    horizon_minutes: int | None = Query(default=None),
) -> TrafficComparisonResponse:
    return _execute_traffic(
        lambda: traffic_service.get_traffic_comparison(dataset_id, horizon_minutes=horizon_minutes)
    )


@router.get(
    "/actual-vs-predicted",
    response_model=TrafficActualVsPredictedResponse,
    summary="Actual vs Predicted Speeds",
    description="Returns paginated actual-vs-predicted test series for a representative sensor and forecast horizon.",
)
def traffic_actual_vs_predicted(
    dataset_id: str = Query(default="metr_la", min_length=1, max_length=64),
    sensor_id: str | None = Query(default=None, min_length=1, max_length=64),
    horizon_minutes: int = Query(default=15),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
) -> TrafficActualVsPredictedResponse:
    return _execute_traffic(
        lambda: traffic_service.get_actual_vs_predicted(
            dataset_id,
            sensor_id=sensor_id,
            horizon_minutes=horizon_minutes,
            offset=offset,
            limit=limit,
        )
    )
