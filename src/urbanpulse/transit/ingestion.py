"""Module 7.2 — Resumable NYC MTA, NYC ERA5 Weather & Kolkata Transit Infrastructure Ingestion."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import geopandas as gpd
import h3
import httpx
import pandas as pd
import pyogrio

from urbanpulse.common.config import get_paths
from urbanpulse.ingestion.http_client import fetch_json_with_retry
from urbanpulse.transit.models import (
    EXPECTED_EASTERN_ZONE_PBF_MD5,
    KOLKATA_BBOX_WGS84,
    NYC_CENTER_LAT,
    NYC_CENTER_LON,
    NYC_MTA_ENDPOINT,
    NYC_TIMEZONE,
    NYC_WEATHER_VARIABLES,
    OPEN_METEO_ARCHIVE_URL,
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


def _month_windows(start_date: str, end_date: str) -> list[tuple[str, str, str]]:
    """Split `[start_date, end_date]` into `(label_yyyy_mm, month_start, month_end)` tuples."""
    cur = date.fromisoformat(start_date)
    end_d = date.fromisoformat(end_date)
    windows: list[tuple[str, str, str]] = []
    while cur <= end_d:
        next_month = date(cur.year + (1 if cur.month == 12 else 0), 1 if cur.month == 12 else cur.month + 1, 1)
        m_end = min(end_d, next_month - timedelta(days=1))
        windows.append((f"{cur.year:04d}_{cur.month:02d}", cur.isoformat(), m_end.isoformat()))
        cur = next_month
    return windows


def fetch_nyc_mta_ridership_month(
    month_start: str,
    month_end: str,
    *,
    endpoint: str = NYC_MTA_ENDPOINT,
    page_limit: int = 50000,
    throttle_seconds: float = 0.2,
    client: httpx.Client | None = None,
) -> pd.DataFrame:
    """Paginate SoQL-aggregated hourly NYC MTA ridership for `[month_start, month_end]`."""
    where_clause = (
        f"transit_timestamp between '{month_start}T00:00:00' and '{month_end}T23:59:59'"
    )
    select_clause = (
        "transit_timestamp,station_complex_id,station_complex,borough,"
        "latitude,longitude,SUM(ridership) AS ridership,SUM(transfers) AS transfers"
    )
    group_clause = "transit_timestamp,station_complex_id,station_complex,borough,latitude,longitude"

    rows: list[dict[str, Any]] = []
    offset = 0
    while True:
        params = {
            "$select": select_clause,
            "$where": where_clause,
            "$group": group_clause,
            "$order": "transit_timestamp,station_complex_id",
            "$limit": page_limit,
            "$offset": offset,
        }
        payload = fetch_json_with_retry(
            endpoint,
            params=params,
            timeout=60.0,
            max_retries=4,
            throttle_seconds=throttle_seconds if offset > 0 else 0.0,
            client=client,
        )
        batch = payload if isinstance(payload, list) else []
        if not batch:
            break
        rows.extend(batch)
        if len(batch) < page_limit:
            break
        offset += page_limit

    return pd.DataFrame(rows)


def ingest_nyc_mta_ridership(
    *,
    start_date: str = "2025-12-01",
    end_date: str = "2026-11-30",
    page_limit: int = 50000,
    throttle_seconds: float = 0.2,
    resume: bool = True,
    root: Path | None = None,
    client: httpx.Client | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Incrementally ingest 12 months of NYC MTA hourly ridership with monthly checkpoints."""
    paths = get_paths(root)
    ckpt_dir = paths.data_raw / "transit" / "nyc_mta" / "checkpoints"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    windows = _month_windows(start_date, end_date)
    frames: list[pd.DataFrame] = []
    reused_months: list[str] = []
    fetched_months: list[str] = []

    for label, m_start, m_end in windows:
        ckpt_path = ckpt_dir / f"mta_{label}.parquet"
        if resume and ckpt_path.exists():
            df_m = pd.read_parquet(ckpt_path)
            reused_months.append(label)
        else:
            df_m = fetch_nyc_mta_ridership_month(
                m_start,
                m_end,
                page_limit=page_limit,
                throttle_seconds=throttle_seconds,
                client=client,
            )
            df_m.to_parquet(ckpt_path, index=False)
            fetched_months.append(label)
        if not df_m.empty:
            frames.append(df_m)

    combined = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    return combined, {
        "months_total": len(windows),
        "reused_checkpoint_months": reused_months,
        "fetched_months": fetched_months,
        "raw_aggregated_rows": int(len(combined)),
    }


def ingest_nyc_weather(
    *,
    start_date: str = "2025-12-01",
    end_date: str = "2026-11-30",
    root: Path | None = None,
    client: httpx.Client | None = None,
) -> tuple[dict[str, Any], Path]:
    """Fetch matching Open-Meteo ERA5 hourly weather for NYC."""
    paths = get_paths(root)
    raw_dir = paths.data_raw / "transit" / "nyc_weather"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / f"nyc_era5_{start_date}_to_{end_date}.json"

    if raw_path.exists():
        return json.loads(raw_path.read_text(encoding="utf-8")), raw_path

    params = {
        "latitude": NYC_CENTER_LAT,
        "longitude": NYC_CENTER_LON,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": ",".join(NYC_WEATHER_VARIABLES),
        "timezone": NYC_TIMEZONE,
    }
    payload = fetch_json_with_retry(
        OPEN_METEO_ARCHIVE_URL,
        params=params,
        timeout=60.0,
        max_retries=4,
        client=client,
    )
    if not isinstance(payload, dict):
        raise ValueError("Unexpected non-dict payload from Open-Meteo NYC archive.")
    raw_path.write_text(json.dumps(payload), encoding="utf-8")
    return payload, raw_path


