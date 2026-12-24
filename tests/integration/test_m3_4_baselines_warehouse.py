"""Integration tests verifying Module 3.4 real METR-LA baseline artifacts and report."""

from __future__ import annotations

import json

import pytest

from urbanpulse.common.config import get_paths


def test_real_metr_la_baseline_evaluation_report_and_artifacts() -> None:
    paths = get_paths()
    report_path = (
        paths.root / "artifacts" / "models" / "traffic" / "metr_la" / "m3_4_baselines" / "baseline_evaluation_report.json"
    )
    if not report_path.exists():
        pytest.skip("Module 3.4 METR-LA baseline training has not been executed yet.")

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["dataset_id"] == "metr_la"
    assert report["city_id"] == "los_angeles"
    assert report["data_type"] == "BENCHMARK_CITY"
    assert report["eval_split"] == "val"
    assert report["test_set_reserved"] is True
    assert len(report["evaluations"]) == 9

    for h in (15, 30, 60):
        h_evals = [e for e in report["evaluations"] if e["horizon_minutes"] == h]
        assert len(h_evals) == 3
        # Identical validation sample count across all 3 baselines at horizon h
        assert len({e["metrics"]["sample_count"] for e in h_evals}) == 1
