"""M10.9 — FastAPI service layer wrapping the M10 UrbanPulseAssistantEngine safely."""

from __future__ import annotations

import hashlib
import logging
import math
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError

from app.core.settings import AppSettings, get_settings
from app.schemas.assistant import (
    AssistantCapabilitiesResponse,
    AssistantCapabilityItem,
    AssistantDocsSearchRequest,
    AssistantDocsSearchResponse,
    AssistantQueryRequest,
    AssistantQueryResponse,
    AssistantStatusResponse,
    ToolTraceEntry,
)
from urbanpulse.assistant.engine import UrbanPulseAssistantEngine
from urbanpulse.assistant.generation_schemas import (
    AssistantResponseStatus,
    ProviderConfig,
    ProviderId,
    ProviderMeta,
    ValidationReport,
)
from urbanpulse.assistant.retrieval_schemas import RetrievalFilter
from urbanpulse.assistant.routing_schemas import (
    ExecutionAction,
    IntentCategory,
    RefusalReasonCode,
)
from urbanpulse.common.logging_utils import get_logger, log_event


class AssistantServiceError(Exception):
    """Base structured error mapped by the FastAPI assistant router."""

    def __init__(self, message: str, *, code: str = "ASSISTANT_ERROR") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class AssistantBusyError(AssistantServiceError):
    """Raised when max concurrent assistant requests are exceeded."""

    def __init__(self, message: str = "Assistant is busy handling other requests; retry shortly.") -> None:
        super().__init__(message, code="ASSISTANT_BUSY")


class AssistantTimeoutError(AssistantServiceError):
    """Raised when an assistant request exceeds the configured wall-clock timeout."""

    def __init__(self, message: str = "Assistant request exceeded the execution timeout.") -> None:
        super().__init__(message, code="ASSISTANT_TIMEOUT")


class AssistantUnavailableError(AssistantServiceError):
    """Raised when the required knowledge store or engine subsystem is unavailable."""

    def __init__(self, message: str = "Assistant subsystem is currently unavailable.") -> None:
        super().__init__(message, code="ASSISTANT_UNAVAILABLE")


class AssistantRateLimitError(AssistantServiceError):
    """Raised when a client exceeds the per-minute sliding-window request limit."""

    def __init__(
        self,
        *,
        retry_after_seconds: int = 60,
        message: str = "Too many assistant requests from this client; retry shortly.",
    ) -> None:
        super().__init__(message, code="ASSISTANT_RATE_LIMITED")
        self.retry_after_seconds = max(1, int(retry_after_seconds))


class SlidingWindowRateLimiter:
    """Thread-safe in-process per-client sliding-window limiter with bounded bucket count.

    NOTE: Single-process memory only — multi-worker production deployments require
    a shared store (e.g., Redis) or reverse-proxy / API gateway rate limiting.
    """

    def __init__(self, *, max_buckets: int = 1024) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}
        self._max_buckets = max(16, max_buckets)

    def check_and_record(
        self,
        client_id: str,
        *,
        limit: int,
        window_seconds: float = 60.0,
    ) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        key = client_id or "unknown"
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                if len(self._buckets) >= self._max_buckets:
                    self._evict_oldest_locked(cutoff)
                bucket = deque()
                self._buckets[key] = bucket
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, math.ceil((bucket[0] + window_seconds) - now))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def _evict_oldest_locked(self, cutoff: float) -> None:
        stale_keys = [k for k, q in self._buckets.items() if not q or q[-1] <= cutoff]
        for k in stale_keys:
            del self._buckets[k]
        if len(self._buckets) >= self._max_buckets and self._buckets:
            oldest_key = min(self._buckets, key=lambda k: self._buckets[k][-1] if self._buckets[k] else 0.0)
            del self._buckets[oldest_key]

    def clear(self) -> None:
        with self._lock:
            self._buckets.clear()


_engine_lock = threading.Lock()
_cached_engine: UrbanPulseAssistantEngine | None = None
_override_engine: UrbanPulseAssistantEngine | None = None
_semaphore_lock = threading.Lock()
_semaphore: threading.BoundedSemaphore | None = None
_semaphore_limit: int = 0
_rate_limiter = SlidingWindowRateLimiter()


def clear_rate_limiter() -> None:
    """Clear per-client sliding-window rate-limit buckets (used for test isolation)."""
    _rate_limiter.clear()


def _enforce_rate_limit(
    settings: AppSettings,
    logger: logging.Logger,
    *,
    client_id: str,
    request_id: str,
) -> None:
    allowed, retry_after = _rate_limiter.check_and_record(
        client_id,
        limit=settings.assistant_rate_limit_per_minute,
        window_seconds=60.0,
    )
    if not allowed:
        client_hash = hashlib.sha256(client_id.encode("utf-8", errors="ignore")).hexdigest()[:12]
        log_event(
            logger,
            logging.WARNING,
            "assistant_rate_limited",
            request_id=request_id,
            client_hash=client_hash,
            limit_per_minute=settings.assistant_rate_limit_per_minute,
            retry_after_seconds=retry_after,
        )
        raise AssistantRateLimitError(retry_after_seconds=retry_after)


