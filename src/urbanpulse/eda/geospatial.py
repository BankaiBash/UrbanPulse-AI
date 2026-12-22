"""M2.5 — Geospatial exploratory data intelligence: validation, ward/H3 summaries, Moran's I & spatial correlations."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import rasterio
from rasterio.mask import mask as rasterio_mask
from scipy import stats
from shapely.geometry import mapping

from urbanpulse.common.config import get_paths
from urbanpulse.eda.data_loader import load_scope_dataset
from urbanpulse.eda.models import (
    DatasetProvenance,
    DatasetScope,
    DescriptiveStats,
    DiagnosticMessage,
    H3ResolutionComparisonResult,
    H3SpatialSummaryResult,
    MoransIResult,
    SpatialRelationshipItem,
    SpatialRelationshipsResult,
    SpatialValidationReport,
    WardSpatialSummaryResult,
    WardTerrainRecord,
)
from urbanpulse.eda.statistics import compute_descriptive_stats
from urbanpulse.eda.validation import (
    InvalidColumnError,
    UnsupportedScopeError,
    is_constant_series,
    safe_float,
    validate_numeric_series,
)

DEFAULT_GEOGRAPHIC_CRS = "EPSG:4326"
KOLKATA_METRIC_CRS = "EPSG:32645"

SPATIAL_SCOPES: frozenset[DatasetScope] = frozenset(
    {DatasetScope.WARDS, DatasetScope.H3_RES7, DatasetScope.H3_RES8}
)

COPERNICUS_DSM_NOTE = (
    "Copernicus GLO-30 is a Digital Surface Model (DSM) capturing rooftops, bridges, and tree "
    "canopy rather than a bare-earth Digital Terrain Model (DTM); dense central wards may exhibit "
    "elevated apparent surface heights."
)


def _resolve_spatial_geoparquet(scope: DatasetScope, root: Path | None = None) -> Path:
    paths = get_paths(root)
    if scope == DatasetScope.WARDS:
        return paths.data_processed / "geospatial" / "wards" / "kolkata_wards.parquet"
    if scope == DatasetScope.H3_RES7:
        return paths.data_curated / "geospatial" / "kolkata_h3_res7.parquet"
    if scope == DatasetScope.H3_RES8:
        return paths.data_curated / "geospatial" / "kolkata_h3_res8.parquet"
    raise UnsupportedScopeError(
        f"Scope '{scope.value}' is not a spatial scope; supported: wards, h3_res7, h3_res8."
    )


def _load_spatial_geodataframe(
    scope: str | DatasetScope,
    *,
    root: Path | None = None,
) -> tuple[gpd.GeoDataFrame, DatasetProvenance]:
    """Load real spatial GeoDataFrame paired with authoritative read-only DuckDB provenance."""
    loaded = load_scope_dataset(scope, exclude_geometry=True, root=root)
    validated_scope = loaded.provenance.dataset_scope
    if validated_scope not in SPATIAL_SCOPES:
        raise UnsupportedScopeError(
            f"Scope '{validated_scope.value}' is not a spatial scope; supported: wards, h3_res7, h3_res8."
        )
    geo_path = _resolve_spatial_geoparquet(validated_scope, root=root)
    if not geo_path.exists():
        raise FileNotFoundError(f"Spatial GeoParquet not found: {geo_path}")
    gdf = gpd.read_parquet(geo_path)
    return gdf, loaded.provenance


def _load_h3_ward_intersections(
    resolution: int,
    *,
    root: Path | None = None,
) -> pd.DataFrame:
    if resolution not in {7, 8}:
        raise ValueError("H3 resolution must be 7 or 8.")
    view = f"v_kolkata_h3_res{resolution}_wards"
    db_path = get_paths(root).warehouse_db
    with duckdb.connect(str(db_path), read_only=True) as con:
        return con.execute(f'SELECT * FROM "{view}"').df()


def _crs_epsg_label(crs: Any) -> str | None:
    if crs is None:
        return None
    epsg = crs.to_epsg()
    if epsg is not None:
        return f"EPSG:{epsg}"
    return str(crs)


def _compute_metric_areas_km2(
    gdf: gpd.GeoDataFrame,
    metric_crs: str = KOLKATA_METRIC_CRS,
) -> pd.Series | None:
    """Compute metric polygon areas in km² without discarding invalid/empty rows."""
    if gdf.empty:
        return pd.Series([], dtype=np.float64, index=gdf.index)
    if gdf.crs is None:
        return None

    non_null = pd.Series(gdf.geometry.to_numpy(), index=gdf.index).notna()
    valid_mask = non_null & (~gdf.geometry.is_empty) & gdf.geometry.is_valid
    areas = pd.Series(np.nan, index=gdf.index, dtype=np.float64)
    if not bool(valid_mask.any()):
        return areas

    sub = gdf.loc[valid_mask]
    projected = sub.to_crs(metric_crs) if sub.crs.is_geographic else sub
    areas.loc[valid_mask] = projected.geometry.area.to_numpy(dtype=np.float64) / 1_000_000.0
    return areas


# ---------------------------------------------------------------------------
# 1. Spatial Data Validation
# ---------------------------------------------------------------------------


def audit_h3_ward_intersections(
    h3_gdf: pd.DataFrame,
    intersections_df: pd.DataFrame,
    *,
    valid_ward_ids: set[str] | None = None,
) -> dict[str, int | float | bool]:
    """Audit referential integrity and overlap-percentage bounds of H3–ward intersections."""
    cell_ids = set(h3_gdf["h3_index"].astype(str)) if "h3_index" in h3_gdf.columns else set()
    inter_cells = (
        set(intersections_df["h3_index"].astype(str))
        if "h3_index" in intersections_df.columns
        else set()
    )
    inter_wards = (
        set(intersections_df["ward_id"].astype(str))
        if "ward_id" in intersections_df.columns
        else set()
    )
    orphan_cells = len(inter_cells - cell_ids)
    orphan_wards = len(inter_wards - valid_ward_ids) if valid_ward_ids is not None else 0

    out_of_range = 0
    if "cell_overlap_pct" in intersections_df.columns and not intersections_df.empty:
        pct = pd.to_numeric(intersections_df["cell_overlap_pct"], errors="coerce")
        out_of_range = int(((pct < 0.0) | (pct > 100.05) | pct.isna()).sum())

    ward_count_mismatch = 0
    if "ward_count" in h3_gdf.columns and "h3_index" in intersections_df.columns:
        actual_counts = intersections_df.groupby(intersections_df["h3_index"].astype(str)).size()
        for cid, reported in zip(
            h3_gdf["h3_index"].astype(str), h3_gdf["ward_count"].fillna(0).astype(int), strict=False
        ):
            if int(actual_counts.get(cid, 0)) != int(reported):
                ward_count_mismatch += 1

    is_consistent = (
        orphan_cells == 0
        and orphan_wards == 0
        and out_of_range == 0
        and ward_count_mismatch == 0
    )
    return {
        "intersection_rows": int(len(intersections_df)),
        "unique_cells_in_intersections": int(len(inter_cells)),
        "unique_wards_in_intersections": int(len(inter_wards)),
        "orphan_cell_refs": int(orphan_cells),
        "orphan_ward_refs": int(orphan_wards),
        "overlap_pct_out_of_range": int(out_of_range),
        "ward_count_mismatches": int(ward_count_mismatch),
        "is_consistent": bool(is_consistent),
    }


def validate_geodataframe(
    gdf: gpd.GeoDataFrame,
    *,
    provenance: DatasetProvenance,
    id_col: str | None = None,
    expected_crs: str = DEFAULT_GEOGRAPHIC_CRS,
    intersections_df: pd.DataFrame | None = None,
    valid_ward_ids: set[str] | None = None,
) -> SpatialValidationReport:
    """Validate geometry integrity, CRS, duplicates, area bounds, and missingness without discarding invalid rows."""
    diagnostics: list[DiagnosticMessage] = []
    n_features = int(len(gdf))
    crs_label = _crs_epsg_label(gdf.crs)
    crs_ok = crs_label == expected_crs

    if crs_label is None:
        diagnostics.append(
            DiagnosticMessage(
                code="MISSING_CRS",
                severity="warning",
                message=f"GeoDataFrame has no CRS defined (expected {expected_crs}).",
            )
        )
    elif not crs_ok:
        diagnostics.append(
            DiagnosticMessage(
                code="UNEXPECTED_CRS",
                severity="warning",
                message=f"Detected CRS '{crs_label}' instead of expected '{expected_crs}'.",
            )
        )

    if n_features == 0:
        diagnostics.append(
            DiagnosticMessage(
                code="EMPTY_SPATIAL_DATASET",
                severity="warning",
                message="Spatial dataset contains 0 features.",
            )
        )
        return SpatialValidationReport(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            feature_count=0,
            crs_epsg=crs_label,
            expected_crs=expected_crs,
            crs_is_expected=crs_ok,
            diagnostics=diagnostics,
        )

    geom = gdf.geometry
    null_mask = pd.Series(geom.to_numpy(), index=gdf.index).isna()
    empty_mask = (~null_mask) & geom.is_empty
    valid_mask = (~null_mask) & (~empty_mask) & geom.is_valid
    invalid_mask = (~null_mask) & (~empty_mask) & (~geom.is_valid)

    null_count = int(null_mask.sum())
    empty_count = int(empty_mask.sum())
    valid_count = int(valid_mask.sum())
    invalid_count = int(invalid_mask.sum())

    if id_col and id_col in gdf.columns:
        invalid_ids = [str(v) for v in gdf.loc[invalid_mask, id_col].head(50).tolist()]
    else:
        invalid_ids = [str(idx) for idx in gdf.index[invalid_mask][:50].tolist()]

    if invalid_count > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="INVALID_GEOMETRIES_DETECTED",
                severity="warning",
                message=(
                    f"Detected {invalid_count:,} invalid geometry feature(s); "
                    "preserved transparently without silent deletion or silent repair."
                ),
            )
        )
    if null_count > 0 or empty_count > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="NULL_OR_EMPTY_GEOMETRIES",
                severity="warning",
                message=f"Detected {null_count:,} null and {empty_count:,} empty geometry feature(s).",
            )
        )

    non_null_geoms = geom.loc[~null_mask]
    geom_types = {str(k): int(v) for k, v in non_null_geoms.geom_type.value_counts().items()}

    # Canonical WKB duplicate detection on non-null non-empty geometries
    dup_geom_count = 0
    candidate_geoms = geom.loc[(~null_mask) & (~empty_mask)]
    if not candidate_geoms.empty:
        canonical_wkb = candidate_geoms.apply(lambda g: g.normalize().wkb if g.is_valid else g.wkb)
        dup_geom_count = int(canonical_wkb.duplicated().sum())
        if dup_geom_count > 0:
            diagnostics.append(
                DiagnosticMessage(
                    code="DUPLICATE_GEOMETRIES_DETECTED",
                    severity="warning",
                    message=f"Detected {dup_geom_count:,} duplicate geometry record(s).",
                )
            )

    repaired_count = (
        int(gdf["was_geometry_repaired"].fillna(False).astype(bool).sum())
        if "was_geometry_repaired" in gdf.columns
        else 0
    )
    if repaired_count > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="HISTORICAL_GEOMETRY_REPAIRS",
                severity="info",
                message=(
                    f"{repaired_count:,} geometry feature(s) carry provenance flag "
                    "'was_geometry_repaired=True' from M1.3 ingestion."
                ),
            )
        )

    # Metric areas (km²) and WGS84 bbox
    areas = _compute_metric_areas_km2(gdf)
    total_area: float | None = None
    min_area: float | None = None
    max_area: float | None = None
    if areas is not None:
        finite_areas = areas.dropna().to_numpy(dtype=np.float64)
        if finite_areas.size > 0:
            total_area = safe_float(float(np.sum(finite_areas)), digits=3)
            min_area = safe_float(float(np.min(finite_areas)), digits=4)
            max_area = safe_float(float(np.max(finite_areas)), digits=4)

    bbox_dict: dict[str, float] | None = None
    if valid_count > 0:
        sub_valid = gdf.loc[valid_mask]
        b_gdf = sub_valid.to_crs(DEFAULT_GEOGRAPHIC_CRS) if sub_valid.crs is not None else sub_valid
        minx, miny, maxx, maxy = b_gdf.total_bounds
        bbox_dict = {
            "min_lon": round(float(minx), 6),
            "min_lat": round(float(miny), 6),
            "max_lon": round(float(maxx), 6),
            "max_lat": round(float(maxy), 6),
        }

    # Column missingness & unavailable (100% NULL) attribute reporting
    non_geom_cols = [str(c) for c in gdf.columns if c != gdf.geometry.name]
    missing_counts = {c: int(gdf[c].isna().sum()) for c in non_geom_cols}
    unavailable_cols = [c for c, cnt in missing_counts.items() if cnt == n_features]
    if unavailable_cols:
        diagnostics.append(
            DiagnosticMessage(
                code="UNAVAILABLE_SPATIAL_ATTRIBUTES",
                severity="info",
                message=(
                    f"Columns {unavailable_cols} are 100% NULL (unavailable upstream data preserved honestly as NULL)."
                ),
            )
        )

    inter_integrity: dict[str, int | float | bool] | None = None
    if intersections_df is not None:
        inter_integrity = audit_h3_ward_intersections(
            gdf, intersections_df, valid_ward_ids=valid_ward_ids
        )
        if not inter_integrity["is_consistent"]:
            diagnostics.append(
                DiagnosticMessage(
                    code="INTERSECTION_INTEGRITY_WARNING",
                    severity="warning",
                    message=f"H3–ward intersection audit flagged inconsistencies: {inter_integrity}.",
                )
            )

    return SpatialValidationReport(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        feature_count=n_features,
        crs_epsg=crs_label,
        expected_crs=expected_crs,
        crs_is_expected=crs_ok,
        geometry_types=geom_types,
        valid_geometry_count=valid_count,
        invalid_geometry_count=invalid_count,
        empty_geometry_count=empty_count,
        null_geometry_count=null_count,
        invalid_feature_ids=invalid_ids,
        duplicate_geometry_count=dup_geom_count,
        repaired_geometry_count=repaired_count,
        total_area_km2=total_area,
        min_area_km2=min_area,
        max_area_km2=max_area,
        bbox=bbox_dict,
        intersection_integrity=inter_integrity,
        column_missing_counts=missing_counts,
        unavailable_columns=unavailable_cols,
        diagnostics=diagnostics,
    )


def audit_spatial_dataset(
    scope: str | DatasetScope,
    *,
    root: Path | None = None,
) -> SpatialValidationReport:
    """Validate a real Kolkata spatial dataset (wards, h3_res7, or h3_res8)."""
    gdf, prov = _load_spatial_geodataframe(scope, root=root)
    id_col = "ward_id" if prov.dataset_scope == DatasetScope.WARDS else "h3_index"
    inter_df: pd.DataFrame | None = None
    valid_ward_ids: set[str] | None = None
    if prov.dataset_scope in {DatasetScope.H3_RES7, DatasetScope.H3_RES8}:
        res = 7 if prov.dataset_scope == DatasetScope.H3_RES7 else 8
        inter_df = _load_h3_ward_intersections(res, root=root)
        wards_loaded = load_scope_dataset(DatasetScope.WARDS, columns=["ward_id"], root=root)
        valid_ward_ids = set(wards_loaded.df["ward_id"].astype(str))
    return validate_geodataframe(
        gdf,
        provenance=prov,
        id_col=id_col,
        intersections_df=inter_df,
        valid_ward_ids=valid_ward_ids,
    )


# ---------------------------------------------------------------------------
# 2. Ward-Level Spatial & Raster Zonal Analysis
# ---------------------------------------------------------------------------


def _zonal_stats_for_geometry(
    src: rasterio.DatasetReader,
    geom: Any,
) -> dict[str, float | int | None]:
    """Compute exact raster zonal summary and valid-pixel coverage for one polygon."""
    if geom is None or geom.is_empty or not geom.is_valid:
        return {
            "mean": None,
            "median": None,
            "min": None,
            "max": None,
            "std": None,
            "valid_pixels": 0,
            "coverage_pct": 0.0,
        }
    nodata = src.nodata
    try:
        data, _ = rasterio_mask(src, [mapping(geom)], crop=True, filled=False)
    except ValueError:
        return {
            "mean": None,
            "median": None,
            "min": None,
            "max": None,
            "std": None,
            "valid_pixels": 0,
            "coverage_pct": 0.0,
        }

    band = data[0]
    if np.ma.isMaskedArray(band):
        inside_vals = np.asarray(band.compressed(), dtype=np.float64)
    else:
        inside_vals = np.asarray(band.ravel(), dtype=np.float64)

    inside_total = int(inside_vals.size)
    if inside_total == 0:
        return {
            "mean": None,
            "median": None,
            "min": None,
            "max": None,
            "std": None,
            "valid_pixels": 0,
            "coverage_pct": 0.0,
        }

    if nodata is not None:
        valid = inside_vals[~np.isclose(inside_vals, nodata)]
    else:
        valid = inside_vals
    valid = valid[np.isfinite(valid)]
    n_valid = int(valid.size)
    cov_pct = round(n_valid / inside_total * 100.0, 2)
    if n_valid == 0:
        return {
            "mean": None,
            "median": None,
            "min": None,
            "max": None,
            "std": None,
            "valid_pixels": 0,
            "coverage_pct": 0.0,
        }

    return {
        "mean": safe_float(float(np.mean(valid)), digits=3),
        "median": safe_float(float(np.median(valid)), digits=3),
        "min": safe_float(float(np.min(valid)), digits=3),
        "max": safe_float(float(np.max(valid)), digits=3),
        "std": safe_float(float(np.std(valid, ddof=1)), digits=3) if n_valid >= 2 else 0.0,
        "valid_pixels": n_valid,
        "coverage_pct": cov_pct,
    }


def extract_ward_terrain_dataframe(
    wards_gdf: gpd.GeoDataFrame,
    *,
    elevation_raster_path: Path | None = None,
    slope_raster_path: Path | None = None,
    ward_id_col: str = "ward_id",
) -> gpd.GeoDataFrame:
    """Enrich a ward GeoDataFrame with raster-derived elevation & slope zonal statistics."""
    if wards_gdf.empty:
        return wards_gdf.copy()

    enriched = wards_gdf.copy()
    if "area_km2" not in enriched.columns:
        computed_areas = _compute_metric_areas_km2(enriched)
        enriched["area_km2"] = computed_areas if computed_areas is not None else np.nan

    elev_rows: list[dict[str, float | int | None]] = []
    slope_rows: list[dict[str, float | int | None]] = []

    if elevation_raster_path is not None and elevation_raster_path.exists():
        with rasterio.open(elevation_raster_path) as src:
            geom_aligned = (
                enriched.to_crs(src.crs).geometry
                if enriched.crs is not None and src.crs is not None and enriched.crs != src.crs
                else enriched.geometry
            )
            elev_rows = [_zonal_stats_for_geometry(src, g) for g in geom_aligned]
    else:
        elev_rows = [
            {
                "mean": None,
                "median": None,
                "min": None,
                "max": None,
                "std": None,
                "valid_pixels": 0,
                "coverage_pct": 0.0,
            }
            for _ in range(len(enriched))
        ]

    if slope_raster_path is not None and slope_raster_path.exists():
        with rasterio.open(slope_raster_path) as src:
            geom_aligned = (
                enriched.to_crs(src.crs).geometry
                if enriched.crs is not None and src.crs is not None and enriched.crs != src.crs
                else enriched.geometry
            )
            slope_rows = [_zonal_stats_for_geometry(src, g) for g in geom_aligned]
    else:
        slope_rows = [
            {
                "mean": None,
                "median": None,
                "min": None,
                "max": None,
                "std": None,
                "valid_pixels": 0,
                "coverage_pct": 0.0,
            }
            for _ in range(len(enriched))
        ]

    enriched["elevation_mean_m"] = [r["mean"] for r in elev_rows]
    enriched["elevation_median_m"] = [r["median"] for r in elev_rows]
    enriched["elevation_min_m"] = [r["min"] for r in elev_rows]
    enriched["elevation_max_m"] = [r["max"] for r in elev_rows]
    enriched["elevation_std_m"] = [r["std"] for r in elev_rows]
    enriched["elevation_valid_pixels"] = [int(r["valid_pixels"] or 0) for r in elev_rows]
    enriched["elevation_coverage_pct"] = [float(r["coverage_pct"] or 0.0) for r in elev_rows]

    enriched["slope_mean_deg"] = [r["mean"] for r in slope_rows]
    enriched["slope_median_deg"] = [r["median"] for r in slope_rows]
    enriched["slope_min_deg"] = [r["min"] for r in slope_rows]
    enriched["slope_max_deg"] = [r["max"] for r in slope_rows]
    enriched["slope_std_deg"] = [r["std"] for r in slope_rows]
    enriched["slope_valid_pixels"] = [int(r["valid_pixels"] or 0) for r in slope_rows]
    enriched["slope_coverage_pct"] = [float(r["coverage_pct"] or 0.0) for r in slope_rows]

    enriched["terrain_data_available"] = (
        enriched["elevation_mean_m"].notna() | enriched["slope_mean_deg"].notna()
    )
    if ward_id_col not in enriched.columns:
        enriched[ward_id_col] = [str(i) for i in enriched.index]
    return enriched


def analyze_wards_from_geodataframe(
    wards_gdf: gpd.GeoDataFrame,
    *,
    provenance: DatasetProvenance,
    ward_id_col: str = "ward_id",
) -> WardSpatialSummaryResult:
    """Compute ward-level descriptive spatial statistics across area, elevation, and slope."""
    diagnostics: list[DiagnosticMessage] = [
        DiagnosticMessage(
            code="COPERNICUS_DSM_CAVEAT",
            severity="info",
            message=COPERNICUS_DSM_NOTE,
        ),
        DiagnosticMessage(
            code="UNAVAILABLE_SPATIAL_DOMAINS",
            severity="info",
            message=(
                "OSM roads, OSM waterways, and ward-level weather observations are unavailable "
                "for Kolkata; only verified KMC boundaries and Copernicus GLO-30 terrain stats are reported."
            ),
        ),
    ]
    unavailable = ["osm_roads", "osm_waterways", "ward_level_weather"]

    if wards_gdf.empty:
        diagnostics.append(
            DiagnosticMessage(
                code="EMPTY_WARD_DATASET",
                severity="warning",
                message="Ward GeoDataFrame contains 0 records.",
            )
        )
        return WardSpatialSummaryResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            ward_count=0,
            total_area_km2=0.0,
            elevation_available_wards=0,
            elevation_coverage_pct=0.0,
            slope_available_wards=0,
            slope_coverage_pct=0.0,
            unavailable_domains=unavailable,
            records=[],
            diagnostics=diagnostics,
        )

    df = wards_gdf.copy()
    if "area_km2" not in df.columns:
        areas = _compute_metric_areas_km2(df)
        df["area_km2"] = areas if areas is not None else np.nan

    records: list[WardTerrainRecord] = []
    for idx, row in df.iterrows():
        wid = str(row[ward_id_col]) if ward_id_col in df.columns else str(idx)
        area_val = safe_float(float(row["area_km2"]), digits=4) if pd.notna(row["area_km2"]) else 0.0
        elev_mean = (
            safe_float(float(row["elevation_mean_m"]), digits=3)
            if "elevation_mean_m" in df.columns and pd.notna(row["elevation_mean_m"])
            else None
        )
        elev_med = (
            safe_float(float(row["elevation_median_m"]), digits=3)
            if "elevation_median_m" in df.columns and pd.notna(row["elevation_median_m"])
            else None
        )
        elev_min = (
            safe_float(float(row["elevation_min_m"]), digits=3)
            if "elevation_min_m" in df.columns and pd.notna(row["elevation_min_m"])
            else None
        )
        elev_max = (
            safe_float(float(row["elevation_max_m"]), digits=3)
            if "elevation_max_m" in df.columns and pd.notna(row["elevation_max_m"])
            else None
        )
        elev_std = (
            safe_float(float(row["elevation_std_m"]), digits=3)
            if "elevation_std_m" in df.columns and pd.notna(row["elevation_std_m"])
            else None
        )
        elev_px = (
            int(row["elevation_valid_pixels"])
            if "elevation_valid_pixels" in df.columns and pd.notna(row["elevation_valid_pixels"])
            else 0
        )
        elev_cov = (
            round(float(row["elevation_coverage_pct"]), 2)
            if "elevation_coverage_pct" in df.columns and pd.notna(row["elevation_coverage_pct"])
            else (100.0 if elev_mean is not None else 0.0)
        )

        slope_mean = (
            safe_float(float(row["slope_mean_deg"]), digits=3)
            if "slope_mean_deg" in df.columns and pd.notna(row["slope_mean_deg"])
            else None
        )
        slope_med = (
            safe_float(float(row["slope_median_deg"]), digits=3)
            if "slope_median_deg" in df.columns and pd.notna(row["slope_median_deg"])
            else None
        )
        slope_min = (
            safe_float(float(row["slope_min_deg"]), digits=3)
            if "slope_min_deg" in df.columns and pd.notna(row["slope_min_deg"])
            else None
        )
        slope_max = (
            safe_float(float(row["slope_max_deg"]), digits=3)
            if "slope_max_deg" in df.columns and pd.notna(row["slope_max_deg"])
            else None
        )
        slope_std = (
            safe_float(float(row["slope_std_deg"]), digits=3)
            if "slope_std_deg" in df.columns and pd.notna(row["slope_std_deg"])
            else None
        )
        slope_px = (
            int(row["slope_valid_pixels"])
            if "slope_valid_pixels" in df.columns and pd.notna(row["slope_valid_pixels"])
            else 0
        )
        slope_cov = (
            round(float(row["slope_coverage_pct"]), 2)
            if "slope_coverage_pct" in df.columns and pd.notna(row["slope_coverage_pct"])
            else (100.0 if slope_mean is not None else 0.0)
        )

        records.append(
            WardTerrainRecord(
                ward_id=wid,
                area_km2=area_val or 0.0,
                elevation_mean_m=elev_mean,
                elevation_median_m=elev_med,
                elevation_min_m=elev_min,
                elevation_max_m=elev_max,
                elevation_std_m=elev_std,
                elevation_valid_pixels=elev_px,
                elevation_coverage_pct=elev_cov,
                slope_mean_deg=slope_mean,
                slope_median_deg=slope_med,
                slope_min_deg=slope_min,
                slope_max_deg=slope_max,
                slope_std_deg=slope_std,
                slope_valid_pixels=slope_px,
                slope_coverage_pct=slope_cov,
                terrain_data_available=(elev_mean is not None or slope_mean is not None),
            )
        )

    n_wards = len(records)
    total_area = round(sum(r.area_km2 for r in records), 3)
    elev_avail = sum(1 for r in records if r.elevation_mean_m is not None)
    slope_avail = sum(1 for r in records if r.slope_mean_deg is not None)
    elev_cov_pct = round(elev_avail / n_wards * 100.0, 2)
    slope_cov_pct = round(slope_avail / n_wards * 100.0, 2)

    if elev_avail < n_wards or slope_avail < n_wards:
        diagnostics.append(
            DiagnosticMessage(
                code="PARTIAL_OR_MISSING_TERRAIN_COVERAGE",
                severity="warning",
                message=(
                    f"Terrain coverage is incomplete: elevation available for {elev_avail}/{n_wards} wards "
                    f"({elev_cov_pct:.2f}%), slope for {slope_avail}/{n_wards} wards ({slope_cov_pct:.2f}%). "
                    "Missing wards remain NULL."
                ),
            )
        )

    area_stats = compute_descriptive_stats(
        pd.Series([r.area_km2 for r in records], dtype=float), variable="area_km2", unit="km²"
    )
    elev_mean_stats: DescriptiveStats | None = (
        compute_descriptive_stats(
            pd.Series([r.elevation_mean_m for r in records], dtype=float),
            variable="elevation_mean_m",
            unit="m",
        )
        if elev_avail > 0
        else None
    )
    elev_med_stats: DescriptiveStats | None = (
        compute_descriptive_stats(
            pd.Series([r.elevation_median_m for r in records], dtype=float),
            variable="elevation_median_m",
            unit="m",
        )
        if any(r.elevation_median_m is not None for r in records)
        else None
    )
    slope_mean_stats: DescriptiveStats | None = (
        compute_descriptive_stats(
            pd.Series([r.slope_mean_deg for r in records], dtype=float),
            variable="slope_mean_deg",
            unit="°",
        )
        if slope_avail > 0
        else None
    )

    with_elev = [r for r in records if r.elevation_mean_m is not None]
    with_slope = [r for r in records if r.slope_mean_deg is not None]
    lowest_elev = sorted(with_elev, key=lambda r: float(r.elevation_mean_m or 0.0))[:5]
    highest_elev = sorted(with_elev, key=lambda r: float(r.elevation_mean_m or 0.0), reverse=True)[:5]
    steepest_slope = sorted(with_slope, key=lambda r: float(r.slope_mean_deg or 0.0), reverse=True)[:5]

    return WardSpatialSummaryResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        ward_count=n_wards,
        total_area_km2=total_area,
        elevation_available_wards=elev_avail,
        elevation_coverage_pct=elev_cov_pct,
        slope_available_wards=slope_avail,
        slope_coverage_pct=slope_cov_pct,
        area_stats=area_stats,
        elevation_mean_stats=elev_mean_stats,
        elevation_median_stats=elev_med_stats,
        slope_mean_stats=slope_mean_stats,
        lowest_elevation_wards=lowest_elev,
        highest_elevation_wards=highest_elev,
        steepest_slope_wards=steepest_slope,
        unavailable_domains=unavailable,
        records=records,
        diagnostics=diagnostics,
    )


def load_kolkata_wards_with_terrain(*, root: Path | None = None) -> tuple[gpd.GeoDataFrame, DatasetProvenance]:
    """Load real KMC wards enriched on-the-fly with Copernicus GLO-30 DSM & slope zonal stats."""
    wards_gdf, prov = _load_spatial_geodataframe(DatasetScope.WARDS, root=root)
    paths = get_paths(root)
    elev_tif = paths.data_raw / "geospatial" / "elevation" / "kolkata_copernicus_glo30_clipped.tif"
    slope_tif = paths.data_processed / "geospatial" / "elevation" / "kolkata_slope_degrees.tif"
    enriched = extract_ward_terrain_dataframe(
        wards_gdf,
        elevation_raster_path=elev_tif if elev_tif.exists() else None,
        slope_raster_path=slope_tif if slope_tif.exists() else None,
    )
    return enriched, prov


def analyze_kolkata_wards(*, root: Path | None = None) -> WardSpatialSummaryResult:
    """Compute complete ward-level spatial & terrain summary for Kolkata's 141 KMC wards."""
    enriched, prov = load_kolkata_wards_with_terrain(root=root)
    return analyze_wards_from_geodataframe(enriched, provenance=prov)


