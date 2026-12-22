"""Typed Pydantic v2 domain models for Module 2 Exploratory Data Intelligence (EDI)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import pandas as pd
from pydantic import BaseModel, Field

from urbanpulse.common.provenance import DataType


class DatasetScope(StrEnum):
    """Explicit allowlisted warehouse scopes supported by the Module 2 EDA engine."""

    PILOT_JAN_2025 = "pilot_jan_2025"
    FULL_YEAR_2024 = "full_year_2024"
    CAMS_JAN_2025 = "cams_jan_2025"
    H3_RES7 = "h3_res7"
    H3_RES8 = "h3_res8"
    WARDS = "wards"


class DatasetProvenance(BaseModel):
    """Explicit provenance, coverage, and caveat metadata attached to every EDA output."""

    dataset_id: str
    dataset_scope: DatasetScope
    warehouse_view: str
    data_type: DataType
    availability_status: str
    source: str
    city_id: str = "kolkata"
    row_count: int
    distinct_timestamps: int | None = None
    temporal_coverage_start: str | None = None
    temporal_coverage_end: str | None = None
    available_variables: list[str] = Field(default_factory=list)
    units: dict[str, str] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)


class DiagnosticMessage(BaseModel):
    """Data-driven statistical warning or analytical note derived from computed metrics."""

    code: str
    severity: str  # info | warning
    message: str


class DescriptiveStats(BaseModel):
    """Comprehensive univariate descriptive statistics for a numeric variable."""

    variable: str
    unit: str | None = None
    total_count: int
    valid_count: int
    missing_count: int
    missing_pct: float
    mean: float | None = None
    median: float | None = None
    variance: float | None = None
    std: float | None = None
    min: float | None = None
    max: float | None = None
    q1: float | None = None
    q3: float | None = None
    iqr: float | None = None
    percentiles: dict[str, float | None] = Field(default_factory=dict)
    skewness: float | None = None
    excess_kurtosis: float | None = None
    is_constant: bool = False
    zero_fraction: float | None = None
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class CircularStats(BaseModel):
    """Circular statistics for directional variables (e.g., wind_direction_10m in degrees)."""

    variable: str
    unit: str = "°"
    total_count: int
    valid_count: int
    missing_count: int
    missing_pct: float
    circular_mean_deg: float | None = None
    resultant_length: float | None = None
    circular_std_rad: float | None = None
    mean_direction_defined: bool = False
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class HistogramResult(BaseModel):
    """Histogram bin edges, counts, and bin-selection metadata."""

    variable: str
    method: str
    bin_count: int
    bin_edges: list[float] = Field(default_factory=list)
    counts: list[int] = Field(default_factory=list)
    suppressed: bool = False
    suppression_reason: str | None = None


class KdeResult(BaseModel):
    """Gaussian Kernel Density Estimation points or explicit suppression reason."""

    variable: str
    x: list[float] = Field(default_factory=list)
    density: list[float] = Field(default_factory=list)
    suppressed: bool = False
    suppression_reason: str | None = None


class ColumnMissingness(BaseModel):
    """Per-column completeness breakdown."""

    column: str
    dtype: str
    total_count: int
    valid_count: int
    missing_count: int
    missing_pct: float


class MissingnessReport(BaseModel):
    """Dataset-level and column-level missing-data summary."""

    total_rows: int
    total_columns: int
    total_cells: int
    valid_cells: int
    missing_cells: int
    overall_completeness_pct: float
    overall_missing_pct: float
    columns_with_missing: int
    columns: list[ColumnMissingness] = Field(default_factory=list)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


@dataclass
class LoadedDataset:
    """Container pairing a loaded DataFrame with its verified DatasetProvenance."""

    df: pd.DataFrame
    provenance: DatasetProvenance


class IqrOutlierBounds(BaseModel):
    """Tukey IQR outlier fences and counts (flagged for review, not labeled errors)."""

    lower_fence: float | None = None
    upper_fence: float | None = None
    below_lower_count: int = 0
    above_upper_count: int = 0
    total_flagged_count: int = 0
    flagged_pct: float = 0.0
    note: str = (
        "Statistical outliers may reflect genuine urban or meteorological extremes "
        "rather than corrupted records."
    )


class UnivariateAnalysisResult(BaseModel):
    """Complete univariate exploratory analysis payload for one variable."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    variable: str
    unit: str | None = None
    descriptive: DescriptiveStats
    circular: CircularStats | None = None
    histogram: HistogramResult
    kde: KdeResult
    iqr_outliers: IqrOutlierBounds
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class ScatterPayload(BaseModel):
    """Deterministic scatterplot payload with explicit downsampling disclosure."""

    total_valid_pairs: int
    displayed_pairs: int
    downsampled: bool
    sampling_method: str
    points: list[dict[str, float]] = Field(default_factory=list)