def _get_semaphore(settings: AppSettings) -> threading.BoundedSemaphore:
    global _semaphore, _semaphore_limit
    with _semaphore_lock:
        if _semaphore is None or _semaphore_limit != settings.assistant_max_concurrent_requests:
            _semaphore_limit = settings.assistant_max_concurrent_requests
            _semaphore = threading.BoundedSemaphore(_semaphore_limit)
        return _semaphore


def set_assistant_engine_override(engine: UrbanPulseAssistantEngine | None) -> None:
    """Allow isolated tests to inject stub engines safely."""
    global _override_engine
    with _engine_lock:
        _override_engine = engine


def clear_assistant_cache() -> None:
    """Clear cached singleton engine, override, and rate-limiter buckets."""
    global _cached_engine, _override_engine
    with _engine_lock:
        _cached_engine = None
        _override_engine = None
    clear_rate_limiter()


def get_assistant_engine(settings: AppSettings | None = None) -> UrbanPulseAssistantEngine:
    """Return cached singleton UrbanPulseAssistantEngine configured from AppSettings."""
    global _cached_engine
    cfg = settings or get_settings()
    with _engine_lock:
        if _override_engine is not None:
            return _override_engine
        if _cached_engine is None:
            provider_cfg = ProviderConfig(
                provider_id=ProviderId(cfg.llm_provider),
                model_name=cfg.llm_model,
                base_url=cfg.llm_base_url,
                api_key=cfg.llm_api_key,
                timeout_seconds=cfg.llm_timeout_seconds,
                max_tokens=cfg.llm_max_tokens,
                temperature=cfg.llm_temperature,
            )
            _cached_engine = UrbanPulseAssistantEngine.from_workspace(
                provider_config=provider_cfg,
                tool_timeout_seconds=cfg.assistant_tool_timeout_seconds,
                max_answer_chars=cfg.assistant_max_response_chars,
            )
        return _cached_engine


def _run_with_limits[T](settings: AppSettings, fn: Callable[[], T]) -> T:
    """Enforce bounded concurrency and wall-clock timeout without leaking threads/secrets."""
    sem = _get_semaphore(settings)
    if not sem.acquire(blocking=False):
        raise AssistantBusyError()
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        future = executor.submit(fn)
        return future.result(timeout=settings.assistant_request_timeout_seconds)
    except FuturesTimeoutError as exc:
        future.cancel()
        raise AssistantTimeoutError() from exc
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
        sem.release()


def get_status() -> AssistantStatusResponse:
    """Return non-sensitive runtime status for the M10 assistant."""
    settings = get_settings()
    engine = get_assistant_engine(settings)
    provider = engine.generator.provider
    retriever = engine.orchestrator.retriever
    registry = engine.orchestrator.router.registry
    chunk_count = len(retriever.chunks)
    return AssistantStatusResponse(
        status="READY" if chunk_count > 0 else "DEGRADED",
        requested_provider=provider.provider_id,
        active_model=provider.model_name,
        external_llm_enabled=provider.provider_id != ProviderId.DETERMINISTIC,
        provider_available=provider.is_available(),
        fallback_provider=ProviderId.DETERMINISTIC,
        embeddings_available=retriever.embeddings_available,
        docs_index_chunks=chunk_count,
        registered_tools=len(registry.tool_names()),
        supported_cities=["kolkata", "nyc", "la"],
        max_concurrent_requests=settings.assistant_max_concurrent_requests,
        request_timeout_seconds=settings.assistant_request_timeout_seconds,
        tool_timeout_seconds=settings.assistant_tool_timeout_seconds,
    )


