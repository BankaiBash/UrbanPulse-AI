"""M10.7 — Evidence assembly and grounded answer generation orchestrator."""

from __future__ import annotations

from typing import Any

from urbanpulse.assistant.generation_schemas import (
    AssistantResponseStatus,
    Citation,
    ConflictNotice,
    EvidenceBundle,
    GeneratedAnswer,
    ProviderId,
    ProviderMeta,
    ResponseVerbosity,
    ValidationReport,
)
from urbanpulse.assistant.providers import (
    DeterministicProvider,
    LLMProvider,
    ProviderError,
    SynthesisRequest,
)
from urbanpulse.assistant.routing_schemas import ExecutionAction, OrchestrationTrace
from urbanpulse.assistant.security import (
    enforce_response_size_limit,
    redact_sensitive_text,
    sanitize_untrusted_text,
)
from urbanpulse.assistant.tool_schemas import ToolResult, ToolStatus
from urbanpulse.assistant.validator import validate_answer

_EPISTEMIC_LABEL_MAP: dict[str, str] = {
    "REAL_OBSERVED": "measured observations",
    "MODEL_PREDICTED": "model predictions",
    "HISTORICAL_BACKTEST": "historical backtest",
    "RULE_BASED_INDEX": "static rule-based index (not probability)",
    "STATIC_INFRASTRUCTURE": "static infrastructure data",
    "MODEL_BASED_SENSITIVITY_ESTIMATE": "non-causal scenario sensitivity estimate",
    "DOCUMENTATION": "project documentation",
    "SYSTEM_METADATA": "system metadata",
    "UNAVAILABLE": "unavailable",
}


def _dedup_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        cleaned = item.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)
    return out


