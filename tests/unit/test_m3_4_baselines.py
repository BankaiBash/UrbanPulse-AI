"""Unit tests for Module 3.4 traffic baseline forecasting models."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from urbanpulse.traffic import (
    BaselineTrainingConfig,
    TrafficFeatureConfig,
    build_traffic_features_frame,
    compute_regression_metrics,
    evaluate_baselines_on_frames,
)


def _make_synthetic_split(start: str, n_steps: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    ts = pd.date_range(start, periods=n_steps, freq="5min")
    rows = []
    for i, t in enumerate(ts):
        for sid in ("S1", "S2", "S3"):
            base = 55.0 + 5.0 * np.sin(2.0 * np.pi * i / 24.0) + rng.normal(0.0, 0.5)
            rows.append({"timestamp_utc": t, "sensor_id": sid, "speed_processed_mph": float(base)})
    raw = pd.DataFrame(rows)
    feat, _, _ = build_traffic_features_frame(
        raw, TrafficFeatureConfig(horizons_minutes=(15, 30, 60))
    )
    return feat


def test_compute_regression_metrics_exact_values() -> None:
    y_true = np.array([50.0, 60.0, 40.0, 50.0])
    y_pred = np.array([52.0, 58.0, 42.0, 48.0])
    m = compute_regression_metrics(y_true, y_pred)
    assert m.mae == pytest.approx(2.0)
    assert m.rmse == pytest.approx(2.0)
    assert m.sample_count == 4
    assert m.r2 > 0.8


def test_baseline_training_reproducibility_subset_and_identical_samples(tmp_path: Path) -> None:
    train_df = _make_synthetic_split("2012-03-01 08:00:00+00:00", 80, seed=1)
    val_df = _make_synthetic_split("2012-03-02 08:00:00+00:00", 40, seed=2)

    cfg_sub = BaselineTrainingConfig(
        dataset_id="metr_la",
        horizons_minutes=(15, 30, 60),
        max_sensors=2,
        random_seed=42,
    )
    rep1 = evaluate_baselines_on_frames(
        train_df, val_df, config=cfg_sub, artifacts_dir=tmp_path / "run1"
    )
    rep2 = evaluate_baselines_on_frames(
        train_df, val_df, config=cfg_sub, artifacts_dir=tmp_path / "run2"
    )

    assert rep1.experiment_scope == "SENSOR_SUBSET"
    assert rep1.sensor_count == 2
    assert rep1.test_set_reserved is True
    assert rep1.eval_split == "val"
    assert len(rep1.evaluations) == 9  # 3 models x 3 horizons

    # Identical evaluation sample counts across all 3 models for each horizon
    for h in (15, 30, 60):
        h_evals = [e for e in rep1.evaluations if e.horizon_minutes == h]
        assert len({e.metrics.sample_count for e in h_evals}) == 1

    # Deterministic reproducibility across runs with same seed
    for e1, e2 in zip(rep1.evaluations, rep2.evaluations, strict=True):
        assert e1.metrics == e2.metrics
        assert Path(e1.artifact_path).exists()
