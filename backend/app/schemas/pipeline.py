"""Request/response Pydantic schemas for Module 1 Data Pipeline API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class PipelineRunRequest(BaseModel):
    fetch_live: bool = Field(
        default=False,
        description="When true, fetches fresh data from the source API before processing.",
    )
    start_date: str | None = Field(
        default=None,
        description="Optional ISO start date (YYYY-MM-DD) for live API queries.",
    )
    end_date: str | None = Field(
        default=None,
        description="Optional ISO end date (YYYY-MM-DD) for live API queries.",
    )


class DatasetSummary(BaseModel):
    dataset_id: str
    display_name: str
    description: str
    city_id: str
    city_display_name: str
    source_name: str
    source_url: str
    license: str
    data_type: str
    module: str
    temporal_resolution: str
    spatial_resolution: str
    ingestion_mode: str
    api_key_env_var: str | None = None
    api_key_configured: bool = True
    default_start_date: str
    default_end_date: str
    caveats: str
    has_raw_data: bool
    has_processed_report: bool
    last_run_at_utc: str | None = None
    quality_score: float | None = None
    quality_grade: str | None = None
    raw_row_count: int | None = None
    clean_row_count: int | None = None


class PreviewResponse(BaseModel):
    dataset_id: str
    stage: str
    total_available: int
    offset: int
    limit: int
    columns: list[str]
    rows: list[dict[str, Any]]
