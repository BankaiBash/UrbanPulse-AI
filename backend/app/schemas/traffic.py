"""Pydantic v2 schemas for Module 3.7 Traffic Forecasting REST API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class TrafficPaginationMeta(BaseModel):
    """Standard pagination metadata for bounded traffic responses."""

    total: int
    offset: int
    limit: int
    returned: int


class TrafficOverviewResponse(BaseModel):
    """Traffic benchmark dataset overview and availability status."""

    dataset_id: str
    display_name: str
    city_id: str
    city_label: str
    data_type: str
    speed_unit: str
    availability_status: str
    is_fixture: bool = False
    sensor_count: int = 0
    timestamp_count: int = 0
    total_observations: int = 0
    missing_observations: int = 0
    zero_speed_observations: int = 0
    sampling_interval_minutes: int = 5
    temporal_coverage_start_utc: str | None = None
    temporal_coverage_end_utc: str | None = None
    dataset_fingerprint_sha256: str | None = None
    models_available_count: int = 0
    evaluation_available: bool = False
    caveats: list[str] = Field(default_factory=list)


class TrafficSensorRecord(BaseModel):
    """Single traffic loop-detector sensor with coordinates."""

    sensor_id: str
    sensor_index: int
    latitude: float
    longitude: float
    coordinate_valid: bool
    city_id: str
    data_type: str


class TrafficSensorsResponse(BaseModel):
    """Paginated traffic sensor inventory."""

    dataset_id: str
    city_id: str
    data_type: str
    availability_status: str
    pagination: TrafficPaginationMeta
    sensors: list[TrafficSensorRecord] = Field(default_factory=list)


class TrafficObservationRecord(BaseModel):
    """Single historical traffic speed observation."""

    timestamp_utc: str
    timestamp_local: str
    sensor_id: str
    speed_mph: float | None = None
    unit: str
    is_missing: bool
    is_zero_speed: bool


class TrafficObservationsResponse(BaseModel):
    """Paginated historical traffic observations."""

    dataset_id: str
    city_id: str
    data_type: str
    speed_unit: str
    sensor_id: str
    availability_status: str
    pagination: TrafficPaginationMeta
    observations: list[TrafficObservationRecord] = Field(default_factory=list)


class TrafficForecastRequest(BaseModel):
    """Validated request body for traffic speed forecasting."""

    dataset_id: str = Field(default="metr_la", min_length=1, max_length=64)
    sensor_id: str = Field(..., min_length=1, max_length=64)
    horizon_minutes: Literal[15, 30, 60] = 15
    model_name: Literal[
        "random_forest",
        "hist_gradient_boosting",
        "linear_regression",
        "persistence",
        "historical_average",
    ] = "random_forest"
    origin_timestamp_utc: str | None = Field(
        default=None,
        description="Optional ISO UTC origin timestamp from test/historical archive; defaults to latest valid origin.",
    )


class TrafficForecastResponse(BaseModel):
    """Traffic forecast output with explicit provenance and backtest/live distinction."""

    dataset_id: str
    city_id: str
    city_label: str
    data_type: str
    forecast_mode: Literal["HISTORICAL_BACKTEST", "LIVE_FORECAST"] = "HISTORICAL_BACKTEST"
    sensor_id: str
    horizon_minutes: int
    model_name: str
    model_version: str
    origin_timestamp_utc: str
    target_timestamp_utc: str
    forecast_generated_at_utc: str
    current_speed_mph: float
    predicted_speed_mph: float
    actual_speed_mph: float | None = None
    absolute_error_mph: float | None = None
    speed_unit: str = "mph"
    notes: list[str] = Field(default_factory=list)


class TrafficModelInfo(BaseModel):
    """Availability and integrity metadata for a single model artifact."""

    model_name: str
    horizon_minutes: int
    available: bool
    artifact_sha256: str | None = None
    model_version: str | None = None
    eval_split_status: str


class TrafficModelsResponse(BaseModel):
    """Inventory of available trained traffic models and baselines."""

    dataset_id: str
    city_id: str
    data_type: str
    availability_status: str
    models: list[TrafficModelInfo] = Field(default_factory=list)


class TrafficEvaluationResponse(BaseModel):
    """Held-out test evaluation summary or honest UNAVAILABLE state."""

    dataset_id: str
    city_id: str
    data_type: str
    availability_status: str
    summary: dict[str, Any] | None = None
    message: str | None = None


class TrafficComparisonEntry(BaseModel):
    """Single row in the side-by-side model comparison table."""

    horizon_minutes: int
    model_name: str
    is_validation_selected: bool
    mae: float
    rmse: float
    r2: float | None = None
    mape_pct: float | None = None
    smape_pct: float
    rmse_improvement_vs_persistence_pct: float
    underperforms_persistence_mae: bool
    underperforms_persistence_rmse: bool


class TrafficComparisonResponse(BaseModel):
    """Cross-model held-out test comparison."""

    dataset_id: str
    city_id: str
    data_type: str
    speed_unit: str
    eval_split: str
    availability_status: str
    validation_selected_models: dict[str, str] = Field(default_factory=dict)
    test_best_models_by_rmse: dict[str, str] = Field(default_factory=dict)
    test_best_models_by_mae: dict[str, str] = Field(default_factory=dict)
    comparisons: list[TrafficComparisonEntry] = Field(default_factory=list)
    underperformance_findings: list[str] = Field(default_factory=list)


class TrafficActualVsPredictedPoint(BaseModel):
    """Single timestamp point comparing actual vs predicted speeds."""

    timestamp_utc: str
    timestamp_local: str
    sensor_id: str
    horizon_minutes: int
    actual_speed_mph: float | None = None
    predictions_mph: dict[str, float] = Field(default_factory=dict)


class TrafficActualVsPredictedResponse(BaseModel):
    """Actual vs predicted series for a sensor and horizon."""

    dataset_id: str
    city_id: str
    data_type: str
    speed_unit: str
    eval_split: str = "test"
    availability_status: str
    sensor_id: str
    horizon_minutes: int
    pagination: TrafficPaginationMeta
    points: list[TrafficActualVsPredictedPoint] = Field(default_factory=list)
