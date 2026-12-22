"""Typed FastAPI geospatial endpoints returning real stored GeoParquet/GeoJSON data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import geopandas as gpd
from fastapi import APIRouter, HTTPException, Query

from app.core.settings import get_settings
from app.schemas.geospatial import GeoQualityResponse, GeospatialSummaryResponse
from urbanpulse.common.config import get_paths, load_city_config
from urbanpulse.geospatial.storage import load_geo_quality_reports

router = APIRouter(prefix="/api/v1/geospatial", tags=["geospatial"])


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return dict(json.loads(path.read_text(encoding="utf-8")))


def _gdf_to_geojson_page(
    gdf: gpd.GeoDataFrame,
    *,
    offset: int,
    limit: int,
) -> dict[str, Any]:
    total = int(len(gdf))
    page = gdf.iloc[offset : offset + limit].copy()
    if page.crs and page.crs.to_string() != "EPSG:4326":
        page = page.to_crs("EPSG:4326")
    fc = json.loads(page.to_json())
    fc["total"] = total
    fc["offset"] = offset
    fc["limit"] = limit
    return dict(fc)


@router.get("/summary", response_model=GeospatialSummaryResponse)
def geospatial_summary() -> GeospatialSummaryResponse:
    settings = get_settings()
    city = load_city_config(settings.default_city)
    paths = get_paths()
    cid = city.city_id

    return GeospatialSummaryResponse(
        city_id=cid,
        storage_crs=city.storage_crs,
        metric_crs=city.metric_crs,
        wards=_load_json(paths.data_processed / "geospatial" / "wards" / f"{cid}_wards_manifest.json"),
        roads=_load_json(paths.data_processed / "geospatial" / "roads" / f"{cid}_roads_manifest.json"),
        waterways=_load_json(paths.data_processed / "geospatial" / "waterways" / f"{cid}_waterways_manifest.json"),
        elevation=_load_json(paths.data_processed / "geospatial" / "elevation" / f"{cid}_elevation_manifest.json"),
        h3=_load_json(paths.data_curated / "geospatial" / f"{cid}_h3_manifest.json"),
    )


@router.get("/wards")
def get_wards(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    settings = get_settings()
    cid = settings.default_city
    parquet_path = get_paths().data_processed / "geospatial" / "wards" / f"{cid}_wards.parquet"
    if not parquet_path.exists():
        raise HTTPException(status_code=404, detail="Ward boundaries not ingested yet.")
    gdf = gpd.read_parquet(parquet_path)
    return _gdf_to_geojson_page(gdf, offset=offset, limit=limit)


@router.get("/wards/{ward_id}")
def get_ward_by_id(ward_id: str) -> dict[str, Any]:
    settings = get_settings()
    cid = settings.default_city
    parquet_path = get_paths().data_processed / "geospatial" / "wards" / f"{cid}_wards.parquet"
    if not parquet_path.exists():
        raise HTTPException(status_code=404, detail="Ward boundaries not ingested yet.")
    gdf = gpd.read_parquet(parquet_path)
    match = gdf[gdf["ward_id"].astype(str) == str(ward_id)]
    if match.empty:
        raise HTTPException(status_code=404, detail=f"Ward '{ward_id}' not found.")
    return _gdf_to_geojson_page(match, offset=0, limit=1)


@router.get("/roads/summary")
def get_roads_summary() -> dict[str, Any]:
    settings = get_settings()
    cid = settings.default_city
    manifest = _load_json(
        get_paths().data_processed / "geospatial" / "roads" / f"{cid}_roads_manifest.json"
    )
    if manifest is None:
        raise HTTPException(status_code=404, detail="OSM roads not ingested yet.")
    return {
        k: v
        for k, v in manifest.items()
        if k not in {"raw_file", "raw_sha256"}
    }


@router.get("/waterways/summary")
def get_waterways_summary() -> dict[str, Any]:
    settings = get_settings()
    cid = settings.default_city
    manifest = _load_json(
        get_paths().data_processed / "geospatial" / "waterways" / f"{cid}_waterways_manifest.json"
    )
    if manifest is None:
        raise HTTPException(status_code=404, detail="OSM waterways not ingested yet.")
    return {
        k: v
        for k, v in manifest.items()
        if k not in {"raw_file", "raw_sha256"}
    }


@router.get("/elevation/summary")
def get_elevation_summary() -> dict[str, Any]:
    settings = get_settings()
    cid = settings.default_city
    manifest = _load_json(
        get_paths().data_processed / "geospatial" / "elevation" / f"{cid}_elevation_manifest.json"
    )
    if manifest is None:
        raise HTTPException(status_code=404, detail="Elevation DEM not ingested yet.")
    return {
        k: v
        for k, v in manifest.items()
        if k not in {"raw_file", "raw_sha256", "slope_file"}
    }


@router.get("/h3")
def get_h3_cells(
    resolution: int = Query(default=7, ge=7, le=8),
    ward_id: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=2000),
) -> dict[str, Any]:
    settings = get_settings()
    cid = settings.default_city
    parquet_path = get_paths().data_curated / "geospatial" / f"{cid}_h3_res{resolution}.parquet"
    if not parquet_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"H3 grid at resolution {resolution} not built yet.",
        )
    gdf = gpd.read_parquet(parquet_path)
    if ward_id is not None:
        gdf = gdf[
            gdf["intersecting_wards"]
            .astype(str)
            .apply(lambda s: ward_id in [w.strip() for w in s.split(",") if w.strip()])
        ]
    return _gdf_to_geojson_page(gdf, offset=offset, limit=limit)


@router.get("/quality", response_model=GeoQualityResponse)
def get_geospatial_quality() -> GeoQualityResponse:
    reports = load_geo_quality_reports()
    return GeoQualityResponse(count=len(reports), reports=reports)
