"""Epistemic provenance types and metadata models."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class DataType(StrEnum):
    """Explicit epistemic classification for every dataset and output."""

    REAL_OBSERVED = "REAL_OBSERVED"
    HISTORICAL = "HISTORICAL"
    MODEL_PREDICTED = "MODEL_PREDICTED"
    SIMULATED = "SIMULATED"
    BENCHMARK_CITY = "BENCHMARK_CITY"


class ProvenanceMetadata(BaseModel):
    """Standard provenance header attached to datasets, reports, and API responses."""

    city_id: str
    dataset_id: str
    data_type: DataType
    source_name: str
    source_url: str
    license: str
    generated_at: str = Field(
        default_factory=lambda: datetime.now(UTC).isoformat()
    )
    notes: str | None = None
