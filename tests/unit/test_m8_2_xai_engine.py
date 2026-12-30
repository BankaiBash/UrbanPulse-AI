"""Unit tests for Module 8.2 transit Explainable AI (XAI) engine."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline

from urbanpulse.transit.explainability import (
    explain_local_prediction,
    format_contribution_display,
)
from urbanpulse.transit.modelling import ALL_MODEL_FEATURES


def _synthetic_feature_frame(n_rows: int = 40, *, inject_nan: bool = False) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    data = {col: rng.normal(loc=50.0, scale=10.0, size=n_rows).astype(np.float32) for col in ALL_MODEL_FEATURES}
    df = pd.DataFrame(data)
    if inject_nan:
        df.loc[0, "seasonal_anchor_24h"] = np.nan
        df.loc[0, "ridership_lag_1h"] = np.nan
    return df


def test_hgb_and_rf_local_reconstruction_and_nan_handling() -> None:
    x_train = _synthetic_feature_frame(80)
    y_train = 0.6 * x_train["ridership"].to_numpy() + 0.4 * x_train["seasonal_anchor_168h"].to_numpy()

    hgb = HistGradientBoostingRegressor(max_iter=20, max_depth=4, random_state=42)
    hgb.fit(x_train, y_train)
    hgb_bundle = {"estimator": hgb, "feature_names": list(ALL_MODEL_FEATURES)}

    x_nan = _synthetic_feature_frame(1, inject_nan=True)
    res_hgb = explain_local_prediction(hgb_bundle, x_nan)
    assert res_hgb["method"] == "tree_path_saabas_hist_gradient_boosting"
    assert res_hgb["feature_count"] == 38
    assert res_hgb["reconstruction_error"] < 1e-6
    assert set(res_hgb["missing_features"]) == {"ridership_lag_1h", "seasonal_anchor_24h"}
    # Non-causal phrasing
    for item in res_hgb["contributions"]:
        assert "caused" not in item["explanation"].lower()

    rf_pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("model", RandomForestRegressor(n_estimators=10, max_depth=5, random_state=42)),
        ]
    )
    rf_pipe.fit(x_train, y_train)
    rf_bundle = {"estimator": rf_pipe, "feature_names": list(ALL_MODEL_FEATURES)}
    res_rf = explain_local_prediction(rf_bundle, x_nan)
    assert res_rf["method"] == "tree_path_saabas_random_forest"
    assert res_rf["reconstruction_error"] < 1e-6
    assert abs(sum(c["relative_importance"] for c in res_rf["contributions"]) - 1.0) < 0.02


def test_validation_rejects_bad_feature_order_and_incompatible_model() -> None:
    x_one = _synthetic_feature_frame(1)
    ridge = Ridge().fit(_synthetic_feature_frame(10), np.arange(10, dtype=float))

    with pytest.raises(ValueError, match="feature_names"):
        explain_local_prediction({"estimator": ridge, "feature_names": ["ridership"]}, x_one)

    with pytest.raises(ValueError, match="columns"):
        explain_local_prediction(
            {"estimator": ridge, "feature_names": list(ALL_MODEL_FEATURES)},
            x_one[list(reversed(ALL_MODEL_FEATURES))],
        )

    with pytest.raises(TypeError, match="Unsupported estimator"):
        explain_local_prediction({"estimator": ridge, "feature_names": list(ALL_MODEL_FEATURES)}, x_one)


def test_precision_aware_contribution_formatting() -> None:
    # Ordinary values
    assert format_contribution_display(620.5) == ("+620.50 pax/hr", "positive")
    assert format_contribution_display(-45.0) == ("-45.00 pax/hr", "negative")

    # Small values between 5e-5 and 0.01 retain 4-decimal precision & sign
    assert format_contribution_display(0.0025) == ("+0.0025 pax/hr", "positive")
    assert format_contribution_display(-0.0012) == ("-0.0012 pax/hr", "negative")

    # Negligible non-zero values (< 5e-5) labeled negligible + neutral
    assert format_contribution_display(1e-5) == ("~0.0000 pax/hr (negligible)", "neutral")
    assert format_contribution_display(-1e-5) == ("~0.0000 pax/hr (negligible)", "neutral")

    # Exact numerical zero distinguished from negligible
    assert format_contribution_display(0.0) == ("0.00 pax/hr", "neutral")
