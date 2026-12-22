export type EdaScope =
  | 'pilot_jan_2025'
  | 'full_year_2024'
  | 'cams_jan_2025'
  | 'wards'
  | 'h3_res7'
  | 'h3_res8';

export type TemporalScope = 'pilot_jan_2025' | 'full_year_2024' | 'cams_jan_2025';
export type SpatialLevel = 'wards' | 'h3_res7' | 'h3_res8';
export type DataType = 'REAL_OBSERVED' | 'HISTORICAL' | 'MODEL_PREDICTED' | 'SIMULATED' | 'BENCHMARK_CITY';

export interface DiagnosticMessage {
  code: string;
  severity: 'info' | 'warning' | string;
  message: string;
}

export interface DatasetProvenance {
  dataset_id: string;
  dataset_scope: EdaScope;
  warehouse_view: string;
  data_type: DataType;
  availability_status: string;
  source: string;
  city_id: string;
  row_count: number;
  distinct_timestamps: number | null;
  temporal_coverage_start: string | null;
  temporal_coverage_end: string | null;
  available_variables: string[];
  units: Record<string, string>;
  limitations: string[];
  caveats: string[];
}

export interface EdaScopeInfo {
  scope: EdaScope;
  dataset_id: string;
  data_type: DataType;
  availability_status: string;
  source: string;
  row_count: number;
  distinct_timestamps: number | null;
  temporal_coverage_start: string | null;
  temporal_coverage_end: string | null;
  available_variables: string[];
  units: Record<string, string>;
  supports_temporal: boolean;
  supports_seasonal: boolean;
  supports_spatial: boolean;
  limitations: string[];
  caveats: string[];
}

export interface EdaPaginationMeta {
  offset: number;
  limit: number;
  total: number;
  returned: number;
}

export interface EdaOverviewResponse {
  city_id: string;
  selected_weather_scope: EdaScope;
  scopes: EdaScopeInfo[];
  unavailable_domains: Array<{
    domain: string;
    dataset_id: string;
    status: string;
    reason: string;
  }>;
  highlights: Record<string, string | number | null>;
  cache_stats: Record<string, unknown>;
  diagnostics: DiagnosticMessage[];
}

export interface DescriptiveStats {
  variable: string;
  unit: string | null;
  total_count: number;
  valid_count: number;
  missing_count: number;
  missing_pct: number;
  mean: number | null;
  median: number | null;
  variance: number | null;
  std: number | null;
  min: number | null;
  max: number | null;
  q1: number | null;
  q3: number | null;
  iqr: number | null;
  percentiles: Record<string, number | null>;
  skewness: number | null;
  excess_kurtosis: number | null;
  is_constant: boolean;
  zero_fraction: number | null;
  diagnostics: DiagnosticMessage[];
}

export interface CircularStats {
  variable: string;
  unit: string;
  total_count: number;
  valid_count: number;
  missing_count: number;
  missing_pct: number;
  circular_mean_deg: number | null;
  resultant_length: number | null;
  circular_std_rad: number | null;
  mean_direction_defined: boolean;
  diagnostics: DiagnosticMessage[];
}

export interface HistogramResult {
  variable: string;
  method: string;
  bin_count: number;
  bin_edges: number[];
  counts: number[];
  suppressed: boolean;
  suppression_reason: string | null;
}

export interface KdeResult {
  variable: string;
  x: number[];
  density: number[];
  suppressed: boolean;
  suppression_reason: string | null;
}

export interface IqrOutlierBounds {
  lower_fence: number | null;
  upper_fence: number | null;
  below_lower_count: number;
  above_upper_count: number;
  total_flagged_count: number;
  flagged_pct: number;
  note: string;
}

export interface UnivariateAnalysisResult {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  variable: string;
  unit: string | null;
  descriptive: DescriptiveStats;
  circular: CircularStats | null;
  histogram: HistogramResult;
  kde: KdeResult;
  iqr_outliers: IqrOutlierBounds;
  diagnostics: DiagnosticMessage[];
}

export interface ScatterPayload {
  total_valid_pairs: number;
  displayed_pairs: number;
  downsampled: boolean;
  sampling_method: string;
  points: Array<{ x: number; y: number }>;
}

