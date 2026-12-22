import type {
  CitiesConfigResponse,
  DomainSummaryResponse,
  GeoFeatureCollection,
  GeospatialSummaryResponse,
  HealthResponse,
  ItemsResponse,
  LineageItem,
  QualityResultItem,
  WarehouseDataset,
  WarehouseSummaryResponse,
  WeatherAggregateItem,
} from '../types/api';
import type {
  BivariateAnalysisResult,
  EdaAnomalyResponse,
  EdaGeospatialResponse,
  EdaHypothesisTestsResponse,
  EdaMultivariateResponse,
  EdaOverviewResponse,
  EdaScope,
  EdaTemporalResponse,
  SpatialLevel,
  TemporalScope,
  UnivariateAnalysisResult,
  WarehouseQualityIntelligenceReport,
} from '../types/eda';

const BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api/v1';

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const resp = await fetch(`${BASE_URL}${path}`, { signal });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status} ${resp.statusText}`;
    try {
      const body = await resp.json();
      if (body?.detail) detail = String(body.detail);
      else if (body?.message) detail = String(body.message);
    } catch {
      // ignore non-JSON body
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

export const urbanPulseApi = {
  getHealth: (signal?: AbortSignal) => getJson<HealthResponse>('/health', signal),
  getCities: (signal?: AbortSignal) => getJson<CitiesConfigResponse>('/config/cities', signal),
  getWarehouseSummary: (signal?: AbortSignal) =>
    getJson<WarehouseSummaryResponse>('/warehouse/summary', signal),
  getWarehouseDatasets: (status?: string, signal?: AbortSignal) =>
    getJson<ItemsResponse<WarehouseDataset>>(
      status
        ? `/warehouse/datasets?availability_status=${encodeURIComponent(status)}`
        : '/warehouse/datasets',
      signal,
    ),
  getWarehouseQuality: (signal?: AbortSignal) =>
    getJson<ItemsResponse<QualityResultItem>>('/warehouse/quality', signal),
  getWarehouseLineage: (signal?: AbortSignal) =>
    getJson<ItemsResponse<LineageItem>>('/warehouse/lineage', signal),
  getIngestionRuns: (limit = 30, signal?: AbortSignal) =>
    getJson<ItemsResponse<Record<string, unknown>>>(`/ingestion/runs?limit=${limit}`, signal),
  getWeatherSummary: (signal?: AbortSignal) =>
    getJson<DomainSummaryResponse>('/weather/summary', signal),
  getWeatherAggregates: (
    granularity: 'daily' | 'monthly',
    parameter?: string,
    options?: { startDate?: string; endDate?: string; limit?: number; signal?: AbortSignal },
  ) => {
    const qs = new URLSearchParams({
      granularity,
      limit: String(options?.limit ?? 200),
    });
    if (parameter) qs.set('parameter', parameter);
    if (options?.startDate) qs.set('start_date', options.startDate);
    if (options?.endDate) qs.set('end_date', options.endDate);
    return getJson<ItemsResponse<WeatherAggregateItem>>(
      `/warehouse/weather/aggregates?${qs.toString()}`,
      options?.signal,
    );
  },
  getAirQualitySummary: (signal?: AbortSignal) =>
    getJson<DomainSummaryResponse>('/air-quality/summary', signal),
  getAirQualityStations: (signal?: AbortSignal) =>
    getJson<ItemsResponse<Record<string, unknown>>>('/air-quality/stations', signal),
  getGeospatialSummary: (signal?: AbortSignal) =>
    getJson<GeospatialSummaryResponse>('/geospatial/summary', signal),
  getWardsGeoJson: (offset = 0, limit = 200, signal?: AbortSignal) =>
    getJson<GeoFeatureCollection>(`/geospatial/wards?offset=${offset}&limit=${limit}`, signal),
  getH3GeoJson: (resolution: 7 | 8, offset = 0, limit = 2000, signal?: AbortSignal) =>
    getJson<GeoFeatureCollection>(
      `/geospatial/h3?resolution=${resolution}&offset=${offset}&limit=${limit}`,
      signal,
    ),

  // M2.7 / M2.8 Exploratory Data Intelligence endpoints
  getEdaOverview: (weatherScope: TemporalScope = 'pilot_jan_2025', signal?: AbortSignal) =>
    getJson<EdaOverviewResponse>(
      `/eda/overview?weather_scope=${encodeURIComponent(weatherScope)}`,
      signal,
    ),

  getEdaUnivariate: (
    scope: EdaScope,
    variable: string,
    options?: {
      bins?: number;
      kdePoints?: number;
      startDate?: string;
      endDate?: string;
      signal?: AbortSignal;
    },
  ) => {
    const qs = new URLSearchParams({ scope, variable });
    if (options?.bins) qs.set('bins', String(options.bins));
    if (options?.kdePoints) qs.set('kde_points', String(options.kdePoints));
    if (options?.startDate) qs.set('start_date', options.startDate);
    if (options?.endDate) qs.set('end_date', options.endDate);
    return getJson<UnivariateAnalysisResult>(`/eda/univariate?${qs.toString()}`, options?.signal);
  },

  getEdaBivariate: (
    scope: EdaScope,
    xVar: string,
    yVar: string,
    options?: {
      maxPoints?: number;
      startDate?: string;
      endDate?: string;
      signal?: AbortSignal;
    },
  ) => {
    const qs = new URLSearchParams({
      scope,
      x_var: xVar,
      y_var: yVar,
      max_points: String(options?.maxPoints ?? 500),
    });
    if (options?.startDate) qs.set('start_date', options.startDate);
    if (options?.endDate) qs.set('end_date', options.endDate);
    return getJson<BivariateAnalysisResult>(`/eda/bivariate?${qs.toString()}`, options?.signal);
  },

  getEdaMultivariate: (
    scope: EdaScope,
    options?: {
      method?: 'pearson' | 'spearman';
      includeVif?: boolean;
      includePca?: boolean;
      maxScores?: number;
      signal?: AbortSignal;
    },
  ) => {
    const qs = new URLSearchParams({
      scope,
      method: options?.method ?? 'pearson',
      include_vif: String(options?.includeVif ?? true),
      include_pca: String(options?.includePca ?? true),
      max_scores: String(options?.maxScores ?? 300),
    });
    return getJson<EdaMultivariateResponse>(`/eda/multivariate?${qs.toString()}`, options?.signal);
  },

  getEdaTemporal: (
    scope: TemporalScope,
    variable: string,
    options?: {
      granularity?: 'daily' | 'monthly' | 'both';
      maxLag?: number;
      startDate?: string;
      endDate?: string;
      dailyOffset?: number;
      dailyLimit?: number;
      signal?: AbortSignal;
    },
  ) => {
    const qs = new URLSearchParams({
      scope,
      variable,
      granularity: options?.granularity ?? 'both',
      max_lag: String(options?.maxLag ?? 48),
      daily_offset: String(options?.dailyOffset ?? 0),
      daily_limit: String(options?.dailyLimit ?? 120),
    });
    if (options?.startDate) qs.set('start_date', options.startDate);
    if (options?.endDate) qs.set('end_date', options.endDate);
    return getJson<EdaTemporalResponse>(`/eda/temporal?${qs.toString()}`, options?.signal);
  },

  getEdaGeospatial: (
    level: SpatialLevel,
    metric: string,
    options?: {
      includeMoransI?: boolean;
      includeResolutionComparison?: boolean;
      permutations?: number;
      offset?: number;
      limit?: number;
      signal?: AbortSignal;
    },
  ) => {
    const qs = new URLSearchParams({
      level,
      metric,
      include_morans_i: String(options?.includeMoransI ?? true),
      include_resolution_comparison: String(options?.includeResolutionComparison ?? true),
      permutations: String(options?.permutations ?? 199),
      offset: String(options?.offset ?? 0),
      limit: String(options?.limit ?? 50),
    });
    return getJson<EdaGeospatialResponse>(`/eda/geospatial?${qs.toString()}`, options?.signal);
  },

  getEdaAnomalies: (
    scope: EdaScope,
    variable: string,
    options?: {
      method?: 'all' | 'consensus' | 'tukey_iqr' | 'z_score' | 'modified_z_mad';
      iqrMultiplier?: number;
      zThreshold?: number;
      madThreshold?: number;
      minConsensusMethods?: number;
      startDate?: string;
      endDate?: string;
      offset?: number;
      limit?: number;
      signal?: AbortSignal;
    },
  ) => {
    const qs = new URLSearchParams({
      scope,
      variable,
      method: options?.method ?? 'all',
      iqr_multiplier: String(options?.iqrMultiplier ?? 1.5),
      z_threshold: String(options?.zThreshold ?? 3.0),
      mad_threshold: String(options?.madThreshold ?? 3.5),
      min_consensus_methods: String(options?.minConsensusMethods ?? 2),
      offset: String(options?.offset ?? 0),
      limit: String(options?.limit ?? 50),
    });
    if (options?.startDate) qs.set('start_date', options.startDate);
    if (options?.endDate) qs.set('end_date', options.endDate);
    return getJson<EdaAnomalyResponse>(`/eda/anomalies?${qs.toString()}`, options?.signal);
  },

  getEdaHypothesisTests: (weatherScope: TemporalScope = 'full_year_2024', signal?: AbortSignal) =>
    getJson<EdaHypothesisTestsResponse>(
      `/eda/hypothesis-tests?weather_scope=${encodeURIComponent(weatherScope)}`,
      signal,
    ),

  getEdaQualityIntelligence: (signal?: AbortSignal) =>
    getJson<WarehouseQualityIntelligenceReport>('/eda/quality-intelligence', signal),
};
