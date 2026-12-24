"""Integration tests for Module 5.5 Independent Flood Evaluation."""

from __future__ import annotations

from pathlib import Path

from urbanpulse.flood.evaluation import run_m5_evaluation


def test_m5_5_evaluation_end_to_end() -> None:
    root = Path(__file__).resolve().parents[2]
    report = run_m5_evaluation(root=root)

    assert report["is_flood_probability"] is False
    assert report["approach"] == "RULE_BASED_INDEX"
    for lvl in ("wards", "h3_res7", "h3_res8"):
        ver = report["independent_score_verification"][lvl]
        assert ver["exact_match_within_1e4"] is True
        assert ver["all_scores_in_0_1"] is True
        assert ver["all_tiers_match"] is True

    assert len(report["top_5_wards_factor_decomposition"]) == 5
    assert len(report["lofo_ranking_stability_wards"]) == 4
    assert report["spatial_discontinuities_wards"]["neighbor_pairs"] > 0
