"""Integration tests for Module 6.5 Hotspot Evaluation & Explainability."""

from __future__ import annotations

import json
from pathlib import Path

from urbanpulse.accidents.evaluation import run_m6_evaluation


def test_m6_5_evaluation_end_to_end() -> None:
    root = Path(__file__).resolve().parents[2]
    report = run_m6_evaluation(root=root)

    assert report["modelling_case"] == "CASE_B_RELATIVE_ROAD_RISK"
    assert report["independent_warehouse_checks"]["observation_rows"] == 0
    assert report["independent_warehouse_checks"]["ward_rows"] == 141
    assert report["independent_warehouse_checks"]["h3_res8_rows"] == 1365
    assert report["independent_warehouse_checks"]["null_semantics_verified"] is True
    assert report["historical_hotspot_evaluation"]["status"] == "UNAVAILABLE"
    assert report["relative_road_risk_evaluation"]["status"] == "AVAILABLE"
    assert report["relative_road_risk_evaluation"]["spearman_rank_stability"]["equal_weights"] > 0.9
    assert report["supervised_model_evaluation"]["status"] == "NOT_APPLICABLE_NO_LABELS"

    report_path = root / "artifacts" / "reports" / "accidents" / "m6_5_evaluation_report.json"
    assert report_path.exists()
    loaded = json.loads(report_path.read_text(encoding="utf-8"))
    assert loaded["stage"] == "M6_5_Hotspot_Evaluation_and_Explainability"

    diag_path = root / report["diagnostic_figure"]
    assert diag_path.exists()
    assert "<svg" in diag_path.read_text(encoding="utf-8")
