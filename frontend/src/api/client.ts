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
import type {
  TrafficActualVsPredictedResponse,
  TrafficComparisonResponse,
  TrafficEvaluationResponse,
  TrafficForecastRequest,
  TrafficForecastResponse,
  TrafficHorizon,
  TrafficModelsResponse,
  TrafficObservationsResponse,
  TrafficOverviewResponse,
  TrafficSensorsResponse,
} from '../types/traffic';
import type {
  AQActualVsPredictedResponse,
  AQEvaluationResponse,
  AQExplainabilityResponse,
  AQForecastResponse,
  AQGroundTruthValidationResponse,
  AQHorizonHours,
  AQMetadataResponse,
  AQModelName,
  AQObservationsResponse,
  AQOverviewResponse,
  AQPollutantId,
  AQPollutantsResponse,
  AQStationsResponse,
} from '../types/aqForecast';
import type {
  FloodContributionsResponse,
  FloodDistributionResponse,
  FloodGeoJsonCollectionResponse,
  FloodMethodologyResponse,
  FloodOverviewResponse,
  FloodTier,
} from '../types/flood';
import type {
  AccidentCoverageResponse,
  AccidentGeoJsonCollectionResponse,
  AccidentHotspotResponse,
  AccidentMethodologyResponse,
  AccidentOverviewResponse,
  AccidentRelationshipsResponse,
  AccidentRoadNetworkResponse,
  AccidentTemporalResponse,
} from '../types/accidents';
import type {
  TransitCitiesResponse,
  TransitExplainMetadataResponse,
  TransitExplainResponse,
  TransitForecastResponse,
  TransitGlobalImportanceResponse,
  TransitHorizon,
  TransitKolkataInfrastructureResponse,
  TransitLimitationsResponse,
  TransitModelsResponse,
  TransitStationsResponse,
} from '../types/transit';
import type {
  ScenarioCatalog,
  ScenarioCompareRequest,
  ScenarioCompareResult,
  ScenarioLimitationsResponse,
  ScenarioRequest,
  ScenarioResult,
} from '../types/scenarios';
import type {
  AssistantCapabilitiesResponse,
  AssistantDocsSearchRequest,
  AssistantDocsSearchResponse,
  AssistantQueryRequest,
  AssistantQueryResponse,
  AssistantStatusResponse,
} from '../types/assistant';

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

