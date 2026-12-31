"""Public health and configuration endpoints (zero secrets or internal paths)."""

from __future__ import annotations

from fastapi import APIRouter, Response

from app.core.settings import AppSettings, get_settings
from app.db.duckdb_client import check_duckdb_health
from app.schemas.config import (
    CitiesConfigResponse,
    DatasetsConfigResponse,
    HealthResponse,
    PublicCityConfig,
    PublicDatasetConfig,
    ReadinessResponse,
)
from urbanpulse.common.config import list_city_configs
from urbanpulse.data_engineering.schemas import DATASET_REGISTRY

router = APIRouter(prefix="/api/v1", tags=["config"])

PLANNED_BENCHMARK_CITIES = [
    "los_angeles",
    "new_york",
    "london",
]


def compute_readiness(settings: AppSettings) -> tuple[ReadinessResponse, int]:
    """Validate runtime dependencies without exposing filesystem paths or secrets."""
    duckdb_ok = check_duckdb_health(settings)
    models_root = settings.resolve_path(settings.artifacts_models_dir)
    curated_root = settings.resolve_path(settings.data_curated_dir)
    processed_root = settings.resolve_path(settings.data_processed_dir)

    traffic_dir = models_root / "traffic" / "metr_la" / "m3_5_advanced"
    aq_dir = models_root / "air_quality" / "kolkata_air_quality_cams" / "m4_5_advanced"
    models_available = {
        "traffic": traffic_dir.is_dir() and any(traffic_dir.rglob("*.joblib")),
        "air_quality": aq_dir.is_dir() and any(aq_dir.rglob("*.joblib")),
        "transit": (models_root / "transit" / "model_registry.json").is_file(),
    }
    optional_datasets_available = {
        "kolkata_weather": (processed_root / "kolkata" / "kolkata_weather_hourly.parquet").is_file(),
        "kolkata_air_quality": (
            curated_root / "air_quality" / "kolkata_aq_weather_aligned.parquet"
        ).is_file(),
        "nyc_mta_transit": (curated_root / "transit" / "nyc_mta_features_test.parquet").is_file(),
    }

    if settings.llm_provider == "deterministic":
        llm_ready = True
    elif settings.llm_provider == "ollama":
        llm_ready = bool(settings.llm_base_url)
    else:
        llm_ready = bool(settings.llm_api_key and settings.llm_api_key.get_secret_value().strip())

    config_warnings = settings.validate_runtime_config()

    if settings.require_duckdb_on_readiness and not duckdb_ok:
        status_label = "not_ready"
        http_code = 503
    elif duckdb_ok and all(models_available.values()):
        status_label = "ready"
        http_code = 200
    else:
        status_label = "degraded"
        http_code = 200

    payload = ReadinessResponse(
        status=status_label,
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        duckdb_ok=duckdb_ok,
        models_available=models_available,
        optional_datasets_available=optional_datasets_available,
        llm_provider=settings.llm_provider,
        llm_ready=llm_ready,
        docs_enabled=settings.docs_enabled,
        config_warnings=config_warnings,
    )
    return payload, http_code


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


@router.get("/ready", response_model=ReadinessResponse)
def readiness_check(response: Response) -> ReadinessResponse:
    settings = get_settings()
    payload, http_code = compute_readiness(settings)
    response.status_code = http_code
    return payload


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
