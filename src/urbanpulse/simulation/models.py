"""Module 9.2 — Structured schemas and error hierarchy for Urban What-if Scenario Simulation."""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ScenarioDomain = Literal["nyc_transit", "kolkata_air_quality", "la_traffic"]
PerturbationOp = Literal["delta", "pct_delta", "set"]
ShockMode = Literal["origin_only", "sustained_window"]
PlausibilityTier = Literal["IN_DISTRIBUTION", "TAIL_DISTRIBUTION", "OUT_OF_DISTRIBUTION"]
WarningSeverity = Literal["INFO", "WARNING", "OOD"]
HorizonUnit = Literal["hours", "minutes"]
FeatureOrigin = Literal["user_perturbed", "derived_recomputed"]


class ScenarioError(Exception):
    """Base structured exception for M9 scenario simulation."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "SCENARIO_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details: dict[str, Any] = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "details": self.details,
        }


class ScenarioValidationError(ScenarioError):
    """Raised when a scenario request violates domain, feature, horizon, or physical constraints."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "SCENARIO_VALIDATION_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, code=code, details=details)


class BlockedScenarioError(ScenarioValidationError):
    """Raised when a user requests a scientifically blocked domain, feature, or horizon."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "SCENARIO_BLOCKED",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, code=code, details=details)


class ScenarioEntityNotFoundError(ScenarioError):
    """Raised when the requested station, sensor, or pollutant entity cannot be found."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "ENTITY_NOT_FOUND",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, code=code, details=details)


class ScenarioArtifactUnavailableError(ScenarioError):
    """Raised when a required curated dataset or persisted model artifact is missing."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "ARTIFACT_UNAVAILABLE",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, code=code, details=details)


class ModelIntegrityError(ScenarioError):
    """Raised when SHA-256 checksum or feature-order validation fails for a model artifact."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "MODEL_INTEGRITY_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, code=code, details=details)


