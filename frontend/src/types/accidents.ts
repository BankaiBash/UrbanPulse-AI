export type AccidentSpatialLevel = 'wards' | 'h3_res7' | 'h3_res8';

export interface AccidentPaginationMeta {
  total: number;
  offset: number;
  limit: number;
  returned: number;
}

export interface AccidentMissingInput {
  input: string;
  status: string;
  reason: string;
}

export interface AccidentOverviewResponse {
  city_id: string;
  city_label: string;
  modelling_case: string;
  availability_status: string;
  accidents_available: boolean;
  roads_available: boolean;
  supervised_ml_feasible: boolean;
  observation_count: number;
  ward_count: number;
  h3_res7_count: number;
  h3_res8_count: number;
  missing_inputs: AccidentMissingInput[];
  disclaimer: string;
}

export interface AccidentCoverageResponse {
  city_id: string;
  ward_count: number;
  total_area_km2: number;
  h3_res7_count: number;
  h3_res8_count: number;
  coverage_diagnostics_pct: Record<string, number>;
  boundary_crs: string;
  metric_crs: string;
}

export interface AccidentFeatureProperties {
  ward_id?: string;
  WARD?: string;
  h3_index?: string;
  area_km2?: number | null;
  cell_area_km2?: number | null;
  road_data_available: boolean;
  road_length_km: number | null;
  road_density_km_per_km2?: number | null;
  arterial_road_length_km?: number | null;
  intersection_count: number | null;
  intersection_density_per_km2?: number | null;
  lit_tag_coverage_pct?: number | null;
  road_connectivity_beta?: number | null;
  accident_data_available: boolean;
  accident_count: number | null;
  hotspot_z_score?: number | null;
  relative_road_risk_index?: number | null;
  modelling_case?: string;
  era5_2024_wet_hours_gt0mm?: number | null;
  era5_2024_heavy_rain_hours_ge10mm?: number | null;
}

export interface AccidentGeoJsonFeature {
  type: 'Feature';
  geometry: GeoJSON.Geometry;
  properties: AccidentFeatureProperties;
}

export interface AccidentGeoJsonCollectionResponse {
  type: 'FeatureCollection';
  level: string;
  availability_status: string;
  pagination: AccidentPaginationMeta;
  features: AccidentGeoJsonFeature[];
}

export interface AccidentHotspotResponse {
  modelling_case: string;
  output_type: string;
  accidents_available: boolean;
  roads_available: boolean;
  statistical_significance_status: string;
  fdr_bh_applied: boolean;
  summary: Record<string, unknown>;
  road_risk_evaluation?: Record<string, unknown>;
  note: string;
}

export interface AccidentRoadNetworkResponse {
  availability_status: string;
  roads_available: boolean;
  wards_with_roads: number;
  h3_res7_with_roads: number;
  h3_res8_with_roads: number;
  sample_size?: number;
  total_length_km?: number;
  highway_class_counts?: Record<string, number>;
  attribute_completeness_pct?: Record<string, number>;
  ward_road_density_stats?: Record<string, unknown>;
  ward_intersection_density_stats?: Record<string, unknown>;
  ward_road_density_morans_i?: Record<string, unknown>;
  recommended_source: string;
  note: string;
}

export interface AccidentTemporalResponse {
  availability_status: string;
  sample_size: number;
  by_hour_local: Record<string, number>;
  by_day_of_week: Record<string, number>;
  by_month: Record<string, number>;
  limitation: string;
}

export interface MonthlyWeatherHazard {
  month: string;
  hours: number;
  wet_hours: number;
  heavy_rain_hours_ge10mm: number;
  high_wind_hours_ge25kmh: number;
}

export interface AccidentRelationshipsResponse {
  weather_context_status: string;
  weather_sample_size: number;
  weather_spatial_resolution: string;
  annual_wet_hours: number;
  annual_heavy_rain_hours_ge10mm: number;
  monthly_weather_hazard: MonthlyWeatherHazard[];
  traffic_relationship_status: string;
  traffic_limitation: string;
  weather_limitation: string;
}

export interface AccidentMethodologyResponse {
  modelling_case: string;
  supervised_ml_feasible: boolean;
  reason: string;
  required_data_to_unlock: string[];
  excluded_datasets: Record<string, string>;
  distinction_note: string;
  null_semantics_verified: boolean;
}
