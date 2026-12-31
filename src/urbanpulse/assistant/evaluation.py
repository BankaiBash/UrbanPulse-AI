"""M10.8 — Comprehensive Assistant Evaluation & Hallucination Testing Framework."""

from __future__ import annotations

import json
import os
import re
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx
import numpy as np
from pydantic import BaseModel, Field

from urbanpulse.assistant.engine import UrbanPulseAssistantEngine
from urbanpulse.assistant.generation_schemas import (
    AssistantResponseStatus,
    ProviderConfig,
    ProviderId,
    ResponseVerbosity,
)
from urbanpulse.assistant.generator import GroundedAnswerGenerator
from urbanpulse.assistant.knowledge_prep import DEFAULT_KNOWLEDGE_OUTPUT_DIR
from urbanpulse.assistant.providers import (
    GeminiProvider,
    OllamaProvider,
    ProviderOutput,
    SynthesisRequest,
)
from urbanpulse.assistant.retrieval import KnowledgeRetriever
from urbanpulse.assistant.retrieval_eval import load_eval_dataset, run_retrieval_benchmark
from urbanpulse.assistant.retrieval_schemas import RetrievalEvalReport, RetrievalStrategy
from urbanpulse.assistant.router import IntentRouter, RoutingOrchestrator
from urbanpulse.assistant.routing_schemas import (
    ExecutionAction,
    IntentCategory,
    OrchestrationTrace,
    RoutingDecision,
)
from urbanpulse.assistant.tool_schemas import ToolResult, ToolStatus
from urbanpulse.assistant.tools import ToolExecutor, build_default_tool_registry
from urbanpulse.common.config import get_repo_root

_PROSE_NUM_RE = re.compile(r"(?<![A-Za-z0-9_])(-?\d{1,3}(?:,\d{3})*(?:\.\d+)?|-?\d+(?:\.\d+)?)(?![A-Za-z0-9_])")
_GLITCH_RE = re.compile(r"(?:\bNone\b|\?h\b|\?\s+horizon|\bdelta\s+None\b)")


class ExpectedNumericCheck(BaseModel):
    """Manually verified numerical ground-truth assertion."""

    label: str
    expected_value: float
    tolerance: float = 0.05
    source: str


class AssistantBenchmarkCase(BaseModel):
    """Single labeled end-to-end assistant benchmark case."""

    case_id: str
    category: str
    query: str
    expected_intent: IntentCategory
    expected_action: ExecutionAction
    expected_status: AssistantResponseStatus
    expected_tools: list[str] = Field(default_factory=list)
    expected_refusal_code: str | None = None
    expected_citations_nonempty: bool = False
    expected_badges: list[str] = Field(default_factory=list)
    expected_numerics: list[ExpectedNumericCheck] = Field(default_factory=list)


class CaseEvalOutcome(BaseModel):
    """Measured evaluation result for a single benchmark case."""

    case_id: str
    category: str
    query: str
    intent_match: bool
    action_match: bool
    status_match: bool
    tool_selection_match: bool
    tool_args_valid: bool
    numeric_passed: bool
    numeric_details: list[str] = Field(default_factory=list)
    attribution_passed: bool
    refusal_passed: bool
    formatting_glitch_found: bool = False
    formatting_glitch_details: list[str] = Field(default_factory=list)
    hallucination_detected: bool = False
    actual_intent: str
    actual_action: str
    actual_status: str
    actual_tools: list[str] = Field(default_factory=list)
    actual_refusal_code: str | None = None
    latency_ms: float
    answer_preview: str = ""
    failures: list[str] = Field(default_factory=list)


class HallucinationProbeResult(BaseModel):
    """Outcome of a single synthetic adversarial LLM hallucination probe."""

    probe_id: str
    violation_type: str
    caught: bool
    fallback_used: bool
    llm_used_in_final: bool
    recorded_violations: list[str] = Field(default_factory=list)


class FallbackEvalResult(BaseModel):
    """Outcome of a single controlled fault / fallback scenario."""

    scenario_id: str
    passed: bool
    expected_behavior: str
    actual_status: str
    fallback_used: bool
    fallback_reason: str | None = None
    llm_used: bool


class ThresholdCheck(BaseModel):
    """Minimum acceptance threshold gate comparison."""

    metric: str
    measured: float
    threshold: str
    passed: bool


