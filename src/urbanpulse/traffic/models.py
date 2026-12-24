"""Typed Pydantic v2 models for Module 3.1 Traffic Dataset Engineering."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from urbanpulse.common.provenance import DataType


class TrafficAvailabilityStatus(StrEnum):
    """Honest dataset availability states for traffic benchmarks."""

    AVAILABLE = "AVAILABLE"
    PARTIALLY_AVAILABLE = "PARTIALLY_AVAILABLE"
    FIXTURE_ONLY = "FIXTURE_ONLY"
    UNAVAILABLE = "UNAVAILABLE"


class TrafficDatasetSpec(BaseModel):
    """Source registry contract for a benchmark traffic dataset."""

    dataset_id: str
    display_name: str
    city_id: str
    city_label: str
    data_type: DataType = DataType.BENCHMARK_CITY
    source_name: str
    observations_url: str
    sensors_url: str
    license: str
    expected_md5_observations: str | None = None
    expected_sensor_count: int
    sampling_interval_minutes: int = 5
    speed_unit: str = "mph"
    timezone: str
    caveats: list[str] = Field(default_factory=list)


class TrafficQualityReport(BaseModel):
    """Structured data quality report for an ingested traffic dataset."""

    dataset_id: str
    city_id: str
    data_type: DataType
    availability_status: TrafficAvailabilityStatus
    is_fixture: bool = False
    sensor_count: int
    matched_sensor_count: int
    unmatched_observation_sensors: list[str] = Field(default_factory=list)
    unmatched_metadata_sensors: list[str] = Field(default_factory=list)
    duplicate_sensor_ids: int = 0
    invalid_coordinate_sensors: int = 0
    timestamp_count: int
    expected_timestamp_count: int
    missing_timestamp_intervals: int
    duplicate_timestamps: int = 0
    sampling_interval_seconds: int = 300
    temporal_coverage_start_utc: str | None = None
    temporal_coverage_end_utc: str | None = None
    total_observations: int
    valid_non_null_observations: int
    missing_observations: int
    missing_pct: float
    zero_speed_observations: int
    zero_speed_pct: float
    min_speed_mph: float | None = None
    max_speed_mph: float | None = None
    mean_speed_mph: float | None = None
    dataset_fingerprint_sha256: str
    generated_at_utc: str
    notes: list[str] = Field(default_factory=list)


class TrafficIngestionResult(BaseModel):
    """Summary returned after running Module 3.1 traffic ingestion."""

    run_id: str
    dataset_id: str
    city_id: str
    data_type: DataType
    availability_status: TrafficAvailabilityStatus
    sensor_count: int
    timestamp_count: int
    total_observations: int
    missing_observations: int
    zero_speed_observations: int
    dataset_fingerprint_sha256: str
    sensors_parquet: str | None = None
    observations_parquet: str | None = None
    manifest_path: str | None = None
    quality_report_path: str | None = None
    duckdb_registered: bool = False
    warnings: list[str] = Field(default_factory=list)


class TrafficPreprocessingConfig(BaseModel):
    """Configuration for leakage-safe Module 3.2 traffic preprocessing."""

    dataset_id: str = "metr_la"
    sampling_interval_minutes: int = Field(default=5, ge=1)
    min_valid_speed_mph: float = 0.0
    max_valid_speed_mph: float = 120.0
    treat_zero_as_missing: bool = False
    missing_value_strategy: Literal[
        "preserve_null", "past_ffill", "train_sensor_median", "past_rolling_mean"
    ] = "past_ffill"
    max_ffill_steps: int | None = Field(default=12, ge=1)
    train_ratio: float = Field(default=0.70, gt=0.0, lt=1.0)
    val_ratio: float = Field(default=0.15, gt=0.0, lt=1.0)
    test_ratio: float = Field(default=0.15, gt=0.0, lt=1.0)
    lags: tuple[int, ...] = (1, 3, 6, 12)
    rolling_windows: tuple[int, ...] = (3, 12)
    iqr_multiplier: float = Field(default=1.5, gt=0.0)
    congestion_threshold_mph: float = Field(default=25.0, ge=0.0)

    @model_validator(mode="after")
    def _validate_ratios_and_lags(self) -> TrafficPreprocessingConfig:
        total = self.train_ratio + self.val_ratio + self.test_ratio
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"Split ratios must sum to 1.0 (got {total:.6f}).")
        if any(lag <= 0 for lag in self.lags):
            raise ValueError("All lags must be strictly positive to prevent future leakage.")
        if any(win <= 0 for win in self.rolling_windows):
            raise ValueError("All rolling windows must be strictly positive.")
        if self.min_valid_speed_mph >= self.max_valid_speed_mph:
            raise ValueError("min_valid_speed_mph must be less than max_valid_speed_mph.")
        return self


class SplitSummary(BaseModel):
    """Per-split row, timestamp, missingness, and outlier counts."""

    split_name: Literal["train", "val", "test"]
    timestamp_count: int
    row_count: int
    start_utc: str
    end_utc: str
    imputed_count: int
    remaining_null_count: int
    iqr_outlier_count: int
    congestion_event_count: int
    parquet_path: str


class TrafficPreprocessingResult(BaseModel):
    """Reproducible summary of Module 3.2 traffic preprocessing execution."""

    run_id: str
    dataset_id: str
    city_id: str
    data_type: DataType
    speed_unit: str
    missing_value_strategy: str
    treat_zero_as_missing: bool
    sensor_count: int
    total_raw_rows: int
    duplicate_rows_removed: int
    invalid_speed_rows_flagged: int
    missing_timestamp_intervals: int
    train_summary: SplitSummary
    val_summary: SplitSummary
    test_summary: SplitSummary
    scaler_feature_names: list[str] = Field(default_factory=list)
    manifest_path: str
    report_path: str
    duckdb_registered: bool = False
    warnings: list[str] = Field(default_factory=list)


class TrafficFeatureConfig(BaseModel):
    """Configuration for Module 3.3 leakage-safe traffic forecasting features."""

    dataset_id: str = "metr_la"
    sampling_interval_minutes: int = Field(default=5, ge=1)
    horizons_minutes: tuple[int, ...] = (15, 30, 60)
    lags: tuple[int, ...] = (1, 2, 3, 6, 12, 24)
    rolling_windows: tuple[int, ...] = (3, 6, 12)
    diff_lags: tuple[int, ...] = (1, 3, 6, 12)
    congestion_threshold_mph: float = Field(default=25.0, ge=0.0)

    @model_validator(mode="after")
    def _validate_horizons_and_lags(self) -> TrafficFeatureConfig:
        if not self.horizons_minutes:
            raise ValueError("At least one forecast horizon must be specified.")
        for h in self.horizons_minutes:
            if h <= 0 or h % self.sampling_interval_minutes != 0:
                raise ValueError(
                    f"Horizon {h} min must be a positive multiple of {self.sampling_interval_minutes} min."
                )
        if any(lag <= 0 for lag in self.lags):
            raise ValueError("All lags must be strictly positive.")
        if any(win <= 0 for win in self.rolling_windows):
            raise ValueError("All rolling windows must be strictly positive.")
        if any(dl <= 0 for dl in self.diff_lags):
            raise ValueError("All diff_lags must be strictly positive.")
        return self


class FeatureSplitSummary(BaseModel):
    """Dimensions and target coverage for a single feature split."""

    split_name: Literal["train", "val", "test"]
    row_count: int
    column_count: int
    valid_target_counts: dict[str, int] = Field(default_factory=dict)
    parquet_path: str


class TrafficFeatureResult(BaseModel):
    """Reproducible summary of Module 3.3 traffic feature engineering."""

    run_id: str
    dataset_id: str
    city_id: str
    data_type: DataType
    speed_unit: str
    horizons_minutes: list[int]
    feature_columns: list[str]
    target_columns: list[str]
    train_summary: FeatureSplitSummary
    val_summary: FeatureSplitSummary
    test_summary: FeatureSplitSummary
    manifest_path: str
    duckdb_registered: bool = False
    warnings: list[str] = Field(default_factory=list)


class BaselineTrainingConfig(BaseModel):
    """Configuration for Module 3.4 reproducible traffic baseline models."""

    dataset_id: str = "metr_la"
    horizons_minutes: tuple[int, ...] = (15, 30, 60)
    max_sensors: int | None = Field(default=None, ge=1)
    random_seed: int = 42
    evaluate_split: Literal["val"] = "val"  # Keep test set reserved for final evaluation
    exclude_zero_speed_targets: bool = False


class RegressionMetrics(BaseModel):
    """Standard forecasting evaluation metrics."""

    mae: float
    rmse: float
    smape_pct: float
    r2: float
    sample_count: int


class HorizonModelEvaluation(BaseModel):
    """Evaluation summary for one baseline model at one forecast horizon."""

    model_name: Literal["persistence", "historical_average", "linear_regression"]
    horizon_minutes: int
    target_column: str
    eval_split: Literal["val"]
    metrics: RegressionMetrics
    train_sample_count: int
    fit_seconds: float
    artifact_path: str


class BaselineExperimentReport(BaseModel):
    """Complete Module 3.4 baseline training and validation report."""

    run_id: str
    dataset_id: str
    city_id: str
    data_type: DataType
    speed_unit: str
    experiment_scope: Literal["FULL_NETWORK", "SENSOR_SUBSET"]
    sensor_count: int
    random_seed: int
    source_fingerprint_sha256: str
    eval_split: Literal["val"]
    test_set_reserved: bool = True
    feature_columns_used: list[str]
    evaluations: list[HorizonModelEvaluation]
    total_runtime_seconds: float
    report_path: str
    warnings: list[str] = Field(default_factory=list)


class AdvancedModelTrainingConfig(BaseModel):
    """Configuration for Module 3.5 advanced traffic forecasting models."""

    dataset_id: str = "metr_la"
    horizons_minutes: tuple[int, ...] = (15, 30, 60)
    max_sensors: int | None = Field(default=None, ge=1)
    random_seed: int = 42
    eval_split: Literal["val"] = "val"  # Held-out test set never used for tuning
    # HistGradientBoosting hyperparameters
    hgb_max_iter: int = Field(default=150, ge=10)
    hgb_learning_rate: float = Field(default=0.06, gt=0.0, le=1.0)
    hgb_max_leaf_nodes: int = Field(default=63, ge=7)
    hgb_min_samples_leaf: int = Field(default=50, ge=1)
    # RandomForest hyperparameters (CPU-optimized via max_samples)
    rf_n_estimators: int = Field(default=60, ge=5)
    rf_max_depth: int = Field(default=14, ge=2)
    rf_min_samples_leaf: int = Field(default=20, ge=1)
    rf_max_samples: int | None = Field(default=200_000, ge=10)
    compute_permutation_importance: bool = True
    importance_sample_size: int = Field(default=20_000, ge=100)


class FeatureImportanceEntry(BaseModel):
    """Single feature importance score."""

    feature: str
    importance: float


class AdvancedModelEvaluation(BaseModel):
    """Validation evaluation, runtime, and artifact metadata for an advanced model."""

    model_name: Literal["random_forest", "hist_gradient_boosting"]
    horizon_minutes: int
    target_column: str
    eval_split: Literal["val"]
    metrics: RegressionMetrics
    train_sample_count: int
    fit_seconds: float
    hyperparameters: dict[str, Any] = Field(default_factory=dict)
    top_feature_importances: list[FeatureImportanceEntry] = Field(default_factory=list)
    artifact_path: str
    artifact_sha256: str


class BaselineComparisonEntry(BaseModel):
    """Validation-only comparison against Module 3.4 baselines."""

    horizon_minutes: int
    best_model_by_rmse: str
    best_val_rmse: float
    persistence_val_rmse: float | None = None
    linear_regression_val_rmse: float | None = None
    rmse_improvement_vs_persistence_pct: float | None = None


class AdvancedExperimentReport(BaseModel):
    """Complete Module 3.5 training, validation, and model-selection report."""

    run_id: str
    dataset_id: str
    city_id: str
    data_type: DataType
    speed_unit: str
    experiment_scope: Literal["FULL_NETWORK", "SENSOR_SUBSET"]
    sensor_count: int
    random_seed: int
    source_fingerprint_sha256: str
    eval_split: Literal["val"]
    test_set_reserved: bool = True
    feature_columns_used: list[str]
    evaluations: list[AdvancedModelEvaluation]
    baseline_comparisons: list[BaselineComparisonEntry]
    total_runtime_seconds: float
    report_path: str
    warnings: list[str] = Field(default_factory=list)


class EvaluationConfig(BaseModel):
    """Configuration for Module 3.6 held-out test-set evaluation."""

    dataset_id: str = "metr_la"
    horizons_minutes: tuple[int, ...] = (15, 30, 60)
    eval_split: Literal["test"] = "test"
    mape_epsilon_mph: float = Field(default=5.0, gt=0.0)
    congestion_threshold_mph: float = Field(default=25.0, gt=0.0)
    max_sensors: int | None = Field(default=None, ge=1)
    series_sample_sensors: int = Field(default=5, ge=1)


class DetailedTestMetrics(BaseModel):
    """Comprehensive evaluation metrics with explicit zero/near-zero MAPE handling."""

    mae: float
    rmse: float
    r2: float | None = None
    smape_pct: float
    mape_pct: float | None = None
    mape_epsilon_mph: float
    mape_sample_count: int
    mape_excluded_near_zero_count: int
    sample_count: int


class ResidualStats(BaseModel):
    """Residual distribution summary (`residual = y_true - y_pred`)."""

    mean_bias: float
    std: float
    median: float
    q1: float
    q3: float
    iqr: float
    p05: float
    p95: float
    min_residual: float
    max_residual: float


class RegimeMetrics(BaseModel):
    """Performance sliced by traffic regime (congested, free_flow, zero_dropout)."""

    regime: Literal["congested", "free_flow", "zero_dropout"]
    sample_count: int
    mae: float | None = None
    rmse: float | None = None
    mean_bias: float | None = None


class HourlyMetricsEntry(BaseModel):
    """Performance at a specific local hour of day (0..23)."""

    hour_of_day: int
    sample_count: int
    mae: float
    rmse: float


class ModelTestEvaluation(BaseModel):
    """Complete held-out test evaluation for one model at one horizon."""

    model_name: Literal[
        "persistence",
        "historical_average",
        "linear_regression",
        "hist_gradient_boosting",
        "random_forest",
    ]
    horizon_minutes: int
    is_validation_selected: bool = False
    metrics: DetailedTestMetrics
    mae_improvement_vs_persistence_pct: float
    rmse_improvement_vs_persistence_pct: float
    underperforms_persistence_mae: bool
    underperforms_persistence_rmse: bool
    residuals: ResidualStats
    regime_metrics: list[RegimeMetrics] = Field(default_factory=list)
    hourly_metrics: list[HourlyMetricsEntry] = Field(default_factory=list)


class TestEvaluationSummary(BaseModel):
    """API-ready Module 3.6 held-out test evaluation report."""

    run_id: str
    dataset_id: str
    city_id: str
    data_type: DataType
    speed_unit: str
    experiment_scope: Literal["FULL_NETWORK", "SENSOR_SUBSET"]
    sensor_count: int
    eval_split: Literal["test"] = "test"
    source_fingerprint_sha256: str
    congestion_threshold_mph: float
    congestion_threshold_justification: str
    mape_epsilon_mph: float
    validation_selected_models: dict[str, str] = Field(default_factory=dict)
    test_best_models_by_rmse: dict[str, str] = Field(default_factory=dict)
    test_best_models_by_mae: dict[str, str] = Field(default_factory=dict)
    evaluations: list[ModelTestEvaluation]
    underperformance_findings: list[str] = Field(default_factory=list)
    per_sensor_parquet: str
    hourly_parquet: str
    actual_vs_predicted_parquet: str
    report_path: str
    total_runtime_seconds: float
    warnings: list[str] = Field(default_factory=list)
