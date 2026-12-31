"""M10.9 — Pydantic schemas for the Urban Intelligence Assistant API (/api/v1/assistant)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from urbanpulse.assistant.generation_schemas import (
    AssistantResponseStatus,
    Citation,
    ConflictNotice,
    ProviderId,
    ProviderMeta,
    ResponseVerbosity,
    ValidationReport,
)
from urbanpulse.assistant.retrieval_schemas import RetrievalHit, RetrievalStatus, RetrievalStrategy
from urbanpulse.assistant.routing_schemas import (
    ContextState,
    ExecutionAction,
    IntentCategory,
    RefusalReasonCode,
)


class HistoryTurn(BaseModel):
    """Bounded conversation turn supplied by the client."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class AssistantQueryRequest(BaseModel):
    """Validated request body for POST /api/v1/assistant/query."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=1, max_length=1000)
    history: list[HistoryTurn] = Field(default_factory=list, max_length=6)
    context_state: ContextState | None = None
    verbosity: ResponseVerbosity = ResponseVerbosity.CONCISE
    include_tool_traces: bool = True
    max_citations: int = Field(default=5, ge=1, le=10)

    @model_validator(mode="after")
    def _check_history_budget(self) -> AssistantQueryRequest:
        total_chars = sum(len(turn.content) for turn in self.history)
        if total_chars > 8000:
            raise ValueError("Combined conversation history exceeds 8000 characters.")
        return self


class ToolTraceEntry(BaseModel):
    """Sanitized execution trace entry for a single invoked analytical tool."""

    tool_name: str
    status: str
    duration_ms: float
    approved_views: list[str] = Field(default_factory=list)
    model_version: str | None = None
    error_code: str | None = None


class AssistantQueryResponse(BaseModel):
    """Grounded, citation-backed API response for POST /api/v1/assistant/query."""

    request_id: str
    trace_id: str
    status: AssistantResponseStatus
    intent: IntentCategory
    action: ExecutionAction
    verbosity: ResponseVerbosity
    refusal_code: RefusalReasonCode | None = None
    city_scope: list[str] = Field(default_factory=list)
    domain: str | None = None
    answer: str
    epistemic_labels: list[str] = Field(default_factory=list)
    provenance_badges: list[str] = Field(default_factory=list)
    units: dict[str, str] = Field(default_factory=dict)
    time_periods: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    conflicts: list[ConflictNotice] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    missing_notes: list[str] = Field(default_factory=list)
    suggested_followups: list[str] = Field(default_factory=list)
    ui_routes: list[str] = Field(default_factory=list)
    tool_traces: list[ToolTraceEntry] = Field(default_factory=list)
    context_state: ContextState = Field(default_factory=ContextState)
    provider_meta: ProviderMeta
    validation: ValidationReport
    duration_ms: float = Field(ge=0.0)


class AssistantDocsSearchRequest(BaseModel):
    """Validated request body for POST /api/v1/assistant/docs/search."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=10)
    module: str | None = Field(default=None, max_length=16)
    doc_type: str | None = Field(default=None, max_length=32)
    city_scope: str | None = Field(default=None, max_length=32)
    fresh_clone_only: bool = False


class AssistantDocsSearchResponse(BaseModel):
    """Structured documentation passage search response."""

    request_id: str
    query: str
    status: RetrievalStatus
    executed_strategy: RetrievalStrategy
    retrieval_mode: str
    embeddings_available: bool
    fallback_used: bool
    warning: str | None = None
    total_index_chunks: int
    returned_hits: int
    duration_ms: float
    hits: list[RetrievalHit] = Field(default_factory=list)


class AssistantStatusResponse(BaseModel):
    """Non-sensitive runtime status (zero secrets or absolute local paths)."""

    status: Literal["READY", "DEGRADED"]
    requested_provider: ProviderId
    active_model: str
    external_llm_enabled: bool
    provider_available: bool
    fallback_provider: ProviderId = ProviderId.DETERMINISTIC
    embeddings_available: bool
    docs_index_chunks: int
    registered_tools: int
    supported_cities: list[str]
    max_concurrent_requests: int
    request_timeout_seconds: float
    tool_timeout_seconds: float


class AssistantCapabilityItem(BaseModel):
    """Single machine-readable capability or refusal disclosure."""

    domain: str
    city_scope: list[str]
    support_tier: Literal["SUPPORTED", "LIMITED", "BLOCKED"]
    example_query: str
    notes: str


class AssistantCapabilitiesResponse(BaseModel):
    """Machine-readable assistant capabilities, registered read-only tools, and refusal codes."""

    supported_tools: list[dict[str, Any]]
    capabilities: list[AssistantCapabilityItem]
    refusal_codes: list[str]
    raw_sql_allowed: bool = False
