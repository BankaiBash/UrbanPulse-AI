export type FloodSpatialLevel = 'wards' | 'h3_res7' | 'h3_res8';
export type FloodTier = 'LOW' | 'MODERATE' | 'HIGH' | 'VERY_HIGH' | 'INSUFFICIENT_DATA';

export interface FloodPaginationMeta {
  total: number;
  offset: number;
  limit: number;
  returned: number;
}

export interface FloodOverviewResponse {
  city_id: string;
  city_label: string;
  approach: string;
  score_type: string;
  is_flood_probability: boolean;
  availability_status: string;
  ward_count: number;
  h3_res7_count: number;
  h3_res8_count: number;
  ward_tier_counts: Record<string, number>;
  excluded_unavailable_factors: string[];
  probability_disclaimer: string;
}

export interface FloodFeatureProperties {
  ward_id?: string;
  h3_index?: string;
  susceptibility_score: number | null;
  susceptibility_tier: FloodTier;
  elevation_mean_m: number | null;
  slope_mean_deg: number | null;
  tpi_mean_m: number | null;
  sink_depth_mean_m: number | null;
  twi_mean: number | null;
  waterway_length_km: number | null;
  built_up_fraction: number | null;
  observed_flood_label: number | null;
  is_flood_probability: boolean;
}

export interface FloodGeoJsonFeature {
  type: 'Feature';
  geometry: GeoJSON.Geometry;
  properties: FloodFeatureProperties;
}

export interface FloodGeoJsonCollectionResponse {
  type: string;
  level: string;
  approach: string;
  is_flood_probability: boolean;
  pagination: FloodPaginationMeta;
  features: FloodGeoJsonFeature[];
}

export interface FloodLevelDistribution {
  level: string;
  row_count: number;
  score_mean: number;
  score_median: number;
  score_min: number;
  score_max: number;
  tier_counts: Record<string, number>;
}

export interface FloodDistributionResponse {
  city_id: string;
  approach: string;
  is_flood_probability: boolean;
  levels: FloodLevelDistribution[];
}

export interface FloodContributionItem {
  unit_id: string;
  susceptibility_score: number | null;
  susceptibility_tier: string;
  contrib_inv_elevation: number | null;
  contrib_twi_norm: number | null;
  contrib_inv_slope: number | null;
  contrib_sink_norm: number | null;
}

export interface FloodContributionsResponse {
  city_id: string;
  approach: string;
  global_factor_shares: Record<string, { mean_contribution: number; mean_share_pct: number }>;
  pagination: FloodPaginationMeta;
  items: FloodContributionItem[];
}

export interface FloodMethodologyResponse {
  city_id: string;
  approach: string;
  is_flood_probability: boolean;
  probability_disclaimer: string;
  baseline_weights: Record<string, number>;
  tier_thresholds: Record<string, string>;
  excluded_unavailable_factors: string[];
  sensitivity_analysis_wards: Array<{
    scheme: string;
    spearman_rho_vs_baseline: number;
    tier_agreement_pct: number;
    max_rank_shift: number;
  }>;
  lofo_ranking_stability_wards: Array<{
    dropped_factor: string;
    spearman_rho: number;
    kendall_tau: number;
    top15_jaccard_overlap: number;
  }>;
  spatial_discontinuities_wards: {
    neighbor_pairs?: number;
    mean_neighbor_abs_diff?: number;
    p95_neighbor_abs_diff?: number;
  };
  supervised_metrics_status: string;
  notes: string[];
}