class BivariateAnalysisResult(BaseModel):
    """Bivariate correlation, CI, scatter payload, and non-causal diagnostics."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    x_variable: str
    y_variable: str
    x_unit: str | None = None
    y_unit: str | None = None
    sample_size: int
    dropped_missing_pairs: int
    pearson_r: float | None = None
    pearson_p_value: float | None = None
    pearson_ci_95_low: float | None = None
    pearson_ci_95_high: float | None = None
    spearman_rho: float | None = None
    spearman_p_value: float | None = None
    ols_slope: float | None = None
    ols_intercept: float | None = None
    interpretation: str
    scatter: ScatterPayload
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class CorrelationMatrixResult(BaseModel):
    """Pairwise Pearson or Spearman correlation matrix with per-pair sample counts."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    method: str
    variables: list[str] = Field(default_factory=list)
    excluded_variables: dict[str, str] = Field(default_factory=dict)
    matrix: list[list[float | None]] = Field(default_factory=list)
    sample_counts: list[list[int]] = Field(default_factory=list)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class VifItem(BaseModel):
    """Variance Inflation Factor diagnostic for a single predictor."""

    variable: str
    vif: float | None = None
    severity: str  # LOW | MODERATE | HIGH | PERFECT_COLLINEARITY
    note: str


class VifResult(BaseModel):
    """Multicollinearity (VIF) summary over complete-case standardized predictors."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    sample_size_used: int
    rows_dropped_missing: int
    included_variables: list[str] = Field(default_factory=list)
    excluded_variables: dict[str, str] = Field(default_factory=dict)
    items: list[VifItem] = Field(default_factory=list)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class PcaResult(BaseModel):
    """Standardized Principal Component Analysis result (complete-case, deterministic)."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    standardized: bool = True
    sample_size_used: int
    rows_dropped_missing: int
    included_variables: list[str] = Field(default_factory=list)
    excluded_variables: dict[str, str] = Field(default_factory=dict)
    n_components: int = 0
    explained_variance_ratio: list[float] = Field(default_factory=list)
    cumulative_explained_variance: list[float] = Field(default_factory=list)
    loadings: dict[str, list[float]] = Field(default_factory=dict)
    scores_total: int = 0
    scores_displayed: int = 0
    scores_downsampled: bool = False
    scores: list[dict[str, float]] = Field(default_factory=list)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# M2.4 — Temporal Exploratory Intelligence Models
# ---------------------------------------------------------------------------


