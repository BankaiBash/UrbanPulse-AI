"""Repository paths and declarative city configuration loader."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, model_validator


class CityBounds(BaseModel):
    min_lat: float = Field(ge=-90.0, le=90.0)
    max_lat: float = Field(ge=-90.0, le=90.0)
    min_lon: float = Field(ge=-180.0, le=180.0)
    max_lon: float = Field(ge=-180.0, le=180.0)

    @model_validator(mode="after")
    def _check_ordering(self) -> CityBounds:
        if self.min_lat >= self.max_lat:
            raise ValueError("min_lat must be strictly less than max_lat.")
        if self.min_lon >= self.max_lon:
            raise ValueError("min_lon must be strictly less than max_lon.")
        return self


class CityCenter(BaseModel):
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)


class AdminBoundary(BaseModel):
    authority: str
    unit_type: str
    known_unit_count: int | None = None
    source_reference: str | None = None


class ReferencePoint(BaseModel):
    name: str
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    role: str = "monitoring_area"


class CityConfig(BaseModel):
    city_id: str
    display_name: str
    region: str | None = None
    country: str
    city_role: Literal["primary", "benchmark"] = "primary"
    timezone: str
    storage_crs: str = "EPSG:4326"
    metric_crs: str = "EPSG:32645"
    center: CityCenter
    bounds: CityBounds
    admin_boundary: AdminBoundary | None = None
    reference_points: list[ReferencePoint] = Field(default_factory=list)


@dataclass(frozen=True)
class ProjectPaths:
    root: Path
    configs_cities: Path
    data_raw: Path
    data_interim: Path
    data_processed: Path
    data_curated: Path
    data_cache: Path
    data_geospatial: Path
    data_reference: Path
    warehouse_db: Path
    artifacts_reports: Path


def get_repo_root() -> Path:
    """Resolve UrbanPulse AI repository root regardless of working directory."""
    env_root = os.getenv("URBANPULSE_ROOT")
    if env_root:
        return Path(env_root).resolve()
    return Path(__file__).resolve().parents[3]


def get_paths(root: Path | None = None) -> ProjectPaths:
    """Return canonical directory paths inside the repository."""
    base = (root or get_repo_root()).resolve()
    return ProjectPaths(
        root=base,
        configs_cities=base / "configs" / "cities",
        data_raw=base / "data" / "raw",
        data_interim=base / "data" / "interim",
        data_processed=base / "data" / "processed",
        data_curated=base / "data" / "curated",
        data_cache=base / "data" / "cache",
        data_geospatial=base / "data" / "geospatial",
        data_reference=base / "data" / "reference",
        warehouse_db=base / "data" / "warehouses" / "urbanpulse.duckdb",
        artifacts_reports=base / "artifacts" / "reports" / "pipelines",
    )


def load_env_file(root: Path | None = None) -> None:
    """Load simple KEY=VALUE entries from .env without overriding existing env vars."""
    env_path = (root or get_repo_root()) / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def load_city_config(city_id: str | None = None, root: Path | None = None) -> CityConfig:
    """Load declarative YAML configuration for a city."""
    load_env_file(root)
    cid = (city_id or os.getenv("URBANPULSE_CITY", "kolkata")).strip().lower()
    cfg_path = get_paths(root).configs_cities / f"{cid}.yaml"
    if not cfg_path.exists():
        raise FileNotFoundError(f"City configuration not found: {cfg_path}")
    data: dict[str, Any] = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    return CityConfig.model_validate(data)


def list_city_configs(root: Path | None = None) -> list[CityConfig]:
    """Load and return all city configurations registered under configs/cities/."""
    cities_dir = get_paths(root).configs_cities
    if not cities_dir.exists():
        return []
    configs: list[CityConfig] = []
    for path in sorted(cities_dir.glob("*.yaml")):
        data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
        configs.append(CityConfig.model_validate(data))
    return configs