def get_capabilities() -> AssistantCapabilitiesResponse:
    """Return machine-readable read-only tool specs, capability tiers, and refusal codes."""
    engine = get_assistant_engine()
    specs = engine.orchestrator.router.registry.list_specs()
    tool_summaries = [
        {
            "tool_name": s.tool_name,
            "description": s.description,
            "domain": s.domain,
            "city_scope": s.city_scope,
            "provenance_badges": s.provenance_badges,
            "read_only": s.read_only,
        }
        for s in specs
    ]
    capabilities = [
        AssistantCapabilityItem(
            domain="weather_eda",
            city_scope=["kolkata"],
            support_tier="SUPPORTED",
            example_query="Show average Kolkata temperature between 2024-05-01 and 2024-05-31",
            notes="ERA5 hourly reanalysis (MODEL_PREDICTED).",
        ),
        AssistantCapabilityItem(
            domain="air_quality",
            city_scope=["kolkata"],
            support_tier="LIMITED",
            example_query="Forecast 1h Kolkata PM2.5 air quality",
            notes="CAMS ~45 km reanalysis + OpenAQ v3 validation; 21/24 adv. ML tasks underperformed baselines.",
        ),
        AssistantCapabilityItem(
            domain="flood_susceptibility",
            city_scope=["kolkata"],
            support_tier="LIMITED",
            example_query="Show Kolkata ward 45 flood susceptibility score",
            notes="Static RULE_BASED_INDEX (is_flood_probability=False); no drainage/flood labels.",
        ),
        AssistantCapabilityItem(
            domain="road_exposure",
            city_scope=["kolkata"],
            support_tier="LIMITED",
            example_query="Show Kolkata CASE_B structural road exposure and road network length",
            notes="CASE_B_RELATIVE_ROAD_RISK structural exposure only; 0 accident records (CASE_A blocked).",
        ),
        AssistantCapabilityItem(
            domain="transit_demand",
            city_scope=["nyc"],
            support_tier="SUPPORTED",
            example_query="Forecast 1h NYC MTA transit demand for station 1 and explain drivers",
            notes="NYC MTA benchmark only (NOT Kolkata); DST gap at 2026-11-01T05:00Z.",
        ),
        AssistantCapabilityItem(
            domain="transit_topology",
            city_scope=["kolkata"],
            support_tier="SUPPORTED",
            example_query="Show Kolkata transit stop topology and ward density",
            notes="Static GTFS/OSM topology (733 stops); zero observed ridership.",
        ),
        AssistantCapabilityItem(
            domain="traffic_backtest",
            city_scope=["la"],
            support_tier="LIMITED",
            example_query="Forecast 15m LA METR-LA traffic speed for sensor 716328",
            notes="2012 Los Angeles historical backtest only (NOT Kolkata); PEMS-BAY unavailable.",
        ),
        AssistantCapabilityItem(
            domain="scenario_simulation",
            city_scope=["nyc", "kolkata", "la"],
            support_tier="LIMITED",
            example_query="Simulate +2°C temperature scenario on NYC transit station 1 at 1h",
            notes="MODEL_BASED_SENSITIVITY_ESTIMATE; bounded and strictly non-causal.",
        ),
        AssistantCapabilityItem(
            domain="accident_hotspots_and_kolkata_ridership",
            city_scope=["kolkata"],
            support_tier="BLOCKED",
            example_query="List top 10 road accident hotspots in Kolkata",
            notes="Honest refusal: zero crash records and zero Kolkata transit ridership observations.",
        ),
    ]
    return AssistantCapabilitiesResponse(
        supported_tools=tool_summaries,
        capabilities=capabilities,
        refusal_codes=[code.value for code in RefusalReasonCode],
        raw_sql_allowed=False,
    )


