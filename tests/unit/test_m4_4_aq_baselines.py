"""Unit tests for Module 4.4 Baseline Air Quality Forecasting."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from urbanpulse.air_quality.baselines import (
    compute_aq_metrics,
    evaluate_aq_baselines,
    predict_baselines_for_split,
)
from urbanpulse.air_quality.features import build_aq_feature_splits


def _synthetic_diurnal_frame(n_hours: int = 120) -> pd.DataFrame:
    ts_utc = pd.date_range("2025-01-01T00:00:00Z", periods=n_hours, freq="1h")
    ts_local = ts_utc.tz_convert("Asia/Kolkata")
    hours = ts_local.hour.to_numpy(dtype="float64")
    # Pure 24h diurnal wave: exact 24h periodicity
    pm25 = 100.0 + 40.0 * np.sin(2.0 * np.pi * hours / 24.0)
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
            "pm10": pm25 * 1.1,
            "no2": np.where(hours == 14, 0.0, 25.0),
            "so2": [15.0] * n_hours,
            "co": [600.0] * n_hours,
            "o3": [50.0] * n_hours,
            "temperature_2m": [20.0] * n_hours,
            "relative_humidity_2m": [70.0] * n_hours,
            "surface_pressure": [1014.0] * n_hours,
            "cloud_cover": [10.0] * n_hours,
            "precipitation": [0.0] * n_hours,
            "wind_speed_10m": [5.0] * n_hours,
            "wind_direction_10m": [180.0] * n_hours,
        }
    )


def test_metrics_handle_zeros_and_constant_targets() -> None:
    y_true = np.array([0.0, 0.0, 10.0, 20.0])
    y_pred = np.array([0.0, 2.0, 10.0, 20.0])
    m = compute_aq_metrics(y_true, y_pred)
    assert m["n_samples"] == 4
    # First element (0,0) excluded from sMAPE denominator; 3 valid samples remain
    assert m["smape_valid_samples"] == 3
    assert m["mae"] == pytest.approx(0.5)

    # Constant y_true -> R^2 must be None (not -inf or NaN)
    m_const = compute_aq_metrics(np.array([5.0, 5.0, 5.0]), np.array([5.0, 6.0, 4.0]))
    assert m_const["r2"] is None


def test_baselines_prediction_correctness_and_reproducibility() -> None:
    df = _synthetic_diurnal_frame(n_hours=144)
    train_df, val_df, _, _ = build_aq_feature_splits(df, target_pollutant="pm25")

    pred1 = predict_baselines_for_split(train_df, val_df, horizon_hours=6)
    pred2 = predict_baselines_for_split(train_df, val_df, horizon_hours=6)
    pd.testing.assert_frame_equal(pred1, pred2)

    # Persistence equals target_at_t
    np.testing.assert_allclose(pred1["pred_persistence"].to_numpy(), val_df["target_at_t"].to_numpy())

    # On a pure 24h periodic wave, diurnal_seasonal_naive_24h achieves near-zero error
    valid_mask = np.isfinite(pred1["y_true"].to_numpy())
    m_seasonal = compute_aq_metrics(
        pred1["y_true"].to_numpy()[valid_mask],
        pred1["pred_diurnal_seasonal_naive_24h"].to_numpy()[valid_mask],
    )
    assert m_seasonal["mae"] < 1e-6


def test_evaluate_baselines_keeps_test_untouched_and_covers_all_pollutants() -> None:
    df = _synthetic_diurnal_frame(n_hours=120)
    preds, report = evaluate_aq_baselines(df, pollutants=("pm25", "no2"))
    assert report["eval_split"] == "val"
    assert "UNTOUCHED" in report["test_partition_status"]
    assert report["supported_horizons_hours"] == [1, 3, 6, 12]
    assert len(report["results"]) == 2 * 4 * 3  # 2 pollutants x 4 horizons x 3 baselines
    assert not preds.empty
