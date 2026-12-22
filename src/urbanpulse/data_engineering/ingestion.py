"""Real data ingestion adapters preserving immutable raw files + SHA-256 manifests."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

from urbanpulse.common.config import CityConfig, get_paths, load_env_file
from urbanpulse.data_engineering.schemas import DatasetSpec


class MissingCredentialsError(RuntimeError):
    """Raised when a live API source requires an environment variable that is unset."""


def compute_sha256(file_path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_manifest(
    raw_dir: Path,
    raw_file: Path,
    spec: DatasetSpec,
    retrieval_params: dict[str, Any],
) -> dict[str, Any]:
    manifest = {
        "dataset_id": spec.dataset_id,
        "city_id": spec.city_id,
        "source_name": spec.source_name,
        "source_url": spec.source_url,
        "license": spec.license,
        "data_type": spec.data_type.value,
        "raw_filename": raw_file.name,
        "raw_file_bytes": raw_file.stat().st_size,
        "sha256": compute_sha256(raw_file),
        "retrieved_at_utc": datetime.now(UTC).isoformat(),
        "retrieval_params": retrieval_params,
    }
    manifest_path = raw_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def get_raw_dir(dataset_id: str, city_id: str, root: Path | None = None) -> Path:
    raw_dir = get_paths(root).data_raw / city_id / dataset_id
    raw_dir.mkdir(parents=True, exist_ok=True)
    return raw_dir


def find_latest_raw_file(
    dataset_id: str,
    city_id: str,
    root: Path | None = None,
) -> Path | None:
    """Locate the most recent raw data file (excluding manifest.json)."""
    raw_dir = get_paths(root).data_raw / city_id / dataset_id
    if not raw_dir.exists():
        return None
    candidates = [
        p
        for p in raw_dir.iterdir()
        if p.is_file()
        and p.name != "manifest.json"
        and p.suffix.lower() in {".json", ".csv"}
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def load_raw_manifest(
    dataset_id: str,
    city_id: str,
    root: Path | None = None,
) -> dict[str, Any] | None:
    manifest_path = get_paths(root).data_raw / city_id / dataset_id / "manifest.json"
    if not manifest_path.exists():
        return None
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def fetch_open_meteo_weather(
    spec: DatasetSpec,
    city: CityConfig,
    start_date: str | None = None,
    end_date: str | None = None,
    root: Path | None = None,
    timeout: float = 60.0,
) -> tuple[Path, dict[str, Any]]:
    """Fetch real hourly ERA5 weather data for Kolkata from Open-Meteo Archive API."""
    s_date = start_date or spec.default_start_date
    e_date = end_date or spec.default_end_date
    hourly_vars = [
        "temperature_2m",
        "relative_humidity_2m",
        "dewpoint_2m",
        "apparent_temperature",
        "precipitation",
        "rain",
        "surface_pressure",
        "cloud_cover",
        "shortwave_radiation",
        "wind_speed_10m",
        "wind_direction_10m",
        "wind_gusts_10m",
        "weather_code",
    ]
    params: dict[str, str | int | float] = {
        "latitude": city.center.latitude,
        "longitude": city.center.longitude,
        "start_date": s_date,
        "end_date": e_date,
        "hourly": ",".join(hourly_vars),
        "timezone": city.timezone,
    }
    with httpx.Client(timeout=timeout) as client:
        resp = client.get(spec.source_url, params=params)
        resp.raise_for_status()
        payload = resp.json()

    if "hourly" not in payload or "time" not in payload["hourly"]:
        raise ValueError("Unexpected Open-Meteo response: missing 'hourly.time'.")

    raw_dir = get_raw_dir(spec.dataset_id, city.city_id, root)
    raw_file = raw_dir / f"{spec.dataset_id}_{s_date}_to_{e_date}.json"
    raw_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    manifest = _write_manifest(raw_dir, raw_file, spec, params)
    return raw_file, manifest


def fetch_open_meteo_air_quality(
    spec: DatasetSpec,
    city: CityConfig,
    start_date: str | None = None,
    end_date: str | None = None,
    root: Path | None = None,
    timeout: float = 60.0,
) -> tuple[Path, dict[str, Any]]:
    """Fetch real hourly CAMS air quality estimates for Kolkata from Open-Meteo AQ API."""
    s_date = start_date or spec.default_start_date
    e_date = end_date or spec.default_end_date
    hourly_vars = [
        "pm2_5",
        "pm10",
        "nitrogen_dioxide",
        "sulphur_dioxide",
        "carbon_monoxide",
        "ozone",
        "dust",
        "european_aqi",
        "us_aqi",
    ]
    params: dict[str, str | int | float] = {
        "latitude": city.center.latitude,
        "longitude": city.center.longitude,
        "start_date": s_date,
        "end_date": e_date,
        "hourly": ",".join(hourly_vars),
        "timezone": city.timezone,
    }
    with httpx.Client(timeout=timeout) as client:
        resp = client.get(spec.source_url, params=params)
        resp.raise_for_status()
        payload = resp.json()

    if "hourly" not in payload or "time" not in payload["hourly"]:
        raise ValueError("Unexpected Open-Meteo Air Quality response: missing 'hourly.time'.")

    raw_dir = get_raw_dir(spec.dataset_id, city.city_id, root)
    raw_file = raw_dir / f"{spec.dataset_id}_{s_date}_to_{e_date}.json"
    raw_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    manifest = _write_manifest(raw_dir, raw_file, spec, params)
    return raw_file, manifest


def fetch_openaq_kolkata(
    spec: DatasetSpec,
    city: CityConfig,
    start_date: str | None = None,
    end_date: str | None = None,
    root: Path | None = None,
    timeout: float = 60.0,
    max_locations: int = 8,
    page_limit: int = 200,
) -> tuple[Path, dict[str, Any]]:
    """Fetch real Kolkata station air quality readings from OpenAQ API v3.

    Requires `OPENAQ_API_KEY` environment variable (free account at explore.openaq.org).
    """
    load_env_file(root)
    api_key = os.getenv("OPENAQ_API_KEY", "").strip()
    if not api_key:
        raise MissingCredentialsError(
            "OPENAQ_API_KEY is not set. Create a free account at https://explore.openaq.org, "
            "set OPENAQ_API_KEY in .env, or upload a CPCB/OpenAQ CSV or JSON export instead."
        )

    s_date = start_date or spec.default_start_date
    e_date = end_date or spec.default_end_date
    headers = {"X-API-Key": api_key}
    bbox = (
        f"{city.bounds.min_lon},{city.bounds.min_lat},"
        f"{city.bounds.max_lon},{city.bounds.max_lat}"
    )
    records: list[dict[str, Any]] = []

    with httpx.Client(timeout=timeout, headers=headers) as client:
        loc_resp = client.get(
            "https://api.openaq.org/v3/locations",
            params={"bbox": bbox, "limit": max_locations},
        )
        loc_resp.raise_for_status()
        locations = loc_resp.json().get("results", [])

        for loc in locations:
            loc_name = loc.get("name") or f"location_{loc.get('id')}"
            coords = loc.get("coordinates") or {}
            lat = coords.get("latitude")
            lon = coords.get("longitude")
            sensors = loc.get("sensors") or []
            for sensor in sensors:
                param = (sensor.get("parameter") or {}).get("name")
                units = (sensor.get("parameter") or {}).get("units")
                sensor_id = sensor.get("id")
                if not sensor_id or not param:
                    continue
                if param not in {"pm25", "pm10", "no2", "so2", "co", "o3"}:
                    continue
                meas_resp = client.get(
                    f"https://api.openaq.org/v3/sensors/{sensor_id}/measurements/hourly",
                    params={
                        "datetime_from": f"{s_date}T00:00:00Z",
                        "datetime_to": f"{e_date}T23:59:59Z",
                        "limit": page_limit,
                    },
                )
                if meas_resp.status_code != 200:
                    continue
                for row in meas_resp.json().get("results", []):
                    period = row.get("period") or {}
                    dt_from = (period.get("datetimeFrom") or {}).get("utc")
                    records.append(
                        {
                            "timestamp": dt_from,
                            "location_name": loc_name,
                            "location_id": loc.get("id"),
                            "sensor_id": sensor_id,
                            "parameter": param,
                            "value": row.get("value"),
                            "unit": units,
                            "latitude": lat,
                            "longitude": lon,
                        }
                    )

    if not records:
        raise ValueError(
            "OpenAQ returned zero measurements for the selected Kolkata bounding box and date range."
        )

    raw_dir = get_raw_dir(spec.dataset_id, city.city_id, root)
    raw_file = raw_dir / f"{spec.dataset_id}_{s_date}_to_{e_date}.json"
    raw_file.write_text(json.dumps(records, indent=2), encoding="utf-8")
    manifest = _write_manifest(
        raw_dir,
        raw_file,
        spec,
        {"bbox": bbox, "start_date": s_date, "end_date": e_date, "record_count": len(records)},
    )
    return raw_file, manifest


def ingest_local_file(
    spec: DatasetSpec,
    city: CityConfig,
    source_path: Path,
    root: Path | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Copy a user-provided CSV or JSON file into immutable raw storage with manifest."""
    if not source_path.exists():
        raise FileNotFoundError(f"Input file not found: {source_path}")
    suffix = source_path.suffix.lower()
    if suffix not in {".csv", ".json"}:
        raise ValueError(f"Unsupported file format '{suffix}'. Expected .csv or .json.")

    raw_dir = get_raw_dir(spec.dataset_id, city.city_id, root)
    ts_tag = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    safe_name = source_path.stem.replace(" ", "_")
    raw_file = raw_dir / f"{safe_name}_{ts_tag}{suffix}"
    shutil.copy2(source_path, raw_file)
    manifest = _write_manifest(
        raw_dir,
        raw_file,
        spec,
        {"mode": "local_file_upload", "original_filename": source_path.name},
    )
    return raw_file, manifest


