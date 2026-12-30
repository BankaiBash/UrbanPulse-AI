"""Module 6.6 — Pydantic schemas for /api/v1/accidents endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AccidentPaginationMeta(BaseModel):
    total: int
    offset: int
    limit: int
    returned: int


class AccidentOverviewResponse(BaseModel):
    city_id: str
    city_label: str
    modelling_case: str
    availability_status: str
    accidents_available: bool
    roads_available: bool
    supervised_ml_feasible: bool
    observation_count: int
    ward_count: int
    h3_res7_count: int
    h3_res8_count: int
    missing_inputs: list[dict[str, Any]] = Field(default_factory=list)
    disclaimer: str


class AccidentCoverageResponse(BaseModel):
    city_id: str
    ward_count: int
    total_area_km2: float
    h3_res7_count: int
    h3_res8_count: int
    coverage_diagnostics_pct: dict[str, float]
    boundary_crs: str
    metric_crs: str


class AccidentRecordsResponse(BaseModel):
    availability_status: str
    total_records: int
    pagination: AccidentPaginationMeta
    records: list[dict[str, Any]] = Field(default_factory=list)
    note: str


class AccidentGeoJsonCollectionResponse(BaseModel):
    type: str = "FeatureCollection"
    level: str
    availability_status: str
    pagination: AccidentPaginationMeta
    features: list[dict[str, Any]] = Field(default_factory=list)


class AccidentHotspotResponse(BaseModel):
    modelling_case: str
    output_type: str
    accidents_available: bool
    roads_available: bool
    statistical_significance_status: str
    fdr_bh_applied: bool
    summary: dict[str, Any]
    road_risk_evaluation: dict[str, Any] = Field(default_factory=dict)
    note: str


class AccidentRoadNetworkResponse(BaseModel):
    availability_status: str
    roads_available: bool
    wards_with_roads: int
    h3_res7_with_roads: int
    h3_res8_with_roads: int
    sample_size: int = 0
    total_length_km: float = 0.0
    highway_class_counts: dict[str, int] = Field(default_factory=dict)
    attribute_completeness_pct: dict[str, float] = Field(default_factory=dict)
    ward_road_density_stats: dict[str, Any] = Field(default_factory=dict)
    ward_intersection_density_stats: dict[str, Any] = Field(default_factory=dict)
    ward_road_density_morans_i: dict[str, Any] = Field(default_factory=dict)
    recommended_source: str
    note: str


class AccidentTemporalResponse(BaseModel):
    availability_status: str
    sample_size: int
    by_hour_local: dict[str, int] = Field(default_factory=dict)
    by_day_of_week: dict[str, int] = Field(default_factory=dict)
    by_month: dict[str, int] = Field(default_factory=dict)
    limitation: str


class AccidentRelationshipsResponse(BaseModel):
    weather_context_status: str
    weather_sample_size: int
    weather_spatial_resolution: str
    annual_wet_hours: int
    annual_heavy_rain_hours_ge10mm: int
    monthly_weather_hazard: list[dict[str, Any]] = Field(default_factory=list)
    traffic_relationship_status: str
    traffic_limitation: str
    weather_limitation: str


class AccidentMethodologyResponse(BaseModel):
    modelling_case: str
    supervised_ml_feasible: bool
    reason: str
    required_data_to_unlock: list[str]
    excluded_datasets: dict[str, str]
    distinction_note: str
    null_semantics_verified: bool