# ---------------------------------------------------------------------------
# 3. H3 Spatial Analysis & Resolution Comparison
# ---------------------------------------------------------------------------


def analyze_h3_from_geodataframe(
    h3_gdf: pd.DataFrame,
    *,
    provenance: DatasetProvenance,
    resolution: int,
    intersection_row_count: int | None = None,
) -> H3SpatialSummaryResult:
    """Summarize H3 cell counts, multi-ward overlap, terrain distributions, and NULL OSM columns."""
    diagnostics: list[DiagnosticMessage] = [
        DiagnosticMessage(code="COPERNICUS_DSM_CAVEAT", severity="info", message=COPERNICUS_DSM_NOTE)
    ]

    n_cells = int(len(h3_gdf))
    if n_cells == 0:
        diagnostics.append(
            DiagnosticMessage(
                code="EMPTY_H3_DATASET",
                severity="warning",
                message=f"H3 resolution {resolution} dataset contains 0 cells.",
            )
        )
        return H3SpatialSummaryResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            resolution=resolution,
            cell_count=0,
            total_area_km2=0.0,
            ward_intersecting_cells=0,
            single_ward_cells=0,
            multi_ward_cells=0,
            zero_ward_cells=0,
            multi_ward_pct_of_intersecting=0.0,
            max_wards_per_cell=0,
            intersection_row_count=intersection_row_count,
            elevation_valid_cells=0,
            elevation_missing_cells=0,
            elevation_coverage_pct=0.0,
            slope_valid_cells=0,
            slope_missing_cells=0,
            slope_coverage_pct=0.0,
            road_length_null_cells=0,
            waterway_length_null_cells=0,
            diagnostics=diagnostics,
        )

    ward_counts = (
        pd.to_numeric(h3_gdf["ward_count"], errors="coerce").fillna(0).astype(int)
        if "ward_count" in h3_gdf.columns
        else pd.Series(0, index=h3_gdf.index, dtype=int)
    )
    zero_ward = int((ward_counts == 0).sum())
    single_ward = int((ward_counts == 1).sum())
    multi_ward = int((ward_counts > 1).sum())
    intersecting = single_ward + multi_ward
    multi_pct = round(multi_ward / intersecting * 100.0, 2) if intersecting > 0 else 0.0
    max_wards = int(ward_counts.max())
    mean_wards_inter = (
        safe_float(float(ward_counts[ward_counts > 0].mean()), digits=3) if intersecting > 0 else None
    )

    if multi_ward > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="MULTI_WARD_H3_CELLS",
                severity="info",
                message=(
                    f"{multi_ward:,} of {intersecting:,} ward-intersecting H3 Res {resolution} cells "
                    f"({multi_pct:.2f}%) span multiple KMC wards (max {max_wards} wards/cell); "
                    "do not assume a 1:1 H3-to-ward mapping."
                ),
            )
        )

    area_series = (
        pd.to_numeric(h3_gdf["cell_area_km2"], errors="coerce")
        if "cell_area_km2" in h3_gdf.columns
        else pd.Series(np.nan, index=h3_gdf.index)
    )
    total_area = round(float(area_series.dropna().sum()), 3)

    elev_series = (
        pd.to_numeric(h3_gdf["elevation_mean_m"], errors="coerce")
        if "elevation_mean_m" in h3_gdf.columns
        else pd.Series(np.nan, index=h3_gdf.index)
    )
    slope_series = (
        pd.to_numeric(h3_gdf["slope_mean_deg"], errors="coerce")
        if "slope_mean_deg" in h3_gdf.columns
        else pd.Series(np.nan, index=h3_gdf.index)
    )

    elev_valid = int(elev_series.notna().sum())
    elev_missing = n_cells - elev_valid
    elev_cov_pct = round(elev_valid / n_cells * 100.0, 2)

    slope_valid = int(slope_series.notna().sum())
    slope_missing = n_cells - slope_valid
    slope_cov_pct = round(slope_valid / n_cells * 100.0, 2)

    road_null = (
        int(h3_gdf["road_length_km"].isna().sum()) if "road_length_km" in h3_gdf.columns else n_cells
    )
    water_null = (
        int(h3_gdf["waterway_length_km"].isna().sum())
        if "waterway_length_km" in h3_gdf.columns
        else n_cells
    )
    if road_null == n_cells or water_null == n_cells:
        diagnostics.append(
            DiagnosticMessage(
                code="OSM_ATTRIBUTES_UNAVAILABLE_NULL",
                severity="info",
                message=(
                    f"OSM road_length_km ({road_null}/{n_cells} NULL) and waterway_length_km "
                    f"({water_null}/{n_cells} NULL) remain strictly NULL (unavailable, never zero)."
                ),
            )
        )

    elev_stats = (
        compute_descriptive_stats(elev_series, variable="elevation_mean_m", unit="m")
        if elev_valid > 0
        else None
    )
    slope_stats = (
        compute_descriptive_stats(slope_series, variable="slope_mean_deg", unit="°")
        if slope_valid > 0
        else None
    )
    area_stats = (
        compute_descriptive_stats(area_series, variable="cell_area_km2", unit="km²")
        if int(area_series.notna().sum()) > 0
        else None
    )

    return H3SpatialSummaryResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        resolution=resolution,
        cell_count=n_cells,
        total_area_km2=total_area,
        ward_intersecting_cells=intersecting,
        single_ward_cells=single_ward,
        multi_ward_cells=multi_ward,
        zero_ward_cells=zero_ward,
        multi_ward_pct_of_intersecting=multi_pct,
        max_wards_per_cell=max_wards,
        mean_wards_per_intersecting_cell=mean_wards_inter,
        intersection_row_count=intersection_row_count,
        elevation_valid_cells=elev_valid,
        elevation_missing_cells=elev_missing,
        elevation_coverage_pct=elev_cov_pct,
        slope_valid_cells=slope_valid,
        slope_missing_cells=slope_missing,
        slope_coverage_pct=slope_cov_pct,
        road_length_null_cells=road_null,
        waterway_length_null_cells=water_null,
        elevation_stats=elev_stats,
        slope_stats=slope_stats,
        area_stats=area_stats,
        diagnostics=diagnostics,
    )