def fetch_dataset(
    spec: DatasetSpec,
    city: CityConfig,
    start_date: str | None = None,
    end_date: str | None = None,
    root: Path | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Dispatch live API ingestion based on dataset ID."""
    if spec.dataset_id == "kolkata_weather_hourly":
        return fetch_open_meteo_weather(spec, city, start_date, end_date, root)
    if spec.dataset_id == "kolkata_air_quality_cams":
        return fetch_open_meteo_air_quality(spec, city, start_date, end_date, root)
    if spec.dataset_id == "kolkata_air_quality_openaq":
        return fetch_openaq_kolkata(spec, city, start_date, end_date, root)
    raise ValueError(f"No live fetch adapter registered for '{spec.dataset_id}'.")


def load_raw_dataframe(raw_file: Path, spec: DatasetSpec) -> pd.DataFrame:
    """Parse a raw CSV or JSON file (including Open-Meteo columnar JSON) into a DataFrame."""
    suffix = raw_file.suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(raw_file)
    if suffix == ".json":
        payload = json.loads(raw_file.read_text(encoding="utf-8"))
        # Open-Meteo columnar hourly format
        if isinstance(payload, dict) and "hourly" in payload and isinstance(payload["hourly"], dict):
            hourly = payload["hourly"]
            df = pd.DataFrame(hourly)
            if "time" in df.columns:
                df = df.rename(columns={"time": "timestamp"})
            df["latitude"] = payload.get("latitude")
            df["longitude"] = payload.get("longitude")
            df["location_name"] = f"{spec.city_id.title()} Grid Center"
            return df
        # List of records
        if isinstance(payload, list):
            return pd.DataFrame(payload)
        # Wrapped records dict
        if isinstance(payload, dict):
            for key in ("results", "data", "records"):
                if isinstance(payload.get(key), list):
                    return pd.DataFrame(payload[key])
            return pd.DataFrame([payload])
    raise ValueError(f"Unsupported raw file format: {raw_file.name}")
