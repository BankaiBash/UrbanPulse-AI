"""Integration tests verifying M2.5 geospatial EDA against the real Kolkata warehouse & rasters."""

from __future__ import annotations

import json

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from rasterio.mask import mask as rasterio_mask
from shapely.geometry import mapping

from urbanpulse.common.config import get_paths
from urbanpulse.common.provenance import DataType
from urbanpulse.eda import (
    DatasetScope,
    analyze_h3_grid,
    analyze_kolkata_wards,
    analyze_spatial_relationships,
    audit_spatial_dataset,
    compare_h3_resolutions,
    compute_morans_i,
)


def test_real_warehouse_spatial_validation_wards_and_h3_intersections():
    v_wards = audit_spatial_dataset(DatasetScope.WARDS)
    assert v_wards.provenance.data_type == DataType.REAL_OBSERVED
    assert v_wards.feature_count == 141
    assert v_wards.crs_epsg == "EPSG:4326"
    assert v_wards.crs_is_expected is True
    assert v_wards.valid_geometry_count == 141
    assert v_wards.invalid_geometry_count == 0
    assert v_wards.repaired_geometry_count == 1
    assert v_wards.total_area_km2 == pytest.approx(186.573, abs=0.5)
    json.loads(v_wards.model_dump_json())

    v_h7 = audit_spatial_dataset(DatasetScope.H3_RES7)
    assert v_h7.feature_count == 195
    assert v_h7.valid_geometry_count == 195
    assert "road_length_km" in v_h7.unavailable_columns
    assert "waterway_length_km" in v_h7.unavailable_columns
    assert v_h7.intersection_integrity is not None
    assert v_h7.intersection_integrity["intersection_rows"] == 340
    assert v_h7.intersection_integrity["is_consistent"] is True

    v_h8 = audit_spatial_dataset(DatasetScope.H3_RES8)
    assert v_h8.feature_count == 1365
    assert v_h8.valid_geometry_count == 1365
    assert "road_length_km" in v_h8.unavailable_columns
    assert "waterway_length_km" in v_h8.unavailable_columns
    assert v_h8.intersection_integrity is not None
    assert v_h8.intersection_integrity["intersection_rows"] == 815
    assert v_h8.intersection_integrity["is_consistent"] is True


def test_real_kolkata_wards_terrain_matches_independent_rasterio_mask():
    summary = analyze_kolkata_wards()
    assert summary.ward_count == 141
    assert summary.total_area_km2 == pytest.approx(186.573, abs=0.2)
    assert summary.elevation_available_wards == 141
    assert summary.elevation_coverage_pct == 100.0
    assert summary.slope_available_wards == 141
    assert summary.slope_coverage_pct == 100.0
    assert summary.elevation_mean_stats is not None
    assert summary.slope_mean_stats is not None
    assert "osm_roads" in summary.unavailable_domains
    assert "ward_level_weather" in summary.unavailable_domains

    # Independent cross-check of first ward's Copernicus DEM elevation via rasterio.mask
    paths = get_paths()
    wards_gdf = gpd.read_parquet(paths.data_processed / "geospatial" / "wards" / "kolkata_wards.parquet")
    first_row = wards_gdf.iloc[0]
    first_wid = str(first_row["ward_id"])
    elev_tif = paths.data_raw / "geospatial" / "elevation" / "kolkata_copernicus_glo30_clipped.tif"
    with rasterio.open(elev_tif) as src:
        data, _ = rasterio_mask(src, [mapping(first_row.geometry)], crop=True, filled=False)
        vals = np.asarray(data[0].compressed(), dtype=np.float64)
        vals = vals[np.isfinite(vals)]
        exp_mean = float(np.mean(vals))
        exp_median = float(np.median(vals))

    rec = next(r for r in summary.records if r.ward_id == first_wid)
    assert rec.elevation_mean_m == pytest.approx(exp_mean, abs=1e-2)
    assert rec.elevation_median_m == pytest.approx(exp_median, abs=1e-2)
    json.loads(summary.model_dump_json())


def test_real_h3_comparison_morans_i_and_spatial_relationships():
    comp = compare_h3_resolutions()
    assert comp.res7.cell_count == 195
    assert comp.res8.cell_count == 1365
    assert comp.cell_count_ratio_r8_to_r7 == pytest.approx(7.0, abs=0.05)
    assert comp.res7.multi_ward_cells == 46
    assert comp.res8.multi_ward_cells == 215
    assert comp.res7.road_length_null_cells == 195
    assert comp.res8.road_length_null_cells == 1365
    assert comp.res8.waterway_length_null_cells == 1365
    json.loads(comp.model_dump_json())

    # Global Moran's I on wards (Queen contiguity) and H3 Res 7 & 8 (k=1 ring)
    m_ward_elev = compute_morans_i(DatasetScope.WARDS, "elevation_mean_m", permutations=199, random_seed=42)
    assert m_ward_elev.computed is True
    assert m_ward_elev.weights_type == "queen_contiguity"
    assert m_ward_elev.valid_units == 141
    assert m_ward_elev.morans_i is not None and m_ward_elev.morans_i > 0.30
    assert m_ward_elev.clustering_pattern == "CLUSTERED"
    json.loads(m_ward_elev.model_dump_json())

    m_h8_elev = compute_morans_i(DatasetScope.H3_RES8, "elevation_mean_m", permutations=199, random_seed=42)
    assert m_h8_elev.computed is True
    assert m_h8_elev.weights_type == "h3_k1_ring"
    assert m_h8_elev.valid_units == 1365
    assert m_h8_elev.morans_i is not None and m_h8_elev.morans_i > 0.50
    assert m_h8_elev.clustering_pattern == "CLUSTERED"
    json.loads(m_h8_elev.model_dump_json())

    # Unavailable NULL OSM column MUST suppress Moran's I cleanly (never 0.0!)
    m_road = compute_morans_i(DatasetScope.H3_RES8, "road_length_km", permutations=99)
    assert m_road.computed is False
    assert m_road.valid_units == 0
    assert m_road.morans_i is None

    # Spatial relationships on wards and H3 Res 8
    rel_w = analyze_spatial_relationships(DatasetScope.WARDS)
    assert len(rel_w.relationships) == 4
    assert all(item.valid_pairs == 141 for item in rel_w.relationships)
    json.loads(rel_w.model_dump_json())

    rel_h8 = analyze_spatial_relationships(DatasetScope.H3_RES8)
    assert len(rel_h8.relationships) == 4
    assert all(item.valid_pairs == 1365 for item in rel_h8.relationships)
    json.loads(rel_h8.model_dump_json())

    # Verify standalone analyze_h3_grid matches compare_h3_resolutions
    h7 = analyze_h3_grid(7)
    assert h7.cell_count == comp.res7.cell_count
