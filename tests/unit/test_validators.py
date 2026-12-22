"""Unit tests for Module 1 data validation, outlier flagging, and quality scoring."""

from __future__ import annotations

import pandas as pd
import pytest

from urbanpulse.common.config import CityBounds
from urbanpulse.data_engineering.quality import compute_quality_score
from urbanpulse.data_engineering.schemas import ColumnBounds
from urbanpulse.data_engineering.validators import (
    detect_duplicates,
    detect_missing_values,
    detect_outliers_and_bounds,
    normalize_column_names,
    standardize_timestamps,
    validate_coordinates,
    validate_schema,
)


def test_normalize_column_names_snake_case_and_dedupe():
    df = pd.DataFrame([[1, 2, 3]], columns=["Temp (°C)", "Temp (°C)", " PM 2.5 "])
    out, rename_map = normalize_column_names(df)
    assert list(out.columns) == ["temp_c", "temp_c_1", "pm_2_5"]
    assert rename_map[" PM 2.5 "] == "pm_2_5"


def test_validate_schema_detects_missing_and_extra():
    df = pd.DataFrame({"timestamp": ["2024-01-01"], "extra_col": [1]})
    report = validate_schema(df, ("timestamp", "temperature_2m"))
    assert report["valid"] is False
    assert report["missing_columns"] == ["temperature_2m"]
    assert report["extra_columns"] == ["extra_col"]


def test_detect_missing_values_counts_without_filling():
    df = pd.DataFrame({"a": [1.0, None, 3.0], "b": [None, None, 1.0]})
    report = detect_missing_values(df)
    assert report["total_rows"] == 3
    assert report["total_cells"] == 6
    assert report["total_missing_cells"] == 3
    assert report["overall_missing_pct"] == 50.0
    assert df["a"].isna().sum() == 1  # untouched


def test_detect_duplicates_exact_and_key():
    df = pd.DataFrame(
        {
            "timestamp": ["2024-01-01 00:00", "2024-01-01 00:00", "2024-01-01 01:00"],
            "location_name": ["A", "A", "A"],
            "value": [10, 12, 15],
        }
    )
    report = detect_duplicates(df, ("timestamp", "location_name"))
    assert report["exact_duplicate_rows"] == 0
    assert report["key_duplicate_rows"] == 1
    assert report["key_duplicate_pct"] == pytest.approx(33.33, abs=0.01)


def test_standardize_timestamps_handles_invalid_and_timezone():
    df = pd.DataFrame(
        {"timestamp": ["2024-01-01 05:30", "not-a-date", "2024-01-01 08:30"]}
    )
    out, report = standardize_timestamps(df, "timestamp", assume_tz="Asia/Kolkata")
    assert report["column_found"] is True
    assert report["valid_count"] == 2
    assert report["invalid_count"] == 1
    assert report["detected_gap_hours"] == 2
    assert str(out["timestamp"].dtype).endswith("UTC]")
    assert "timestamp_local" in out.columns


def test_standardize_timestamps_missing_column():
    df = pd.DataFrame({"other": [1, 2]})
    _, report = standardize_timestamps(df, "timestamp")
    assert report["column_found"] is False
    assert report["validity_pct"] == 0.0


def test_validate_coordinates_checks_city_bounds():
    bounds = CityBounds(min_lat=22.4, max_lat=22.72, min_lon=88.2, max_lon=88.5)
    df = pd.DataFrame(
        {
            "latitude": [22.57, 19.07, 120.0, None],
            "longitude": [88.36, 72.87, 88.36, 88.36],
        }
    )
    report = validate_coordinates(df, "latitude", "longitude", bounds=bounds)
    assert report["applicable"] is True
    assert report["valid_count"] == 1
    assert report["out_of_city_bounds_count"] == 1
    assert report["out_of_global_bounds_count"] == 1
    assert report["missing_count"] == 1
    assert report["validity_pct"] == 25.0


def test_detect_outliers_flags_without_deleting_values():
    df = pd.DataFrame({"pm2_5": [30.0, 32.0, 31.0, 33.0, 30.0, -5.0, 450.0]})
    out, report = detect_outliers_and_bounds(
        df, {"pm2_5": ColumnBounds(0.0, 1500.0, "µg/m³")}
    )
    # Values must be preserved verbatim
    assert out["pm2_5"].min() == -5.0
    assert out["pm2_5"].max() == 450.0
    assert report["total_range_violations"] == 1
    assert report["total_iqr_outliers"] >= 2
    assert "is_range_violation_pm2_5" in out.columns
    assert "is_outlier_pm2_5" in out.columns
    assert bool(out["has_quality_flag"].iloc[5]) is True


def test_compute_quality_score_redistributes_when_no_coordinates():
    score = compute_quality_score(
        schema_report={"required_columns": ["a"], "missing_columns": []},
        missing_report={"overall_missing_pct": 0.0},
        duplicate_report={"key_duplicate_pct": 0.0, "key_duplicate_rows": 0},
        timestamp_report={"validity_pct": 100.0},
        outlier_report={
            "range_violation_pct": 0.0,
            "iqr_outlier_pct": 0.0,
            "total_range_violations": 0,
            "total_iqr_outliers": 0,
        },
        coord_report={"applicable": False, "validity_pct": 100.0},
    )
    assert score["overall_score"] == 100.0
    assert score["grade"] == "A"
    assert score["spatial_weight_applied"] is False