export interface BivariateAnalysisResult {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  x_variable: string;
  y_variable: string;
  x_unit: string | null;
  y_unit: string | null;
  sample_size: number;
  dropped_missing_pairs: number;
  pearson_r: number | null;
  pearson_p_value: number | null;
  pearson_ci_95_low: number | null;
  pearson_ci_95_high: number | null;
  spearman_rho: number | null;
  spearman_p_value: number | null;
  ols_slope: number | null;
  ols_intercept: number | null;
  interpretation: string;
  scatter: ScatterPayload;
  diagnostics: DiagnosticMessage[];
}

export interface CorrelationMatrixResult {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  method: string;
  variables: string[];
  excluded_variables: Record<string, string>;
  matrix: Array<Array<number | null>>;
  sample_counts: number[][];
  diagnostics: DiagnosticMessage[];
}

export interface VifItem {
  variable: string;
  vif: number | null;
  severity: string;
  note: string;
}

export interface VifResult {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  sample_size_used: number;
  rows_dropped_missing: number;
  included_variables: string[];
  excluded_variables: Record<string, string>;
  items: VifItem[];
  diagnostics: DiagnosticMessage[];
}

export interface PcaResult {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  standardized: boolean;
  sample_size_used: number;
  rows_dropped_missing: number;
  included_variables: string[];
  excluded_variables: Record<string, string>;
  n_components: number;
  explained_variance_ratio: number[];
  cumulative_explained_variance: number[];
  loadings: Record<string, number[]>;
  scores_total: number;
  scores_displayed: number;
  scores_downsampled: boolean;
  scores: Array<Record<string, number>>;
  diagnostics: DiagnosticMessage[];
}

export interface EdaMultivariateResponse {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  correlation_matrix: CorrelationMatrixResult;
  vif: VifResult | null;
  pca: PcaResult | null;
}

export interface TemporalQualityReport {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  variable: string;
  timezone: string;
  total_rows: number;
  valid_value_count: number;
  missing_value_count: number;
  missing_value_pct: number;
  invalid_timestamp_count: number;
  duplicate_timestamp_count: number;
  is_monotonic_increasing: boolean;
  expected_hourly_slots: number;
  observed_unique_timestamps: number;
  missing_hourly_intervals: number;
  hourly_coverage_pct: number;
  temporal_coverage_start: string | null;
  temporal_coverage_end: string | null;
  missing_interval_samples: string[];
  diagnostics: DiagnosticMessage[];
}

export interface HourlyProfileBin {
  hour: number;
  valid_count: number;
  expected_days: number;
  missing_count: number;
  mean: number | null;
  median: number | null;
  min: number | null;
  max: number | null;
  std: number | null;
  p10: number | null;
  p90: number | null;
}

export interface DiurnalProfileResult {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  variable: string;
  unit: string | null;
  timezone: string;
  sample_count: number;
  missing_count: number;
  missing_pct: number;
  bins: HourlyProfileBin[];
  peak_hour: number | null;
  peak_mean: number | null;
  trough_hour: number | null;
  trough_mean: number | null;
  diurnal_amplitude: number | null;
  incomplete_days_count: number;
  diagnostics: DiagnosticMessage[];
}

export interface DailyAggregateRow {
  date: string;
  expected_hours: number;
  valid_count: number;
  missing_hours: number;
  missing_pct: number;
  is_complete: boolean;
  mean: number | null;
  median: number | null;
  min: number | null;
  max: number | null;
  std: number | null;
  sum_value: number | null;
}

export interface DailyAggregationResult {
  dataset_scope: EdaScope;
  variable: string;
  unit: string | null;
  total_days: number;
  complete_days: number;
  incomplete_days: number;
  rows: DailyAggregateRow[];
  diagnostics: DiagnosticMessage[];
}

export interface MonthlyAggregateRow {
  year: number;
  month: number;
  year_month: string;
  days_in_month: number;
  is_leap_february: boolean;
  expected_hours: number;
  valid_count: number;
  missing_hours: number;
  missing_pct: number;
  is_complete: boolean;
  mean: number | null;
  median: number | null;
  min: number | null;
  max: number | null;
  std: number | null;
  sum_value: number | null;
  mom_mean_change: number | null;
}

