"""Pydantic v2 schemas for M11.6 Data Drift, Covariate Shift, and Concept Drift Detection."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class DriftSeverity(StrEnum):
    INSUFFICIENT_DATA = "insufficient_data"
    STABLE = "stable"
    MODERATE_SHIFT = "moderate_shift"
    SIGNIFICANT_SHIFT = "significant_shift"


class DriftConfig(BaseModel):
    """Configurable statistical & practical thresholds (prevents false certainty)."""

    model_config = ConfigDict(extra="forbid")

    min_samples_per_window: int = Field(default=30, ge=5)
    psi_bins: int = Field(default=10, ge=3, le=50)
    psi_moderate_threshold: float = Field(default=0.10, gt=0.0)
    psi_significant_threshold: float = Field(default=0.25, gt=0.0)
    ks_alpha: float = Field(default=0.01, gt=0.0, lt=1.0)
    ks_min_effect_stat: float = Field(default=0.15, gt=0.0, le=1.0)
    wasserstein_std_moderate: float = Field(default=0.25, gt=0.0)
    wasserstein_std_significant: float = Field(default=0.50, gt=0.0)
    categorical_tvd_moderate: float = Field(default=0.10, gt=0.0, le=1.0)
    categorical_tvd_significant: float = Field(default=0.25, gt=0.0, le=1.0)
    chi2_alpha: float = Field(default=0.01, gt=0.0, lt=1.0)
    missing_rate_delta_threshold: float = Field(default=0.05, gt=0.0, le=1.0)
    concept_drift_rmse_increase_pct: float = Field(default=20.0, gt=0.0)


class FeatureDriftResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    feature: str
    feature_type: str  # numerical | categorical
    ref_count: int = Field(ge=0)
    cur_count: int = Field(ge=0)
    ref_missing_rate: float = Field(ge=0.0, le=1.0)
    cur_missing_rate: float = Field(ge=0.0, le=1.0)
    missing_rate_delta: float
    psi: float | None = None
    ks_statistic: float | None = None
    ks_pvalue: float | None = None
    wasserstein_normalized: float | None = None
    tvd: float | None = None
    chi2_pvalue: float | None = None
    unseen_categories: list[str] = Field(default_factory=list)
    severity: DriftSeverity
    practical_effect_met: bool = False
    notes: list[str] = Field(default_factory=list)


class PredictionDriftResult(BaseModel):
    """Prediction distribution comparison (never equates shift alone with model degradation)."""

    model_config = ConfigDict(extra="forbid")

    ref_count: int = Field(ge=0)
    cur_count: int = Field(ge=0)
    ref_mean: float | None = None
    cur_mean: float | None = None
    mean_shift: float | None = None
    psi: float | None = None
    ks_statistic: float | None = None
    ks_pvalue: float | None = None
    wasserstein_normalized: float | None = None
    severity: DriftSeverity
    notes: list[str] = Field(default_factory=list)


class ConceptDriftResult(BaseModel):
    """Ground-truth-backed error & residual shift assessment (honest when ground truth is missing)."""

    model_config = ConfigDict(extra="forbid")

    ground_truth_available: bool
    status: str  # GROUND_TRUTH_UNAVAILABLE | INSUFFICIENT_DATA | STABLE | CONCEPT_DRIFT_SUSPECTED
    ref_samples: int = 0
    cur_samples: int = 0
    ref_rmse: float | None = None
    cur_rmse: float | None = None
    rmse_change_pct: float | None = None
    ref_bias: float | None = None
    cur_bias: float | None = None
    residual_ks_stat: float | None = None
    residual_ks_pvalue: float | None = None
    notes: list[str] = Field(default_factory=list)


class TemporalDriftPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    window_label: str
    sample_count: int
    mean_value: float | None = None
    psi: float | None = None
    ks_statistic: float | None = None
    severity: DriftSeverity


class DriftReport(BaseModel):
    """Reproducible, SHA-256-sealed drift report separating distribution shift from proven degradation."""

    model_config = ConfigDict(extra="forbid")

    report_id: str
    dataset_id: str
    reference_window: str
    current_window: str
    generated_at_utc: str
    feature_drifts: list[FeatureDriftResult] = Field(default_factory=list)
    drifted_feature_count: int = 0
    total_features_evaluated: int = 0
    covariate_shift_share: float = 0.0
    prediction_drift: PredictionDriftResult | None = None
    concept_drift: ConceptDriftResult
    temporal_drift_series: list[TemporalDriftPoint] = Field(default_factory=list)
    distribution_shift_detected: bool = False
    model_degradation_proven: bool = False
    limitations: list[str] = Field(default_factory=list)
    report_sha256: str = ""