def analyze_h3_grid(
    resolution: int,
    *,
    root: Path | None = None,
) -> H3SpatialSummaryResult:
    """Analyze real Kolkata H3 resolution 7 or 8 grid from the warehouse."""
    if resolution not in {7, 8}:
        raise ValueError("H3 resolution must be 7 or 8.")
    scope = DatasetScope.H3_RES7 if resolution == 7 else DatasetScope.H3_RES8
    gdf, prov = _load_spatial_geodataframe(scope, root=root)
    inter_df = _load_h3_ward_intersections(resolution, root=root)
    return analyze_h3_from_geodataframe(
        gdf,
        provenance=prov,
        resolution=resolution,
        intersection_row_count=int(len(inter_df)),
    )


def compare_h3_resolutions(*, root: Path | None = None) -> H3ResolutionComparisonResult:
    """Compare Kolkata H3 resolution 7 and resolution 8 grids across scale, overlap, and terrain."""
    r7 = analyze_h3_grid(7, root=root)
    r8 = analyze_h3_grid(8, root=root)

    count_ratio = safe_float(r8.cell_count / r7.cell_count, digits=3) if r7.cell_count > 0 else None
    area_ratio: float | None = None
    if r7.area_stats and r8.area_stats and r7.area_stats.mean and r8.area_stats.mean:
        area_ratio = safe_float(r7.area_stats.mean / r8.area_stats.mean, digits=3)

    multi_delta = round(r8.multi_ward_pct_of_intersecting - r7.multi_ward_pct_of_intersecting, 2)
    elev_mean_diff = (
        safe_float(r8.elevation_stats.mean - r7.elevation_stats.mean, digits=4)
        if r7.elevation_stats and r8.elevation_stats and r7.elevation_stats.mean is not None and r8.elevation_stats.mean is not None
        else None
    )
    elev_std_diff = (
        safe_float(r8.elevation_stats.std - r7.elevation_stats.std, digits=4)
        if r7.elevation_stats and r8.elevation_stats and r7.elevation_stats.std is not None and r8.elevation_stats.std is not None
        else None
    )
    slope_mean_diff = (
        safe_float(r8.slope_stats.mean - r7.slope_stats.mean, digits=4)
        if r7.slope_stats and r8.slope_stats and r7.slope_stats.mean is not None and r8.slope_stats.mean is not None
        else None
    )

    diagnostics = [
        DiagnosticMessage(
            code="MAUP_SCALE_EFFECT_NOTE",
            severity="info",
            message=(
                "H3 Res 8 cells are ~7× smaller than Res 7 cells; finer aggregation increases "
                "within-city variance capture and reduces multi-ward overlap share, reflecting "
                "the Modifiable Areal Unit Problem (MAUP)."
            ),
        )
    ]

    return H3ResolutionComparisonResult(
        res7=r7,
        res8=r8,
        cell_count_ratio_r8_to_r7=count_ratio,
        mean_cell_area_ratio_r7_to_r8=area_ratio,
        multi_ward_pct_delta=multi_delta,
        elevation_mean_diff_m=elev_mean_diff,
        elevation_std_diff_m=elev_std_diff,
        slope_mean_diff_deg=slope_mean_diff,
        diagnostics=diagnostics,
    )


