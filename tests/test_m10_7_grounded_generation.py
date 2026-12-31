"""Tests for M10.7 Grounded Answer Generation, Evidence Validation & Provider Fallback."""

from __future__ import annotations

import json

import httpx
from pydantic import SecretStr

from urbanpulse.assistant.engine import UrbanPulseAssistantEngine
from urbanpulse.assistant.generation_schemas import (
    AssistantResponseStatus,
    ProviderConfig,
    ProviderId,
    ResponseVerbosity,
)
from urbanpulse.assistant.generator import GroundedAnswerGenerator
from urbanpulse.assistant.providers import (
    AnthropicProvider,
    GeminiProvider,
    OllamaProvider,
    OpenAICompatibleProvider,
    ProviderOutput,
    SynthesisRequest,
)
from urbanpulse.assistant.routing_schemas import (
    ExecutionAction,
    IntentCategory,
    OrchestrationTrace,
    RoutingDecision,
)
from urbanpulse.assistant.tool_schemas import ToolResult, ToolStatus
from urbanpulse.common.config import get_repo_root


class _StubLLMProvider:
    def __init__(
        self,
        text: str,
        *,
        provider_id: ProviderId = ProviderId.OPENAI_COMPATIBLE,
        available: bool = True,
    ) -> None:
        self.provider_id = provider_id
        self.model_name = "stub-llm-v1"
        self._text = text
        self._available = available

    def is_available(self) -> bool:
        return self._available

    def synthesize(self, request: SynthesisRequest) -> ProviderOutput:
        return ProviderOutput(
            text=self._text,
            provider_id=self.provider_id,
            model_name=self.model_name,
            llm_used=True,
        )


def _trace_with_tools(
    tool_results: list[ToolResult],
    *,
    query: str = "test query",
    city_scope: list[str] | None = None,
    domain: str = "weather",
) -> OrchestrationTrace:
    dec = RoutingDecision(
        trace_id="rt_m10_7_test",
        original_query=query,
        normalized_query=query.lower(),
        intent=IntentCategory.ANALYTICAL,
        action=ExecutionAction.EXECUTE_TOOLS,
        confidence=0.9,
        requires_tools=True,
        city_scope=city_scope or ["kolkata"],
        domain=domain,
    )
    return OrchestrationTrace(
        trace_id=dec.trace_id,
        original_query=query,
        decision=dec,
        tool_results=tool_results,
        executed_steps=len(tool_results),
    )


def test_live_evidence_usage_concise_detailed_and_attribution() -> None:
    engine = UrbanPulseAssistantEngine.from_workspace(repo_root=get_repo_root())

    # Kolkata weather time series — concise vs detailed
    q_wx = "Show average Kolkata temperature between 2024-05-01 and 2024-05-31"
    a_concise = engine.ask(q_wx, verbosity=ResponseVerbosity.CONCISE)
    a_detailed = engine.ask(q_wx, verbosity=ResponseVerbosity.DETAILED)
    assert a_concise.status == AssistantResponseStatus.ANSWERED_WITH_CAVEATS
    assert a_concise.provider_meta.llm_used is False
    assert a_concise.validation.passed is True
    assert a_concise.units == {"temperature_2m": "°C"}
    assert a_concise.citations
    assert len(a_detailed.answer) >= len(a_concise.answer)
    assert "Coverage & details:" in a_detailed.answer

    # Flood susceptibility — epistemic honesty
    a_flood = engine.ask("Show Kolkata ward 45 flood susceptibility score")
    assert a_flood.status == AssistantResponseStatus.ANSWERED_WITH_CAVEATS
    assert "RULE_BASED_INDEX" in a_flood.provenance_badges
    assert "not a calibrated flood probability" in a_flood.answer.lower()
    assert a_flood.ui_routes == ["/flood"]

    # NYC transit 1h forecast + M8 XAI
    a_nyc = engine.ask("Forecast 1h NYC MTA transit demand for station 1 and explain drivers")
    assert a_nyc.status == AssistantResponseStatus.ANSWERED_WITH_CAVEATS
    assert a_nyc.city_scope == ["nyc"]
    assert "passengers/hour" in a_nyc.answer

    # M9 scenario simulation — explicitly non-causal
    a_scen = engine.ask("Simulate +2°C temperature scenario on NYC transit station 1 at 1h")
    assert a_scen.status == AssistantResponseStatus.ANSWERED_WITH_CAVEATS
    assert "MODEL_BASED_SENSITIVITY_ESTIMATE" in a_scen.provenance_badges
    assert "non-causal" in a_scen.answer.lower()

    # Documentation RAG
    a_doc = engine.ask("How did M7 handle the DST fallback gap architecture?")
    assert a_doc.citations
    assert "DOCUMENTATION" in a_doc.provenance_badges
    assert all(not c.source_id.startswith("/") and ":/" not in c.source_id for c in a_doc.citations)


