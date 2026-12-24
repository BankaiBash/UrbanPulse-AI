export type TrafficHorizon = 15 | 30 | 60;

export type TrafficModelName =
  | 'random_forest'
  | 'hist_gradient_boosting'
  | 'linear_regression'
  | 'persistence'
  | 'historical_average';

export interface TrafficPaginationMeta {
  total: number;
  offset: number;
  limit: number;
  returned: number;
}

export interface TrafficOverviewResponse {
  dataset_id: string;
  display_name: string;
  city_id: string;
  city_label: string;
  data_type: string;
  speed_unit: string;
  availability_status: string;
  is_fixture: boolean;
  sensor_count: number;
  timestamp_count: number;
  total_observations: number;
  missing_observations: number;
  zero_speed_observations: number;
  sampling_interval_minutes: number;
  temporal_coverage_start_utc: string | null;
  temporal_coverage_end_utc: string | null;
  dataset_fingerprint_sha256: string | null;
  models_available_count: number;
  evaluation_available: boolean;
  caveats: string[];
}

export interface TrafficSensorRecord {
  sensor_id: string;
  sensor_index: number;
  latitude: number;
  longitude: number;
  coordinate_valid: boolean;
  city_id: string;
  data_type: string;
}

export interface TrafficSensorsResponse {
  dataset_id: string;
  city_id: string;
  data_type: string;
  availability_status: string;
  pagination: TrafficPaginationMeta;
  sensors: TrafficSensorRecord[];
}

export interface TrafficObservationRecord {
  timestamp_utc: string;
  timestamp_local: string;
  sensor_id: string;
  speed_mph: number | null;
  unit: string;
  is_missing: boolean;
  is_zero_speed: boolean;
}

export interface TrafficObservationsResponse {
  dataset_id: string;
  city_id: string;
  data_type: string;
  speed_unit: string;
  sensor_id: string;
  availability_status: string;
  pagination: TrafficPaginationMeta;
  observations: TrafficObservationRecord[];
}

export interface TrafficForecastRequest {
  dataset_id: string;
  sensor_id: string;
  horizon_minutes: TrafficHorizon;
  model_name: TrafficModelName;
  origin_timestamp_utc?: string | null;
}

export interface TrafficForecastResponse {
  dataset_id: string;
  city_id: string;
  city_label: string;
  data_type: string;
  forecast_mode: 'HISTORICAL_BACKTEST' | 'LIVE_FORECAST';
  sensor_id: string;
  horizon_minutes: number;
  model_name: string;
  model_version: string;
  origin_timestamp_utc: string;
  target_timestamp_utc: string;
  forecast_generated_at_utc: string;
  current_speed_mph: number;
  predicted_speed_mph: number;
  actual_speed_mph: number | null;
  absolute_error_mph: number | null;
  speed_unit: string;
  notes: string[];
}

export interface TrafficModelInfo {
  model_name: string;
  horizon_minutes: number;
  available: boolean;
  artifact_sha256: string | null;
  model_version: string | null;
  eval_split_status: string;
}

export interface TrafficModelsResponse {
  dataset_id: string;
  city_id: string;
  data_type: string;
  availability_status: string;
  models: TrafficModelInfo[];
}

export interface TrafficComparisonEntry {
  horizon_minutes: number;
  model_name: string;
  is_validation_selected: boolean;
  mae: number;
  rmse: number;
  r2: number | null;
  mape_pct: number | null;
  smape_pct: number;
  rmse_improvement_vs_persistence_pct: number;
  underperforms_persistence_mae: boolean;
  underperforms_persistence_rmse: boolean;
}

export interface TrafficComparisonResponse {
  dataset_id: string;
  city_id: string;
  data_type: string;
  speed_unit: string;
  eval_split: string;
  availability_status: string;
  validation_selected_models: Record<string, string>;
  test_best_models_by_rmse: Record<string, string>;
  test_best_models_by_mae: Record<string, string>;
  comparisons: TrafficComparisonEntry[];
  underperformance_findings: string[];
}

export interface TrafficActualVsPredictedPoint {
  timestamp_utc: string;
  timestamp_local: string;
  sensor_id: string;
  horizon_minutes: number;
  actual_speed_mph: number | null;
  predictions_mph: Record<string, number>;
}

export interface TrafficActualVsPredictedResponse {
  dataset_id: string;
  city_id: string;
  data_type: string;
  speed_unit: string;
  eval_split: string;
  availability_status: string;
  sensor_id: string;
  horizon_minutes: number;
  pagination: TrafficPaginationMeta;
  points: TrafficActualVsPredictedPoint[];
}

export interface TrafficRegimeMetric {
  regime: 'congested' | 'free_flow' | 'zero_dropout';
  sample_count: number;
  mae: number | null;
  rmse: number | null;
  mean_bias: number | null;
}

export interface TrafficEvaluationItem {
  model_name: string;
  horizon_minutes: number;
  is_validation_selected: boolean;
  metrics: {
    mae: number;
    rmse: number;
    r2: number | null;
    smape_pct: number;
    mape_pct: number | null;
    sample_count: number;
  };
  regime_metrics: TrafficRegimeMetric[];
}

export interface TrafficEvaluationResponse {
  dataset_id: string;
  city_id: string;
  data_type: string;
  availability_status: string;
  summary: {
    congestion_threshold_mph: number;
    congestion_threshold_justification: string;
    evaluations: TrafficEvaluationItem[];
  } | null;
  message: string | null;
}