export interface MonthlyAggregationResult {
  dataset_scope: EdaScope;
  variable: string;
  unit: string | null;
  total_months: number;
  complete_months: number;
  incomplete_months: number;
  month_to_month_mean_std: number | null;
  rows: MonthlyAggregateRow[];
  diagnostics: DiagnosticMessage[];
}

export interface SeasonSummaryRow {
  season: string;
  months: number[];
  expected_hours: number;
  valid_count: number;
  missing_hours: number;
  missing_pct: number;
  mean: number | null;
  median: number | null;
  std: number | null;
  min: number | null;
  max: number | null;
  ci_95_low: number | null;
  ci_95_high: number | null;
}

export interface SeasonalComparisonResult {
  dataset_scope: EdaScope;
  variable: string;
  unit: string | null;
  supported: boolean;
  suppression_reason: string | null;
  seasons: SeasonSummaryRow[];
  kruskal_wallis_h: number | null;
  kruskal_wallis_p: number | null;
  highest_mean_season: string | null;
  lowest_mean_season: string | null;
  seasonal_range: number | null;
  diagnostics: DiagnosticMessage[];
}

export interface AcfLagPoint {
  lag: number;
  label: string;
  acf: number | null;
  pair_count: number;
  ci_95_upper: number | null;
  ci_95_lower: number | null;
}

export interface AcfResult {
  dataset_scope: EdaScope;
  variable: string;
  max_lag: number;
  confidence_bound_method: string;
  lags: AcfLagPoint[];
  strongest_lag: number | null;
  strongest_acf: number | null;
  lag_1_acf: number | null;
  lag_24_acf: number | null;
  interpretation: string;
  diagnostics: DiagnosticMessage[];
}

export interface WeekdayWeekendGroupStats {
  group: string;
  valid_count: number;
  missing_count: number;
  mean: number | null;
  median: number | null;
  std: number | null;
  ci_95_low: number | null;
  ci_95_high: number | null;
}

export interface WeekdayWeekendResult {
  dataset_scope: EdaScope;
  variable: string;
  unit: string | null;
  weekday: WeekdayWeekendGroupStats;
  weekend: WeekdayWeekendGroupStats;
  mean_difference: number | null;
  median_difference: number | null;
  diff_ci_95_low: number | null;
  diff_ci_95_high: number | null;
  welch_t_stat: number | null;
  welch_p_value: number | null;
  mann_whitney_u: number | null;
  mann_whitney_p_value: number | null;
  cohens_d: number | null;
  rank_biserial_r: number | null;
  interpretation: string;
  diagnostics: DiagnosticMessage[];
}

export interface EdaTemporalResponse {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  variable: string;
  unit: string | null;
  start_date: string | null;
  end_date: string | null;
  granularity: string;
  quality: TemporalQualityReport;
  diurnal: DiurnalProfileResult;
  daily: DailyAggregationResult | null;
  monthly: MonthlyAggregationResult | null;
  seasonal: SeasonalComparisonResult;
  acf: AcfResult;
  weekday_weekend: WeekdayWeekendResult;
  daily_pagination: EdaPaginationMeta | null;
}

export interface SpatialValidationReport {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  feature_count: number;
  crs_epsg: string | null;
  expected_crs: string;
  crs_is_expected: boolean;
  geometry_types: Record<string, number>;
  valid_geometry_count: number;
  invalid_geometry_count: number;
  empty_geometry_count: number;
  null_geometry_count: number;
  duplicate_geometry_count: number;
  repaired_geometry_count: number;
  total_area_km2: number | null;
  intersection_integrity: Record<string, number | boolean> | null;
  unavailable_columns: string[];
  diagnostics: DiagnosticMessage[];
}