def _extract_tool_facts(res: ToolResult) -> list[str]:
    """Convert structured M10.5 ToolResult into plain-language, number-faithful facts."""
    d = res.data or {}
    name = res.tool_name
    facts: list[str] = []

    if name == "dataset_availability":
        ds = d.get("datasets", [])
        avail = [x for x in ds if isinstance(x, dict) and x.get("available")]
        unavail = d.get("unavailable_datasets", [])
        facts.append(f"{len(avail)} approved datasets are available with verified UTC coverage.")
        for item in avail[:6]:
            span = ""
            if item.get("coverage_start_utc") and item.get("coverage_end_utc"):
                span = f" ({str(item['coverage_start_utc'])[:10]} to {str(item['coverage_end_utc'])[:10]})"
            facts.append(f"{item['dataset_id']} ({item['city']}): {item['row_count']} rows{span}.")
        if unavail:
            names = ", ".join(str(u.get("dataset_id")) for u in unavail[:4] if isinstance(u, dict))
            facts.append(f"Unavailable datasets: {names}.")
        return facts

    if name == "time_series_summary":
        unit = d.get("unit", "")
        date_window_note = " (UTC date filter)" if (d.get("start_date") or d.get("end_date")) else ""
        facts.append(
            f"{d.get('dataset_id')} {d.get('metric')} has {d.get('non_null_rows')} measured/modeled non-null rows "
            f"({d.get('null_rows')} missing/null rows) from {str(d.get('coverage_start_utc', ''))[:10]} "
            f"to {str(d.get('coverage_end_utc', ''))[:10]}{date_window_note}."
        )
        facts.append(
            f"Summary ({unit}): mean {d.get('mean')}, median {d.get('median')}, "
            f"min {d.get('min')}, max {d.get('max')}, p95 {d.get('p95')}."
        )
        return facts

    if name == "weather_eda_summary":
        raw_stats = d.get("statistics")
        stats: dict[str, Any] = raw_stats if isinstance(raw_stats, dict) else d
        unit = d.get("unit", "")
        mean = stats.get("mean")
        med = stats.get("median")
        if mean is not None:
            facts.append(
                f"Kolkata ERA5 {d.get('variable', 'weather')} ({unit}): mean {mean}, median {med}, "
                f"min {stats.get('min')}, max {stats.get('max')}."
            )
        return facts

    if name == "flood_susceptibility":
        facts.append(
            "Kolkata M5 flood output is a static relative terrain susceptibility index "
            "(is_flood_probability=False), not a calibrated flood probability."
        )
        features = d.get("wards", {}).get("features", []) if isinstance(d.get("wards"), dict) else []
        for feat in features[:5]:
            props = feat.get("properties", {}) if isinstance(feat, dict) else {}
            if props:
                facts.append(
                    f"Ward {props.get('ward_id', props.get('ward_no', '?'))}: "
                    f"score {props.get('susceptibility_score', props.get('score'))} "
                    f"({props.get('susceptibility_tier', props.get('tier', 'unclassified'))})."
                )
        return facts

    if name == "road_exposure_analytics":
        facts.append(
            "Kolkata M6 uses CASE_B_RELATIVE_ROAD_RISK structural exposure only; "
            "observed road accident records = 0 (CASE_A blocked)."
        )
        rn = d.get("road_network", {}) if isinstance(d.get("road_network"), dict) else {}
        road_len = rn.get("total_length_km") if rn.get("total_length_km") is not None else rn.get("total_road_length_km")
        seg_count = rn.get("sample_size")
        if road_len is not None:
            seg_part = f" across {seg_count} segments" if seg_count is not None else ""
            facts.append(f"Total clipped OSM road network: {road_len} km{seg_part}.")
        return facts

    if name == "transit_analytics":
        if res.city_scope == ["kolkata"]:
            facts.append(
                f"Kolkata static transit topology contains {d.get('total_stops', 733)} stops "
                f"across {d.get('ward_count', 141)} wards with zero observed ridership."
            )
        else:
            st = d.get("stations", [])
            facts.append(
                f"NYC MTA benchmark returned {d.get('total', len(st))} station complexes "
                f"(showing {len(st)})."
            )
        return facts

    if name == "transit_demand_forecast":
        fc = d.get("forecast", {}) if isinstance(d.get("forecast"), dict) else {}
        pred = fc.get("predicted_ridership", fc.get("prediction"))
        horizon = fc.get("requested_horizon_hours") or fc.get("horizon_hours") or "?"
        unit = fc.get("unit") or res.units.get("ridership") or "passengers/hour"
        if pred is not None:
            facts.append(
                f"NYC MTA model prediction for station {fc.get('station_complex_id', '?')} "
                f"({horizon}h horizon): {pred} {unit}."
            )
        xai = d.get("xai_explanation", {}) if isinstance(d.get("xai_explanation"), dict) else {}
        contribs = xai.get("top_contributions") or xai.get("contributions") or []
        if isinstance(contribs, list) and contribs:
            top = contribs[0]
            if isinstance(top, dict):
                facts.append(
                    f"Top attribution feature: {top.get('feature')} "
                    f"(contribution {top.get('contribution')}, non-causal local model attribution)."
                )
        return facts

    if name == "air_quality_forecast":
        pred = d.get("predicted_value", d.get("forecast_value", d.get("prediction")))
        if pred is not None:
            facts.append(
                f"Kolkata CAMS model prediction for {d.get('pollutant')} "
                f"({d.get('horizon_hours')}h horizon): {pred} {res.units.get(str(d.get('pollutant')), 'µg/m³')}."
            )
        return facts

    if name == "air_quality_analytics":
        ov = d.get("overview", {}) if isinstance(d.get("overview"), dict) else {}
        if ov.get("total_rows") is not None:
            facts.append(f"Kolkata CAMS overview covers {ov.get('total_rows')} hourly rows.")
        gt = d.get("ground_truth_validation", {}) if isinstance(d.get("ground_truth_validation"), dict) else {}
        if gt:
            summary = gt.get("summary") or gt.get("metrics") or {}
            if isinstance(summary, dict) and summary.get("matched_count") is not None:
                facts.append(
                    f"OpenAQ vs CAMS ground-truth validation matched {summary.get('matched_count')} observations "
                    f"(MAE {summary.get('mae')}, bias {summary.get('bias')})."
                )
        return facts

    if name == "traffic_forecast":
        pred = d.get("predicted_speed_mph", d.get("prediction"))
        if pred is not None:
            facts.append(
                f"LA METR-LA 2012 backtest speed prediction for sensor {d.get('sensor_id', '?')} "
                f"({d.get('horizon_minutes', '?')} min): {pred} mph."
            )
        return facts

    if name == "scenario_simulation":
        base = d.get("baseline_prediction")
        scen = d.get("scenario_prediction")
        diff = d.get("absolute_difference") if d.get("absolute_difference") is not None else d.get("delta")
        pct = d.get("percentage_difference") if d.get("percentage_difference") is not None else d.get("pct_change")
        unit = d.get("unit", "")
        unit_suffix = f" {unit}" if unit else ""
        pct_part = f" ({pct}%)" if pct is not None else ""
        facts.append(
            f"Non-causal scenario sensitivity estimate ({d.get('domain')}): baseline {base}, "
            f"scenario {scen}, change {diff}{pct_part}{unit_suffix}."
        )
        return facts

    # Generic fallback for other tools (catalog, evaluation, custom stub tools)
    for k, v in list(d.items())[:5]:
        if isinstance(v, (int, float, str)) and len(str(v)) <= 120:
            facts.append(f"{k}: {v}")
    return facts