# ---------------------------------------------------------------------------
# 4. Global Moran's I Spatial Autocorrelation (Queen Contiguity & H3 k=1 Ring)
# ---------------------------------------------------------------------------


def build_queen_weights(gdf: gpd.GeoDataFrame) -> dict[int, list[int]]:
    """Build Queen contiguity neighbor lists (shared edge or vertex) indexed by positional row 0..n-1."""
    n = len(gdf)
    neighbors: dict[int, list[int]] = {i: [] for i in range(n)}
    if n < 2:
        return neighbors

    reset = gdf.reset_index(drop=True)
    geoms = reset.geometry
    sindex = reset.sindex

    for i in range(n):
        geom_i = geoms.iloc[i]
        if geom_i is None or geom_i.is_empty or not geom_i.is_valid:
            continue
        candidates = sindex.query(geom_i, predicate="intersects")
        nbrs: list[int] = []
        for j_raw in candidates:
            j = int(j_raw)
            if j == i:
                continue
            geom_j = geoms.iloc[j]
            if geom_j is None or geom_j.is_empty or not geom_j.is_valid:
                continue
            if geom_i.intersects(geom_j):
                nbrs.append(j)
        neighbors[i] = sorted(set(nbrs))
    return neighbors


def build_h3_neighbor_weights(h3_indices: list[str]) -> dict[int, list[int]]:
    """Build exact H3 k=1 ring neighbor lists restricted to cells present in `h3_indices`."""
    pos_by_id = {cid: idx for idx, cid in enumerate(h3_indices)}
    neighbors: dict[int, list[int]] = {i: [] for i in range(len(h3_indices))}
    for i, cid in enumerate(h3_indices):
        ring = h3.grid_disk(cid, 1)
        nbrs = [pos_by_id[nbr] for nbr in ring if nbr != cid and nbr in pos_by_id]
        neighbors[i] = sorted(set(nbrs))
    return neighbors


