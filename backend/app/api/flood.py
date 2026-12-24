"""Module 5.6 — FastAPI router for Kolkata Flood Susceptibility (/api/v1/flood)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, HTTPException, Query

from app.schemas.flood import (
    FloodContributionsResponse,
    FloodDistributionResponse,
    FloodFeaturesResponse,
    FloodGeoJsonCollectionResponse,
    FloodMethodologyResponse,
    FloodOverviewResponse,
)
from app.services import flood_service

router = APIRouter(prefix="/api/v1/flood", tags=["flood-susceptibility"])


def _execute_flood[T](fn: Callable[[], T]) -> T:
    """Translate domain/lookup errors into clean HTTP responses without leaking paths."""
    try:
        return fn()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail="Required flood susceptibility dataset or report is currently unavailable.",
        ) from exc


@router.get("/overview", response_model=FloodOverviewResponse, summary="Kolkata Flood Susceptibility Overview")
def flood_overview() -> FloodOverviewResponse:
    return _execute_flood(flood_service.get_flood_overview)


@router.get("/wards", response_model=FloodGeoJsonCollectionResponse, summary="Ward-Level Flood Susceptibility GeoJSON")
def flood_wards(
    tier: str | None = Query(default=None, description="Optional tier filter (LOW, MODERATE, HIGH, VERY_HIGH)."),
    ward_id: str | None = Query(default=None, description="Optional KMC ward ID filter."),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=150, ge=1, le=200),
) -> FloodGeoJsonCollectionResponse:
    return _execute_flood(
        lambda: flood_service.get_ward_susceptibility(
            tier=tier,
            ward_id=ward_id,
            offset=offset,
            limit=limit,
        )
    )


@router.get("/h3", response_model=FloodGeoJsonCollectionResponse, summary="H3-Level Flood Susceptibility GeoJSON")
def flood_h3(
    resolution: int = Query(default=8, description="H3 resolution (7 or 8)."),
    tier: str | None = Query(default=None, description="Optional tier filter."),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=500, ge=1, le=1500),
) -> FloodGeoJsonCollectionResponse:
    return _execute_flood(
        lambda: flood_service.get_h3_susceptibility(
            resolution=resolution,
            tier=tier,
            offset=offset,
            limit=limit,
        )
    )


@router.get("/features", response_model=FloodFeaturesResponse, summary="Spatial Flood Feature Values")
def flood_features(
    level: str = Query(default="wards", description="Spatial level: wards, h3_res7, or h3_res8."),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
) -> FloodFeaturesResponse:
    return _execute_flood(
        lambda: flood_service.get_flood_features(level=level, offset=offset, limit=limit)
    )


@router.get("/distribution", response_model=FloodDistributionResponse, summary="Susceptibility Category Distribution")
def flood_distribution() -> FloodDistributionResponse:
    return _execute_flood(flood_service.get_flood_distribution)


@router.get("/contributions", response_model=FloodContributionsResponse, summary="Factor Contributions & Explainability")
def flood_contributions(
    ward_id: str | None = Query(default=None, description="Optional KMC ward ID filter."),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> FloodContributionsResponse:
    return _execute_flood(
        lambda: flood_service.get_flood_contributions(ward_id=ward_id, offset=offset, limit=limit)
    )


@router.get("/methodology", response_model=FloodMethodologyResponse, summary="Methodology, Provenance & Limitations")
def flood_methodology() -> FloodMethodologyResponse:
    return _execute_flood(flood_service.get_flood_methodology)
