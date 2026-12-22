"""Deterministic unit tests for M2.5 geospatial EDA (synthetic geometries and arrays only)."""

from __future__ import annotations

import json

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import MultiPolygon, Polygon, box

from urbanpulse.common.provenance import DataType
from urbanpulse.eda import (
    DatasetProvenance,
    DatasetScope,
    InvalidColumnError,
    UnsupportedScopeError,
    analyze_h3_from_geodataframe,
    analyze_spatial_relationships_from_frame,
    analyze_wards_from_geodataframe,
    audit_h3_ward_intersections,
    audit_spatial_dataset,
    build_h3_neighbor_weights,
    build_queen_weights,
    compute_morans_i_from_geodataframe,
    validate_geodataframe,
)


def _prov(scope: DatasetScope = DatasetScope.WARDS, n: int = 10) -> DatasetProvenance:
    return DatasetProvenance(
        dataset_id="synthetic_spatial_fixture",
        dataset_scope=scope,
        warehouse_view="synthetic_spatial_view",
        data_type=DataType.REAL_OBSERVED,
        availability_status="AVAILABLE",
        source="Synthetic Deterministic Geometry Test",
        row_count=n,
    )


def _grid_gdf(rows: int, cols: int, values: list[float]) -> gpd.GeoDataFrame:
    """Create a synthetic rows x cols grid of touching 0.01° squares around Kolkata."""
    polys = []
    ids = []
    for r in range(rows):
        for c in range(cols):
            x0 = 88.30 + c * 0.01
            y0 = 22.50 + r * 0.01
            polys.append(box(x0, y0, x0 + 0.01, y0 + 0.01))
            ids.append(f"cell_{r}_{c}")
    return gpd.GeoDataFrame(
        {"unit_id": ids, "val": values},
        geometry=polys,
        crs="EPSG:4326",
    )


def test_validate_geodataframe_invalid_duplicates_crs_and_multipolygon():
    valid_poly = box(88.30, 22.50, 88.31, 22.51)
    dup_poly = box(88.30, 22.50, 88.31, 22.51)
    multi_poly = MultiPolygon([box(88.32, 22.50, 88.33, 22.51), box(88.34, 22.50, 88.35, 22.51)])
    # Self-intersecting bowtie polygon -> invalid geometry (must NOT be silently discarded!)
    bowtie = Polygon([(88.36, 22.50), (88.37, 22.51), (88.37, 22.50), (88.36, 22.51)])
    empty_poly = Polygon()

    gdf = gpd.GeoDataFrame(
        {
            "ward_id": ["w1", "w2", "w3", "w4", "w5", "w6"],
            "road_length_km": [np.nan] * 6,
            "was_geometry_repaired": [True, False, False, False, False, False],
        },
        geometry=[valid_poly, dup_poly, multi_poly, bowtie, empty_poly, None],
        crs="EPSG:4326",
    )

    rep = validate_geodataframe(gdf, provenance=_prov(n=6), id_col="ward_id")
    assert rep.feature_count == 6
    assert rep.crs_epsg == "EPSG:4326"
    assert rep.crs_is_expected is True
    assert rep.valid_geometry_count == 3
    assert rep.invalid_geometry_count == 1
    assert rep.invalid_feature_ids == ["w4"]
    assert rep.empty_geometry_count == 1
    assert rep.null_geometry_count == 1
    assert rep.duplicate_geometry_count == 1
    assert rep.repaired_geometry_count == 1
    assert rep.geometry_types.get("Polygon") == 4
    assert rep.geometry_types.get("MultiPolygon") == 1
    assert rep.total_area_km2 is not None and rep.total_area_km2 > 0
    assert "road_length_km" in rep.unavailable_columns
    codes = {d.code for d in rep.diagnostics}
    assert "INVALID_GEOMETRIES_DETECTED" in codes
    assert "DUPLICATE_GEOMETRIES_DETECTED" in codes
    assert "UNAVAILABLE_SPATIAL_ATTRIBUTES" in codes
    json.loads(rep.model_dump_json())

    # Missing CRS and unexpected CRS warnings
    no_crs = gpd.GeoDataFrame({"ward_id": ["a"]}, geometry=[valid_poly], crs=None)
    rep_no_crs = validate_geodataframe(no_crs, provenance=_prov(n=1), id_col="ward_id")
    assert rep_no_crs.crs_is_expected is False
    assert rep_no_crs.total_area_km2 is None
    assert any(d.code == "MISSING_CRS" for d in rep_no_crs.diagnostics)

    utm_gdf = gpd.GeoDataFrame({"ward_id": ["a"]}, geometry=[valid_poly], crs="EPSG:4326").to_crs("EPSG:32645")
    rep_utm = validate_geodataframe(utm_gdf, provenance=_prov(n=1), id_col="ward_id")
    assert rep_utm.crs_epsg == "EPSG:32645"
    assert rep_utm.crs_is_expected is False
    assert any(d.code == "UNEXPECTED_CRS" for d in rep_utm.diagnostics)


