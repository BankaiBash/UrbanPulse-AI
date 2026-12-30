"""Module 4.6 — Pydantic schemas for Kolkata Air Quality Forecasting API."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AQPaginationMeta(BaseModel):
    total: int
    offset: int
    limit: int
    returned: int


class AQOverviewResponse(BaseModel):
    city_id: str
    city_label: str
    dataset_id: str
    data_type: str
    source_name: str
    spatial_scale: str
    openaq_status: str
    availability_status: str
    total_clean_long_rows: int
    total_aligned_rows: int
    matched_weather_rows: int
    temporal_start_utc: str | None = None
    temporal_end_utc: str | None = None
    supported_horizons_hours: list[int]
    unsupported_horizons_hours: list[int]
    horizon_policy_note: str
    dataset_sha256: str | None = None
    model_version: str | None = None
    models_available_count: int = 0
    caveats: list[str] = Field(default_factory=list)


class AQPollutantInfo(BaseModel):
    parameter: str
    unit: str
    total_rows: int
    valid_rows: int
    missing_rows: int
    missing_pct: float
    outlier_flagged_rows: int
    min_value: float | None = None
    median_value: float | None = None
    max_value: float | None = None
    supported_horizons_hours: list[int]
    unsupported_horizons_hours: list[int]


class AQPollutantsResponse(BaseModel):
    dataset_id: str
    data_type: str
    pollutants: list[AQPollutantInfo]


class AQStationInfo(BaseModel):
    station_id: str
    station_name: str
    spatial_scale: str
    latitude: float
    longitude: float
    city_id: str
    dataset_id: str
    data_type: str


class AQStationsResponse(BaseModel):
    city_id: str
    dataset_id: str
    openaq_status: str
    stations: list[AQStationInfo]
    note: str


class AQObservationRecord(BaseModel):
    timestamp_utc: str
    timestamp_local: str
    station_id: str
    parameter: str
    value: float | None = None
    unit: str
    data_type: str
    quality_flag: str
    temperature_2m: float | None = None
    relative_humidity_2m: float | None = None
    wind_speed_10m: float | None = None


class AQObservationsResponse(BaseModel):
    dataset_id: str
    data_type: str
    pollutant: str
    station_id: str
    unit: str
    pagination: AQPaginationMeta
    observations: list[AQObservationRecord]


class AQForecastRequest(BaseModel):
    pollutant: str = Field(default="pm25", min_length=1, max_length=16)
    horizon_hours: int = Field(default=1, ge=1, le=168)
    station_id: str = Field(default="cams_grid_kolkata", min_length=1, max_length=64)
    model_name: str | None = Field(
        default=None,
        description="Optional model override (ridge, random_forest, hist_gradient_boosting); defaults to val-selected model.",
    )
    origin_index: int | None = Field(
        default=None,
        ge=0,
        description="Optional index into the held-out test split; defaults to latest valid origin.",
    )


class AQForecastResponse(BaseModel):
    city_id: str
    dataset_id: str
    data_type: str
    forecast_mode: str = "HISTORICAL_BACKTEST"
    station_id: str
    pollutant: str
    unit: str
    horizon_hours: int
    model_name: str
    is_val_selected_model: bool
    model_version: str
    artifact_sha256: str
    origin_timestamp_utc: str
    target_timestamp_utc: str
    forecast_generated_at_utc: str
    current_value: float
    predicted_value: float
    actual_value: float | None = None
    absolute_error: float | None = None
    conformal_80_half_width: float | None = None
    conformal_80_lower: float | None = None
    conformal_80_upper: float | None = None
    notes: list[str] = Field(default_factory=list)


class AQActualVsPredictedPoint(BaseModel):
    timestamp_utc: str
    timestamp_local: str
    station_id: str
    pollutant: str
    horizon_hours: int
    selected_model: str
    actual_value: float
    predicted_value: float
    interval_80_lower: float | None = None
    interval_80_upper: float | None = None


class AQActualVsPredictedResponse(BaseModel):
    dataset_id: str
    data_type: str
    pollutant: str
    horizon_hours: int
    unit: str
    eval_split: str = "test"
    pagination: AQPaginationMeta
    points: list[AQActualVsPredictedPoint]


class AQModelMetricRow(BaseModel):
    pollutant: str
    horizon_hours: int
    model: str
    eval_split: str
    n_samples: int
    mae: float | None = None
    rmse: float | None = None
    r2: float | None = None
    smape_pct: float | None = None


class AQSelectionSummary(BaseModel):
    pollutant: str
    horizon_hours: int
    selected_model: str
    val_rmse: float
    test_metrics: dict[str, Any]
    best_baseline_name: str
    best_baseline_test_rmse: float
    beats_best_baseline: bool
    rmse_improvement_vs_best_baseline_pct: float | None = None
    conformal_80_half_width: float | None = None
    test_conformal_80_coverage_pct: float | None = None


class AQEvaluationResponse(BaseModel):
    dataset_id: str
    data_type: str
    model_version: str
    selection_criterion: str
    supported_horizons_hours: list[int]
    unsupported_horizons_hours: list[int]
    selections: list[AQSelectionSummary]
    test_results: list[AQModelMetricRow]
    underperformance_findings: list[str]


class AQFeatureImportanceItem(BaseModel):
    feature: str
    importance: float
    method: str


class AQExplainabilityResponse(BaseModel):
    dataset_id: str
    data_type: str
    pollutant: str
    horizon_hours: int
    selected_model: str
    model_version: str
    top_features: list[AQFeatureImportanceItem]
    notes: list[str] = Field(default_factory=list)


class AQMetadataResponse(BaseModel):
    city_id: str
    dataset_id: str
    data_type: str
    openaq_status: str
    manifest: dict[str, Any]
    model_registry: dict[str, Any]


class AQGroundTruthComparisonRow(BaseModel):
    station_id: str
    station_name: str
    station_latitude: float | None = None
    station_longitude: float | None = None
    parameter: str
    unit: str = "µg/m³"
    distance_to_cams_km: float
    status: str
    n_matched_hours: int
    expected_window_hours: int | None = None
    temporal_coverage_pct: float | None = None
    missingness_pct: float | None = None
    period_start_utc: str | None = None
    period_end_utc: str | None = None
    mae: float | None = None
    rmse: float | None = None
    bias_cams_minus_station: float | None = None
    pearson_r: float | None = None
    spearman_rho: float | None = None


class AQGroundTruthTimeseriesPoint(BaseModel):
    timestamp_local: str
    openaq_value: float
    cams_value: float


class AQGroundTruthValidationResponse(BaseModel):
    classification: str
    openaq_rows_found: int
    matched_timeseries_rows: int
    station_count: int
    stations_discovered_count: int
    evaluated_pairs: int
    evaluated_pollutants: list[str]
    unobserved_pollutants: list[str]
    cams_grid_coordinate: dict[str, Any]
    selected_station_id: str
    selected_pollutant: str
    comparisons: list[AQGroundTruthComparisonRow]
    retired_stations_without_2025_data: list[dict[str, Any]] = Field(default_factory=list)
    timeseries: list[AQGroundTruthTimeseriesPoint] = Field(default_factory=list)
    jan_2025_baseline: dict[str, Any] = Field(default_factory=dict)
    provenance_note: str
