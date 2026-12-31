"""Pydantic v2 schemas for M11.5 Data Quality and Model Performance Monitoring."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class AlertSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class AlertCategory(StrEnum):
    """Explicit separation between data-quality issues, model degradation, and unavailable ground truth."""

    DATA_QUALITY = "data_quality"
    MODEL_PERFORMANCE = "model_performance"
    GROUND_TRUTH_UNAVAILABLE = "ground_truth_unavailable"
    ARTIFACT_INTEGRITY = "artifact_integrity"


class MonitoringAlert(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alert_id: str
    category: AlertCategory
    severity: AlertSeverity
    code: str
    metric: str
    observed_value: float | int | str | None = None
    threshold: float | int | str | None = None
    message: str


class DataQualityConfig(BaseModel):
    """Dataset-specific data quality monitoring contract."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    expected_columns: list[str]
    timestamp_col: str | None = None
    key_columns: list[str] = Field(default_factory=list)
    expected_freq_minutes: float | None = None
    max_missing_rate: float = Field(default=0.10, ge=0.0, le=1.0)
    max_duplicate_rate: float = Field(default=0.01, ge=0.0, le=1.0)
    max_temporal_gap_hours: float | None = None
    value_bounds: dict[str, tuple[float | None, float | None]] = Field(default_factory=dict)
    reference_means_stds: dict[str, tuple[float, float]] = Field(default_factory=dict)
    max_mean_z_shift: float = Field(default=3.0, gt=0.0)
    max_staleness_days: float | None = None
    known_expected_gaps_utc: list[str] = Field(default_factory=list)


class ModelPerformanceConfig(BaseModel):
    """Model-specific performance monitoring thresholds & reference baselines."""

    model_config = ConfigDict(extra="forbid")

    model_key: str
    version: str
    task_key: str
    module: str
    domain: str
    max_rmse: float | None = None
    max_mae: float | None = None
    min_r2: float | None = None
    reference_rmse: float | None = None
    reference_mae: float | None = None
    max_rmse_degradation_vs_reference_pct: float = Field(default=20.0, ge=0.0)
    require_beat_baseline: bool = False
    baseline_name: str = "persistence"
    min_ground_truth_samples: int = Field(default=24, ge=1)


class DataQualityReport(BaseModel):
    """Result of one data-quality monitoring check (strictly separate from model performance)."""

    model_config = ConfigDict(extra="forbid")

    check_id: str
    dataset_id: str
    checked_at_utc: str
    status: str  # PASS | WARN | FAIL
    row_count: int = Field(ge=0)
    schema_missing_columns: list[str] = Field(default_factory=list)
    schema_extra_columns: list[str] = Field(default_factory=list)
    missingness_by_column: dict[str, float] = Field(default_factory=dict)
    duplicate_row_count: int = Field(default=0, ge=0)
    duplicate_rate: float = Field(default=0.0, ge=0.0)
    invalid_value_counts: dict[str, int] = Field(default_factory=dict)
    temporal_gap_count: int = Field(default=0, ge=0)
    max_gap_hours: float | None = None
    unexpected_distribution_cols: dict[str, float] = Field(default_factory=dict)
    latest_timestamp_utc: str | None = None
    freshness_age_days: float | None = None
    alerts: list[MonitoringAlert] = Field(default_factory=list)
    report_sha256: str = ""


class ModelPerformanceReport(BaseModel):
    """Result of one model-performance monitoring check (honest when ground truth is absent)."""

    model_config = ConfigDict(extra="forbid")

    check_id: str
    model_key: str
    version: str
    task_key: str
    module: str
    domain: str
    checked_at_utc: str
    status: str  # PASS | WARN | DEGRADED | GROUND_TRUTH_UNAVAILABLE
    ground_truth_available: bool
    n_samples: int = Field(default=0, ge=0)
    metrics: dict[str, float | int | None] = Field(default_factory=dict)
    baseline_metrics: dict[str, float | int | None] = Field(default_factory=dict)
    rmse_degradation_vs_reference_pct: float | None = None
    beats_baseline_rmse: bool | None = None
    registry_status: str | None = None
    registry_artifact_ok: bool | None = None
    alerts: list[MonitoringAlert] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    report_sha256: str = ""


class BatchMonitoringReport(BaseModel):
    """Aggregated batch monitoring output separating data-quality and model-performance verdicts."""

    model_config = ConfigDict(extra="forbid")

    batch_id: str
    checked_at_utc: str
    data_quality_reports: list[DataQualityReport] = Field(default_factory=list)
    model_performance_reports: list[ModelPerformanceReport] = Field(default_factory=list)
    data_quality_failed_count: int = 0
    model_degraded_count: int = 0
    ground_truth_unavailable_count: int = 0
    total_alerts: int = 0
    notes: list[str] = Field(default_factory=list)
    report_sha256: str = ""