def test_ward_analysis_metric_area_and_missing_terrain_preservation():
    # Two valid squares around Kolkata: one with terrain, one without terrain (NULL preserved!)
    gdf = gpd.GeoDataFrame(
        {
            "ward_id": ["001", "002"],
            "elevation_mean_m": [8.5, np.nan],
            "elevation_median_m": [8.2, np.nan],
            "slope_mean_deg": [1.8, np.nan],
        },
        geometry=[box(88.30, 22.50, 88.31, 22.51), box(88.31, 22.50, 88.32, 22.51)],
        crs="EPSG:4326",
    )
    expected_area_sum = float(gdf.to_crs("EPSG:32645").geometry.area.sum() / 1_000_000.0)

    res = analyze_wards_from_geodataframe(gdf, provenance=_prov(DatasetScope.WARDS, n=2))
    assert res.ward_count == 2
    assert res.total_area_km2 == pytest.approx(expected_area_sum, abs=1e-2)
    assert res.elevation_available_wards == 1
    assert res.elevation_coverage_pct == 50.0
    assert res.records[0].terrain_data_available is True
    assert res.records[1].terrain_data_available is False
    assert res.records[1].elevation_mean_m is None
    assert res.records[1].slope_mean_deg is None
    assert any(d.code == "PARTIAL_OR_MISSING_TERRAIN_COVERAGE" for d in res.diagnostics)
    assert any(d.code == "COPERNICUS_DSM_CAVEAT" for d in res.diagnostics)
    json.loads(res.model_dump_json())


def test_h3_summary_and_intersection_integrity_preserve_null_osm():
    h3_df = pd.DataFrame(
        {
            "h3_index": ["c1", "c2", "c3", "c4"],
            "cell_area_km2": [0.74, 0.74, 0.74, 0.74],
            "ward_count": [0, 1, 2, 3],
            "elevation_mean_m": [5.0, 6.0, 7.0, np.nan],
            "slope_mean_deg": [1.0, 1.5, 2.0, np.nan],
            "road_length_km": [np.nan, np.nan, np.nan, np.nan],
            "waterway_length_km": [np.nan, np.nan, np.nan, np.nan],
        }
    )
    inter_good = pd.DataFrame(
        {
            "h3_index": ["c2", "c3", "c3", "c4", "c4", "c4"],
            "ward_id": ["w1", "w1", "w2", "w1", "w2", "w3"],
            "cell_overlap_pct": [100.0, 60.0, 40.0, 50.0, 30.0, 20.0],
        }
    )
    audit_ok = audit_h3_ward_intersections(h3_df, inter_good, valid_ward_ids={"w1", "w2", "w3"})
    assert audit_ok["is_consistent"] is True
    assert audit_ok["orphan_cell_refs"] == 0
    assert audit_ok["orphan_ward_refs"] == 0

    # Orphan ward & invalid overlap pct should be caught
    inter_bad = pd.DataFrame(
        {"h3_index": ["c2", "orphan_cell"], "ward_id": ["w1", "w999"], "cell_overlap_pct": [150.0, 20.0]}
    )
    audit_bad = audit_h3_ward_intersections(h3_df, inter_bad, valid_ward_ids={"w1", "w2", "w3"})
    assert audit_bad["is_consistent"] is False
    assert audit_bad["orphan_cell_refs"] == 1
    assert audit_bad["orphan_ward_refs"] == 1
    assert audit_bad["overlap_pct_out_of_range"] == 1

    summary = analyze_h3_from_geodataframe(
        h3_df, provenance=_prov(DatasetScope.H3_RES8, n=4), resolution=8, intersection_row_count=6
    )
    assert summary.cell_count == 4
    assert summary.zero_ward_cells == 1
    assert summary.single_ward_cells == 1
    assert summary.multi_ward_cells == 2
    assert summary.multi_ward_pct_of_intersecting == pytest.approx(66.67, abs=0.01)
    assert summary.elevation_valid_cells == 3
    assert summary.elevation_missing_cells == 1
    assert summary.road_length_null_cells == 4
    assert summary.waterway_length_null_cells == 4
    assert any(d.code == "OSM_ATTRIBUTES_UNAVAILABLE_NULL" for d in summary.diagnostics)
    json.loads(summary.model_dump_json())


