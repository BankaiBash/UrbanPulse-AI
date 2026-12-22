"""Public health and configuration endpoints (zero secrets or internal paths)."""

from __future__ import annotations

from fastapi import APIRouter

from app.core.settings import get_settings
from app.db.duckdb_client import check_duckdb_health
from app.schemas.config import (
    CitiesConfigResponse,
    DatasetsConfigResponse,
    HealthResponse,
    PublicCityConfig,
    PublicDatasetConfig,
)
from urbanpulse.common.config import list_city_configs
from urbanpulse.data_engineering.schemas import DATASET_REGISTRY

router = APIRouter(prefix="/api/v1", tags=["config"])

PLANNED_BENCHMARK_CITIES = [
    "los_angeles",
    "new_york",
    "london",
]


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        default_city=settings.default_city,
        duckdb_ok=check_duckdb_health(settings),
    )


@router.get("/config/cities", response_model=CitiesConfigResponse)
def get_cities_config() -> CitiesConfigResponse:
    settings = get_settings()
    configs = list_city_configs()
    public_cities = [PublicCityConfig(**cfg.model_dump()) for cfg in configs]
    return CitiesConfigResponse(
        default_city=settings.default_city,
        count=len(public_cities),
        planned_benchmark_cities=PLANNED_BENCHMARK_CITIES,
        cities=public_cities,
    )


@router.get("/config/datasets", response_model=DatasetsConfigResponse)
def get_datasets_config() -> DatasetsConfigResponse:
    settings = get_settings()
    items: list[PublicDatasetConfig] = []
    for spec in DATASET_REGISTRY.values():
        requires_key = spec.ingestion_mode == "api_key_required"
        key_configured = True
        if requires_key and spec.api_key_env_var == "OPENAQ_API_KEY":
            key_configured = bool(
                settings.openaq_api_key and settings.openaq_api_key.get_secret_value().strip()
            )
        elif requires_key:
            key_configured = False

        items.append(
            PublicDatasetConfig(
                dataset_id=spec.dataset_id,
                display_name=spec.display_name,
                description=spec.description,
                city_id=spec.city_id,
                source_name=spec.source_name,
                source_url=spec.source_url,
                license=spec.license,
                data_type=spec.data_type.value,
                module=spec.module,
                temporal_resolution=spec.temporal_resolution,
                spatial_resolution=spec.spatial_resolution,
                ingestion_mode=spec.ingestion_mode,
                requires_api_key=requires_key,
                api_key_configured=key_configured,
                default_start_date=spec.default_start_date,
                default_end_date=spec.default_end_date,
                caveats=spec.caveats,
            )
        )
    return DatasetsConfigResponse(count=len(items), datasets=items)