class TemporalQualityReport(BaseModel):
    """Timestamp integrity, cadence gap detection, and missingness audit."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    variable: str
    timezone: str = "Asia/Kolkata"
    total_rows: int
    valid_value_count: int
    missing_value_count: int
    missing_value_pct: float
    invalid_timestamp_count: int = 0
    duplicate_timestamp_count: int = 0
    is_monotonic_increasing: bool = True
    expected_hourly_slots: int = 0
    observed_unique_timestamps: int = 0
    missing_hourly_intervals: int = 0
    hourly_coverage_pct: float = 0.0
    temporal_coverage_start: str | None = None
    temporal_coverage_end: str | None = None
    missing_interval_samples: list[str] = Field(default_factory=list)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class HourlyProfileBin(BaseModel):
    """Distribution summary for one hour of the day (0..23 in local time)."""

    hour: int
    valid_count: int
    expected_days: int
    missing_count: int
    mean: float | None = None
    median: float | None = None
    min: float | None = None
    max: float | None = None
    std: float | None = None
    p10: float | None = None
    p90: float | None = None


class DiurnalProfileResult(BaseModel):
    """24-hour diurnal cycle profile with peak/trough and incomplete-day tracking."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    variable: str
    unit: str | None = None
    timezone: str = "Asia/Kolkata"
    sample_count: int
    missing_count: int
    missing_pct: float
    temporal_coverage_start: str | None = None
    temporal_coverage_end: str | None = None
    bins: list[HourlyProfileBin] = Field(default_factory=list)
    peak_hour: int | None = None
    peak_mean: float | None = None
    trough_hour: int | None = None
    trough_mean: float | None = None
    diurnal_amplitude: float | None = None
    incomplete_days_count: int = 0
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class DailyAggregateRow(BaseModel):
    """Daily aggregated summary with explicit missing-hour accounting."""

    date: str
    expected_hours: int = 24
    valid_count: int
    missing_hours: int
    missing_pct: float
    is_complete: bool
    mean: float | None = None
    median: float | None = None
    min: float | None = None
    max: float | None = None
    std: float | None = None
    sum_value: float | None = None


class DailyAggregationResult(BaseModel):
    """Daily time-series aggregation preserving incomplete-day distinctions."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    variable: str
    unit: str | None = None
    timezone: str = "Asia/Kolkata"
    sample_count: int
    missing_count: int
    missing_pct: float
    temporal_coverage_start: str | None = None
    temporal_coverage_end: str | None = None
    total_days: int
    complete_days: int
    incomplete_days: int
    rows: list[DailyAggregateRow] = Field(default_factory=list)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class MonthlyAggregateRow(BaseModel):
    """Monthly aggregated summary with leap-year aware expected-hour checks."""

    year: int
    month: int
    year_month: str
    days_in_month: int
    is_leap_february: bool = False
    expected_hours: int
    valid_count: int
    missing_hours: int
    missing_pct: float
    is_complete: bool
    mean: float | None = None
    median: float | None = None
    min: float | None = None
    max: float | None = None
    std: float | None = None
    sum_value: float | None = None
    mom_mean_change: float | None = None


class MonthlyAggregationResult(BaseModel):
    """Monthly aggregation preserving incomplete-month warnings and MoM variation."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    variable: str
    unit: str | None = None
    timezone: str = "Asia/Kolkata"
    sample_count: int
    missing_count: int
    missing_pct: float
    temporal_coverage_start: str | None = None
    temporal_coverage_end: str | None = None
    total_months: int
    complete_months: int
    incomplete_months: int
    month_to_month_mean_std: float | None = None
    rows: list[MonthlyAggregateRow] = Field(default_factory=list)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class SeasonSummaryRow(BaseModel):
    """Kolkata IMD meteorological season summary with 95% CI and missingness."""

    season: str
    months: list[int]
    expected_hours: int
    valid_count: int
    missing_hours: int
    missing_pct: float
    mean: float | None = None
    median: float | None = None
    std: float | None = None
    min: float | None = None
    max: float | None = None
    ci_95_low: float | None = None
    ci_95_high: float | None = None


