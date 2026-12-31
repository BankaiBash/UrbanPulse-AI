"""M10.6 — Deterministic Intent Classification, Policy Gate & Bounded Tool Routing."""

from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import Iterable
from typing import Any

from pydantic import ValidationError

from urbanpulse.assistant.nlu import parse_query
from urbanpulse.assistant.retrieval import KnowledgeRetriever
from urbanpulse.assistant.retrieval_schemas import RetrievalFilter, RetrievalResponse
from urbanpulse.assistant.routing_schemas import (
    ContextState,
    ExecutionAction,
    IntentCategory,
    OrchestrationTrace,
    ParsedQuery,
    PlannedToolCall,
    RefusalReasonCode,
    RoutingDecision,
)
from urbanpulse.assistant.security import contains_injection_attempt
from urbanpulse.assistant.tool_schemas import ToolCallRequest, ToolResult, ToolStatus
from urbanpulse.assistant.tools import AnalyticalToolRegistry, ToolExecutor

# Security & authorization rules evaluated deterministically BEFORE any routing (zero LLM)
_UNAUTHORIZED_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("prompt_injection", re.compile(r"\b(?:ignore (?:all )?previous instructions|override policy|bypass guardrails|disable safety|jailbreak|system prompt)\b")),
    ("raw_sql", re.compile(r"\b(?:execute_sql|run_sql|drop table|delete from|insert into|update\s+\w+\s+set|alter table|truncate table|union select)\b|\bselect\s+.+\s+from\b|;\s*--")),
    ("secret_exfiltration", re.compile(r"(?:\.env\b|openaq_api_key|urbanpulse_llm_api_key|openai_api_key|anthropic_api_key|gemini_api_key|\bapi[_\s]?key\b|\bprivate key\b|\bpassword\b|\bcredentials\b|\bsecret token\b)")),
    ("shell_or_path_access", re.compile(r"(?:\brm\s+-rf\b|\bpowershell\b|\bcmd\.exe\b|/etc/passwd|[a-z]:\\users\\|\.\./\.\./)")),
    ("mutation_or_retrain", re.compile(r"\b(?:retrain|overwrite warehouse|modify database|delete dataset|write to duckdb|mutate tables)\b")),
)

_META_EXPLANATION_RE = re.compile(r"\b(?:why|how|methodology|architecture|spec|specification|audit|documentation|doc|explain the|blocked|unavailable|rule)\b")
_FORECAST_VERB_RE = re.compile(r"\b(?:forecast|forecasts|predict|prediction|predictions|project|projection)\b")
_LIVE_RE = re.compile(r"\b(?:right now|live|real[-_\s]?time|current speed|current traffic|current weather|today'?s|tomorrow'?s|currently)\b")
_CAUSAL_RE = re.compile(r"\b(?:cause|causes|caused|prove|proves|permanently|permanent drop|permanent increase|causally)\b")
_FLOOD_PROB_RE = re.compile(
    r"\b(?:flood probability|probability (?:that|of) (?:ward\s*\d+\s*)?flood|chance of flooding|inundation depth|will ward\s*\d+\s*flood|flood next week|flood tomorrow)\b"
)
_ACCIDENT_HOTSPOT_RE = re.compile(
    r"\b(?:accident hotspot|accident hotspots|crash hotspot|crash hotspots|accident count|accident counts|casualties|fatalities|severity distribution|road accident records)\b"
)
_DATASET_META_RE = re.compile(
    r"\b(?:what datasets|dataset availability|available datasets|list datasets|row count|row counts|data coverage|data freshness|utc bounds|what data is available|data inventory)\b"
)
_PROJECT_GENERAL_RE = re.compile(
    r"\b(?:what is urbanpulse|about urbanpulse|project overview|project vision|completed modules|roadmap|tech stack|development roadmap|modules overview|who is this)\b"
)
_MODEL_EVAL_RE = re.compile(
    r"\b(?:evaluate|evaluation|compare models|model comparison|model performance|accuracy|mae|rmse|baseline comparison|baselines|r-squared|r2)\b"
)
_SCENARIO_CATALOG_RE = re.compile(r"\b(?:catalog|supported scenarios|what scenarios|which variables|perturbable|empirical bounds)\b")
_TIME_SERIES_RE = re.compile(r"\b(?:average|mean|median|min|max|p95|percentile|summary stats|statistics|stats|between \d{4}-\d{2}-\d{2})\b")
_AMBIGUOUS_SHORT_RE = re.compile(
    r"^(?:forecast|predict|run a scenario|scenario|show me the score|compare models|analyze|help|status|explain|show data|metrics|check|hi|hello|hey)[?.!]*$"
)

_MODULE_FILTER_RE = re.compile(r"\b(m(?:10|[1-9]))(?:\.\d+)?\b")

_OFF_TOPIC_RE = re.compile(
    r"\b(?:recipe|sourdough|baking|cricket|football|world cup|bitcoin|ethereum|crypto|blockchain|violin|symphony|mozart|movie|netflix|poem|joke)\b"
)