def test_morans_i_clustered_dispersed_exact_formula_and_reproducibility():
    # 1. Strongly clustered 4x4 grid: left 2 cols = 0.0, right 2 cols = 10.0
    clustered_vals = [0.0 if c < 2 else 10.0 for _ in range(4) for c in range(4)]
    gdf_clust = _grid_gdf(4, 4, clustered_vals)

    res1 = compute_morans_i_from_geodataframe(
        gdf_clust, "val", provenance=_prov(n=16), permutations=499, random_seed=123
    )
    res2 = compute_morans_i_from_geodataframe(
        gdf_clust, "val", provenance=_prov(n=16), permutations=499, random_seed=123
    )
    # Exact reproducibility check
    assert res1.computed is True
    assert res1.morans_i == res2.morans_i
    assert res1.pseudo_p_value == res2.pseudo_p_value
    assert res1.z_score_perm == res2.z_score_perm
    assert res1.clustering_pattern == "CLUSTERED"
    assert res1.morans_i is not None and res1.morans_i > 0.50
    assert res1.pseudo_p_value is not None and res1.pseudo_p_value < 0.01

    # Independent dense-matrix verification of Global Moran's I
    nbrs = build_queen_weights(gdf_clust)
    n = 16
    w_mat = np.zeros((n, n), dtype=np.float64)
    for i, js in nbrs.items():
        for j in js:
            w_mat[i, j] = 1.0 / len(js)
    z = np.asarray(clustered_vals, dtype=np.float64) - np.mean(clustered_vals)
    expected_i_dense = (n / float(w_mat.sum())) * float(z @ w_mat @ z) / float(z @ z)
    assert res1.morans_i == pytest.approx(expected_i_dense, abs=1e-5)

    # 2. Perfect alternating 1x10 strip [0, 10, 0, 10, ...]: every neighbor has exact opposite sign => Moran's I == -1.0!
    strip_vals = [0.0 if c % 2 == 0 else 10.0 for c in range(10)]
    gdf_disp = _grid_gdf(1, 10, strip_vals)
    res_disp = compute_morans_i_from_geodataframe(
        gdf_disp, "val", provenance=_prov(n=10), permutations=499, random_seed=42
    )
    assert res_disp.computed is True
    assert res_disp.morans_i == pytest.approx(-1.0, abs=1e-6)
    assert res_disp.clustering_pattern == "DISPERSED"
    assert res_disp.pseudo_p_value is not None and res_disp.pseudo_p_value <= 0.025

    # 3. H3 k=1 ring weights around Kolkata center with monotonic latitude gradient -> positive clustering
    center_cell = h3.latlng_to_cell(22.5726, 88.3639, 8)
    ring_cells = sorted(h3.grid_disk(center_cell, 2))  # 19 cells
    lats = [h3.cell_to_latlng(c)[0] for c in ring_cells]
    h3_gdf = gpd.GeoDataFrame(
        {"h3_index": ring_cells, "elev": lats},
        geometry=[box(0, 0, 1, 1) for _ in ring_cells],
        crs="EPSG:4326",
    )
    assert len(build_h3_neighbor_weights(ring_cells)[ring_cells.index(center_cell)]) == 6
    res_h3 = compute_morans_i_from_geodataframe(
        h3_gdf,
        "elev",
        provenance=_prov(DatasetScope.H3_RES8, n=len(ring_cells)),
        weights_type="h3_k1_ring",
        permutations=499,
        random_seed=42,
    )
    assert res_h3.computed is True
    assert res_h3.isolated_units == 0
    assert res_h3.morans_i is not None and res_h3.morans_i > 0.50
    assert res_h3.clustering_pattern == "CLUSTERED"


