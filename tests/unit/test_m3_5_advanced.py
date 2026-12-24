"""Unit tests for Module 3.5 advanced traffic forecasting models and safe artifact loading."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from urbanpulse.traffic import (
    ADVANCED_MODEL_FEATURES,
    AdvancedModelTrainingConfig,
    TrafficFeatureConfig,
    build_traffic_features_frame,
    load_trusted_traffic_model,
    train_and_evaluate_advanced_on_frames,
)


def _make_synthetic_features(start: str, n_steps: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    ts = pd.date_range(start, periods=n_steps, freq="5min")
    rows = []
    for i, t in enumerate(ts):
        for sid in ("S1", "S2"):
            speed = 52.0 + 6.0 * np.sin(2.0 * np.pi * i / 24.0) + rng.normal(0.0, 0.8)
            rows.append({"timestamp_utc": t, "sensor_id": sid, "speed_processed_mph": float(speed)})
    feat, _, _ = build_traffic_features_frame(
        pd.DataFrame(rows), TrafficFeatureConfig(horizons_minutes=(15,))
    )
    return feat


def test_advanced_training_inference_and_safe_loading(tmp_path: Path) -> None:
    train_df = _make_synthetic_features("2012-03-01 08:00:00+00:00", 80, seed=10)
    val_df = _make_synthetic_features("2012-03-02 08:00:00+00:00", 40, seed=20)

    cfg = AdvancedModelTrainingConfig(
        dataset_id="metr_la",
        horizons_minutes=(15,),
        random_seed=42,
        hgb_max_iter=20,
        rf_n_estimators=10,
        rf_max_depth=6,
        rf_min_samples_leaf=2,
        rf_max_samples=100,
        importance_sample_size=100,
    )
    art_dir = tmp_path / "artifacts" / "models" / "traffic" / "metr_la" / "m3_5_advanced"
    report = train_and_evaluate_advanced_on_frames(
        train_df, val_df, config=cfg, artifacts_dir=art_dir
    )

    assert report.eval_split == "val"
    assert report.test_set_reserved is True
    assert len(report.evaluations) == 2
    assert len(report.baseline_comparisons) == 1

    trusted_root = tmp_path / "artifacts" / "models" / "traffic"
    f_cols = [c for c in ADVANCED_MODEL_FEATURES if c in val_df.columns]
    x_sample = val_df[f_cols].iloc[:5].to_numpy(dtype=np.float32)

    for ev in report.evaluations:
        assert len(ev.top_feature_importances) > 0
        art_path = Path(ev.artifact_path)
        model = load_trusted_traffic_model(art_path, trusted_root=trusted_root)
        preds = model.predict(x_sample)
        assert preds.shape == (5,)
        assert np.all(np.isfinite(preds))

    # Security: reject untrusted path outside trusted_root
    outside = tmp_path / "evil.joblib"
    outside.write_bytes(b"not-a-model")
    with pytest.raises(ValueError, match="outside trusted directory"):
        load_trusted_traffic_model(outside, trusted_root=trusted_root)

    # Integrity: reject tampered artifact with mismatched SHA-256 sidecar
    tampered = Path(report.evaluations[0].artifact_path)
    tampered.write_bytes(b"corrupted-bytes")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        load_trusted_traffic_model(tampered, trusted_root=trusted_root)