class SeasonalComparisonResult(BaseModel):
    """Seasonal comparison across Kolkata seasons (suppressed on single-month pilots)."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    variable: str
    unit: str | None = None
    timezone: str = "Asia/Kolkata"
    supported: bool
    suppression_reason: str | None = None
    sample_count: int
    missing_count: int
    missing_pct: float
    temporal_coverage_start: str | None = None
    temporal_coverage_end: str | None = None
    seasons: list[SeasonSummaryRow] = Field(default_factory=list)
    kruskal_wallis_h: float | None = None
    kruskal_wallis_p: float | None = None
    highest_mean_season: str | None = None
    lowest_mean_season: str | None = None
    seasonal_range: float | None = None
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class AcfLagPoint(BaseModel):
    """Exact-lag autocorrelation value and pair count for one hourly lag."""

    lag: int
    label: str
    acf: float | None = None
    pair_count: int
    ci_95_upper: float | None = None
    ci_95_lower: float | None = None


class AcfResult(BaseModel):
    """Gap-aware hourly autocorrelation profile (lags 1..max_lag) with dependence caveats."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    variable: str
    unit: str | None = None
    timezone: str = "Asia/Kolkata"
    sample_count: int
    missing_count: int
    missing_pct: float
    temporal_coverage_start: str | None = None
    temporal_coverage_end: str | None = None
    max_lag: int
    confidence_bound_method: str = "white_noise_approx_1.96_over_sqrt_pair_count"
    lags: list[AcfLagPoint] = Field(default_factory=list)
    strongest_lag: int | None = None
    strongest_acf: float | None = None
    lag_1_acf: float | None = None
    lag_24_acf: float | None = None
    interpretation: str
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class WeekdayWeekendGroupStats(BaseModel):
    """Summary statistics for either weekday (Mon–Fri) or weekend (Sat–Sun) hours."""

    group: str
    valid_count: int
    missing_count: int
    mean: float | None = None
    median: float | None = None
    std: float | None = None
    ci_95_low: float | None = None
    ci_95_high: float | None = None


class WeekdayWeekendResult(BaseModel):
    """Weekday vs. weekend comparison with Welch t, Mann-Whitney U, and effect sizes."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    variable: str
    unit: str | None = None
    timezone: str = "Asia/Kolkata"
    sample_count: int
    missing_count: int
    missing_pct: float
    temporal_coverage_start: str | None = None
    temporal_coverage_end: str | None = None
    weekday: WeekdayWeekendGroupStats
    weekend: WeekdayWeekendGroupStats
    mean_difference: float | None = None
    median_difference: float | None = None
    diff_ci_95_low: float | None = None
    diff_ci_95_high: float | None = None
    welch_t_stat: float | None = None
    welch_p_value: float | None = None
    mann_whitney_u: float | None = None
    mann_whitney_p_value: float | None = None
    cohens_d: float | None = None
    rank_biserial_r: float | None = None
    interpretation: str
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# M2.5 — Geospatial Exploratory Data Intelligence Models
# ---------------------------------------------------------------------------


class SpatialValidationReport(BaseModel):
    """Geometry validity, CRS, duplicate, coverage, and intersection integrity audit."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    feature_count: int
    crs_epsg: str | None = None
    expected_crs: str = "EPSG:4326"
    crs_is_expected: bool = False
    geometry_types: dict[str, int] = Field(default_factory=dict)
    valid_geometry_count: int = 0
    invalid_geometry_count: int = 0
    empty_geometry_count: int = 0
    null_geometry_count: int = 0
    invalid_feature_ids: list[str] = Field(default_factory=list)
    duplicate_geometry_count: int = 0
    repaired_geometry_count: int = 0
    total_area_km2: float | None = None
    min_area_km2: float | None = None
    max_area_km2: float | None = None
    bbox: dict[str, float] | None = None
    intersection_integrity: dict[str, int | float | bool] | None = None
    column_missing_counts: dict[str, int] = Field(default_factory=dict)
    unavailable_columns: list[str] = Field(default_factory=list)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class WardTerrainRecord(BaseModel):
    """Raster-derived terrain summary and coverage metrics for one KMC ward."""

    ward_id: str
    area_km2: float
    elevation_mean_m: float | None = None
    elevation_median_m: float | None = None
    elevation_min_m: float | None = None
    elevation_max_m: float | None = None
    elevation_std_m: float | None = None
    elevation_valid_pixels: int = 0
    elevation_coverage_pct: float = 0.0
    slope_mean_deg: float | None = None
    slope_median_deg: float | None = None
    slope_min_deg: float | None = None
    slope_max_deg: float | None = None
    slope_std_deg: float | None = None
    slope_valid_pixels: int = 0
    slope_coverage_pct: float = 0.0
    terrain_data_available: bool = False


