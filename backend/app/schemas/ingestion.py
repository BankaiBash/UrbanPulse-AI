"""Pydantic v2 response schemas for M1.2 Weather & Air Quality API endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class DomainSummaryResponse(BaseModel):
    domain: str
    city_id: str
    available: bool
    record_count: int = 0
    valid_count: int = 0
    warning_count: int = 0
    invalid_count: int = 0
    coverage_start_utc: str | None = None
    coverage_end_utc: str | None = None
    parameters: list[str] = []
    stations_count: int | None = None
    message: str | None = None


class ObservationsPageResponse(BaseModel):
    domain: str
    total: int
    offset: int
    limit: int
    rows: list[dict[str, Any]]


class ItemsResponse(BaseModel):
    count: int
    items: list[dict[str, Any]]
    message: str | None = None
