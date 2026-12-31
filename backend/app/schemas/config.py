"""Public configuration response schemas (no secrets or internal filesystem paths)."""

from __future__ import annotations

from pydantic import BaseModel

from urbanpulse.common.config import AdminBoundary, CityBounds, CityCenter, ReferencePoint


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    environment: str
    default_city: str
    duckdb_ok: bool


class ReadinessResponse(BaseModel):
    status: str
    service: str
    version: str
    environment: str
    duckdb_ok: bool
    models_available: dict[str, bool]
    optional_datasets_available: dict[str, bool]
    llm_provider: str
    llm_ready: bool
    docs_enabled: bool
    config_warnings: list[str] = []


class PublicCityConfig(BaseModel):
    city_id: str
    display_name: str
    region: str | None = None
    country: str
    city_role: str
    timezone: str
    storage_crs: str
    metric_crs: str
    center: CityCenter
    bounds: CityBounds
    admin_boundary: AdminBoundary | None = None
    reference_points: list[ReferencePoint] = []


class CitiesConfigResponse(BaseModel):
    default_city: str
    count: int
    planned_benchmark_cities: list[str]
    cities: list[PublicCityConfig]


class PublicDatasetConfig(BaseModel):
    dataset_id: str
    display_name: str
    description: str
    city_id: str
    source_name: str
    source_url: str
    license: str
    data_type: str
    module: str
    temporal_resolution: str
    spatial_resolution: str
    ingestion_mode: str
    requires_api_key: bool
    api_key_configured: bool
    default_start_date: str
    default_end_date: str
    caveats: str


class DatasetsConfigResponse(BaseModel):
    count: int
    datasets: list[PublicDatasetConfig]
