"""Module 6.2 — Spatial Mapping (Wards & H3), Road-Network Metrics & Weather Alignment."""

from __future__ import annotations

from collections import Counter
from typing import Any

import geopandas as gpd
import h3
import pandas as pd
from shapely.geometry import Point

KOLKATA_METRIC_CRS = "EPSG:32645"
ARTERIAL_HIGHWAY_CLASSES = frozenset(
    {"motorway", "trunk", "primary", "motorway_link", "trunk_link", "primary_link"}
)


def map_accidents_to_wards_and_h3(
    accidents_df: pd.DataFrame,
    wards_gdf: gpd.GeoDataFrame,
) -> pd.DataFrame:
    """Assign `ward_id`, `h3_res7`, and `h3_res8` to spatially valid accident rows.

    Rows with missing or out-of-bounds coordinates preserve `None` for all
    geographic identifiers.
    """
    out = accidents_df.copy()
    if out.empty:
        return out

    valid_mask = out["is_valid_spatial"].fillna(False).astype(bool)
    if not valid_mask.any():
        return out

    valid = out.loc[valid_mask].copy()
    pts_gdf = gpd.GeoDataFrame(
        valid,
        geometry=[Point(lon, lat) for lon, lat in zip(valid["longitude"], valid["latitude"], strict=True)],
        crs="EPSG:4326",
    )
    wards_wgs84 = wards_gdf.to_crs("EPSG:4326") if wards_gdf.crs and wards_gdf.crs.to_string() != "EPSG:4326" else wards_gdf
    joined = gpd.sjoin(pts_gdf[["geometry"]], wards_wgs84[["ward_id", "geometry"]], how="left", predicate="within")
    # If boundary-shared point matches multiple polygons, keep first deterministically
    joined = joined[~joined.index.duplicated(keep="first")]

    out.loc[joined.index, "ward_id"] = joined["ward_id"].astype("object")
    out.loc[valid_mask, "h3_res7"] = [
        h3.latlng_to_cell(float(lat), float(lon), 7)
        for lat, lon in zip(valid["latitude"], valid["longitude"], strict=True)
    ]
    out.loc[valid_mask, "h3_res8"] = [
        h3.latlng_to_cell(float(lat), float(lon), 8)
        for lat, lon in zip(valid["latitude"], valid["longitude"], strict=True)
    ]
    return out