export interface WardTerrainRecord {
  ward_id: string;
  area_km2: number;
  elevation_mean_m: number | null;
  elevation_median_m: number | null;
  elevation_min_m: number | null;
  elevation_max_m: number | null;
  elevation_std_m: number | null;
  elevation_valid_pixels: number;
  elevation_coverage_pct: number;
  slope_mean_deg: number | null;
  slope_median_deg: number | null;
  slope_max_deg: number | null;
  slope_coverage_pct: number;
  terrain_data_available: boolean;
}

export interface WardSpatialSummaryResult {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  ward_count: number;
  total_area_km2: number;
  elevation_available_wards: number;
  elevation_coverage_pct: number;
  slope_available_wards: number;
  slope_coverage_pct: number;
  area_stats: DescriptiveStats | null;
  elevation_mean_stats: DescriptiveStats | null;
  elevation_median_stats: DescriptiveStats | null;
  slope_mean_stats: DescriptiveStats | null;
  lowest_elevation_wards: WardTerrainRecord[];
  highest_elevation_wards: WardTerrainRecord[];
  steepest_slope_wards: WardTerrainRecord[];
  unavailable_domains: string[];
  records: WardTerrainRecord[];
  diagnostics: DiagnosticMessage[];
}

export interface H3SpatialSummaryResult {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  resolution: number;
  cell_count: number;
  total_area_km2: number;
  ward_intersecting_cells: number;
  single_ward_cells: number;
  multi_ward_cells: number;
  zero_ward_cells: number;
  multi_ward_pct_of_intersecting: number;
  max_wards_per_cell: number;
  mean_wards_per_intersecting_cell: number | null;
  intersection_row_count: number | null;
  elevation_valid_cells: number;
  elevation_missing_cells: number;
  elevation_coverage_pct: number;
  slope_valid_cells: number;
  slope_missing_cells: number;
  slope_coverage_pct: number;
  road_length_null_cells: number;
  waterway_length_null_cells: number;
  elevation_stats: DescriptiveStats | null;
  slope_stats: DescriptiveStats | null;
  area_stats: DescriptiveStats | null;
  diagnostics: DiagnosticMessage[];
}

export interface H3ResolutionComparisonResult {
  res7: H3SpatialSummaryResult;
  res8: H3SpatialSummaryResult;
  cell_count_ratio_r8_to_r7: number | null;
  mean_cell_area_ratio_r7_to_r8: number | null;
  multi_ward_pct_delta: number | null;
  elevation_mean_diff_m: number | null;
  elevation_std_diff_m: number | null;
  slope_mean_diff_deg: number | null;
  diagnostics: DiagnosticMessage[];
}

export interface MoransIResult {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  variable: string;
  unit: string | null;
  weights_type: string;
  weight_normalization: string;
  computed: boolean;
  suppression_reason: string | null;
  total_units: number;
  valid_units: number;
  coverage_pct: number;
  connected_units: number;
  isolated_units: number;
  total_neighbor_links: number;
  mean_neighbors: number | null;
  morans_i: number | null;
  expected_i: number | null;
  permutations: number;
  random_seed: number;
  pseudo_p_value: number | null;
  z_score_perm: number | null;
  clustering_pattern: string | null;
  interpretation: string;
  diagnostics: DiagnosticMessage[];
}

export interface SpatialRelationshipItem {
  x_variable: string;
  y_variable: string;
  x_unit: string | null;
  y_unit: string | null;
  valid_pairs: number;
  dropped_missing_pairs: number;
  pearson_r: number | null;
  pearson_p_value: number | null;
  spearman_rho: number | null;
  spearman_p_value: number | null;
  note: string;
}

export interface SpatialRelationshipsResult {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  relationships: SpatialRelationshipItem[];
  diagnostics: DiagnosticMessage[];
}

export interface EdaGeospatialResponse {
  level: SpatialLevel;
  metric: string;
  validation: SpatialValidationReport;
  wards_summary: WardSpatialSummaryResult | null;
  h3_summary: H3SpatialSummaryResult | null;
  h3_comparison: H3ResolutionComparisonResult | null;
  morans_i: MoransIResult | null;
  relationships: SpatialRelationshipsResult;
  records_pagination: EdaPaginationMeta | null;
}

