"""Declarative dataset schemas and verified Kolkata dataset registry."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from urbanpulse.common.provenance import DataType


@dataclass(frozen=True)
class ColumnBounds:
    """Physical plausibility bounds used to flag (never silently delete) suspicious values."""

    min_value: float | None = None
    max_value: float | None = None
    unit: str = ""


@dataclass(frozen=True)
class DatasetSpec:
    """Contract describing a registered UrbanPulse AI dataset."""

    dataset_id: str
    display_name: str
    description: str
    city_id: str
    source_name: str
    source_url: str
    license: str
    data_type: DataType
    module: str
    temporal_resolution: str
    spatial_resolution: str
    ingestion_mode: Literal["api_no_key", "api_key_required", "file_upload"]
    api_key_env_var: str | None = None
    default_format: Literal["json", "csv"] = "json"
    timestamp_column: str = "timestamp"
    assume_timestamp_tz: str = "UTC"
    lat_column: str | None = "latitude"
    lon_column: str | None = "longitude"
    location_name_column: str | None = "location_name"
    unique_key_columns: tuple[str, ...] = ("timestamp", "latitude", "longitude")
    required_columns: tuple[str, ...] = ()
    numeric_bounds: dict[str, ColumnBounds] = field(default_factory=dict)
    default_start_date: str = "2024-01-01"
    default_end_date: str = "2024-12-31"
    caveats: str = ""


DATASET_REGISTRY: dict[str, DatasetSpec] = {
    "kolkata_weather_hourly": DatasetSpec(
        dataset_id="kolkata_weather_hourly",
        display_name="Kolkata Historical Weather (Hourly)",
        description=(
            "Gap-free hourly meteorological reanalysis (ERA5 / ERA5-Land) from Open-Meteo "
            "for Kolkata covering temperature, humidity, rainfall, wind, pressure, and radiation."
        ),
        city_id="kolkata",
        source_name="Open-Meteo Historical Weather API (ECMWF ERA5)",
        source_url="https://archive-api.open-meteo.com/v1/archive",
        license="CC BY 4.0 (attribution required; free non-commercial tier)",
        data_type=DataType.HISTORICAL,
        module="M1 / M2 / M4 / M5",
        temporal_resolution="Hourly",
        spatial_resolution="Reanalysis grid (~9–25 km centered on Central Kolkata)",
        ingestion_mode="api_no_key",
        default_format="json",
        timestamp_column="timestamp",
        assume_timestamp_tz="Asia/Kolkata",
        lat_column="latitude",
        lon_column="longitude",
        location_name_column="location_name",
        unique_key_columns=("timestamp", "latitude", "longitude"),
        required_columns=(
            "timestamp",
            "temperature_2m",
            "relative_humidity_2m",
            "precipitation",
            "rain",
            "surface_pressure",
            "wind_speed_10m",
            "wind_direction_10m",
        ),
        numeric_bounds={
            "temperature_2m": ColumnBounds(-5.0, 55.0, "°C"),
            "relative_humidity_2m": ColumnBounds(0.0, 100.0, "%"),
            "dewpoint_2m": ColumnBounds(-10.0, 45.0, "°C"),
            "apparent_temperature": ColumnBounds(-10.0, 65.0, "°C"),
            "precipitation": ColumnBounds(0.0, 300.0, "mm/h"),
            "rain": ColumnBounds(0.0, 300.0, "mm/h"),
            "surface_pressure": ColumnBounds(900.0, 1060.0, "hPa"),
            "wind_speed_10m": ColumnBounds(0.0, 220.0, "km/h"),
            "wind_direction_10m": ColumnBounds(0.0, 360.0, "°"),
            "wind_gusts_10m": ColumnBounds(0.0, 280.0, "km/h"),
            "cloud_cover": ColumnBounds(0.0, 100.0, "%"),
            "shortwave_radiation": ColumnBounds(0.0, 1400.0, "W/m²"),
        },
        default_start_date="2024-01-01",
        default_end_date="2024-12-31",
        caveats=(
            "Reanalysis grid smooths street-level urban heat island effects and "
            "localized cloudbursts."
        ),
    ),
    "kolkata_air_quality_cams": DatasetSpec(
        dataset_id="kolkata_air_quality_cams",
        display_name="Kolkata Air Quality — CAMS Global (Hourly)",
        description=(
            "Hourly atmospheric composition estimates (PM2.5, PM10, NO₂, SO₂, CO, O₃, dust, "
            "European/US AQI) from Open-Meteo serving ECMWF Copernicus CAMS global forecast/archive."
        ),
        city_id="kolkata",
        source_name="Open-Meteo Air Quality API (Copernicus CAMS)",
        source_url="https://air-quality-api.open-meteo.com/v1/air-quality",
        license="CC BY 4.0 (attribution to Open-Meteo & Copernicus CAMS required)",
        data_type=DataType.MODEL_PREDICTED,
        module="M1 / M2 / M4 (Exogenous Baseline)",
        temporal_resolution="Hourly",
        spatial_resolution="Global model grid (~0.4° / ~45 km)",
        ingestion_mode="api_no_key",
        default_format="json",
        timestamp_column="timestamp",
        assume_timestamp_tz="Asia/Kolkata",
        lat_column="latitude",
        lon_column="longitude",
        location_name_column="location_name",
        unique_key_columns=("timestamp", "latitude", "longitude"),
        required_columns=(
            "timestamp",
            "pm2_5",
            "pm10",
            "nitrogen_dioxide",
            "sulphur_dioxide",
            "carbon_monoxide",
            "ozone",
        ),
        numeric_bounds={
            "pm2_5": ColumnBounds(0.0, 1500.0, "µg/m³"),
            "pm10": ColumnBounds(0.0, 2000.0, "µg/m³"),
            "nitrogen_dioxide": ColumnBounds(0.0, 1000.0, "µg/m³"),
            "sulphur_dioxide": ColumnBounds(0.0, 1000.0, "µg/m³"),
            "carbon_monoxide": ColumnBounds(0.0, 50000.0, "µg/m³"),
            "ozone": ColumnBounds(0.0, 600.0, "µg/m³"),
            "dust": ColumnBounds(0.0, 5000.0, "µg/m³"),
            "us_aqi": ColumnBounds(0.0, 500.0, "index"),
            "european_aqi": ColumnBounds(0.0, 500.0, "index"),
        },
        default_start_date="2025-01-01",
        default_end_date="2025-01-31",
        caveats=(
            "Model-derived CAMS atmospheric estimates (~45 km grid), NOT direct CPCB ground "
            "sensor readings. Use as exogenous context or baseline comparison alongside OpenAQ/CPCB."
        ),
    ),
    "kolkata_air_quality_openaq": DatasetSpec(
        dataset_id="kolkata_air_quality_openaq",
        display_name="Kolkata Air Quality Stations (OpenAQ v3 / CPCB CSV)",
        description=(
            "Ground-truth Kolkata ambient air quality monitoring station readings (PM2.5, PM10, etc.) "
            "ingested either via OpenAQ API v3 (requires OPENAQ_API_KEY) or uploaded CPCB/OpenAQ CSV/JSON export."
        ),
        city_id="kolkata",
        source_name="OpenAQ API v3 / CPCB CCR Export",
        source_url="https://api.openaq.org/v3/locations?country=IN&locality=Kolkata",
        license="CC BY 4.0 / Upstream provider terms (verify via /v3/licenses)",
        data_type=DataType.REAL_OBSERVED,
        module="M1 / M2 / M4 (Ground Truth)",
        temporal_resolution="Hourly / 15-min / Daily (source dependent)",
        spatial_resolution="Point monitoring stations across Kolkata",
        ingestion_mode="api_key_required",
        api_key_env_var="OPENAQ_API_KEY",
        default_format="csv",
        timestamp_column="timestamp",
        assume_timestamp_tz="Asia/Kolkata",
        lat_column="latitude",
        lon_column="longitude",
        location_name_column="location_name",
        unique_key_columns=("timestamp", "location_name", "parameter"),
        required_columns=("timestamp", "location_name", "parameter", "value"),
        numeric_bounds={
            "value": ColumnBounds(0.0, 2000.0, "µg/m³"),
        },
        default_start_date="2024-11-01",
        default_end_date="2024-11-30",
        caveats=(
            "Live OpenAQ v3 ingestion requires a free OPENAQ_API_KEY environment variable. "
            "Alternatively, upload a genuine CPCB CCR or OpenAQ CSV/JSON export directly in the UI."
        ),
    ),
}


def get_dataset_spec(dataset_id: str) -> DatasetSpec:
    """Return DatasetSpec by ID or raise KeyError with helpful message."""
    if dataset_id not in DATASET_REGISTRY:
        available = ", ".join(sorted(DATASET_REGISTRY))
        raise KeyError(f"Unknown dataset '{dataset_id}'. Available: {available}")
    return DATASET_REGISTRY[dataset_id]
