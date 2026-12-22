"""M1.3.2 — OpenStreetMap roads and waterways ingestion via Overpass API."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import httpx
from shapely.geometry import LineString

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

logger = get_logger("urbanpulse.geospatial.osm")

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)

ROAD_CLASSES = (
    "motorway",
    "trunk",
    "primary",
    "secondary",
    "tertiary",
    "residential",
    "unclassified",
    "service",
)

WATERWAY_CLASSES = (
    "river",
    "canal",
    "stream",
    "drain",
    "ditch",
    "tidal_channel",
)


def _build_pilot_bbox(city_bounds: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """Return `(south, west, north, east)` bbox for Overpass QL."""
    return city_bounds


def _query_overpass(
    query: str,
    *,
    timeout: float = 35.0,
    max_retries: int = 2,
    client: httpx.Client | None = None,
) -> tuple[dict[str, Any], str]:
    """Execute Overpass QL query with retry & mirror fallback."""
    last_err = "No endpoint attempted"
    owns = client is None
    http_client = client or httpx.Client(timeout=timeout)
    headers = {
        "User-Agent": "UrbanPulse-AI/0.1 (geospatial-data-engineering-pilot)",
        "Accept": "application/json",
    }
    try:
        for endpoint in OVERPASS_ENDPOINTS:
            for attempt in range(1, max_retries + 1):
                try:
                    resp = http_client.post(endpoint, data={"data": query}, headers=headers)
                    if resp.status_code in {429, 502, 503, 504}:
                        last_err = f"HTTP {resp.status_code} from {endpoint}"
                        if attempt < max_retries:
                            time.sleep(2.0 * attempt)
                            continue
                        break
                    resp.raise_for_status()
                    text = resp.text.strip()
                    if not text.startswith("{"):
                        last_err = f"Non-JSON response from {endpoint}: {text[:120]}"
                        break
                    return resp.json(), endpoint
                except Exception as exc:
                    last_err = f"{type(exc).__name__}: {exc}"
                    if attempt < max_retries:
                        time.sleep(2.0 * attempt)
                        continue
                    break
    finally:
        if owns:
            http_client.close()
    raise RuntimeError(f"Overpass query failed across mirrors: {last_err}")


def parse_overpass_lines(
    payload: dict[str, Any],
    *,
    feature_tag: str,
    city_id: str,
    retrieved_at: str,
) -> gpd.GeoDataFrame:
    """Convert Overpass `out geom;` JSON ways into a deduplicated GeoDataFrame."""
    elements = payload.get("elements", [])
    rows: list[dict[str, Any]] = []
    for elem in elements:
        if elem.get("type") != "way":
            continue
        geom_coords = elem.get("geometry") or []
        if len(geom_coords) < 2:
            continue
        coords = [(float(pt["lon"]), float(pt["lat"])) for pt in geom_coords if "lon" in pt and "lat" in pt]
        if len(coords) < 2:
            continue
        tags = elem.get("tags") or {}
        rows.append(
            {
                "osm_id": int(elem["id"]),
                f"{feature_tag}_class": str(tags.get(feature_tag, "unknown")),
                "name": tags.get("name"),
                "oneway": tags.get("oneway"),
                "maxspeed": tags.get("maxspeed"),
                "lanes": tags.get("lanes"),
                "surface": tags.get("surface"),
                "city_id": city_id,
                "source": "openstreetmap_overpass",
                "license": "ODbL (© OpenStreetMap contributors)",
                "retrieved_at_utc": retrieved_at,
                "geometry": LineString(coords),
            }
        )
    if not rows:
        return gpd.GeoDataFrame(
            columns=["osm_id", f"{feature_tag}_class", "name", "city_id", "source", "geometry"],
            crs="EPSG:4326",
        )
    return gpd.GeoDataFrame(rows, crs="EPSG:4326")


def ingest_osm_roads_and_waterways(
    city_id: str = "kolkata",
    *,
    pilot_bbox: tuple[float, float, float, float] | None = None,
    root: Path | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Ingest OSM road network & waterways for the Kolkata bounding box.

    `pilot_bbox` is `(south, west, north, east)`. Defaults to a representative
    Central/South Kolkata box for polite Overpass API usage.
    """
    city = load_city_config(city_id, root=root)
    dirs = ensure_geo_dirs(root)
    retrieved_at = datetime.now(UTC).isoformat()

    # Use configured bounds by default for waterways and core road classes
    if pilot_bbox is not None:
        south, west, north, east = pilot_bbox
    else:
        south, west, north, east = (
            city.bounds.min_lat,
            city.bounds.min_lon,
            city.bounds.max_lat,
            city.bounds.max_lon,
        )

    road_regex = "|".join(ROAD_CLASSES)
    waterway_regex = "|".join(WATERWAY_CLASSES)
    # Compact single Overpass query for roads (all requested classes within city bounds)
    road_query = f"""[out:json][timeout:60];
(
  way["highway"~"^({road_regex})$"]({south},{west},{north},{east});
);
out geom;"""
    waterway_query = f"""[out:json][timeout:60];
(
  way["waterway"~"^({waterway_regex})$"]({south},{west},{north},{east});
);
out geom;"""

    ts_tag = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    results: dict[str, Any] = {}

    # 1. Roads
    road_payload, road_ep = _query_overpass(road_query, client=client)
    road_raw_path = dirs["raw_osm"] / f"{city.city_id}_osm_roads_raw_{ts_tag}.json"
    write_json(road_raw_path, road_payload)
    roads_gdf = parse_overpass_lines(road_payload, feature_tag="highway", city_id=city.city_id, retrieved_at=retrieved_at)
    roads_gdf, road_q = validate_and_report_geometries(
        roads_gdf,
        dataset_name="osm_roads",
        city_id=city.city_id,
        source=road_ep,
        expected_crs=city.storage_crs,
        id_column="osm_id",
        bounds=city.bounds,
    )
    if not roads_gdf.empty:
        roads_gdf = roads_gdf.drop_duplicates(subset=["osm_id"], keep="first").reset_index(drop=True)
        roads_gdf["length_km"] = (roads_gdf.to_crs(city.metric_crs).geometry.length / 1000.0).round(4)
    else:
        roads_gdf["length_km"] = 0.0

    r_parquet = dirs["proc_roads"] / f"{city.city_id}_roads.parquet"
    r_geojson = dirs["proc_roads"] / f"{city.city_id}_roads.geojson"
    r_sizes = save_geodata(roads_gdf, parquet_path=r_parquet, geojson_path=r_geojson)
    r_duck = register_duckdb_view("v_kolkata_roads", r_parquet, root=root)

    road_class_counts = (
        roads_gdf["highway_class"].value_counts().to_dict() if not roads_gdf.empty else {}
    )
    road_q["total_length_km"] = round(float(roads_gdf["length_km"].sum()), 2) if not roads_gdf.empty else 0.0
    road_q["class_counts"] = {str(k): int(v) for k, v in road_class_counts.items()}
    road_q["duckdb"] = r_duck
    road_manifest = {
        "dataset": "osm_roads",
        "city_id": city.city_id,
        "source_url": road_ep,
        "license": "ODbL (© OpenStreetMap contributors)",
        "bbox_swne": [south, west, north, east],
        "raw_file": road_raw_path.name,
        "raw_sha256": sha256_file(road_raw_path),
        "feature_count": int(len(roads_gdf)),
        "total_length_km": road_q["total_length_km"],
        "class_counts": road_q["class_counts"],
        "sizes": r_sizes,
        "retrieved_at_utc": retrieved_at,
    }
    write_json(dirs["proc_roads"] / f"{city.city_id}_roads_manifest.json", road_manifest)
    write_json(dirs["reports"] / f"{city.city_id}_roads_quality_report.json", road_q)
    results["roads"] = {"manifest": road_manifest, "quality_report": road_q}

    # 2. Waterways
    ww_payload, ww_ep = _query_overpass(waterway_query, client=client)
    ww_raw_path = dirs["raw_osm"] / f"{city.city_id}_osm_waterways_raw_{ts_tag}.json"
    write_json(ww_raw_path, ww_payload)
    ww_gdf = parse_overpass_lines(ww_payload, feature_tag="waterway", city_id=city.city_id, retrieved_at=retrieved_at)
    ww_gdf, ww_q = validate_and_report_geometries(
        ww_gdf,
        dataset_name="osm_waterways",
        city_id=city.city_id,
        source=ww_ep,
        expected_crs=city.storage_crs,
        id_column="osm_id",
        bounds=city.bounds,
    )
    if not ww_gdf.empty:
        ww_gdf = ww_gdf.drop_duplicates(subset=["osm_id"], keep="first").reset_index(drop=True)
        ww_gdf["length_km"] = (ww_gdf.to_crs(city.metric_crs).geometry.length / 1000.0).round(4)
    else:
        ww_gdf["length_km"] = 0.0

    w_parquet = dirs["proc_waterways"] / f"{city.city_id}_waterways.parquet"
    w_geojson = dirs["proc_waterways"] / f"{city.city_id}_waterways.geojson"
    w_sizes = save_geodata(ww_gdf, parquet_path=w_parquet, geojson_path=w_geojson)
    w_duck = register_duckdb_view("v_kolkata_waterways", w_parquet, root=root)

    ww_class_counts = (
        ww_gdf["waterway_class"].value_counts().to_dict() if not ww_gdf.empty else {}
    )
    ww_q["total_length_km"] = round(float(ww_gdf["length_km"].sum()), 2) if not ww_gdf.empty else 0.0
    ww_q["class_counts"] = {str(k): int(v) for k, v in ww_class_counts.items()}
    ww_q["duckdb"] = w_duck
    ww_manifest = {
        "dataset": "osm_waterways",
        "city_id": city.city_id,
        "source_url": ww_ep,
        "license": "ODbL (© OpenStreetMap contributors)",
        "bbox_swne": [south, west, north, east],
        "raw_file": ww_raw_path.name,
        "raw_sha256": sha256_file(ww_raw_path),
        "feature_count": int(len(ww_gdf)),
        "total_length_km": ww_q["total_length_km"],
        "class_counts": ww_q["class_counts"],
        "sizes": w_sizes,
        "retrieved_at_utc": retrieved_at,
    }
    write_json(dirs["proc_waterways"] / f"{city.city_id}_waterways_manifest.json", ww_manifest)
    write_json(dirs["reports"] / f"{city.city_id}_waterways_quality_report.json", ww_q)
    results["waterways"] = {"manifest": ww_manifest, "quality_report": ww_q}

    log_event(
        logger,
        logging.INFO,
        "osm_ingestion_complete",
        roads=len(roads_gdf),
        roads_km=road_q["total_length_km"],
        waterways=len(ww_gdf),
        waterways_km=ww_q["total_length_km"],
    )
    return results
