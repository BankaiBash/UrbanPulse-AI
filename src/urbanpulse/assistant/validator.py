"""M10.7 — Deterministic post-generation EvidenceValidator (anti-hallucination guard)."""

from __future__ import annotations

import math
import re
from typing import Any

from urbanpulse.assistant.generation_schemas import EvidenceBundle, ValidationReport

_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])(-?\d{1,3}(?:,\d{3})*(?:\.\d+)?|-?\d+(?:\.\d+)?)(?![A-Za-z0-9_])")
_STRIP_SAFE_TOKENS_RE = re.compile(
    r"(?:\[\d+\]"
    r"|\b[mM](?:10|[0-9])(?:\.\d+)?\b"
    r"|\b(?:pm|PM)\s*2\.?_?5\b"
    r"|\b(?:pm|PM)\s*10\b"
    r"|\b(?:no2|NO2|so2|SO2|co2|CO2|o3|O3|h3|H3)\b"
    r"|\bEPSG:\d+\b"
    r"|\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|\+\d{2}:\d{2})?)?\b"
    r"|\b\d+m\b|\b\d+h\b|\b\d+km\b"
    r"|\b(?:case_b|case_a)\b"
    r"|\bv\d+(?:\.\d+)*\b"
    r"|\b\d{1,2}\.\s)"
)

_FORBIDDEN_CLAIM_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("flood_probability_claim", re.compile(r"\b(?:flood probability|probability of flooding|chance of flooding)\b", re.IGNORECASE)),
    ("accident_hotspot_claim", re.compile(r"\b(?:observed accident hotspots?|confirmed crash counts?|actual fatalities)\b", re.IGNORECASE)),
    ("causal_claim", re.compile(r"\b(?:causes a permanent|proves that .+ causes|causally reduces|causally increases)\b", re.IGNORECASE)),
    ("live_realtime_claim", re.compile(r"\b(?:live right now|real-time feed active|currently occurring)\b", re.IGNORECASE)),
)

_NEGATION_MARKERS = (
    "not ",
    "not a ",
    "never ",
    "no ",
    "non-",
    "false",
    "cannot ",
    "unavailable",
    "blocked",
    "zero ",
    "is_flood_probability=false",
    "doesn't ",
    "does not ",
)


def _collect_numbers(obj: Any, out: set[float]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        val = float(obj)
        if math.isfinite(val):
            out.add(val)
            out.add(abs(val))
        return
    if isinstance(obj, str):
        # Extract numeric literals including formatted numbers with commas and date parts
        for match in _NUMBER_RE.finditer(obj):
            raw = match.group(1).replace(",", "")
            try:
                val = float(raw)
                if math.isfinite(val):
                    out.add(val)
                    out.add(abs(val))
            except ValueError:
                continue
        return
    if isinstance(obj, dict):
        for v in obj.values():
            _collect_numbers(v, out)
        return
    if isinstance(obj, (list, tuple, set)):
        for item in obj:
            _collect_numbers(item, out)


def extract_authorized_numbers(evidence: EvidenceBundle) -> set[float]:
    """Collect every numeric value genuinely present in the verified EvidenceBundle."""
    nums: set[float] = set()
    _collect_numbers(evidence.facts, nums)
    _collect_numbers(evidence.doc_passages, nums)
    _collect_numbers(evidence.tool_summaries, nums)
    _collect_numbers(evidence.time_periods, nums)
    _collect_numbers(evidence.limitations, nums)
    _collect_numbers(evidence.units, nums)
    _collect_numbers(evidence.conflicts, nums)
    _collect_numbers(evidence.missing_notes, nums)
    return nums


def _is_negated(text: str, start_idx: int) -> bool:
    prefix = text[max(0, start_idx - 48) : start_idx].lower()
    return any(marker in prefix for marker in _NEGATION_MARKERS)


def _is_number_authorized(candidate: float, authorized: set[float]) -> bool:
    for ref in authorized:
        tol = max(0.01, 0.005 * abs(ref))
        if abs(candidate - ref) <= tol:
            return True
    return False


def validate_answer(
    answer_text: str,
    evidence: EvidenceBundle,
    *,
    llm_used: bool,
) -> ValidationReport:
    """Validate numeric grounding, forbidden epistemic claims, city scope, and attribution."""
    ungrounded: list[str] = []
    forbidden: list[str] = []
    missing_attr: list[str] = []

    if not answer_text or not answer_text.strip():
        return ValidationReport(passed=False, missing_attributions=["empty_answer_text"])

    # 1. Numeric grounding check (strict on LLM output; sanity check on deterministic)
    if llm_used:
        authorized = extract_authorized_numbers(evidence)
        scrubbed = _STRIP_SAFE_TOKENS_RE.sub(" ", answer_text)
        for match in _NUMBER_RE.finditer(scrubbed):
            raw = match.group(1)
            try:
                val = float(raw.replace(",", ""))
            except ValueError:
                continue
            if not _is_number_authorized(val, authorized):
                if raw not in ungrounded:
                    ungrounded.append(raw)

    # 2. Forbidden epistemic claims (ignoring honest negations/disclaimers)
    for rule_name, pattern in _FORBIDDEN_CLAIM_PATTERNS:
        for match in pattern.finditer(answer_text):
            if not _is_negated(answer_text, match.start()):
                if rule_name not in forbidden:
                    forbidden.append(rule_name)

    # 3. Cross-city misattribution check when scope is strictly NYC or LA
    lowered = answer_text.lower()
    if evidence.city_scope == ["nyc"] and "kolkata" in lowered:
        # Allowed ONLY when explicitly clarifying "not Kolkata"
        for m in re.finditer(r"\bkolkata\b", lowered):
            if not _is_negated(lowered, m.start()):
                forbidden.append("cross_city_attribution_kolkata_for_nyc")
                break
    elif evidence.city_scope == ["la"] and "kolkata" in lowered:
        for m in re.finditer(r"\bkolkata\b", lowered):
            if not _is_negated(lowered, m.start()):
                forbidden.append("cross_city_attribution_kolkata_for_la")
                break

    # 4. Attribution completeness check when evidence exists
    if evidence.has_any_evidence:
        if not evidence.citations:
            missing_attr.append("citations")
        if not evidence.provenance_badges:
            missing_attr.append("provenance_badges")

    passed = not (ungrounded or forbidden or missing_attr)
    return ValidationReport(
        passed=passed,
        ungrounded_numbers=ungrounded,
        forbidden_claims=forbidden,
        missing_attributions=missing_attr,
    )