def test_missing_and_partial_evidence() -> None:
    gen = GroundedAnswerGenerator()

    # Zero evidence (all tools failed) -> UNAVAILABLE
    t_empty = _trace_with_tools(
        [
            ToolResult(
                tool_name="weather_eda_summary",
                status=ToolStatus.UNAVAILABLE,
                domain="weather",
                error_code="ARTIFACT_UNAVAILABLE",
                error_message="DuckDB unavailable.",
            )
        ]
    )
    a_empty = gen.generate(t_empty)
    assert a_empty.status == AssistantResponseStatus.UNAVAILABLE
    assert a_empty.missing_notes
    assert "unavailable" in a_empty.answer.lower()

    # Partial evidence (1 OK + 1 TIMEOUT) -> PARTIAL_DATA
    t_partial = _trace_with_tools(
        [
            ToolResult(
                tool_name="time_series_summary",
                status=ToolStatus.OK,
                city_scope=["kolkata"],
                domain="weather",
                provenance_badges=["MODEL_PREDICTED"],
                units={"temperature_2m": "°C"},
                approved_views=["kolkata_weather_hourly"],
                data={
                    "dataset_id": "kolkata_weather_hourly",
                    "metric": "temperature_2m",
                    "unit": "°C",
                    "non_null_rows": 744,
                    "null_rows": 0,
                    "mean": 31.2,
                    "median": 31.0,
                    "min": 25.0,
                    "max": 38.5,
                    "p95": 36.4,
                    "coverage_start_utc": "2024-05-01T00:00:00+00:00",
                    "coverage_end_utc": "2024-05-31T23:00:00+00:00",
                },
            ),
            ToolResult(
                tool_name="air_quality_analytics",
                status=ToolStatus.TIMEOUT,
                city_scope=["kolkata"],
                domain="air_quality",
                error_code="TOOL_TIMEOUT",
                error_message="Timed out after 10s.",
            ),
        ]
    )
    a_partial = gen.generate(t_partial)
    assert a_partial.status == AssistantResponseStatus.PARTIAL_DATA
    assert "31.2" in a_partial.answer
    assert "Incomplete or unavailable data:" in a_partial.answer
    assert a_partial.conflicts


def test_conflicting_evidence_surfaced_explicitly() -> None:
    gen = GroundedAnswerGenerator()
    t_conflict = _trace_with_tools(
        [
            ToolResult(
                tool_name="source_a",
                status=ToolStatus.OK,
                city_scope=["kolkata"],
                domain="air_quality",
                provenance_badges=["REAL_OBSERVED"],
                units={"pm25": "µg/m³"},
                data={"metric": "pm25", "mean": 118.4},
            ),
            ToolResult(
                tool_name="source_b",
                status=ToolStatus.OK,
                city_scope=["kolkata"],
                domain="air_quality",
                provenance_badges=["MODEL_PREDICTED"],
                units={"pm25": "µg/m³"},
                data={"metric": "pm25", "mean": 62.1},
            ),
        ]
    )
    ans = gen.generate(t_conflict)
    assert ans.status == AssistantResponseStatus.ANSWERED_WITH_CAVEATS
    assert len(ans.conflicts) == 1
    assert "118.4" in ans.conflicts[0].summary
    assert "62.1" in ans.conflicts[0].summary
    assert "Source differences / conflicts:" in ans.answer


