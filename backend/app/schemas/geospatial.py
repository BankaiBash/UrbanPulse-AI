"""Pydantic v2 response schemas for M1.3 Geospatial API endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class GeospatialSummaryResponse(BaseModel):
    city_id: str
    storage_crs: str
    metric_crs: str
    wards: dict[str, Any] | None = None
    roads: dict[str, Any] | None = None
    waterways: dict[str, Any] | None = None
    elevation: dict[str, Any] | None = None
    h3: dict[str, Any] | None = None


class GeoQualityResponse(BaseModel):
    count: int
    reports: list[dict[str, Any]]