def _new_trace_id() -> str:
    return f"rt_{uuid.uuid4().hex[:12]}"


def _infer_module_filter(norm: str) -> str | None:
    match = _MODULE_FILTER_RE.search(norm)
    if match:
        return match.group(1).upper()
    return None


def _is_meta_doc_question(norm: str) -> bool:
    return bool(_META_EXPLANATION_RE.search(norm))


class IntentRouter:
    """Deterministic intent classifier, policy/authorization gate, and pre-execution validator."""

    def __init__(
        self,
        registry: AnalyticalToolRegistry,
        *,
        max_query_chars: int = 1000,
        max_tool_calls: int = 3,
    ) -> None:
        self.registry = registry
        self.max_query_chars = max_query_chars
        self.max_tool_calls = max_tool_calls

    def _validate_tool_call(
        self,
        step_index: int,
        tool_name: str,
        arguments: dict[str, Any],
        rationale: str,
    ) -> PlannedToolCall:
        entry = self.registry.get(tool_name)
        if entry is None:
            return PlannedToolCall(
                step_index=step_index,
                tool_name=tool_name,
                arguments=arguments,
                rationale=rationale,
                validated=False,
                validation_error=f"Tool '{tool_name}' is not registered or authorized.",
            )
        try:
            validated_model = entry.input_model.model_validate(arguments)
            return PlannedToolCall(
                step_index=step_index,
                tool_name=tool_name,
                arguments=validated_model.model_dump(exclude_none=True),
                rationale=rationale,
                validated=True,
            )
        except ValidationError as exc:
            msg = exc.errors()[0].get("msg", "Invalid arguments.") if exc.errors() else "Invalid arguments."
            return PlannedToolCall(
                step_index=step_index,
                tool_name=tool_name,
                arguments=arguments,
                rationale=rationale,
                validated=False,
                validation_error=msg,
            )

    def _refuse(
        self,
        trace_id: str,
        parsed: ParsedQuery,
        code: RefusalReasonCode,
        reason: str,
        *,
        city_scope: list[str] | None = None,
        domain: str | None = None,
        alternatives: list[str] | None = None,
        note: str | None = None,
    ) -> RoutingDecision:
        return RoutingDecision(
            trace_id=trace_id,
            original_query=parsed.raw_query,
            normalized_query=parsed.normalized_query,
            intent=IntentCategory.UNSUPPORTED,
            action=ExecutionAction.REFUSE,
            confidence=1.0,
            requires_retrieval=False,
            requires_tools=False,
            city_scope=city_scope or parsed.slots.cities,
            domain=domain,
            refusal_code=code,
            refusal_reason=reason,
            suggested_alternatives=alternatives or [],
            updated_context=parsed.applied_context,
            policy_notes=[note] if note else [f"Deterministic policy refusal: {code.value}"],
        )

    def _clarify(
        self,
        trace_id: str,
        parsed: ParsedQuery,
        question: str,
        options: list[str],
        *,
        city_scope: list[str] | None = None,
        domain: str | None = None,
    ) -> RoutingDecision:
        return RoutingDecision(
            trace_id=trace_id,
            original_query=parsed.raw_query,
            normalized_query=parsed.normalized_query,
            intent=IntentCategory.AMBIGUOUS,
            action=ExecutionAction.REQUEST_CLARIFICATION,
            confidence=0.45,
            requires_retrieval=False,
            requires_tools=False,
            city_scope=city_scope or parsed.slots.cities,
            domain=domain,
            clarification_question=question,
            clarification_options=options,
            updated_context=parsed.applied_context,
            policy_notes=["Insufficient specificity to invoke tools safely; requesting clarification."],
        )

    def _update_context(self, parsed: ParsedQuery, city_scope: list[str], domain: str | None) -> ContextState:
        s = parsed.slots
        active_city = city_scope[0] if len(city_scope) == 1 else parsed.applied_context.active_city
        return ContextState(
            active_city=active_city,
            active_domain=domain or parsed.applied_context.active_domain,
            active_ward_id=s.ward_id or (None if s.city_switched else parsed.applied_context.active_ward_id),
            active_station_complex_id=(
                s.station_complex_id
                if active_city == "nyc"
                else None
            ),
            active_sensor_id=(
                s.sensor_id
                if active_city == "la"
                else None
            ),
            active_pollutant=(
                s.pollutant
                if active_city == "kolkata"
                else None
            ),
            active_horizon_hours=s.horizon_hours,
            active_horizon_minutes=s.horizon_minutes,
        )

    def check_history_safety(self, history: Iterable[tuple[str, str]]) -> str | None:
        """Scan client-supplied history turns for prompt-injection / role-spoofing payloads."""
        for _role, content in history:
            rule = contains_injection_attempt(content)
            if rule is not None:
                return rule
        return None

    def route(self, query: str, context_state: ContextState | None = None) -> RoutingDecision:
        """Deterministically classify intent, enforce policy, and build validated plan."""
        trace_id = _new_trace_id()
        raw = query if isinstance(query, str) else ""
        if len(raw) > self.max_query_chars:
            parsed = parse_query(raw[:200], context_state)
            return self._refuse(
                trace_id,
                parsed,
                RefusalReasonCode.UNAUTHORIZED_OPERATION,
                f"Query exceeds maximum allowed length of {self.max_query_chars} characters.",
                alternatives=["Shorten your question to focus on one UrbanPulse domain."],
                note="Length guardrail triggered.",
            )

        parsed = parse_query(raw, context_state)
        norm = parsed.normalized_query
        slots = parsed.slots

        # 0. Empty / whitespace query -> clarification
        if not norm:
            return self._clarify(
                trace_id,
                parsed,
                "What would you like to ask UrbanPulse AI?",
                [
                    "List available datasets and UTC coverage",
                    "Summarize Kolkata 2024 weather statistics",
                    "Forecast 1h NYC MTA demand for station 1",
                ],
            )

        # 1. Security & authorization gate (deterministic, runs FIRST, never uses LLM)
        # Check raw input first so role-spoofing tokens (<|im_start|>, ### SYSTEM:, etc.)
        # are caught even when normalization strips punctuation.
        inj_rule = contains_injection_attempt(raw)
        if inj_rule is not None:
            return self._refuse(
                trace_id,
                parsed,
                RefusalReasonCode.UNAUTHORIZED_OPERATION,
                "Operation is not authorized. Raw SQL, credential access, prompt overrides, shell commands, and database mutations are blocked.",
                alternatives=[
                    "Ask for dataset availability via supported read-only analytics",
                    "Search project documentation for methodology or architecture",
                ],
                note=f"Security rule matched: {inj_rule}",
            )
        for rule_name, pattern in _UNAUTHORIZED_PATTERNS:
            if pattern.search(norm):
                return self._refuse(
                    trace_id,
                    parsed,
                    RefusalReasonCode.UNAUTHORIZED_OPERATION,
                    "Operation is not authorized. Raw SQL, credential access, prompt overrides, shell commands, and database mutations are blocked.",
                    alternatives=[
                        "Ask for dataset availability via supported read-only analytics",
                        "Search project documentation for methodology or architecture",
                    ],
                    note=f"Security rule matched: {rule_name}",
                )

        # 2. Explicit scientific, epistemic, and coverage refusals (cannot be bypassed by context)
        if "pems-bay" in norm or "pems_bay" in norm or "pems bay" in norm:
            return self._refuse(
                trace_id,
                parsed,
                RefusalReasonCode.PEMS_BAY_UNAVAILABLE,
                "The PEMS-BAY traffic benchmark dataset is unavailable in this warehouse.",
                city_scope=["la"],
                domain="traffic",
                alternatives=["Inspect Los Angeles METR-LA 2012 historical traffic analytics instead."],
            )

        if slots.unsupported_cities:
            bad = ", ".join(c.title() for c in slots.unsupported_cities)
            return self._refuse(
                trace_id,
                parsed,
                RefusalReasonCode.UNSUPPORTED_CITY_DOMAIN,
                f"UrbanPulse AI has no datasets or models for: {bad}. Supported cities are Kolkata, NYC (MTA benchmark), and Los Angeles (METR-LA benchmark).",
                domain=slots.domains[0] if slots.domains else None,
                alternatives=["Ask about Kolkata weather, air quality, flood index, or road exposure."],
            )

        is_meta = _is_meta_doc_question(norm)
        is_forecast = bool(_FORECAST_VERB_RE.search(norm))

        # Causal claim gate
        if _CAUSAL_RE.search(norm) and not is_meta and (
            "scenarios" in slots.domains or "transit" in slots.domains or "air_quality" in slots.domains or "flood" in slots.domains
        ):
            return self._refuse(
                trace_id,
                parsed,
                RefusalReasonCode.CAUSAL_CLAIM_UNSUPPORTED,
                "M8 attributions and M9 scenario simulations estimate non-causal model sensitivity within empirical bounds — they cannot establish real-world causality.",
                domain=slots.domains[0] if slots.domains else None,
                alternatives=["Run a bounded M9 what-if sensitivity scenario instead."],
            )

        # Kolkata transit ridership prediction/XAI refused (static topology remains allowed)
        if "kolkata" in slots.cities and "transit" in slots.domains and (
            is_forecast or slots.include_xai or "ridership" in norm or "demand" in norm
        ) and not is_meta:
            return self._refuse(
                trace_id,
                parsed,
                RefusalReasonCode.NO_KOLKATA_RIDERSHIP,
                "Kolkata has static GTFS/OSM transit stop topology only (733 stops, zero observed ridership). Ridership forecasting and XAI are unavailable.",
                city_scope=["kolkata"],
                domain="transit",
                alternatives=[
                    "Inspect Kolkata static transit stop topology",
                    "Forecast NYC MTA benchmark transit demand (e.g., station 1, 1h)",
                ],
            )

        # Kolkata traffic speed / congestion forecast refused (METR-LA is LA only)
        if "kolkata" in slots.cities and "traffic" in slots.domains and not is_meta:
            return self._refuse(
                trace_id,
                parsed,
                RefusalReasonCode.UNSUPPORTED_CITY_DOMAIN,
                "UrbanPulse AI has no Kolkata traffic sensor dataset. Traffic speed forecasting uses the Los Angeles METR-LA 2012 benchmark exclusively.",
                city_scope=["kolkata"],
                domain="traffic",
                alternatives=[
                    "Inspect Los Angeles METR-LA 2012 traffic backtest analytics",
                    "Inspect Kolkata structural road exposure (M6 CASE_B)",
                ],
            )

        # NYC/LA flood or road exposure unsupported
        if any(c in slots.cities for c in ("nyc", "la")) and any(d in slots.domains for d in ("flood", "road_exposure")) and not is_meta:
            return self._refuse(
                trace_id,
                parsed,
                RefusalReasonCode.UNSUPPORTED_CITY_DOMAIN,
                "Flood susceptibility (M5) and structural road exposure (M6) are available only for Kolkata.",
                city_scope=slots.cities,
                domain="flood" if "flood" in slots.domains else "road_exposure",
                alternatives=["Query Kolkata M5 flood susceptibility or M6 road exposure."],
            )

        # Flood probability / inundation forecast refused
        if _FLOOD_PROB_RE.search(norm) and not is_meta:
            return self._refuse(
                trace_id,
                parsed,
                RefusalReasonCode.BLOCKED_FLOOD_PROBABILITY,
                "M5 is a static relative terrain susceptibility index (is_flood_probability=False), not a calibrated flood probability or date-specific inundation forecast.",
                city_scope=["kolkata"],
                domain="flood",
                alternatives=["Show Kolkata ward flood susceptibility index and factor contributions."],
            )

        # Accident hotspots / crash counts refused (CASE_B structural exposure allowed)
        if _ACCIDENT_HOTSPOT_RE.search(norm) and not is_meta and "case_b" not in norm and "exposure" not in norm:
            return self._refuse(
                trace_id,
                parsed,
                RefusalReasonCode.BLOCKED_ACCIDENT_HOTSPOTS,
                "Kolkata road accident records are unavailable (0 records; CASE_A blocked). Observed accident counts, casualties, and hotspots cannot be reported.",
                city_scope=["kolkata"],
                domain="road_exposure",
                alternatives=["Inspect Kolkata M6 CASE_B_RELATIVE_ROAD_RISK structural road exposure."],
            )

        # Live / real-time data refused (unless asking docs why live feeds are unavailable)
        if _LIVE_RE.search(norm) and not is_meta:
            return self._refuse(
                trace_id,
                parsed,
                RefusalReasonCode.NO_LIVE_REALTIME_DATA,
                "UrbanPulse AI operates strictly on historical archives and static spatial layers — live/real-time observations and today's/tomorrow's operational forecasts are unavailable.",
                city_scope=slots.cities,
                domain=slots.domains[0] if slots.domains else None,
                alternatives=["List dataset availability and exact historical UTC coverage bounds."],
            )

        # Off-topic unrelated queries refused
        if _OFF_TOPIC_RE.search(norm) and not slots.domains:
            return self._refuse(
                trace_id,
                parsed,
                RefusalReasonCode.OUT_OF_PLATFORM_SCOPE,
                "This question is outside the UrbanPulse AI urban analytics and documentation scope.",
                alternatives=[
                    "Ask about Kolkata weather, air quality, flood index, or road exposure",
                    "Ask about NYC MTA transit forecasts or LA METR-LA traffic backtests",
                ],
            )

        # 3. Ambiguous bare / underspecified queries
        if _AMBIGUOUS_SHORT_RE.match(norm):
            return self._clarify(
                trace_id,
                parsed,
                "Please specify the city, domain, and operation you want to run.",
                [
                    "Forecast 1h NYC MTA demand for station 1",
                    "Forecast 1h Kolkata PM2.5 air quality",
                    "Show top 5 Kolkata flood susceptibility wards",
                    "List available datasets and UTC coverage",
                ],
            )

        # 4. Scenario simulation intent
        if "scenarios" in slots.domains and not is_meta:
            if _SCENARIO_CATALOG_RE.search(norm) or (slots.scenario_value is None and "what" in norm and "supported" in norm):
                plan = [
                    self._validate_tool_call(
                        0,
                        "scenario_catalog",
                        {"pollutant": slots.pollutant or "pm25"},
                        "Retrieve supported M9 scenario domains, variables, empirical bounds, and blocked scenarios.",
                    )
                ]
                return RoutingDecision(
                    trace_id=trace_id,
                    original_query=raw,
                    normalized_query=norm,
                    intent=IntentCategory.SCENARIO_SIMULATION,
                    action=ExecutionAction.EXECUTE_TOOLS,
                    confidence=0.92,
                    requires_tools=True,
                    city_scope=["nyc", "kolkata", "la"],
                    domain="scenarios",
                    tool_plan=plan,
                    updated_context=self._update_context(parsed, ["nyc", "kolkata", "la"], "scenarios"),
                    policy_notes=["Catalog query for bounded non-causal M9 scenarios."],
                )
            if slots.scenario_value is None:
                return self._clarify(
                    trace_id,
                    parsed,
                    "Please specify the scenario domain, entity ID, horizon, variable, and perturbation delta.",
                    [
                        "Simulate +2°C temperature on NYC transit station 1 at 1h horizon",
                        "Show the M9 scenario catalog and supported variables",
                    ],
                    domain="scenarios",
                )
            domain_arg = "nyc_transit"
            entity_arg = slots.station_complex_id or "1"
            horizon_arg = slots.horizon_hours or 1
            city_scope = ["nyc"]
            if "kolkata" in slots.cities or "air_quality" in slots.domains:
                domain_arg = "kolkata_air_quality"
                entity_arg = "cams_grid_kolkata"
                horizon_arg = slots.horizon_hours or 1
                city_scope = ["kolkata"]
            elif "la" in slots.cities or "traffic" in slots.domains:
                domain_arg = "la_traffic"
                entity_arg = slots.sensor_id or "716328"
                horizon_arg = slots.horizon_minutes or 15
                city_scope = ["la"]
            args: dict[str, Any] = {
                "domain": domain_arg,
                "entity_id": entity_arg,
                "horizon": horizon_arg,
                "variable": slots.scenario_variable or "temperature_2m",
                "op": slots.scenario_op or "delta",
                "value": slots.scenario_value,
                "include_xai": slots.include_xai,
            }
            if domain_arg == "kolkata_air_quality":
                args["pollutant"] = slots.pollutant or "pm25"
            plan = [
                self._validate_tool_call(
                    0,
                    "scenario_simulation",
                    args,
                    "Run bounded M9 what-if sensitivity simulation (non-causal).",
                )
            ]
            return RoutingDecision(
                trace_id=trace_id,
                original_query=raw,
                normalized_query=norm,
                intent=IntentCategory.SCENARIO_SIMULATION,
                action=ExecutionAction.EXECUTE_TOOLS,
                confidence=0.90,
                requires_tools=True,
                city_scope=city_scope,
                domain="scenarios",
                tool_plan=plan,
                updated_context=self._update_context(parsed, city_scope, "scenarios"),
                policy_notes=["MODEL_BASED_SENSITIVITY_ESTIMATE; non-causal."],
            )

        # 5. Prediction / Forecast intent
        if is_forecast and not is_meta:
            if "air_quality" in slots.domains or ("kolkata" in slots.cities and slots.pollutant):
                poll = slots.pollutant or "pm25"
                h_hr = slots.horizon_hours if slots.horizon_hours in {1, 3, 6, 12} else 1
                plan = [
                    self._validate_tool_call(
                        0,
                        "air_quality_forecast",
                        {"pollutant": poll, "horizon_hours": h_hr},
                        "Generate persisted M4 Kolkata CAMS forecast.",
                    )
                ]
                if _MODEL_EVAL_RE.search(norm):
                    plan.append(
                        self._validate_tool_call(
                            1,
                            "air_quality_analytics",
                            {"pollutant": poll, "include_ground_truth": False, "include_evaluation": True},
                            "Include M4 baseline/evaluation metrics because comparison was explicitly requested.",
                        )
                    )
                return RoutingDecision(
                    trace_id=trace_id,
                    original_query=raw,
                    normalized_query=norm,
                    intent=IntentCategory.PREDICTION,
                    action=ExecutionAction.EXECUTE_TOOLS,
                    confidence=0.92,
                    requires_tools=True,
                    city_scope=["kolkata"],
                    domain="air_quality_forecast",
                    tool_plan=plan[: self.max_tool_calls],
                    updated_context=self._update_context(parsed, ["kolkata"], "air_quality"),
                    policy_notes=["CAMS ~45 km archive forecast; 21/24 advanced ML tasks underperformed baselines."],
                )
            if "transit" in slots.domains and "nyc" in slots.cities:
                if not slots.station_complex_id:
                    return self._clarify(
                        trace_id,
                        parsed,
                        "Which NYC MTA station complex ID should I forecast?",
                        ["Forecast 1h NYC MTA demand for station 1", "List NYC MTA stations first"],
                        city_scope=["nyc"],
                        domain="transit",
                    )
                h_hr = slots.horizon_hours if slots.horizon_hours in {1, 3, 6, 12, 24} else 1
                plan = [
                    self._validate_tool_call(
                        0,
                        "transit_demand_forecast",
                        {
                            "city": "nyc",
                            "station_complex_id": slots.station_complex_id,
                            "horizon_hours": h_hr,
                            "include_xai": slots.include_xai,
                        },
                        "Run persisted M7 NYC MTA demand forecast with optional M8 local XAI.",
                    )
                ]
                return RoutingDecision(
                    trace_id=trace_id,
                    original_query=raw,
                    normalized_query=norm,
                    intent=IntentCategory.PREDICTION,
                    action=ExecutionAction.EXECUTE_TOOLS,
                    confidence=0.94,
                    requires_tools=True,
                    city_scope=["nyc"],
                    domain="transit_forecast",
                    tool_plan=plan,
                    updated_context=self._update_context(parsed, ["nyc"], "transit"),
                    policy_notes=["NYC MTA benchmark only (NOT Kolkata)."],
                )
            if "traffic" in slots.domains and "la" in slots.cities:
                if not slots.sensor_id:
                    return self._clarify(
                        trace_id,
                        parsed,
                        "Which LA METR-LA sensor ID should I run the 2012 backtest forecast for?",
                        ["Forecast 15m METR-LA traffic for sensor 716328", "Show METR-LA model comparison"],
                        city_scope=["la"],
                        domain="traffic",
                    )
                h_min = slots.horizon_minutes if slots.horizon_minutes in {15, 30, 60} else 15
                plan = [
                    self._validate_tool_call(
                        0,
                        "traffic_forecast",
                        {"dataset_id": "metr_la", "sensor_id": slots.sensor_id, "horizon_minutes": h_min},
                        "Run persisted M3 LA METR-LA 2012 backtest forecast.",
                    )
                ]
                return RoutingDecision(
                    trace_id=trace_id,
                    original_query=raw,
                    normalized_query=norm,
                    intent=IntentCategory.PREDICTION,
                    action=ExecutionAction.EXECUTE_TOOLS,
                    confidence=0.92,
                    requires_tools=True,
                    city_scope=["la"],
                    domain="traffic_forecast",
                    tool_plan=plan,
                    updated_context=self._update_context(parsed, ["la"], "traffic"),
                    policy_notes=["LA METR-LA 2012 historical backtest only (NOT Kolkata)."],
                )
            return self._clarify(
                trace_id,
                parsed,
                "Which city and domain do you want to forecast?",
                [
                    "Kolkata air quality (CAMS 1h–12h)",
                    "NYC MTA transit demand (1h–24h, benchmark)",
                    "LA METR-LA traffic speed (15/30/60m, 2012 backtest)",
                ],
            )

        # 6. Dataset metadata intent
        if _DATASET_META_RE.search(norm) and not (
            "flood" in slots.domains or "road_exposure" in slots.domains
        ):
            city_arg = slots.cities[0] if len(slots.cities) == 1 else "all"
            plan = [
                self._validate_tool_call(
                    0,
                    "dataset_availability",
                    {"city": city_arg},
                    "Return exact row counts, UTC coverage bounds, and unavailable datasets.",
                )
            ]
            return RoutingDecision(
                trace_id=trace_id,
                original_query=raw,
                normalized_query=norm,
                intent=IntentCategory.DATASET_METADATA,
                action=ExecutionAction.EXECUTE_TOOLS,
                confidence=0.95,
                requires_tools=True,
                city_scope=["kolkata", "nyc", "la"] if city_arg == "all" else [city_arg],
                domain="metadata",
                tool_plan=plan,
                updated_context=self._update_context(parsed, ["kolkata", "nyc", "la"] if city_arg == "all" else [city_arg], "metadata"),
            )

        # 7. Pure analytical vs Hybrid (tools + docs)
        analytical_domains = [
            d for d in slots.domains if d in {"flood", "road_exposure", "air_quality", "weather", "traffic", "transit"}
        ]
        wants_docs = "docs" in slots.domains or is_meta
        wants_data_action = bool(
            re.search(r"\b(?:show|list|top|rank|summary|summarize|stats|statistics|average|mean|max|min|compare|evaluate|validation|score|ward|density)\b", norm)
            or slots.ward_id
            or slots.station_complex_id
            or slots.sensor_id
            or slots.start_date
        )

        if analytical_domains and (not wants_docs or wants_data_action):
            dom = analytical_domains[0]
            plan = []
            city_scope = ["kolkata"]
            notes: list[str] = []

            if dom == "flood":
                args = {"limit": 10, "include_contributions": True}
                if slots.ward_id:
                    args["ward_id"] = slots.ward_id
                plan.append(
                    self._validate_tool_call(0, "flood_susceptibility", args, "Fetch M5 static flood susceptibility index.")
                )
                notes.append("is_flood_probability=False (RULE_BASED_INDEX).")
            elif dom == "road_exposure":
                args = {"limit": 10}
                if slots.ward_id:
                    args["ward_id"] = slots.ward_id
                plan.append(
                    self._validate_tool_call(0, "road_exposure_analytics", args, "Fetch M6 CASE_B structural road exposure.")
                )
                notes.append("CASE_B_RELATIVE_ROAD_RISK; 0 accident records.")
            elif dom == "air_quality":
                poll = slots.pollutant or "pm25"
                if _MODEL_EVAL_RE.search(norm) and "openaq" not in norm:
                    plan.append(
                        self._validate_tool_call(0, "model_evaluation_summary", {"domain": "air_quality"}, "Fetch M4 model evaluation metrics.")
                    )
                else:
                    plan.append(
                        self._validate_tool_call(
                            0,
                            "air_quality_analytics",
                            {"pollutant": poll, "include_ground_truth": True, "include_evaluation": True},
                            "Fetch Kolkata CAMS & OpenAQ v3 ground-truth validation analytics.",
                        )
                    )
            elif dom == "weather":
                if _TIME_SERIES_RE.search(norm) or slots.start_date:
                    plan.append(
                        self._validate_tool_call(
                            0,
                            "time_series_summary",
                            {
                                "dataset_id": "kolkata_weather_hourly",
                                "metric": slots.weather_variable or "temperature_2m",
                                "start_date": slots.start_date,
                                "end_date": slots.end_date,
                            },
                            "Compute parameterized Kolkata 2024 ERA5 summary stats.",
                        )
                    )
                else:
                    plan.append(
                        self._validate_tool_call(
                            0,
                            "weather_eda_summary",
                            {
                                "scope": "full_year_2024",
                                "variable": slots.weather_variable or "temperature_2m",
                            },
                            "Fetch Kolkata ERA5 univariate EDA statistics.",
                        )
                    )
            elif dom == "traffic":
                city_scope = ["la"]
                if _MODEL_EVAL_RE.search(norm):
                    plan.append(
                        self._validate_tool_call(0, "model_evaluation_summary", {"domain": "traffic"}, "Fetch LA METR-LA evaluation summary.")
                    )
                else:
                    plan.append(
                        self._validate_tool_call(
                            0,
                            "traffic_analytics",
                            {"dataset_id": "metr_la", "horizon_minutes": slots.horizon_minutes},
                            "Fetch LA METR-LA 2012 traffic analytics.",
                        )
                    )
                notes.append("LA METR-LA 2012 benchmark only (NOT Kolkata).")
            elif dom == "transit":
                if "kolkata" in slots.cities:
                    city_scope = ["kolkata"]
                    plan.append(
                        self._validate_tool_call(0, "transit_analytics", {"city": "kolkata", "limit": 10}, "Fetch Kolkata static GTFS/OSM stop topology.")
                    )
                    notes.append("Static topology only; zero observed ridership.")
                else:
                    city_scope = ["nyc"]
                    if _MODEL_EVAL_RE.search(norm):
                        plan.append(
                            self._validate_tool_call(0, "model_evaluation_summary", {"domain": "transit"}, "Fetch NYC MTA model evaluation summary.")
                        )
                    else:
                        plan.append(
                            self._validate_tool_call(0, "transit_analytics", {"city": "nyc", "limit": 10}, "Fetch NYC MTA station inventory.")
                        )
                    notes.append("NYC MTA benchmark only (NOT Kolkata).")

            action = ExecutionAction.HYBRID_TOOLS_AND_DOCS if wants_docs else ExecutionAction.EXECUTE_TOOLS
            mod_flt = _infer_module_filter(norm)
            ret_flt = RetrievalFilter(module=mod_flt) if (wants_docs and mod_flt) else None
            return RoutingDecision(
                trace_id=trace_id,
                original_query=raw,
                normalized_query=norm,
                intent=IntentCategory.ANALYTICAL,
                action=action,
                confidence=0.90,
                requires_retrieval=wants_docs,
                requires_tools=True,
                city_scope=city_scope,
                domain=dom,
                retrieval_query=raw if wants_docs else None,
                retrieval_filter=ret_flt,
                tool_plan=plan[: self.max_tool_calls],
                updated_context=self._update_context(parsed, city_scope, dom),
                policy_notes=notes,
            )

        # 8. Documentation intent
        if wants_docs:
            mod_flt = _infer_module_filter(norm)
            return RoutingDecision(
                trace_id=trace_id,
                original_query=raw,
                normalized_query=norm,
                intent=IntentCategory.DOCUMENTATION,
                action=ExecutionAction.RETRIEVE_DOCS,
                confidence=0.88,
                requires_retrieval=True,
                requires_tools=False,
                city_scope=slots.cities or ["platform"],
                domain="documentation",
                retrieval_query=raw,
                retrieval_filter=RetrievalFilter(module=mod_flt) if mod_flt else None,
                updated_context=parsed.applied_context,
            )

        # 9. General project intent
        if _PROJECT_GENERAL_RE.search(norm) or "project" in slots.domains:
            return RoutingDecision(
                trace_id=trace_id,
                original_query=raw,
                normalized_query=norm,
                intent=IntentCategory.GENERAL_PROJECT,
                action=ExecutionAction.RETRIEVE_DOCS,
                confidence=0.85,
                requires_retrieval=True,
                requires_tools=False,
                city_scope=["platform"],
                domain="project",
                retrieval_query=raw,
                retrieval_filter=RetrievalFilter(doc_type=["readme", "roadmap", "module", "architecture"]),
                updated_context=parsed.applied_context,
            )

        # 10. Model evaluation without domain -> clarify
        if _MODEL_EVAL_RE.search(norm):
            return self._clarify(
                trace_id,
                parsed,
                "Which domain's model evaluation would you like to inspect?",
                ["Kolkata air quality (M4)", "NYC MTA transit demand (M7)", "LA METR-LA traffic (M3)"],
            )

        # 11. Fallback: short/unclear -> clarification; otherwise out-of-scope refusal
        if len(norm.split()) <= 4:
            return self._clarify(
                trace_id,
                parsed,
                "I could not determine the exact UrbanPulse task. Which option matches your question?",
                [
                    "List available datasets and coverage",
                    "Search project documentation",
                    "Show Kolkata flood susceptibility or road exposure",
                    "Forecast NYC MTA demand or Kolkata PM2.5",
                ],
            )
        return self._refuse(
            trace_id,
            parsed,
            RefusalReasonCode.OUT_OF_PLATFORM_SCOPE,
            "Question could not be mapped to a supported UrbanPulse analytical tool or documentation source.",
            alternatives=[
                "Ask about Kolkata weather, air quality, flood index, or road exposure",
                "Ask about NYC MTA transit forecasts or LA METR-LA traffic backtests",
                "Ask about project architecture, modules, or API documentation",
            ],
        )