def compute_road_network_metrics(
    target_gdf: gpd.GeoDataFrame,
    *,
    id_col: str,
    area_col: str,
    roads_gdf: gpd.GeoDataFrame | None = None,
) -> pd.DataFrame:
    """Compute per-zone road length, arterial share, and intersection density.

    Strictly preserves `None` (`NULL`) when `roads_gdf` is None or empty (`0` rows),
    never converting missing road data into zero.
    """
    base = pd.DataFrame({id_col: target_gdf[id_col].astype(str)})
    null_cols = (
        "road_length_km",
        "road_density_km_per_km2",
        "arterial_road_length_km",
        "intersection_count",
        "intersection_density_per_km2",
        "lit_tag_coverage_pct",
        "road_connectivity_beta",
    )
    if roads_gdf is None or roads_gdf.empty:
        base["road_data_available"] = False
        for col in null_cols:
            base[col] = pd.Series([None] * len(base), dtype="float64")
        return base

    zones_m = target_gdf[[id_col, area_col, "geometry"]].to_crs(KOLKATA_METRIC_CRS).copy()
    roads_m = roads_gdf.to_crs(KOLKATA_METRIC_CRS).copy()

    # Topological intersections from road-segment endpoints (degree >= 3 vertices)
    coord_counts: Counter[tuple[float, float]] = Counter()
    for geom in roads_m.geometry:
        if geom is None or geom.is_empty:
            continue
        lines = list(geom.geoms) if geom.geom_type == "MultiLineString" else [geom]
        for line in lines:
            coords = list(line.coords)
            if len(coords) >= 2:
                coord_counts[(round(coords[0][0], 1), round(coords[0][1], 1))] += 1
                coord_counts[(round(coords[-1][0], 1), round(coords[-1][1], 1))] += 1
    inter_pts = [Point(x, y) for (x, y), cnt in coord_counts.items() if cnt >= 3]
    inter_gdf = gpd.GeoDataFrame(geometry=inter_pts, crs=KOLKATA_METRIC_CRS)

    road_class_col = "highway_class" if "highway_class" in roads_m.columns else None
    rows: list[dict[str, Any]] = []
    for row in zones_m.itertuples(index=False):
        zone_id = str(getattr(row, id_col))
        area_km2 = float(getattr(row, area_col))
        geom = row.geometry
        clipped = roads_m[roads_m.intersects(geom)].copy()
        if clipped.empty:
            total_km = 0.0
            arterial_km = 0.0
        else:
            inter_geoms = clipped.geometry.intersection(geom)
            lengths_km = inter_geoms.length / 1000.0
            total_km = float(lengths_km.sum())
            if road_class_col is not None:
                art_mask = clipped[road_class_col].astype(str).isin(ARTERIAL_HIGHWAY_CLASSES)
                arterial_km = float(lengths_km[art_mask].sum())
            else:
                arterial_km = 0.0

        inter_cnt = int(inter_gdf.within(geom).sum()) if not inter_gdf.empty else 0
        lit_pct = (
            round(float(clipped["lit"].notna().mean() * 100.0), 2)
            if ("lit" in clipped.columns and not clipped.empty)
            else None
        )
        beta_idx = round(float(len(clipped)) / max(1, inter_cnt), 4) if not clipped.empty else None
        rows.append(
            {
                id_col: zone_id,
                "road_data_available": True,
                "road_length_km": round(total_km, 4),
                "road_density_km_per_km2": round(total_km / area_km2, 4) if area_km2 > 0 else None,
                "arterial_road_length_km": round(arterial_km, 4),
                "intersection_count": float(inter_cnt),
                "intersection_density_per_km2": round(inter_cnt / area_km2, 4) if area_km2 > 0 else None,
                "lit_tag_coverage_pct": lit_pct,
                "road_connectivity_beta": beta_idx,
            }
        )
    return pd.DataFrame(rows)


def align_weather_context(
    accidents_df: pd.DataFrame,
    weather_hourly_df: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Left-join hourly ERA5 Kolkata weather to valid-timestamp accident records.

    Matches strictly on hourly `Asia/Kolkata` floor timestamp. Preserves NULL when
    accident timestamps are missing or outside the weather temporal window.
    """
    weather_cols = ("temperature_2m", "precipitation", "rain", "wind_speed_10m", "weather_code")
    out = accidents_df.copy()
    if out.empty or weather_hourly_df.empty:
        for col in weather_cols:
            out[col] = pd.Series(dtype="float64")
        return out, {
            "matched_rows": 0,
            "total_rows": int(len(out)),
            "weather_spatial_note": "CITY_CENTROID_ERA5_25KM_UNIFORM",
        }

    w = weather_hourly_df.copy()
    w["_hour_local"] = pd.to_datetime(w["timestamp_local"]).dt.tz_convert("Asia/Kolkata").dt.floor("h")
    w_dedup = w.drop_duplicates(subset=["_hour_local"], keep="first")[["_hour_local", *weather_cols]]

    out["_hour_local"] = pd.to_datetime(out["timestamp_local"]).dt.tz_convert("Asia/Kolkata").dt.floor("h")
    merged = out.merge(w_dedup, on="_hour_local", how="left").drop(columns=["_hour_local"])
    matched = int(merged["precipitation"].notna().sum())
    return merged, {
        "matched_rows": matched,
        "total_rows": int(len(merged)),
        "weather_spatial_note": "CITY_CENTROID_ERA5_25KM_UNIFORM",
    }
