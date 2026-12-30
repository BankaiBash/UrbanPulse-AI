"""Module 6.6 — Read-only cached service layer for /api/v1/accidents."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
from shapely.geometry import mapping

from app.schemas.accidents import (
    AccidentCoverageResponse,
    AccidentGeoJsonCollectionResponse,
    AccidentHotspotResponse,
    AccidentMethodologyResponse,
    AccidentOverviewResponse,
    AccidentPaginationMeta,
    AccidentRecordsResponse,
    AccidentRelationshipsResponse,
    AccidentRoadNetworkResponse,
    AccidentTemporalResponse,
)
from urbanpulse.common.config import get_paths


def _curated_accidents_dir() -> Path:
    return get_paths().data_curated / "accidents"


def _reports_accidents_dir() -> Path:
    return get_paths().root / "artifacts" / "reports" / "accidents"


@lru_cache(maxsize=16)
def _cached_json(path_str: str, mtime_ns: int) -> dict[str, Any]:
    return dict(json.loads(Path(path_str).read_text(encoding="utf-8")))


@lru_cache(maxsize=8)
def _cached_gdf(path_str: str, mtime_ns: int) -> gpd.GeoDataFrame:
    return gpd.read_parquet(path_str)


@lru_cache(maxsize=4)
def _cached_df(path_str: str, mtime_ns: int) -> pd.DataFrame:
    return pd.read_parquet(path_str)


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError("Required accident intelligence report is currently unavailable.")
    return _cached_json(str(path.resolve()), path.stat().st_mtime_ns)


def _read_gdf(path: Path) -> gpd.GeoDataFrame:
    if not path.exists():
        raise FileNotFoundError("Required accident spatial dataset is currently unavailable.")
    return _cached_gdf(str(path.resolve()), path.stat().st_mtime_ns)


def _read_df(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError("Required accident observation dataset is currently unavailable.")
    return _cached_df(str(path.resolve()), path.stat().st_mtime_ns)


def _clean_val(v: Any) -> Any:
    if v is None or (isinstance(v, float) and pd.isna(v)) or pd.isna(v):
        return None
    if hasattr(v, "item"):
        return v.item()
    return v


def get_accidents_overview() -> AccidentOverviewResponse:
    m6_2 = _read_json(_reports_accidents_dir() / "m6_2_data_engineering_report.json")
    m6_4 = _read_json(_reports_accidents_dir() / "m6_4_modelling_metadata.json")
    outputs = m6_2["outputs"]
    return AccidentOverviewResponse(
        city_id="kolkata",
        city_label="Kolkata, West Bengal, India",
        modelling_case=str(m6_4["selected_case"]),
        availability_status=str(m6_2["accident_quality_report"]["availability_status"]),
        accidents_available=bool(m6_4["accidents_available"]),
        roads_available=bool(m6_4["roads_available"]),
        supervised_ml_feasible=bool(m6_4["supervised_ml_feasible"]),
        observation_count=int(outputs["observations"]["row_count"]),
        ward_count=int(outputs["wards"]["row_count"]),
        h3_res7_count=int(outputs["h3_res7"]["row_count"]),
        h3_res8_count=int(outputs["h3_res8"]["row_count"]),
        missing_inputs=list(m6_2["missing_inputs"]),
        disclaimer=(
            "Kolkata OSM road network is available for structural road-exposure analysis (CASE_B_RELATIVE_ROAD_RISK). "
            "Geocoded accident records remain UNAVAILABLE (0 rows); no accident hotspots or crash probabilities are claimed."
            if m6_4["roads_available"]
            else "Kolkata has 0 geocoded accident records and 0 OSM road-network rows. "
            "No accident hotspots or road-risk probabilities are fabricated."
        ),
    )


def get_accidents_coverage() -> AccidentCoverageResponse:
    m6_3 = _read_json(_reports_accidents_dir() / "m6_3_eda_report.json")
    m6_5 = _read_json(_reports_accidents_dir() / "m6_5_evaluation_report.json")
    grid = m6_3["spatial_grid_readiness"]
    return AccidentCoverageResponse(
        city_id="kolkata",
        ward_count=int(grid["ward_count"]),
        total_area_km2=float(grid["total_area_km2"]),
        h3_res7_count=int(grid["h3_res7_cells"]),
        h3_res8_count=int(grid["h3_res8_cells"]),
        coverage_diagnostics_pct={str(k): float(v) for k, v in m6_5["coverage_diagnostics_pct"].items()},
        boundary_crs="EPSG:4326",
        metric_crs="EPSG:32645",
    )


def get_accident_records(*, offset: int, limit: int) -> AccidentRecordsResponse:
    m6_2 = _read_json(_reports_accidents_dir() / "m6_2_data_engineering_report.json")
    obs_df = _read_df(_curated_accidents_dir() / "kolkata_accident_observations.parquet")
    total = int(len(obs_df))
    page = obs_df.iloc[offset : offset + limit]
    records = [{k: _clean_val(v) for k, v in row.items()} for row in page.to_dict(orient="records")]
    return AccidentRecordsResponse(
        availability_status=str(m6_2["accident_quality_report"]["availability_status"]),
        total_records=total,
        pagination=AccidentPaginationMeta(total=total, offset=offset, limit=limit, returned=len(records)),
        records=records,
        note=(
            "Historical geocoded accident records are UNAVAILABLE for Kolkata (0 rows)."
            if total == 0
            else "Validated historical accident observations."
        ),
    )


def _gdf_to_geojson_page(
    gdf: gpd.GeoDataFrame,
    *,
    level: str,
    id_col: str,
    unit_filter: str | None,
    offset: int,
    limit: int,
) -> AccidentGeoJsonCollectionResponse:
    work = gdf
    if unit_filter is not None:
        work = work[work[id_col].astype(str) == unit_filter.strip()]
        if work.empty:
            raise KeyError(f"Requested {id_col} '{unit_filter}' not found.")

    total = int(len(work))
    page = work.iloc[offset : offset + limit]
    features: list[dict[str, Any]] = []
    for row in page.itertuples(index=False):
        row_dict = row._asdict()
        geom = row_dict.pop("geometry")
        props = {k: _clean_val(v) for k, v in row_dict.items()}
        features.append({"type": "Feature", "geometry": mapping(geom), "properties": props})

    avail = "AVAILABLE" if bool(work["accident_data_available"].any()) else "UNAVAILABLE"
    return AccidentGeoJsonCollectionResponse(
        level=level,
        availability_status=avail,
        pagination=AccidentPaginationMeta(total=total, offset=offset, limit=limit, returned=len(features)),
        features=features,
    )


def get_ward_statistics(*, ward_id: str | None, offset: int, limit: int) -> AccidentGeoJsonCollectionResponse:
    gdf = _read_gdf(_curated_accidents_dir() / "kolkata_accident_modelling_wards.parquet")
    return _gdf_to_geojson_page(gdf, level="wards", id_col="ward_id", unit_filter=ward_id, offset=offset, limit=limit)


def get_h3_aggregation(*, resolution: int, offset: int, limit: int) -> AccidentGeoJsonCollectionResponse:
    if resolution not in (7, 8):
        raise ValueError("Unsupported H3 resolution. Expected 7 or 8.")
    fname = "kolkata_accident_h3_res7.parquet" if resolution == 7 else "kolkata_accident_modelling_h3_res8.parquet"
    gdf = _read_gdf(_curated_accidents_dir() / fname)
    return _gdf_to_geojson_page(gdf, level=f"h3_res{resolution}", id_col="h3_index", unit_filter=None, offset=offset, limit=limit)


def get_hotspots_summary() -> AccidentHotspotResponse:
    m6_4 = _read_json(_reports_accidents_dir() / "m6_4_modelling_metadata.json")
    m6_5 = _read_json(_reports_accidents_dir() / "m6_5_evaluation_report.json")
    hist_eval = m6_5["historical_hotspot_evaluation"]
    road_eval = m6_5.get("relative_road_risk_evaluation", {})
    out_type = (
        "OBSERVED_ACCIDENT_HOTSPOT"
        if m6_4["accidents_available"]
        else ("RELATIVE_ROAD_EXPOSURE_NOT_ACCIDENT_HOTSPOT" if m6_4["roads_available"] else "UNAVAILABLE_INSUFFICIENT_DATA")
    )
    return AccidentHotspotResponse(
        modelling_case=str(m6_4["selected_case"]),
        output_type=out_type,
        accidents_available=bool(m6_4["accidents_available"]),
        roads_available=bool(m6_4["roads_available"]),
        statistical_significance_status=str(hist_eval["status"]),
        fdr_bh_applied=hist_eval["status"] == "AVAILABLE",
        summary=hist_eval,
        road_risk_evaluation=road_eval,
        note=(
            "Historical hotspots (Getis-Ord Gi*, BH-FDR, DBSCAN) remain UNAVAILABLE (0 Kolkata accident records). "
            "Relative road-risk exposure (CASE_B_RELATIVE_ROAD_RISK) is structural road exposure only, NOT accident hotspot detection."
        ),
    )


def get_road_network_analysis() -> AccidentRoadNetworkResponse:
    m6_3 = _read_json(_reports_accidents_dir() / "m6_3_eda_report.json")
    rn = m6_3["road_network_summary"]
    return AccidentRoadNetworkResponse(
        availability_status=str(rn["status"]),
        roads_available=bool(m6_3["road_network_available"]),
        wards_with_roads=int(rn["wards_with_roads"]),
        h3_res7_with_roads=int(rn["h3_res7_with_roads"]),
        h3_res8_with_roads=int(rn["h3_res8_with_roads"]),
        sample_size=int(rn.get("sample_size", 0)),
        total_length_km=float(rn.get("total_length_km", 0.0)),
        highway_class_counts={str(k): int(v) for k, v in rn.get("highway_class_counts", {}).items()},
        attribute_completeness_pct={str(k): float(v) for k, v in rn.get("attribute_completeness_pct", {}).items()},
        ward_road_density_stats=dict(rn.get("ward_road_density_stats", {})),
        ward_intersection_density_stats=dict(rn.get("ward_intersection_density_stats", {})),
        ward_road_density_morans_i=dict(rn.get("ward_road_density_morans_i", {})),
        recommended_source="Geofabrik Eastern Zone India (eastern-zone-latest.osm.pbf, ODbL)",
        note=str(rn["limitation"]),
    )


def get_temporal_patterns() -> AccidentTemporalResponse:
    m6_3 = _read_json(_reports_accidents_dir() / "m6_3_eda_report.json")
    tp = m6_3["temporal_patterns"]
    return AccidentTemporalResponse(
        availability_status=str(tp["status"]),
        sample_size=int(tp["sample_size"]),
        by_hour_local={str(k): int(v) for k, v in tp.get("by_hour_local", {}).items()},
        by_day_of_week={str(k): int(v) for k, v in tp.get("by_day_of_week", {}).items()},
        by_month={str(k): int(v) for k, v in tp.get("by_month", {}).items()},
        limitation=str(tp["limitation"]),
    )


def get_relationships() -> AccidentRelationshipsResponse:
    m6_3 = _read_json(_reports_accidents_dir() / "m6_3_eda_report.json")
    wx = m6_3["weather_hazard_context_2024"]
    tr = m6_3["traffic_congestion_relationship"]
    return AccidentRelationshipsResponse(
        weather_context_status=str(wx["status"]),
        weather_sample_size=int(wx["sample_size"]),
        weather_spatial_resolution=str(wx["spatial_resolution"]),
        annual_wet_hours=int(wx["annual_wet_hours"]),
        annual_heavy_rain_hours_ge10mm=int(wx["annual_heavy_rain_hours_ge10mm"]),
        monthly_weather_hazard=list(wx["monthly"]),
        traffic_relationship_status=str(tr["status"]),
        traffic_limitation=str(tr["limitation"]),
        weather_limitation=str(wx["limitation"]),
    )


def get_methodology() -> AccidentMethodologyResponse:
    m6_2 = _read_json(_reports_accidents_dir() / "m6_2_data_engineering_report.json")
    m6_4 = _read_json(_reports_accidents_dir() / "m6_4_modelling_metadata.json")
    m6_5 = _read_json(_reports_accidents_dir() / "m6_5_evaluation_report.json")
    return AccidentMethodologyResponse(
        modelling_case=str(m6_4["selected_case"]),
        supervised_ml_feasible=bool(m6_4["supervised_ml_feasible"]),
        reason=str(m6_4["reason"]),
        required_data_to_unlock=list(m6_4["required_data_to_unlock"]),
        excluded_datasets={str(k): str(v) for k, v in m6_2["excluded_datasets"].items()},
        distinction_note=(
            "Historical accident hotspots (observed crash clusters via Gi*/DBSCAN) are strictly separated "
            "from relative road-risk exposure estimates (road/intersection heuristics without crash labels)."
        ),
        null_semantics_verified=bool(m6_5["independent_warehouse_checks"]["null_semantics_verified"]),
    )
