export type AssistantResponseStatus =
  | 'ANSWERED'
  | 'ANSWERED_WITH_CAVEATS'
  | 'PARTIAL_DATA'
  | 'UNAVAILABLE'
  | 'REFUSED_OUT_OF_SCOPE'
  | 'CLARIFICATION_NEEDED';

export type ResponseVerbosity = 'concise' | 'detailed';

export type ProviderId =
  | 'deterministic'
  | 'ollama'
  | 'openai_compatible'
  | 'gemini'
  | 'anthropic';

export type IntentCategory =
  | 'GENERAL_PROJECT'
  | 'DOCUMENTATION'
  | 'DATASET_METADATA'
  | 'ANALYTICAL'
  | 'PREDICTION'
  | 'SCENARIO_SIMULATION'
  | 'UNSUPPORTED'
  | 'AMBIGUOUS';

export type ExecutionAction =
  | 'RETRIEVE_DOCS'
  | 'EXECUTE_TOOLS'
  | 'HYBRID_TOOLS_AND_DOCS'
  | 'REQUEST_CLARIFICATION'
  | 'REFUSE';

export type RefusalReasonCode =
  | 'UNAUTHORIZED_OPERATION'
  | 'NO_KOLKATA_RIDERSHIP'
  | 'BLOCKED_ACCIDENT_HOTSPOTS'
  | 'BLOCKED_FLOOD_PROBABILITY'
  | 'NO_LIVE_REALTIME_DATA'
  | 'UNSUPPORTED_CITY_DOMAIN'
  | 'PEMS_BAY_UNAVAILABLE'
  | 'CAUSAL_CLAIM_UNSUPPORTED'
  | 'OUT_OF_PLATFORM_SCOPE';

export interface ContextState {
  active_city: string | null;
  active_domain: string | null;
  active_ward_id: string | null;
  active_station_complex_id: string | null;
  active_sensor_id: string | null;
  active_pollutant: string | null;
  active_horizon_hours: number | null;
  active_horizon_minutes: number | null;
}

export interface HistoryTurn {
  role: 'user' | 'assistant';
  content: string;
}

export interface Citation {
  citation_id: number;
  source_type: 'DOCUMENTATION' | 'ANALYTICAL_TOOL' | 'MODEL_ARTIFACT' | 'STATIC_INDEX';
  source_id: string;
  title: string;
  section: string | null;
  excerpt: string | null;
  provenance_badges: string[];
  ui_route: string | null;
}

export interface ConflictNotice {
  topic: string;
  sources: string[];
  summary: string;
  severity: 'INFO' | 'WARNING';
}

export interface ProviderMeta {
  requested_provider: ProviderId;
  executed_provider: ProviderId;
  model_name: string;
  llm_used: boolean;
  fallback_used: boolean;
  fallback_reason: string | null;
  validator_passed: boolean;
  validation_violations: string[];
}

export interface ValidationReport {
  passed: boolean;
  ungrounded_numbers: string[];
  forbidden_claims: string[];
  missing_attributions: string[];
}

export interface ToolTraceEntry {
  tool_name: string;
  status: string;
  duration_ms: number;
  approved_views: string[];
  model_version: string | null;
  error_code: string | null;
}

export interface AssistantQueryRequest {
  query: string;
  history: HistoryTurn[];
  context_state: ContextState | null;
  verbosity: ResponseVerbosity;
  include_tool_traces: boolean;
  max_citations: number;
}

export interface AssistantQueryResponse {
  request_id: string;
  trace_id: string;
  status: AssistantResponseStatus;
  intent: IntentCategory;
  action: ExecutionAction;
  verbosity: ResponseVerbosity;
  refusal_code: RefusalReasonCode | null;
  city_scope: string[];
  domain: string | null;
  answer: string;
  epistemic_labels: string[];
  provenance_badges: string[];
  units: Record<string, string>;
  time_periods: string[];
  citations: Citation[];
  conflicts: ConflictNotice[];
  limitations: string[];
  missing_notes: string[];
  suggested_followups: string[];
  ui_routes: string[];
  tool_traces: ToolTraceEntry[];
  context_state: ContextState;
  provider_meta: ProviderMeta;
  validation: ValidationReport;
  duration_ms: number;
}

export interface RetrievalHit {
  rank: number;
  score: number;
  score_components: Record<string, number>;
  chunk_id: string;
  doc_id: string;
  source_path: string;
  source_type: string;
  doc_type: string;
  module: string;
  city_scope: string;
  title: string;
  heading_breadcrumb: string;
  version: string;
  content_sha256: string;
  chunk_sha256: string;
  fresh_clone_reproducible: boolean;
  char_count: number;
  text: string;
  excerpt: string;
}

export interface AssistantDocsSearchRequest {
  query: string;
  top_k: number;
  module?: string | null;
  doc_type?: string | null;
  city_scope?: string | null;
  fresh_clone_only?: boolean;
}

export interface AssistantDocsSearchResponse {
  request_id: string;
  query: string;
  status: 'OK' | 'NO_RESULTS' | 'EMPTY_INDEX' | 'NO_MATCHING_DOCUMENTS';
  executed_strategy: string;
  retrieval_mode: string;
  embeddings_available: boolean;
  fallback_used: boolean;
  warning: string | null;
  total_index_chunks: number;
  returned_hits: number;
  duration_ms: number;
  hits: RetrievalHit[];
}

export interface AssistantStatusResponse {
  status: 'READY' | 'DEGRADED';
  requested_provider: ProviderId;
  active_model: string;
  external_llm_enabled: boolean;
  provider_available: boolean;
  fallback_provider: ProviderId;
  embeddings_available: boolean;
  docs_index_chunks: number;
  registered_tools: number;
  supported_cities: string[];
  max_concurrent_requests: number;
  request_timeout_seconds: number;
  tool_timeout_seconds: number;
}

export interface AssistantCapabilityItem {
  domain: string;
  city_scope: string[];
  support_tier: 'SUPPORTED' | 'LIMITED' | 'BLOCKED';
  example_query: string;
  notes: string;
}

export interface AssistantCapabilitiesResponse {
  supported_tools: Array<{
    tool_name: string;
    description: string;
    domain: string;
    city_scope: string[];
    provenance_badges: string[];
    read_only: boolean;
  }>;
  capabilities: AssistantCapabilityItem[];
  refusal_codes: string[];
  raw_sql_allowed: boolean;
}
