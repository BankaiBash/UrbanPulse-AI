"""Integration tests for Module 4.4 Baseline Air Quality Forecasting."""

from __future__ import annotations

import json
from pathlib import Path

from urbanpulse.air_quality.baselines import run_m4_baselines


def test_m4_4_baselines_end_to_end() -> None:
    root = Path(__file__).resolve().parents[2]
    report = run_m4_baselines(root=root)

    assert report["eval_split"] == "val"
    assert report["data_type"] == "MODEL_PREDICTED"
    assert report["supported_horizons_hours"] == [1, 3, 6, 12]
    assert report["unsupported_horizons_hours"] == [24]
    assert "UNTOUCHED" in report["test_partition_status"]
    assert len(report["results"]) == 6 * 4 * 3  # 6 pollutants x 4 horizons x 3 baselines
    assert len(report["source_sha256"]) == 64
    assert len(report["predictions_sha256"]) == 64

    out_dir = root / "artifacts" / "models" / "air_quality" / report["dataset_id"] / "m4_4_baselines"
    assert (out_dir / "baseline_val_predictions.parquet").exists()
    assert (out_dir / "baseline_evaluation_report.json").exists()
    meta = json.loads((out_dir / "experiment_metadata.json").read_text(encoding="utf-8"))
    assert meta["test_partition_status"] == report["test_partition_status"]
