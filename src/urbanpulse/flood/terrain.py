"""Module 5.2 — Hydrological Terrain Derivatives from Copernicus DEM GLO-30.

Computes TPI, morphological sink/depression depth, Laplacian curvature, and
D8 Topographic Wetness Index (TWI) proxy from the existing clipped Kolkata
Copernicus GLO-30 DSM without modifying raw rasters.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from scipy.ndimage import grey_closing, laplace, uniform_filter

from urbanpulse.geospatial.elevation import compute_slope_degrees
from urbanpulse.geospatial.storage import sha256_file


def compute_topographic_position_index(elev: np.ndarray, *, window_size: int = 9) -> np.ndarray:
    """Compute Topographic Position Index: `elev - local_mean(window_size)` (negative = depression)."""
    arr = elev.astype(np.float64)
    local_mean = uniform_filter(arr, size=window_size, mode="nearest")
    return (arr - local_mean).astype(np.float32)


def compute_morphological_sink_depth(elev: np.ndarray, *, window_size: int = 9) -> np.ndarray:
    """Compute local morphological depression depth `grey_closing(elev) - elev >= 0` (metres)."""
    arr = elev.astype(np.float64)
    closed = grey_closing(arr, size=(window_size, window_size))
    depth = np.maximum(0.0, closed - arr)
    return depth.astype(np.float32)


def compute_laplacian_curvature(elev: np.ndarray, dx_m: float, dy_m: float) -> np.ndarray:
    """Compute scaled Laplacian curvature (negative = concave water-collecting surface)."""
    arr = elev.astype(np.float64)
    mean_spacing_sq = max(1.0, dx_m * dy_m)
    curv = laplace(arr, mode="nearest") / mean_spacing_sq
    return curv.astype(np.float32)


def compute_d8_twi(
    elev: np.ndarray,
    slope_deg: np.ndarray,
    dx_m: float,
    dy_m: float,
) -> np.ndarray:
    """Compute D8 single-flow-direction Topographic Wetness Index proxy.

    Processes cells in descending elevation order so every cell routes its
    accumulated upslope area to its steepest downslope D8 neighbor.
    """
    rows, cols = elev.shape
    z = elev.astype(np.float64)
    cell_area = dx_m * dy_m
    acc = np.ones((rows, cols), dtype=np.float64)

    # 8 neighbor offsets: (dr, dc, step_distance_m)
    diag = float(np.hypot(dx_m, dy_m))
    neighbors = [
        (-1, 0, dy_m),
        (1, 0, dy_m),
        (0, -1, dx_m),
        (0, 1, dx_m),
        (-1, -1, diag),
        (-1, 1, diag),
        (1, -1, diag),
        (1, 1, diag),
    ]

    best_drop = np.zeros((rows, cols), dtype=np.float64)
    down_r = np.full((rows, cols), -1, dtype=np.int32)
    down_c = np.full((rows, cols), -1, dtype=np.int32)

    for dr, dc, dist in neighbors:
        r0 = max(0, -dr)
        r1 = rows - max(0, dr)
        c0 = max(0, -dc)
        c1 = cols - max(0, dc)
        nr0 = r0 + dr
        nr1 = r1 + dr
        nc0 = c0 + dc
        nc1 = c1 + dc

        drop = (z[r0:r1, c0:c1] - z[nr0:nr1, nc0:nc1]) / dist
        mask = drop > best_drop[r0:r1, c0:c1]
        best_drop[r0:r1, c0:c1] = np.where(mask, drop, best_drop[r0:r1, c0:c1])
        down_r[r0:r1, c0:c1] = np.where(
            mask, np.arange(nr0, nr1, dtype=np.int32)[:, None], down_r[r0:r1, c0:c1]
        )
        down_c[r0:r1, c0:c1] = np.where(
            mask, np.arange(nc0, nc1, dtype=np.int32)[None, :], down_c[r0:r1, c0:c1]
        )

    # Route accumulated area in descending elevation order
    flat_order = np.argsort(-z.ravel(), kind="mergesort")
    acc_flat = acc.ravel()
    dr_flat = down_r.ravel()
    dc_flat = down_c.ravel()

    for idx in flat_order:
        tr = int(dr_flat[idx])
        if tr >= 0:
            tc = int(dc_flat[idx])
            acc_flat[tr * cols + tc] += acc_flat[idx]

    specific_area = (acc * cell_area) / max(1.0, (dx_m + dy_m) * 0.5)
    tan_beta = np.tan(np.deg2rad(np.maximum(slope_deg.astype(np.float64), 0.1)))
    twi = np.log(specific_area / tan_beta)
    return twi.astype(np.float32)


def derive_flood_terrain_rasters(
    dem_path: Path,
    slope_path: Path,
    out_dir: Path,
    *,
    dx_m: float = 28.55,
    dy_m: float = 30.71,
) -> dict[str, Any]:
    """Derive TPI, sink depth, curvature, and D8 TWI GeoTIFFs from existing DEM."""
    if not dem_path.exists():
        raise FileNotFoundError(f"Copernicus DEM GeoTIFF not found: {dem_path}")

    out_dir.mkdir(parents=True, exist_ok=True)
    with rasterio.open(dem_path) as src:
        elev = src.read(1).astype(np.float64)
        profile = src.profile.copy()

    if slope_path.exists():
        with rasterio.open(slope_path) as s_src:
            slope_deg = s_src.read(1).astype(np.float64)
    else:
        slope_deg = compute_slope_degrees(elev, dx_m=dx_m, dy_m=dy_m)

    tpi = compute_topographic_position_index(elev, window_size=9)
    sink_depth = compute_morphological_sink_depth(elev, window_size=9)
    curvature = compute_laplacian_curvature(elev, dx_m=dx_m, dy_m=dy_m)
    twi = compute_d8_twi(elev, slope_deg, dx_m=dx_m, dy_m=dy_m)

    out_profile = profile.copy()
    out_profile.update(dtype="float32", count=1, compress="lzw", nodata=None)

    outputs: dict[str, Path] = {
        "tpi": out_dir / "kolkata_tpi_9x9_m.tif",
        "sink_depth": out_dir / "kolkata_sink_depth_m.tif",
        "curvature": out_dir / "kolkata_curvature.tif",
        "twi": out_dir / "kolkata_twi_proxy.tif",
    }
    arrays = {
        "tpi": tpi,
        "sink_depth": sink_depth,
        "curvature": curvature,
        "twi": twi,
    }

    hashes: dict[str, str] = {}
    for key, path in outputs.items():
        with rasterio.open(path, "w", **out_profile) as dst:
            dst.write(arrays[key], 1)
        hashes[key] = sha256_file(path)

    return {
        "paths": {k: str(v) for k, v in outputs.items()},
        "sha256": hashes,
        "stats": {
            "tpi_mean_m": round(float(np.mean(tpi)), 4),
            "sink_depth_mean_m": round(float(np.mean(sink_depth)), 4),
            "sink_depth_max_m": round(float(np.max(sink_depth)), 4),
            "twi_mean": round(float(np.mean(twi)), 4),
            "twi_max": round(float(np.max(twi)), 4),
        },
    }
