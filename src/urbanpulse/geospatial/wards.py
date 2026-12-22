"""M1.3.1 — Kolkata Municipal Corporation (KMC) ward boundary ingestion."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import httpx

from urbanpulse.common.config import load_city_config
from urbanpulse.common.logging_utils import get_logger, log_event
from urbanpulse.geospatial.storage import (
    ensure_geo_dirs,
    save_geodata,
    sha256_file,
    write_json,
)
from urbanpulse.geospatial.storage import register_duckdb_geo_view as register_duckdb_view
from urbanpulse.geospatial.validation import validate_and_report_geometries

logger = get_logger("urbanpulse.geospatial.wards")

DATAMEET_KOLKATA_WARDS_URL = (
    "https://raw.githubusercontent.com/datameet/Municipal_Spatial_Data/master/Kolkata/kolkata.geojson"
)


def _detect_ward_id_column(gdf: gpd.GeoDataFrame) -> str | None:
    for candidate in ("ward_no", "WARD_NO", "WARD", "ward", "Ward_No", "ward_id", "OBJECTID", "NAME", "name"):
        if candidate in gdf.columns:
            return candidate
    return None


def ingest_ward_boundaries(
    city_id: str = "kolkata",
    *,
    source_url: str = DATAMEET_KOLKATA_WARDS_URL,
    raw_input_path: Path | None = None,
    root: Path | None = None,
    timeout: float = 180.0,
) -> dict[str, Any]:
    """Ingest, validate, compute metric area/bbox, and store KMC ward polygons."""
    city = load_city_config(city_id, root=root)
    dirs = ensure_geo_dirs(root)
    retrieved_at = datetime.now(UTC).isoformat()

    if raw_input_path is not None:
        raw_path = raw_input_path
    else:
        ts_tag = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        raw_path = dirs["raw_wards"] / f"{city.city_id}_kmc_wards_raw_{ts_tag}.geojson"
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(source_url)
            resp.raise_for_status()
            raw_path.write_bytes(resp.content)

    raw_sha = sha256_file(raw_path)
    gdf = gpd.read_file(raw_path)
    id_col = _detect_ward_id_column(gdf)

    # Standardize ward_id without discarding original identifier columns
    if id_col is not None:
        gdf["ward_id"] = gdf[id_col].astype(str).str.strip()
        gdf["original_ward_id_column"] = id_col
    else:
        gdf["ward_id"] = [f"ward_{i + 1}" for i in range(len(gdf))]
        gdf["original_ward_id_column"] = "synthetic_index_fallback"

    gdf, q_report = validate_and_report_geometries(
        gdf,
        dataset_name="kmc_ward_boundaries",
        city_id=city.city_id,
        source=source_url,
        expected_crs=city.storage_crs,
        id_column="ward_id",
        bounds=city.bounds,
        repair_invalid=True,
    )

    # Metric area calculation in local projected CRS (UTM 45N / EPSG:32645 for Kolkata)
    projected = gdf.to_crs(city.metric_crs)
    gdf["area_km2"] = (projected.geometry.area / 1_000_000.0).round(4)

    # Per-ward bounding box in WGS84
    b = gdf.geometry.bounds
    gdf["bbox_min_lon"] = b["minx"].round(6)
    gdf["bbox_min_lat"] = b["miny"].round(6)
    gdf["bbox_max_lon"] = b["maxx"].round(6)
    gdf["bbox_max_lat"] = b["maxy"].round(6)
    gdf["city_id"] = city.city_id
    gdf["source"] = "datameet_municipal_spatial_data"
    gdf["license"] = "CC BY 4.0 / Community DataMeet repository (verify repo README)"
    gdf["retrieved_at_utc"] = retrieved_at

    parquet_path = dirs["proc_wards"] / f"{city.city_id}_wards.parquet"
    geojson_path = dirs["proc_wards"] / f"{city.city_id}_wards.geojson"
    sizes = save_geodata(gdf, parquet_path=parquet_path, geojson_path=geojson_path)
    duck_info = register_duckdb_view("v_kolkata_wards", parquet_path, root=root)

    distinct_wards = int(gdf["ward_id"].nunique())
    q_report["distinct_wards"] = distinct_wards
    q_report["total_area_km2"] = round(float(gdf["area_km2"].sum()), 3)
    q_report["original_ward_id_column"] = id_col
    q_report["matches_141_wards"] = distinct_wards == 141
    q_report["duckdb"] = duck_info

    manifest = {
        "dataset": "kmc_ward_boundaries",
        "city_id": city.city_id,
        "source_url": source_url,
        "license": "DataMeet Municipal Spatial Data (community open repository)",
        "raw_file": raw_path.name,
        "raw_sha256": raw_sha,
        "storage_crs": city.storage_crs,
        "metric_crs": city.metric_crs,
        "feature_count": int(len(gdf)),
        "distinct_wards": distinct_wards,
        "total_area_km2": q_report["total_area_km2"],
        "total_bounds": q_report["total_bounds"],
        "geometry_types": q_report["geometry_types"],
        "sizes": sizes,
        "retrieved_at_utc": retrieved_at,
        "duckdb": duck_info,
    }
    write_json(dirs["proc_wards"] / f"{city.city_id}_wards_manifest.json", manifest)
    write_json(dirs["reports"] / f"{city.city_id}_wards_quality_report.json", q_report)

    log_event(
        logger,
        logging.INFO,
        "wards_ingestion_complete",
        feature_count=len(gdf),
        distinct_wards=distinct_wards,
        area_km2=q_report["total_area_km2"],
        repaired=q_report["geometries_repaired"],
    )
    return {"manifest": manifest, "quality_report": q_report}
