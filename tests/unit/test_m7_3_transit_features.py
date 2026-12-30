"""Unit tests for Module 7.3 Transit Feature Engineering & Leakage Prevention."""

from __future__ import annotations

import numpy as np
import pandas as pd

from urbanpulse.transit.features import (
    build_gap_aware_transit_features,
    evaluate_validation_baselines,
    split_chronological_70_15_15,
)


def test_gap_aware_lags_and_dst_nan_preservation() -> None:
    # Build 2 stations; omit 2026-11-01 05:00:00Z DST gap
    ts = pd.date_range("2026-10-31T20:00:00Z", "2026-11-01T12:00:00Z", freq="1h")
    ts = ts[ts != pd.Timestamp("2026-11-01T05:00:00Z")]
    rows = []
    for sid, base in (("S1", 100.0), ("S2", 1000.0)):
        for i, t in enumerate(ts):
            rows.append(
                {
                    "timestamp_utc": t,
                    "timestamp_local": t.tz_convert("America/New_York"),
                    "station_complex_id": sid,
                    "ridership": base + float(i),
                    "transfers": 5.0,
                }
            )
    df = pd.DataFrame(rows)
    feat = build_gap_aware_transit_features(df)

    # At 2026-11-01T06:00Z, lag_1h (05:00Z) must be NaN — never filled or shifted from 04:00Z!
    s1_06 = feat[(feat["station_complex_id"] == "S1") & (feat["timestamp_utc"] == pd.Timestamp("2026-11-01T06:00:00Z"))].iloc[0]
    assert pd.isna(s1_06["ridership_lag_1h"])
    assert pd.notna(s1_06["ridership_lag_2h"])

    # At 2026-11-01T04:00Z, target_1h (05:00Z) must be NaN!
    s1_04 = feat[(feat["station_complex_id"] == "S1") & (feat["timestamp_utc"] == pd.Timestamp("2026-11-01T04:00:00Z"))].iloc[0]
    assert pd.isna(s1_04["target_1h"])

    # Cross-station isolation: S1 lag_1h must be < 200, S2 lag_1h >= 1000
    s1_valid = feat[(feat["station_complex_id"] == "S1") & (feat["ridership_lag_1h"].notna())]
    s2_valid = feat[(feat["station_complex_id"] == "S2") & (feat["ridership_lag_1h"].notna())]
    assert (s1_valid["ridership_lag_1h"] < 200.0).all()
    assert (s2_valid["ridership_lag_1h"] >= 1000.0).all()


def test_chronological_splits_and_baselines() -> None:
    ts = pd.date_range("2026-01-01T00:00:00Z", periods=200, freq="1h")
    df = pd.DataFrame(
        {
            "timestamp_utc": ts,
            "timestamp_local": ts.tz_convert("America/New_York"),
            "station_complex_id": ["S1"] * 200,
            "ridership": np.arange(200, dtype=float),
            "transfers": np.ones(200, dtype=float),
        }
    )
    feat = build_gap_aware_transit_features(df)
    tr, va, te, meta = split_chronological_70_15_15(feat)
    assert tr["timestamp_utc"].max() < va["timestamp_utc"].min()
    assert va["timestamp_utc"].max() < te["timestamp_utc"].min()
    assert meta["train_rows"] == 140
    assert meta["val_rows"] == 30
    assert meta["test_rows"] == 30
    # Cross-split target leakage prevented at last row of train
    assert pd.isna(tr.sort_values("timestamp_utc").iloc[-1]["target_1h"])

    b = evaluate_validation_baselines(va, history_df=tr)
    assert any(r["baseline"] == "persistence_t" and r["horizon_hours"] == 1 for r in b)
    # At h=24, seasonal_naive_24h is y(t + 24 - 24) = y(t), identical to persistence_t
    p24 = [r for r in b if r["horizon_hours"] == 24 and r["baseline"] == "persistence_t"][0]
    s24 = [r for r in b if r["horizon_hours"] == 24 and r["baseline"] == "seasonal_naive_24h"][0]
    assert p24["mae"] == s24["mae"]
    assert p24["rmse"] == s24["rmse"]
    assert p24["n_val_samples"] == s24["n_val_samples"]


def test_seasonal_naive_target_aligned_all_horizons() -> None:
    ts = pd.date_range("2026-01-01T00:00:00Z", periods=220, freq="1h")
    # Distinct values per hour: y(t) = index * 10
    df = pd.DataFrame(
        {
            "timestamp_utc": ts,
            "timestamp_local": ts.tz_convert("America/New_York"),
            "station_complex_id": ["S1"] * 220,
            "ridership": np.arange(220, dtype=float) * 10.0,
            "transfers": np.ones(220, dtype=float),
        }
    )
    feat = build_gap_aware_transit_features(df)
    tr, va, _te, _ = split_chronological_70_15_15(feat)
    # Evaluate on va with tr as history: for linear y(t)=10*t,
    # y(t+h) - y(t+h-24) == 240.0 exactly across all horizons 1..24,
    # and y(t+h) - y(t+h-168) == 1680.0 exactly across all horizons 1..24!
    b = evaluate_validation_baselines(va, history_df=tr)
    for h in (1, 3, 6, 12, 24):
        s24 = [r for r in b if r["horizon_hours"] == h and r["baseline"] == "seasonal_naive_24h"][0]
        s168 = [r for r in b if r["horizon_hours"] == h and r["baseline"] == "seasonal_naive_168h"][0]
        assert s24["mae"] == 240.0
        assert s168["mae"] == 1680.0