class PerturbationSpec(BaseModel):
    """Single validated input modification relative to the historical origin row."""

    model_config = ConfigDict(extra="forbid")

    feature: str = Field(..., min_length=1, max_length=64)
    op: PerturbationOp = "delta"
    value: float

    @field_validator("feature")
    @classmethod
    def _strip_feature(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("feature must not be blank.")
        return s

    @field_validator("value")
    @classmethod
    def _must_be_finite(cls, v: float) -> float:
        f = float(v)
        if not math.isfinite(f):
            raise ValueError("Perturbation value must be finite (not NaN or Inf).")
        return f


class ScenarioRequest(BaseModel):
    """Request specification for a single baseline-versus-scenario sensitivity run."""

    model_config = ConfigDict(extra="forbid")

    domain: str = Field(..., min_length=1, max_length=64)
    entity_id: str = Field(..., min_length=1, max_length=64)
    horizon: int = Field(..., ge=1, le=168)
    pollutant: str | None = Field(default=None, max_length=16)
    model_name: str | None = Field(default=None, max_length=64)
    origin_timestamp_utc: str | None = Field(default=None, max_length=64)
    mode: ShockMode = "origin_only"
    include_xai: bool = False
    perturbations: list[PerturbationSpec] = Field(default_factory=list, max_length=16)


class EmpiricalRange(BaseModel):
    """Empirical distribution quantiles derived strictly from training splits."""

    source_parquet: str
    source_sha256: str
    train_rows: int
    na_pct: float
    zero_pct: float
    min: float
    p1: float
    p5: float
    p50: float
    p95: float
    p99: float
    max: float


def _default_allowed_ops() -> list[PerturbationOp]:
    return ["delta", "pct_delta", "set"]


class VariableSpec(BaseModel):
    """Declarative specification for one scenario-editable model input."""

    name: str
    label: str
    unit: str
    physical_min: float
    physical_max: float
    empirical_range: EmpiricalRange | None = None
    coupled_outputs: list[str] = Field(default_factory=list)
    allowed_ops: list[PerturbationOp] = Field(default_factory=_default_allowed_ops)
    support_level: Literal["FEASIBLE", "LIMITED"]
    notes: str


class BlockedScenarioSpec(BaseModel):
    """Explicit transparency entry for a scientifically unsupported scenario."""

    scenario_id: str
    domain: str
    title: str
    reason: str
    missing_requirements: list[str] = Field(default_factory=list)


class DomainCatalogEntry(BaseModel):
    """Catalog metadata describing a supported what-if simulation domain."""

    domain: ScenarioDomain
    display_name: str
    city_label: str
    data_type: str
    support_tier: Literal["PRIMARY", "LIMITED"]
    horizon_unit: HorizonUnit
    supported_horizons: list[int]
    supported_models: list[str]
    pollutants: list[str] = Field(default_factory=list)
    xai_supported: bool
    variables: list[VariableSpec]
    limitations: list[str]


class ScenarioCatalog(BaseModel):
    """Full declarative catalog of supported and blocked M9 scenarios."""

    generated_at_utc: str
    estimation_disclaimer: str
    empirical_bounds_available: bool = True
    empirical_bounds_note: str | None = None
    domains: list[DomainCatalogEntry]
    blocked_scenarios: list[BlockedScenarioSpec]


class ChangedFeatureItem(BaseModel):
    """Audit row for a feature modified directly or recomputed via coupling."""

    feature: str
    label: str
    unit: str
    baseline_value: float | None
    scenario_value: float | None
    delta: float | None
    origin: FeatureOrigin


class ScenarioWarning(BaseModel):
    """Structured plausibility, OOD, coherence, or limitation warning."""

    code: str
    severity: WarningSeverity
    feature: str | None = None
    message: str


class XAIContributionShift(BaseModel):
    """Change in local tree-path feature contribution between baseline and scenario."""

    feature: str
    label: str
    category: str
    baseline_contribution: float
    scenario_contribution: float
    delta_contribution: float
    delta_display: str
    direction: Literal["positive", "negative", "neutral"]


class ScenarioXAIComparison(BaseModel):
    """Additive M8 local attribution comparison between baseline and scenario vectors."""

    method: str
    feature_count: int
    baseline_base_value: float
    baseline_raw_prediction: float
    baseline_reconstruction_error: float
    scenario_base_value: float
    scenario_raw_prediction: float
    scenario_reconstruction_error: float
    top_shifts: list[XAIContributionShift]
    limitations: list[str]


class ScenarioProvenance(BaseModel):
    """Full provenance record identifying dataset, model artifact, and timestamps."""

    domain: ScenarioDomain
    city_id: str
    city_label: str
    dataset_id: str
    data_type: str
    entity_id: str
    pollutant: str | None = None
    model_name: str
    model_version: str
    artifact_sha256: str
    feature_count: int
    horizon: int
    horizon_unit: HorizonUnit
    origin_timestamp_utc: str
    target_timestamp_utc: str
    forecast_mode: Literal["HISTORICAL_BACKTEST_SENSITIVITY"] = "HISTORICAL_BACKTEST_SENSITIVITY"
    simulated_at_utc: str


class ScenarioResult(BaseModel):
    """Structured result returned by simulate_scenario()."""

    estimation_type: Literal["MODEL_BASED_SENSITIVITY_ESTIMATE"] = "MODEL_BASED_SENSITIVITY_ESTIMATE"
    domain: ScenarioDomain
    city_label: str
    data_type: str
    unit: str
    horizon: int
    horizon_unit: HorizonUnit
    mode: ShockMode
    plausibility_tier: PlausibilityTier
    baseline_prediction: float
    scenario_prediction: float
    absolute_difference: float
    percentage_difference: float | None
    percentage_note: str | None = None
    baseline_clipped: bool = False
    scenario_clipped: bool = False
    baseline_features: dict[str, float | None] = Field(default_factory=dict)
    changed_features: list[ChangedFeatureItem]
    warnings: list[ScenarioWarning]
    xai_comparison: ScenarioXAIComparison | None = None
    provenance: ScenarioProvenance
    limitations: list[str]


class ScenarioVariantSpec(BaseModel):
    """Named scenario variant evaluated against a shared baseline."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=64)
    mode: ShockMode = "origin_only"
    perturbations: list[PerturbationSpec] = Field(default_factory=list, max_length=16)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Scenario variant name must not be blank.")
        return s


class ScenarioCompareRequest(BaseModel):
    """Request to compare 1-4 named scenarios against an identical shared baseline."""

    model_config = ConfigDict(extra="forbid")

    domain: str = Field(..., min_length=1, max_length=64)
    entity_id: str = Field(..., min_length=1, max_length=64)
    horizon: int = Field(..., ge=1, le=168)
    pollutant: str | None = Field(default=None, max_length=16)
    model_name: str | None = Field(default=None, max_length=64)
    origin_timestamp_utc: str | None = Field(default=None, max_length=64)
    include_xai: bool = False
    scenarios: list[ScenarioVariantSpec] = Field(..., min_length=1, max_length=4)


class ScenarioComparisonItem(BaseModel):
    """Single named scenario result within a shared-baseline comparison."""

    name: str
    result: ScenarioResult


class ScenarioCompareResult(BaseModel):
    """Structured result comparing multiple variants against one shared baseline."""

    estimation_type: Literal["MODEL_BASED_SENSITIVITY_ESTIMATE"] = "MODEL_BASED_SENSITIVITY_ESTIMATE"
    domain: ScenarioDomain
    city_label: str
    data_type: str
    unit: str
    horizon: int
    horizon_unit: HorizonUnit
    baseline_prediction: float
    baseline_features: dict[str, float | None]
    provenance: ScenarioProvenance
    comparisons: list[ScenarioComparisonItem]
    limitations: list[str]
