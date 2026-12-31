"""Pydantic schemas and strict input contracts for M10.5 Structured Analytical Tools."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SAFE_ENTITY_RE = re.compile(r"^[A-Za-z0-9_\-:. ]{1,64}$")


class ToolStatus(StrEnum):
    """Explicit outcome classification for every structured tool invocation."""

    OK = "OK"
    PARTIAL_DATA = "PARTIAL_DATA"
    UNAVAILABLE = "UNAVAILABLE"
    UNSUPPORTED = "UNSUPPORTED"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    TIMEOUT = "TIMEOUT"
    ERROR = "ERROR"


class ToolExecutionConfig(BaseModel):
    """Execution guardrails enforced by ToolExecutor."""

    timeout_seconds: float = Field(default=10.0, gt=0.05, le=60.0)
    max_calls_per_turn: int = Field(default=3, ge=1, le=10)
    max_rows: int = Field(default=25, ge=1, le=100)


class ToolSpec(BaseModel):
    """Discoverable read-only metadata specification for a registered tool."""

    tool_name: str
    description: str
    domain: str
    city_scope: list[str]
    provenance_badges: list[str]
    approved_views: list[str]
    units: dict[str, str] = Field(default_factory=dict)
    input_schema: dict[str, Any]
    read_only: bool = True


class ToolCallRequest(BaseModel):
    """Single validated tool invocation request."""

    tool_name: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    """Uniform structured output returned by every M10.5 analytical tool."""

    tool_name: str
    status: ToolStatus
    city_scope: list[str] = Field(default_factory=list)
    domain: str
    provenance_badges: list[str] = Field(default_factory=list)
    data_freshness: dict[str, Any] = Field(default_factory=dict)
    units: dict[str, str] = Field(default_factory=dict)
    approved_views: list[str] = Field(default_factory=list)
    model_version: str | None = None
    limitations: list[str] = Field(default_factory=list)
    ui_route: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    error_code: str | None = None
    error_message: str | None = None
    duration_ms: float = Field(default=0.0, ge=0.0)


def _validate_iso_date(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not _ISO_DATE_RE.match(cleaned):
        raise ValueError("Date must follow YYYY-MM-DD format.")
    return cleaned


def _validate_safe_entity(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not _SAFE_ENTITY_RE.match(cleaned):
        raise ValueError("Identifier contains unsupported characters.")
    return cleaned


class _StrictToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DatasetAvailabilityInput(_StrictToolInput):
    """Query availability, row counts, and UTC coverage across approved datasets."""

    city: Literal["all", "kolkata", "nyc", "la"] = "all"


class TimeSeriesSummaryInput(_StrictToolInput):
    """Parameterized descriptive statistics over an approved time-series view."""

    dataset_id: Literal[
        "kolkata_weather_hourly",
        "kolkata_air_quality_cams",
        "kolkata_openaq",
        "metr_la",
        "nyc_mta_ridership",
    ]
    metric: str = Field(min_length=1, max_length=64)
    start_date: str | None = None
    end_date: str | None = None
    entity_id: str | None = None

    @field_validator("start_date", "end_date")
    @classmethod
    def _check_dates(cls, value: str | None) -> str | None:
        return _validate_iso_date(value)

    @field_validator("entity_id")
    @classmethod
    def _check_entity(cls, value: str | None) -> str | None:
        return _validate_safe_entity(value)

    @model_validator(mode="after")
    def _check_date_order(self) -> TimeSeriesSummaryInput:
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must be <= end_date.")
        return self


class WeatherEdaInput(_StrictToolInput):
    """Kolkata ERA5 weather exploratory analysis summary."""

    scope: Literal["full_year_2024", "pilot_jan_2025"] = "full_year_2024"
    variable: str = Field(default="temperature_2m", min_length=1, max_length=64)
    start_date: str | None = None
    end_date: str | None = None

    @field_validator("start_date", "end_date")
    @classmethod
    def _check_dates(cls, value: str | None) -> str | None:
        return _validate_iso_date(value)

    @model_validator(mode="after")
    def _check_date_order(self) -> WeatherEdaInput:
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must be <= end_date.")
        return self


class AirQualityAnalyticsInput(_StrictToolInput):
    """Kolkata air-quality analytics (CAMS + OpenAQ v3 ground-truth validation)."""

    pollutant: Literal["pm25", "pm10", "no2", "so2", "co", "o3"] = "pm25"
    station_id: str | None = None
    include_ground_truth: bool = True
    include_evaluation: bool = True

    @field_validator("station_id")
    @classmethod
    def _check_station(cls, value: str | None) -> str | None:
        return _validate_safe_entity(value)


class AirQualityForecastInput(_StrictToolInput):
    """Kolkata CAMS short-horizon air-quality forecast."""

    pollutant: Literal["pm25", "pm10", "no2", "so2", "co", "o3"] = "pm25"
    horizon_hours: Literal[1, 3, 6, 12] = 1
    model_name: str | None = Field(default=None, max_length=64)
    origin_index: int | None = Field(default=None, ge=0)


class TrafficAnalyticsInput(_StrictToolInput):
    """Los Angeles METR-LA historical traffic analytics (pems_bay reported unavailable)."""

    dataset_id: Literal["metr_la", "pems_bay"] = "metr_la"
    horizon_minutes: Literal[15, 30, 60] | None = None


class TrafficForecastInput(_StrictToolInput):
    """Los Angeles METR-LA historical backtest speed forecast."""

    dataset_id: Literal["metr_la", "pems_bay"] = "metr_la"
    sensor_id: str = Field(min_length=1, max_length=32)
    horizon_minutes: Literal[15, 30, 60] = 15
    model_name: Literal[
        "random_forest",
        "hist_gradient_boosting",
        "linear_regression",
        "persistence",
        "historical_average",
    ] = "random_forest"
    origin_timestamp_utc: str | None = Field(default=None, max_length=64)

    @field_validator("sensor_id")
    @classmethod
    def _check_sensor(cls, value: str) -> str:
        checked = _validate_safe_entity(value)
        assert checked is not None
        return checked


class TransitAnalyticsInput(_StrictToolInput):
    """Transit inventory/topology for NYC MTA (benchmark) or Kolkata (static only)."""

    city: Literal["nyc", "kolkata"] = "nyc"
    borough: str | None = Field(default=None, max_length=64)
    station_search: str | None = Field(default=None, max_length=64)
    limit: int = Field(default=10, ge=1, le=25)

    @field_validator("borough", "station_search")
    @classmethod
    def _check_text(cls, value: str | None) -> str | None:
        return _validate_safe_entity(value)


class TransitDemandForecastInput(_StrictToolInput):
    """Transit demand forecast (supported for NYC MTA only; Kolkata explicitly unsupported)."""

    city: Literal["nyc", "kolkata"] = "nyc"
    station_complex_id: str = Field(min_length=1, max_length=32)
    horizon_hours: Literal[1, 3, 6, 12, 24] = 1
    include_xai: bool = False
    origin_timestamp_utc: str | None = Field(default=None, max_length=64)

    @field_validator("station_complex_id")
    @classmethod
    def _check_station(cls, value: str) -> str:
        checked = _validate_safe_entity(value)
        assert checked is not None
        return checked


class ModelEvaluationInput(_StrictToolInput):
    """Model performance and evaluation summary for a supported domain."""

    domain: Literal["traffic", "air_quality", "transit"]


class FloodSusceptibilityInput(_StrictToolInput):
    """Kolkata M5 static flood susceptibility index (is_flood_probability=False)."""

    ward_id: str | None = Field(default=None, max_length=32)
    tier: str | None = Field(default=None, max_length=32)
    include_contributions: bool = True
    limit: int = Field(default=10, ge=1, le=25)

    @field_validator("ward_id", "tier")
    @classmethod
    def _check_fields(cls, value: str | None) -> str | None:
        return _validate_safe_entity(value)


class RoadExposureInput(_StrictToolInput):
    """Kolkata M6 road-network and CASE_B structural exposure summary."""

    ward_id: str | None = Field(default=None, max_length=32)
    limit: int = Field(default=10, ge=1, le=25)

    @field_validator("ward_id")
    @classmethod
    def _check_ward(cls, value: str | None) -> str | None:
        return _validate_safe_entity(value)


class ScenarioCatalogInput(_StrictToolInput):
    """M9 supported scenario variables, empirical bounds, and blocked scenarios."""

    pollutant: Literal["pm25", "pm10", "no2", "so2", "co", "o3"] = "pm25"


class ScenarioSimulationInput(_StrictToolInput):
    """M9 bounded single-variable what-if sensitivity estimate (non-causal)."""

    domain: Literal["nyc_transit", "kolkata_air_quality", "la_traffic"]
    entity_id: str = Field(min_length=1, max_length=64)
    horizon: int = Field(ge=1, le=60)
    variable: str = Field(min_length=1, max_length=64)
    op: Literal["delta", "pct_delta", "set"] = "delta"
    value: float
    pollutant: Literal["pm25", "pm10", "no2", "so2", "co", "o3"] | None = None
    mode: Literal["origin_only", "sustained_window"] = "origin_only"
    include_xai: bool = False

    @field_validator("entity_id", "variable")
    @classmethod
    def _check_safe(cls, value: str) -> str:
        checked = _validate_safe_entity(value)
        assert checked is not None
        return checked
