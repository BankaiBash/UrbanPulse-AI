"""Unit tests for Module 3.6 held-out test evaluation and metric calculations."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from urbanpulse.traffic import (
    EvaluationConfig,
    TrafficFeatureConfig,
    build_traffic_features_frame,
    compute_detailed_test_metrics,
    compute_residual_stats,
    evaluate_models_on_test_frame,
)


def test_detailed_metrics_mape_near_zero_handling_and_residuals() -> None:
    # Include 0.0 and 2.0 (excluded when mape_epsilon_mph=5.0) alongside 50.0 and 60.0
    y_true = np.array([0.0, 2.0, 50.0, 60.0])
    y_pred = np.array([1.0, 4.0, 55.0, 54.0])
    m = compute_detailed_test_metrics(y_true, y_pred, mape_epsilon_mph=5.0)
    assert m.sample_count == 4
    assert m.mape_sample_count == 2
    assert m.mape_excluded_near_zero_count == 2
    # MAPE on [50, 60] vs [55, 54] = mean(10%, 10%) = 10.0%
    assert m.mape_pct == pytest.approx(10.0)

    res = compute_residual_stats(y_true, y_pred)
    # residuals = [-1, -2, -5, +6] -> mean = -0.5
    assert res.mean_bias == pytest.approx(-0.5)
    assert res.min_residual == pytest.approx(-5.0)
    assert res.max_residual == pytest.approx(6.0)


def test_test_evaluation_reports_underperformance_regimes_and_artifacts(tmp_path: Path) -> None:
    ts = pd.date_range("2012-06-15 08:00:00+00:00", periods=30, freq="5min")
    rows = []
    for i, t in enumerate(ts):
        # Sensor S1 free flow, S2 congested (<25 mph)
        rows.append({"timestamp_utc": t, "sensor_id": "S1", "speed_processed_mph": 60.0})
        rows.append({"timestamp_utc": t, "sensor_id": "S2", "speed_processed_mph": 18.0 + (i % 3)})
    test_df, _, _ = build_traffic_features_frame(
        pd.DataFrame(rows), TrafficFeatureConfig(horizons_minutes=(15,))
    )

    # Dummy model that always predicts 10.0 mph (worse than persistence!)
    class _BadDummyModel:
        def predict(self, x: np.ndarray) -> np.ndarray:
            return np.full(len(x), 10.0, dtype=np.float64)

    summary = evaluate_models_on_test_frame(
        test_df,
        models_by_horizon={15: {"linear_regression": _BadDummyModel()}},
        validation_selected_models={15: "linear_regression"},
        config=EvaluationConfig(dataset_id="metr_la", horizons_minutes=(15,)),
        artifacts_dir=tmp_path / "m3_6_eval",
    )

    assert summary.eval_split == "test"
    assert len(summary.underperformance_findings) >= 1
    assert summary.test_best_models_by_rmse["15m"] == "persistence"
    assert Path(summary.per_sensor_parquet).exists()
    assert Path(summary.hourly_parquet).exists()
    assert Path(summary.actual_vs_predicted_parquet).exists()
    assert Path(summary.report_path).exists()

    lr_eval = next(e for e in summary.evaluations if e.model_name == "linear_regression")
    assert lr_eval.underperforms_persistence_rmse is True
    regimes = {r.regime: r for r in lr_eval.regime_metrics}
    assert regimes["congested"].sample_count > 0
    assert regimes["free_flow"].sample_count > 0
