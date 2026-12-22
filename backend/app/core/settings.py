"""Centralized backend settings powered by Pydantic Settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from urbanpulse.common.config import get_repo_root


class AppSettings(BaseSettings):
    """Typed, environment-driven application configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application identity
    app_name: str = Field(default="UrbanPulse AI API", alias="URBANPULSE_APP_NAME")
    app_version: str = Field(default="0.1.0", alias="URBANPULSE_APP_VERSION")
    environment: Literal["development", "production", "test"] = Field(
        default="development", alias="URBANPULSE_ENV"
    )
    default_city: str = Field(default="kolkata", alias="URBANPULSE_CITY")

    # API server binding
    api_host: str = Field(default="127.0.0.1", alias="URBANPULSE_API_HOST")
    api_port: int = Field(default=8000, ge=1, le=65535, alias="URBANPULSE_API_PORT")
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"],
        alias="URBANPULSE_CORS_ORIGINS",
    )

    # Logging
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO", alias="URBANPULSE_LOG_LEVEL"
    )

    # Storage paths (resolved relative to repository root when relative)
    data_raw_dir: Path = Field(default=Path("data/raw"), alias="URBANPULSE_DATA_RAW_DIR")
    data_processed_dir: Path = Field(
        default=Path("data/processed"), alias="URBANPULSE_DATA_PROCESSED_DIR"
    )
    data_curated_dir: Path = Field(
        default=Path("data/curated"), alias="URBANPULSE_DATA_CURATED_DIR"
    )
    data_cache_dir: Path = Field(default=Path("data/cache"), alias="URBANPULSE_DATA_CACHE_DIR")
    duckdb_path: Path = Field(
        default=Path("data/warehouses/urbanpulse.duckdb"),
        alias="URBANPULSE_DUCKDB_PATH",
    )

    # External API configuration (secrets never exposed in public responses)
    open_meteo_archive_url: str = Field(
        default="https://archive-api.open-meteo.com/v1/archive",
        alias="OPEN_METEO_ARCHIVE_URL",
    )
    open_meteo_aq_url: str = Field(
        default="https://air-quality-api.open-meteo.com/v1/air-quality",
        alias="OPEN_METEO_AQ_URL",
    )
    openaq_api_base_url: str = Field(
        default="https://api.openaq.org/v3",
        alias="OPENAQ_API_BASE_URL",
    )
    openaq_api_key: SecretStr | None = Field(default=None, alias="OPENAQ_API_KEY")
    http_timeout_seconds: float = Field(
        default=60.0, gt=0.0, le=300.0, alias="URBANPULSE_HTTP_TIMEOUT_SECONDS"
    )

    @field_validator("default_city")
    @classmethod
    def _normalize_city(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("default_city must not be empty.")
        return cleaned

    def resolve_path(self, path: Path, root: Path | None = None) -> Path:
        if path.is_absolute():
            return path
        return (root or get_repo_root()) / path

    def ensure_directories(self, root: Path | None = None) -> dict[str, Path]:
        """Ensure required data and database parent directories exist."""
        base = root or get_repo_root()
        resolved = {
            "raw": self.resolve_path(self.data_raw_dir, base),
            "processed": self.resolve_path(self.data_processed_dir, base),
            "curated": self.resolve_path(self.data_curated_dir, base),
            "cache": self.resolve_path(self.data_cache_dir, base),
            "warehouse": self.resolve_path(self.duckdb_path, base).parent,
        }
        for directory in resolved.values():
            directory.mkdir(parents=True, exist_ok=True)
        return resolved


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """Return cached singleton AppSettings instance."""
    return AppSettings()
