"""Deterministic unit tests for M1.3 Geospatial Data Engineering (synthetic test fixtures only)."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import httpx
import numpy as np
import pytest
from shapely.geometry import LineString, Polygon

from urbanpulse.common.config import CityBounds
from urbanpulse.geospatial.elevation import compute_slope_degrees
from urbanpulse.geospatial.h3_index import (
    associate_points_to_h3,
    build_h3_spatial_index,
    generate_h3_grid,
)
from urbanpulse.geospatial.osm import parse_overpass_lines
from urbanpulse.geospatial.validation import validate_and_report_geometries
from urbanpulse.geospatial.wards import ingest_ward_boundaries


def _seed_kolkata(root: Path) -> None:
    cfg = root / "configs" / "cities"
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "kolkata.yaml").write_text(
        """city_id: kolkata
display_name: Kolkata, West Bengal, India
region: West Bengal
country: India
city_role: primary
timezone: Asia/Kolkata
storage_crs: EPSG:4326
metric_crs: EPSG:32645
center:
  latitude: 22.5726
  longitude: 88.3639
bounds:
  min_lat: 22.50
  max_lat: 22.60
  min_lon: 88.30
  max_lon: 88.42
reference_points:
  - name: Test Station
    latitude: 22.55
    longitude: 88.36
    role: monitoring_area
""",
        encoding="utf-8",
    )


def test_validate_and_repair_bowtie_polygon():
    # Self-intersecting bowtie polygon (invalid geometry fixture)
    bowtie = Polygon([(88.34, 22.54), (88.36, 22.56), (88.36, 22.54), (88.34, 22.56)])
    gdf = gpd.GeoDataFrame(
        {
            "ward_id": ["1", "1"],  # duplicate id fixture
            "geometry": [bowtie, None],  # invalid + empty fixture
        },
        crs="EPSG:4326",
    )
    bounds = CityBounds(min_lat=22.4, max_lat=22.72, min_lon=88.2, max_lon=88.5)
    cleaned, report = validate_and_report_geometries(
        gdf,
        dataset_name="test_wards",
        city_id="kolkata",
        source="fixture",
        id_column="ward_id",
        bounds=bounds,
        repair_invalid=True,
    )
    assert len(cleaned) == 2  # nothing silently discarded
    assert report["invalid_geometries_before_repair"] == 1
    assert report["geometries_repaired"] == 1
    assert report["invalid_geometries_after_repair"] == 0
    assert report["empty_geometries"] == 1
    assert report["duplicate_identifiers"] == 1


def test_crs_reprojection_reported():
    poly = Polygon([(640000, 2495000), (641000, 2495000), (641000, 2496000), (640000, 2496000)])
    gdf = gpd.GeoDataFrame({"id": ["a"], "geometry": [poly]}, crs="EPSG:32645")
    out, report = validate_and_report_geometries(
        gdf, dataset_name="proj", city_id="kolkata", source="fixture", expected_crs="EPSG:4326"
    )
    assert report["crs_reprojected"] is True
    assert str(out.crs) == "EPSG:4326"


def test_parse_overpass_lines_extracts_osm_attributes():
    payload = {
        "elements": [
            {
                "type": "way",
                "id": 12345,
                "tags": {"highway": "primary", "name": "Park Street", "lanes": "4"},
                "geometry": [
                    {"lat": 22.551, "lon": 88.352},
                    {"lat": 22.553, "lon": 88.358},
                ],
            },
            {"type": "node", "id": 999},  # ignored
        ]
    }
    gdf = parse_overpass_lines(
        payload, feature_tag="highway", city_id="kolkata", retrieved_at="2025-01-01T00:00:00Z"
    )
    assert len(gdf) == 1
    assert gdf.iloc[0]["osm_id"] == 12345
    assert gdf.iloc[0]["highway_class"] == "primary"
    assert gdf.iloc[0]["name"] == "Park Street"


def test_compute_slope_degrees_flat_and_inclined():
    flat = np.full((5, 5), 10.0)
    assert np.allclose(compute_slope_degrees(flat, 30.0, 30.0), 0.0)

    ramp = np.tile(np.arange(5, dtype=float) * 30.0, (5, 1))
    slope = compute_slope_degrees(ramp, 30.0, 30.0)
    assert np.allclose(slope, 45.0, atol=0.1)


def test_h3_grid_and_point_association():
    grid = generate_h3_grid((22.52, 88.32, 22.58, 88.38), resolution=7)
    assert len(grid) > 0
    assert grid.crs.to_string() == "EPSG:4326"
    pts = associate_points_to_h3([("Victoria", 22.5448, 88.3426)], resolution=8)
    assert len(pts) == 1
    assert isinstance(pts.iloc[0]["h3_index"], str)


def test_wards_and_h3_aggregation_end_to_end(tmp_path: Path):
    _seed_kolkata(tmp_path)
    # Create synthetic 2-ward GeoJSON fixture
    w1 = Polygon([(88.32, 22.52), (88.36, 22.52), (88.36, 22.58), (88.32, 22.58)])
    w2 = Polygon([(88.36, 22.52), (88.40, 22.52), (88.40, 22.58), (88.36, 22.58)])
    wards_gdf = gpd.GeoDataFrame(
        {"WARD": ["101", "102"], "geometry": [w1, w2]}, crs="EPSG:4326"
    )
    raw_geojson = tmp_path / "fixture_wards.geojson"
    wards_gdf.to_file(raw_geojson, driver="GeoJSON")

    res = ingest_ward_boundaries("kolkata", raw_input_path=raw_geojson, root=tmp_path)
    assert res["manifest"]["distinct_wards"] == 2
    assert res["manifest"]["total_area_km2"] > 0

    # Add synthetic road & waterway GeoParquet
    roads_dir = tmp_path / "data" / "processed" / "geospatial" / "roads"
    roads_dir.mkdir(parents=True, exist_ok=True)
    road_gdf = gpd.GeoDataFrame(
        {"osm_id": [1], "highway_class": ["primary"], "geometry": [LineString([(88.33, 22.55), (88.39, 22.55)])]},
        crs="EPSG:4326",
    )
    road_gdf.to_parquet(roads_dir / "kolkata_roads.parquet", index=False)

    ww_dir = tmp_path / "data" / "processed" / "geospatial" / "waterways"
    ww_dir.mkdir(parents=True, exist_ok=True)
    ww_gdf = gpd.GeoDataFrame(
        {"osm_id": [2], "waterway_class": ["canal"], "geometry": [LineString([(88.34, 22.53), (88.34, 22.57)])]},
        crs="EPSG:4326",
    )
    ww_gdf.to_parquet(ww_dir / "kolkata_waterways.parquet", index=False)

    summary = build_h3_spatial_index("kolkata", resolutions=(7, 8), root=tmp_path)
    assert summary["resolutions"]["7"]["cell_count"] > 0
    assert summary["resolutions"]["8"]["cell_count"] > summary["resolutions"]["7"]["cell_count"]
    assert summary["resolutions"]["7"]["total_road_length_km"] > 0
    assert summary["resolutions"]["7"]["total_waterway_length_km"] > 0
    # Ensure pytest recognizes unused imports aren't an issue
    assert pytest is not None and httpx is not None