def test_unsupported_and_ambiguous_questions() -> None:
    engine = UrbanPulseAssistantEngine.from_workspace(
        repo_root=get_repo_root(),
        provider=_StubLLMProvider("Should never be called"),
    )
    ref = engine.ask("Predict Kolkata metro ridership tomorrow")
    assert ref.status == AssistantResponseStatus.REFUSED_OUT_OF_SCOPE
    assert ref.provider_meta.llm_used is False
    assert ref.suggested_followups

    amb = engine.ask("Forecast")
    assert amb.status == AssistantResponseStatus.CLARIFICATION_NEEDED
    assert amb.provider_meta.llm_used is False
    assert amb.suggested_followups


def test_validator_rejects_fabricated_numbers_and_forbidden_claims() -> None:
    base_trace = _trace_with_tools(
        [
            ToolResult(
                tool_name="time_series_summary",
                status=ToolStatus.OK,
                city_scope=["nyc"],
                domain="transit",
                provenance_badges=["MODEL_PREDICTED"],
                units={"ridership": "entries/hour"},
                approved_views=["nyc_mta_hourly_ridership"],
                data={
                    "dataset_id": "nyc_mta_ridership",
                    "metric": "ridership",
                    "unit": "entries/hour",
                    "non_null_rows": 100,
                    "null_rows": 0,
                    "mean": 450.5,
                    "median": 420.0,
                    "min": 10.0,
                    "max": 900.0,
                    "p95": 820.0,
                    "coverage_start_utc": "2026-01-01T00:00:00+00:00",
                    "coverage_end_utc": "2026-01-05T00:00:00+00:00",
                },
            )
        ],
        city_scope=["nyc"],
        domain="transit",
    )

    bad_outputs = [
        ("The mean ridership was 999.42 entries/hour [1].", "ungrounded_number:999.42"),
        ("There is a flood probability of 450.5% [1].", "forbidden_claim:flood_probability_claim"),
        ("This causes a permanent drop of 10 entries/hour [1].", "forbidden_claim:causal_claim"),
        ("Kolkata ridership averaged 450.5 entries/hour [1].", "forbidden_claim:cross_city_attribution_kolkata_for_nyc"),
    ]
    for bad_text, expected_violation in bad_outputs:
        gen = GroundedAnswerGenerator(provider=_StubLLMProvider(bad_text))
        ans = gen.generate(base_trace)
        assert ans.provider_meta.llm_used is False
        assert ans.provider_meta.fallback_used is True
        assert ans.provider_meta.fallback_reason == "EVIDENCE_VALIDATION_FAILED"
        assert ans.provider_meta.executed_provider == ProviderId.DETERMINISTIC
        assert expected_violation in ans.provider_meta.validation_violations
        assert "450.5" in ans.answer

    # Valid grounded LLM response passes without fallback
    good_gen = GroundedAnswerGenerator(
        provider=_StubLLMProvider(
            "NYC MTA model-predicted ridership averaged 450.5 entries/hour (not Kolkata) [1]."
        )
    )
    good = good_gen.generate(base_trace)
    assert good.provider_meta.llm_used is True
    assert good.provider_meta.fallback_used is False
    assert good.validation.passed is True