class WardSpatialSummaryResult(BaseModel):
    """Ward-level descriptive spatial statistics across area, elevation, and slope."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    ward_count: int
    total_area_km2: float
    elevation_available_wards: int
    elevation_coverage_pct: float
    slope_available_wards: int
    slope_coverage_pct: float
    area_stats: DescriptiveStats | None = None
    elevation_mean_stats: DescriptiveStats | None = None
    elevation_median_stats: DescriptiveStats | None = None
    slope_mean_stats: DescriptiveStats | None = None
    lowest_elevation_wards: list[WardTerrainRecord] = Field(default_factory=list)
    highest_elevation_wards: list[WardTerrainRecord] = Field(default_factory=list)
    steepest_slope_wards: list[WardTerrainRecord] = Field(default_factory=list)
    unavailable_domains: list[str] = Field(default_factory=list)
    records: list[WardTerrainRecord] = Field(default_factory=list)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class H3SpatialSummaryResult(BaseModel):
    """H3 resolution-level spatial distribution, multi-ward overlap, and NULL preservation."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    resolution: int
    cell_count: int
    total_area_km2: float
    ward_intersecting_cells: int
    single_ward_cells: int
    multi_ward_cells: int
    zero_ward_cells: int
    multi_ward_pct_of_intersecting: float
    max_wards_per_cell: int
    mean_wards_per_intersecting_cell: float | None = None
    intersection_row_count: int | None = None
    elevation_valid_cells: int
    elevation_missing_cells: int
    elevation_coverage_pct: float
    slope_valid_cells: int
    slope_missing_cells: int
    slope_coverage_pct: float
    road_length_null_cells: int
    waterway_length_null_cells: int
    elevation_stats: DescriptiveStats | None = None
    slope_stats: DescriptiveStats | None = None
    area_stats: DescriptiveStats | None = None
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class H3ResolutionComparisonResult(BaseModel):
    """Cross-resolution comparison between Kolkata H3 Res 7 and Res 8 spatial grids."""

    res7: H3SpatialSummaryResult
    res8: H3SpatialSummaryResult
    cell_count_ratio_r8_to_r7: float | None = None
    mean_cell_area_ratio_r7_to_r8: float | None = None
    multi_ward_pct_delta: float | None = None
    elevation_mean_diff_m: float | None = None
    elevation_std_diff_m: float | None = None
    slope_mean_diff_deg: float | None = None
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class MoransIResult(BaseModel):
    """Global Moran's I spatial autocorrelation with deterministic permutation inference."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    variable: str
    unit: str | None = None
    weights_type: str  # queen_contiguity | h3_k1_ring
    weight_normalization: str = "row_standardized"
    computed: bool
    suppression_reason: str | None = None
    total_units: int
    valid_units: int
    coverage_pct: float
    connected_units: int = 0
    isolated_units: int = 0
    total_neighbor_links: int = 0
    mean_neighbors: float | None = None
    morans_i: float | None = None
    expected_i: float | None = None
    permutations: int = 999
    random_seed: int = 42
    pseudo_p_value: float | None = None
    z_score_perm: float | None = None
    clustering_pattern: str | None = None
    interpretation: str
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class SpatialRelationshipItem(BaseModel):
    """Pairwise Pearson and Spearman correlation between two spatial attributes."""

    x_variable: str
    y_variable: str
    x_unit: str | None = None
    y_unit: str | None = None
    valid_pairs: int
    dropped_missing_pairs: int
    pearson_r: float | None = None
    pearson_p_value: float | None = None
    spearman_rho: float | None = None
    spearman_p_value: float | None = None
    note: str


class SpatialRelationshipsResult(BaseModel):
    """Collection of spatial variable correlations with NULL preservation and caveats."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    relationships: list[SpatialRelationshipItem] = Field(default_factory=list)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# M2.6 — Anomaly Detection & Data Quality Intelligence Models
# ---------------------------------------------------------------------------


class AnomalyMethodSummary(BaseModel):
    """Summary of one statistical anomaly detection method and its applicability."""

    method: str  # tukey_iqr | z_score | modified_z_mad
    applicable: bool
    suppression_reason: str | None = None
    threshold_description: str
    lower_bound: float | None = None
    upper_bound: float | None = None
    flagged_count: int = 0
    flagged_pct: float = 0.0


