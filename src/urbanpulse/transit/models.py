"""Module 7.2 — Constants and Pydantic models for Transit Data Engineering."""

from __future__ import annotations

from pydantic import BaseModel

NYC_MTA_DATASET_ID = "5wq4-mkjj"
NYC_MTA_ENDPOINT = f"https://data.ny.gov/resource/{NYC_MTA_DATASET_ID}.json"
NYC_TIMEZONE = "America/New_York"
NYC_CENTER_LAT = 40.7128
NYC_CENTER_LON = -74.0060
NYC_BOUNDS: dict[str, float] = {
    "min_lat": 40.45,
    "max_lat": 40.95,
    "min_lon": -74.30,
    "max_lon": -73.65,
}

OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
NYC_WEATHER_VARIABLES: tuple[str, ...] = (
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "rain",
    "wind_speed_10m",
    "cloud_cover",
    "weather_code",
)

EXPECTED_EASTERN_ZONE_PBF_MD5 = "f0fb3092a804049e4ca5b41c79e83118"
KOLKATA_TIMEZONE = "Asia/Kolkata"
KOLKATA_BBOX_WGS84 = (88.20, 22.40, 88.50, 22.72)


class TransitIngestionConfig(BaseModel):
    start_date: str = "2025-12-01"
    end_date: str = "2026-11-30"
    page_limit: int = 50000
    throttle_seconds: float = 0.2
    resume: bool = True
