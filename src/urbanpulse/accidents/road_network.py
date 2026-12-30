"""Module 6 — Resumable Geofabrik OSM PBF Download & Kolkata Road Extraction."""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import httpx
import pandas as pd
import pyogrio

from urbanpulse.common.config import get_paths
from urbanpulse.geospatial.storage import register_duckdb_geo_view, sha256_file, write_json

GEOFABRIK_EASTERN_ZONE_PBF_URL = (
    "https://download.geofabrik.de/asia/india/eastern-zone-latest.osm.pbf"
)
GEOFABRIK_EASTERN_ZONE_MD5_URL = (
    "https://download.geofabrik.de/asia/india/eastern-zone-latest.osm.pbf.md5"
)

KOLKATA_BBOX_WGS84 = (88.20, 22.40, 88.50, 22.72)

VALID_HIGHWAY_CLASSES: frozenset[str] = frozenset(
    {
        "motorway",
        "motorway_link",
        "trunk",
        "trunk_link",
        "primary",
        "primary_link",
        "secondary",
        "secondary_link",
        "tertiary",
        "tertiary_link",
        "residential",
        "unclassified",
        "service",
        "living_street",
    }
)

_HSTORE_TAG_RE = re.compile(r'"([^"]+)"=>"([^"]*)"')


def _parse_other_tags(raw_tags: Any) -> dict[str, str]:
    if not isinstance(raw_tags, str) or not raw_tags:
        return {}
    return dict(_HSTORE_TAG_RE.findall(raw_tags))


