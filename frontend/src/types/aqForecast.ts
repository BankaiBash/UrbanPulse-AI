export type AQPollutantId = 'pm25' | 'pm10' | 'no2' | 'so2' | 'co' | 'o3';
export type AQHorizonHours = 1 | 3 | 6 | 12;
export type AQModelName = 'ridge' | 'random_forest' | 'hist_gradient_boosting';

export interface AQPaginationMeta {
  total: number;
  offset: number;
  limit: number;
  returned: number;
}

export interface AQOverviewResponse {
  city_id: string;
  city_label: string;
  dataset_id: string;
  data_type: string;
  source_name: string;
  spatial_scale: string;
  openaq_status: string;
  availability_status: string;
  total_clean_long_rows: number;
  total_aligned_rows: number;
  matched_weather_rows: number;
  temporal_start_utc: string | null;
  temporal_end_utc: string | null;
  supported_horizons_hours: number[];
  unsupported_horizons_hours: number[];
  horizon_policy_note: string;
  dataset_sha256: string | null;
  model_version: string | null;
  models_available_count: number;
  caveats: string[];
}

export interface AQPollutantInfo {
  parameter: AQPollutantId;
  unit: string;
  total_rows: number;
  valid_rows: number;
  missing_rows: number;
  missing_pct: number;
  outlier_flagged_rows: number;
  min_value: number | null;
  median_value: number | null;
  max_value: number | null;
  supported_horizons_hours: number[];
  unsupported_horizons_hours: number[];
}

export interface AQPollutantsResponse {
  dataset_id: string;
  data_type: string;
  pollutants: AQPollutantInfo[];
}

export interface AQStationInfo {
  station_id: string;
  station_name: string;
  spatial_scale: string;
  latitude: number;
  longitude: number;
  city_id: string;
  dataset_id: string;
  data_type: string;
}

export interface AQStationsResponse {
  city_id: string;
  dataset_id: string;
  openaq_status: string;
  stations: AQStationInfo[];
  note: string;
}

export interface AQObservationRecord {
  timestamp_utc: string;
  timestamp_local: string;
  station_id: string;
  parameter: string;
  value: number | null;
  unit: string;
  data_type: string;
  quality_flag: string;
  temperature_2m: number | null;
  relative_humidity_2m: number | null;
  wind_speed_10m: number | null;
}

export interface AQObservationsResponse {
  dataset_id: string;
  data_type: string;
  pollutant: string;
  station_id: string;
  unit: string;
  pagination: AQPaginationMeta;
  observations: AQObservationRecord[];
}

export interface AQForecastResponse {
  city_id: string;
  dataset_id: string;
  data_type: string;
  forecast_mode: string;
  station_id: string;
  pollutant: string;
  unit: string;
  horizon_hours: number;
  model_name: string;
  is_val_selected_model: boolean;
  model_version: string;
  artifact_sha256: string;
  origin_timestamp_utc: string;
  target_timestamp_utc: string;
  forecast_generated_at_utc: string;
  current_value: number;
  predicted_value: number;
  actual_value: number | null;
  absolute_error: number | null;
  conformal_80_half_width: number | null;
  conformal_80_lower: number | null;
  conformal_80_upper: number | null;
  notes: string[];
}

export interface AQActualVsPredictedPoint {
  timestamp_utc: string;
  timestamp_local: string;
  station_id: string;
  pollutant: string;
  horizon_hours: number;
  selected_model: string;
  actual_value: number;
  predicted_value: number;
  interval_80_lower: number | null;
  interval_80_upper: number | null;
}

export interface AQActualVsPredictedResponse {
  dataset_id: string;
  data_type: string;
  pollutant: string;
  horizon_hours: number;
  unit: string;
  eval_split: string;
  pagination: AQPaginationMeta;
  points: AQActualVsPredictedPoint[];
}

export interface AQModelMetricRow {
  pollutant: string;
  horizon_hours: number;
  model: string;
  eval_split: string;
  n_samples: number;
  mae: number | null;
  rmse: number | null;
  r2: number | null;
  smape_pct: number | null;
}

export interface AQSelectionSummary {
  pollutant: string;
  horizon_hours: number;
  selected_model: string;
  val_rmse: number;
  test_metrics: {
    n_samples: number;
    mae: number | null;
    rmse: number | null;
    r2: number | null;
    smape_pct: number | null;
  };
  best_baseline_name: string;
  best_baseline_test_rmse: number;
  beats_best_baseline: boolean;
  rmse_improvement_vs_best_baseline_pct: number | null;
  conformal_80_half_width: number | null;
  test_conformal_80_coverage_pct: number | null;
}

export interface AQEvaluationResponse {
  dataset_id: string;
  data_type: string;
  model_version: string;
  selection_criterion: string;
  supported_horizons_hours: number[];
  unsupported_horizons_hours: number[];
  selections: AQSelectionSummary[];
  test_results: AQModelMetricRow[];
  underperformance_findings: string[];
}

export interface AQFeatureImportanceItem {
  feature: string;
  importance: number;
  method: string;
}

export interface AQExplainabilityResponse {
  dataset_id: string;
  data_type: string;
  pollutant: string;
  horizon_hours: number;
  selected_model: string;
  model_version: string;
  top_features: AQFeatureImportanceItem[];
  notes: string[];
}

export interface AQMetadataResponse {
  city_id: string;
  dataset_id: string;
  data_type: string;
  openaq_status: string;
  manifest: Record<string, unknown>;
  model_registry: Record<string, unknown>;
}

export interface AQGroundTruthComparisonRow {
  station_id: string;
  station_name: string;
  station_latitude?: number | null;
  station_longitude?: number | null;
  parameter: string;
  unit: string;
  distance_to_cams_km: number;
  status: string;
  n_matched_hours: number;
  expected_window_hours?: number | null;
  temporal_coverage_pct?: number | null;
  missingness_pct?: number | null;
  mae?: number | null;
  rmse?: number | null;
  bias_cams_minus_station?: number | null;
  pearson_r?: number | null;
  spearman_rho?: number | null;
}

export interface AQGroundTruthTimeseriesPoint {
  timestamp_local: string;
  openaq_value: number;
  cams_value: number;
}

export interface AQGroundTruthValidationResponse {
  classification: string;
  openaq_rows_found: number;
  matched_timeseries_rows: number;
  station_count: number;
  stations_discovered_count: number;
  evaluated_pairs: number;
  evaluated_pollutants: string[];
  unobserved_pollutants: string[];
  cams_grid_coordinate: Record<string, unknown>;
  selected_station_id: string;
  selected_pollutant: string;
  comparisons: AQGroundTruthComparisonRow[];
  retired_stations_without_2025_data: Array<Record<string, unknown>>;
  timeseries: AQGroundTruthTimeseriesPoint[];
  jan_2025_baseline: Record<string, unknown>;
  provenance_note: string;
}
