"""Unit tests for Module 4.3 Air Quality EDA and Leakage-Safe Feature Engineering."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from urbanpulse.air_quality.exploratory import (
    compute_pollutant_correlations,
    compute_pollutant_descriptive_stats,
    compute_temporal_patterns,
)
from urbanpulse.air_quality.features import (
    build_aq_feature_splits,
    compute_causal_aq_features,
    determine_supported_horizons,
)


def _synthetic_aligned_frame(n_hours: int = 120) -> pd.DataFrame:
    ts_utc = pd.date_range("2025-01-01T00:00:00Z", periods=n_hours, freq="1h")
    ts_local = ts_utc.tz_convert("Asia/Kolkata")
    rows: list[dict[str, object]] = []
    for stn_idx, stn_id in enumerate(["stn_1", "stn_2"]):
        base = 100.0 * (stn_idx + 1)
        for i, (u, loc) in enumerate(zip(ts_utc, ts_local, strict=True)):
            rows.append(
                {
                    "timestamp_utc": u,
                    "timestamp_local": loc,
                    "station_id": stn_id,
                    "station_name": f"Station {stn_id}",
                    "spatial_scale": "POINT_STATION",
                    "latitude": 22.57 + 0.01 * stn_idx,
                    "longitude": 88.36 + 0.01 * stn_idx,
                    "city_id": "kolkata",
                    "dataset_id": "test_aq",
                    "data_type": "REAL_OBSERVED",
                    "pm25": base + float(i),
                    "pm10": base + float(i) * 1.1,
                    "no2": 20.0 + (i % 24),
                    "so2": 10.0,
                    "co": 500.0,
                    "o3": 40.0 + (i % 12),
                    "temperature_2m": 20.0 + (i % 24) * 0.2 if i < n_hours - 5 else np.nan,
                    "relative_humidity_2m": 70.0 if i < n_hours - 5 else np.nan,
                    "surface_pressure": 1014.0 if i < n_hours - 5 else np.nan,
                    "cloud_cover": 10.0 if i < n_hours - 5 else np.nan,
                    "precipitation": 0.0 if i < n_hours - 5 else np.nan,
                    "wind_speed_10m": 5.0 if i < n_hours - 5 else np.nan,
                    "wind_direction_10m": 180.0 if i < n_hours - 5 else np.nan,
                }
            )
    return pd.DataFrame(rows)


def test_supported_horizons_policy() -> None:
    sup31, unsup31, _ = determine_supported_horizons(31.0)
    assert sup31 == (1, 3, 6, 12)
    assert unsup31 == (24,)

    sup90, unsup90, _ = determine_supported_horizons(90.0)
    assert sup90 == (1, 3, 6, 12, 24)
    assert unsup90 == ()


def test_no_future_leakage_and_no_cross_station_contamination() -> None:
    df = _synthetic_aligned_frame(n_hours=120)
    # Corrupt future values of stn_1 in the second half; early features must be identical
    df_perturbed = df.copy()
    mask_future = (df_perturbed["station_id"] == "stn_1") & (
        df_perturbed["timestamp_utc"] >= df_perturbed["timestamp_utc"].min() + pd.Timedelta(hours=50)
    )
    df_perturbed.loc[mask_future, "pm25"] = 99999.0

    feat_orig, feat_cols = compute_causal_aq_features(df, target_pollutant="pm25")
    feat_pert, _ = compute_causal_aq_features(df_perturbed, target_pollutant="pm25")

    early_mask = (feat_orig["station_id"] == "stn_1") & (
        feat_orig["timestamp_utc"] < df["timestamp_utc"].min() + pd.Timedelta(hours=50)
    )
    pd.testing.assert_frame_equal(
        feat_orig.loc[early_mask, feat_cols].reset_index(drop=True),
        feat_pert.loc[early_mask, feat_cols].reset_index(drop=True),
    )

    # Cross-station isolation: stn_2 first timestamp lag_1h must be NaN (never stn_1's last value)
    stn2_first = feat_orig.loc[feat_orig["station_id"] == "stn_2"].iloc[0]
    assert pd.isna(stn2_first["lag_1h"])
    assert stn2_first["roll_mean_3h"] == pytest.approx(200.0)


def test_chronological_splits_isolated_targets_and_train_only_scaling() -> None:
    df = _synthetic_aligned_frame(n_hours=120)
    train_df, val_df, test_df, meta = build_aq_feature_splits(df, target_pollutant="pm25")

    assert meta["supported_horizons_hours"] == [1, 3, 6, 12]
    assert meta["unsupported_horizons_hours"] == [24]
    assert train_df["timestamp_utc"].max() < val_df["timestamp_utc"].min()
    assert val_df["timestamp_utc"].max() < test_df["timestamp_utc"].min()

    # Tail rows of train & val must have NaN target_1h (no cross-split target leakage)
    for split_df in (train_df, val_df, test_df):
        for _, grp in split_df.groupby("station_id"):
            assert pd.isna(grp.iloc[-1]["target_1h"])
            assert pd.isna(grp.iloc[-1]["target_12h"])

    # Train-only scaling: mean of scaled train feature ~ 0.0, while test is strictly > 0
    # because pm25 increases linearly with time
    assert abs(float(train_df["target_at_t_scaled"].mean())) < 1e-9
    assert float(test_df["target_at_t_scaled"].mean()) > 1.0


def test_eda_suppresses_seasonal_claims_on_short_window() -> None:
    df = _synthetic_aligned_frame(n_hours=72)
    stats = compute_pollutant_descriptive_stats(df, pollutants=("pm25", "pm10"))
    assert stats["pm25"]["count_valid"] == 144
    temporal = compute_temporal_patterns(df, pollutants=("pm25",))
    assert temporal["seasonal_comparison_supported"] is False
    corr = compute_pollutant_correlations(df, pollutants=("pm25", "pm10"))
    assert corr["pearson"]["pm25"]["pm10"] == pytest.approx(1.0, abs=1e-3)
