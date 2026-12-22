export type DataType =
  | 'REAL_OBSERVED'
  | 'HISTORICAL'
  | 'MODEL_PREDICTED'
  | 'SIMULATED'
  | 'BENCHMARK_CITY';

export interface DatasetSummary {
  dataset_id: string;
  display_name: string;
  description: string;
  city_id: string;
  city_display_name: string;
  source_name: string;
  source_url: string;
  license: string;
  data_type: DataType;
  module: string;
  temporal_resolution: string;
  spatial_resolution: string;
  ingestion_mode: 'api_no_key' | 'api_key_required' | 'file_upload';
  api_key_env_var?: string | null;
  api_key_configured: boolean;
  default_start_date: string;
  default_end_date: string;
  caveats: string;
  has_raw_data: boolean;
  has_processed_report: boolean;
  last_run_at_utc?: string | null;
  quality_score?: number | null;
  quality_grade?: string | null;
  raw_row_count?: number | null;
  clean_row_count?: number | null;
}

export interface PipelineStep {
  step: string;
  status: 'completed' | 'warning' | 'failed';
  duration_ms: number;
  detail: string;
  completed_at: string;
}

export interface MissingColumnStat {
  column: string;
  dtype: string;
  missing_count: number;
  missing_pct: number;
  non_null_count: number;
}

export interface OutlierColumnStat {
  column: string;
  unit: string;
  valid_count: number;
  min: number;
  max: number;
  mean: number;
  median: number;
  q1: number;
  q3: number;
  iqr_lower: number;
  iqr_upper: number;
  iqr_outlier_count: number;
  iqr_outlier_pct: number;
  physical_min: number | null;
  physical_max: number | null;
  range_violation_count: number;
}

export interface QualityComponent {
  name: string;
  weight_pct: number;
  score: number;
  detail: string;
}

export interface CoordinatePoint {
  location_name: string;
  latitude: number;
  longitude: number;
  record_count: number;
}

export interface QualityReport {
  dataset: {
    dataset_id: string;
    display_name: string;
    description: string;
    city_id: string;
    city_display_name: string;
    source_name: string;
    source_url: string;
    license: string;
    data_type: DataType;
    module: string;
    temporal_resolution: string;
    spatial_resolution: string;
    storage_crs: string;
    metric_crs: string;
    caveats: string;
  };
  run_metadata: {
    run_at_utc: string;
    total_duration_ms: number;
    raw_file: string;
    raw_file_bytes: number;
    raw_sha256: string;
    processed_parquet: string;
    processed_parquet_bytes: number;
    duckdb_view: string;
    duckdb_path: string;
  };
  comparison: {
    before: {
      row_count: number;
      column_count: number;
      missing_cells: number;
      missing_pct: number;
      duplicate_rows: number;
      timestamp_valid_pct: number;
      format: string;
    };
    after: {
      row_count: number;
      column_count: number;
      missing_cells: number;
      missing_pct: number;
      duplicate_rows: number;
      flagged_rows: number;
      format: string;
    };
  };
  schema_validation: {
    valid: boolean;
    required_columns: string[];
    present_columns: string[];
    missing_columns: string[];
    extra_columns: string[];
    column_count: number;
  };
  missing_values: {
    total_rows: number;
    total_cells: number;
    total_missing_cells: number;
    overall_missing_pct: number;
    columns_with_missing: number;
    per_column: MissingColumnStat[];
  };
  duplicates: {
    total_rows: number;
    exact_duplicate_rows: number;
    key_columns_checked: string[];
    key_duplicate_rows: number;
    key_duplicate_pct: number;
  };
  timestamps: {
    column_found: boolean;
    timestamp_column: string;
    valid_count: number;
    invalid_count: number;
    validity_pct: number;
    min_timestamp_utc: string | null;
    max_timestamp_utc: string | null;
    monotonic_increasing: boolean;
    detected_gap_hours: number;
    timezone_assumed: string;
  };
  coordinates: {
    applicable: boolean;
    valid_count: number;
    missing_count: number;
    out_of_global_bounds_count: number;
    out_of_city_bounds_count: number;
    validity_pct: number;
    unique_points: number;
    city_bounds?: {
      min_lat: number;
      max_lat: number;
      min_lon: number;
      max_lon: number;
    } | null;
  };
  coordinate_points: CoordinatePoint[];
  outliers: {
    method: string;
    policy: string;
    total_numeric_values_checked: number;
    total_range_violations: number;
    range_violation_pct: number;
    total_iqr_outliers: number;
    iqr_outlier_pct: number;
    flagged_rows: number;
    per_column: OutlierColumnStat[];
  };
  quality_score: {
    overall_score: number;
    grade: string;
    label: string;
    formula: string;
    spatial_weight_applied: boolean;
    components: QualityComponent[];
  };
  transformations: Array<{
    name: string;
    detail: string;
    affected: string;
  }>;
  steps: PipelineStep[];
}

export interface PreviewResponse {
  dataset_id: string;
  stage: 'raw' | 'processed';
  total_available: number;
  offset: number;
  limit: number;
  columns: string[];
  rows: Array<Record<string, unknown>>;
}