def ingest_kolkata_transit_infrastructure(
    *,
    root: Path | None = None,
    pbf_path_override: Path | None = None,
) -> tuple[gpd.GeoDataFrame, dict[str, Any]]:
    """Extract Kolkata bus stops, subway & public-transport nodes from verified local PBF."""
    paths = get_paths(root)
    pbf_path = pbf_path_override or (paths.data_raw / "geospatial" / "osm" / "eastern-zone-latest.osm.pbf")
    if not pbf_path.exists():
        raise FileNotFoundError(f"Required Geofabrik PBF missing: {pbf_path}")

    pbf_md5 = _md5_file(pbf_path)
    md5_ok = pbf_md5 == EXPECTED_EASTERN_ZONE_PBF_MD5

    pts = pyogrio.read_dataframe(
        pbf_path,
        layer="points",
        bbox=KOLKATA_BBOX_WGS84,
        columns=["osm_id", "name", "highway", "other_tags"],
    )
    if pts.crs is None or pts.crs.to_string() != "EPSG:4326":
        pts = pts.set_crs("EPSG:4326", allow_override=True)

    ot = pts["other_tags"].fillna("")
    is_bus_stop = pts["highway"] == "bus_stop"
    is_subway = ot.str.contains("subway", case=False)
    is_pt = ot.str.contains("public_transport", case=False)
    transit_pts = pts.loc[is_bus_stop | is_subway | is_pt].copy()
    transit_pts = transit_pts[transit_pts.geometry.notna() & (~transit_pts.geometry.is_empty)].copy()
    transit_pts["osm_id"] = pd.to_numeric(transit_pts["osm_id"], errors="coerce")
    transit_pts = transit_pts.dropna(subset=["osm_id"]).drop_duplicates(subset=["osm_id"], keep="first").copy()
    transit_pts["osm_id"] = transit_pts["osm_id"].astype("int64")

    # Classify stop type strictly from OSM tags
    sub_ot = transit_pts["other_tags"].fillna("")
    stop_type = []
    for hw, raw_tag in zip(transit_pts["highway"], sub_ot, strict=True):
        if hw == "bus_stop":
            stop_type.append("bus_stop")
        elif "subway" in raw_tag.lower():
            stop_type.append("subway_node")
        else:
            stop_type.append("public_transport_node")
    transit_pts["stop_type"] = stop_type

    parsed_tags = [_parse_other_tags(v) for v in transit_pts["other_tags"]]
    transit_pts["operator"] = [t.get("operator") or None for t in parsed_tags]
    transit_pts["network"] = [t.get("network") or None for t in parsed_tags]
    transit_pts["railway_tag"] = [t.get("railway") or None for t in parsed_tags]
    transit_pts["public_transport_tag"] = [t.get("public_transport") or None for t in parsed_tags]

    # Spatially associate with 141 KMC wards & H3 Res 7 / Res 8
    wards_path = paths.data_processed / "geospatial" / "wards" / "kolkata_wards.parquet"
    wards_gdf = gpd.read_parquet(wards_path)
    if wards_gdf.crs is None or wards_gdf.crs.to_string() != "EPSG:4326":
        wards_gdf = wards_gdf.to_crs("EPSG:4326")

    joined = gpd.sjoin(
        transit_pts.drop(columns=["other_tags"]),
        wards_gdf[["ward_id", "geometry"]],
        how="inner",
        predicate="within",
    )
    joined = joined[~joined.index.duplicated(keep="first")].copy()
    if "index_right" in joined.columns:
        joined = joined.drop(columns=["index_right"])

    joined["latitude"] = joined.geometry.y.astype("float64")
    joined["longitude"] = joined.geometry.x.astype("float64")
    joined["h3_res7"] = [
        h3.latlng_to_cell(float(lat), float(lon), 7)
        for lat, lon in zip(joined["latitude"], joined["longitude"], strict=True)
    ]
    joined["h3_res8"] = [
        h3.latlng_to_cell(float(lat), float(lon), 8)
        for lat, lon in zip(joined["latitude"], joined["longitude"], strict=True)
    ]
    joined["city"] = "kolkata"
    joined["source"] = "openstreetmap_geofabrik_eastern_zone"
    joined["source_type"] = "INFRASTRUCTURE"
    joined["license"] = "ODbL (© OpenStreetMap contributors)"
    joined["retrieved_at_utc"] = datetime.now(UTC).isoformat()

    out_gdf = gpd.GeoDataFrame(joined, crs="EPSG:4326").reset_index(drop=True)
    meta = {
        "pbf_md5": pbf_md5,
        "pbf_md5_verified": md5_ok,
        "raw_bbox_transit_nodes": int(len(transit_pts)),
        "clipped_ward_transit_nodes": int(len(out_gdf)),
        "stop_type_counts": {str(k): int(v) for k, v in out_gdf["stop_type"].value_counts().items()},
        "wards_covered": int(out_gdf["ward_id"].nunique()),
        "h3_res7_covered": int(out_gdf["h3_res7"].nunique()),
        "h3_res8_covered": int(out_gdf["h3_res8"].nunique()),
    }
    return out_gdf, meta
