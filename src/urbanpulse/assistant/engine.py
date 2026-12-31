"""M10.7 — End-to-end UrbanPulseAssistantEngine wiring M10.4 + M10.5 + M10.6 + M10.7."""

from __future__ import annotations

from pathlib import Path

from urbanpulse.assistant.generation_schemas import (
    GeneratedAnswer,
    ProviderConfig,
    ResponseVerbosity,
)
from urbanpulse.assistant.generator import GroundedAnswerGenerator
from urbanpulse.assistant.knowledge_prep import DEFAULT_KNOWLEDGE_OUTPUT_DIR
from urbanpulse.assistant.providers import LLMProvider, build_provider
from urbanpulse.assistant.retrieval import KnowledgeRetriever
from urbanpulse.assistant.router import IntentRouter, RoutingOrchestrator
from urbanpulse.assistant.routing_schemas import ContextState
from urbanpulse.assistant.tool_schemas import ToolExecutionConfig
from urbanpulse.assistant.tools import ToolExecutor, build_default_tool_registry
from urbanpulse.common.config import get_repo_root


class UrbanPulseAssistantEngine:
    """Unified grounded assistant facade (independent of HTTP/UI frameworks)."""

    def __init__(
        self,
        orchestrator: RoutingOrchestrator,
        generator: GroundedAnswerGenerator,
    ) -> None:
        self.orchestrator = orchestrator
        self.generator = generator

    def ask(
        self,
        query: str,
        *,
        context_state: ContextState | None = None,
        verbosity: ResponseVerbosity = ResponseVerbosity.CONCISE,
    ) -> GeneratedAnswer:
        trace = self.orchestrator.handle(query, context_state=context_state)
        return self.generator.generate(trace, verbosity=verbosity)

    @classmethod
    def from_workspace(
        cls,
        *,
        repo_root: Path | None = None,
        provider_config: ProviderConfig | None = None,
        provider: LLMProvider | None = None,
        tool_timeout_seconds: float = 15.0,
        max_answer_chars: int = 8000,
    ) -> UrbanPulseAssistantEngine:
        root = (repo_root or get_repo_root()).resolve()
        registry = build_default_tool_registry(repo_root=root)
        router = IntentRouter(registry, max_query_chars=1000, max_tool_calls=3)
        retriever = KnowledgeRetriever.from_store(
            root / DEFAULT_KNOWLEDGE_OUTPUT_DIR,
            allow_missing=True,
        )
        executor = ToolExecutor(
            registry,
            config=ToolExecutionConfig(timeout_seconds=tool_timeout_seconds, max_calls_per_turn=3),
        )
        orchestrator = RoutingOrchestrator(router, retriever, executor, max_tool_calls=3)
        resolved_provider = provider or build_provider(provider_config)
        generator = GroundedAnswerGenerator(resolved_provider, max_answer_chars=max_answer_chars)
        return cls(orchestrator=orchestrator, generator=generator)
