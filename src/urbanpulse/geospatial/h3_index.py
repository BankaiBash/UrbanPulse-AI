"""M1.3.4 / M1.4 — H3 spatial indexing (res 7 & 8) with honest NULL semantics & DEM zonal stats."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import h3
import numpy as np
import rasterio
from rasterio.mask import mask as rasterio_mask
from shapely.geometry import Point, Polygon, mapping

from urbanpulse.common.config import load_city_config
from urbanpulse.common.logging_utils import get_logger, log_event
from urbanpulse.geospatial.storage import (
    ensure_geo_dirs,
    save_geodata,
    write_json,
)
from urbanpulse.geospatial.storage import (
    register_duckdb_geo_view as register_duckdb_view,
)

logger = get_logger("urbanpulse.geospatial.h3")


def _cell_to_polygon(cell_id: str) -> Polygon:
    boundary = h3.cell_to_boundary(cell_id)
    coords = [(lon, lat) for lat, lon in boundary]
    return Polygon(coords)


def generate_h3_grid(
    bounds_bbox: tuple[float, float, float, float],
    resolution: int,
) -> gpd.GeoDataFrame:
    """Generate H3 hexagonal cells covering `(min_lat, min_lon, max_lat, max_lon)`."""
    min_lat, min_lon, max_lat, max_lon = bounds_bbox
    outer = [
        (min_lat, min_lon),
        (min_lat, max_lon),
        (max_lat, max_lon),
        (max_lat, min_lon),
    ]
    poly = h3.LatLngPoly(outer)
    cells = sorted(h3.polygon_to_cells(poly, resolution))
    rows = []
    for cid in cells:
        lat, lon = h3.cell_to_latlng(cid)
        rows.append(
            {
                "h3_index": cid,
                "resolution": resolution,
                "center_lat": round(float(lat), 6),
                "center_lon": round(float(lon), 6),
                "geometry": _cell_to_polygon(cid),
            }
        )
    return gpd.GeoDataFrame(rows, crs="EPSG:4326")


def _compute_raster_zonal_stats(
    grid_wgs84: gpd.GeoDataFrame,
    raster_path: Path,
    prefix: str,
) -> dict[str, dict[str, float | None]]:
    """Compute mean/min/max zonal statistics for each H3 polygon inside a GeoTIFF."""
    results: dict[str, dict[str, float | None]] = {}
    if not raster_path.exists():
        return results

    with rasterio.open(raster_path) as src:
        nodata = src.nodata
        for row in grid_wgs84.itertuples(index=False):
            h3_id = str(row.h3_index)
            try:
                data, _ = rasterio_mask(src, [mapping(row.geometry)], crop=True, filled=False)
                band = data[0].astype(np.float64)
                if np.ma.is_masked(band):
                    vals = band.compressed()
                else:
                    vals = band.ravel()
                if nodata is not None:
                    vals = vals[~np.isclose(vals, nodata)]
                vals = vals[np.isfinite(vals)]
                if vals.size == 0:
                    results[h3_id] = {
                        f"{prefix}_mean": None,
                        f"{prefix}_min": None,
                        f"{prefix}_max": None,
                    }
                else:
                    results[h3_id] = {
                        f"{prefix}_mean": round(float(np.mean(vals)), 3),
                        f"{prefix}_min": round(float(np.min(vals)), 3),
                        f"{prefix}_max": round(float(np.max(vals)), 3),
                    }
            except ValueError:
                results[h3_id] = {
                    f"{prefix}_mean": None,
                    f"{prefix}_min": None,
                    f"{prefix}_max": None,
                }
    return results


def build_h3_spatial_index(
    city_id: str = "kolkata",
    *,
    resolutions: tuple[int, ...] = (7, 8),
    root: Path | None = None,
) -> dict[str, Any]:
    """Generate H3 cells (res 7 & 8) with honest NULL missing-data semantics.

    When OSM roads/waterways are not available, length columns are explicitly set
    to `None` (`NULL` in Parquet/DuckDB) with `*_data_available = False` rather
    than misleading `0.0` values.
    """
    city = load_city_config(city_id, root=root)
    dirs = ensure_geo_dirs(root)
    generated_at = datetime.now(UTC).isoformat()

    wards_path = dirs["proc_wards"] / f"{city.city_id}_wards.parquet"
    roads_path = dirs["proc_roads"] / f"{city.city_id}_roads.parquet"
    ww_path = dirs["proc_waterways"] / f"{city.city_id}_waterways.parquet"
    elev_tif = dirs["raw_elevation"] / f"{city.city_id}_copernicus_glo30_clipped.tif"
    slope_tif = dirs["proc_elevation"] / f"{city.city_id}_slope_degrees.tif"

    wards_gdf = gpd.read_parquet(wards_path).to_crs(city.metric_crs) if wards_path.exists() else None
    roads_gdf = gpd.read_parquet(roads_path).to_crs(city.metric_crs) if roads_path.exists() else None
    ww_gdf = gpd.read_parquet(ww_path).to_crs(city.metric_crs) if ww_path.exists() else None

    roads_available = roads_gdf is not None and not roads_gdf.empty
    waterways_available = ww_gdf is not None and not ww_gdf.empty
    elevation_available = elev_tif.exists()

    bbox = (
        city.bounds.min_lat,
        city.bounds.min_lon,
        city.bounds.max_lat,
        city.bounds.max_lon,
    )

    summary: dict[str, Any] = {
        "city_id": city.city_id,
        "resolutions": {},
        "roads_available": roads_available,
        "waterways_available": waterways_available,
        "elevation_available": elevation_available,
        "generated_at_utc": generated_at,
    }

    for res in resolutions:
        grid = generate_h3_grid(bbox, res)
        grid_proj = grid.to_crs(city.metric_crs)
        grid["cell_area_km2"] = (grid_proj.geometry.area / 1_000_000.0).round(4)

        # Many-to-many ward intersections
        ward_counts: dict[str, int] = {}
        ward_lists: dict[str, str] = {}
        if wards_gdf is not None and not wards_gdf.empty:
            inter = gpd.overlay(
                grid_proj[["h3_index", "geometry"]],
                wards_gdf[["ward_id", "geometry"]],
                how="intersection",
                keep_geom_type=False,
            )
            if not inter.empty:
                inter["intersection_area_km2"] = (inter.geometry.area / 1_000_000.0).round(5)
                cell_area_map = dict(zip(grid["h3_index"], grid["cell_area_km2"], strict=False))
                inter["cell_overlap_pct"] = (
                    inter["intersection_area_km2"]
                    / inter["h3_index"].map(cell_area_map).replace(0, float("nan"))
                    * 100.0
                ).round(2)
                inter_out = inter.drop(columns=["geometry"])
                inter_path = dirs["curated"] / f"{city.city_id}_h3_res{res}_ward_intersections.parquet"
                inter_out.to_parquet(inter_path, index=False)
                register_duckdb_view(f"v_kolkata_h3_res{res}_wards", inter_path, root=root)

                for h3_id, grp in inter.groupby("h3_index"):
                    w_ids = sorted(set(grp["ward_id"].astype(str)))
                    ward_counts[str(h3_id)] = len(w_ids)
                    ward_lists[str(h3_id)] = ",".join(w_ids)

        grid["ward_count"] = grid["h3_index"].map(ward_counts).fillna(0).astype(int)
        grid["intersecting_wards"] = grid["h3_index"].map(ward_lists).fillna("")

        # Roads: NULL when dataset unavailable; genuine 0.0 only when dataset is loaded
        grid["road_data_available"] = roads_available
        if roads_available and roads_gdf is not None:
            r_join = gpd.overlay(
                roads_gdf[["osm_id", "geometry"]],
                grid_proj[["h3_index", "geometry"]],
                how="intersection",
                keep_geom_type=False,
            )
            if not r_join.empty:
                r_join["seg_km"] = r_join.geometry.length / 1000.0
                road_len_map = r_join.groupby("h3_index")["seg_km"].sum().round(4).to_dict()
            else:
                road_len_map = {}
            grid["road_length_km"] = grid["h3_index"].map(road_len_map).fillna(0.0).astype("Float64")
        else:
            grid["road_length_km"] = np.nan
            grid["road_length_km"] = grid["road_length_km"].astype("Float64")

        # Waterways: NULL when dataset unavailable; genuine 0.0 only when dataset is loaded
        grid["waterway_data_available"] = waterways_available
        if waterways_available and ww_gdf is not None:
            w_join = gpd.overlay(
                ww_gdf[["osm_id", "geometry"]],
                grid_proj[["h3_index", "geometry"]],
                how="intersection",
                keep_geom_type=False,
            )
            if not w_join.empty:
                w_join["seg_km"] = w_join.geometry.length / 1000.0
                ww_len_map = w_join.groupby("h3_index")["seg_km"].sum().round(4).to_dict()
            else:
                ww_len_map = {}
            grid["waterway_length_km"] = grid["h3_index"].map(ww_len_map).fillna(0.0).astype("Float64")
        else:
            grid["waterway_length_km"] = np.nan
            grid["waterway_length_km"] = grid["waterway_length_km"].astype("Float64")

        # Elevation & slope zonal statistics from real Copernicus GLO-30 COG subset
        grid["elevation_data_available"] = elevation_available
        if elevation_available:
            elev_zonal = _compute_raster_zonal_stats(grid, elev_tif, "elevation_m")
            grid["elevation_mean_m"] = grid["h3_index"].map(
                lambda c, m=elev_zonal: m.get(c, {}).get("elevation_m_mean")
            ).astype("Float64")
            grid["elevation_min_m"] = grid["h3_index"].map(
                lambda c, m=elev_zonal: m.get(c, {}).get("elevation_m_min")
            ).astype("Float64")
            grid["elevation_max_m"] = grid["h3_index"].map(
                lambda c, m=elev_zonal: m.get(c, {}).get("elevation_m_max")
            ).astype("Float64")

            slope_zonal = _compute_raster_zonal_stats(grid, slope_tif, "slope_deg")
            grid["slope_mean_deg"] = grid["h3_index"].map(
                lambda c, m=slope_zonal: m.get(c, {}).get("slope_deg_mean")
            ).astype("Float64")
        else:
            grid["elevation_mean_m"] = np.nan
            grid["elevation_min_m"] = np.nan
            grid["elevation_max_m"] = np.nan
            grid["slope_mean_deg"] = np.nan

        # Associate configured monitoring reference points with H3 cell
        station_counts: dict[str, int] = {}
        station_names: dict[str, list[str]] = {}
        for pt in city.reference_points:
            cell_id = h3.latlng_to_cell(pt.latitude, pt.longitude, res)
            station_counts[cell_id] = station_counts.get(cell_id, 0) + 1
            station_names.setdefault(cell_id, []).append(pt.name)
        grid["reference_point_count"] = grid["h3_index"].map(station_counts).fillna(0).astype(int)
        grid["reference_points"] = grid["h3_index"].map(
            lambda c, names=station_names: "; ".join(names.get(c, []))
        )
        grid["city_id"] = city.city_id
        grid["generated_at_utc"] = generated_at

        parquet_path = dirs["curated"] / f"{city.city_id}_h3_res{res}.parquet"
        geojson_path = dirs["curated"] / f"{city.city_id}_h3_res{res}.geojson"
        save_geodata(grid, parquet_path=parquet_path, geojson_path=geojson_path)
        duck_info = register_duckdb_view(f"v_kolkata_h3_res{res}", parquet_path, root=root)

        elev_valid_cells = int(grid["elevation_mean_m"].notna().sum())
        summary["resolutions"][str(res)] = {
            "cell_count": int(len(grid)),
            "cells_with_wards": int((grid["ward_count"] > 0).sum()),
            "multi_ward_cells": int((grid["ward_count"] > 1).sum()),
            "cells_with_elevation": elev_valid_cells,
            "total_road_length_km": (
                round(float(grid["road_length_km"].sum()), 2) if roads_available else None
            ),
            "total_waterway_length_km": (
                round(float(grid["waterway_length_km"].sum()), 2) if waterways_available else None
            ),
            "road_data_available": roads_available,
            "waterway_data_available": waterways_available,
            "parquet": parquet_path.name,
            "geojson": geojson_path.name,
            "duckdb": duck_info,
        }

    write_json(dirs["curated"] / f"{city.city_id}_h3_manifest.json", summary)
    write_json(
        dirs["reports"] / f"{city.city_id}_h3_quality_report.json",
        {
            "dataset": "h3_spatial_index",
            "city_id": city.city_id,
            "generated_at_utc": generated_at,
            "rules": (
                "Missing OSM roads/waterways are stored as NULL (never 0.0) with "
                "explicit *_data_available flags. Many-to-many ward intersections preserved. "
                "Elevation & slope zonal stats computed from Copernicus GLO-30 COG."
            ),
            "resolutions": summary["resolutions"],
        },
    )
    log_event(logger, logging.INFO, "h3_indexing_complete", resolutions=summary["resolutions"])
    return summary


def associate_points_to_h3(points: list[tuple[str, float, float]], resolution: int) -> gpd.GeoDataFrame:
    """Helper mapping `(name, lat, lon)` tuples to H3 cells."""
    rows = [
        {
            "name": name,
            "latitude": lat,
            "longitude": lon,
            "h3_index": h3.latlng_to_cell(lat, lon, resolution),
            "resolution": resolution,
            "geometry": Point(lon, lat),
        }
        for name, lat, lon in points
    ]
    return gpd.GeoDataFrame(rows, crs="EPSG:4326")
