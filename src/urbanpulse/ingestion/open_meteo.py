"""Reusable Open-Meteo Historical Weather (ERA5) ingestion adapter."""

from __future__ import annotations

import hashlib
import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

from urbanpulse.common.config import CityConfig, load_city_config
from urbanpulse.common.logging_utils import get_logger, log_event, set_run_id
from urbanpulse.ingestion.http_client import fetch_json_with_retry
from urbanpulse.ingestion.models import IngestionRunRecord
from urbanpulse.ingestion.quality import validate_weather_dataframe
from urbanpulse.ingestion.storage import (
    append_ingestion_run,
    ensure_domain_dirs,
    merge_and_save_parquet,
    register_duckdb_view,
    save_raw_json,
    write_manifest,
    write_quality_report,
)

logger = get_logger("urbanpulse.ingestion.open_meteo")

OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
SELECTED_MODEL = "era5"
WEATHER_VARIABLES: tuple[str, ...] = (
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "rain",
    "wind_speed_10m",
    "wind_direction_10m",
    "surface_pressure",
    "cloud_cover",
)


def _make_observation_id(city_id: str, source: str, parameter: str, ts_utc_iso: str) -> str:
    raw = f"{city_id}|{source}|{parameter}|{ts_utc_iso}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def discover_weather_availability(
    city_id: str | None = None,
    *,
    root: Path | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Check Open-Meteo archive metadata and configured Kolkata parameters."""
    city = load_city_config(city_id, root=root)
    return {
        "city_id": city.city_id,
        "display_name": city.display_name,
        "source": "open_meteo_archive",
        "endpoint": OPEN_METEO_ARCHIVE_URL,
        "model": SELECTED_MODEL,
        "model_notes": (
            "ECMWF ERA5 global atmospheric reanalysis (~0.25° / ~25 km grid, hourly). "
            "Historical archive available from 1940 to ~5 days behind present."
        ),
        "coordinates": {
            "latitude": city.center.latitude,
            "longitude": city.center.longitude,
        },
        "timezone": city.timezone,
        "variables": list(WEATHER_VARIABLES),
        "api_key_required": False,
        "license": "CC BY 4.0 (Open-Meteo; non-commercial free tier up to 10,000 calls/day)",
        "live_probe_performed": client is not None,
    }


def parse_open_meteo_payload(
    payload: dict[str, Any],
    *,
    city: CityConfig,
    run_id: str,
    retrieved_at: datetime | None = None,
    source: str = "open_meteo_era5",
) -> pd.DataFrame:
    """Normalize an Open-Meteo columnar hourly JSON payload into long-form records."""
    hourly = payload.get("hourly")
    if not isinstance(hourly, dict) or "time" not in hourly:
        raise ValueError("Invalid Open-Meteo response: missing 'hourly.time'.")

    times: list[str] = hourly["time"]
    units_map: dict[str, str] = payload.get("hourly_units", {})
    lat = float(payload.get("latitude", city.center.latitude))
    lon = float(payload.get("longitude", city.center.longitude))
    response_tz = str(payload.get("timezone") or city.timezone)
    ts_retrieved = retrieved_at or datetime.now(UTC)

    rows: list[dict[str, Any]] = []
    parsed_times = pd.to_datetime(times, errors="coerce", format="mixed")
    if isinstance(parsed_times.dtype, pd.DatetimeTZDtype):
        ts_utc_series = parsed_times.tz_convert("UTC")
    else:
        ts_utc_series = parsed_times.tz_localize(
            response_tz, ambiguous="NaT", nonexistent="NaT"
        ).tz_convert("UTC")

    ts_local_series = ts_utc_series.tz_convert(city.timezone)

    for var in WEATHER_VARIABLES:
        values = hourly.get(var)
        if values is None:
            continue
        unit = str(units_map.get(var, "unknown"))
        for idx, val in enumerate(values):
            ts_utc = ts_utc_series[idx]
            ts_local = ts_local_series[idx]
            ts_utc_iso = ts_utc.isoformat() if pd.notna(ts_utc) else f"INVALID_{times[idx]}"
            rows.append(
                {
                    "observation_id": _make_observation_id(city.city_id, source, var, ts_utc_iso),
                    "city_id": city.city_id,
                    "source": source,
                    "model": SELECTED_MODEL,
                    "parameter": var,
                    "value": float(val) if val is not None and not pd.isna(val) else None,
                    "unit": unit,
                    "source_timestamp_raw": str(times[idx]),
                    "source_timezone": response_tz,
                    "observed_at_utc": ts_utc if pd.notna(ts_utc) else pd.NaT,
                    "observed_at_local": ts_local if pd.notna(ts_local) else pd.NaT,
                    "latitude": lat,
                    "longitude": lon,
                    "ingestion_run_id": run_id,
                    "retrieved_at": ts_retrieved,
                }
            )

    return pd.DataFrame(rows)


def ingest_weather(
    city_id: str | None = None,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    archive_url: str = OPEN_METEO_ARCHIVE_URL,
    timeout: float = 60.0,
    max_retries: int = 3,
    root: Path | None = None,
    client: httpx.Client | None = None,
) -> IngestionRunRecord:
    """Ingest a manageable historical weather window (default: recent 30-day pilot)."""
    run_id = f"weather_{uuid.uuid4().hex[:12]}"
    set_run_id(run_id)
    started_at = datetime.now(UTC)
    t0 = time.perf_counter()

    city = load_city_config(city_id, root=root)
    if not end_date:
        # Leave 7-day buffer so ERA5 archive is finalized and gap-free
        end_dt = datetime.now(UTC).date() - timedelta(days=7)
        end_date = end_dt.isoformat()
    if not start_date:
        end_dt = datetime.fromisoformat(end_date).date()
        start_date = (end_dt - timedelta(days=29)).isoformat()

    log_event(
        logger,
        logging.INFO,
        "weather_ingestion_start",
        city_id=city.city_id,
        start_date=start_date,
        end_date=end_date,
        model=SELECTED_MODEL,
    )

    try:
        params: dict[str, Any] = {
            "latitude": city.center.latitude,
            "longitude": city.center.longitude,
            "start_date": start_date,
            "end_date": end_date,
            "hourly": ",".join(WEATHER_VARIABLES),
            "timezone": city.timezone,
            "models": SELECTED_MODEL,
        }
        payload = fetch_json_with_retry(
            archive_url,
            params=params,
            timeout=timeout,
            max_retries=max_retries,
            client=client,
        )
        if not isinstance(payload, dict):
            raise ValueError("Expected JSON object from Open-Meteo Archive API.")

        raw_path, raw_sha = save_raw_json(
            "weather",
            f"{city.city_id}_era5_{start_date}_to_{end_date}",
            payload,
            root=root,
        )

        normalized_df = parse_open_meteo_payload(payload, city=city, run_id=run_id)
        validated_df, quality_report = validate_weather_dataframe(
            normalized_df,
            bounds=city.bounds,
            run_id=run_id,
            city_id=city.city_id,
            source="open_meteo_era5",
        )

        dirs = ensure_domain_dirs("weather", root)
        processed_path = dirs["processed"] / f"{city.city_id}_weather_observations.parquet"
        curated_path = dirs["curated"] / f"{city.city_id}_weather_observations_valid.parquet"

        combined_df, net_new = merge_and_save_parquet(
            validated_df, processed_path, dedup_key="observation_id"
        )
        # Curated tier keeps only VALID & WARNING records (INVALID remain preserved in processed)
        curated_input = validated_df[
            validated_df["data_quality_status"] != "INVALID"
        ].reset_index(drop=True)
        curated_df, _ = merge_and_save_parquet(
            curated_input, curated_path, dedup_key="observation_id"
        )

        register_duckdb_view("v_weather_observations", processed_path, root=root)
        report_path = write_quality_report(
            "weather", f"{city.city_id}_weather", quality_report, root=root
        )

        valid_ts = pd.to_datetime(combined_df["observed_at_utc"], utc=True, errors="coerce").dropna()
        manifest = {
            "domain": "weather",
            "city_id": city.city_id,
            "source": "open_meteo_era5",
            "source_url": archive_url,
            "model": SELECTED_MODEL,
            "license": "CC BY 4.0",
            "latest_run_id": run_id,
            "raw_file": raw_path.name,
            "raw_sha256": raw_sha,
            "total_records_processed": int(len(combined_df)),
            "total_records_curated": int(len(curated_df)),
            "net_new_records_last_run": int(net_new),
            "coverage_start_utc": valid_ts.min().isoformat() if not valid_ts.empty else None,
            "coverage_end_utc": valid_ts.max().isoformat() if not valid_ts.empty else None,
            "parameters": list(WEATHER_VARIABLES),
            "updated_at_utc": datetime.now(UTC).isoformat(),
        }
        manifest_path = dirs["processed"] / f"{city.city_id}_weather_manifest.json"
        write_manifest(manifest_path, manifest)

        counts = quality_report["status_counts"]
        warnings: list[str] = []
        if counts["WARNING"] > 0:
            warnings.append(f"{counts['WARNING']} observation(s) flagged WARNING.")
        if quality_report["missing_hourly_intervals"] > 0:
            warnings.append(
                f"{quality_report['missing_hourly_intervals']} missing hourly interval(s) detected."
            )

        record = IngestionRunRecord(
            run_id=run_id,
            operation="ingest_weather",
            domain="weather",
            source="open_meteo_era5",
            city_id=city.city_id,
            status="warning" if (warnings or counts["INVALID"] > 0) else "succeeded",
            started_at_utc=started_at.isoformat(),
            finished_at_utc=datetime.now(UTC).isoformat(),
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            records_retrieved=int(len(normalized_df)),
            records_accepted=int(counts["VALID"] + counts["WARNING"]),
            records_rejected=int(counts["INVALID"]),
            warnings=warnings,
            output_files=[
                str(raw_path.name),
                str(processed_path.name),
                str(curated_path.name),
                str(report_path.name),
            ],
            metadata={
                "start_date": start_date,
                "end_date": end_date,
                "net_new_records": int(net_new),
                "total_stored_records": int(len(combined_df)),
                "model": SELECTED_MODEL,
            },
        )
        append_ingestion_run(record, root=root)
        log_event(
            logger,
            logging.INFO,
            "weather_ingestion_complete",
            records_retrieved=record.records_retrieved,
            net_new=net_new,
            status=record.status,
            duration_ms=record.duration_ms,
        )
        return record
    except Exception as exc:
        record = IngestionRunRecord(
            run_id=run_id,
            operation="ingest_weather",
            domain="weather",
            source="open_meteo_era5",
            city_id=city.city_id,
            status="failed",
            started_at_utc=started_at.isoformat(),
            finished_at_utc=datetime.now(UTC).isoformat(),
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            errors=[f"{type(exc).__name__}: {exc}"],
        )
        append_ingestion_run(record, root=root)
        log_event(logger, logging.ERROR, "weather_ingestion_failed", error=str(exc))
        return record
    finally:
        set_run_id(None)
