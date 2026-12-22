"""FastAPI endpoints backed by the unified M1.4 DuckDB analytical warehouse."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from app.schemas.warehouse import WarehouseItemsResponse, WarehouseSummaryResponse
from urbanpulse.warehouse import queries

router = APIRouter(prefix="/api/v1/warehouse", tags=["warehouse"])


def _validate_date_range(start_date: str | None, end_date: str | None) -> None:
    parsed_start: date | None = None
    parsed_end: date | None = None
    if start_date is not None:
        try:
            parsed_start = date.fromisoformat(start_date)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid start_date '{start_date}'. Expected ISO YYYY-MM-DD.",
            ) from exc
    if end_date is not None:
        try:
            parsed_end = date.fromisoformat(end_date)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid end_date '{end_date}'. Expected ISO YYYY-MM-DD.",
            ) from exc
    if parsed_start and parsed_end and parsed_start > parsed_end:
        raise HTTPException(
            status_code=400,
            detail=f"start_date ({start_date}) must not be after end_date ({end_date}).",
        )


def _safe_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Warehouse query unavailable: {exc}",
        ) from exc


@router.get("/summary", response_model=WarehouseSummaryResponse)
def warehouse_summary() -> WarehouseSummaryResponse:
    return WarehouseSummaryResponse(**_safe_call(queries.get_warehouse_summary))


@router.get("/datasets", response_model=WarehouseItemsResponse)
def warehouse_datasets(
    availability_status: str | None = Query(default=None),
) -> WarehouseItemsResponse:
    items = _safe_call(queries.get_dataset_registry, availability_status=availability_status)
    return WarehouseItemsResponse(count=len(items), items=items)


@router.get("/quality", response_model=WarehouseItemsResponse)
def warehouse_quality() -> WarehouseItemsResponse:
    items = _safe_call(queries.get_quality_results)
    return WarehouseItemsResponse(count=len(items), items=items)


@router.get("/coverage", response_model=WarehouseItemsResponse)
def warehouse_coverage() -> WarehouseItemsResponse:
    items = _safe_call(queries.get_coverage_matrix)
    return WarehouseItemsResponse(count=len(items), items=items)


@router.get("/weather/aggregates", response_model=WarehouseItemsResponse)
def warehouse_weather_aggregates(
    granularity: Literal["daily", "monthly"] = Query(default="daily"),
    parameter: str | None = Query(default=None),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> WarehouseItemsResponse:
    _validate_date_range(start_date, end_date)
    items = _safe_call(
        queries.get_weather_aggregates,
        granularity=granularity,
        parameter=parameter,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )
    return WarehouseItemsResponse(count=len(items), items=items)


@router.get("/air-quality/aggregates", response_model=WarehouseItemsResponse)
def warehouse_air_quality_aggregates(
    station_id: int | None = Query(default=None),
    pollutant: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> WarehouseItemsResponse:
    items = _safe_call(
        queries.get_air_quality_aggregates,
        station_id=station_id,
        pollutant=pollutant,
        limit=limit,
    )
    return WarehouseItemsResponse(count=len(items), items=items)


@router.get("/spatial/aggregates", response_model=WarehouseItemsResponse)
def warehouse_spatial_aggregates(
    resolution: int = Query(default=7, ge=7, le=8),
    limit: int = Query(default=100, ge=1, le=500),
) -> WarehouseItemsResponse:
    items = _safe_call(
        queries.get_spatial_aggregates,
        resolution=resolution,
        limit=limit,
    )
    return WarehouseItemsResponse(count=len(items), items=items)


@router.get("/lineage", response_model=WarehouseItemsResponse)
def warehouse_lineage() -> WarehouseItemsResponse:
    items = _safe_call(queries.get_lineage)
    return WarehouseItemsResponse(count=len(items), items=items)
