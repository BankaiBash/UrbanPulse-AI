"""M11.6 — Synthetic controlled and real-data tests for Drift Detection."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from urbanpulse.mlops.drift import (
    DriftStore,
    build_drift_report,
    detect_categorical_feature_drift,
    detect_concept_drift,
    detect_numerical_feature_drift,
    run_real_project_drift_suite,
)
from urbanpulse.mlops.drift_schemas import DriftConfig, DriftSeverity


def test_synthetic_stable_vs_shifted_numerical_and_categorical() -> None:
    rng = np.random.default_rng(42)
    ref = pd.DataFrame(
        {
            "temp": rng.normal(25.0, 3.0, size=500),
            "borough": rng.choice(["Manhattan", "Brooklyn", "Queens"], size=500, p=[0.5, 0.3, 0.2]),
        }
    )
    stable_cur = pd.DataFrame(
        {
            "temp": rng.normal(25.1, 3.0, size=500),
            "borough": rng.choice(["Manhattan", "Brooklyn", "Queens"], size=500, p=[0.49, 0.31, 0.20]),
        }
    )
    shifted_cur = pd.DataFrame(
        {
            "temp": rng.normal(33.0, 3.5, size=500),  # +8C shift
            "borough": rng.choice(["Manhattan", "Bronx", "StatenIsland"], size=500, p=[0.2, 0.5, 0.3]),
        }
    )

    rep_stable = build_drift_report(
        dataset_id="synth_stable",
        reference_window="ref",
        current_window="cur_stable",
        ref_df=ref,
        cur_df=stable_cur,
        numerical_features=["temp"],
        categorical_features=["borough"],
    )
    assert rep_stable.distribution_shift_detected is False
    assert rep_stable.drifted_feature_count == 0
    assert rep_stable.model_degradation_proven is False
    assert rep_stable.concept_drift.status == "GROUND_TRUTH_UNAVAILABLE"

    rep_shift = build_drift_report(
        dataset_id="synth_shifted",
        reference_window="ref",
        current_window="cur_shifted",
        ref_df=ref,
        cur_df=shifted_cur,
        numerical_features=["temp"],
        categorical_features=["borough"],
    )
    assert rep_shift.distribution_shift_detected is True
    assert rep_shift.drifted_feature_count == 2
    assert rep_shift.model_degradation_proven is False  # Distribution shift != proven degradation!
    cat_res = next(f for f in rep_shift.feature_drifts if f.feature == "borough")
    assert "Bronx" in cat_res.unseen_categories


def test_small_sample_and_large_n_practical_effect_guards() -> None:
    # Small sample -> INSUFFICIENT_DATA (avoids false certainty)
    small_res = detect_numerical_feature_drift("x", pd.Series([1.0, 2.0, 3.0]), pd.Series([100.0, 101.0, 102.0]))
    assert small_res.severity == DriftSeverity.INSUFFICIENT_DATA

    small_cat = detect_categorical_feature_drift("c", pd.Series(["a", "b"]), pd.Series(["c", "d"]))
    assert small_cat.severity == DriftSeverity.INSUFFICIENT_DATA

    # Huge N with tiny negligible shift -> practical effect gate keeps it STABLE
    rng = np.random.default_rng(7)
    big_ref = pd.Series(rng.normal(0.0, 1.0, size=20_000))
    big_cur = pd.Series(rng.normal(0.03, 1.0, size=20_000))
    big_res = detect_numerical_feature_drift("x", big_ref, big_cur, DriftConfig())
    assert big_res.severity == DriftSeverity.STABLE


def test_concept_drift_requires_ground_truth_and_detects_real_degradation() -> None:
    # Without ground truth -> GROUND_TRUTH_UNAVAILABLE
    no_gt = detect_concept_drift(None, None, None, None)
    assert no_gt.status == "GROUND_TRUTH_UNAVAILABLE"
    assert no_gt.ground_truth_available is False

    # With ground truth & stable residuals -> STABLE
    rng = np.random.default_rng(11)
    y_true = np.linspace(10.0, 50.0, 200)
    ref_pred = y_true + rng.normal(0.0, 2.0, size=200)
    cur_pred_ok = y_true + rng.normal(0.0, 2.1, size=200)
    stable_cd = detect_concept_drift(y_true, ref_pred, y_true, cur_pred_ok)
    assert stable_cd.status == "STABLE"

    # With ground truth & large error jump -> CONCEPT_DRIFT_SUSPECTED
    cur_pred_bad = y_true + rng.normal(8.0, 4.0, size=200)
    bad_cd = detect_concept_drift(y_true, ref_pred, y_true, cur_pred_bad)
    assert bad_cd.status == "CONCEPT_DRIFT_SUSPECTED"
    assert bad_cd.rmse_change_pct is not None and bad_cd.rmse_change_pct > 100.0


def test_real_project_drift_suite_and_history_persistence(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    drift_dir = tmp_path / "drift"
    reports = run_real_project_drift_suite(root=root, drift_dir=drift_dir)
    assert len(reports) >= 3

    # Seasonal Winter -> Monsoon shift must be detected on real Kolkata weather
    seasonal = next(r for r in reports if "Monsoon" in r.current_window)
    assert seasonal.distribution_shift_detected is True
    assert seasonal.model_degradation_proven is False  # No ground truth -> never claims degradation!
    assert len(seasonal.temporal_drift_series) >= 1

    # NYC MTA categorical borough distribution across train/test splits should be stable (same 386 stations!)
    nyc = next(r for r in reports if r.dataset_id == "nyc_mta_hourly_ridership")
    borough_res = next(f for f in nyc.feature_drifts if f.feature == "borough")
    assert borough_res.severity == DriftSeverity.STABLE

    store = DriftStore(drift_dir, repo_root=root)
    assert len(store.list_history()) == len(reports)
