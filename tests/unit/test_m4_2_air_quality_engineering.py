"""Unit tests for Module 4.2 Air Quality Data Engineering."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from urbanpulse.air_quality.data_engineering import (
    align_aq_with_weather,
    build_pollutant_series,
    convert_pollutant_unit,
    haversine_km,
    validate_and_clean_aq_frame,
)
from urbanpulse.common.provenance import DataType


def _sample_raw_aq_frame() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "timestamp_raw": "2025-01-01T00:00:00+05:30",
                "station_id": "stn_a",
                "station_name": "Ballygunge",
                "spatial_scale": "POINT_STATION",
                "latitude": 22.529,
                "longitude": 88.365,
                "city_id": "kolkata",
                "dataset_id": "test_aq",
                "data_type": DataType.REAL_OBSERVED.value,
                "source_name": "TestSource",
                "parameter": "pm2_5",
                "value": 120.0,
                "unit": "µg/m³",
                "is_outlier_upstream": False,
            },
            # Duplicate of stn_a pm25 at 00:00 IST
            {
                "timestamp_raw": "2025-01-01T00:00:00+05:30",
                "station_id": "stn_a",
                "station_name": "Ballygunge",
                "spatial_scale": "POINT_STATION",
                "latitude": 22.529,
                "longitude": 88.365,
                "city_id": "kolkata",
                "dataset_id": "test_aq",
                "data_type": DataType.REAL_OBSERVED.value,
                "source_name": "TestSource",
                "parameter": "pm25",
                "value": 999.0,
                "unit": "µg/m³",
                "is_outlier_upstream": False,
            },
            # Missing value (must be preserved, never fabricated)
            {
                "timestamp_raw": "2025-01-01T01:00:00+05:30",
                "station_id": "stn_a",
                "station_name": "Ballygunge",
                "spatial_scale": "POINT_STATION",
                "latitude": 22.529,
                "longitude": 88.365,
                "city_id": "kolkata",
                "dataset_id": "test_aq",
                "data_type": DataType.REAL_OBSERVED.value,
                "source_name": "TestSource",
                "parameter": "pm25",
                "value": np.nan,
                "unit": "µg/m³",
                "is_outlier_upstream": False,
            },
            # Scientifically justified SI conversion: mg/m³ -> µg/m³ (x 1000)
            {
                "timestamp_raw": "2025-01-01T00:00:00+05:30",
                "station_id": "stn_b",
                "station_name": "Jadavpur",
                "spatial_scale": "POINT_STATION",
                "latitude": 22.4955,
                "longitude": 88.3709,
                "city_id": "kolkata",
                "dataset_id": "test_aq",
                "data_type": DataType.REAL_OBSERVED.value,
                "source_name": "TestSource",
                "parameter": "co",
                "value": 0.85,
                "unit": "mg/m³",
                "is_outlier_upstream": False,
            },
            # Unjustified volumetric unit without T/P: ppm -> flagged incompatible & NULL
            {
                "timestamp_raw": "2025-01-01T01:00:00+05:30",
                "station_id": "stn_b",
                "station_name": "Jadavpur",
                "spatial_scale": "POINT_STATION",
                "latitude": 22.4955,
                "longitude": 88.3709,
                "city_id": "kolkata",
                "dataset_id": "test_aq",
                "data_type": DataType.REAL_OBSERVED.value,
                "source_name": "TestSource",
                "parameter": "co",
                "value": 1.2,
                "unit": "ppm",
                "is_outlier_upstream": False,
            },
            # Negative concentration -> flagged INVALID_NEGATIVE & NULL
            {
                "timestamp_raw": "2025-01-01T03:00:00+05:30",
                "station_id": "stn_a",
                "station_name": "Ballygunge",
                "spatial_scale": "POINT_STATION",
                "latitude": 22.529,
                "longitude": 88.365,
                "city_id": "kolkata",
                "dataset_id": "test_aq",
                "data_type": DataType.REAL_OBSERVED.value,
                "source_name": "TestSource",
                "parameter": "pm25",
                "value": -5.0,
                "unit": "µg/m³",
                "is_outlier_upstream": False,
            },
        ]
    )


def test_unit_conversion_justified_vs_unjustified() -> None:
    val, unit, conv, ok = convert_pollutant_unit(0.85, "mg/m³")
    assert ok is True
    assert conv is True
    assert unit == "µg/m³"
    assert val == pytest.approx(850.0)

    val2, unit2, conv2, ok2 = convert_pollutant_unit(1.5, "ppm")
    assert ok2 is False
    assert conv2 is False
    assert unit2 == "ppm"
    assert val2 == pytest.approx(1.5)


def test_clean_aq_handles_duplicates_missingness_timestamps_and_stations() -> None:
    raw = _sample_raw_aq_frame()
    clean_df, report = validate_and_clean_aq_frame(
        raw,
        dataset_id="test_aq",
        data_type=DataType.REAL_OBSERVED,
        source_name="TestSource",
    )

    assert report.raw_row_count == 6
    assert report.duplicate_rows_detected == 1
    assert report.duplicate_rows_removed == 1
    assert report.clean_row_count == 5
    assert report.station_count == 2
    assert report.cadence_gaps_detected == 1  # stn_a pm25 jumps 01:00 -> 03:00 IST
    assert report.data_type == DataType.REAL_OBSERVED

    # Timestamp normalization to UTC & Asia/Kolkata
    assert str(clean_df["timestamp_utc"].dt.tz) == "UTC"
    assert "Kolkata" in str(clean_df["timestamp_local"].dt.tz) or "Calcutta" in str(
        clean_df["timestamp_local"].dt.tz
    )

    # Station-level distinction preserved and mg/m3 converted
    co_series = build_pollutant_series(clean_df, "co")
    assert list(co_series["station_id"]) == ["stn_b", "stn_b"]
    assert co_series.iloc[0]["value"] == pytest.approx(850.0)
    assert co_series.iloc[0]["unit_converted"] == True  # noqa: E712
    assert pd.isna(co_series.iloc[1]["value"])
    assert co_series.iloc[1]["quality_flag"] == "UNCONVERTED_UNIT"

    # Missing & negative values preserved as NaN without fabrication
    pm25_series = build_pollutant_series(clean_df, "pm25")
    assert pm25_series.iloc[0]["value"] == pytest.approx(120.0)
    assert pd.isna(pm25_series.iloc[1]["value"])
    assert pm25_series.iloc[1]["quality_flag"] == "MISSING_PRESERVED"
    assert pd.isna(pm25_series.iloc[2]["value"])
    assert pm25_series.iloc[2]["quality_flag"] == "INVALID_NEGATIVE"


def test_weather_alignment_enforces_geographic_and_temporal_bounds() -> None:
    raw = _sample_raw_aq_frame().iloc[[0, 2]].copy()
    clean_df, _ = validate_and_clean_aq_frame(
        raw,
        dataset_id="test_aq",
        data_type=DataType.REAL_OBSERVED,
        source_name="TestSource",
    )

    weather_df = pd.DataFrame(
        [
            {
                "timestamp_utc": pd.Timestamp("2024-12-31T18:30:00Z"),  # 00:00 IST
                "temperature_2m": 18.5,
                "weather_latitude": 22.5726,
                "weather_longitude": 88.3639,
                "weather_dataset_id": "weather_observations",
                "weather_data_type": DataType.HISTORICAL.value,
            }
        ]
    )

    aligned, diag = align_aq_with_weather(clean_df, weather_df, max_distance_km=50.0)
    assert diag.geographically_defensible is True
    assert diag.alignment_status == "PARTIAL_TEMPORAL_OVERLAP"
    assert diag.matched_hourly_rows == 1
    assert diag.unmatched_aq_rows == 1
    assert aligned.iloc[0]["temperature_2m"] == pytest.approx(18.5)
    assert pd.isna(aligned.iloc[1]["temperature_2m"])  # unmatched hour preserved as NULL

    # Reject alignment if AQ station is far away (e.g., Delhi > 1000 km from Kolkata)
    far_clean = clean_df.copy()
    far_clean["latitude"] = 28.6139
    far_clean["longitude"] = 77.2090
    _, far_diag = align_aq_with_weather(far_clean, weather_df, max_distance_km=50.0)
    assert far_diag.geographically_defensible is False
    assert far_diag.alignment_status == "GEOGRAPHICALLY_INVALID"
    assert haversine_km(22.5726, 88.3639, 28.6139, 77.2090) > 1000.0
