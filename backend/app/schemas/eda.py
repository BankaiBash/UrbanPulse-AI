"""Typed Pydantic v2 response schemas for /api/v1/eda endpoints (M2.7)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from urbanpulse.common.provenance import DataType
from urbanpulse.eda.models import (
    AcfResult,
    AnomalyDetectionResult,
    BivariateAnalysisResult,
    CorrelationMatrixResult,
    DailyAggregationResult,
    DatasetProvenance,
    DatasetScope,
    DiagnosticMessage,
    DiurnalProfileResult,
    H3ResolutionComparisonResult,
    H3SpatialSummaryResult,
    MonthlyAggregationResult,
    MoransIResult,
    PcaResult,
    SeasonalComparisonResult,
    SpatialRelationshipsResult,
    SpatialValidationReport,
    TemporalQualityReport,
    UnivariateAnalysisResult,
    VifResult,
    WardSpatialSummaryResult,
    WarehouseQualityIntelligenceReport,
    WeekdayWeekendResult,
)


class EdaScopeInfo(BaseModel):
    """Public metadata for one allowlisted EDA dataset scope."""

    scope: DatasetScope
    dataset_id: str
    data_type: DataType
    availability_status: str
    source: str
    row_count: int
    distinct_timestamps: int | None = None
    temporal_coverage_start: str | None = None
    temporal_coverage_end: str | None = None
    available_variables: list[str] = Field(default_factory=list)
    units: dict[str, str] = Field(default_factory=dict)
    supports_temporal: bool
    supports_seasonal: bool
    supports_spatial: bool
    limitations: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)


class EdaPaginationMeta(BaseModel):
    """Pagination metadata for bounded analytical payloads."""

    offset: int
    limit: int
    total: int
    returned: int


class EdaOverviewResponse(BaseModel):
    """High-level Exploratory Data Intelligence overview across scopes and caveats."""

    city_id: str = "kolkata"
    selected_weather_scope: DatasetScope
    scopes: list[EdaScopeInfo] = Field(default_factory=list)
    unavailable_domains: list[dict[str, str]] = Field(default_factory=list)
    highlights: dict[str, Any] = Field(default_factory=dict)
    cache_stats: dict[str, Any] = Field(default_factory=dict)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class EdaMultivariateResponse(BaseModel):
    """Combined correlation matrix, VIF multicollinearity, and standardized PCA response."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    correlation_matrix: CorrelationMatrixResult
    vif: VifResult | None = None
    pca: PcaResult | None = None


class EdaTemporalResponse(BaseModel):
    """Comprehensive temporal exploratory intelligence payload for one variable."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    variable: str
    unit: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    granularity: str
    quality: TemporalQualityReport
    diurnal: DiurnalProfileResult
    daily: DailyAggregationResult | None = None
    monthly: MonthlyAggregationResult | None = None
    seasonal: SeasonalComparisonResult
    acf: AcfResult
    weekday_weekend: WeekdayWeekendResult
    daily_pagination: EdaPaginationMeta | None = None


class EdaGeospatialResponse(BaseModel):
    """Geospatial exploratory intelligence response for KMC wards or H3 Res 7/8."""

    level: str
    metric: str
    validation: SpatialValidationReport
    wards_summary: WardSpatialSummaryResult | None = None
    h3_summary: H3SpatialSummaryResult | None = None
    h3_comparison: H3ResolutionComparisonResult | None = None
    morans_i: MoransIResult | None = None
    relationships: SpatialRelationshipsResult
    records_pagination: EdaPaginationMeta | None = None


class EdaAnomalyResponse(BaseModel):
    """Paginated statistical anomaly detection response preserving provenance and labels."""

    method_filter: str
    pagination: EdaPaginationMeta
    result: AnomalyDetectionResult


class HypothesisTestCard(BaseModel):
    """Structured statistical hypothesis test card with effect size and caveats."""

    test_id: str
    title: str
    dataset_scope: DatasetScope
    provenance_data_type: DataType
    variable: str
    test_name: str
    null_hypothesis: str
    sample_sizes: dict[str, int] = Field(default_factory=dict)
    statistic: float | None = None
    p_value: float | None = None
    effect_size_name: str | None = None
    effect_size: float | None = None
    supported: bool = True
    suppression_reason: str | None = None
    caveats: list[str] = Field(default_factory=list)
    interpretation: str


class EdaHypothesisTestsResponse(BaseModel):
    """Collection of valid statistical hypothesis tests with explicit caveats."""

    weather_scope: DatasetScope
    tests: list[HypothesisTestCard] = Field(default_factory=list)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


__all__ = [
    "BivariateAnalysisResult",
    "EdaAnomalyResponse",
    "EdaGeospatialResponse",
    "EdaHypothesisTestsResponse",
    "EdaMultivariateResponse",
    "EdaOverviewResponse",
    "EdaPaginationMeta",
    "EdaScopeInfo",
    "EdaTemporalResponse",
    "HypothesisTestCard",
    "UnivariateAnalysisResult",
    "WarehouseQualityIntelligenceReport",
]
