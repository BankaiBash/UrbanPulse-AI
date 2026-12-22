"""Pydantic v2 response schemas for M1.4 Analytical Warehouse endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class WarehouseSummaryResponse(BaseModel):
    total_datasets: int
    availability_breakdown: dict[str, int]
    ingestion_runs_recorded: int
    datasets: list[dict[str, Any]]


class WarehouseItemsResponse(BaseModel):
    count: int
    items: list[dict[str, Any]]
