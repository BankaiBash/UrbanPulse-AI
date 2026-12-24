"""Module 5.2 — Flood Geospatial Data Engineering Pipeline.

Aligns genuine hydrological terrain derivatives (TPI, sink depth, curvature,
D8 TWI) and 2024 ERA5 city-wide rainfall context to Kolkata's 141 KMC wards
and H3 Res 7 / Res 8 grids, while strictly preserving NULL semantics for
missing OSM drainage/roads, ESA WorldCover land cover, and observed flood labels.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.mask import mask as rasterio_mask
from shapely.geometry import mapping

from urbanpulse.common.config import get_paths
from urbanpulse.common.provenance import DataType
from urbanpulse.flood.terrain import derive_flood_terrain_rasters
from urbanpulse.geospatial.storage import (
    register_duckdb_geo_view,
    save_geodata,
    sha256_file,
    write_json,
)


def _zonal_stats_for_gdf(
    gdf_wgs84: gpd.GeoDataFrame,
    id_col: str,
    raster_path: Path,
    stat_names: tuple[str, ...],
) -> dict[str, dict[str, float | None]]:
    """Compute zonal summary statistics per polygon in `gdf_wgs84`."""
    results: dict[str, dict[str, float | None]] = {}
    with rasterio.open(raster_path) as src:
        nodata = src.nodata
        for row in gdf_wgs84.itertuples(index=False):
            key = str(getattr(row, id_col))
            try:
                data, _ = rasterio_mask(src, [mapping(row.geometry)], crop=True, filled=False)
                band = data[0].astype(np.float64)
                vals = band.compressed() if np.ma.is_masked(band) else band.ravel()
                if nodata is not None:
                    vals = vals[~np.isclose(vals, nodata)]
                vals = vals[np.isfinite(vals)]
                if vals.size == 0:
                    results[key] = {s: None for s in stat_names}
                else:
                    entry: dict[str, float | None] = {}
                    if "mean" in stat_names:
                        entry["mean"] = round(float(np.mean(vals)), 4)
                    if "min" in stat_names:
                        entry["min"] = round(float(np.min(vals)), 4)
                    if "max" in stat_names:
                        entry["max"] = round(float(np.max(vals)), 4)
                    results[key] = entry
            except Exception:
                results[key] = {s: None for s in stat_names}
    return results


def _validate_spatial_gdf(gdf: gpd.GeoDataFrame, name: str) -> dict[str, Any]:
    """Validate CRS (`EPSG:4326`), geometry validity, and missing geometries."""
    if gdf.crs is None or gdf.crs.to_string() != "EPSG:4326":
        raise ValueError(f"{name} must be in EPSG:4326 (got {gdf.crs}).")
    invalid_cnt = int((~gdf.geometry.is_valid).sum())
    empty_cnt = int(gdf.geometry.is_empty.sum())
    return {
        "layer": name,
        "feature_count": int(len(gdf)),
        "crs": gdf.crs.to_string(),
        "invalid_geometries": invalid_cnt,
        "empty_geometries": empty_cnt,
    }


def _compute_era5_2024_rainfall_context(weather_path: Path) -> dict[str, Any]:
    """Compute city-wide 2024 ERA5 rainfall metrics (explicitly uniform ~25 km grid)."""
    if not weather_path.exists():
        raise FileNotFoundError(f"2024 ERA5 weather parquet not found: {weather_path}")
    df = pd.read_parquet(weather_path)
    ts_local = pd.to_datetime(df["timestamp_local"])
    precip = pd.to_numeric(df["precipitation"], errors="coerce")
    monsoon_mask = ts_local.dt.month.isin([6, 7, 8, 9])

    return {
        "era5_2024_annual_precip_mm": round(float(precip.sum()), 2),
        "era5_2024_monsoon_precip_mm": round(float(precip.loc[monsoon_mask].sum()), 2),
        "era5_2024_max_hourly_precip_mm": round(float(precip.max()), 2),
        "era5_2024_heavy_rain_hours_ge10mm": int((precip >= 10.0).sum()),
        "rainfall_spatial_resolution_note": "CITY_CENTROID_ERA5_25KM_UNIFORM",
    }


def _attach_flood_features(
    gdf: gpd.GeoDataFrame,
    id_col: str,
    raster_paths: dict[str, str],
    rainfall_ctx: dict[str, Any],
    *,
    elev_raster: Path,
    slope_raster: Path,
) -> gpd.GeoDataFrame:
    """Attach derived hydrological terrain stats, rainfall context, and NULL missing-data cols."""
    out = gdf.copy()

    if "elevation_mean_m" not in out.columns:
        elev_stats = _zonal_stats_for_gdf(out, id_col, elev_raster, ("mean", "min", "max"))
        out["elevation_mean_m"] = out[id_col].astype(str).map(lambda k: elev_stats[k]["mean"])
        out["elevation_min_m"] = out[id_col].astype(str).map(lambda k: elev_stats[k]["min"])
        out["elevation_max_m"] = out[id_col].astype(str).map(lambda k: elev_stats[k]["max"])

    if "slope_mean_deg" not in out.columns:
        slope_stats = _zonal_stats_for_gdf(out, id_col, slope_raster, ("mean",))
        out["slope_mean_deg"] = out[id_col].astype(str).map(lambda k: slope_stats[k]["mean"])

    tpi_stats = _zonal_stats_for_gdf(out, id_col, Path(raster_paths["tpi"]), ("mean", "min"))
    sink_stats = _zonal_stats_for_gdf(out, id_col, Path(raster_paths["sink_depth"]), ("mean", "max"))
    curv_stats = _zonal_stats_for_gdf(out, id_col, Path(raster_paths["curvature"]), ("mean",))
    twi_stats = _zonal_stats_for_gdf(out, id_col, Path(raster_paths["twi"]), ("mean", "max"))

    out["tpi_mean_m"] = out[id_col].astype(str).map(lambda k: tpi_stats[k]["mean"])
    out["tpi_min_m"] = out[id_col].astype(str).map(lambda k: tpi_stats[k]["min"])
    out["sink_depth_mean_m"] = out[id_col].astype(str).map(lambda k: sink_stats[k]["mean"])
    out["sink_depth_max_m"] = out[id_col].astype(str).map(lambda k: sink_stats[k]["max"])
    out["curvature_mean"] = out[id_col].astype(str).map(lambda k: curv_stats[k]["mean"])
    out["twi_mean"] = out[id_col].astype(str).map(lambda k: twi_stats[k]["mean"])
    out["twi_max"] = out[id_col].astype(str).map(lambda k: twi_stats[k]["max"])

    # City-wide ERA5 2024 rainfall context (uniform ~25km grid)
    for k, v in rainfall_ctx.items():
        out[k] = v

    # Strictly preserve NULL for unavailable layers (never fabricate 0.0 or synthetic labels)
    for nullable_col in (
        "waterway_length_km",
        "road_length_km",
        "built_up_fraction",
        "water_fraction",
        "wetland_fraction",
        "observed_flood_label",
    ):
        if nullable_col not in out.columns:
            out[nullable_col] = pd.Series([np.nan] * len(out), dtype="float64")

    out["dem_model_type"] = "COPERNICUS_GLO30_DSM"
    out["provenance_data_type"] = DataType.REAL_OBSERVED.value
    return out


def run_m5_data_engineering(root: Path | None = None) -> dict[str, Any]:
    """Execute Module 5.2 flood geospatial data engineering pipeline."""
    paths = get_paths(root)
    dem_path = paths.data_raw / "geospatial" / "elevation" / "kolkata_copernicus_glo30_clipped.tif"
    slope_path = paths.data_processed / "geospatial" / "elevation" / "kolkata_slope_degrees.tif"
    wards_path = paths.data_processed / "geospatial" / "wards" / "kolkata_wards.parquet"
    h3_res7_path = paths.data_curated / "geospatial" / "kolkata_h3_res7.parquet"
    h3_res8_path = paths.data_curated / "geospatial" / "kolkata_h3_res8.parquet"
    weather_path = paths.data_processed / "kolkata" / "kolkata_weather_hourly.parquet"

    flood_proc_dir = paths.data_processed / "geospatial" / "flood"
    flood_curated_dir = paths.data_curated / "flood"
    flood_reports_dir = paths.root / "artifacts" / "reports" / "flood"
    flood_curated_dir.mkdir(parents=True, exist_ok=True)
    flood_reports_dir.mkdir(parents=True, exist_ok=True)

    # 1. Derive hydrological terrain rasters from existing Copernicus DEM
    terrain_res = derive_flood_terrain_rasters(dem_path, slope_path, flood_proc_dir)

    # 2. Load & validate spatial units
    wards_gdf = gpd.read_parquet(wards_path)
    h3_7_gdf = gpd.read_parquet(h3_res7_path)
    h3_8_gdf = gpd.read_parquet(h3_res8_path)

    validations = [
        _validate_spatial_gdf(wards_gdf, "kolkata_wards"),
        _validate_spatial_gdf(h3_7_gdf, "kolkata_h3_res7"),
        _validate_spatial_gdf(h3_8_gdf, "kolkata_h3_res8"),
    ]

    # 3. Load 2024 ERA5 rainfall context
    rainfall_ctx = _compute_era5_2024_rainfall_context(weather_path)

    # 4. Aggregate terrain & rainfall features per unit (preserving NULLs for missing layers)
    wards_flood = _attach_flood_features(
        wards_gdf,
        "ward_id",
        terrain_res["paths"],
        rainfall_ctx,
        elev_raster=dem_path,
        slope_raster=slope_path,
    )
    h3_7_flood = _attach_flood_features(
        h3_7_gdf,
        "h3_index",
        terrain_res["paths"],
        rainfall_ctx,
        elev_raster=dem_path,
        slope_raster=slope_path,
    )
    h3_8_flood = _attach_flood_features(
        h3_8_gdf,
        "h3_index",
        terrain_res["paths"],
        rainfall_ctx,
        elev_raster=dem_path,
        slope_raster=slope_path,
    )

    # 5. Save GeoParquet + GeoJSON & register new DuckDB views (preserving M1-M4 views)
    outputs = {
        "wards": (
            wards_flood,
            flood_curated_dir / "kolkata_flood_features_wards.parquet",
            flood_curated_dir / "kolkata_flood_features_wards.geojson",
            "kolkata_flood_features_wards",
        ),
        "h3_res7": (
            h3_7_flood,
            flood_curated_dir / "kolkata_flood_features_h3_res7.parquet",
            flood_curated_dir / "kolkata_flood_features_h3_res7.geojson",
            "kolkata_flood_features_h3_res7",
        ),
        "h3_res8": (
            h3_8_flood,
            flood_curated_dir / "kolkata_flood_features_h3_res8.parquet",
            flood_curated_dir / "kolkata_flood_features_h3_res8.geojson",
            "kolkata_flood_features_h3_res8",
        ),
    }

    output_meta: dict[str, Any] = {}
    for key, (gdf, pq_path, gj_path, view_name) in outputs.items():
        sizes = save_geodata(gdf, parquet_path=pq_path, geojson_path=gj_path)
        register_duckdb_geo_view(view_name, pq_path, root=root)
        output_meta[key] = {
            "row_count": int(len(gdf)),
            "parquet": str(pq_path.relative_to(paths.root)),
            "parquet_sha256": sha256_file(pq_path),
            "geojson": str(gj_path.relative_to(paths.root)),
            "duckdb_view": view_name,
            **sizes,
        }

    manifest = {
        "pipeline_stage": "M5.2_flood_geospatial_data_engineering",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "city_id": "kolkata",
        "crs": "EPSG:4326",
        "terrain_rasters": terrain_res,
        "rainfall_context": rainfall_ctx,
        "spatial_validations": validations,
        "outputs": output_meta,
        "essential_data_blockers": [
            "osm_waterways_unavailable (kolkata_waterways = 0 rows; waterway_length_km preserved as NULL)",
            "osm_roads_unavailable (kolkata_roads = 0 rows; road_length_km preserved as NULL)",
            "land_cover_imperviousness_unavailable (ESA WorldCover not yet ingested; fractions preserved as NULL)",
            "observed_flood_labels_unavailable (0 flood extent/incident records; observed_flood_label preserved as NULL)",
        ],
        "assumptions_and_limitations": [
            "Copernicus GLO-30 is a Digital Surface Model (DSM), not a bare-earth DTM; rooftop heights bias urban terrain derivatives.",
            "ERA5 2024 rainfall is a single ~25 km centroid grid cell, uniform across all 141 wards.",
            "Missing layers remain strictly NULL and are never coerced to 0.0 or synthetic flood labels.",
        ],
    }
    write_json(flood_curated_dir / "manifest.json", manifest)
    write_json(flood_reports_dir / "m5_2_data_engineering_report.json", manifest)
    return manifest
