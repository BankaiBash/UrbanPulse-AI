export type TransitHorizon = 1 | 3 | 6 | 12 | 24;

export interface TransitCityDatasetInfo {
  city: string;
  dataset_id: string;
  role: 'demand_forecasting_benchmark' | 'static_infrastructure_only';
  forecasting_supported: boolean;
  station_or_stop_count: number;
  time_range_utc: string | null;
  coverage_note: string;
  source: string;
  limitations: string[];
}

export interface TransitCitiesResponse {
  cities: TransitCityDatasetInfo[];
  kolkata_forecasting_supported: boolean;
  nyc_benchmark_disclaimer: string;
}

export interface TransitStationItem {
  station_complex_id: string;
  station_complex: string;
  borough: string;
  latitude: number;
  longitude: number;
  observation_count: number;
  coverage_pct: number;
  mean_ridership: number | null;
}

export interface TransitStationsResponse {
  city: string;
  total: number;
  boroughs: string[];
  stations: TransitStationItem[];
}

export interface TransitObservationPoint {
  timestamp_utc: string;
  timestamp_local: string;
  ridership: number | null;
  transfers: number | null;
  is_missing_ridership: boolean;
  temperature_2m: number | null;
  precipitation: number | null;
}

export interface TransitForecastSeriesPoint {
  horizon_hours: number;
  target_timestamp_utc: string;
  predicted_ridership: number;
  actual_ridership: number | null;
  persistence_baseline: number | null;
  seasonal_naive_24h: number | null;
  seasonal_naive_168h: number | null;
  model_used: string;
}

export interface TransitForecastResponse {
  city: string;
  benchmark_disclaimer: string;
  station_complex_id: string;
  station_complex: string;
  borough: string;
  origin_timestamp_utc: string;
  requested_horizon_hours: number;
  unit: string;
  predicted_ridership: number;
  actual_ridership: number | null;
  selected_model: string;
  artifact_sha256: string;
  multi_horizon_forecasts: TransitForecastSeriesPoint[];
  history_window: TransitObservationPoint[];
  missing_features_note: string | null;
  dst_limitation: string;
}

export interface TransitModelPerformanceRow {
  horizon_hours: number;
  model: string;
  kind: 'baseline' | 'ml';
  selected_on_val: boolean;
  n_val_samples: number;
  val_mae: number;
  val_rmse: number;
  val_r2: number;
  n_test_samples: number;
  test_mae: number;
  test_rmse: number;
  test_r2: number;
}

export interface TransitModelsResponse {
  benchmark_scope: string;
  random_seed: number;
  feature_count: number;
  selected_models: Record<
    string,
    {
      horizon_hours: number;
      selected_model: string;
      val_metrics: { n_samples: number; mae: number; rmse: number; r2: number };
      test_metrics: { n_samples: number; mae: number; rmse: number; r2: number };
    }
  >;
  performance_table: TransitModelPerformanceRow[];
  station_test_summaries: Record<string, unknown>;
  model_registry: Array<{
    horizon_hours: number;
    model: string;
    artifact_path: string;
    sha256: string;
    train_samples: number;
    training_seconds: number;
  }>;
}

export interface TransitKolkataInfrastructureResponse {
  city: string;
  forecasting_supported: boolean;
  reason: string;
  stop_count: number;
  ward_count: number;
  ward_summaries: Array<{
    ward_no: string;
    ward_name: string | null;
    stop_count: number;
    route_count: number | null;
  }>;
  source_provenance: string;
}

export interface TransitLimitationsResponse {
  benchmark_scope: string;
  dst_limitation: string;
  kolkata_limitation: string;
  statistical_limitations: string[];
  data_coverage: Record<string, unknown>;
}

export interface TransitFeatureContribution {
  feature: string;
  label: string;
  category: string;
  value: number | null;
  is_missing: boolean;
  contribution: number;
  relative_importance: number;
  direction: 'positive' | 'negative' | 'neutral';
  explanation: string;
}

export interface TransitExplainResponse {
  city: string;
  benchmark_disclaimer: string;
  station_complex_id: string;
  station_complex: string;
  borough: string;
  origin_timestamp_utc: string;
  horizon_hours: number;
  selected_model: string;
  artifact_sha256: string;
  method: string;
  feature_order_verified: boolean;
  feature_count: number;
  base_value: number;
  raw_prediction: number;
  clipped_prediction: number;
  clipping_applied: boolean;
  reconstruction_error: number;
  missing_features: string[];
  contributions: TransitFeatureContribution[];
  limitations: string[];
}

export interface TransitGlobalImportanceItem {
  feature: string;
  label: string;
  category: string;
  importance_rmse_delta: number;
  importance_std: number;
  relative_importance: number;
}

export interface TransitGlobalImportanceHorizon {
  horizon_hours: number;
  model: string;
  artifact_sha256: string;
  method: string;
  n_eval_samples: number;
  n_repeats: number;
  features: TransitGlobalImportanceItem[];
}

export interface TransitGlobalImportanceResponse {
  stage: string;
  generated_at_utc: string;
  benchmark_scope: string;
  random_seed: number;
  limitations: string[];
  horizons: Record<string, TransitGlobalImportanceHorizon>;
}

export interface TransitExplainMetadataResponse {
  benchmark_scope: string;
  kolkata_explanations_supported: boolean;
  supported_horizons: number[];
  feature_count: number;
  supported_methods_by_horizon: Record<
    string,
    { model: string; local_method: string; global_method: string }
  >;
  non_causal_disclaimer: string;
  limitations: string[];
}