def compute_morans_i_from_geodataframe(
    gdf: gpd.GeoDataFrame,
    variable: str,
    *,
    provenance: DatasetProvenance,
    unit: str | None = None,
    weights_type: str = "queen_contiguity",
    h3_id_col: str = "h3_index",
    permutations: int = 999,
    random_seed: int = 42,
    min_coverage_pct: float = 50.0,
) -> MoransIResult:
    """Compute row-standardized Global Moran's I with deterministic permutation pseudo-p."""
    if variable not in gdf.columns:
        raise InvalidColumnError(f"Variable '{variable}' not found in spatial dataset.")
    if weights_type not in {"queen_contiguity", "h3_k1_ring"}:
        raise ValueError("weights_type must be 'queen_contiguity' or 'h3_k1_ring'.")
    if permutations < 1:
        raise ValueError("permutations must be >= 1.")

    total_units = int(len(gdf))
    diagnostics: list[DiagnosticMessage] = []

    if total_units == 0:
        reason = "Spatial dataset is empty (0 units); Moran's I cannot be computed."
        diagnostics.append(DiagnosticMessage(code="MORANS_I_SUPPRESSED", severity="warning", message=reason))
        return MoransIResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            weights_type=weights_type,
            computed=False,
            suppression_reason=reason,
            total_units=0,
            valid_units=0,
            coverage_pct=0.0,
            permutations=permutations,
            random_seed=random_seed,
            interpretation=reason,
            diagnostics=diagnostics,
        )

    numeric = validate_numeric_series(gdf[variable], name=variable)
    vals_all = numeric.to_numpy(dtype=np.float64, na_value=np.nan)
    geom_ok = (
        pd.Series(gdf.geometry.to_numpy(), index=gdf.index).notna()
        & (~gdf.geometry.is_empty)
        & gdf.geometry.is_valid
        if weights_type == "queen_contiguity"
        else pd.Series(True, index=gdf.index)
    )
    valid_mask = np.isfinite(vals_all) & geom_ok.to_numpy(dtype=bool)
    valid_units = int(np.sum(valid_mask))
    cov_pct = round(valid_units / total_units * 100.0, 2)

    if valid_units < 5 or cov_pct < min_coverage_pct:
        reason = (
            f"Insufficient spatial coverage for '{variable}': {valid_units}/{total_units} valid units "
            f"({cov_pct:.2f}%; requires >= 5 valid units and >= {min_coverage_pct:.1f}% coverage)."
        )
        diagnostics.append(DiagnosticMessage(code="MORANS_I_SUPPRESSED", severity="warning", message=reason))
        return MoransIResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            weights_type=weights_type,
            computed=False,
            suppression_reason=reason,
            total_units=total_units,
            valid_units=valid_units,
            coverage_pct=cov_pct,
            permutations=permutations,
            random_seed=random_seed,
            interpretation=reason,
            diagnostics=diagnostics,
        )

    sub_gdf = gdf.loc[valid_mask].reset_index(drop=True)
    sub_vals = vals_all[valid_mask]

    if is_constant_series(sub_vals):
        reason = f"Variable '{variable}' has zero variance across {valid_units} valid spatial units; Moran's I is undefined."
        diagnostics.append(DiagnosticMessage(code="CONSTANT_SPATIAL_VARIABLE", severity="warning", message=reason))
        return MoransIResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            weights_type=weights_type,
            computed=False,
            suppression_reason=reason,
            total_units=total_units,
            valid_units=valid_units,
            coverage_pct=cov_pct,
            permutations=permutations,
            random_seed=random_seed,
            interpretation=reason,
            diagnostics=diagnostics,
        )

    if weights_type == "h3_k1_ring":
        if h3_id_col not in sub_gdf.columns:
            raise InvalidColumnError(f"Column '{h3_id_col}' required for h3_k1_ring spatial weights.")
        nbr_map = build_h3_neighbor_weights(sub_gdf[h3_id_col].astype(str).tolist())
    else:
        nbr_map = build_queen_weights(sub_gdf)

    connected_orig = [i for i, nbrs in nbr_map.items() if len(nbrs) > 0]
    isolated_count = valid_units - len(connected_orig)
    connected_count = len(connected_orig)

    if isolated_count > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="ISOLATED_SPATIAL_UNITS",
                severity="warning",
                message=(
                    f"Excluded {isolated_count:,} isolated spatial unit(s) with 0 neighbors "
                    "from row-standardized spatial weights."
                ),
            )
        )

    if connected_count < 3:
        reason = (
            f"Only {connected_count} connected spatial unit(s) after excluding {isolated_count} isolated unit(s); "
            "Moran's I requires at least 3 connected spatial units."
        )
        diagnostics.append(DiagnosticMessage(code="INSUFFICIENT_CONNECTED_UNITS", severity="warning", message=reason))
        return MoransIResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            weights_type=weights_type,
            computed=False,
            suppression_reason=reason,
            total_units=total_units,
            valid_units=valid_units,
            coverage_pct=cov_pct,
            connected_units=connected_count,
            isolated_units=isolated_count,
            permutations=permutations,
            random_seed=random_seed,
            interpretation=reason,
            diagnostics=diagnostics,
        )

    compact_map = {orig_i: new_i for new_i, orig_i in enumerate(connected_orig)}
    x_conn = sub_vals[connected_orig]
    if is_constant_series(x_conn):
        reason = f"Variable '{variable}' is constant across all {connected_count} connected units; Moran's I is undefined."
        diagnostics.append(DiagnosticMessage(code="CONSTANT_SPATIAL_VARIABLE", severity="warning", message=reason))
        return MoransIResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            weights_type=weights_type,
            computed=False,
            suppression_reason=reason,
            total_units=total_units,
            valid_units=valid_units,
            coverage_pct=cov_pct,
            connected_units=connected_count,
            isolated_units=isolated_count,
            permutations=permutations,
            random_seed=random_seed,
            interpretation=reason,
            diagnostics=diagnostics,
        )

    # Row-standardized sparse edge list (every connected row sums to 1.0 => S0 == connected_count)
    row_list: list[int] = []
    col_list: list[int] = []
    wt_list: list[float] = []
    total_links = 0
    for orig_i in connected_orig:
        u = compact_map[orig_i]
        nbrs_u = [compact_map[j] for j in nbr_map[orig_i] if j in compact_map]
        deg = len(nbrs_u)
        if deg == 0:
            continue
        w_val = 1.0 / deg
        total_links += deg
        for v in nbrs_u:
            row_list.append(u)
            col_list.append(v)
            wt_list.append(w_val)

    rows_arr = np.asarray(row_list, dtype=np.int64)
    cols_arr = np.asarray(col_list, dtype=np.int64)
    wts_arr = np.asarray(wt_list, dtype=np.float64)

    z = x_conn - float(np.mean(x_conn))
    denom = float(np.dot(z, z))
    s0 = float(np.sum(wts_arr))  # equals connected_count under row-standardization
    obs_i = (connected_count / s0) * float(np.sum(wts_arr * z[rows_arr] * z[cols_arr])) / denom
    expected_i = -1.0 / (connected_count - 1)

    # Deterministic permutation test (two-sided around E[I])
    rng = np.random.default_rng(random_seed)
    perm_vals = np.empty(permutations, dtype=np.float64)
    scale = (connected_count / s0) / denom
    for k in range(permutations):
        zp = rng.permutation(z)
        perm_vals[k] = scale * float(np.sum(wts_arr * zp[rows_arr] * zp[cols_arr]))

    obs_dev = abs(obs_i - expected_i)
    extreme_count = int(np.sum(np.abs(perm_vals - expected_i) >= obs_dev - 1e-12))
    pseudo_p = (extreme_count + 1.0) / (permutations + 1.0)
    perm_std = float(np.std(perm_vals, ddof=1)) if permutations >= 2 else 0.0
    z_perm = (obs_i - float(np.mean(perm_vals))) / perm_std if perm_std > 0.0 else None

    if pseudo_p < 0.05 and obs_i > expected_i:
        pattern = "CLUSTERED"
    elif pseudo_p < 0.05 and obs_i < expected_i:
        pattern = "DISPERSED"
    else:
        pattern = "RANDOM_OR_WEAK"

    if "elevation" in variable.lower() or "slope" in variable.lower():
        diagnostics.append(
            DiagnosticMessage(code="COPERNICUS_DSM_CAVEAT", severity="info", message=COPERNICUS_DSM_NOTE)
        )
    diagnostics.append(
        DiagnosticMessage(
            code="SPATIAL_AUTOCORRELATION_NON_CAUSAL",
            severity="info",
            message=(
                "Global Moran's I quantifies spatial clustering under the specified neighborhood weights "
                "and does not establish causal mechanisms; strong positive clustering signals that "
                "downstream ML models should use spatial cross-validation to prevent leakage."
            ),
        )
    )

    interp = (
        f"Global Moran's I = {obs_i:.4f} (expected E[I] = {expected_i:.4f}, "
        f"two-sided permutation pseudo-p = {pseudo_p:.4f} over {permutations} permutations; "
        f"pattern: {pattern}) across {connected_count:,} connected spatial units. "
        "Spatial autocorrelation indicates geographic dependence, not causation."
    )

    return MoransIResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        variable=variable,
        unit=unit,
        weights_type=weights_type,
        weight_normalization="row_standardized",
        computed=True,
        suppression_reason=None,
        total_units=total_units,
        valid_units=valid_units,
        coverage_pct=cov_pct,
        connected_units=connected_count,
        isolated_units=isolated_count,
        total_neighbor_links=total_links,
        mean_neighbors=safe_float(total_links / connected_count, digits=3),
        morans_i=safe_float(obs_i, digits=6),
        expected_i=safe_float(expected_i, digits=6),
        permutations=permutations,
        random_seed=random_seed,
        pseudo_p_value=safe_float(pseudo_p, digits=6),
        z_score_perm=safe_float(z_perm, digits=4),
        clustering_pattern=pattern,
        interpretation=interp,
        diagnostics=diagnostics,
    )