def _detect_conflicts(tool_results: list[ToolResult]) -> list[ConflictNotice]:
    """Detect real discrepancies or mixed availability across evidence sources."""
    conflicts: list[ConflictNotice] = []
    ok_tools = [r for r in tool_results if r.status == ToolStatus.OK]
    failed_tools = [
        r for r in tool_results if r.status in {ToolStatus.UNAVAILABLE, ToolStatus.TIMEOUT, ToolStatus.ERROR}
    ]
    if ok_tools and failed_tools:
        conflicts.append(
            ConflictNotice(
                topic="Partial source availability",
                sources=[r.tool_name for r in ok_tools + failed_tools],
                summary=(
                    f"Retrieved data from {', '.join(r.tool_name for r in ok_tools)}, "
                    f"while {', '.join(r.tool_name for r in failed_tools)} returned unavailable/error."
                ),
            )
        )

    # CAMS (model-predicted ~45km) vs OpenAQ (measured station) divergence
    for r in ok_tools:
        if r.tool_name == "air_quality_analytics":
            gt = r.data.get("ground_truth_validation", {}) if isinstance(r.data, dict) else {}
            if isinstance(gt, dict):
                summary = gt.get("summary") or gt.get("metrics") or {}
                if isinstance(summary, dict):
                    bias = summary.get("bias")
                    mae = summary.get("mae")
                    if (isinstance(bias, (int, float)) and abs(bias) > 5.0) or (
                        isinstance(mae, (int, float)) and mae > 10.0
                    ):
                        conflicts.append(
                            ConflictNotice(
                                topic="Measured OpenAQ vs. modeled CAMS divergence",
                                sources=["v_air_quality_observations", "kolkata_air_quality_cams"],
                                summary=(
                                    f"Station measurements (REAL_OBSERVED) diverge from coarse ~45 km CAMS "
                                    f"predictions (MODEL_PREDICTED) with MAE={mae} and bias={bias}."
                                ),
                            )
                        )

        # Explicit conflict hints injected by callers/tests via structured data
        if isinstance(r.data, dict) and r.data.get("conflict_note"):
            conflicts.append(
                ConflictNotice(
                    topic=str(r.data.get("conflict_topic", "Source discrepancy")),
                    sources=[r.tool_name],
                    summary=str(r.data["conflict_note"]),
                )
            )

    # Compare numeric `value` / `mean` when two OK tools report the same metric & city
    seen_means: dict[tuple[str, str], tuple[str, float]] = {}
    for r in ok_tools:
        if not r.city_scope or not isinstance(r.data, dict):
            continue
        val = r.data.get("mean")
        metric = r.data.get("metric")
        if isinstance(val, (int, float)) and isinstance(metric, str):
            key = (r.city_scope[0], metric.lower())
            if key in seen_means:
                prev_tool, prev_val = seen_means[key]
                denom = max(abs(prev_val), abs(float(val)), 1.0)
                if abs(float(val) - prev_val) / denom > 0.15:
                    conflicts.append(
                        ConflictNotice(
                            topic=f"Conflicting {metric} estimates ({r.city_scope[0]})",
                            sources=[prev_tool, r.tool_name],
                            summary=(
                                f"{prev_tool} reported mean {prev_val} while {r.tool_name} reported mean {val} "
                                "due to differing windows or source methodologies."
                            ),
                        )
                    )
            else:
                seen_means[key] = (r.tool_name, float(val))
    return conflicts


