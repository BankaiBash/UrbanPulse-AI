"""Unit tests for Module 6.2 accident and road-network data engineering."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString, Polygon

from urbanpulse.accidents.ingestion import (
    deduplicate_accident_records,
    ingest_accident_records,
    standardize_accident_timestamps,
    validate_accident_coordinates,
)
from urbanpulse.accidents.spatial_mapping import (
    align_weather_context,
    compute_road_network_metrics,
    map_accidents_to_wards_and_h3,
)


def test_unavailable_accidents_never_fabricate_rows() -> None:
    df, report = ingest_accident_records(None)
    assert df.empty
    assert report["availability_status"] == "UNAVAILABLE"
    assert report["raw_record_count"] == 0
    assert report["deduplicated_record_count"] == 0


def test_timestamp_coordinate_validation_and_deduplication(tmp_path: Path) -> None:
    csv_path = tmp_path / "sample_accidents.csv"
    pd.DataFrame(
        [
            {"accident_id": "A1", "timestamp": "2024-06-15 18:30:00", "latitude": 22.5726, "longitude": 88.3639, "severity": "FATAL", "fatalities": 1, "injuries": 0},
            {"accident_id": "A1", "timestamp": "2024-06-15 18:30:00", "latitude": 22.5726, "longitude": 88.3639, "severity": "FATAL", "fatalities": 1, "injuries": 0},
            {"accident_id": "A2", "timestamp": "2024-06-15 18:30:00", "latitude": 22.572601, "longitude": 88.363901, "severity": "FATAL", "fatalities": 1, "injuries": 0},
            {"accident_id": "A3", "timestamp": None, "latitude": 22.55, "longitude": 88.35, "severity": "MINOR_INJURY", "fatalities": 0, "injuries": 1},
            {"accident_id": "A4", "timestamp": "not-a-date", "latitude": 0.0, "longitude": 0.0, "severity": "NON_INJURY", "fatalities": 0, "injuries": 0},
            {"accident_id": "A5", "timestamp": "2024-07-01 09:00:00", "latitude": 19.0760, "longitude": 72.8777, "severity": "MINOR_INJURY", "fatalities": 0, "injuries": 1},
        ]
    ).to_csv(csv_path, index=False)

    df, report = ingest_accident_records(csv_path, source_name="TEST_FIXTURE", license_name="CC0")
    assert report["availability_status"] == "AVAILABLE"
    assert report["raw_record_count"] == 6
    assert report["duplicates_removed"] == 2  # A1 exact ID dup + A2 spatiotemporal dup
    assert report["deduplicated_record_count"] == 4
    assert report["valid_spatial_count"] == 2  # A1 and A3
    assert report["missing_coord_count"] == 1  # A4 (0,0) sentinel
    assert report["out_of_bounds_count"] == 1  # A5 Mumbai
    assert report["missing_timestamp_count"] == 1  # A3
    assert report["invalid_timestamp_count"] == 1  # A4


def test_standardize_and_dedup_helpers_preserve_missing_rows() -> None:
    raw = pd.DataFrame([{"timestamp": None, "latitude": None, "longitude": None}])
    std = validate_accident_coordinates(standardize_accident_timestamps(raw))
    dedup, removed = deduplicate_accident_records(std)
    assert len(dedup) == 1
    assert removed == 0
    assert bool(dedup.loc[0, "is_missing_timestamp"]) is True
    assert bool(dedup.loc[0, "is_missing_coord"]) is True


def test_spatial_mapping_road_metrics_and_weather_alignment() -> None:
    ward_poly = Polygon([(88.35, 22.56), (88.38, 22.56), (88.38, 22.59), (88.35, 22.59)])
    wards_gdf = gpd.GeoDataFrame([{"ward_id": "046", "area_km2": 9.0, "geometry": ward_poly}], crs="EPSG:4326")

    acc_df = pd.DataFrame(
        [
            {
                "accident_id": "A1",
                "latitude": 22.5726,
                "longitude": 88.3639,
                "is_valid_spatial": True,
                "timestamp_local": pd.Timestamp("2024-06-15 18:30:00", tz="Asia/Kolkata"),
                "ward_id": None,
                "h3_res7": None,
                "h3_res8": None,
            },
            {
                "accident_id": "A2",
                "latitude": float("nan"),
                "longitude": float("nan"),
                "is_valid_spatial": False,
                "timestamp_local": pd.NaT,
                "ward_id": None,
                "h3_res7": None,
                "h3_res8": None,
            },
        ]
    )
    mapped = map_accidents_to_wards_and_h3(acc_df, wards_gdf)
    assert mapped.loc[0, "ward_id"] == "046"
    assert isinstance(mapped.loc[0, "h3_res7"], str) and len(mapped.loc[0, "h3_res7"]) > 0
    assert isinstance(mapped.loc[0, "h3_res8"], str) and len(mapped.loc[0, "h3_res8"]) > 0
    assert pd.isna(mapped.loc[1, "ward_id"])
    assert pd.isna(mapped.loc[1, "h3_res8"])

    # Empty roads -> strictly NULL
    null_roads = compute_road_network_metrics(wards_gdf, id_col="ward_id", area_col="area_km2", roads_gdf=None)
    assert bool(null_roads.loc[0, "road_data_available"]) is False
    assert pd.isna(null_roads.loc[0, "road_length_km"])
    assert pd.isna(null_roads.loc[0, "intersection_count"])

    # Non-empty roads with 3-way intersection at (88.365, 22.575)
    roads_gdf = gpd.GeoDataFrame(
        [
            {"highway_class": "primary", "geometry": LineString([(88.355, 22.575), (88.365, 22.575)])},
            {"highway_class": "secondary", "geometry": LineString([(88.365, 22.575), (88.375, 22.575)])},
            {"highway_class": "residential", "geometry": LineString([(88.365, 22.575), (88.365, 22.585)])},
        ],
        crs="EPSG:4326",
    )
    road_stats = compute_road_network_metrics(wards_gdf, id_col="ward_id", area_col="area_km2", roads_gdf=roads_gdf)
    assert bool(road_stats.loc[0, "road_data_available"]) is True
    assert float(road_stats.loc[0, "road_length_km"]) > 2.5
    assert float(road_stats.loc[0, "arterial_road_length_km"]) > 0.5
    assert float(road_stats.loc[0, "intersection_count"]) == 1.0

    weather_df = pd.DataFrame(
        [
            {
                "timestamp_local": pd.Timestamp("2024-06-15 18:00:00", tz="Asia/Kolkata"),
                "temperature_2m": 31.2,
                "precipitation": 4.5,
                "rain": 4.5,
                "wind_speed_10m": 12.0,
                "weather_code": 61,
            }
        ]
    )
    aligned, stats = align_weather_context(mapped, weather_df)
    assert stats["matched_rows"] == 1
    assert float(aligned.loc[0, "precipitation"]) == 4.5
    assert pd.isna(aligned.loc[1, "precipitation"])
