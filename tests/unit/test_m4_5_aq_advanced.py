"""Unit tests for Module 4.5 Advanced ML Air Quality Forecasting."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from urbanpulse.air_quality.advanced_models import (
    load_trusted_aq_model,
    save_trusted_aq_model,
    train_and_evaluate_aq_models,
)


def _synthetic_aq_weather_frame(n_hours: int = 168) -> pd.DataFrame:
    ts_utc = pd.date_range("2025-01-01T00:00:00Z", periods=n_hours, freq="1h")
    ts_local = ts_utc.tz_convert("Asia/Kolkata")
    hours = ts_local.hour.to_numpy(dtype="float64")
    rng = np.random.default_rng(42)
    wind = 5.0 + 3.0 * np.sin(2.0 * np.pi * hours / 24.0)
    pm25 = 140.0 - 8.0 * wind + 25.0 * np.cos(2.0 * np.pi * hours / 24.0) + rng.normal(0.0, 2.0, n_hours)
    return pd.DataFrame(
        {
            "timestamp_utc": ts_utc,
            "timestamp_local": ts_local,
            "station_id": ["stn_1"] * n_hours,
            "station_name": ["Station 1"] * n_hours,
            "spatial_scale": ["POINT_STATION"] * n_hours,
            "latitude": [22.57] * n_hours,
            "longitude": [88.36] * n_hours,
            "city_id": ["kolkata"] * n_hours,
            "dataset_id": ["test_aq"] * n_hours,
            "data_type": ["REAL_OBSERVED"] * n_hours,
            "pm25": pm25,
            "pm10": pm25 * 1.05,
            "temperature_2m": 18.0 + 4.0 * np.sin(2.0 * np.pi * hours / 24.0),
            "relative_humidity_2m": 75.0 - 10.0 * np.sin(2.0 * np.pi * hours / 24.0),
            "surface_pressure": [1014.0] * n_hours,
            "cloud_cover": [15.0] * n_hours,
            "precipitation": [0.0] * n_hours,
            "wind_speed_10m": wind,
            "wind_direction_10m": [350.0] * n_hours,
        }
    )


def test_trusted_model_save_load_and_tamper_detection(tmp_path: Path) -> None:
    model_path = tmp_path / "dummy.joblib"
    digest = save_trusted_aq_model({"weights": [1, 2, 3]}, model_path)
    assert len(digest) == 64
    loaded = load_trusted_aq_model(model_path)
    assert loaded == {"weights": [1, 2, 3]}

    # Tamper with artifact -> must raise ValueError
    model_path.write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        load_trusted_aq_model(model_path)


def test_train_evaluate_select_explain_and_conformal_intervals(tmp_path: Path) -> None:
    df = _synthetic_aq_weather_frame(n_hours=168)
    preds_df, report = train_and_evaluate_aq_models(
        df,
        pollutants=("pm25",),
        models_dir=tmp_path,
    )

    assert len(report["selections"]) == 4  # horizons 1, 3, 6, 12
    assert len(report["validation_results"]) == 4 * 3
    assert len(report["test_results"]) == 4 * 6  # 3 ML + 3 baselines
    assert not preds_df.empty

    for sel in report["selections"]:
        assert sel["selected_model"] in {"ridge", "random_forest", "hist_gradient_boosting"}
        assert len(sel["top_features"]) == 10
        assert sel["conformal_80_half_width"] is not None
        assert 0.0 <= float(sel["test_conformal_80_coverage_pct"]) <= 100.0
        # Verify saved model artifact + sidecar can be loaded
        m_path = tmp_path / f"pm25_h{sel['horizon_hours']}_{sel['selected_model']}.joblib"
        loaded_est = load_trusted_aq_model(m_path)
        assert hasattr(loaded_est, "predict")
