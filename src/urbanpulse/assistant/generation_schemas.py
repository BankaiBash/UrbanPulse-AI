"""Pydantic schemas for M10.7 Grounded Answer Generation, Providers & Evidence Validation."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, SecretStr

from urbanpulse.assistant.routing_schemas import (
    ContextState,
    ExecutionAction,
    IntentCategory,
    RefusalReasonCode,
)


class AssistantResponseStatus(StrEnum):
    """Final user-facing response status."""

    ANSWERED = "ANSWERED"
    ANSWERED_WITH_CAVEATS = "ANSWERED_WITH_CAVEATS"
    PARTIAL_DATA = "PARTIAL_DATA"
    UNAVAILABLE = "UNAVAILABLE"
    REFUSED_OUT_OF_SCOPE = "REFUSED_OUT_OF_SCOPE"
    CLARIFICATION_NEEDED = "CLARIFICATION_NEEDED"


class ResponseVerbosity(StrEnum):
    """User-selectable answer detail level."""

    CONCISE = "concise"
    DETAILED = "detailed"


class ProviderId(StrEnum):
    """Supported provider-agnostic synthesis backends."""

    DETERMINISTIC = "deterministic"
    OLLAMA = "ollama"
    OPENAI_COMPATIBLE = "openai_compatible"
    GEMINI = "gemini"
    ANTHROPIC = "anthropic"


class Citation(BaseModel):
    """Traceable source reference attached outside LLM prose."""

    citation_id: int = Field(ge=1)
    source_type: Literal["DOCUMENTATION", "ANALYTICAL_TOOL", "MODEL_ARTIFACT", "STATIC_INDEX"]
    source_id: str
    title: str
    section: str | None = None
    excerpt: str | None = None
    provenance_badges: list[str] = Field(default_factory=list)
    ui_route: str | None = None


class ConflictNotice(BaseModel):
    """Explicit disclosure when evidence sources diverge or partially disagree."""

    topic: str
    sources: list[str]
    summary: str
    severity: Literal["INFO", "WARNING"] = "WARNING"


class EvidenceBundle(BaseModel):
    """Immutable verified evidence package assembled from M10.4 retrieval & M10.5 tools."""

    trace_id: str
    query: str
    intent: IntentCategory
    action: ExecutionAction
    city_scope: list[str] = Field(default_factory=list)
    domain: str | None = None
    facts: list[str] = Field(default_factory=list)
    doc_passages: list[dict[str, Any]] = Field(default_factory=list)
    tool_summaries: list[dict[str, Any]] = Field(default_factory=list)
    epistemic_labels: list[str] = Field(default_factory=list)
    provenance_badges: list[str] = Field(default_factory=list)
    units: dict[str, str] = Field(default_factory=dict)
    time_periods: list[str] = Field(default_factory=list)
    model_versions: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    conflicts: list[ConflictNotice] = Field(default_factory=list)
    missing_notes: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    ui_routes: list[str] = Field(default_factory=list)
    has_partial_evidence: bool = False
    has_any_evidence: bool = False


class ProviderConfig(BaseModel):
    """Configuration for optional LLM synthesis backend (secrets protected via SecretStr)."""

    provider_id: ProviderId = ProviderId.DETERMINISTIC
    model_name: str = "deterministic-template-v1"
    base_url: str | None = None
    api_key: SecretStr | None = None
    timeout_seconds: float = Field(default=20.0, gt=0.5, le=120.0)
    max_tokens: int = Field(default=768, ge=64, le=2048)
    temperature: float = Field(default=0.0, ge=0.0, le=0.5)


class ProviderMeta(BaseModel):
    """Honest runtime metadata disclosing whether an LLM or deterministic fallback ran."""

    requested_provider: ProviderId
    executed_provider: ProviderId
    model_name: str
    llm_used: bool
    fallback_used: bool = False
    fallback_reason: str | None = None
    validator_passed: bool = True
    validation_violations: list[str] = Field(default_factory=list)


class ValidationReport(BaseModel):
    """Outcome of post-generation numeric, claim, and attribution checks."""

    passed: bool
    ungrounded_numbers: list[str] = Field(default_factory=list)
    forbidden_claims: list[str] = Field(default_factory=list)
    missing_attributions: list[str] = Field(default_factory=list)


class GeneratedAnswer(BaseModel):
    """Final grounded assistant output with immutable provenance and validation metadata."""

    trace_id: str
    status: AssistantResponseStatus
    intent: IntentCategory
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
    context_state: ContextState = Field(default_factory=ContextState)
    provider_meta: ProviderMeta
    validation: ValidationReport
    evidence_summary: dict[str, Any] = Field(default_factory=dict)