def test_http_provider_adapters_and_failure_fallbacks() -> None:
    trace = _trace_with_tools(
        [
            ToolResult(
                tool_name="time_series_summary",
                status=ToolStatus.OK,
                city_scope=["kolkata"],
                domain="weather",
                provenance_badges=["MODEL_PREDICTED"],
                units={"temperature_2m": "°C"},
                approved_views=["kolkata_weather_hourly"],
                data={
                    "dataset_id": "kolkata_weather_hourly",
                    "metric": "temperature_2m",
                    "unit": "°C",
                    "non_null_rows": 744,
                    "null_rows": 0,
                    "mean": 29.5,
                    "median": 29.0,
                    "min": 24.0,
                    "max": 35.0,
                    "p95": 34.0,
                    "coverage_start_utc": "2024-05-01T00:00:00+00:00",
                    "coverage_end_utc": "2024-05-31T23:00:00+00:00",
                },
            )
        ]
    )

    grounded_text = "Kolkata ERA5 model-predicted temperature averaged 29.5 °C [1]."

    # 1. Ollama success
    ollama_client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, json={"message": {"content": grounded_text}})
        )
    )
    ollama = OllamaProvider(
        ProviderConfig(provider_id=ProviderId.OLLAMA, model_name="qwen2.5:3b"),
        http_client=ollama_client,
    )
    a_ollama = GroundedAnswerGenerator(provider=ollama).generate(trace)
    assert a_ollama.provider_meta.llm_used is True
    assert a_ollama.provider_meta.executed_provider == ProviderId.OLLAMA

    # 2. OpenAI-compatible success
    oai_client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                200,
                json={"choices": [{"message": {"content": grounded_text}}]},
            )
        )
    )
    oai = OpenAICompatibleProvider(
        ProviderConfig(
            provider_id=ProviderId.OPENAI_COMPATIBLE,
            model_name="gpt-4o-mini",
            api_key=SecretStr("test-placeholder-key"),
        ),
        http_client=oai_client,
    )
    assert GroundedAnswerGenerator(provider=oai).generate(trace).provider_meta.llm_used is True

    # 3. Gemini success
    gem_client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": grounded_text}]}}]},
            )
        )
    )
    gem = GeminiProvider(
        ProviderConfig(
            provider_id=ProviderId.GEMINI,
            model_name="gemini-2.0-flash",
            api_key=SecretStr("test-placeholder-key"),
        ),
        http_client=gem_client,
    )
    assert GroundedAnswerGenerator(provider=gem).generate(trace).provider_meta.llm_used is True

    # 4. Anthropic success
    ant_client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _r: httpx.Response(200, json={"content": [{"text": grounded_text}]})
        )
    )
    ant = AnthropicProvider(
        ProviderConfig(
            provider_id=ProviderId.ANTHROPIC,
            model_name="claude-3-5-haiku-latest",
            api_key=SecretStr("test-placeholder-key"),
        ),
        http_client=ant_client,
    )
    assert GroundedAnswerGenerator(provider=ant).generate(trace).provider_meta.llm_used is True

    # 5. Failure cases -> honest deterministic fallback (llm_used=False)
    def _raise_timeout(_r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout")

    for transport in (
        httpx.MockTransport(lambda _r: httpx.Response(500, text="server error")),
        httpx.MockTransport(_raise_timeout),
        httpx.MockTransport(lambda _r: httpx.Response(200, content=b"{bad json")),
    ):
        failing = OllamaProvider(
            ProviderConfig(provider_id=ProviderId.OLLAMA, model_name="qwen2.5:3b"),
            http_client=httpx.Client(transport=transport),
        )
        ans = GroundedAnswerGenerator(provider=failing).generate(trace)
        assert ans.provider_meta.llm_used is False
        assert ans.provider_meta.fallback_used is True
        assert ans.provider_meta.fallback_reason == "PROVIDER_ERROR"
        assert ans.provider_meta.executed_provider == ProviderId.DETERMINISTIC
        assert "29.5" in ans.answer

    # 6. Missing API key -> PROVIDER_UNAVAILABLE honest fallback
    no_key = GeminiProvider(
        ProviderConfig(provider_id=ProviderId.GEMINI, model_name="gemini-2.0-flash", api_key=None)
    )
    ans_nk = GroundedAnswerGenerator(provider=no_key).generate(trace)
    assert ans_nk.provider_meta.llm_used is False
    assert ans_nk.provider_meta.fallback_used is True
    assert ans_nk.provider_meta.fallback_reason == "PROVIDER_UNAVAILABLE"

    # Suppress unused import warning check
    assert json.loads('{"ok": true}')["ok"] is True
