"""Reusable geometry validation, CRS checking, repair logging, and spatial quality reports."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import geopandas as gpd
from shapely import make_valid
from shapely.geometry.base import BaseGeometry

from urbanpulse.common.config import CityBounds


def validate_and_report_geometries(
    gdf: gpd.GeoDataFrame,
    *,
    dataset_name: str,
    city_id: str,
    source: str,
    expected_crs: str = "EPSG:4326",
    id_column: str | None = None,
    bounds: CityBounds | None = None,
    repair_invalid: bool = True,
) -> tuple[gpd.GeoDataFrame, dict[str, Any]]:
    """Validate geometries, CRS, duplicates, bounds, and transparently log any repairs.

    Never silently discards invalid or empty features.
    """
    out = gdf.copy()
    raw_crs = str(out.crs) if out.crs is not None else None
    crs_reprojected = False
    if out.crs is None:
        out = out.set_crs(expected_crs)
    elif raw_crs and expected_crs and out.crs.to_string() != expected_crs:
        out = out.to_crs(expected_crs)
        crs_reprojected = True

    total_features = int(len(out))
    empty_mask = out.geometry.isna() | out.geometry.is_empty
    empty_count = int(empty_mask.sum())

    non_empty = ~empty_mask
    invalid_mask = non_empty & ~out.geometry.is_valid
    invalid_before = int(invalid_mask.sum())

    repaired_count = 0
    invalid_after = invalid_before
    if repair_invalid and invalid_before > 0:
        repaired_geoms: list[BaseGeometry | None] = []
        for is_inv, geom in zip(invalid_mask, out.geometry, strict=False):
            if is_inv and geom is not None:
                fixed = make_valid(geom)
                repaired_geoms.append(fixed)
                repaired_count += 1
            else:
                repaired_geoms.append(geom)
        out["geometry"] = repaired_geoms
        out["was_geometry_repaired"] = invalid_mask.values
        invalid_after = int((non_empty & ~out.geometry.is_valid).sum())
    else:
        out["was_geometry_repaired"] = False

    out["is_geometry_empty"] = empty_mask.values
    out["is_geometry_valid"] = (non_empty & out.geometry.is_valid).values

    geom_types = (
        out.loc[non_empty, "geometry"].geom_type.value_counts().to_dict()
        if int(non_empty.sum()) > 0
        else {}
    )

    dup_id_count = 0
    missing_id_count = 0
    if id_column and id_column in out.columns:
        missing_id_count = int(out[id_column].isna().sum() + (out[id_column].astype(str).str.strip() == "").sum())
        dup_id_count = int(out.duplicated(subset=[id_column], keep="first").sum())

    out_of_bounds_count = 0
    bbox_dict: dict[str, float] | None = None
    valid_bounds_mask = non_empty & out.geometry.is_valid
    if int(valid_bounds_mask.sum()) > 0:
        tb = out.loc[valid_bounds_mask].total_bounds
        bbox_dict = {
            "min_lon": round(float(tb[0]), 6),
            "min_lat": round(float(tb[1]), 6),
            "max_lon": round(float(tb[2]), 6),
            "max_lat": round(float(tb[3]), 6),
        }
        if bounds is not None:
            fb = out.loc[valid_bounds_mask].geometry.bounds
            outside = (
                (fb["maxx"] < bounds.min_lon)
                | (fb["minx"] > bounds.max_lon)
                | (fb["maxy"] < bounds.min_lat)
                | (fb["miny"] > bounds.max_lat)
            )
            out_of_bounds_count = int(outside.sum())

    report: dict[str, Any] = {
        "dataset": dataset_name,
        "city_id": city_id,
        "source": source,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "crs_input": raw_crs,
        "crs_output": str(out.crs) if out.crs else None,
        "crs_reprojected": crs_reprojected,
        "total_features": total_features,
        "empty_geometries": empty_count,
        "invalid_geometries_before_repair": invalid_before,
        "geometries_repaired": repaired_count,
        "invalid_geometries_after_repair": invalid_after,
        "geometry_types": {str(k): int(v) for k, v in geom_types.items()},
        "id_column": id_column,
        "missing_identifiers": missing_id_count,
        "duplicate_identifiers": dup_id_count,
        "outside_city_bounds": out_of_bounds_count,
        "total_bounds": bbox_dict,
    }
    return out, report
