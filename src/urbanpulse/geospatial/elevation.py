"""M1.3.3 — Copernicus DEM GLO-30 windowed COG ingestion and terrain feature derivation."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.windows import from_bounds

from urbanpulse.common.config import load_city_config
from urbanpulse.common.logging_utils import get_logger, log_event
from urbanpulse.geospatial.storage import ensure_geo_dirs, sha256_file, write_json

logger = get_logger("urbanpulse.geospatial.elevation")

COPERNICUS_GLO30_KOLKATA_COG = (
    "https://copernicus-dem-30m.s3.amazonaws.com/"
    "Copernicus_DSM_COG_10_N22_00_E088_00_DEM/"
    "Copernicus_DSM_COG_10_N22_00_E088_00_DEM.tif"
)


def compute_slope_degrees(elev: np.ndarray, dx_m: float, dy_m: float) -> np.ndarray:
    """Compute terrain slope in degrees from a 2D elevation array and metric pixel spacing."""
    grad_y, grad_x = np.gradient(elev.astype(np.float64), dy_m, dx_m)
    slope_rad = np.arctan(np.sqrt(grad_x**2 + grad_y**2))
    return np.degrees(slope_rad)


def _summarize_raster(arr: np.ndarray, nodata: float | None) -> dict[str, Any]:
    masked = arr.astype(np.float64)
    if nodata is not None:
        masked = np.where(np.isclose(masked, nodata), np.nan, masked)
    valid = masked[np.isfinite(masked)]
    if valid.size == 0:
        return {"valid_pixels": 0, "total_pixels": int(arr.size), "nodata_pixels": int(arr.size)}
    return {
        "total_pixels": int(arr.size),
        "valid_pixels": int(valid.size),
        "nodata_pixels": int(arr.size - valid.size),
        "min": round(float(np.min(valid)), 3),
        "max": round(float(np.max(valid)), 3),
        "mean": round(float(np.mean(valid)), 3),
        "median": round(float(np.median(valid)), 3),
        "std": round(float(np.std(valid)), 3),
        "p10": round(float(np.percentile(valid, 10)), 3),
        "p90": round(float(np.percentile(valid, 90)), 3),
    }


def ingest_elevation_dem(
    city_id: str = "kolkata",
    *,
    cog_source: str = COPERNICUS_GLO30_KOLKATA_COG,
    root: Path | None = None,
) -> dict[str, Any]:
    """Read only the Kolkata study-area window from Copernicus DEM GLO-30 COG.

    Preserves the clipped raw GeoTIFF, derives slope (degrees), and records full
    raster metadata, CRS, resolution, nodata, and DSM bias caveats.
    """
    city = load_city_config(city_id, root=root)
    dirs = ensure_geo_dirs(root)
    retrieved_at = datetime.now(UTC).isoformat()

    raw_tif = dirs["raw_elevation"] / f"{city.city_id}_copernicus_glo30_clipped.tif"
    slope_tif = dirs["proc_elevation"] / f"{city.city_id}_slope_degrees.tif"

    with rasterio.open(cog_source) as src:
        window = from_bounds(
            city.bounds.min_lon,
            city.bounds.min_lat,
            city.bounds.max_lon,
            city.bounds.max_lat,
            src.transform,
        ).round_offsets().round_lengths()

        elev = src.read(1, window=window)
        win_transform = src.window_transform(window)
        win_bounds = rasterio.windows.bounds(window, src.transform)
        nodata = src.nodata
        crs_str = str(src.crs)
        res_x, res_y = src.res

        profile = src.profile.copy()
        profile.update(
            {
                "driver": "GTiff",
                "height": elev.shape[0],
                "width": elev.shape[1],
                "transform": win_transform,
                "compress": "deflate",
            }
        )
        with rasterio.open(raw_tif, "w", **profile) as dst:
            dst.write(elev, 1)

    # Approximate metric pixel spacing at Kolkata latitude (~22.57°N)
    lat_rad = np.radians(city.center.latitude)
    dx_m = abs(res_x) * 111_320.0 * np.cos(lat_rad)
    dy_m = abs(res_y) * 110_574.0

    elev_float = elev.astype(np.float64)
    if nodata is not None:
        elev_float = np.where(np.isclose(elev_float, nodata), np.nan, elev_float)
    slope_deg = compute_slope_degrees(elev_float, dx_m=dx_m, dy_m=dy_m)

    slope_profile = profile.copy()
    slope_profile.update({"dtype": "float32", "nodata": -9999.0})
    slope_out = np.where(np.isfinite(slope_deg), slope_deg, -9999.0).astype(np.float32)
    with rasterio.open(slope_tif, "w", **slope_profile) as dst:
        dst.write(slope_out, 1)

    elev_stats = _summarize_raster(elev, nodata)
    slope_stats = _summarize_raster(slope_out, -9999.0)

    manifest = {
        "dataset": "copernicus_dem_glo30",
        "city_id": city.city_id,
        "source_url": cog_source,
        "license": "Open Copernicus DEM License (free global access via AWS Open Data)",
        "model_type": "Digital Surface Model (DSM) — includes building & vegetation heights",
        "crs": crs_str,
        "resolution_deg": [round(float(res_x), 8), round(float(res_y), 8)],
        "approx_resolution_m": [round(float(dx_m), 2), round(float(dy_m), 2)],
        "shape_hw": [int(elev.shape[0]), int(elev.shape[1])],
        "nodata_value": nodata,
        "bounds": {
            "min_lon": round(float(win_bounds[0]), 6),
            "min_lat": round(float(win_bounds[1]), 6),
            "max_lon": round(float(win_bounds[2]), 6),
            "max_lat": round(float(win_bounds[3]), 6),
        },
        "raw_file": raw_tif.name,
        "raw_sha256": sha256_file(raw_tif),
        "raw_bytes": int(raw_tif.stat().st_size),
        "slope_file": slope_tif.name,
        "slope_bytes": int(slope_tif.stat().st_size),
        "elevation_stats_m": elev_stats,
        "slope_stats_deg": slope_stats,
        "caveats": (
            "Copernicus DEM GLO-30 is a Digital Surface Model (DSM), NOT a bare-earth DTM. "
            "Dense Kolkata buildings and tree canopy elevate apparent ground heights. "
            "Elevation alone does NOT predict flooding."
        ),
        "retrieved_at_utc": retrieved_at,
    }
    quality_report = {
        "dataset": "copernicus_dem_glo30",
        "city_id": city.city_id,
        "source": cog_source,
        "generated_at_utc": retrieved_at,
        "crs": crs_str,
        "resolution_m": manifest["approx_resolution_m"],
        "elevation_stats_m": elev_stats,
        "slope_stats_deg": slope_stats,
        "nodata_pct": round(
            (elev_stats["nodata_pixels"] / elev_stats["total_pixels"] * 100.0)
            if elev_stats["total_pixels"] > 0
            else 0.0,
            2,
        ),
        "dsm_bias_caveat": manifest["caveats"],
    }
    write_json(dirs["proc_elevation"] / f"{city.city_id}_elevation_manifest.json", manifest)
    write_json(dirs["reports"] / f"{city.city_id}_elevation_quality_report.json", quality_report)

    log_event(
        logger,
        logging.INFO,
        "elevation_ingestion_complete",
        shape=manifest["shape_hw"],
        elev_min=elev_stats.get("min"),
        elev_max=elev_stats.get("max"),
        mean_slope_deg=slope_stats.get("mean"),
    )
    return {"manifest": manifest, "quality_report": quality_report}
