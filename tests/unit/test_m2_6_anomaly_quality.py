"""Deterministic unit tests for M2.6 anomaly detection and data quality intelligence."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest

from urbanpulse.common.provenance import DataType
from urbanpulse.eda.anomalies import ANOMALY_LABEL, detect_anomalies_from_frame
from urbanpulse.eda.models import DatasetProvenance, DatasetScope
from urbanpulse.eda.quality_intel import profile_dataframe_quality


def _prov(
    scope: DatasetScope = DatasetScope.FULL_YEAR_2024,
    data_type: DataType = DataType.HISTORICAL,
    n: int = 50,
) -> DatasetProvenance:
    return DatasetProvenance(
        dataset_id="synthetic_m2_6_fixture",
        dataset_scope=scope,
        warehouse_view="synthetic_m2_6_view",
        data_type=data_type,
        availability_status="AVAILABLE",
        source="Synthetic Deterministic M2.6 Test",
        row_count=n,
    )


def test_all_three_anomaly_methods_consensus_and_exact_explanations():
    # 40 clean baseline points around 20.0 + 1 extreme high spike (80.0) + 1 moderate outlier (28.0)
    rng = np.random.default_rng(7)
    base = np.round(20.0 + rng.normal(0.0, 1.0, size=40), 3)
    idx = pd.date_range("2025-01-01 00:00", periods=42, freq="1h", tz="Asia/Kolkata")
    vals = np.concatenate([base, [80.0, -30.0]])
    df = pd.DataFrame({"ts": idx, "temp": vals})

    res = detect_anomalies_from_frame(
        df,
        "temp",
        provenance=_prov(DatasetScope.PILOT_JAN_2025, n=42),
        unit="°C",
        timestamp_col="ts",
    )

    assert res.label == ANOMALY_LABEL == "Statistical Anomaly (Inspect)"
    assert res.valid_count == 42
    assert res.missing_count == 0
    assert res.applicable_method_count == 3
    assert res.consensus_possible is True
    assert res.consensus_flagged_count >= 2

    # Independently verify Tukey IQR, Z-score, and Modified Z-score on the extreme spike (index 40 = 80.0)
    rec_spike = next(r for r in res.anomalies if r.record_index == 40)
    assert rec_spike.label == "Statistical Anomaly (Inspect)"
    assert rec_spike.observed_value == 80.0
    assert rec_spike.direction == "HIGH"
    assert rec_spike.is_consensus is True
    assert set(rec_spike.flagged_by_methods) == {"tukey_iqr", "z_score", "modified_z_mad"}
    assert rec_spike.timestamp is not None and "2025-01-02" in rec_spike.timestamp
    assert "causation" in rec_spike.explanation.lower()

    expected_z = (80.0 - float(np.mean(vals))) / float(np.std(vals, ddof=1))
    med = float(np.median(vals))
    mad = float(np.median(np.abs(vals - med)))
    expected_mod_z = 0.6744897501960817 * (80.0 - med) / mad
    assert rec_spike.z_score == pytest.approx(expected_z, abs=1e-3)
    assert rec_spike.modified_z_score == pytest.approx(expected_mod_z, abs=1e-3)
    assert len(res.temporal_distribution) >= 1
    json.loads(res.model_dump_json())


def test_anomaly_detection_constant_zero_iqr_small_sample_missing_and_skewed():
    # 1. Constant series -> all 3 methods cleanly suppressed, consensus_possible=False
    df_const = pd.DataFrame({"v": [10.0] * 25})
    r_const = detect_anomalies_from_frame(df_const, "v", provenance=_prov(n=25))
    assert r_const.applicable_method_count == 0
    assert r_const.consensus_possible is False
    assert r_const.anomalies == []
    assert any(d.code == "CONSENSUS_NOT_APPLICABLE" for d in r_const.diagnostics)

    # 2. Zero-inflated / heavily degenerate series (90% zeros) -> IQR==0 & MAD==0 suppressed cleanly!
    df_zero = pd.DataFrame({"precip": [0.0] * 90 + [0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 12.0, np.nan, np.nan, np.nan]})
    r_zero = detect_anomalies_from_frame(df_zero, "precip", provenance=_prov(n=100), unit="mm")
    assert r_zero.valid_count == 97
    assert r_zero.missing_count == 3
    by_m = {m.method: m for m in r_zero.methods}
    assert by_m["tukey_iqr"].applicable is False
    assert by_m["modified_z_mad"].applicable is False
    assert by_m["z_score"].applicable is True
    assert r_zero.consensus_possible is False
    assert any(d.code == "SKEWED_ZSCORE_CAVEAT" for d in r_zero.diagnostics)

    # 3. Small sample (n=3) -> all methods suppressed cleanly without crash
    df_small = pd.DataFrame({"v": [1.0, 2.0, 100.0]})
    r_small = detect_anomalies_from_frame(df_small, "v", provenance=_prov(n=3))
    assert r_small.applicable_method_count == 0
    assert r_small.consensus_flagged_count == 0

    # 4. Skewed positive distribution with legitimate extreme (e.g., heatwave/PM2.5 spike)
    rng = np.random.default_rng(11)
    skewed = np.exp(rng.normal(2.0, 0.5, size=200))
    skewed = np.append(skewed, 250.0)
    r_skew = detect_anomalies_from_frame(
        pd.DataFrame({"pm2_5": skewed}),
        "pm2_5",
        provenance=_prov(DatasetScope.CAMS_JAN_2025, DataType.MODEL_PREDICTED, n=201),
        unit="µg/m³",
    )
    assert r_skew.provenance.data_type == DataType.MODEL_PREDICTED
    assert any(d.code == "SKEWED_ZSCORE_CAVEAT" for d in r_skew.diagnostics)
    assert any(r.observed_value == 250.0 and r.is_consensus for r in r_skew.anomalies)
    assert all(r.label == "Statistical Anomaly (Inspect)" for r in r_skew.anomalies)
    json.loads(r_skew.model_dump_json())


def test_data_quality_intelligence_duplicates_gaps_ranges_constants_and_unavailable():
    idx = pd.date_range("2025-01-01 00:00", periods=25, freq="1h", tz="Asia/Kolkata")
    # Build synthetic dataset with:
    # - 1 duplicate row/timestamp, 1 missing hourly interval (index 5 removed),
    # - 1 constant column, 1 near-constant column (96% zeros),
    # - 1 100%-NULL unavailable column (road_length_km),
    # - 2 physical range violations (relative_humidity_2m = 105%, precipitation = -1.0)
    ts_vals = list(idx[:5]) + list(idx[6:25]) + [idx[0]]  # 25 rows, 1 missing hour, 1 dup ts
    n = len(ts_vals)
    rh = [65.0] * n
    rh[2] = 105.0  # invalid RH > 100%
    precip = [0.0] * n
    precip[3] = -1.0  # invalid negative precip
    precip[4] = 2.0
    # Make exact duplicate row at last position matching index 0
    df = pd.DataFrame(
        {
            "ts": ts_vals,
            "relative_humidity_2m": rh,
            "precipitation": precip,
            "const_flag": [1] * n,
            "near_const": [0.0] * (n - 1) + [1.0],
            "road_length_km": [np.nan] * n,
        }
    )
    df.iloc[-1] = df.iloc[0]

    ref_utc = datetime(2025, 1, 2, 12, 0, tzinfo=UTC)
    q = profile_dataframe_quality(
        df,
        dataset_id="synthetic_weather",
        dataset_name="Synthetic Weather",
        source="Unit Test",
        data_type=DataType.HISTORICAL,
        availability_status="AVAILABLE",
        dataset_scope=DatasetScope.PILOT_JAN_2025,
        provenance=_prov(DatasetScope.PILOT_JAN_2025, n=n),
        timestamp_col="ts",
        temporal_audit_var="relative_humidity_2m",
        freshness_utc="2025-01-02T00:00:00+00:00",
        registry_quality_score=95.0,
        reference_utc=ref_utc,
    )

    assert q.row_count == n
    assert q.duplicate_row_count == 1
    assert q.dataset_age_hours == pytest.approx(12.0, abs=1e-2)
    assert "const_flag" in q.constant_columns
    assert "road_length_km" in q.unavailable_null_columns
    assert q.range_violation_total == 2  # RH=105 and precip=-1.0
    assert q.temporal_integrity is not None
    assert q.temporal_integrity.duplicate_timestamp_count == 1
    assert q.temporal_integrity.missing_hourly_intervals == 1
    json.loads(q.model_dump_json())

    # Unavailable / pending dataset MUST NOT receive an artificial quality score or completeness!
    unavail = profile_dataframe_quality(
        pd.DataFrame(),
        dataset_id="air_quality_observations",
        dataset_name="OpenAQ v3",
        source="OpenAQ",
        data_type=DataType.REAL_OBSERVED,
        availability_status="PENDING_CREDENTIALS",
        registry_quality_score=99.0,  # must be ignored and kept None!
    )
    assert unavail.availability_status == "PENDING_CREDENTIALS"
    assert unavail.registry_quality_score is None
    assert unavail.overall_completeness_pct is None
    assert unavail.duplicate_row_count is None
    assert any(d.code == "DATASET_UNAVAILABLE_OR_PENDING" for d in unavail.diagnostics)
    json.loads(unavail.model_dump_json())
