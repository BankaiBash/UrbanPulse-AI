"""Unit tests for Module 3.2 leakage-safe traffic preprocessing."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from urbanpulse.common.provenance import DataType
from urbanpulse.traffic import TrafficPreprocessingConfig, preprocess_traffic_frame


def _make_shuffled_traffic_frame() -> pd.DataFrame:
    """Create a synthetic 2-sensor, 20-timestamp frame with intentional anomalies, gaps, and shuffling."""
    ts = pd.date_range("2012-03-01 08:00:00+00:00", periods=20, freq="5min")
    # Drop index 5 (08:25) to create an irregular 10-min sampling gap
    ts = ts.delete(5)
    rows = []
    for i, t in enumerate(ts):
        rows.append({"timestamp_utc": t, "sensor_id": "S1", "speed_mph": 60.0 - i * 0.5})
        rows.append({"timestamp_utc": t, "sensor_id": "S2", "speed_mph": 30.0 + i * 0.5})
    df = pd.DataFrame(rows)

    # Inject duplicate row for S1 at t=0
    df = pd.concat([df, df.iloc[[0]]], ignore_index=True)

    # Inject missing value at S1 index 2, invalid negative speed at S1 index 4, invalid >120 at S2 index 3
    s1_idx = df.index[df["sensor_id"] == "S1"].tolist()
    s2_idx = df.index[df["sensor_id"] == "S2"].tolist()
    df.loc[s1_idx[2], "speed_mph"] = np.nan
    df.loc[s1_idx[4], "speed_mph"] = -5.0
    df.loc[s2_idx[3], "speed_mph"] = 185.0
    # Inject 0.0 mph reading at S2 index 6 (valid congestion/stop unless treat_zero_as_missing=True)
    df.loc[s2_idx[6], "speed_mph"] = 0.0

    # Shuffle rows to verify chronological sorting & sensor grouping
    return df.sample(frac=1.0, random_state=42).reset_index(drop=True)


def test_chronological_splits_duplicates_invalid_and_sensor_grouping() -> None:
    df = _make_shuffled_traffic_frame()
    cfg = TrafficPreprocessingConfig(
        dataset_id="metr_la",
        missing_value_strategy="past_ffill",
        treat_zero_as_missing=False,
        lags=(1, 2),
        rolling_windows=(2,),
    )
    train_df, val_df, test_df, meta = preprocess_traffic_frame(df, cfg)

    assert meta["duplicate_rows_removed"] == 1
    assert meta["invalid_speed_rows_flagged"] == 2  # -5.0 and 185.0
    assert meta["missing_timestamp_intervals"] == 1
    assert meta["sensor_count"] == 2

    # Strict chronological non-overlap
    assert train_df["timestamp_utc"].max() < val_df["timestamp_utc"].min()
    assert val_df["timestamp_utc"].max() < test_df["timestamp_utc"].min()

    # Provenance & units preserved
    for part in (train_df, val_df, test_df):
        assert (part["unit"] == "mph").all()
        assert (part["data_type"] == DataType.BENCHMARK_CITY.value).all()
        assert (part["city_id"] == "los_angeles").all()

    # Sensor grouping: first timestamp of S2 must have NaN lag_1 (must NOT bleed from S1's last timestamp)
    s2_first = train_df[train_df["sensor_id"] == "S2"].iloc[0]
    assert pd.isna(s2_first["speed_lag_1"])
    assert pd.isna(s2_first["speed_roll_mean_2"])

    # Zero-speed preserved when treat_zero_as_missing=False
    s2_all = pd.concat([train_df, val_df, test_df], ignore_index=True)
    s2_zeros = s2_all[(s2_all["sensor_id"] == "S2") & (s2_all["is_zero_speed"])]
    assert len(s2_zeros) == 1
    assert float(s2_zeros.iloc[0]["speed_processed_mph"]) == 0.0


def test_leakage_prevention_train_only_fit_and_zero_future_influence() -> None:
    df = _make_shuffled_traffic_frame()
    cfg = TrafficPreprocessingConfig(
        dataset_id="metr_la",
        missing_value_strategy="train_sensor_median",
        treat_zero_as_missing=True,
        lags=(1,),
        rolling_windows=(2,),
    )
    train_a, val_a, test_a, meta_a = preprocess_traffic_frame(df, cfg)

    # Corrupt future test timestamps with extreme speeds (99.0 mph) — train stats & val stats MUST NOT change
    cutoff = pd.Timestamp(meta_a["val_end_utc"])
    df_perturbed = df.copy()
    ts_utc = pd.to_datetime(df_perturbed["timestamp_utc"], utc=True)
    df_perturbed.loc[ts_utc > cutoff, "speed_mph"] = 99.0

    train_b, val_b, _, meta_b = preprocess_traffic_frame(df_perturbed, cfg)

    assert meta_a["imputer_params"] == meta_b["imputer_params"]
    assert meta_a["outlier_fences_train_only"] == meta_b["outlier_fences_train_only"]
    assert meta_a["scaler_params_train_only"] == meta_b["scaler_params_train_only"]
    pd.testing.assert_frame_equal(train_a, train_b)
    pd.testing.assert_frame_equal(val_a, val_b)


def test_past_ffill_never_backfills_leading_missing_from_future() -> None:
    ts = pd.date_range("2012-03-01 08:00:00+00:00", periods=6, freq="5min")
    df = pd.DataFrame(
        {
            "timestamp_utc": ts,
            "sensor_id": ["S1"] * 6,
            # Leading NaN at t=0 must remain NaN under past_ffill (never filled from t=1!)
            "speed_mph": [np.nan, 50.0, 52.0, 54.0, 56.0, 58.0],
        }
    )
    cfg = TrafficPreprocessingConfig(
        missing_value_strategy="past_ffill",
        lags=(1,),
        rolling_windows=(2,),
    )
    train_df, _, _, _ = preprocess_traffic_frame(df, cfg)
    assert pd.isna(train_df.iloc[0]["speed_processed_mph"])


def test_invalid_config_rejects_non_positive_lags_or_bad_ratios() -> None:
    with pytest.raises(ValueError, match="strictly positive"):
        TrafficPreprocessingConfig(lags=(0, 1))
    with pytest.raises(ValueError, match="sum to 1.0"):
        TrafficPreprocessingConfig(train_ratio=0.5, val_ratio=0.2, test_ratio=0.2)