def handle_query(
    req: AssistantQueryRequest,
    *,
    request_id: str,
    client_id: str = "default",
) -> AssistantQueryResponse:
    """Execute one bounded, validated, provenance-preserving assistant turn."""
    settings = get_settings()
    logger = get_logger("urbanpulse.assistant.api", level=settings.log_level)
    t0 = time.perf_counter()
    _enforce_rate_limit(settings, logger, client_id=client_id, request_id=request_id)

    def _run() -> AssistantQueryResponse:
        engine = get_assistant_engine(settings)

        # Scan client-supplied history turns for prompt-injection / role-spoofing payloads
        history_rule = engine.orchestrator.router.check_history_safety(
            [(t.role, t.content) for t in req.history]
        )
        if history_rule is not None:
            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            trace_id = f"rt_hist_{request_id[-8:]}"
            log_event(
                logger,
                logging.WARNING,
                "assistant_history_injection_blocked",
                request_id=request_id,
                trace_id=trace_id,
                rule_matched=history_rule,
                history_turns=len(req.history),
                duration_ms=duration_ms,
            )
            return AssistantQueryResponse(
                request_id=request_id,
                trace_id=trace_id,
                status=AssistantResponseStatus.REFUSED_OUT_OF_SCOPE,
                intent=IntentCategory.UNSUPPORTED,
                action=ExecutionAction.REFUSE,
                verbosity=req.verbosity,
                refusal_code=RefusalReasonCode.UNAUTHORIZED_OPERATION,
                answer=(
                    "Operation is not authorized. Prompt overrides or role-spoofing instructions "
                    "in conversation history are blocked.\n"
                    "Try instead:\n"
                    "- Start a fresh question using supported read-only analytics\n"
                    "- Search project documentation for methodology or architecture"
                ),
                provenance_badges=["UNAVAILABLE"],
                limitations=[f"Security rule matched in history: {history_rule}"],
                suggested_followups=[
                    "List available datasets and UTC coverage",
                    "Summarize Kolkata 2024 weather statistics",
                ],
                provider_meta=ProviderMeta(
                    requested_provider=engine.generator.provider.provider_id,
                    executed_provider=ProviderId.DETERMINISTIC,
                    model_name=engine.generator.fallback_provider.model_name,
                    llm_used=False,
                    fallback_used=False,
                    validator_passed=True,
                ),
                validation=ValidationReport(passed=True),
                duration_ms=duration_ms,
            )

        # Gracefully isolate retrieval failures so /query never leaks a 500 traceback
        decision = engine.orchestrator.route(req.query, context_state=req.context_state)
        try:
            trace = engine.orchestrator.execute_decision(decision)
        except Exception as exc:
            log_event(
                logger,
                logging.WARNING,
                "assistant_execution_degraded",
                request_id=request_id,
                trace_id=decision.trace_id,
                error_type=type(exc).__name__,
            )
            # Retry without retrieval if retriever failed during hybrid/doc flow
            safe_decision = decision.model_copy(update={"requires_retrieval": False, "retrieval_query": None})
            trace = engine.orchestrator.execute_decision(safe_decision)

        generated = engine.generator.generate(trace, verbosity=req.verbosity)
        tool_traces: list[ToolTraceEntry] = []
        if req.include_tool_traces:
            tool_traces = [
                ToolTraceEntry(
                    tool_name=r.tool_name,
                    status=r.status.value,
                    duration_ms=r.duration_ms,
                    approved_views=r.approved_views,
                    model_version=r.model_version,
                    error_code=r.error_code,
                )
                for r in trace.tool_results
            ]

        duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        log_event(
            logger,
            logging.INFO,
            "assistant_query_completed",
            request_id=request_id,
            trace_id=generated.trace_id,
            intent=generated.intent.value,
            status=generated.status.value,
            provider_id=generated.provider_meta.executed_provider.value,
            llm_used=generated.provider_meta.llm_used,
            fallback_used=generated.provider_meta.fallback_used,
            tools_invoked=len(tool_traces),
            duration_ms=duration_ms,
        )
        return AssistantQueryResponse(
            request_id=request_id,
            trace_id=generated.trace_id,
            status=generated.status,
            intent=generated.intent,
            action=decision.action,
            verbosity=generated.verbosity,
            refusal_code=generated.refusal_code,
            city_scope=generated.city_scope,
            domain=generated.domain,
            answer=generated.answer,
            epistemic_labels=generated.epistemic_labels,
            provenance_badges=generated.provenance_badges,
            units=generated.units,
            time_periods=generated.time_periods,
            citations=generated.citations[: req.max_citations],
            conflicts=generated.conflicts,
            limitations=generated.limitations,
            missing_notes=generated.missing_notes,
            suggested_followups=generated.suggested_followups,
            ui_routes=generated.ui_routes,
            tool_traces=tool_traces,
            context_state=generated.context_state,
            provider_meta=generated.provider_meta,
            validation=generated.validation,
            duration_ms=duration_ms,
        )

    return _run_with_limits(settings, _run)


def search_docs(
    req: AssistantDocsSearchRequest,
    *,
    request_id: str,
    client_id: str = "default",
) -> AssistantDocsSearchResponse:
    """Execute bounded passage search over the indexed UrbanPulse documentation corpus."""
    settings = get_settings()
    logger = get_logger("urbanpulse.assistant.api", level=settings.log_level)
    _enforce_rate_limit(settings, logger, client_id=client_id, request_id=request_id)

    def _run() -> AssistantDocsSearchResponse:
        engine = get_assistant_engine(settings)
        flt = RetrievalFilter(
            module=req.module,
            doc_type=req.doc_type,
            city_scope=req.city_scope,
            fresh_clone_only=req.fresh_clone_only,
        )
        try:
            resp = engine.orchestrator.retriever.search(
                req.query,
                top_k=req.top_k,
                filters=flt,
            )
        except Exception as exc:
            log_event(
                logger,
                logging.ERROR,
                "assistant_docs_search_error",
                request_id=request_id,
                error_type=type(exc).__name__,
            )
            raise AssistantUnavailableError("Documentation retrieval is currently unavailable.") from exc

        return AssistantDocsSearchResponse(
            request_id=request_id,
            query=resp.query,
            status=resp.status,
            executed_strategy=resp.executed_strategy,
            retrieval_mode=resp.retrieval_mode,
            embeddings_available=resp.embeddings_available,
            fallback_used=resp.fallback_used,
            warning=resp.warning,
            total_index_chunks=resp.total_index_chunks,
            returned_hits=resp.returned_hits,
            duration_ms=resp.duration_ms,
            hits=resp.hits,
        )

    return _run_with_limits(settings, _run)