class AnomalyRecord(BaseModel):
    """Explainable record for one flagged statistical anomaly (never labeled corrupted)."""

    label: str = "Statistical Anomaly (Inspect)"
    dataset_scope: DatasetScope
    provenance_data_type: DataType
    variable: str
    unit: str | None = None
    record_index: int
    timestamp: str | None = None
    spatial_id: str | None = None
    observed_value: float
    direction: str  # HIGH | LOW
    flagged_by_methods: list[str] = Field(default_factory=list)
    method_count: int
    is_consensus: bool
    z_score: float | None = None
    modified_z_score: float | None = None
    deviation_from_median: float | None = None
    iqr_distance_beyond_fence: float | None = None
    thresholds_crossed: dict[str, str] = Field(default_factory=dict)
    explanation: str


class AnomalyTemporalBucket(BaseModel):
    """Temporal frequency bucket of flagged anomalies."""

    period: str
    total_flagged: int
    consensus_flagged: int


class AnomalyDetectionResult(BaseModel):
    """Multi-method statistical anomaly analysis with consensus flagging and caveats."""

    dataset_scope: DatasetScope
    provenance: DatasetProvenance
    variable: str
    unit: str | None = None
    label: str = "Statistical Anomaly (Inspect)"
    total_rows: int
    valid_count: int
    missing_count: int
    missing_pct: float
    median: float | None = None
    mean: float | None = None
    std: float | None = None
    mad: float | None = None
    skewness: float | None = None
    iqr_multiplier: float = 1.5
    z_threshold: float = 3.0
    mad_threshold: float = 3.5
    min_consensus_methods: int = 2
    applicable_method_count: int = 0
    methods: list[AnomalyMethodSummary] = Field(default_factory=list)
    any_method_flagged_count: int = 0
    any_method_flagged_pct: float = 0.0
    consensus_flagged_count: int = 0
    consensus_flagged_pct: float = 0.0
    consensus_possible: bool = False
    temporal_distribution: list[AnomalyTemporalBucket] = Field(default_factory=list)
    anomalies: list[AnomalyRecord] = Field(default_factory=list)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class VariableQualityProfile(BaseModel):
    """Column-level completeness, degeneracy, and physical range audit."""

    column: str
    dtype: str
    total_count: int
    valid_count: int
    missing_count: int
    missing_pct: float
    completeness_pct: float
    is_all_null: bool = False
    is_constant: bool = False
    is_near_constant: bool = False
    dominant_value_pct: float | None = None
    out_of_range_count: int = 0
    expected_range_rule: str | None = None
    notes: list[str] = Field(default_factory=list)


class DatasetQualityIntelligence(BaseModel):
    """Unified analytical data quality profile for one dataset or warehouse scope."""

    dataset_id: str
    dataset_scope: DatasetScope | None = None
    dataset_name: str
    source: str
    data_type: DataType
    availability_status: str
    row_count: int
    duplicate_row_count: int | None = None
    overall_completeness_pct: float | None = None
    registry_quality_score: float | None = None
    freshness_utc: str | None = None
    dataset_age_hours: float | None = None
    temporal_coverage_start: str | None = None
    temporal_coverage_end: str | None = None
    temporal_integrity: TemporalQualityReport | None = None
    spatial_integrity: SpatialValidationReport | None = None
    constant_columns: list[str] = Field(default_factory=list)
    near_constant_columns: list[str] = Field(default_factory=list)
    unavailable_null_columns: list[str] = Field(default_factory=list)
    range_violation_total: int = 0
    variables: list[VariableQualityProfile] = Field(default_factory=list)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)


class WarehouseQualityIntelligenceReport(BaseModel):
    """Cross-warehouse data quality intelligence summary integrating M1–M2.5 metadata."""

    generated_at_utc: str
    total_datasets: int
    available_count: int
    partially_available_count: int
    pending_credentials_count: int
    unavailable_count: int
    datasets: list[DatasetQualityIntelligence] = Field(default_factory=list)
    diagnostics: list[DiagnosticMessage] = Field(default_factory=list)