async function postJson<T>(path: string, payload: unknown, signal?: AbortSignal): Promise<T> {
  const resp = await fetch(`${BASE_URL}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  });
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

  // M3.7 Traffic Forecasting endpoints
  getTrafficOverview: (datasetId = 'metr_la', signal?: AbortSignal) =>
    getJson<TrafficOverviewResponse>(
      `/traffic/overview?dataset_id=${encodeURIComponent(datasetId)}`,
      signal,
    ),

  getTrafficSensors: (
    datasetId = 'metr_la',
    options?: { offset?: number; limit?: number; signal?: AbortSignal },
  ) => {
    const qs = new URLSearchParams({
      dataset_id: datasetId,
      offset: String(options?.offset ?? 0),
      limit: String(options?.limit ?? 250),
    });
    return getJson<TrafficSensorsResponse>(`/traffic/sensors?${qs.toString()}`, options?.signal);
  },

  getTrafficObservations: (
    datasetId: string,
    sensorId: string,
    options?: { startDate?: string; endDate?: string; offset?: number; limit?: number; signal?: AbortSignal },
  ) => {
    const qs = new URLSearchParams({
      dataset_id: datasetId,
      sensor_id: sensorId,
      offset: String(options?.offset ?? 0),
      limit: String(options?.limit ?? 144),
    });
    if (options?.startDate) qs.set('start_date', options.startDate);
    if (options?.endDate) qs.set('end_date', options.endDate);
    return getJson<TrafficObservationsResponse>(
      `/traffic/observations?${qs.toString()}`,
      options?.signal,
    );
  },

  postTrafficForecast: async (
    body: TrafficForecastRequest,
    signal?: AbortSignal,
  ): Promise<TrafficForecastResponse> => {
    const res = await fetch(`${BASE_URL}/traffic/forecast`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const errBody = (await res.json()) as { detail?: string; message?: string };
        detail = errBody.detail ?? errBody.message ?? detail;
      } catch {
        // ignore JSON parse failure
      }
      throw new Error(detail);
    }
    return (await res.json()) as TrafficForecastResponse;
  },

  getTrafficModels: (datasetId = 'metr_la', signal?: AbortSignal) =>
    getJson<TrafficModelsResponse>(
      `/traffic/models?dataset_id=${encodeURIComponent(datasetId)}`,
      signal,
    ),

  getTrafficEvaluation: (datasetId = 'metr_la', signal?: AbortSignal) =>
    getJson<TrafficEvaluationResponse>(
      `/traffic/evaluation?dataset_id=${encodeURIComponent(datasetId)}`,
      signal,
    ),

  getTrafficComparison: (
    datasetId = 'metr_la',
    horizonMinutes?: TrafficHorizon,
    signal?: AbortSignal,
  ) => {
    const qs = new URLSearchParams({ dataset_id: datasetId });
    if (horizonMinutes) qs.set('horizon_minutes', String(horizonMinutes));
    return getJson<TrafficComparisonResponse>(
      `/traffic/comparison?${qs.toString()}`,
      signal,
    );
  },

  getTrafficActualVsPredicted: (
    datasetId = 'metr_la',
    options?: {
      sensorId?: string;
      horizonMinutes?: TrafficHorizon;
      offset?: number;
      limit?: number;
      signal?: AbortSignal;
    },
  ) => {
    const qs = new URLSearchParams({
      dataset_id: datasetId,
      horizon_minutes: String(options?.horizonMinutes ?? 15),
      offset: String(options?.offset ?? 0),
      limit: String(options?.limit ?? 120),
    });
    if (options?.sensorId) qs.set('sensor_id', options.sensorId);
    return getJson<TrafficActualVsPredictedResponse>(
      `/traffic/actual-vs-predicted?${qs.toString()}`,
      options?.signal,
    );
  },

  // Module 4 — Kolkata Air Quality Forecasting
  getAqForecastOverview: (signal?: AbortSignal) =>
    getJson<AQOverviewResponse>('/aq-forecast/overview', signal),

  getAqForecastPollutants: (signal?: AbortSignal) =>
    getJson<AQPollutantsResponse>('/aq-forecast/pollutants', signal),

  getAqForecastStations: (signal?: AbortSignal) =>
    getJson<AQStationsResponse>('/aq-forecast/stations', signal),

  getAqForecastObservations: (
    pollutant: AQPollutantId,
    stationId: string,
    options?: { limit?: number; offset?: number; signal?: AbortSignal },
  ) => {
    const qs = new URLSearchParams({
      pollutant,
      station_id: stationId,
      offset: String(options?.offset ?? 0),
      limit: String(options?.limit ?? 144),
    });
    return getJson<AQObservationsResponse>(`/aq-forecast/observations?${qs.toString()}`, options?.signal);
  },

  postAqForecast: async (
    body: {
      pollutant: AQPollutantId;
      horizon_hours: AQHorizonHours;
      station_id: string;
      model_name?: AQModelName;
    },
    signal?: AbortSignal,
  ): Promise<AQForecastResponse> => {
    const res = await fetch(`${BASE_URL}/aq-forecast/forecast`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const errBody = (await res.json()) as { detail?: string; message?: string };
        detail = errBody.detail ?? errBody.message ?? detail;
      } catch {
        // ignore JSON parse failure
      }
      throw new Error(detail);
    }
    return res.json() as Promise<AQForecastResponse>;
  },

  getAqForecastActualVsPredicted: (
    pollutant: AQPollutantId,
    horizonHours: AQHorizonHours,
    options?: { limit?: number; offset?: number; signal?: AbortSignal },
  ) => {
    const qs = new URLSearchParams({
      pollutant,
      horizon_hours: String(horizonHours),
      offset: String(options?.offset ?? 0),
      limit: String(options?.limit ?? 112),
    });
    return getJson<AQActualVsPredictedResponse>(
      `/aq-forecast/actual-vs-predicted?${qs.toString()}`,
      options?.signal,
    );
  },

  getAqForecastEvaluation: (signal?: AbortSignal) =>
    getJson<AQEvaluationResponse>('/aq-forecast/evaluation', signal),

  getAqForecastExplainability: (
    pollutant: AQPollutantId,
    horizonHours: AQHorizonHours,
    signal?: AbortSignal,
  ) =>
    getJson<AQExplainabilityResponse>(
      `/aq-forecast/explainability?pollutant=${encodeURIComponent(pollutant)}&horizon_hours=${horizonHours}`,
      signal,
    ),

  getAqForecastMetadata: (signal?: AbortSignal) =>
    getJson<AQMetadataResponse>('/aq-forecast/metadata', signal),

  getAqGroundTruth: (
    options?: { stationId?: string; pollutant?: AQPollutantId; limit?: number; signal?: AbortSignal },
  ) => {
    const qs = new URLSearchParams({
      pollutant: options?.pollutant ?? 'pm25',
      limit: String(options?.limit ?? 168),
    });
    if (options?.stationId) qs.set('station_id', options.stationId);
    return getJson<AQGroundTruthValidationResponse>(`/aq-forecast/ground-truth?${qs.toString()}`, options?.signal);
  },

  // Module 5 — Kolkata Flood Susceptibility
  getFloodOverview: (signal?: AbortSignal) =>
    getJson<FloodOverviewResponse>('/flood/overview', signal),

  getFloodWards: (options?: { tier?: FloodTier; limit?: number; signal?: AbortSignal }) => {
    const qs = new URLSearchParams({ limit: String(options?.limit ?? 150) });
    if (options?.tier) qs.set('tier', options.tier);
    return getJson<FloodGeoJsonCollectionResponse>(`/flood/wards?${qs.toString()}`, options?.signal);
  },

  getFloodH3: (
    resolution: 7 | 8 = 8,
    options?: { tier?: FloodTier; limit?: number; signal?: AbortSignal },
  ) => {
    const qs = new URLSearchParams({
      resolution: String(resolution),
      limit: String(options?.limit ?? 1400),
    });
    if (options?.tier) qs.set('tier', options.tier);
    return getJson<FloodGeoJsonCollectionResponse>(`/flood/h3?${qs.toString()}`, options?.signal);
  },

  getFloodDistribution: (signal?: AbortSignal) =>
    getJson<FloodDistributionResponse>('/flood/distribution', signal),

  getFloodContributions: (options?: { wardId?: string; limit?: number; signal?: AbortSignal }) => {
    const qs = new URLSearchParams({ limit: String(options?.limit ?? 150) });
    if (options?.wardId) qs.set('ward_id', options.wardId);
    return getJson<FloodContributionsResponse>(`/flood/contributions?${qs.toString()}`, options?.signal);
  },

  getFloodMethodology: (signal?: AbortSignal) =>
    getJson<FloodMethodologyResponse>('/flood/methodology', signal),

  // Module 6 — Road Accident Intelligence
  getAccidentsOverview: (signal?: AbortSignal) =>
    getJson<AccidentOverviewResponse>('/accidents/overview', signal),

  getAccidentsCoverage: (signal?: AbortSignal) =>
    getJson<AccidentCoverageResponse>('/accidents/coverage', signal),

  getAccidentsWards: (options?: { limit?: number; signal?: AbortSignal }) => {
    const qs = new URLSearchParams({ limit: String(options?.limit ?? 150) });
    return getJson<AccidentGeoJsonCollectionResponse>(`/accidents/wards?${qs.toString()}`, options?.signal);
  },

  getAccidentsH3: (resolution: 7 | 8 = 8, options?: { limit?: number; signal?: AbortSignal }) => {
    const qs = new URLSearchParams({
      resolution: String(resolution),
      limit: String(options?.limit ?? 1400),
    });
    return getJson<AccidentGeoJsonCollectionResponse>(`/accidents/h3?${qs.toString()}`, options?.signal);
  },

  getAccidentsHotspots: (signal?: AbortSignal) =>
    getJson<AccidentHotspotResponse>('/accidents/hotspots', signal),

  getAccidentsRoadNetwork: (signal?: AbortSignal) =>
    getJson<AccidentRoadNetworkResponse>('/accidents/road-network', signal),

  getAccidentsTemporal: (signal?: AbortSignal) =>
    getJson<AccidentTemporalResponse>('/accidents/temporal', signal),

  getAccidentsRelationships: (signal?: AbortSignal) =>
    getJson<AccidentRelationshipsResponse>('/accidents/relationships', signal),

  getAccidentsMethodology: (signal?: AbortSignal) =>
    getJson<AccidentMethodologyResponse>('/accidents/methodology', signal),

  // Module 7.5 — Transit Demand Forecasting (NYC Benchmark) & Kolkata Static Infrastructure
  getTransitCities: (signal?: AbortSignal) =>
    getJson<TransitCitiesResponse>('/transit/cities', signal),

  getTransitStations: (options?: { borough?: string; search?: string; limit?: number; signal?: AbortSignal }) => {
    const qs = new URLSearchParams({ limit: String(options?.limit ?? 500) });
    if (options?.borough) qs.set('borough', options.borough);
    if (options?.search) qs.set('search', options.search);
    return getJson<TransitStationsResponse>(`/transit/stations?${qs.toString()}`, options?.signal);
  },

  postTransitForecast: (
    body: { station_complex_id: string; horizon_hours: TransitHorizon; origin_timestamp_utc?: string },
    signal?: AbortSignal,
  ) =>
    postJson<TransitForecastResponse>('/transit/forecast', body, signal),

  getTransitModels: (signal?: AbortSignal) =>
    getJson<TransitModelsResponse>('/transit/models', signal),

  getTransitKolkataInfrastructure: (signal?: AbortSignal) =>
    getJson<TransitKolkataInfrastructureResponse>('/transit/kolkata-infrastructure', signal),

  getTransitLimitations: (signal?: AbortSignal) =>
    getJson<TransitLimitationsResponse>('/transit/limitations', signal),

  postTransitExplain: (
    body: { station_complex_id: string; horizon_hours: TransitHorizon; origin_timestamp_utc?: string },
    signal?: AbortSignal,
  ) =>
    postJson<TransitExplainResponse>('/transit/explain', body, signal),

  getTransitGlobalImportance: (signal?: AbortSignal) =>
    getJson<TransitGlobalImportanceResponse>('/transit/global-importance', signal),

  getTransitExplainMetadata: (signal?: AbortSignal) =>
    getJson<TransitExplainMetadataResponse>('/transit/explain-metadata', signal),

  // Module 9.3 — Urban What-if Scenario Analysis
  getScenarioCatalog: (pollutant = 'pm25', signal?: AbortSignal) =>
    getJson<ScenarioCatalog>(
      `/scenarios/catalog?pollutant=${encodeURIComponent(pollutant)}`,
      signal,
    ),

  postScenarioSimulate: (body: ScenarioRequest, signal?: AbortSignal) =>
    postJson<ScenarioResult>('/scenarios/simulate', body, signal),

  postScenarioCompare: (body: ScenarioCompareRequest, signal?: AbortSignal) =>
    postJson<ScenarioCompareResult>('/scenarios/compare', body, signal),

  getScenarioLimitations: (signal?: AbortSignal) =>
    getJson<ScenarioLimitationsResponse>('/scenarios/limitations', signal),

  // Module 10.9 — AI Urban Intelligence Assistant
  getAssistantStatus: (signal?: AbortSignal) =>
    getJson<AssistantStatusResponse>('/assistant/status', signal),

  getAssistantCapabilities: (signal?: AbortSignal) =>
    getJson<AssistantCapabilitiesResponse>('/assistant/capabilities', signal),

  postAssistantQuery: (body: AssistantQueryRequest, signal?: AbortSignal) =>
    postJson<AssistantQueryResponse>('/assistant/query', body, signal),

  postAssistantDocsSearch: (body: AssistantDocsSearchRequest, signal?: AbortSignal) =>
    postJson<AssistantDocsSearchResponse>('/assistant/docs/search', body, signal),
};