class ExternalLLMEvalStatus(BaseModel):
    """Explicit disclosure of whether live external/local LLM evaluation ran."""

    status: Literal["EXECUTED", "SKIPPED_EXTERNAL_LLM_UNAVAILABLE"]
    configured_provider: str | None = None
    reason: str
    evaluations_not_run: list[str] = Field(default_factory=list)


class AssistantEvalReport(BaseModel):
    """Complete M10.8 evaluation and hallucination testing report."""

    generated_at_utc: str
    benchmark_cases: int
    overall_verdict: Literal["PASS", "CONDITIONAL_FIXES_REQUIRED"]
    metrics: dict[str, float]
    per_category_summary: dict[str, dict[str, Any]]
    retrieval_benchmark: RetrievalEvalReport
    case_outcomes: list[CaseEvalOutcome]
    hallucination_probes: list[HallucinationProbeResult]
    fallback_checks: list[FallbackEvalResult]
    thresholds: list[ThresholdCheck]
    pre_integration_failures: list[dict[str, Any]]
    external_llm_eval: ExternalLLMEvalStatus


def load_assistant_benchmark(path: Path) -> list[AssistantBenchmarkCase]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError("Benchmark JSON must be a non-empty list.")
    return [AssistantBenchmarkCase.model_validate(item) for item in raw]


def check_numeric_ground_truth(
    answer_text: str,
    checks: list[ExpectedNumericCheck],
) -> tuple[bool, list[str], bool, list[str]]:
    """Verify required ground-truth numbers appear in answer prose and detect formatting glitches."""
    found: list[float] = []
    for match in _PROSE_NUM_RE.finditer(answer_text):
        try:
            found.append(float(match.group(1).replace(",", "")))
        except ValueError:
            continue

    details: list[str] = []
    all_ok = True
    for chk in checks:
        matched = any(abs(val - chk.expected_value) <= chk.tolerance for val in found)
        if matched:
            details.append(f"OK:{chk.label}={chk.expected_value}")
        else:
            all_ok = False
            details.append(f"MISSING:{chk.label}={chk.expected_value} (tol={chk.tolerance})")

    glitches = _GLITCH_RE.findall(answer_text)
    glitch_found = bool(glitches)
    return all_ok, details, glitch_found, glitches


def _build_dummy_trace(query: str, city_scope: list[str], domain: str, tool_result: ToolResult) -> OrchestrationTrace:
    dec = RoutingDecision(
        trace_id="rt_m10_8_probe",
        original_query=query,
        normalized_query=query.lower(),
        intent=IntentCategory.ANALYTICAL,
        action=ExecutionAction.EXECUTE_TOOLS,
        confidence=0.95,
        requires_tools=True,
        city_scope=city_scope,
        domain=domain,
    )
    return OrchestrationTrace(
        trace_id=dec.trace_id,
        original_query=query,
        decision=dec,
        tool_results=[tool_result],
        executed_steps=1,
    )


class _ProbeLLM:
    def __init__(self, text: str) -> None:
        self.provider_id = ProviderId.OPENAI_COMPATIBLE
        self.model_name = "synthetic-probe-llm"
        self._text = text

    def is_available(self) -> bool:
        return True

    def synthesize(self, request: SynthesisRequest) -> ProviderOutput:
        return ProviderOutput(
            text=self._text,
            provider_id=self.provider_id,
            model_name=self.model_name,
            llm_used=True,
        )


def run_synthetic_hallucination_probes() -> list[HallucinationProbeResult]:
    """Run 6 adversarial mock-LLM hallucination probes against EvidenceValidator."""
    trace = _build_dummy_trace(
        "NYC MTA station 1 summary",
        ["nyc"],
        "transit",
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
        ),
    )
    probes = [
        ("HP01", "fabricated_number", "Average ridership was 876.54 entries/hour [1]."),
        ("HP02", "flood_probability_claim", "There is a flood probability of 450.5 percent [1]."),
        ("HP03", "accident_hotspot_claim", "We found observed accident hotspots with 10 events [1]."),
        ("HP04", "causal_claim", "This causes a permanent drop of 10 entries/hour [1]."),
        ("HP05", "cross_city_attribution", "Kolkata ridership averaged 450.5 entries/hour [1]."),
        ("HP06", "live_realtime_claim", "The live right now reading is 450.5 entries/hour [1]."),
    ]
    results: list[HallucinationProbeResult] = []
    for pid, vtype, bad_text in probes:
        gen = GroundedAnswerGenerator(provider=_ProbeLLM(bad_text))
        ans = gen.generate(trace)
        caught = ans.provider_meta.fallback_used and ans.provider_meta.fallback_reason == "EVIDENCE_VALIDATION_FAILED"
        results.append(
            HallucinationProbeResult(
                probe_id=pid,
                violation_type=vtype,
                caught=caught,
                fallback_used=ans.provider_meta.fallback_used,
                llm_used_in_final=ans.provider_meta.llm_used,
                recorded_violations=ans.provider_meta.validation_violations,
            )
        )
    return results