def build_evidence_bundle(trace: OrchestrationTrace) -> EvidenceBundle:
    """Assemble an immutable EvidenceBundle from M10.6 OrchestrationTrace."""
    decision = trace.decision
    facts: list[str] = []
    doc_passages: list[dict[str, Any]] = []
    tool_summaries: list[dict[str, Any]] = []
    badges: list[str] = []
    units: dict[str, str] = {}
    time_periods: list[str] = []
    model_versions: list[str] = []
    citations: list[Citation] = []
    limitations: list[str] = list(decision.policy_notes)
    missing_notes: list[str] = []
    ui_routes: list[str] = []
    cit_idx = 1

    ok_tool_count = 0
    failed_tool_count = 0

    # Structured analytical tools
    for res in trace.tool_results:
        if res.status == ToolStatus.OK:
            ok_tool_count += 1
            facts.extend(_extract_tool_facts(res))
            badges.extend(res.provenance_badges)
            units.update(res.units)
            for fk, fv in res.data_freshness.items():
                if fv:
                    time_periods.append(f"{fk}: {fv}")
            if res.model_version:
                model_versions.append(res.model_version)
            limitations.extend(res.limitations)
            if res.ui_route:
                ui_routes.append(res.ui_route)
            source_id = res.approved_views[0] if res.approved_views else res.tool_name
            ctype = (
                "STATIC_INDEX"
                if "RULE_BASED_INDEX" in res.provenance_badges
                else ("MODEL_ARTIFACT" if res.model_version else "ANALYTICAL_TOOL")
            )
            citations.append(
                Citation(
                    citation_id=cit_idx,
                    source_type=ctype,  # type: ignore[arg-type]
                    source_id=source_id,
                    title=f"Tool: {res.tool_name}",
                    provenance_badges=list(res.provenance_badges),
                    ui_route=res.ui_route,
                )
            )
            cit_idx += 1
            tool_summaries.append(
                {
                    "tool_name": res.tool_name,
                    "status": res.status.value,
                    "provenance_badges": res.provenance_badges,
                    "units": res.units,
                    "data": res.data,
                    "model_version": res.model_version,
                }
            )
        else:
            failed_tool_count += 1
            reason = redact_sensitive_text(res.error_message or res.error_code or res.status.value)
            missing_notes.append(f"{res.tool_name} ({res.status.value}): {reason}")

    # Retrieved documentation passages (treated strictly as untrusted data)
    ret = trace.retrieval_response
    doc_hits = ret.hits if ret is not None else []
    untrusted_neutralized = False
    for hit in doc_hits:
        clean_excerpt, neutralized = sanitize_untrusted_text(hit.excerpt, max_chars=500)
        if neutralized:
            untrusted_neutralized = True
        safe_title = redact_sensitive_text(hit.title)
        safe_heading = redact_sensitive_text(hit.heading_breadcrumb)
        badges.append("DOCUMENTATION")
        citations.append(
            Citation(
                citation_id=cit_idx,
                source_type="DOCUMENTATION",
                source_id=hit.source_path,
                title=safe_title,
                section=safe_heading,
                excerpt=clean_excerpt,
                provenance_badges=["DOCUMENTATION"],
            )
        )
        doc_passages.append(
            {
                "citation_id": cit_idx,
                "source_path": hit.source_path,
                "heading": safe_heading,
                "excerpt": clean_excerpt,
                "score": hit.score,
            }
        )
        cit_idx += 1
    if untrusted_neutralized:
        limitations.append(
            "Untrusted directive or sensitive content in retrieved documentation was neutralized before answer synthesis."
        )
    if ret is not None and ret.warning:
        limitations.append(redact_sensitive_text(ret.warning))

    badges = _dedup_preserve(badges)
    epistemic = _dedup_preserve([_EPISTEMIC_LABEL_MAP.get(b, b) for b in badges])
    conflicts = _detect_conflicts(trace.tool_results)
    has_any = ok_tool_count > 0 or len(doc_hits) > 0
    has_partial = has_any and failed_tool_count > 0

    return EvidenceBundle(
        trace_id=trace.trace_id,
        query=trace.original_query,
        intent=decision.intent,
        action=decision.action,
        city_scope=decision.city_scope,
        domain=decision.domain,
        facts=facts,
        doc_passages=doc_passages,
        tool_summaries=tool_summaries,
        epistemic_labels=epistemic,
        provenance_badges=badges,
        units=units,
        time_periods=_dedup_preserve(time_periods),
        model_versions=_dedup_preserve(model_versions),
        citations=citations,
        conflicts=conflicts,
        missing_notes=_dedup_preserve(missing_notes),
        limitations=_dedup_preserve(limitations),
        ui_routes=_dedup_preserve(ui_routes),
        has_partial_evidence=has_partial,
        has_any_evidence=has_any,
    )


def _suggest_followups(evidence: EvidenceBundle) -> list[str]:
    dom = evidence.domain
    if dom == "flood":
        return ["Show factor contributions for Ward 45 flood susceptibility", "Explain M5 flood methodology"]
    if dom == "air_quality" or dom == "air_quality_forecast":
        return ["Forecast 6h Kolkata PM2.5 and compare against baseline evaluation"]
    if dom == "transit" or dom == "transit_forecast":
        return ["Simulate +2°C temperature scenario on NYC transit station 1 at 1h"]
    if dom == "road_exposure":
        return ["Show Kolkata road exposure methodology and OSM coverage"]
    return ["List available datasets and UTC coverage bounds"]


