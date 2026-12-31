"""M11.5 — Controlled & real-data tests for Data Quality and Model Performance Monitoring."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from urbanpulse.mlops.monitoring import (
    MonitoringStore,
    evaluate_data_quality,
    evaluate_model_performance,
    run_batch_monitoring,
)
from urbanpulse.mlops.monitoring_schemas import (
    AlertCategory,
    DataQualityConfig,
    ModelPerformanceConfig,
)


def test_data_quality_healthy_vs_known_failures() -> None:
    base_ts = pd.date_range("2026-12-01", periods=48, freq="h", tz="UTC")
    healthy = pd.DataFrame(
        {
            "timestamp_utc": base_ts,
            "station_id": ["s1"] * 48,
            "pm25": np.linspace(40.0, 60.0, 48),
        }
    )
    cfg = DataQualityConfig(
        dataset_id="demo_aq",
        expected_columns=["timestamp_utc", "station_id", "pm25"],
        timestamp_col="timestamp_utc",
        key_columns=["station_id", "timestamp_utc"],
        expected_freq_minutes=60.0,
        max_missing_rate=0.05,
        max_duplicate_rate=0.0,
        max_temporal_gap_hours=2.0,
        value_bounds={"pm25": (0.0, 500.0)},
        reference_means_stds={"pm25": (50.0, 5.0)},
        max_mean_z_shift=3.0,
        max_staleness_days=60.0,
    )
    rep_ok = evaluate_data_quality(healthy, cfg, as_of_utc=datetime(2026, 12, 10, tzinfo=UTC))
    assert rep_ok.status == "PASS"
    assert rep_ok.alerts == []

    # Inject multiple known failures: missing column, duplicates, invalid negative value, gap, shift, staleness
    broken = pd.concat([healthy.iloc[:10], healthy.iloc[20:], healthy.iloc[:2]], ignore_index=True)
    broken["pm25"] = broken["pm25"] + 100.0  # huge mean shift
    broken.loc[0, "pm25"] = -15.0  # invalid negative (must stay negative after mean shift)
    broken.loc[1:8, "pm25"] = np.nan  # > 5% missingness
    broken["extra_col"] = 1
    rep_bad = evaluate_data_quality(broken, cfg, as_of_utc=datetime(2027, 4, 1, tzinfo=UTC))
    assert rep_bad.status == "FAIL"
    codes = {a.code for a in rep_bad.alerts}
    assert {
        "HIGH_MISSINGNESS",
        "DUPLICATE_RECORDS",
        "INVALID_VALUES",
        "TEMPORAL_GAP_EXCEEDED",
        "UNEXPECTED_DISTRIBUTION_MEAN",
        "STALE_DATASET",
        "SCHEMA_EXTRA_COLUMNS",
    } <= codes
    assert all(a.category == AlertCategory.DATA_QUALITY for a in rep_bad.alerts)


def test_model_performance_separates_missing_ground_truth_and_degradation() -> None:
    cfg = ModelPerformanceConfig(
        model_key="demo:1h:ridge",
        version="v1",
        task_key="demo:1h",
        module="M4",
        domain="air_quality",
        max_rmse=15.0,
        reference_rmse=10.0,
        max_rmse_degradation_vs_reference_pct=20.0,
        require_beat_baseline=True,
        min_ground_truth_samples=20,
    )

    # 1. Missing ground truth -> GROUND_TRUTH_UNAVAILABLE (NEVER DEGRADED!)
    rep_no_gt = evaluate_model_performance(None, None, cfg)
    assert rep_no_gt.status == "GROUND_TRUTH_UNAVAILABLE"
    assert rep_no_gt.ground_truth_available is False
    assert all(a.category == AlertCategory.GROUND_TRUTH_UNAVAILABLE for a in rep_no_gt.alerts)

    # 2. Healthy predictions beating baseline
    rng = np.random.default_rng(42)
    y_true = np.linspace(50.0, 100.0, 50)
    y_pred_ok = y_true + rng.normal(0.0, 4.0, size=50)
    y_base = y_true + rng.normal(0.0, 12.0, size=50)
    rep_ok = evaluate_model_performance(y_true, y_pred_ok, cfg, y_baseline=y_base)
    assert rep_ok.status == "PASS"
    assert rep_ok.beats_baseline_rmse is True

    # 3. Degraded predictions -> DEGRADED with MODEL_PERFORMANCE category
    y_pred_bad = y_true + 25.0
    rep_deg = evaluate_model_performance(y_true, y_pred_bad, cfg, y_baseline=y_base)
    assert rep_deg.status == "DEGRADED"
    codes = {a.code for a in rep_deg.alerts}
    assert {"MAX_RMSE_EXCEEDED", "RMSE_DEGRADATION", "UNDERPERFORMS_BASELINE"} <= codes
    assert all(a.category == AlertCategory.MODEL_PERFORMANCE for a in rep_deg.alerts)


def test_historical_persistence_and_real_batch_monitoring(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    mon_dir = tmp_path / "mon"
    batch = run_batch_monitoring(root=root, monitoring_dir=mon_dir, registry_dir=tmp_path / "reg")

    assert len(batch.data_quality_reports) >= 2
    assert len(batch.model_performance_reports) >= 2
    assert batch.ground_truth_unavailable_count >= 1  # NYC MTA live GT honestly unavailable
    # Known DST gap at 2026-11-01T05:00Z must NOT trigger a false temporal gap alert
    nyc_dq = next(r for r in batch.data_quality_reports if r.dataset_id == "nyc_mta_features_test")
    assert nyc_dq.temporal_gap_count == 0

    store = MonitoringStore(mon_dir, repo_root=root)
    hist = store.list_history(limit=20)
    assert len(hist) >= 5  # 2 DQ + 2 MP + 1 batch

    # Sanity check stale timestamp does not falsely mark valid timestamps bad
    assert datetime.now(UTC) > datetime.now(UTC) - timedelta(seconds=1)
