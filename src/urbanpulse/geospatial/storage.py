"""Geospatial storage helpers: GeoParquet, GeoJSON, manifests, reports, DuckDB."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import duckdb
import geopandas as gpd

from urbanpulse.common.config import get_paths


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_geo_dirs(root: Path | None = None) -> dict[str, Path]:
    paths = get_paths(root)
    dirs = {
        "raw_wards": paths.data_raw / "geospatial" / "wards",
        "raw_osm": paths.data_raw / "geospatial" / "osm",
        "raw_elevation": paths.data_raw / "geospatial" / "elevation",
        "proc_wards": paths.data_processed / "geospatial" / "wards",
        "proc_roads": paths.data_processed / "geospatial" / "roads",
        "proc_waterways": paths.data_processed / "geospatial" / "waterways",
        "proc_elevation": paths.data_processed / "geospatial" / "elevation",
        "curated": paths.data_curated / "geospatial",
        "reports": paths.root / "artifacts" / "reports" / "geospatial",
        "warehouse_dir": paths.warehouse_db.parent,
    }
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    return dirs


def save_geodata(
    gdf: gpd.GeoDataFrame,
    *,
    parquet_path: Path,
    geojson_path: Path | None = None,
) -> dict[str, int]:
    """Persist GeoDataFrame to GeoParquet and optional GeoJSON (`EPSG:4326`)."""
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(parquet_path, index=False)
    sizes = {"parquet_bytes": int(parquet_path.stat().st_size)}
    if geojson_path is not None:
        geojson_path.parent.mkdir(parents=True, exist_ok=True)
        out_geo = gdf.to_crs("EPSG:4326") if gdf.crs and gdf.crs.to_string() != "EPSG:4326" else gdf
        out_geo.to_file(geojson_path, driver="GeoJSON")
        sizes["geojson_bytes"] = int(geojson_path.stat().st_size)
    return sizes


def write_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def load_geo_quality_reports(root: Path | None = None) -> list[dict[str, Any]]:
    reports_dir = get_paths(root).root / "artifacts" / "reports" / "geospatial"
    if not reports_dir.exists():
        return []
    return [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(reports_dir.glob("*_quality_report.json"))
    ]


def register_duckdb_geo_view(
    view_name: str,
    parquet_path: Path,
    *,
    root: Path | None = None,
) -> dict[str, Any]:
    """Register a GeoParquet dataset as a DuckDB view and report spatial extension status."""
    db_path = get_paths(root).warehouse_db
    db_path.parent.mkdir(parents=True, exist_ok=True)
    escaped = str(parquet_path.resolve()).replace("'", "''")
    safe_view = "".join(c if c.isalnum() or c == "_" else "_" for c in view_name)
    con = duckdb.connect(str(db_path))
    spatial_loaded = False
    try:
        try:
            con.execute("LOAD spatial;")
            spatial_loaded = True
        except Exception:
            spatial_loaded = False
        con.execute(
            f"CREATE OR REPLACE VIEW {safe_view} AS SELECT * FROM read_parquet('{escaped}')"
        )
        cnt_row = con.execute(f"SELECT COUNT(*) FROM {safe_view}").fetchone()
        row_count = int(cnt_row[0]) if cnt_row else 0
    finally:
        con.close()
    return {
        "view_name": safe_view,
        "row_count": row_count,
        "duckdb_spatial_loaded": spatial_loaded,
        "fallback": None if spatial_loaded else "GeoPandas/Shapely spatial processing",
    }
