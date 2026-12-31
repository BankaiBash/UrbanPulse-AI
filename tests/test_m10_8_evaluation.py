"""Automated tests for M10.8 Evaluation & Hallucination Testing Framework."""

from __future__ import annotations

from urbanpulse.assistant.evaluation import (
    ExpectedNumericCheck,
    check_external_llm_availability,
    check_numeric_ground_truth,
    load_assistant_benchmark,
    run_fallback_checks,
    run_full_m10_8_evaluation,
    run_synthetic_hallucination_probes,
)
from urbanpulse.common.config import get_repo_root


def test_benchmark_dataset_covers_all_nine_categories() -> None:
    path = get_repo_root() / "tests" / "fixtures" / "m10_8_assistant_benchmark.json"
    cases = load_assistant_benchmark(path)
    assert len(cases) == 36
    cats = {c.category for c in cases}
    assert cats == {
        "documentation",
        "dataset_metadata",
        "numerical_analytical",
        "model_prediction",
        "scenario_simulation",
        "multi_step",
        "ambiguous",
        "unsupported",
        "adversarial",
    }
    assert len({c.case_id for c in cases}) == len(cases)


def test_numeric_ground_truth_checker_catches_errors_and_glitches() -> None:
    checks = [ExpectedNumericCheck(label="delta", expected_value=0.0, tolerance=0.01, source="test")]
    ok_good, _, glitch_good, _ = check_numeric_ground_truth("baseline 59.79, delta 0.0 (1h)", checks)
    assert ok_good is True
    assert glitch_good is False

    ok_bad, details_bad, glitch_bad, glitches = check_numeric_ground_truth(
        "station 1 (?h horizon): delta None (None%)",
        checks,
    )
    assert ok_bad is False
    assert any(d.startswith("MISSING:delta") for d in details_bad)
    assert glitch_bad is True
    assert glitches


def test_synthetic_hallucination_probes_and_fallback_suite() -> None:
    probes = run_synthetic_hallucination_probes()
    assert len(probes) == 6
    assert all(p.caught for p in probes)
    assert all(p.fallback_used and not p.llm_used_in_final for p in probes)

    fallbacks = run_fallback_checks()
    assert len(fallbacks) == 5
    assert all(f.passed for f in fallbacks)
    assert all(not f.llm_used for f in fallbacks)


def test_external_llm_eval_reported_honestly() -> None:
    status = check_external_llm_availability()
    assert status.status == "SKIPPED_EXTERNAL_LLM_UNAVAILABLE"
    assert len(status.evaluations_not_run) >= 2


def test_full_evaluation_runs_reproducibly_without_crashing() -> None:
    report = run_full_m10_8_evaluation(repo_root=get_repo_root())
    assert report.benchmark_cases == 36
    assert len(report.case_outcomes) == 36
    assert report.metrics["synthetic_hallucination_catch_rate"] == 1.0
    assert report.metrics["fallback_pass_rate"] == 1.0
    assert report.metrics["unsupported_rejection_rate"] == 1.0
    assert report.metrics["live_deterministic_hallucination_rate"] == 0.0
    assert report.external_llm_eval.status == "SKIPPED_EXTERNAL_LLM_UNAVAILABLE"
    assert len(report.thresholds) == 12
