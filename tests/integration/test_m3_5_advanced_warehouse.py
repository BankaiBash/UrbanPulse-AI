"""Integration tests verifying Module 3.5 METR-LA advanced models and baseline comparison."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from urbanpulse.common.config import get_paths
from urbanpulse.traffic import load_trusted_traffic_model


def test_real_metr_la_advanced_report_and_trusted_artifacts() -> None:
    paths = get_paths()
    report_path = (
        paths.root / "artifacts" / "models" / "traffic" / "metr_la" / "m3_5_advanced" / "advanced_evaluation_report.json"
    )
    if not report_path.exists():
        pytest.skip("Module 3.5 METR-LA advanced training has not been executed yet.")

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["dataset_id"] == "metr_la"
    assert report["city_id"] == "los_angeles"
    assert report["data_type"] == "BENCHMARK_CITY"
    assert report["eval_split"] == "val"
    assert report["test_set_reserved"] is True
    assert len(report["evaluations"]) == 6
    assert len(report["baseline_comparisons"]) == 3

    # Verify first artifact loads cleanly via checksum-verified loader
    first_art = Path(report["evaluations"][0]["artifact_path"])
    model = load_trusted_traffic_model(first_art)
    assert hasattr(model, "predict")
