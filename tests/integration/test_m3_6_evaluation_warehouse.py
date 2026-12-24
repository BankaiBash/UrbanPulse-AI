"""Integration tests verifying Module 3.6 real METR-LA held-out test evaluation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from urbanpulse.common.config import get_paths


def test_real_metr_la_test_evaluation_summary_and_artifacts() -> None:
    paths = get_paths()
    summary_path = (
        paths.root / "artifacts" / "models" / "traffic" / "metr_la" / "m3_6_evaluation" / "test_evaluation_summary.json"
    )
    if not summary_path.exists():
        pytest.skip("Module 3.6 METR-LA test evaluation has not been executed yet.")

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["dataset_id"] == "metr_la"
    assert summary["city_id"] == "los_angeles"
    assert summary["data_type"] == "BENCHMARK_CITY"
    assert summary["eval_split"] == "test"
    assert len(summary["evaluations"]) == 15  # 5 models x 3 horizons
    assert Path(summary["per_sensor_parquet"]).exists()
    assert Path(summary["hourly_parquet"]).exists()
    assert Path(summary["actual_vs_predicted_parquet"]).exists()
