export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  environment: string;
  default_city: string;
  duckdb_ok: boolean;
}

export interface CityConfigItem {
  city_id: string;
  display_name: string;
  region?: string | null;
  country: string;
  city_role: string;
  timezone: string;
  storage_crs: string;
  metric_crs: string;
  center: { latitude: number; longitude: number };
  bounds: { min_lat: number; max_lat: number; min_lon: number; max_lon: number };
  admin_boundary?: {
    authority: string;
    unit_type: string;
    known_unit_count?: number | null;
    source_reference?: string | null;
  } | null;
}

export interface CitiesConfigResponse {
  default_city: string;
  count: number;
  planned_benchmark_cities: string[];
  cities: CityConfigItem[];
}

export interface WarehouseDataset {
  dataset_id: string;
  dataset_name: string;
  source: string;
  license: string;
  city_id: string;
  geographic_coverage?: string | null;
  temporal_coverage?: string | null;
  storage_format: string;
  schema_version: string;
  record_count: number;
  retrieved_at_utc?: string | null;
  last_successful_update?: string | null;
  quality_status: string;
  availability_status: string;
  provenance: string;
  crs?: string | null;
}

export interface WarehouseSummaryResponse {
  total_datasets: number;
  availability_breakdown: Record<string, number>;
  ingestion_runs_recorded: number;
  datasets: Array<{
    dataset_id: string;
    availability_status: string;
    record_count: number;
    provenance: string;
  }>;
}

export interface QualityResultItem {
  dataset_id: string;
  availability_status: string;
  record_count: number;
  completeness_pct: number | null;
  validity_pct: number | null;
  uniqueness_pct: number | null;
  consistency_status: string;
  freshness_utc: string | null;
  quality_score: number | null;
  notes: string;
}

export interface WeatherAggregateItem {
  period: string;
  parameter: string;
  unit: string;
  total_rows: number;
  non_null_rows: number;
  min_val: number | null;
  avg_val: number | null;
  max_val: number | null;
}

export interface DomainSummaryResponse {
  domain: string;
  city_id: string;
  available: boolean;
  record_count: number;
  valid_count: number;
  warning_count: number;
  invalid_count: number;
  coverage_start_utc: string | null;
  coverage_end_utc: string | null;
  parameters: string[];
  stations_count?: number | null;
  message?: string | null;
}

export interface GeoFeatureCollection {
  type: 'FeatureCollection';
  features: Array<{
    type: 'Feature';
    geometry: GeoJSON.Geometry;
    properties: Record<string, unknown>;
  }>;
  total?: number;
  offset?: number;
  limit?: number;
}

export interface GeospatialSummaryResponse {
  city_id: string;
  storage_crs: string;
  metric_crs: string;
  wards: Record<string, unknown> | null;
  roads: Record<string, unknown> | null;
  waterways: Record<string, unknown> | null;
  elevation: Record<string, unknown> | null;
  h3: Record<string, unknown> | null;
}

export interface LineageItem {
  target: string;
  upstream: string[];
}

export interface ItemsResponse<T> {
  count: number;
  items: T[];
  message?: string | null;
}