def _md5_file(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_geofabrik_pbf(
    *,
    root: Path | None = None,
    url: str = GEOFABRIK_EASTERN_ZONE_PBF_URL,
    md5_url: str = GEOFABRIK_EASTERN_ZONE_MD5_URL,
) -> dict[str, Any]:
    """Download Geofabrik Eastern Zone PBF with HTTP Range resume and MD5/SHA-256 verification."""
    paths = get_paths(root)
    osm_dir = paths.data_raw / "geospatial" / "osm"
    osm_dir.mkdir(parents=True, exist_ok=True)
    dest_path = osm_dir / "eastern-zone-latest.osm.pbf"
    part_path = osm_dir / "eastern-zone-latest.osm.pbf.part"

    expected_md5: str | None = None
    with httpx.Client(follow_redirects=True, timeout=30.0) as client:
        try:
            md5_resp = client.get(md5_url)
            if md5_resp.status_code == 200:
                expected_md5 = md5_resp.text.strip().split()[0].lower()
        except Exception:
            expected_md5 = None

        if dest_path.exists() and expected_md5 and _md5_file(dest_path) == expected_md5:
            return {
                "pbf_path": str(dest_path),
                "source_url": url,
                "license": "ODbL (© OpenStreetMap contributors)",
                "bytes": int(dest_path.stat().st_size),
                "md5": expected_md5,
                "md5_verified": True,
                "sha256": sha256_file(dest_path),
                "resumed": False,
                "reused_existing": True,
            }

        existing_bytes = part_path.stat().st_size if part_path.exists() else 0
        headers = {"Range": f"bytes={existing_bytes}-"} if existing_bytes > 0 else {}
        with client.stream("GET", url, headers=headers, timeout=120.0) as resp:
            resp.raise_for_status()
            mode = "ab" if (existing_bytes > 0 and resp.status_code == 206) else "wb"
            with part_path.open(mode) as fh:
                for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                    fh.write(chunk)

    part_path.replace(dest_path)
    actual_md5 = _md5_file(dest_path)
    md5_ok = expected_md5 is None or actual_md5 == expected_md5
    if not md5_ok:
        raise ValueError(f"MD5 mismatch for {dest_path.name}: expected {expected_md5}, got {actual_md5}")

    return {
        "pbf_path": str(dest_path),
        "source_url": url,
        "license": "ODbL (© OpenStreetMap contributors)",
        "bytes": int(dest_path.stat().st_size),
        "md5": actual_md5,
        "md5_verified": expected_md5 is not None,
        "sha256": sha256_file(dest_path),
        "resumed": existing_bytes > 0,
        "reused_existing": False,
    }


def extract_kolkata_osm_roads(
    pbf_path: Path,
    *,
    root: Path | None = None,
) -> dict[str, Any]:
    """Stream-extract Kolkata OSM roads from PBF, clip to 141 KMC wards, and register in DuckDB."""
    paths = get_paths(root)
    wards_path = paths.data_processed / "geospatial" / "wards" / "kolkata_wards.parquet"
    wards_gdf = gpd.read_parquet(wards_path)
    if wards_gdf.crs is None or wards_gdf.crs.to_string() != "EPSG:4326":
        wards_gdf = wards_gdf.to_crs("EPSG:4326")

    # Stream-filter lines layer by Kolkata WGS84 bounding box using GDAL OSM driver
    raw_lines = pyogrio.read_dataframe(
        pbf_path,
        layer="lines",
        bbox=KOLKATA_BBOX_WGS84,
        columns=["osm_id", "name", "highway", "other_tags"],
    )
    raw_lines = raw_lines[raw_lines["highway"].isin(VALID_HIGHWAY_CLASSES)].copy()
    raw_lines = raw_lines[raw_lines.geometry.notna() & (~raw_lines.geometry.is_empty)].copy()
    if raw_lines.crs is None or raw_lines.crs.to_string() != "EPSG:4326":
        raw_lines = raw_lines.set_crs("EPSG:4326", allow_override=True)

    raw_count = int(len(raw_lines))
    raw_lines["osm_id"] = pd.to_numeric(raw_lines["osm_id"], errors="coerce")
    raw_lines = raw_lines.dropna(subset=["osm_id"]).drop_duplicates(subset=["osm_id"], keep="first").copy()
    raw_lines["osm_id"] = raw_lines["osm_id"].astype("int64")
    dedup_removed = raw_count - int(len(raw_lines))

    # Parse OSM infrastructure tags while strictly preserving missing attributes as None/NULL
    parsed_tags = [_parse_other_tags(v) for v in raw_lines["other_tags"]]
    for attr in ("lanes", "maxspeed", "surface", "lit", "bridge", "tunnel", "access", "oneway"):
        raw_lines[attr] = [t.get(attr) or None for t in parsed_tags]

    # Clip strictly to the 141 KMC municipal wards boundary
    wards_union = wards_gdf.geometry.union_all()
    clipped = gpd.clip(raw_lines, wards_union)
    clipped = clipped[clipped.geometry.notna() & (~clipped.geometry.is_empty)].copy()
    clipped = clipped[clipped.geometry.geom_type.isin(["LineString", "MultiLineString"])].copy()

    # Validate geometries and compute metric length (km) in EPSG:32645
    invalid_mask = ~clipped.geometry.is_valid
    if invalid_mask.any():
        clipped.loc[invalid_mask, "geometry"] = clipped.loc[invalid_mask, "geometry"].make_valid()
    clipped["highway_class"] = clipped["highway"].astype(str)
    clipped["length_km"] = clipped.to_crs("EPSG:32645").geometry.length / 1000.0
    clipped["city_id"] = "kolkata"
    clipped["source"] = "openstreetmap_geofabrik_eastern_zone"
    clipped["license"] = "ODbL (© OpenStreetMap contributors)"
    clipped["retrieved_at_utc"] = datetime.now(UTC).isoformat()

    keep_cols = [
        "osm_id",
        "name",
        "highway_class",
        "lanes",
        "maxspeed",
        "surface",
        "lit",
        "bridge",
        "tunnel",
        "access",
        "oneway",
        "length_km",
        "city_id",
        "source",
        "license",
        "retrieved_at_utc",
        "geometry",
    ]
    roads_out = gpd.GeoDataFrame(clipped[keep_cols], crs="EPSG:4326").reset_index(drop=True)

    proc_dir = paths.data_processed / "geospatial" / "roads"
    proc_dir.mkdir(parents=True, exist_ok=True)
    pq_path = proc_dir / "kolkata_roads.parquet"
    roads_out.to_parquet(pq_path, index=False)
    register_duckdb_geo_view("kolkata_roads", pq_path, root=root)

    attr_completeness = {
        attr: round(float(roads_out[attr].notna().mean() * 100.0), 2)
        for attr in ("name", "lanes", "maxspeed", "surface", "lit", "bridge", "tunnel", "access", "oneway")
    }
    manifest = {
        "dataset_id": "kolkata_roads",
        "city_id": "kolkata",
        "source_url": GEOFABRIK_EASTERN_ZONE_PBF_URL,
        "license": "ODbL (© OpenStreetMap contributors)",
        "crs": "EPSG:4326",
        "metric_crs": "EPSG:32645",
        "raw_bbox_road_count": raw_count,
        "duplicates_removed": dedup_removed,
        "clipped_ward_road_count": int(len(roads_out)),
        "total_length_km": round(float(roads_out["length_km"].sum()), 3),
        "highway_class_counts": {str(k): int(v) for k, v in roads_out["highway_class"].value_counts().items()},
        "attribute_completeness_pct": attr_completeness,
        "parquet": str(pq_path.relative_to(paths.root)),
        "sha256": sha256_file(pq_path),
        "retrieved_at_utc": datetime.now(UTC).isoformat(),
    }
    write_json(proc_dir / "kolkata_roads_manifest.json", manifest)
    return manifest