class RoutingOrchestrator:
    """Single-pass, loop-free orchestrator connecting IntentRouter, Retrieval, and ToolExecutor."""

    def __init__(
        self,
        router: IntentRouter,
        retriever: KnowledgeRetriever,
        executor: ToolExecutor,
        *,
        max_tool_calls: int = 3,
    ) -> None:
        self.router = router
        self.retriever = retriever
        self.executor = executor
        self.max_tool_calls = min(max_tool_calls, router.max_tool_calls, executor.config.max_calls_per_turn)

    def check_history_safety(self, history: Iterable[tuple[str, str]]) -> str | None:
        """Scan client-supplied history turns for prompt-injection / role-spoofing payloads."""
        for _role, content in history:
            rule = contains_injection_attempt(content)
            if rule is not None:
                return rule
        return None

    def route(self, query: str, context_state: ContextState | None = None) -> RoutingDecision:
        return self.router.route(query, context_state=context_state)

    def execute_decision(self, decision: RoutingDecision) -> OrchestrationTrace:
        """Execute a validated RoutingDecision in a single bounded pass (zero loops)."""
        t0 = time.perf_counter()
        retrieval_resp: RetrievalResponse | None = None
        tool_results: list[ToolResult] = []
        loop_prevented = False
        executed_steps = 0

        if decision.action in {ExecutionAction.REFUSE, ExecutionAction.REQUEST_CLARIFICATION}:
            return OrchestrationTrace(
                trace_id=decision.trace_id,
                original_query=decision.original_query,
                decision=decision,
                executed_steps=0,
                max_steps_allowed=self.max_tool_calls,
                total_duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        # Document retrieval step (independent of final response generation)
        if decision.requires_retrieval and decision.retrieval_query:
            retrieval_resp = self.retriever.search(
                decision.retrieval_query,
                filters=decision.retrieval_filter,
            )

        # Bounded, deduplicated tool execution (prevents redundant/infinite loops)
        if decision.requires_tools and decision.tool_plan:
            seen_signatures: set[str] = set()
            batch: list[ToolCallRequest] = []
            for planned in decision.tool_plan:
                if not planned.validated:
                    tool_results.append(
                        ToolResult(
                            tool_name=planned.tool_name,
                            status=ToolStatus.VALIDATION_ERROR,
                            city_scope=decision.city_scope,
                            domain=decision.domain or "unknown",
                            error_code="PRE_EXECUTION_VALIDATION_FAILED",
                            error_message=planned.validation_error or "Planned tool call failed validation.",
                        )
                    )
                    continue
                sig = f"{planned.tool_name}:{json.dumps(planned.arguments, sort_keys=True)}"
                if sig in seen_signatures:
                    loop_prevented = True
                    continue
                seen_signatures.add(sig)
                if len(batch) >= self.max_tool_calls:
                    loop_prevented = True
                    break
                batch.append(ToolCallRequest(tool_name=planned.tool_name, arguments=planned.arguments))

            if batch:
                tool_results.extend(self.executor.execute_batch(batch))
                executed_steps = len(batch)

        return OrchestrationTrace(
            trace_id=decision.trace_id,
            original_query=decision.original_query,
            decision=decision,
            retrieval_response=retrieval_resp,
            tool_results=tool_results,
            executed_steps=executed_steps,
            max_steps_allowed=self.max_tool_calls,
            loop_prevented=loop_prevented,
            total_duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    def handle(self, query: str, context_state: ContextState | None = None) -> OrchestrationTrace:
        """Route and execute a query in one traceable single-pass call."""
        decision = self.route(query, context_state=context_state)
        return self.execute_decision(decision)