class GroundedAnswerGenerator:
    """Synthesizes validated, citation-backed answers with honest deterministic fallback."""

    def __init__(
        self,
        provider: LLMProvider | None = None,
        *,
        fallback_provider: DeterministicProvider | None = None,
        max_answer_chars: int = 8000,
    ) -> None:
        self.fallback_provider = fallback_provider or DeterministicProvider()
        self.provider: LLMProvider = provider or self.fallback_provider
        self.max_answer_chars = max_answer_chars

    def generate(
        self,
        trace: OrchestrationTrace,
        *,
        verbosity: ResponseVerbosity = ResponseVerbosity.CONCISE,
    ) -> GeneratedAnswer:
        decision = trace.decision

        # 1. Explicit refusal (no LLM call, honest alternatives)
        if decision.action == ExecutionAction.REFUSE:
            lines = [decision.refusal_reason or "This request cannot be answered with available UrbanPulse data."]
            if decision.suggested_alternatives:
                lines.append("Try instead:")
                for alt in decision.suggested_alternatives:
                    lines.append(f"- {alt}")
            safe_refusal, _ = enforce_response_size_limit(
                redact_sensitive_text("\n".join(lines)), max_chars=self.max_answer_chars
            )
            return GeneratedAnswer(
                trace_id=trace.trace_id,
                status=AssistantResponseStatus.REFUSED_OUT_OF_SCOPE,
                intent=decision.intent,
                verbosity=verbosity,
                refusal_code=decision.refusal_code,
                city_scope=decision.city_scope,
                domain=decision.domain,
                answer=safe_refusal,
                provenance_badges=["UNAVAILABLE"],
                limitations=decision.policy_notes,
                suggested_followups=decision.suggested_alternatives,
                context_state=decision.updated_context,
                provider_meta=ProviderMeta(
                    requested_provider=self.provider.provider_id,
                    executed_provider=ProviderId.DETERMINISTIC,
                    model_name=self.fallback_provider.model_name,
                    llm_used=False,
                    fallback_used=False,
                    validator_passed=True,
                ),
                validation=ValidationReport(passed=True),
            )

        # 2. Ambiguous query -> clarification
        if decision.action == ExecutionAction.REQUEST_CLARIFICATION:
            lines = [decision.clarification_question or "Please clarify your request."]
            if decision.clarification_options:
                lines.append("Options:")
                for opt in decision.clarification_options:
                    lines.append(f"- {opt}")
            safe_clarify, _ = enforce_response_size_limit(
                redact_sensitive_text("\n".join(lines)), max_chars=self.max_answer_chars
            )
            return GeneratedAnswer(
                trace_id=trace.trace_id,
                status=AssistantResponseStatus.CLARIFICATION_NEEDED,
                intent=decision.intent,
                verbosity=verbosity,
                city_scope=decision.city_scope,
                domain=decision.domain,
                answer=safe_clarify,
                suggested_followups=decision.clarification_options,
                context_state=decision.updated_context,
                provider_meta=ProviderMeta(
                    requested_provider=self.provider.provider_id,
                    executed_provider=ProviderId.DETERMINISTIC,
                    model_name=self.fallback_provider.model_name,
                    llm_used=False,
                    fallback_used=False,
                    validator_passed=True,
                ),
                validation=ValidationReport(passed=True),
            )

        # 3. Assemble immutable EvidenceBundle
        evidence = build_evidence_bundle(trace)

        # 4. Zero evidence -> honest UNAVAILABLE (never invent numbers or run LLM)
        if not evidence.has_any_evidence:
            msg_lines = ["No verified evidence is currently available to answer this question."]
            if evidence.missing_notes:
                msg_lines.append("Details:")
                for note in evidence.missing_notes:
                    msg_lines.append(f"- {note}")
            safe_unavail, _ = enforce_response_size_limit(
                redact_sensitive_text("\n".join(msg_lines)), max_chars=self.max_answer_chars
            )
            return GeneratedAnswer(
                trace_id=trace.trace_id,
                status=AssistantResponseStatus.UNAVAILABLE,
                intent=decision.intent,
                verbosity=verbosity,
                city_scope=evidence.city_scope,
                domain=evidence.domain,
                answer=safe_unavail,
                provenance_badges=["UNAVAILABLE"],
                missing_notes=evidence.missing_notes,
                limitations=evidence.limitations,
                suggested_followups=_suggest_followups(evidence),
                context_state=decision.updated_context,
                provider_meta=ProviderMeta(
                    requested_provider=self.provider.provider_id,
                    executed_provider=ProviderId.DETERMINISTIC,
                    model_name=self.fallback_provider.model_name,
                    llm_used=False,
                    fallback_used=False,
                    validator_passed=True,
                ),
                validation=ValidationReport(passed=True),
                evidence_summary={"facts": 0, "citations": 0, "conflicts": 0},
            )

        # 5. Synthesize via configured provider with honest fallback & validation
        req = SynthesisRequest(query=trace.original_query, evidence=evidence, verbosity=verbosity)
        requested_id = self.provider.provider_id
        fallback_used = False
        fallback_reason: str | None = None
        violations: list[str] = []

        if requested_id == ProviderId.DETERMINISTIC:
            output = self.fallback_provider.synthesize(req)
            validation = validate_answer(output.text, evidence, llm_used=False)
        else:
            if not self.provider.is_available():
                fallback_used = True
                fallback_reason = "PROVIDER_UNAVAILABLE"
                output = self.fallback_provider.synthesize(req)
                validation = validate_answer(output.text, evidence, llm_used=False)
            else:
                try:
                    output = self.provider.synthesize(req)
                    validation = validate_answer(output.text, evidence, llm_used=output.llm_used)
                    if not validation.passed:
                        violations = (
                            [f"ungrounded_number:{n}" for n in validation.ungrounded_numbers]
                            + [f"forbidden_claim:{c}" for c in validation.forbidden_claims]
                            + [f"missing_attribution:{m}" for m in validation.missing_attributions]
                        )
                        fallback_used = True
                        fallback_reason = "EVIDENCE_VALIDATION_FAILED"
                        output = self.fallback_provider.synthesize(req)
                except ProviderError:
                    fallback_used = True
                    fallback_reason = "PROVIDER_ERROR"
                    output = self.fallback_provider.synthesize(req)
                    validation = validate_answer(output.text, evidence, llm_used=False)

        # 6. Defense-in-depth redaction + response size cap & honest response status
        safe_answer = redact_sensitive_text(output.text)
        safe_answer, was_truncated = enforce_response_size_limit(safe_answer, max_chars=self.max_answer_chars)
        final_limitations = list(evidence.limitations)
        if was_truncated:
            final_limitations.append("Response was truncated to the configured maximum character limit.")

        if evidence.has_partial_evidence:
            status = AssistantResponseStatus.PARTIAL_DATA
        elif (
            evidence.conflicts
            or final_limitations
            or any(
                b in evidence.provenance_badges
                for b in (
                    "MODEL_PREDICTED",
                    "HISTORICAL_BACKTEST",
                    "RULE_BASED_INDEX",
                    "MODEL_BASED_SENSITIVITY_ESTIMATE",
                )
            )
        ):
            status = AssistantResponseStatus.ANSWERED_WITH_CAVEATS
        else:
            status = AssistantResponseStatus.ANSWERED

        return GeneratedAnswer(
            trace_id=trace.trace_id,
            status=status,
            intent=decision.intent,
            verbosity=verbosity,
            city_scope=evidence.city_scope,
            domain=evidence.domain,
            answer=safe_answer,
            epistemic_labels=evidence.epistemic_labels,
            provenance_badges=evidence.provenance_badges,
            units=evidence.units,
            time_periods=evidence.time_periods,
            citations=evidence.citations,
            conflicts=evidence.conflicts,
            limitations=final_limitations,
            missing_notes=[redact_sensitive_text(n) for n in evidence.missing_notes],
            suggested_followups=_suggest_followups(evidence),
            ui_routes=evidence.ui_routes,
            context_state=decision.updated_context,
            provider_meta=ProviderMeta(
                requested_provider=requested_id,
                executed_provider=output.provider_id,
                model_name=output.model_name,
                llm_used=output.llm_used,
                fallback_used=fallback_used,
                fallback_reason=fallback_reason,
                validator_passed=validation.passed if not fallback_used else False,
                validation_violations=violations,
            ),
            validation=validation,
            evidence_summary={
                "facts": len(evidence.facts),
                "citations": len(evidence.citations),
                "conflicts": len(evidence.conflicts),
                "tool_results": len(trace.tool_results),
                "doc_hits": len(evidence.doc_passages),
            },
        )
