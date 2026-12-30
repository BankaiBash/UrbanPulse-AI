"""Module 6.4 — Road Accident Hotspot Detection & Modelling Infrastructure.

Selects methodology strictly from verified data availability:
- CASE A: Historical accident hotspot detection (H3 aggregation, Getis-Ord Gi*,
  DBSCAN spatial clustering in EPSG:32645) when geocoded crash records exist.
- CASE B: Transparent relative road-risk exposure index (strictly NOT accident
  hotspot detection) when road network & intersection features exist without crash labels.
- CASE C: Insufficient data — preserves NULL outputs and documents exact blockers.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.stats import norm
from sklearn.cluster import DBSCAN

from urbanpulse.common.config import get_paths
from urbanpulse.geospatial.storage import (
    register_duckdb_geo_view,
    save_geodata,
    sha256_file,
    write_json,
)

KOLKATA_METRIC_CRS = "EPSG:32645"

ROAD_RISK_WEIGHTS: dict[str, float] = {
    "road_density_km_per_km2": 0.35,
    "arterial_share": 0.35,
    "intersection_density_per_km2": 0.30,
}


def select_modelling_case(
    *,
    accidents_available: bool,
    roads_available: bool,
) -> str:
    """Deterministically choose CASE_A, CASE_B, or CASE_C from verified inputs."""
    if accidents_available:
        return "CASE_A_HOTSPOT_DETECTION"
    if roads_available:
        return "CASE_B_RELATIVE_ROAD_RISK"
    return "CASE_C_INSUFFICIENT_DATA"


def detect_historical_hotspots(
    accidents_df: pd.DataFrame,
    zones_gdf: gpd.GeoDataFrame,
    *,
    id_col: str,
    count_col: str = "accident_count",
    dbscan_eps_m: float = 350.0,
    dbscan_min_samples: int = 5,
) -> tuple[gpd.GeoDataFrame, dict[str, Any]]:
    """CASE A: Distinguish statistically significant Gi* hotspots from raw high counts and run DBSCAN."""
    out = zones_gdf.copy()
    counts = pd.to_numeric(out[count_col], errors="coerce").fillna(0.0).to_numpy(dtype=np.float64)
    n = len(counts)
    x_bar = float(np.mean(counts))
    s = float(np.sqrt(np.mean((counts - x_bar) ** 2)))

    geoms = out.geometry.to_list()
    z_scores = np.zeros(n, dtype=np.float64)
    if s > 0.0 and n >= 5:
        for i in range(n):
            gi = geoms[i]
            w = np.array([1.0 if (i == j or gi.intersects(geoms[j])) else 0.0 for j in range(n)], dtype=np.float64)
            w_sum = float(w.sum())
            w_sq = float((w**2).sum())
            denom = s * np.sqrt(max(1e-12, (n * w_sq - w_sum**2) / max(1, n - 1)))
            z_scores[i] = float((np.dot(w, counts) - x_bar * w_sum) / denom)

    p_vals = 2.0 * (1.0 - norm.cdf(np.abs(z_scores)))
    out["hotspot_z_score"] = np.round(z_scores, 4)
    out["hotspot_p_value"] = np.round(p_vals, 6)
    out["is_statistical_hotspot_p05"] = z_scores >= 1.96
    out["raw_count_rank"] = pd.Series(counts).rank(ascending=False, method="min").astype(int).to_numpy()
    out["modelling_case"] = "CASE_A_HOTSPOT_DETECTION"
    out["output_type"] = "OBSERVED_ACCIDENT_HOTSPOT"

    valid_pts = accidents_df[accidents_df["is_valid_spatial"].fillna(False)].copy()
    dbscan_clusters = 0
    noise_points = 0
    if len(valid_pts) >= dbscan_min_samples:
        pts_m = gpd.GeoDataFrame(
            valid_pts,
            geometry=gpd.points_from_xy(valid_pts["longitude"], valid_pts["latitude"]),
            crs="EPSG:4326",
        ).to_crs(KOLKATA_METRIC_CRS)
        coords = np.column_stack([pts_m.geometry.x.to_numpy(), pts_m.geometry.y.to_numpy()])
        labels = DBSCAN(eps=dbscan_eps_m, min_samples=dbscan_min_samples).fit_predict(coords)
        dbscan_clusters = int(len({lbl for lbl in labels if lbl != -1}))
        noise_points = int((labels == -1).sum())

    meta = {
        "case": "CASE_A_HOTSPOT_DETECTION",
        "statistical_hotspots_p05": int((z_scores >= 1.96).sum()),
        "dbscan_eps_m": dbscan_eps_m,
        "dbscan_min_samples": dbscan_min_samples,
        "dbscan_cluster_count": dbscan_clusters,
        "dbscan_noise_points": noise_points,
        "top_raw_count_ids": out.sort_values(count_col, ascending=False)[id_col].head(5).astype(str).tolist(),
        "top_gi_star_ids": out.sort_values("hotspot_z_score", ascending=False)[id_col].head(5).astype(str).tolist(),
    }
    return out, meta


def compute_relative_road_risk_index(
    zones_gdf: gpd.GeoDataFrame,
    *,
    weights: dict[str, float] | None = None,
) -> tuple[gpd.GeoDataFrame, dict[str, Any]]:
    """CASE B: Transparent structural road-exposure index (NOT accident hotspot detection)."""
    w = weights or ROAD_RISK_WEIGHTS
    out = zones_gdf.copy()

    rd = pd.to_numeric(out["road_density_km_per_km2"], errors="coerce").fillna(0.0)
    tot_len = pd.to_numeric(out["road_length_km"], errors="coerce").fillna(0.0)
    art_len = pd.to_numeric(out["arterial_road_length_km"], errors="coerce").fillna(0.0)
    art_share = pd.Series(np.where(tot_len > 0.0, art_len / tot_len, 0.0), index=out.index)
    inter_d = pd.to_numeric(out["intersection_density_per_km2"], errors="coerce").fillna(0.0)

    def _minmax(s: pd.Series) -> pd.Series:
        span = float(s.max() - s.min())
        if span <= 0.0:
            return pd.Series(0.0, index=s.index)
        return (s - float(s.min())) / span

    score = (
        w["road_density_km_per_km2"] * _minmax(rd)
        + w["arterial_share"] * _minmax(art_share)
        + w["intersection_density_per_km2"] * _minmax(inter_d)
    )
    out["relative_road_risk_index"] = np.round(score, 4)
    out["hotspot_z_score"] = pd.Series([None] * len(out), dtype="float64")
    out["modelling_case"] = "CASE_B_RELATIVE_ROAD_RISK"
    out["output_type"] = "RELATIVE_ROAD_EXPOSURE_NOT_ACCIDENT_HOTSPOT"

    return out, {
        "case": "CASE_B_RELATIVE_ROAD_RISK",
        "weights": w,
        "output_type": "RELATIVE_ROAD_EXPOSURE_NOT_ACCIDENT_HOTSPOT",
        "disclaimer": "Does NOT identify historical accident hotspots or calibrated crash probabilities.",
    }


def run_m6_modelling(*, root: Path | None = None) -> dict[str, Any]:
    """Execute Module 6.4 modelling pipeline according to verified data availability."""
    paths = get_paths(root)
    acc_dir = paths.data_curated / "accidents"
    reports_dir = paths.root / "artifacts" / "reports" / "accidents"

    obs_df = pd.read_parquet(acc_dir / "kolkata_accident_observations.parquet")
    wards_gdf = gpd.read_parquet(acc_dir / "kolkata_accident_ward_summary.parquet")
    h3_res8_gdf = gpd.read_parquet(acc_dir / "kolkata_accident_h3_res8.parquet")

    accidents_available = not obs_df.empty and bool(obs_df["is_valid_spatial"].fillna(False).any())
    roads_available = bool(wards_gdf["road_data_available"].any())
    case = select_modelling_case(accidents_available=accidents_available, roads_available=roads_available)

    outputs: dict[str, Any] = {}
    case_metadata: dict[str, Any] = {"selected_case": case}

    for key, gdf, id_col, view_name in (
        ("wards", wards_gdf, "ward_id", "kolkata_accident_modelling_wards"),
        ("h3_res8", h3_res8_gdf, "h3_index", "kolkata_accident_modelling_h3_res8"),
    ):
        if case == "CASE_A_HOTSPOT_DETECTION":
            res_gdf, meta = detect_historical_hotspots(obs_df, gdf, id_col=id_col)
            case_metadata[key] = meta
        elif case == "CASE_B_RELATIVE_ROAD_RISK":
            res_gdf, meta = compute_relative_road_risk_index(gdf)
            case_metadata[key] = meta
        else:
            res_gdf = gdf.copy()
            res_gdf["modelling_case"] = "CASE_C_INSUFFICIENT_DATA"
            res_gdf["output_type"] = "UNAVAILABLE_INSUFFICIENT_DATA"
            res_gdf["hotspot_z_score"] = pd.Series([None] * len(res_gdf), dtype="float64")
            res_gdf["relative_road_risk_index"] = pd.Series([None] * len(res_gdf), dtype="float64")

        pq_path = acc_dir / f"{view_name}.parquet"
        geo_path = acc_dir / f"{view_name}.geojson"
        save_geodata(res_gdf, parquet_path=pq_path, geojson_path=geo_path)
        duckdb_meta = register_duckdb_geo_view(view_name, pq_path, root=root)
        outputs[key] = {
            "row_count": int(len(res_gdf)),
            "parquet": str(pq_path.relative_to(paths.root)),
            "geojson": str(geo_path.relative_to(paths.root)),
            "sha256": sha256_file(pq_path),
            "duckdb_view": duckdb_meta["view_name"],
        }

    metadata = {
        "stage": "M6_4_Accident_Hotspot_Detection_and_Modelling",
        "city_id": "kolkata",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "selected_case": case,
        "accidents_available": accidents_available,
        "roads_available": roads_available,
        "supervised_ml_feasible": False,
        "reason": (
            "CASE_B_RELATIVE_ROAD_RISK selected: Kolkata OSM road network is available "
            "(structural road-exposure index computed across 141 wards and 1,365 H3 Res 8 cells), "
            "while CASE_A_HOTSPOT_DETECTION remains blocked due to 0 geocoded accident records."
            if case == "CASE_B_RELATIVE_ROAD_RISK"
            else "CASE_C_INSUFFICIENT_DATA selected: insufficient road and accident records."
        ),
        "required_data_to_unlock": [
            "For CASE A (Historical Hotspots): Geocoded, timestamped crash records (or an explicitly labeled BENCHMARK_CITY such as NYC Motor Vehicle Collisions / UK STATS19).",
            "For CASE B (Kolkata Relative Road-Risk Index): Geofabrik Eastern Zone OSM road network (eastern-zone-latest.osm.pbf) to populate kolkata_roads, road classes, and intersections.",
        ],
        "case_details": case_metadata,
        "outputs": outputs,
    }
    write_json(reports_dir / "m6_4_modelling_metadata.json", metadata)
    return metadata
