"""Normalized Pydantic v2 domain models for M1.2 Weather & Air Quality ingestion."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class QualityStatus(StrEnum):
    """Per-record validation status (flagging without silent deletion)."""

    VALID = "VALID"
    WARNING = "WARNING"
    INVALID = "INVALID"


class WeatherObservation(BaseModel):
    """Normalized long-form hourly weather observation."""

    observation_id: str
    city_id: str
    source: str
    model: str | None = None
    parameter: str
    value: float | None = None
    unit: str
    observed_at_utc: datetime
    observed_at_local: datetime
    latitude: float
    longitude: float
    ingestion_run_id: str
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    data_quality_status: QualityStatus = QualityStatus.VALID
    quality_notes: str | None = None


class AirQualityStation(BaseModel):
    """Discovered OpenAQ v3 monitoring station metadata."""

    station_id: int
    city_id: str
    source: str = "openaq_v3"
    name: str
    locality: str | None = None
    country_code: str | None = None
    provider: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    is_monitor: bool | None = None
    is_mobile: bool | None = None
    datetime_first_utc: str | None = None
    datetime_last_utc: str | None = None
    sensor_count: int = 0
    parameters: list[str] = Field(default_factory=list)
    retrieved_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    ingestion_run_id: str


class AirQualitySensor(BaseModel):
    """Discovered OpenAQ v3 sensor attached to a monitoring station."""

    sensor_id: int
    station_id: int
    station_name: str
    city_id: str
    source: str = "openaq_v3"
    parameter: str
    parameter_display_name: str | None = None
    unit: str
    datetime_first_utc: str | None = None
    datetime_last_utc: str | None = None
    retrieved_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    ingestion_run_id: str


class AirQualityObservation(BaseModel):
    """Normalized air quality measurement from a discovered station/sensor."""

    observation_id: str
    city_id: str
    source: str = "openaq_v3"
    station_id: int | None = None
    station_name: str | None = None
    sensor_id: int | None = None
    parameter: str
    value: float | None = None
    unit: str
    observed_at_utc: datetime
    observed_at_local: datetime
    latitude: float | None = None
    longitude: float | None = None
    ingestion_run_id: str
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    data_quality_status: QualityStatus = QualityStatus.VALID
    quality_notes: str | None = None


class IngestionRunRecord(BaseModel):
    """Auditable record for every independently executed ingestion operation."""

    run_id: str
    operation: str
    domain: str
    source: str
    city_id: str
    status: str  # succeeded | warning | skipped | failed
    started_at_utc: str
    finished_at_utc: str
    duration_ms: float
    records_retrieved: int = 0
    records_accepted: int = 0
    records_rejected: int = 0
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    output_files: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
