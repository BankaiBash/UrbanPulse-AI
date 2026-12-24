"""Module 5.6 — Read-only service layer for Kolkata Flood Susceptibility API.

Reads precomputed M5 GeoParquet & JSON artifacts without rebuilding indexes
on requests and without exposing local filesystem paths or credentials.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
from shapely.geometry import mapping

from app.schemas.flood import (
    FloodContributionItem,
    FloodContributionsResponse,
    FloodDistributionResponse,
    FloodFeatureRecord,
    FloodFeaturesResponse,
    FloodGeoJsonCollectionResponse,
    FloodLevelDistribution,
    FloodMethodologyResponse,
    FloodOverviewResponse,
    FloodPaginationMeta,
)
from urbanpulse.common.config import get_paths

VALID_TIERS = frozenset({"LOW", "MODERATE", "HIGH", "VERY_HIGH", "INSUFFICIENT_DATA"})
VALID_LEVELS = frozenset({"wards", "h3_res7", "h3_res8"})


def _curated_flood_dir() -> Path:
    return get_paths().data_curated / "flood"


def _reports_flood_dir() -> Path:
    return get_paths().root / "artifacts" / "reports" / "flood"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError("Required flood artifact is not available.")
    return dict(json.loads(path.read_text(encoding="utf-8")))


def _load_susceptibility_gdf(level: str) -> gpd.GeoDataFrame:
    if level not in VALID_LEVELS:
        raise ValueError(f"Unsupported spatial level '{level}'. Expected one of {sorted(VALID_LEVELS)}.")
    pq_path = _curated_flood_dir() / f"kolkata_flood_susceptibility_{level}.parquet"
    if not pq_path.exists():
        raise FileNotFoundError("Required flood susceptibility GeoParquet is not available.")
    return gpd.read_parquet(pq_path)


def _clean_float(val: Any) -> float | None:
    if val is None or pd.isna(val):
        return None
    return float(val)


def get_flood_overview() -> FloodOverviewResponse:
    summary = _read_json(_reports_flood_dir() / "m5_4_susceptibility_summary.json")
    eval_rep = _read_json(_reports_flood_dir() / "m5_5_evaluation_report.json")
    levels = summary["levels"]
    return FloodOverviewResponse(
        city_id="kolkata",
        city_label="Kolkata, West Bengal, India",
        approach=str(summary["selected_approach"]),
        score_type="RELATIVE_SUSCEPTIBILITY_INDEX",
        is_flood_probability=bool(summary["is_flood_probability"]),
        availability_status="AVAILABLE",
        ward_count=int(levels["wards"]["row_count"]),
        h3_res7_count=int(levels["h3_res7"]["row_count"]),
        h3_res8_count=int(levels["h3_res8"]["row_count"]),
        ward_tier_counts={str(k): int(v) for k, v in levels["wards"]["tier_counts"].items()},
        excluded_unavailable_factors=list(summary["excluded_unavailable_factors"]),
        probability_disclaimer=str(eval_rep["probability_disclaimer"]),
    )


def _gdf_to_geojson_page(
    gdf: gpd.GeoDataFrame,
    *,
    level: str,
    id_col: str,
    tier: str | None,
    unit_filter: str | None,
    offset: int,
    limit: int,
) -> FloodGeoJsonCollectionResponse:
    work = gdf
    if tier is not None:
        t_up = tier.strip().upper()
        if t_up not in VALID_TIERS:
            raise ValueError(f"Invalid tier '{tier}'. Expected one of {sorted(VALID_TIERS)}.")
        work = work.loc[work["susceptibility_tier"] == t_up]

    if unit_filter is not None:
        work = work.loc[work[id_col].astype(str) == unit_filter.strip()]
        if work.empty:
            raise KeyError(f"Spatial unit '{unit_filter}' not found in level '{level}'.")

    total = int(len(work))
    page = work.iloc[offset : offset + limit]
    features: list[dict[str, Any]] = []
    for _, row in page.iterrows():
        props = {
            id_col: str(row[id_col]),
            "susceptibility_score": _clean_float(row["susceptibility_score"]),
            "susceptibility_tier": str(row["susceptibility_tier"]),
            "elevation_mean_m": _clean_float(row["elevation_mean_m"]),
            "slope_mean_deg": _clean_float(row["slope_mean_deg"]),
            "tpi_mean_m": _clean_float(row["tpi_mean_m"]),
            "sink_depth_mean_m": _clean_float(row["sink_depth_mean_m"]),
            "twi_mean": _clean_float(row["twi_mean"]),
            "waterway_length_km": _clean_float(row["waterway_length_km"]),
            "built_up_fraction": _clean_float(row["built_up_fraction"]),
            "observed_flood_label": _clean_float(row["observed_flood_label"]),
            "is_flood_probability": False,
        }
        features.append(
            {
                "type": "Feature",
                "geometry": mapping(row.geometry),
                "properties": props,
            }
        )
    return FloodGeoJsonCollectionResponse(
        level=level,
        approach="RULE_BASED_INDEX",
        is_flood_probability=False,
        pagination=FloodPaginationMeta(total=total, offset=offset, limit=limit, returned=len(features)),
        features=features,
    )


def get_ward_susceptibility(
    *,
    tier: str | None = None,
    ward_id: str | None = None,
    offset: int = 0,
    limit: int = 150,
) -> FloodGeoJsonCollectionResponse:
    gdf = _load_susceptibility_gdf("wards")
    return _gdf_to_geojson_page(
        gdf,
        level="wards",
        id_col="ward_id",
        tier=tier,
        unit_filter=ward_id,
        offset=offset,
        limit=limit,
    )


def get_h3_susceptibility(
    *,
    resolution: int = 8,
    tier: str | None = None,
    offset: int = 0,
    limit: int = 500,
) -> FloodGeoJsonCollectionResponse:
    if resolution not in (7, 8):
        raise ValueError("H3 resolution must be 7 or 8.")
    level = f"h3_res{resolution}"
    gdf = _load_susceptibility_gdf(level)
    return _gdf_to_geojson_page(
        gdf,
        level=level,
        id_col="h3_index",
        tier=tier,
        unit_filter=None,
        offset=offset,
        limit=limit,
    )


def get_flood_features(
    *,
    level: str = "wards",
    offset: int = 0,
    limit: int = 100,
) -> FloodFeaturesResponse:
    gdf = _load_susceptibility_gdf(level)
    id_col = "ward_id" if level == "wards" else "h3_index"
    total = int(len(gdf))
    page = gdf.iloc[offset : offset + limit]
    items = [
        FloodFeatureRecord(
            unit_id=str(row[id_col]),
            level=level,
            elevation_mean_m=_clean_float(row["elevation_mean_m"]),
            slope_mean_deg=_clean_float(row["slope_mean_deg"]),
            tpi_mean_m=_clean_float(row["tpi_mean_m"]),
            sink_depth_mean_m=_clean_float(row["sink_depth_mean_m"]),
            twi_mean=_clean_float(row["twi_mean"]),
            curvature_mean=_clean_float(row["curvature_mean"]),
            waterway_length_km=_clean_float(row["waterway_length_km"]),
            road_length_km=_clean_float(row["road_length_km"]),
            built_up_fraction=_clean_float(row["built_up_fraction"]),
            observed_flood_label=_clean_float(row["observed_flood_label"]),
            susceptibility_score=_clean_float(row["susceptibility_score"]),
            susceptibility_tier=str(row["susceptibility_tier"]),
        )
        for _, row in page.iterrows()
    ]
    return FloodFeaturesResponse(
        city_id="kolkata",
        level=level,
        dem_model_type="COPERNICUS_GLO30_DSM",
        rainfall_spatial_resolution_note="CITY_CENTROID_ERA5_25KM_UNIFORM",
        pagination=FloodPaginationMeta(total=total, offset=offset, limit=limit, returned=len(items)),
        items=items,
    )


def get_flood_distribution() -> FloodDistributionResponse:
    summary = _read_json(_reports_flood_dir() / "m5_4_susceptibility_summary.json")
    levels = [
        FloodLevelDistribution(
            level=lvl,
            row_count=int(info["row_count"]),
            score_mean=float(info["score_mean"]),
            score_median=float(info["score_median"]),
            score_min=float(info["score_min"]),
            score_max=float(info["score_max"]),
            tier_counts={str(k): int(v) for k, v in info["tier_counts"].items()},
        )
        for lvl, info in summary["levels"].items()
    ]
    return FloodDistributionResponse(
        city_id="kolkata",
        approach=str(summary["selected_approach"]),
        is_flood_probability=bool(summary["is_flood_probability"]),
        levels=levels,
    )


def get_flood_contributions(
    *,
    ward_id: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> FloodContributionsResponse:
    eval_rep = _read_json(_reports_flood_dir() / "m5_5_evaluation_report.json")
    pq_path = _curated_flood_dir() / "kolkata_ward_factor_contributions.parquet"
    if not pq_path.exists():
        raise FileNotFoundError("Ward factor contributions artifact is not available.")

    df = pd.read_parquet(pq_path)
    if ward_id is not None:
        df = df.loc[df["unit_id"].astype(str) == ward_id.strip()]
        if df.empty:
            raise KeyError(f"Ward '{ward_id}' not found.")

    total = int(len(df))
    page = df.sort_values("susceptibility_score", ascending=False).iloc[offset : offset + limit]
    items = [
        FloodContributionItem(
            unit_id=str(row["unit_id"]),
            susceptibility_score=_clean_float(row["susceptibility_score"]),
            susceptibility_tier=str(row["susceptibility_tier"]),
            contrib_inv_elevation=_clean_float(row["contrib_inv_elevation"]),
            contrib_twi_norm=_clean_float(row["contrib_twi_norm"]),
            contrib_inv_slope=_clean_float(row["contrib_inv_slope"]),
            contrib_sink_norm=_clean_float(row["contrib_sink_norm"]),
        )
        for _, row in page.iterrows()
    ]
    return FloodContributionsResponse(
        city_id="kolkata",
        approach=str(eval_rep["approach"]),
        global_factor_shares=dict(eval_rep["ward_factor_contribution_shares"]),
        pagination=FloodPaginationMeta(total=total, offset=offset, limit=limit, returned=len(items)),
        items=items,
    )


def get_flood_methodology() -> FloodMethodologyResponse:
    summary = _read_json(_reports_flood_dir() / "m5_4_susceptibility_summary.json")
    eval_rep = _read_json(_reports_flood_dir() / "m5_5_evaluation_report.json")
    return FloodMethodologyResponse(
        city_id="kolkata",
        approach=str(summary["selected_approach"]),
        is_flood_probability=bool(summary["is_flood_probability"]),
        probability_disclaimer=str(eval_rep["probability_disclaimer"]),
        baseline_weights={str(k): float(v) for k, v in summary["baseline_weights"].items()},
        tier_thresholds={str(k): str(v) for k, v in summary["tier_thresholds"].items()},
        excluded_unavailable_factors=list(summary["excluded_unavailable_factors"]),
        sensitivity_analysis_wards=list(eval_rep["weight_sensitivity_wards"]),
        lofo_ranking_stability_wards=list(eval_rep["lofo_ranking_stability_wards"]),
        spatial_discontinuities_wards=dict(eval_rep["spatial_discontinuities_wards"]),
        supervised_metrics_status=str(eval_rep["supervised_metrics_status"]),
        notes=[
            "Copernicus GLO-30 is a Digital Surface Model (DSM), not a bare-earth DTM.",
            "OSM waterways, roads, ESA WorldCover, and observed flood labels remain NULL.",
        ],
    )
