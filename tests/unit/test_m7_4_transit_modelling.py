"""Unit tests for Module 7.4 transit demand forecasting models."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from urbanpulse.transit.features import (
    build_gap_aware_transit_features,
    split_chronological_70_15_15,
)
from urbanpulse.transit.modelling import (
    ALL_MODEL_FEATURES,
    fit_train_encoders,
    prepare_horizon_matrix,
    train_and_evaluate_m7_models,
)


def _synthetic_transit_df(periods: int = 260) -> pd.DataFrame:
    ts = pd.date_range("2026-01-01T00:00:00Z", periods=periods, freq="1h")
    hours = np.arange(periods, dtype=float)
    base_wave = 100.0 + 40.0 * np.sin(2.0 * np.pi * hours / 24.0)
    rows = []
    for sid, boro, scale in (("S1", "Manhattan", 1.0), ("S2", "Brooklyn", 0.6)):
        rows.append(
            pd.DataFrame(
                {
                    "timestamp_utc": ts,
                    "timestamp_local": ts.tz_convert("America/New_York"),
                    "station_complex_id": sid,
                    "station_complex": f"Station {sid}",
                    "borough": boro,
                    "latitude": 40.75 if sid == "S1" else 40.68,
                    "longitude": -73.98 if sid == "S1" else -73.95,
                    "ridership": np.round(base_wave * scale + (hours % 7), 1),
                    "transfers": np.full(periods, 10.0),
                    "temperature_2m": np.full(periods, 15.0),
                    "relative_humidity_2m": np.full(periods, 60),
                    "precipitation": np.zeros(periods),
                    "rain": np.zeros(periods),
                    "wind_speed_10m": np.full(periods, 5.0),
                    "cloud_cover": np.full(periods, 25),
                    "weather_code": np.zeros(periods, dtype=int),
                }
            )
        )
    return pd.concat(rows, ignore_index=True)


def test_train_only_encoders_and_causal_horizon_matrix() -> None:
    raw = _synthetic_transit_df(260)
    feat = build_gap_aware_transit_features(raw)
    tr, va, _te, _ = split_chronological_70_15_15(feat)

    enc = fit_train_encoders(tr)
    assert set(enc["station_means"].keys()) == {"S1", "S2"}
    assert enc["station_means"]["S1"] > enc["station_means"]["S2"]

    x_val = prepare_horizon_matrix(va, horizon_hours=24, encoders=enc, history_df=tr)
    assert list(x_val.columns) == list(ALL_MODEL_FEATURES)
    # At h=24, seasonal_anchor_24h equals ridership(t)
    valid = x_val["seasonal_anchor_24h"].notna()
    np.testing.assert_allclose(
        x_val.loc[valid, "seasonal_anchor_24h"].to_numpy(),
        x_val.loc[valid, "ridership"].to_numpy(),
        rtol=1e-5,
    )


def test_train_and_evaluate_m7_models_end_to_end(tmp_path: Path) -> None:
    raw = _synthetic_transit_df(1400)
    feat = build_gap_aware_transit_features(raw)
    tr, va, te, _ = split_chronological_70_15_15(feat)

    report = train_and_evaluate_m7_models(
        tr,
        va,
        te,
        models_dir=tmp_path / "models",
        horizons=(1, 24),
    )
    assert report["horizons_hours"] == [1, 24]
    assert "1h" in report["selected_models"]
    assert "24h" in report["selected_models"]

    # Identical eligible sample counts across all models at h=1 on val and test
    val_h1 = [r for r in report["validation_results"] if r["horizon_hours"] == 1]
    assert len({r["n_samples"] for r in val_h1}) == 1
    test_h24 = [r for r in report["test_results"] if r["horizon_hours"] == 24]
    assert len({r["n_samples"] for r in test_h24}) == 1

    # Persisted joblib artifacts exist
    assert len(report["model_registry"]) == 6  # 3 ML models x 2 horizons
    for entry in report["model_registry"]:
        assert (tmp_path / "models" / entry["artifact_path"]).exists()
