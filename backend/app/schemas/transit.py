"""Pydantic schemas for Module 7.5 — Transit Demand Forecasting API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class TransitCityDatasetInfo(BaseModel):
    city: str
    dataset_id: str
    role: Literal["demand_forecasting_benchmark", "static_infrastructure_only"]
    forecasting_supported: bool
    station_or_stop_count: int
    time_range_utc: str | None = None
    coverage_note: str
    source: str
    limitations: list[str]


class TransitCitiesResponse(BaseModel):
    cities: list[TransitCityDatasetInfo]
    kolkata_forecasting_supported: bool = False
    nyc_benchmark_disclaimer: str


class TransitStationItem(BaseModel):
    station_complex_id: str
    station_complex: str
    borough: str
    latitude: float
    longitude: float
    observation_count: int
    coverage_pct: float
    mean_ridership: float | None = None


class TransitStationsResponse(BaseModel):
    city: str
    total: int
    boroughs: list[str]
    stations: list[TransitStationItem]


class TransitObservationPoint(BaseModel):
    timestamp_utc: str
    timestamp_local: str
    ridership: float | None = None
    transfers: float | None = None
    is_missing_ridership: bool
    temperature_2m: float | None = None
    precipitation: float | None = None


class TransitObservationsResponse(BaseModel):
    station_complex_id: str
    station_complex: str
    borough: str
    unit: str
    city: str
    total_available: int
    observations: list[TransitObservationPoint]
    dst_gap_note: str


class TransitForecastRequest(BaseModel):
    station_complex_id: str = Field(..., min_length=1, max_length=32)
    horizon_hours: int = Field(default=1, ge=1, le=24)
    origin_timestamp_utc: str | None = Field(
        default=None,
        description="Optional ISO-8601 UTC origin timestamp in the NYC MTA test/val window. Defaults to latest eligible test origin.",
    )


class TransitForecastSeriesPoint(BaseModel):
    horizon_hours: int
    target_timestamp_utc: str
    predicted_ridership: float
    actual_ridership: float | None = None
    persistence_baseline: float | None = None
    seasonal_naive_24h: float | None = None
    seasonal_naive_168h: float | None = None
    model_used: str


class TransitForecastResponse(BaseModel):
    city: str
    benchmark_disclaimer: str
    station_complex_id: str
    station_complex: str
    borough: str
    origin_timestamp_utc: str
    requested_horizon_hours: int
    unit: str
    predicted_ridership: float
    actual_ridership: float | None = None
    selected_model: str
    artifact_sha256: str
    multi_horizon_forecasts: list[TransitForecastSeriesPoint]
    history_window: list[TransitObservationPoint]
    missing_features_note: str | None = None
    dst_limitation: str


class TransitModelPerformanceRow(BaseModel):
    horizon_hours: int
    model: str
    kind: Literal["baseline", "ml"]
    selected_on_val: bool
    n_val_samples: int
    val_mae: float
    val_rmse: float
    val_r2: float
    n_test_samples: int
    test_mae: float
    test_rmse: float
    test_r2: float


class TransitModelsResponse(BaseModel):
    benchmark_scope: str
    random_seed: int
    feature_count: int
    selected_models: dict[str, Any]
    performance_table: list[TransitModelPerformanceRow]
    station_test_summaries: dict[str, Any]
    model_registry: list[dict[str, Any]]


class TransitKolkataWardSummary(BaseModel):
    ward_no: str
    ward_name: str | None = None
    stop_count: int
    route_count: int | None = None


class TransitKolkataInfrastructureResponse(BaseModel):
    city: str = "Kolkata"
    forecasting_supported: bool = False
    reason: str
    stop_count: int
    ward_count: int
    ward_summaries: list[TransitKolkataWardSummary]
    source_provenance: str


class TransitLimitationsResponse(BaseModel):
    benchmark_scope: str
    dst_limitation: str
    kolkata_limitation: str
    statistical_limitations: list[str]
    data_coverage: dict[str, Any]


class TransitFeatureContribution(BaseModel):
    feature: str
    label: str
    category: str
    value: float | None = None
    is_missing: bool
    contribution: float
    relative_importance: float
    direction: Literal["positive", "negative", "neutral"]
    explanation: str


class TransitExplainResponse(BaseModel):
    city: str
    benchmark_disclaimer: str
    station_complex_id: str
    station_complex: str
    borough: str
    origin_timestamp_utc: str
    horizon_hours: int
    selected_model: str
    artifact_sha256: str
    method: str
    feature_order_verified: bool
    feature_count: int
    base_value: float
    raw_prediction: float
    clipped_prediction: float
    clipping_applied: bool
    reconstruction_error: float
    missing_features: list[str]
    contributions: list[TransitFeatureContribution]
    limitations: list[str]


class TransitGlobalImportanceItem(BaseModel):
    feature: str
    label: str
    category: str
    importance_rmse_delta: float
    importance_std: float
    relative_importance: float


class TransitGlobalImportanceHorizon(BaseModel):
    horizon_hours: int
    model: str
    artifact_sha256: str
    method: str
    n_eval_samples: int
    n_repeats: int
    features: list[TransitGlobalImportanceItem]


class TransitGlobalImportanceResponse(BaseModel):
    stage: str
    generated_at_utc: str
    benchmark_scope: str
    random_seed: int
    limitations: list[str]
    horizons: dict[str, TransitGlobalImportanceHorizon]


class TransitExplainMetadataResponse(BaseModel):
    benchmark_scope: str
    kolkata_explanations_supported: bool = False
    supported_horizons: list[int]
    feature_count: int
    supported_methods_by_horizon: dict[str, dict[str, str]]
    non_causal_disclaimer: str
    limitations: list[str]