export interface AnomalyMethodSummary {
  method: string;
  applicable: boolean;
  suppression_reason: string | null;
  threshold_description: string;
  lower_bound: number | null;
  upper_bound: number | null;
  flagged_count: number;
  flagged_pct: number;
}

export interface AnomalyRecord {
  label: string;
  dataset_scope: EdaScope;
  provenance_data_type: DataType;
  variable: string;
  unit: string | null;
  record_index: number;
  timestamp: string | null;
  spatial_id: string | null;
  observed_value: number;
  direction: string;
  flagged_by_methods: string[];
  method_count: number;
  is_consensus: boolean;
  z_score: number | null;
  modified_z_score: number | null;
  deviation_from_median: number | null;
  iqr_distance_beyond_fence: number | null;
  thresholds_crossed: Record<string, string>;
  explanation: string;
}

export interface AnomalyTemporalBucket {
  period: string;
  total_flagged: number;
  consensus_flagged: number;
}

export interface AnomalyDetectionResult {
  dataset_scope: EdaScope;
  provenance: DatasetProvenance;
  variable: string;
  unit: string | null;
  label: string;
  total_rows: number;
  valid_count: number;
  missing_count: number;
  missing_pct: number;
  median: number | null;
  mean: number | null;
  std: number | null;
  mad: number | null;
  skewness: number | null;
  iqr_multiplier: number;
  z_threshold: number;
  mad_threshold: number;
  min_consensus_methods: number;
  applicable_method_count: number;
  methods: AnomalyMethodSummary[];
  any_method_flagged_count: number;
  any_method_flagged_pct: number;
  consensus_flagged_count: number;
  consensus_flagged_pct: number;
  consensus_possible: boolean;
  temporal_distribution: AnomalyTemporalBucket[];
  anomalies: AnomalyRecord[];
  diagnostics: DiagnosticMessage[];
}

export interface EdaAnomalyResponse {
  method_filter: string;
  pagination: EdaPaginationMeta;
  result: AnomalyDetectionResult;
}

export interface HypothesisTestCard {
  test_id: string;
  title: string;
  dataset_scope: EdaScope;
  provenance_data_type: DataType;
  variable: string;
  test_name: string;
  null_hypothesis: string;
  sample_sizes: Record<string, number>;
  statistic: number | null;
  p_value: number | null;
  effect_size_name: string | null;
  effect_size: number | null;
  supported: boolean;
  suppression_reason: string | null;
  caveats: string[];
  interpretation: string;
}

export interface EdaHypothesisTestsResponse {
  weather_scope: EdaScope;
  tests: HypothesisTestCard[];
  diagnostics: DiagnosticMessage[];
}

export interface VariableQualityProfile {
  column: string;
  dtype: string;
  total_count: number;
  valid_count: number;
  missing_count: number;
  missing_pct: number;
  completeness_pct: number;
  is_all_null: boolean;
  is_constant: boolean;
  is_near_constant: boolean;
  dominant_value_pct: number | null;
  out_of_range_count: number;
  expected_range_rule: string | null;
  notes: string[];
}

export interface DatasetQualityIntelligence {
  dataset_id: string;
  dataset_scope: EdaScope | null;
  dataset_name: string;
  source: string;
  data_type: DataType;
  availability_status: string;
  row_count: number;
  duplicate_row_count: number | null;
  overall_completeness_pct: number | null;
  registry_quality_score: number | null;
  freshness_utc: string | null;
  dataset_age_hours: number | null;
  temporal_coverage_start: string | null;
  temporal_coverage_end: string | null;
  temporal_integrity: TemporalQualityReport | null;
  spatial_integrity: SpatialValidationReport | null;
  constant_columns: string[];
  near_constant_columns: string[];
  unavailable_null_columns: string[];
  range_violation_total: number;
  variables: VariableQualityProfile[];
  diagnostics: DiagnosticMessage[];
}

export interface WarehouseQualityIntelligenceReport {
  generated_at_utc: string;
  total_datasets: number;
  available_count: number;
  partially_available_count: number;
  pending_credentials_count: number;
  unavailable_count: number;
  datasets: DatasetQualityIntelligence[];
  diagnostics: DiagnosticMessage[];
}
