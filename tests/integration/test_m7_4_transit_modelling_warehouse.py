"""Integration tests verifying persisted M7.4 evaluation artifacts & models."""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import pytest


def test_m7_4_persisted_artifacts_and_identical_eval_counts() -> None:
    root = Path(__file__).resolve().parents[2]
    report_path = root / "artifacts" / "reports" / "transit" / "m7_4_evaluation_report.json"
    registry_path = root / "artifacts" / "models" / "transit" / "model_registry.json"
    if not report_path.exists() or not registry_path.exists():
        pytest.skip("M7.4 evaluation artifacts not generated in this environment.")

    report = json.loads(report_path.read_text(encoding="utf-8"))
    registry = json.loads(registry_path.read_text(encoding="utf-8"))

    assert report["horizons_hours"] == [1, 3, 6, 12, 24]
    assert len(report["selected_models"]) == 5
    assert len(registry["models"]) == 15  # 3 ML models x 5 horizons

    for h in (1, 3, 6, 12, 24):
        val_rows = [r for r in report["validation_results"] if r["horizon_hours"] == h]
        test_rows = [r for r in report["test_results"] if r["horizon_hours"] == h]
        assert len(val_rows) == 6
        assert len(test_rows) == 6
        # Identical eligible evaluation rows per horizon
        assert len({r["n_samples"] for r in val_rows}) == 1
        assert len({r["n_samples"] for r in test_rows}) == 1

        # At h=24, seasonal_naive_24h == persistence_t
        if h == 24:
            p24 = [r for r in val_rows if r["model"] == "persistence_t"][0]
            s24 = [r for r in val_rows if r["model"] == "seasonal_naive_24h"][0]
            assert p24["mae"] == s24["mae"]
            assert p24["rmse"] == s24["rmse"]

    # Verify at least one persisted joblib bundle loads cleanly
    first_model = root / "artifacts" / "models" / "transit" / registry["models"][0]["artifact_path"]
    bundle = joblib.load(first_model)
    assert "estimator" in bundle
    assert "encoders" in bundle
    assert len(bundle["feature_names"]) == report["feature_count"]