def compute_morans_i(
    scope: str | DatasetScope,
    variable: str,
    *,
    permutations: int = 999,
    random_seed: int = 42,
    root: Path | None = None,
) -> MoransIResult:
    """Compute Global Moran's I for a real Kolkata spatial scope (wards, h3_res7, or h3_res8)."""
    if scope in {DatasetScope.WARDS, "wards"}:
        gdf, prov = load_kolkata_wards_with_terrain(root=root)
        weights_type = "queen_contiguity"
        unit = {
            "area_km2": "km²",
            "elevation_mean_m": "m",
            "elevation_median_m": "m",
            "slope_mean_deg": "°",
        }.get(variable)
    else:
        gdf, prov = _load_spatial_geodataframe(scope, root=root)
        weights_type = "h3_k1_ring"
        unit = prov.units.get(variable)

    return compute_morans_i_from_geodataframe(
        gdf,
        variable,
        provenance=prov,
        unit=unit,
        weights_type=weights_type,
        permutations=permutations,
        random_seed=random_seed,
    )


# ---------------------------------------------------------------------------
# 5. Spatial Relationship Analysis
# ---------------------------------------------------------------------------


def analyze_spatial_relationships_from_frame(
    df: pd.DataFrame,
    pairs: list[tuple[str, str]],
    *,
    provenance: DatasetProvenance,
    units: dict[str, str] | None = None,
) -> SpatialRelationshipsResult:
    """Compute Pearson & Spearman correlations across spatial attribute pairs, preserving NULLs."""
    unit_map = units or provenance.units
    items: list[SpatialRelationshipItem] = []
    diagnostics: list[DiagnosticMessage] = [
        DiagnosticMessage(
            code="SPATIAL_CORRELATION_CAVEAT",
            severity="info",
            message=(
                "Spatial correlations across adjacent wards or H3 cells are subject to spatial "
                "autocorrelation and MAUP scale effects; treat p-values as exploratory and non-causal."
            ),
        )
    ]

    for x_var, y_var in pairs:
        if x_var not in df.columns or y_var not in df.columns:
            missing = [c for c in (x_var, y_var) if c not in df.columns]
            raise InvalidColumnError(f"Spatial relationship column(s) not found: {missing}")

        x_arr = validate_numeric_series(df[x_var], name=x_var).to_numpy(dtype=np.float64, na_value=np.nan)
        y_arr = validate_numeric_series(df[y_var], name=y_var).to_numpy(dtype=np.float64, na_value=np.nan)
        mask = np.isfinite(x_arr) & np.isfinite(y_arr)
        n_valid = int(np.sum(mask))
        n_dropped = int(len(df) - n_valid)

        pr_val: float | None = None
        pr_p: float | None = None
        sr_val: float | None = None
        sr_p: float | None = None

        if n_valid < 3:
            note = (
                f"Insufficient valid pairs (n={n_valid}; {n_dropped} NULL/dropped) — "
                "correlation not computed."
            )
        else:
            xv = x_arr[mask]
            yv = y_arr[mask]
            if is_constant_series(xv) or is_constant_series(yv):
                note = f"At least one variable is constant across n={n_valid} pairs; correlation undefined."
            else:
                pr = stats.pearsonr(xv, yv)
                sr = stats.spearmanr(xv, yv)
                pr_val = safe_float(float(pr.statistic), digits=6)
                pr_p = safe_float(float(pr.pvalue), digits=8)
                sr_val = safe_float(float(sr.statistic), digits=6)
                sr_p = safe_float(float(sr.pvalue), digits=8)
                note = (
                    f"Exploratory spatial association across n={n_valid:,} valid units "
                    f"(Pearson r={pr_val}, Spearman rho={sr_val}); non-causal."
                )

        items.append(
            SpatialRelationshipItem(
                x_variable=x_var,
                y_variable=y_var,
                x_unit=unit_map.get(x_var),
                y_unit=unit_map.get(y_var),
                valid_pairs=n_valid,
                dropped_missing_pairs=n_dropped,
                pearson_r=pr_val,
                pearson_p_value=pr_p,
                spearman_rho=sr_val,
                spearman_p_value=sr_p,
                note=note,
            )
        )

    return SpatialRelationshipsResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        relationships=items,
        diagnostics=diagnostics,
    )


