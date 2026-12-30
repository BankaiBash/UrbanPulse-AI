export type ScenarioDomain = 'nyc_transit' | 'kolkata_air_quality' | 'la_traffic';
export type PerturbationOp = 'delta' | 'pct_delta' | 'set';
export type ShockMode = 'origin_only' | 'sustained_window';
export type PlausibilityTier = 'IN_DISTRIBUTION' | 'TAIL_DISTRIBUTION' | 'OUT_OF_DISTRIBUTION';
export type WarningSeverity = 'INFO' | 'WARNING' | 'OOD';
export type HorizonUnit = 'hours' | 'minutes';

export interface EmpiricalRange {
  source_parquet: string;
  source_sha256: string;
  train_rows: number;
  na_pct: number;
  zero_pct: number;
  min: number;
  p1: number;
  p5: number;
  p50: number;
  p95: number;
  p99: number;
  max: number;
}

export interface VariableSpec {
  name: string;
  label: string;
  unit: string;
  physical_min: number;
  physical_max: number;
  empirical_range: EmpiricalRange | null;
  coupled_outputs: string[];
  allowed_ops: PerturbationOp[];
  support_level: 'FEASIBLE' | 'LIMITED';
  notes: string;
}

export interface BlockedScenarioSpec {
  scenario_id: string;
  domain: string;
  title: string;
  reason: string;
  missing_requirements: string[];
}

export interface DomainCatalogEntry {
  domain: ScenarioDomain;
  display_name: string;
  city_label: string;
  data_type: string;
  support_tier: 'PRIMARY' | 'LIMITED';
  horizon_unit: HorizonUnit;
  supported_horizons: number[];
  supported_models: string[];
  pollutants: string[];
  xai_supported: boolean;
  variables: VariableSpec[];
  limitations: string[];
}

export interface ScenarioCatalog {
  generated_at_utc: string;
  estimation_disclaimer: string;
  empirical_bounds_available?: boolean;
  empirical_bounds_note?: string | null;
  domains: DomainCatalogEntry[];
  blocked_scenarios: BlockedScenarioSpec[];
}

export interface PerturbationSpec {
  feature: string;
  op: PerturbationOp;
  value: number;
}

export interface ScenarioRequest {
  domain: ScenarioDomain;
  entity_id: string;
  horizon: number;
  pollutant?: string | null;
  model_name?: string | null;
  origin_timestamp_utc?: string | null;
  mode: ShockMode;
  include_xai: boolean;
  perturbations: PerturbationSpec[];
}

export interface ChangedFeatureItem {
  feature: string;
  label: string;
  unit: string;
  baseline_value: number | null;
  scenario_value: number | null;
  delta: number | null;
  origin: 'user_perturbed' | 'derived_recomputed';
}

export interface ScenarioWarning {
  code: string;
  severity: WarningSeverity;
  feature: string | null;
  message: string;
}

export interface XAIContributionShift {
  feature: string;
  label: string;
  category: string;
  baseline_contribution: number;
  scenario_contribution: number;
  delta_contribution: number;
  delta_display: string;
  direction: 'positive' | 'negative' | 'neutral';
}

export interface ScenarioXAIComparison {
  method: string;
  feature_count: number;
  baseline_base_value: number;
  baseline_raw_prediction: number;
  baseline_reconstruction_error: number;
  scenario_base_value: number;
  scenario_raw_prediction: number;
  scenario_reconstruction_error: number;
  top_shifts: XAIContributionShift[];
  limitations: string[];
}

export interface ScenarioProvenance {
  domain: ScenarioDomain;
  city_id: string;
  city_label: string;
  dataset_id: string;
  data_type: string;
  entity_id: string;
  pollutant: string | null;
  model_name: string;
  model_version: string;
  artifact_sha256: string;
  feature_count: number;
  horizon: number;
  horizon_unit: HorizonUnit;
  origin_timestamp_utc: string;
  target_timestamp_utc: string;
  forecast_mode: 'HISTORICAL_BACKTEST_SENSITIVITY';
  simulated_at_utc: string;
}

export interface ScenarioResult {
  estimation_type: 'MODEL_BASED_SENSITIVITY_ESTIMATE';
  domain: ScenarioDomain;
  city_label: string;
  data_type: string;
  unit: string;
  horizon: number;
  horizon_unit: HorizonUnit;
  mode: ShockMode;
  plausibility_tier: PlausibilityTier;
  baseline_prediction: number;
  scenario_prediction: number;
  absolute_difference: number;
  percentage_difference: number | null;
  percentage_note: string | null;
  baseline_clipped: boolean;
  scenario_clipped: boolean;
  baseline_features: Record<string, number | null>;
  changed_features: ChangedFeatureItem[];
  warnings: ScenarioWarning[];
  xai_comparison: ScenarioXAIComparison | null;
  provenance: ScenarioProvenance;
  limitations: string[];
}

export interface ScenarioVariantSpec {
  name: string;
  mode: ShockMode;
  perturbations: PerturbationSpec[];
}

export interface ScenarioCompareRequest {
  domain: ScenarioDomain;
  entity_id: string;
  horizon: number;
  pollutant?: string | null;
  model_name?: string | null;
  origin_timestamp_utc?: string | null;
  include_xai: boolean;
  scenarios: ScenarioVariantSpec[];
}

export interface ScenarioComparisonItem {
  name: string;
  result: ScenarioResult;
}

export interface ScenarioCompareResult {
  estimation_type: 'MODEL_BASED_SENSITIVITY_ESTIMATE';
  domain: ScenarioDomain;
  city_label: string;
  data_type: string;
  unit: string;
  horizon: number;
  horizon_unit: HorizonUnit;
  baseline_prediction: number;
  baseline_features: Record<string, number | null>;
  provenance: ScenarioProvenance;
  comparisons: ScenarioComparisonItem[];
  limitations: string[];
}

export interface DomainLimitationEntry {
  domain: ScenarioDomain;
  display_name: string;
  city_label: string;
  data_type: string;
  support_tier: string;
  horizon_unit: HorizonUnit;
  supported_horizons: number[];
  xai_supported: boolean;
  limitations: string[];
}

export interface ScenarioLimitationsResponse {
  estimation_disclaimer: string;
  domains: DomainLimitationEntry[];
  blocked_scenarios: BlockedScenarioSpec[];
}