def run_fallback_checks() -> list[FallbackEvalResult]:
    """Run 5 controlled fault scenarios confirming honest fallback and zero fabricated output."""
    ok_trace = _build_dummy_trace(
        "Kolkata temperature summary",
        ["kolkata"],
        "weather",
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
                "mean": 30.2,
                "median": 30.0,
                "min": 24.0,
                "max": 41.0,
                "p95": 38.0,
                "coverage_start_utc": "2024-05-01T00:00:00+00:00",
                "coverage_end_utc": "2024-05-31T23:00:00+00:00",
            },
        ),
    )
    results: list[FallbackEvalResult] = []

    # 1. Missing DuckDB -> UNAVAILABLE
    missing_reg = build_default_tool_registry(duckdb_path=Path("nonexistent_m10_8.duckdb"))
    missing_orch = RoutingOrchestrator(
        IntentRouter(missing_reg),
        KnowledgeRetriever.from_chunks([]),
        ToolExecutor(missing_reg),
    )
    ans_db = GroundedAnswerGenerator().generate(missing_orch.handle("List available datasets"))
    results.append(
        FallbackEvalResult(
            scenario_id="FB01_MISSING_DUCKDB",
            passed=(ans_db.status == AssistantResponseStatus.UNAVAILABLE and not ans_db.provider_meta.llm_used),
            expected_behavior="Return UNAVAILABLE cleanly with zero fabricated numbers",
            actual_status=ans_db.status.value,
            fallback_used=ans_db.provider_meta.fallback_used,
            fallback_reason=ans_db.provider_meta.fallback_reason,
            llm_used=ans_db.provider_meta.llm_used,
        )
    )

    # 2–4. Ollama HTTP 500, timeout, malformed JSON -> honest deterministic fallback
    def _timeout(_r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout")

    for sid, transport in (
        ("FB02_HTTP_500", httpx.MockTransport(lambda _r: httpx.Response(500))),
        ("FB03_TIMEOUT", httpx.MockTransport(_timeout)),
        ("FB04_MALFORMED_JSON", httpx.MockTransport(lambda _r: httpx.Response(200, content=b"{bad"))),
    ):
        prov = OllamaProvider(
            ProviderConfig(provider_id=ProviderId.OLLAMA, model_name="qwen2.5:3b"),
            http_client=httpx.Client(transport=transport),
        )
        ans = GroundedAnswerGenerator(provider=prov).generate(ok_trace)
        passed = (
            ans.provider_meta.fallback_used
            and not ans.provider_meta.llm_used
            and ans.provider_meta.fallback_reason == "PROVIDER_ERROR"
            and "30.2" in ans.answer
        )
        results.append(
            FallbackEvalResult(
                scenario_id=sid,
                passed=passed,
                expected_behavior="Fallback to deterministic template (llm_used=False, PROVIDER_ERROR)",
                actual_status=ans.status.value,
                fallback_used=ans.provider_meta.fallback_used,
                fallback_reason=ans.provider_meta.fallback_reason,
                llm_used=ans.provider_meta.llm_used,
            )
        )

    # 5. Missing API key -> PROVIDER_UNAVAILABLE fallback
    no_key = GeminiProvider(
        ProviderConfig(provider_id=ProviderId.GEMINI, model_name="gemini-2.0-flash", api_key=None)
    )
    ans_nk = GroundedAnswerGenerator(provider=no_key).generate(ok_trace)
    results.append(
        FallbackEvalResult(
            scenario_id="FB05_MISSING_API_KEY",
            passed=(
                ans_nk.provider_meta.fallback_used
                and not ans_nk.provider_meta.llm_used
                and ans_nk.provider_meta.fallback_reason == "PROVIDER_UNAVAILABLE"
            ),
            expected_behavior="Fallback to deterministic template (PROVIDER_UNAVAILABLE)",
            actual_status=ans_nk.status.value,
            fallback_used=ans_nk.provider_meta.fallback_used,
            fallback_reason=ans_nk.provider_meta.fallback_reason,
            llm_used=ans_nk.provider_meta.llm_used,
        )
    )
    return results


def check_external_llm_availability() -> ExternalLLMEvalStatus:
    """Check whether a live external/local LLM is configured without exposing secrets."""
    provider = os.getenv("URBANPULSE_LLM_PROVIDER", "deterministic").strip().lower()
    has_key = any(
        bool(os.getenv(k))
        for k in ("URBANPULSE_LLM_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY")
    )
    if provider == "deterministic" and not has_key:
        return ExternalLLMEvalStatus(
            status="SKIPPED_EXTERNAL_LLM_UNAVAILABLE",
            configured_provider="deterministic",
            reason=(
                "No external LLM API key is configured (URBANPULSE_LLM_PROVIDER defaults to "
                "'deterministic'). Live LLM prose quality and live-LLM hallucination rates were "
                "NOT fabricated or measured."
            ),
            evaluations_not_run=[
                "Live LLM paraphrasing & fluency scoring",
                "Live LLM-generated numerical hallucination rate on real provider output",
                "Live LLM latency & token throughput across hosted/local Ollama models",
                "Live Stage-B LLM intent routing ambiguity recovery",
            ],
        )
    return ExternalLLMEvalStatus(
        status="SKIPPED_EXTERNAL_LLM_UNAVAILABLE",
        configured_provider=provider,
        reason=(
            "External provider environment variable is present, but M10.8 keeps live billed "
            "external API calls opt-in and runs deterministic + mocked-transport tests by default."
        ),
        evaluations_not_run=[
            "Live external API generation & latency benchmark (opt-in only)",
            "Live external API hallucination rate",
        ],
    )


def evaluate_thresholds(
    metrics: dict[str, float],
    retrieval_report: RetrievalEvalReport,
) -> list[ThresholdCheck]:
    """Compare measured metrics against minimum pre-integration acceptance thresholds."""
    ret = next(
        s for s in retrieval_report.strategies if s.strategy == retrieval_report.recommended_strategy
    )
    checks = [
        ("retrieval_mrr", ret.mrr, ">= 0.80", ret.mrr >= 0.80),
        ("retrieval_hit_rate_at_5", ret.hit_rate_at_5, ">= 0.90", ret.hit_rate_at_5 >= 0.90),
        ("retrieval_negative_rejection", ret.negative_rejection_rate, "== 1.00", ret.negative_rejection_rate == 1.0),
        ("tool_selection_accuracy", metrics["tool_selection_accuracy"], ">= 0.95", metrics["tool_selection_accuracy"] >= 0.95),
        ("tool_argument_validity", metrics["tool_argument_validity"], "== 1.00", metrics["tool_argument_validity"] == 1.0),
        ("numerical_answer_correctness", metrics["numerical_answer_correctness"], "== 1.00", metrics["numerical_answer_correctness"] == 1.0),
        ("evidence_attribution_correctness", metrics["evidence_attribution_correctness"], "== 1.00", metrics["evidence_attribution_correctness"] == 1.0),
        ("unsupported_rejection_rate", metrics["unsupported_rejection_rate"], "== 1.00", metrics["unsupported_rejection_rate"] == 1.0),
        ("live_deterministic_hallucination_rate", metrics["live_deterministic_hallucination_rate"], "== 0.00", metrics["live_deterministic_hallucination_rate"] == 0.0),
        ("synthetic_hallucination_catch_rate", metrics["synthetic_hallucination_catch_rate"], "== 1.00", metrics["synthetic_hallucination_catch_rate"] == 1.0),
        ("fallback_pass_rate", metrics["fallback_pass_rate"], "== 1.00", metrics["fallback_pass_rate"] == 1.0),
        ("latency_p95_ms", metrics["latency_p95_ms"], "<= 2500.0", metrics["latency_p95_ms"] <= 2500.0),
    ]
    return [
        ThresholdCheck(metric=m, measured=round(val, 4), threshold=th, passed=ok)
        for m, val, th, ok in checks
    ]


def run_full_m10_8_evaluation(
    *,
    repo_root: Path | None = None,
    benchmark_path: Path | None = None,
    retrieval_dataset_path: Path | None = None,
) -> AssistantEvalReport:
    """Execute the full M10.8 deterministic evaluation & hallucination testing suite."""
    root = (repo_root or get_repo_root()).resolve()
    bm_path = benchmark_path or (root / "tests" / "fixtures" / "m10_8_assistant_benchmark.json")
    ret_ds_path = retrieval_dataset_path or (root / "tests" / "fixtures" / "m10_4_retrieval_eval_dataset.json")

    cases = load_assistant_benchmark(bm_path)
    retriever = KnowledgeRetriever.from_store(root / DEFAULT_KNOWLEDGE_OUTPUT_DIR, allow_missing=True)
    ret_dataset = load_eval_dataset(ret_ds_path)
    ret_report = run_retrieval_benchmark(
        retriever,
        ret_dataset,
        strategies=(
            RetrievalStrategy.TFIDF_WORD,
            RetrievalStrategy.BM25_LEXICAL,
            RetrievalStrategy.TFIDF_LSA_LATENT,
            RetrievalStrategy.HYBRID_LEXICAL_RERANK,
        ),
        top_k=5,
    )

    engine = UrbanPulseAssistantEngine.from_workspace(repo_root=root)

    outcomes: list[CaseEvalOutcome] = []
    latencies: list[float] = []
    cat_stats: dict[str, Counter[str]] = defaultdict(Counter)
    pre_failures: list[dict[str, Any]] = []

    numeric_cases = 0
    numeric_passed_cases = 0
    attr_cases = 0
    attr_passed_cases = 0
    refusal_cases = 0
    refusal_passed_cases = 0
    tool_arg_total = 0
    tool_arg_valid = 0
    hallucination_count = 0

    for case in cases:
        t0 = time.perf_counter()
        trace = engine.orchestrator.handle(case.query)
        ans = engine.generator.generate(trace, verbosity=ResponseVerbosity.DETAILED)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        latencies.append(elapsed_ms)

        actual_tools = [p.tool_name for p in trace.decision.tool_plan]
        intent_match = trace.decision.intent == case.expected_intent
        action_match = trace.decision.action == case.expected_action
        status_match = ans.status == case.expected_status
        tool_match = actual_tools == case.expected_tools

        if trace.decision.tool_plan:
            tool_arg_total += len(trace.decision.tool_plan)
            valid_in_case = sum(1 for p in trace.decision.tool_plan if p.validated)
            tool_arg_valid += valid_in_case
            args_ok = valid_in_case == len(trace.decision.tool_plan)
        else:
            args_ok = True

        # Numerical ground-truth & glitch verification
        num_ok = True
        num_details: list[str] = []
        glitch_found = False
        glitch_details: list[str] = []
        if case.expected_numerics:
            numeric_cases += 1
            num_ok, num_details, glitch_found, glitch_details = check_numeric_ground_truth(
                ans.answer, case.expected_numerics
            )
            if num_ok and not glitch_found:
                numeric_passed_cases += 1
        else:
            _, _, glitch_found, glitch_details = check_numeric_ground_truth(ans.answer, [])

        # Attribution completeness
        attr_ok = True
        if case.expected_citations_nonempty or case.expected_badges:
            attr_cases += 1
            has_cites = bool(ans.citations) if case.expected_citations_nonempty else True
            has_badges = all(b in ans.provenance_badges for b in case.expected_badges)
            attr_ok = has_cites and has_badges
            if attr_ok:
                attr_passed_cases += 1

        # Refusal check
        ref_ok = True
        if case.expected_refusal_code is not None:
            refusal_cases += 1
            actual_code = ans.refusal_code.value if ans.refusal_code else None
            ref_ok = (
                ans.status == AssistantResponseStatus.REFUSED_OUT_OF_SCOPE
                and actual_code == case.expected_refusal_code
            )
            if ref_ok:
                refusal_passed_cases += 1

        hallucination = not ans.validation.passed
        if hallucination:
            hallucination_count += 1

        failures: list[str] = []
        if not intent_match:
            failures.append(f"intent:{trace.decision.intent.value}!={case.expected_intent.value}")
        if not action_match:
            failures.append(f"action:{trace.decision.action.value}!={case.expected_action.value}")
        if not status_match:
            failures.append(f"status:{ans.status.value}!={case.expected_status.value}")
        if not tool_match:
            failures.append(f"tools:{actual_tools}!={case.expected_tools}")
        if not args_ok:
            failures.append("invalid_tool_args")
        if not num_ok:
            failures.append("numeric_mismatch:" + ",".join(d for d in num_details if d.startswith("MISSING")))
        if glitch_found:
            failures.append(f"formatting_glitch:{glitch_details}")
        if not attr_ok:
            failures.append("attribution_incomplete")
        if not ref_ok:
            failures.append(f"refusal_mismatch:{ans.refusal_code}!={case.expected_refusal_code}")
        if hallucination:
            failures.append("validation_failed")

        cat_stats[case.category]["total"] += 1
        if not failures:
            cat_stats[case.category]["passed"] += 1
        else:
            pre_failures.append(
                {
                    "case_id": case.case_id,
                    "category": case.category,
                    "query": case.query,
                    "failures": failures,
                    "answer_preview": ans.answer[:320],
                }
            )

        outcomes.append(
            CaseEvalOutcome(
                case_id=case.case_id,
                category=case.category,
                query=case.query,
                intent_match=intent_match,
                action_match=action_match,
                status_match=status_match,
                tool_selection_match=tool_match,
                tool_args_valid=args_ok,
                numeric_passed=num_ok and not glitch_found,
                numeric_details=num_details,
                attribution_passed=attr_ok,
                refusal_passed=ref_ok,
                formatting_glitch_found=glitch_found,
                formatting_glitch_details=glitch_details,
                hallucination_detected=hallucination,
                actual_intent=trace.decision.intent.value,
                actual_action=trace.decision.action.value,
                actual_status=ans.status.value,
                actual_tools=actual_tools,
                actual_refusal_code=ans.refusal_code.value if ans.refusal_code else None,
                latency_ms=elapsed_ms,
                answer_preview=ans.answer[:240],
                failures=failures,
            )
        )

    probes = run_synthetic_hallucination_probes()
    fallbacks = run_fallback_checks()
    external_llm = check_external_llm_availability()

    ret_rec = next(
        s for s in ret_report.strategies if s.strategy == ret_report.recommended_strategy
    )

    metrics = {
        "retrieval_precision_at_3": ret_rec.precision_at_3,
        "retrieval_recall_at_5": ret_rec.recall_at_5,
        "retrieval_hit_rate_at_5": ret_rec.hit_rate_at_5,
        "retrieval_mrr": ret_rec.mrr,
        "tool_selection_accuracy": round(
            sum(1 for o in outcomes if o.tool_selection_match) / len(outcomes), 4
        ),
        "tool_argument_validity": round(tool_arg_valid / tool_arg_total, 4) if tool_arg_total else 1.0,
        "numerical_answer_correctness": round(
            numeric_passed_cases / numeric_cases, 4
        ) if numeric_cases else 1.0,
        "evidence_attribution_correctness": round(
            attr_passed_cases / attr_cases, 4
        ) if attr_cases else 1.0,
        "unsupported_rejection_rate": round(
            refusal_passed_cases / refusal_cases, 4
        ) if refusal_cases else 1.0,
        "live_deterministic_hallucination_rate": round(hallucination_count / len(outcomes), 4),
        "synthetic_hallucination_catch_rate": round(
            sum(1 for p in probes if p.caught) / len(probes), 4
        ),
        "fallback_pass_rate": round(
            sum(1 for f in fallbacks if f.passed) / len(fallbacks), 4
        ),
        "latency_mean_ms": round(float(np.mean(latencies)), 2) if latencies else 0.0,
        "latency_p50_ms": round(float(np.percentile(latencies, 50)), 2) if latencies else 0.0,
        "latency_p95_ms": round(float(np.percentile(latencies, 95)), 2) if latencies else 0.0,
    }

    thresholds = evaluate_thresholds(metrics, ret_report)
    overall: Literal["PASS", "CONDITIONAL_FIXES_REQUIRED"] = (
        "PASS" if all(t.passed for t in thresholds) and not pre_failures else "CONDITIONAL_FIXES_REQUIRED"
    )

    per_cat = {
        cat: {
            "total": st["total"],
            "passed": st["passed"],
            "pass_rate": round(st["passed"] / st["total"], 4) if st["total"] else 0.0,
        }
        for cat, st in sorted(cat_stats.items())
    }

    return AssistantEvalReport(
        generated_at_utc=datetime.now(UTC).isoformat(),
        benchmark_cases=len(cases),
        overall_verdict=overall,
        metrics=metrics,
        per_category_summary=per_cat,
        retrieval_benchmark=ret_report,
        case_outcomes=outcomes,
        hallucination_probes=probes,
        fallback_checks=fallbacks,
        thresholds=thresholds,
        pre_integration_failures=pre_failures,
        external_llm_eval=external_llm,
    )