def analyze_spatial_relationships(
    scope: str | DatasetScope,
    *,
    pairs: list[tuple[str, str]] | None = None,
    root: Path | None = None,
) -> SpatialRelationshipsResult:
    """Compute default or custom spatial attribute correlations for wards or H3 grids."""
    if scope in {DatasetScope.WARDS, "wards"}:
        gdf, prov = load_kolkata_wards_with_terrain(root=root)
        default_pairs = [
            ("area_km2", "elevation_mean_m"),
            ("area_km2", "slope_mean_deg"),
            ("elevation_mean_m", "slope_mean_deg"),
            ("area_km2", "elevation_coverage_pct"),
        ]
        units = {
            "area_km2": "km²",
            "elevation_mean_m": "m",
            "slope_mean_deg": "°",
            "elevation_coverage_pct": "%",
        }
        return analyze_spatial_relationships_from_frame(
            gdf, pairs or default_pairs, provenance=prov, units=units
        )

    gdf, prov = _load_spatial_geodataframe(scope, root=root)
    default_pairs = [
        ("elevation_mean_m", "slope_mean_deg"),
        ("ward_count", "elevation_mean_m"),
        ("ward_count", "slope_mean_deg"),
        ("cell_area_km2", "elevation_mean_m"),
    ]
    return analyze_spatial_relationships_from_frame(
        gdf, pairs or default_pairs, provenance=prov, units=prov.units
    )