def test_morans_i_isolated_units_constant_low_coverage_and_empty_guards():
    # Add 1 far-away isolated island polygon to a 2x4 grid
    vals = [1.0, 1.0, 10.0, 10.0, 1.0, 1.0, 10.0, 10.0]
    gdf = _grid_gdf(2, 4, vals)
    island = gpd.GeoDataFrame(
        {"unit_id": ["island"], "val": [50.0]},
        geometry=[box(90.0, 24.0, 90.01, 24.01)],
        crs="EPSG:4326",
    )
    gdf_iso = pd.concat([gdf, island], ignore_index=True)
    res_iso = compute_morans_i_from_geodataframe(
        gpd.GeoDataFrame(gdf_iso, crs="EPSG:4326"),
        "val",
        provenance=_prov(n=9),
        permutations=199,
    )
    assert res_iso.computed is True
    assert res_iso.connected_units == 8
    assert res_iso.isolated_units == 1
    assert any(d.code == "ISOLATED_SPATIAL_UNITS" for d in res_iso.diagnostics)

    # Constant variable -> suppressed cleanly
    gdf_const = _grid_gdf(3, 3, [5.0] * 9)
    res_const = compute_morans_i_from_geodataframe(gdf_const, "val", provenance=_prov(n=9))
    assert res_const.computed is False
    assert res_const.morans_i is None
    assert any(d.code == "CONSTANT_SPATIAL_VARIABLE" for d in res_const.diagnostics)

    # Insufficient spatial coverage (< 50% valid) -> suppressed cleanly
    gdf_sparse = _grid_gdf(3, 3, [1.0, 2.0, 3.0, np.nan, np.nan, np.nan, np.nan, np.nan, np.nan])
    res_sparse = compute_morans_i_from_geodataframe(gdf_sparse, "val", provenance=_prov(n=9))
    assert res_sparse.computed is False
    assert res_sparse.coverage_pct == pytest.approx(33.33, abs=0.01)
    assert any(d.code == "MORANS_I_SUPPRESSED" for d in res_sparse.diagnostics)

    # Empty GeoDataFrame -> suppressed cleanly
    empty_gdf = gpd.GeoDataFrame({"unit_id": [], "val": []}, geometry=[], crs="EPSG:4326")
    res_empty = compute_morans_i_from_geodataframe(empty_gdf, "val", provenance=_prov(n=0))
    assert res_empty.computed is False
    json.loads(res_empty.model_dump_json())

    # Unknown variable raises InvalidColumnError; non-spatial scope raises UnsupportedScopeError
    with pytest.raises(InvalidColumnError):
        compute_morans_i_from_geodataframe(gdf_const, "missing_col", provenance=_prov(n=9))
    with pytest.raises(UnsupportedScopeError):
        audit_spatial_dataset(DatasetScope.PILOT_JAN_2025)


def test_spatial_relationships_preserves_null_osm_and_computes_correlations():
    df = pd.DataFrame(
        {
            "elevation_mean_m": [4.0, 5.0, 6.0, 7.0, 8.0, np.nan],
            "slope_mean_deg": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            "road_length_km": [np.nan] * 6,
        }
    )
    res = analyze_spatial_relationships_from_frame(
        df,
        [("elevation_mean_m", "slope_mean_deg"), ("elevation_mean_m", "road_length_km")],
        provenance=_prov(DatasetScope.H3_RES8, n=6),
    )
    assert len(res.relationships) == 2
    r_ok, r_null = res.relationships
    assert r_ok.valid_pairs == 5
    assert r_ok.dropped_missing_pairs == 1
    assert r_ok.pearson_r == pytest.approx(1.0, abs=1e-6)
    assert r_ok.spearman_rho == pytest.approx(1.0, abs=1e-6)
    assert r_null.valid_pairs == 0
    assert r_null.pearson_r is None
    assert r_null.spearman_rho is None
    json.loads(res.model_dump_json())
