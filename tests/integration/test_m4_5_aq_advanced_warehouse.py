"""Integration tests for Module 4.5 Advanced ML Air Quality Forecasting."""

from __future__ import annotations

import json
from pathlib import Path

from urbanpulse.air_quality.advanced_models import load_trusted_aq_model, run_m4_advanced_models


def test_m4_5_advanced_models_end_to_end() -> None:
    root = Path(__file__).resolve().parents[2]
    report = run_m4_advanced_models(root=root)

    assert report["dataset_id"] == "kolkata_air_quality_cams"
    assert report["data_type"] == "MODEL_PREDICTED"
    assert len(report["selections"]) == 24  # 6 pollutants x 4 horizons
    assert len(report["source_sha256"]) == 64

    out_dir = root / "artifacts" / "models" / "air_quality" / report["dataset_id"] / "m4_5_advanced"
    registry = json.loads((out_dir / "model_registry.json").read_text(encoding="utf-8"))
    assert registry["trained_model_count"] == 72  # 24 tasks x 3 models
    assert len(registry["bundle_sha256"]) == 64

    # Verify a saved selected model loads cleanly with SHA-256 verification
    first = report["selections"][0]
    m_path = out_dir / "models" / f"{first['pollutant']}_h{first['horizon_hours']}_{first['selected_model']}.joblib"
    est = load_trusted_aq_model(m_path)
    assert hasattr(est, "predict")
