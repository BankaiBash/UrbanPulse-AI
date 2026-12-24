"""Module 5.6 — Pydantic schemas for Kolkata Flood Susceptibility API (/api/v1/flood)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class FloodPaginationMeta(BaseModel):
    total: int
    offset: int
    limit: int
    returned: int


class FloodOverviewResponse(BaseModel):
    city_id: str
    city_label: str
    approach: str
    score_type: str
    is_flood_probability: bool
    availability_status: str
    ward_count: int
    h3_res7_count: int
    h3_res8_count: int
    ward_tier_counts: dict[str, int]
    excluded_unavailable_factors: list[str]
    probability_disclaimer: str


class FloodGeoJsonCollectionResponse(BaseModel):
    type: str = "FeatureCollection"
    level: str
    approach: str
    is_flood_probability: bool
    pagination: FloodPaginationMeta
    features: list[dict[str, Any]]


class FloodFeatureRecord(BaseModel):
    unit_id: str
    level: str
    elevation_mean_m: float | None = None
    slope_mean_deg: float | None = None
    tpi_mean_m: float | None = None
    sink_depth_mean_m: float | None = None
    twi_mean: float | None = None
    curvature_mean: float | None = None
    waterway_length_km: float | None = None
    road_length_km: float | None = None
    built_up_fraction: float | None = None
    observed_flood_label: float | None = None
    susceptibility_score: float | None = None
    susceptibility_tier: str


class FloodFeaturesResponse(BaseModel):
    city_id: str
    level: str
    dem_model_type: str
    rainfall_spatial_resolution_note: str
    pagination: FloodPaginationMeta
    items: list[FloodFeatureRecord]


class FloodLevelDistribution(BaseModel):
    level: str
    row_count: int
    score_mean: float
    score_median: float
    score_min: float
    score_max: float
    tier_counts: dict[str, int]


class FloodDistributionResponse(BaseModel):
    city_id: str
    approach: str
    is_flood_probability: bool
    levels: list[FloodLevelDistribution]


class FloodContributionItem(BaseModel):
    unit_id: str
    susceptibility_score: float | None = None
    susceptibility_tier: str
    contrib_inv_elevation: float | None = None
    contrib_twi_norm: float | None = None
    contrib_inv_slope: float | None = None
    contrib_sink_norm: float | None = None


class FloodContributionsResponse(BaseModel):
    city_id: str
    approach: str
    global_factor_shares: dict[str, dict[str, float]]
    pagination: FloodPaginationMeta
    items: list[FloodContributionItem]


class FloodMethodologyResponse(BaseModel):
    city_id: str
    approach: str
    is_flood_probability: bool
    probability_disclaimer: str
    baseline_weights: dict[str, float]
    tier_thresholds: dict[str, str]
    excluded_unavailable_factors: list[str]
    sensitivity_analysis_wards: list[dict[str, Any]]
    lofo_ranking_stability_wards: list[dict[str, Any]]
    spatial_discontinuities_wards: dict[str, Any]
    supervised_metrics_status: str
    notes: list[str] = Field(default_factory=list)
