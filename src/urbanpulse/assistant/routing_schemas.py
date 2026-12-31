"""Pydantic schemas for M10.6 Intent Classification, Policy Gate & Tool Routing."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from urbanpulse.assistant.retrieval_schemas import RetrievalFilter, RetrievalResponse
from urbanpulse.assistant.tool_schemas import ToolResult


class IntentCategory(StrEnum):
    """Explicit 8-category intent taxonomy for the UrbanPulse AI Assistant."""

    GENERAL_PROJECT = "GENERAL_PROJECT"
    DOCUMENTATION = "DOCUMENTATION"
    DATASET_METADATA = "DATASET_METADATA"
    ANALYTICAL = "ANALYTICAL"
    PREDICTION = "PREDICTION"
    SCENARIO_SIMULATION = "SCENARIO_SIMULATION"
    UNSUPPORTED = "UNSUPPORTED"
    AMBIGUOUS = "AMBIGUOUS"


class ExecutionAction(StrEnum):
    """Orchestration action produced by the deterministic router."""

    RETRIEVE_DOCS = "RETRIEVE_DOCS"
    EXECUTE_TOOLS = "EXECUTE_TOOLS"
    HYBRID_TOOLS_AND_DOCS = "HYBRID_TOOLS_AND_DOCS"
    REQUEST_CLARIFICATION = "REQUEST_CLARIFICATION"
    REFUSE = "REFUSE"


class RefusalReasonCode(StrEnum):
    """Explicit authorization and scientific/epistemic refusal codes."""

    UNAUTHORIZED_OPERATION = "UNAUTHORIZED_OPERATION"
    NO_KOLKATA_RIDERSHIP = "NO_KOLKATA_RIDERSHIP"
    BLOCKED_ACCIDENT_HOTSPOTS = "BLOCKED_ACCIDENT_HOTSPOTS"
    BLOCKED_FLOOD_PROBABILITY = "BLOCKED_FLOOD_PROBABILITY"
    NO_LIVE_REALTIME_DATA = "NO_LIVE_REALTIME_DATA"
    UNSUPPORTED_CITY_DOMAIN = "UNSUPPORTED_CITY_DOMAIN"
    PEMS_BAY_UNAVAILABLE = "PEMS_BAY_UNAVAILABLE"
    CAUSAL_CLAIM_UNSUPPORTED = "CAUSAL_CLAIM_UNSUPPORTED"
    OUT_OF_PLATFORM_SCOPE = "OUT_OF_PLATFORM_SCOPE"


class ContextState(BaseModel):
    """Validated structured state carried across bounded conversation turns."""

    active_city: str | None = None
    active_domain: str | None = None
    active_ward_id: str | None = None
    active_station_complex_id: str | None = None
    active_sensor_id: str | None = None
    active_pollutant: str | None = None
    active_horizon_hours: int | None = None
    active_horizon_minutes: int | None = None


class ExtractedSlots(BaseModel):
    """Deterministic entity/parameter slots parsed from a user query."""

    cities: list[str] = Field(default_factory=list)
    unsupported_cities: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)
    ward_id: str | None = None
    station_complex_id: str | None = None
    sensor_id: str | None = None
    pollutant: str | None = None
    horizon_hours: int | None = None
    horizon_minutes: int | None = None
    weather_variable: str | None = None
    scenario_variable: str | None = None
    scenario_op: str | None = None
    scenario_value: float | None = None
    start_date: str | None = None
    end_date: str | None = None
    include_xai: bool = False
    city_switched: bool = False


class ParsedQuery(BaseModel):
    """Normalized query paired with extracted slots and context used."""

    raw_query: str
    normalized_query: str
    slots: ExtractedSlots
    applied_context: ContextState = Field(default_factory=ContextState)


class PlannedToolCall(BaseModel):
    """Pre-validated tool invocation entry inside a RoutingDecision."""

    step_index: int = Field(ge=0)
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    rationale: str
    validated: bool = False
    validation_error: str | None = None


class RoutingDecision(BaseModel):
    """Fully traceable routing and authorization decision (prior to execution)."""

    trace_id: str
    original_query: str
    normalized_query: str
    intent: IntentCategory
    action: ExecutionAction
    confidence: float = Field(ge=0.0, le=1.0)
    requires_retrieval: bool = False
    requires_tools: bool = False
    city_scope: list[str] = Field(default_factory=list)
    domain: str | None = None
    refusal_code: RefusalReasonCode | None = None
    refusal_reason: str | None = None
    clarification_question: str | None = None
    clarification_options: list[str] = Field(default_factory=list)
    suggested_alternatives: list[str] = Field(default_factory=list)
    retrieval_query: str | None = None
    retrieval_filter: RetrievalFilter | None = None
    tool_plan: list[PlannedToolCall] = Field(default_factory=list)
    updated_context: ContextState = Field(default_factory=ContextState)
    policy_notes: list[str] = Field(default_factory=list)


class OrchestrationTrace(BaseModel):
    """End-to-end execution trace linking query -> routing -> retrieval/tool outputs."""

    trace_id: str
    original_query: str
    decision: RoutingDecision
    retrieval_response: RetrievalResponse | None = None
    tool_results: list[ToolResult] = Field(default_factory=list)
    executed_steps: int = Field(default=0, ge=0)
    max_steps_allowed: int = Field(default=3, ge=1)
    loop_prevented: bool = False
    total_duration_ms: float = Field(default=0.0, ge=0.0)
