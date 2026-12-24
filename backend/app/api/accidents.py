"""Module 6.6 — FastAPI router for Accident Intelligence (/api/v1/accidents)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, HTTPException, Query

from app.schemas.accidents import (
    AccidentCoverageResponse,
    AccidentGeoJsonCollectionResponse,
    AccidentHotspotResponse,
    AccidentMethodologyResponse,
    AccidentOverviewResponse,
    AccidentRecordsResponse,
    AccidentRelationshipsResponse,
    AccidentRoadNetworkResponse,
    AccidentTemporalResponse,
)
from app.services import accidents_service

router = APIRouter(prefix="/api/v1/accidents", tags=["accident-intelligence"])


def _execute_accidents[T](fn: Callable[[], T]) -> T:
    """Translate lookup/validation errors into clean HTTP responses without leaking paths."""
    try:
        return fn()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail="Required accident intelligence dataset or report is currently unavailable.",
        ) from exc


@router.get("/overview", response_model=AccidentOverviewResponse, summary="Accident Intelligence Overview")
def accidents_overview() -> AccidentOverviewResponse:
    return _execute_accidents(accidents_service.get_accidents_overview)


@router.get("/coverage", response_model=AccidentCoverageResponse, summary="Geographic Coverage & Readiness")
def accidents_coverage() -> AccidentCoverageResponse:
    return _execute_accidents(accidents_service.get_accidents_coverage)


@router.get("/records", response_model=AccidentRecordsResponse, summary="Historical Accident Records")
def accident_records(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> AccidentRecordsResponse:
    return _execute_accidents(lambda: accidents_service.get_accident_records(offset=offset, limit=limit))


@router.get("/wards", response_model=AccidentGeoJsonCollectionResponse, summary="Ward-Level Accident Statistics GeoJSON")
def accident_wards(
    ward_id: str | None = Query(default=None, description="Optional KMC ward ID filter."),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=150, ge=1, le=200),
) -> AccidentGeoJsonCollectionResponse:
    return _execute_accidents(
        lambda: accidents_service.get_ward_statistics(ward_id=ward_id, offset=offset, limit=limit)
    )


@router.get("/h3", response_model=AccidentGeoJsonCollectionResponse, summary="H3-Level Accident Aggregation GeoJSON")
def accident_h3(
    resolution: int = Query(default=8, description="H3 resolution (7 or 8)."),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=500, ge=1, le=1500),
) -> AccidentGeoJsonCollectionResponse:
    return _execute_accidents(
        lambda: accidents_service.get_h3_aggregation(resolution=resolution, offset=offset, limit=limit)
    )


@router.get("/hotspots", response_model=AccidentHotspotResponse, summary="Hotspot Detection & Significance Results")
def accident_hotspots() -> AccidentHotspotResponse:
    return _execute_accidents(accidents_service.get_hotspots_summary)


@router.get("/road-network", response_model=AccidentRoadNetworkResponse, summary="Road-Network Analysis")
def accident_road_network() -> AccidentRoadNetworkResponse:
    return _execute_accidents(accidents_service.get_road_network_analysis)


@router.get("/temporal", response_model=AccidentTemporalResponse, summary="Temporal Accident Patterns")
def accident_temporal() -> AccidentTemporalResponse:
    return _execute_accidents(accidents_service.get_temporal_patterns)


@router.get("/relationships", response_model=AccidentRelationshipsResponse, summary="Weather & Traffic Relationships")
def accident_relationships() -> AccidentRelationshipsResponse:
    return _execute_accidents(accidents_service.get_relationships)


@router.get("/methodology", response_model=AccidentMethodologyResponse, summary="Methodology, Provenance & Limitations")
def accident_methodology() -> AccidentMethodologyResponse:
    return _execute_accidents(accidents_service.get_methodology)
