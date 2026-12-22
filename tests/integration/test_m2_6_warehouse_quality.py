"""Integration tests verifying M2.6 anomaly detection & data quality intelligence against real DuckDB."""

from __future__ import annotations

import json

import duckdb
import numpy as np

from urbanpulse.common.config import get_paths
from urbanpulse.common.provenance import DataType
from urbanpulse.eda.anomalies import (
    ANOMALY_LABEL,
    detect_anomalies,
    detect_scope_anomalies_summary,
)
from urbanpulse.eda.models import DatasetScope
from urbanpulse.eda.quality_intel import (
    analyze_scope_quality,
    build_warehouse_quality_intelligence,
)


def test_real_warehouse_anomaly_detection_matches_independent_zscore_and_preserves_provenance():
    # 1. Full-year 2024 temperature_2m (HISTORICAL)
    res_2024 = detect_anomalies(DatasetScope.FULL_YEAR_2024, "temperature_2m", max_records=50)
    assert res_2024.provenance.data_type == DataType.HISTORICAL
    assert res_2024.label == ANOMALY_LABEL
    assert res_2024.valid_count == 8784
    assert res_2024.applicable_method_count == 3
    assert res_2024.consensus_possible is True
    assert len(res_2024.temporal_distribution) >= 1
    assert all(r.label == "Statistical Anomaly (Inspect)" for r in res_2024.anomalies)

    # Independent DuckDB + NumPy cross-check of Tukey IQR and Z-score flagged counts
    with duckdb.connect(str(get_paths().warehouse_db), read_only=True) as con:
        arr = con.execute("SELECT temperature_2m FROM kolkata_weather_hourly").df()["temperature_2m"].to_numpy(
            dtype=np.float64
        )
    q1, q3 = np.percentile(arr, [25.0, 75.0])
    iqr = q3 - q1
    exp_iqr_cnt = int(np.sum((arr < q1 - 1.5 * iqr) | (arr > q3 + 1.5 * iqr)))
    z = (arr - float(np.mean(arr))) / float(np.std(arr, ddof=1))
    exp_z_cnt = int(np.sum(np.abs(z) > 3.0))

    by_m = {m.method: m for m in res_2024.methods}
    assert by_m["tukey_iqr"].flagged_count == exp_iqr_cnt
    assert by_m["z_score"].flagged_count == exp_z_cnt
    json.loads(res_2024.model_dump_json())

    # 2. CAMS Jan 2025 pm2_5 (MODEL_PREDICTED provenance preserved!)
    res_cams = detect_anomalies(DatasetScope.CAMS_JAN_2025, "pm2_5", max_records=20)
    assert res_cams.provenance.data_type == DataType.MODEL_PREDICTED
    assert res_cams.valid_count == 744
    assert all(r.provenance_data_type == DataType.MODEL_PREDICTED for r in res_cams.anomalies)
    json.loads(res_cams.model_dump_json())

    # 3. Pilot Jan 2025 precipitation (heavily zero-inflated -> IQR & MAD cleanly suppressed!)
    res_precip = detect_anomalies(DatasetScope.PILOT_JAN_2025, "precipitation")
    by_pm = {m.method: m for m in res_precip.methods}
    assert by_pm["tukey_iqr"].applicable is False
    assert by_pm["modified_z_mad"].applicable is False
    assert res_precip.consensus_possible is False

    # 4. Spatial wards & H3 Res 8 (including unavailable NULL road_length_km!)
    res_ward = detect_anomalies(DatasetScope.WARDS, "area_km2", max_records=10)
    assert res_ward.valid_count == 141
    assert res_ward.anomalies[0].spatial_id is not None

    res_road = detect_anomalies(DatasetScope.H3_RES8, "road_length_km")
    assert res_road.valid_count == 0
    assert res_road.missing_count == 1365
    assert res_road.applicable_method_count == 0
    assert res_road.anomalies == []
    json.loads(res_road.model_dump_json())

    # Multi-variable scope summary helper works cleanly
    ward_summary = detect_scope_anomalies_summary(DatasetScope.WARDS, max_records_per_variable=5)
    assert len(ward_summary) == 3


def test_real_warehouse_quality_intelligence_integrates_m1_to_m2_5_honestly():
    # Single-scope temporal and spatial quality audits
    q_pilot = analyze_scope_quality(DatasetScope.PILOT_JAN_2025)
    assert q_pilot.availability_status == "AVAILABLE"
    assert q_pilot.temporal_integrity is not None
    assert q_pilot.temporal_integrity.missing_hourly_intervals == 0
    assert q_pilot.range_violation_total == 0
    assert "precipitation" in q_pilot.near_constant_columns

    q_h8 = analyze_scope_quality(DatasetScope.H3_RES8)
    assert q_h8.availability_status == "PARTIALLY_AVAILABLE"
    assert q_h8.registry_quality_score is None  # NEVER disguised as 100!
    assert q_h8.spatial_integrity is not None
    assert q_h8.spatial_integrity.valid_geometry_count == 1365
    assert "road_length_km" in q_h8.unavailable_null_columns
    assert "waterway_length_km" in q_h8.unavailable_null_columns

    # Unified cross-warehouse report
    report = build_warehouse_quality_intelligence()
    assert report.total_datasets == 11  # 6 EDA scopes + 5 other registry datasets (OpenAQ x2, OSM x2, elevation)
    assert report.pending_credentials_count == 2
    assert report.unavailable_count == 2
    assert report.partially_available_count == 2
    assert report.available_count == 5

    by_id = {d.dataset_id: d for d in report.datasets}
    for unavail_id in ("air_quality_observations", "air_quality_stations", "kolkata_roads", "kolkata_waterways"):
        assert by_id[unavail_id].registry_quality_score is None
        assert by_id[unavail_id].overall_completeness_pct is None
    assert by_id["kolkata_air_quality_cams"].data_type == DataType.MODEL_PREDICTED
    json.loads(report.model_dump_json())
