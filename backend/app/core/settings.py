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

    # API server binding & production posture
    api_host: str = Field(default="127.0.0.1", alias="URBANPULSE_API_HOST")
    api_port: int = Field(default=8000, ge=1, le=65535, alias="URBANPULSE_API_PORT")
    uvicorn_workers: int = Field(default=1, ge=1, le=8, alias="URBANPULSE_WORKERS")
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"],
        alias="URBANPULSE_CORS_ORIGINS",
    )
    enable_docs: bool | None = Field(default=None, alias="URBANPULSE_ENABLE_DOCS")
    require_duckdb_on_readiness: bool = Field(
        default=False, alias="URBANPULSE_REQUIRE_DUCKDB_ON_READINESS"
    )
    admin_api_key: SecretStr | None = Field(default=None, alias="URBANPULSE_ADMIN_API_KEY")
    global_rate_limit_per_minute: int = Field(
        default=180, ge=10, le=6000, alias="URBANPULSE_GLOBAL_RATE_LIMIT_PER_MINUTE"
    )
    max_request_body_bytes: int = Field(
        default=1_048_576, ge=4096, le=30_000_000, alias="URBANPULSE_MAX_REQUEST_BODY_BYTES"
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
    artifacts_models_dir: Path = Field(
        default=Path("artifacts/models"),
        alias="URBANPULSE_MODELS_DIR",
    )
    artifacts_reports_dir: Path = Field(
        default=Path("artifacts/reports"),
        alias="URBANPULSE_REPORTS_DIR",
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

    # M10 AI Urban Intelligence Assistant (defaults to zero-cost offline deterministic mode)
    llm_provider: Literal["deterministic", "ollama", "openai_compatible", "gemini", "anthropic"] = Field(
        default="deterministic", alias="URBANPULSE_LLM_PROVIDER"
    )
    llm_model: str = Field(
        default="deterministic-template-v1", alias="URBANPULSE_LLM_MODEL"
    )
    llm_base_url: str | None = Field(default=None, alias="URBANPULSE_LLM_BASE_URL")
    llm_api_key: SecretStr | None = Field(default=None, alias="URBANPULSE_LLM_API_KEY")
    llm_timeout_seconds: float = Field(
        default=20.0, gt=0.5, le=120.0, alias="URBANPULSE_LLM_TIMEOUT_SECONDS"
    )
    llm_max_tokens: int = Field(default=768, ge=64, le=2048, alias="URBANPULSE_LLM_MAX_TOKENS")
    llm_temperature: float = Field(default=0.0, ge=0.0, le=0.5, alias="URBANPULSE_LLM_TEMPERATURE")
    assistant_tool_timeout_seconds: float = Field(
        default=10.0, gt=0.5, le=60.0, alias="URBANPULSE_ASSISTANT_TOOL_TIMEOUT_SECONDS"
    )
    assistant_request_timeout_seconds: float = Field(
        default=25.0, gt=1.0, le=120.0, alias="URBANPULSE_ASSISTANT_REQUEST_TIMEOUT_SECONDS"
    )
    assistant_max_concurrent_requests: int = Field(
        default=8, ge=1, le=64, alias="URBANPULSE_ASSISTANT_MAX_CONCURRENT_REQUESTS"
    )
    assistant_rate_limit_per_minute: int = Field(
        default=60, ge=1, le=600, alias="URBANPULSE_ASSISTANT_RATE_LIMIT_PER_MINUTE"
    )
    assistant_max_response_chars: int = Field(
        default=8000, ge=500, le=32000, alias="URBANPULSE_ASSISTANT_MAX_RESPONSE_CHARS"
    )

    @field_validator("default_city")
    @classmethod
    def _normalize_city(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("default_city must not be empty.")
        return cleaned

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def docs_enabled(self) -> bool:
        """Disable OpenAPI/Swagger debug interfaces by default in production."""
        if self.enable_docs is not None:
            return self.enable_docs
        return not self.is_production

    def validate_runtime_config(self) -> list[str]:
        """Return non-sensitive configuration warnings for startup and readiness diagnostics."""
        warnings: list[str] = []
        if self.is_production:
            if "*" in self.cors_origins:
                warnings.append("Wildcard CORS origin '*' is unsafe in production.")
            if any("localhost" in o or "127.0.0.1" in o for o in self.cors_origins):
                warnings.append("CORS origins include localhost/127.0.0.1 in production.")
            if self.docs_enabled:
                warnings.append("Interactive OpenAPI docs are enabled in production.")
            if self.log_level == "DEBUG":
                warnings.append("DEBUG log level is enabled in production.")
        if self.llm_provider in {"openai_compatible", "gemini", "anthropic"}:
            has_key = bool(self.llm_api_key and self.llm_api_key.get_secret_value().strip())
            if not has_key:
                warnings.append(
                    f"LLM provider '{self.llm_provider}' configured without URBANPULSE_LLM_API_KEY; deterministic fallback will be used."
                )
        return warnings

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
            try:
                directory.mkdir(parents=True, exist_ok=True)
            except OSError:
                # Read-only mounted volumes in production are valid and expected
                pass
        return resolved


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """Return cached singleton AppSettings instance."""
    return AppSettings()
