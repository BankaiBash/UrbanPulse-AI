"""Unit tests for Module 3.3 leakage-safe traffic forecasting features."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from urbanpulse.traffic import TrafficFeatureConfig, build_traffic_features_frame


def _make_two_sensor_frame(n_steps: int = 30) -> pd.DataFrame:
    ts = pd.date_range("2012-03-01 08:00:00+00:00", periods=n_steps, freq="5min")
    rows = []
    for i, t in enumerate(ts):
        rows.append({"timestamp_utc": t, "sensor_id": "S1", "speed_processed_mph": 60.0 - i})
        rows.append({"timestamp_utc": t, "sensor_id": "S2", "speed_processed_mph": 20.0 + i * 0.5})
    return pd.DataFrame(rows)


def test_no_future_leakage_and_exact_rolling_lag_math() -> None:
    df = _make_two_sensor_frame(30)
    cfg = TrafficFeatureConfig(
        horizons_minutes=(15, 30, 60),
        lags=(1, 2, 3),
        rolling_windows=(3,),
        diff_lags=(1, 3),
    )
    feat_a, f_cols, t_cols = build_traffic_features_frame(df, cfg)

    # Perturb future observations after step 15 -> features at step <= 15 MUST remain identical
    ts_cutoff = pd.Timestamp("2012-03-01 09:15:00+00:00")
    df_pert = df.copy()
    df_pert.loc[df_pert["timestamp_utc"] > ts_cutoff, "speed_processed_mph"] = 1.0
    feat_b, _, _ = build_traffic_features_frame(df_pert, cfg)

    sub_a = feat_a.loc[feat_a["timestamp_utc"] <= ts_cutoff, f_cols].reset_index(drop=True)
    sub_b = feat_b.loc[feat_b["timestamp_utc"] <= ts_cutoff, f_cols].reset_index(drop=True)
    pd.testing.assert_frame_equal(sub_a, sub_b)

    # Verify exact rolling math & diff math on S1 at index 4 (speeds: 60, 59, 58, 57, 56)
    s1 = feat_a[feat_a["sensor_id"] == "S1"].reset_index(drop=True)
    row4 = s1.iloc[4]
    assert row4["speed_at_t_mph"] == pytest.approx(56.0)
    assert row4["speed_lag_1"] == pytest.approx(57.0)
    assert row4["speed_lag_3"] == pytest.approx(59.0)
    assert row4["speed_diff_1"] == pytest.approx(-1.0)
    assert row4["speed_diff_3"] == pytest.approx(-3.0)
    # Rolling window 3 over [58, 57, 56]
    assert row4["speed_roll_mean_3"] == pytest.approx(57.0)
    assert row4["speed_roll_min_3"] == pytest.approx(56.0)
    assert row4["speed_roll_max_3"] == pytest.approx(58.0)
    assert row4["speed_roll_std_3"] == pytest.approx(float(np.std([58.0, 57.0, 56.0], ddof=0)), abs=1e-4)

    # Verify cyclical encodings lie on unit circle
    assert (s1["hour_sin"] ** 2 + s1["hour_cos"] ** 2).max() == pytest.approx(1.0, abs=1e-5)
    assert (s1["dow_sin"] ** 2 + s1["dow_cos"] ** 2).max() == pytest.approx(1.0, abs=1e-5)


def test_no_cross_sensor_contamination_and_exact_horizon_targets() -> None:
    df = _make_two_sensor_frame(30)
    cfg = TrafficFeatureConfig(
        horizons_minutes=(15, 30, 60),
        lags=(1, 3),
        rolling_windows=(3,),
        diff_lags=(1,),
    )
    feat, _, _ = build_traffic_features_frame(df, cfg)

    s2 = feat[feat["sensor_id"] == "S2"].reset_index(drop=True)
    # First row of S2 must not inherit S1's history
    assert pd.isna(s2.loc[0, "speed_lag_1"])
    assert pd.isna(s2.loc[0, "speed_diff_1"])
    assert s2.loc[0, "speed_roll_mean_3"] == pytest.approx(float(s2.loc[0, "speed_at_t_mph"]))

    # Target alignment: at t=0 (speed=20.0), 15m=step+3 (21.5), 30m=step+6 (23.0), 60m=step+12 (26.0)
    assert s2.loc[0, "target_speed_15m"] == pytest.approx(21.5)
    assert s2.loc[0, "target_speed_30m"] == pytest.approx(23.0)
    assert s2.loc[0, "target_speed_60m"] == pytest.approx(26.0)

    # Tail rows where horizon extends past split end MUST be NaN (zero cross-split leakage)
    assert s2["target_speed_15m"].iloc[-3:].isna().all()
    assert s2["target_speed_30m"].iloc[-6:].isna().all()
    assert s2["target_speed_60m"].iloc[-12:].isna().all()


def test_invalid_horizon_rejected() -> None:
    with pytest.raises(ValueError, match="positive multiple"):
        TrafficFeatureConfig(horizons_minutes=(17,))
