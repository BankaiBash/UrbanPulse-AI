"""Reusable OpenAQ API v3 station/sensor discovery and measurement ingestion adapter."""

from __future__ import annotations

import hashlib
import logging
import os
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

from urbanpulse.common.config import CityConfig, load_city_config, load_env_file
from urbanpulse.common.logging_utils import get_logger, log_event, set_run_id
from urbanpulse.ingestion.http_client import fetch_json_with_retry
from urbanpulse.ingestion.models import (
    AirQualitySensor,
    AirQualityStation,
    IngestionRunRecord,
)
from urbanpulse.ingestion.quality import validate_air_quality_dataframe
from urbanpulse.ingestion.storage import (
    append_ingestion_run,
    ensure_domain_dirs,
    merge_and_save_parquet,
    register_duckdb_view,
    save_raw_json,
    write_manifest,
    write_quality_report,
)

logger = get_logger("urbanpulse.ingestion.openaq")

OPENAQ_BASE_URL = "https://api.openaq.org/v3"
TARGET_POLLUTANTS: tuple[str, ...] = ("pm25", "pm10", "no2", "so2", "co", "o3")

MISSING_KEY_INSTRUCTIONS = (
    "OPENAQ_API_KEY is not configured. To enable real OpenAQ v3 ingestion: "
    "1) Create a free account at https://explore.openaq.org, "
    "2) Generate an API key in Account Settings, "
    "3) Add OPENAQ_API_KEY=your_key to your local .env file (never commit .env)."
)


def _get_openaq_api_key(root: Path | None = None) -> str | None:
    load_env_file(root)
    key = os.getenv("OPENAQ_API_KEY", "").strip()
    return key or None


def _make_aq_observation_id(
    city_id: str, station_id: int | None, sensor_id: int | None, parameter: str, ts_utc_iso: str
) -> str:
    raw = f"{city_id}|openaq_v3|{station_id}|{sensor_id}|{parameter}|{ts_utc_iso}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def parse_openaq_stations(
    locations_payload: list[dict[str, Any]],
    *,
    city_id: str,
    run_id: str,
) -> tuple[list[AirQualityStation], list[AirQualitySensor]]:
    """Parse OpenAQ v3 `/locations` results into typed stations and sensors."""
    stations: list[AirQualityStation] = []
    sensors: list[AirQualitySensor] = []

    for loc in locations_payload:
        station_id = loc.get("id")
        if station_id is None:
            continue
        station_name = str(loc.get("name") or f"station_{station_id}")
        coords = loc.get("coordinates") or {}
        provider_obj = loc.get("provider") or {}
        country_obj = loc.get("country") or {}
        dt_first = (loc.get("datetimeFirst") or {}).get("utc") if isinstance(loc.get("datetimeFirst"), dict) else None
        dt_last = (loc.get("datetimeLast") or {}).get("utc") if isinstance(loc.get("datetimeLast"), dict) else None

        loc_sensors = loc.get("sensors") or []
        param_names: list[str] = []
        for s in loc_sensors:
            sid = s.get("id")
            p_obj = s.get("parameter") or {}
            p_name = str(p_obj.get("name") or "").lower().strip()
            p_unit = str(p_obj.get("units") or "unknown").strip()
            if sid is None or not p_name:
                continue
            param_names.append(p_name)
            s_first = (s.get("datetimeFirst") or {}).get("utc") if isinstance(s.get("datetimeFirst"), dict) else dt_first
            s_last = (s.get("datetimeLast") or {}).get("utc") if isinstance(s.get("datetimeLast"), dict) else dt_last
            sensors.append(
                AirQualitySensor(
                    sensor_id=int(sid),
                    station_id=int(station_id),
                    station_name=station_name,
                    city_id=city_id,
                    parameter=p_name,
                    parameter_display_name=p_obj.get("displayName"),
                    unit=p_unit,
                    datetime_first_utc=s_first,
                    datetime_last_utc=s_last,
                    ingestion_run_id=run_id,
                )
            )

        stations.append(
            AirQualityStation(
                station_id=int(station_id),
                city_id=city_id,
                name=station_name,
                locality=loc.get("locality"),
                country_code=country_obj.get("code"),
                provider=provider_obj.get("name"),
                latitude=coords.get("latitude"),
                longitude=coords.get("longitude"),
                is_monitor=loc.get("isMonitor"),
                is_mobile=loc.get("isMobile"),
                datetime_first_utc=dt_first,
                datetime_last_utc=dt_last,
                sensor_count=len(loc_sensors),
                parameters=sorted(set(param_names)),
                ingestion_run_id=run_id,
            )
        )
    return stations, sensors


def parse_openaq_measurements(
    results: list[dict[str, Any]],
    *,
    city: CityConfig,
    station: AirQualityStation,
    sensor: AirQualitySensor,
    run_id: str,
    retrieved_at: datetime | None = None,
) -> pd.DataFrame:
    """Normalize OpenAQ v3 hourly sensor measurements into typed records."""
    ts_retrieved = retrieved_at or datetime.now(UTC)
    rows: list[dict[str, Any]] = []
    for item in results:
        period = item.get("period") or {}
        dt_from_obj = period.get("datetimeFrom") or {}
        raw_utc = dt_from_obj.get("utc") if isinstance(dt_from_obj, dict) else None
        raw_val = item.get("value")
        param_obj = item.get("parameter") or {}
        unit = str(param_obj.get("units") or sensor.unit or "unknown").strip()
        param = str(param_obj.get("name") or sensor.parameter).lower().strip()

        parsed_utc = pd.to_datetime(raw_utc, utc=True, errors="coerce") if raw_utc else pd.NaT
        ts_local = parsed_utc.tz_convert(city.timezone) if pd.notna(parsed_utc) else pd.NaT
        ts_utc_iso = parsed_utc.isoformat() if pd.notna(parsed_utc) else f"INVALID_{raw_utc}"

        rows.append(
            {
                "observation_id": _make_aq_observation_id(
                    city.city_id, station.station_id, sensor.sensor_id, param, ts_utc_iso
                ),
                "city_id": city.city_id,
                "source": "openaq_v3",
                "station_id": station.station_id,
                "station_name": station.name,
                "sensor_id": sensor.sensor_id,
                "parameter": param,
                "value": float(raw_val) if raw_val is not None and not pd.isna(raw_val) else None,
                "unit": unit,
                "observed_at_utc": parsed_utc,
                "observed_at_local": ts_local,
                "latitude": station.latitude,
                "longitude": station.longitude,
                "ingestion_run_id": run_id,
                "retrieved_at": ts_retrieved,
            }
        )
    return pd.DataFrame(rows)


def _skipped_missing_key_record(operation: str, city_id: str, run_id: str, started_at: datetime, t0: float) -> IngestionRunRecord:
    record = IngestionRunRecord(
        run_id=run_id,
        operation=operation,
        domain="air_quality",
        source="openaq_v3",
        city_id=city_id,
        status="skipped",
        started_at_utc=started_at.isoformat(),
        finished_at_utc=datetime.now(UTC).isoformat(),
        duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
        warnings=[MISSING_KEY_INSTRUCTIONS],
    )
    return record


def discover_stations_and_sensors(
    city_id: str | None = None,
    *,
    base_url: str = OPENAQ_BASE_URL,
    page_limit: int = 100,
    max_pages: int = 5,
    throttle_seconds: float = 0.25,
    timeout: float = 60.0,
    max_retries: int = 3,
    root: Path | None = None,
    client: httpx.Client | None = None,
    api_key_override: str | None = None,
) -> tuple[IngestionRunRecord, list[AirQualityStation], list[AirQualitySensor]]:
    """Discover real monitoring stations & sensors inside the city bounding box."""
    run_id = f"aq_disc_{uuid.uuid4().hex[:12]}"
    set_run_id(run_id)
    started_at = datetime.now(UTC)
    t0 = time.perf_counter()
    city = load_city_config(city_id, root=root)

    api_key = api_key_override if api_key_override is not None else _get_openaq_api_key(root)
    if not api_key:
        rec = _skipped_missing_key_record("discover_air_quality_stations", city.city_id, run_id, started_at, t0)
        append_ingestion_run(rec, root=root)
        log_event(logger, logging.WARNING, "openaq_api_key_missing", operation=rec.operation)
        set_run_id(None)
        return rec, [], []

    headers = {"X-API-Key": api_key}
    bbox = f"{city.bounds.min_lon},{city.bounds.min_lat},{city.bounds.max_lon},{city.bounds.max_lat}"
    all_locations: list[dict[str, Any]] = []

    try:
        for page in range(1, max_pages + 1):
            payload = fetch_json_with_retry(
                f"{base_url.rstrip('/')}/locations",
                params={"bbox": bbox, "limit": page_limit, "page": page},
                headers=headers,
                timeout=timeout,
                max_retries=max_retries,
                throttle_seconds=throttle_seconds if page > 1 else 0.0,
                client=client,
            )
            results = payload.get("results", []) if isinstance(payload, dict) else []
            if not results:
                break
            all_locations.extend(results)
            if len(results) < page_limit:
                break

        raw_path, _ = save_raw_json("air_quality", f"{city.city_id}_openaq_locations", all_locations, root=root)
        stations, sensors = parse_openaq_stations(all_locations, city_id=city.city_id, run_id=run_id)

        dirs = ensure_domain_dirs("air_quality", root)
        st_path = dirs["processed"] / f"{city.city_id}_air_quality_stations.parquet"
        sn_path = dirs["processed"] / f"{city.city_id}_air_quality_sensors.parquet"

        if stations:
            st_df = pd.DataFrame([s.model_dump() for s in stations])
            st_df["parameters"] = st_df["parameters"].apply(lambda p: ",".join(p) if isinstance(p, list) else str(p))
            st_df.to_parquet(st_path, index=False)
            register_duckdb_view("v_air_quality_stations", st_path, root=root)

        if sensors:
            sn_df = pd.DataFrame([s.model_dump() for s in sensors])
            sn_df.to_parquet(sn_path, index=False)
            register_duckdb_view("v_air_quality_sensors", sn_path, root=root)

        rec = IngestionRunRecord(
            run_id=run_id,
            operation="discover_air_quality_stations",
            domain="air_quality",
            source="openaq_v3",
            city_id=city.city_id,
            status="succeeded" if stations else "warning",
            started_at_utc=started_at.isoformat(),
            finished_at_utc=datetime.now(UTC).isoformat(),
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            records_retrieved=len(stations),
            records_accepted=len(stations),
            output_files=[raw_path.name] + ([st_path.name] if stations else []) + ([sn_path.name] if sensors else []),
            warnings=[] if stations else ["No OpenAQ v3 locations found within configured bounding box."],
            metadata={"bbox": bbox, "sensors_discovered": len(sensors)},
        )
        append_ingestion_run(rec, root=root)
        return rec, stations, sensors
    except Exception as exc:
        rec = IngestionRunRecord(
            run_id=run_id,
            operation="discover_air_quality_stations",
            domain="air_quality",
            source="openaq_v3",
            city_id=city.city_id,
            status="failed",
            started_at_utc=started_at.isoformat(),
            finished_at_utc=datetime.now(UTC).isoformat(),
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            errors=[f"{type(exc).__name__}: {exc}"],
        )
        append_ingestion_run(rec, root=root)
        log_event(logger, logging.ERROR, "openaq_discovery_failed", error=str(exc))
        return rec, [], []
    finally:
        set_run_id(None)


def _sensor_overlaps_window(sensor: AirQualitySensor, start_date: str, end_date: str) -> bool:
    """Return True if sensor coverage metadata overlaps [start_date, end_date]."""
    win_start = pd.Timestamp(f"{start_date}T00:00:00Z")
    win_end = pd.Timestamp(f"{end_date}T23:59:59Z")
    if sensor.datetime_last_utc:
        last_dt = pd.to_datetime(sensor.datetime_last_utc, utc=True, errors="coerce")
        if pd.notna(last_dt) and last_dt < win_start:
            return False
    if sensor.datetime_first_utc:
        first_dt = pd.to_datetime(sensor.datetime_first_utc, utc=True, errors="coerce")
        if pd.notna(first_dt) and first_dt > win_end:
            return False
    return True


def ingest_air_quality(
    city_id: str | None = None,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    base_url: str = OPENAQ_BASE_URL,
    max_stations: int | None = None,
    page_limit: int = 1000,
    max_pages_per_sensor: int = 50,
    throttle_seconds: float = 0.25,
    timeout: float = 60.0,
    max_retries: int = 3,
    resume: bool = True,
    root: Path | None = None,
    client: httpx.Client | None = None,
    api_key_override: str | None = None,
) -> IngestionRunRecord:
    """Discover stations/sensors and ingest historical hourly measurements for target pollutants."""
    run_id = f"aq_ing_{uuid.uuid4().hex[:12]}"
    set_run_id(run_id)
    started_at = datetime.now(UTC)
    t0 = time.perf_counter()
    city = load_city_config(city_id, root=root)

    api_key = api_key_override if api_key_override is not None else _get_openaq_api_key(root)
    if not api_key:
        rec = _skipped_missing_key_record("ingest_air_quality", city.city_id, run_id, started_at, t0)
        append_ingestion_run(rec, root=root)
        log_event(logger, logging.WARNING, "openaq_api_key_missing", operation=rec.operation)
        set_run_id(None)
        return rec

    if not end_date:
        end_date = datetime.now(UTC).date().isoformat()
    if not start_date:
        end_dt = datetime.fromisoformat(end_date).date()
        start_date = (end_dt - timedelta(days=29)).isoformat()

    try:
        disc_rec, stations, sensors = discover_stations_and_sensors(
            city.city_id,
            base_url=base_url,
            throttle_seconds=throttle_seconds,
            timeout=timeout,
            max_retries=max_retries,
            root=root,
            client=client,
            api_key_override=api_key,
        )
        if disc_rec.status == "failed":
            raise RuntimeError(f"Station discovery failed: {'; '.join(disc_rec.errors)}")

        selected_stations = stations if max_stations is None else stations[:max_stations]
        station_map = {s.station_id: s for s in selected_stations}
        target_sensors = [
            sn
            for sn in sensors
            if sn.station_id in station_map
            and sn.parameter in TARGET_POLLUTANTS
            and _sensor_overlaps_window(sn, start_date, end_date)
        ]

        dirs = ensure_domain_dirs("air_quality", root)
        processed_path = dirs["processed"] / f"{city.city_id}_air_quality_observations.parquet"
        existing_max_ts: dict[int, pd.Timestamp] = {}
        if resume and processed_path.exists():
            prev_df = pd.read_parquet(processed_path, columns=["sensor_id", "observed_at_utc"])
            prev_df["observed_at_utc"] = pd.to_datetime(prev_df["observed_at_utc"], utc=True, errors="coerce")
            for sid, grp in prev_df.dropna(subset=["observed_at_utc"]).groupby("sensor_id"):
                existing_max_ts[int(sid)] = grp["observed_at_utc"].max()

        headers = {"X-API-Key": api_key}
        all_raw_records: list[dict[str, Any]] = []
        frames: list[pd.DataFrame] = []
        warnings: list[str] = []

        win_start_ts = pd.Timestamp(f"{start_date}T00:00:00Z")
        win_end_ts = pd.Timestamp(f"{end_date}T23:59:59Z")

        for sensor in target_sensors:
            station = station_map[sensor.station_id]
            eff_start_ts = win_start_ts
            if resume and sensor.sensor_id in existing_max_ts:
                prev_max = existing_max_ts[sensor.sensor_id]
                if win_start_ts <= prev_max < win_end_ts:
                    eff_start_ts = prev_max + timedelta(seconds=1)
                elif prev_max >= win_end_ts:
                    # Only skip if the sensor already has records inside [win_start_ts, win_end_ts]
                    prev_in_win = pd.read_parquet(
                        processed_path,
                        columns=["sensor_id", "observed_at_utc"],
                    )
                    s_ts = pd.to_datetime(
                        prev_in_win.loc[prev_in_win["sensor_id"] == sensor.sensor_id, "observed_at_utc"],
                        utc=True,
                        errors="coerce",
                    )
                    if ((s_ts >= win_start_ts) & (s_ts <= win_end_ts)).any():
                        continue

            for page in range(1, max_pages_per_sensor + 1):
                try:
                    payload = fetch_json_with_retry(
                        f"{base_url.rstrip('/')}/sensors/{sensor.sensor_id}/measurements/hourly",
                        params={
                            "datetime_from": eff_start_ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
                            "datetime_to": f"{end_date}T23:59:59Z",
                            "limit": page_limit,
                            "page": page,
                        },
                        headers=headers,
                        timeout=timeout,
                        max_retries=max_retries,
                        throttle_seconds=throttle_seconds,
                        client=client,
                    )
                except Exception as exc:
                    warnings.append(f"Sensor {sensor.sensor_id} ({sensor.parameter}) page {page}: {exc}")
                    break

                results = payload.get("results", []) if isinstance(payload, dict) else []
                if not results:
                    break
                all_raw_records.extend(
                    {"station_id": station.station_id, "sensor_id": sensor.sensor_id, "raw": r}
                    for r in results
                )
                frames.append(
                    parse_openaq_measurements(
                        results,
                        city=city,
                        station=station,
                        sensor=sensor,
                        run_id=run_id,
                    )
                )
                if len(results) < page_limit:
                    break

        raw_path, raw_sha = save_raw_json(
            "air_quality",
            f"{city.city_id}_openaq_measurements_{start_date}_to_{end_date}",
            all_raw_records,
            root=root,
        )

        raw_df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        validated_df, quality_report = validate_air_quality_dataframe(
            raw_df,
            bounds=city.bounds,
            run_id=run_id,
            city_id=city.city_id,
            source="openaq_v3",
        )

        dirs = ensure_domain_dirs("air_quality", root)
        processed_path = dirs["processed"] / f"{city.city_id}_air_quality_observations.parquet"
        curated_path = dirs["curated"] / f"{city.city_id}_air_quality_observations_valid.parquet"
        report_path = write_quality_report(
            "air_quality", f"{city.city_id}_air_quality", quality_report, root=root
        )

        net_new = 0
        total_stored = 0
        if not validated_df.empty:
            combined_df, net_new = merge_and_save_parquet(
                validated_df, processed_path, dedup_key="observation_id"
            )
            total_stored = int(len(combined_df))
            curated_input = validated_df[
                validated_df["data_quality_status"] != "INVALID"
            ].reset_index(drop=True)
            merge_and_save_parquet(curated_input, curated_path, dedup_key="observation_id")
            register_duckdb_view("v_air_quality_observations", processed_path, root=root)

            valid_ts = pd.to_datetime(combined_df["observed_at_utc"], utc=True, errors="coerce").dropna()
            manifest = {
                "domain": "air_quality",
                "city_id": city.city_id,
                "source": "openaq_v3",
                "latest_run_id": run_id,
                "raw_file": raw_path.name,
                "raw_sha256": raw_sha,
                "total_records_processed": total_stored,
                "net_new_records_last_run": int(net_new),
                "stations_discovered": len(stations),
                "sensors_targeted": len(target_sensors),
                "coverage_start_utc": valid_ts.min().isoformat() if not valid_ts.empty else None,
                "coverage_end_utc": valid_ts.max().isoformat() if not valid_ts.empty else None,
                "updated_at_utc": datetime.now(UTC).isoformat(),
            }
            write_manifest(dirs["processed"] / f"{city.city_id}_air_quality_manifest.json", manifest)

        counts = quality_report["status_counts"]
        if len(raw_df) == 0:
            warnings.append("No measurements returned for the selected Kolkata stations/date range.")

        rec = IngestionRunRecord(
            run_id=run_id,
            operation="ingest_air_quality",
            domain="air_quality",
            source="openaq_v3",
            city_id=city.city_id,
            status="warning" if (warnings or counts["INVALID"] > 0) else "succeeded",
            started_at_utc=started_at.isoformat(),
            finished_at_utc=datetime.now(UTC).isoformat(),
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            records_retrieved=int(len(raw_df)),
            records_accepted=int(counts["VALID"] + counts["WARNING"]),
            records_rejected=int(counts["INVALID"]),
            warnings=warnings,
            output_files=[raw_path.name, report_path.name]
            + ([processed_path.name, curated_path.name] if not validated_df.empty else []),
            metadata={
                "start_date": start_date,
                "end_date": end_date,
                "stations_discovered": len(stations),
                "sensors_targeted": len(target_sensors),
                "net_new_records": int(net_new),
                "total_stored_records": total_stored,
            },
        )
        append_ingestion_run(rec, root=root)
        return rec
    except Exception as exc:
        rec = IngestionRunRecord(
            run_id=run_id,
            operation="ingest_air_quality",
            domain="air_quality",
            source="openaq_v3",
            city_id=city.city_id,
            status="failed",
            started_at_utc=started_at.isoformat(),
            finished_at_utc=datetime.now(UTC).isoformat(),
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 1),
            errors=[f"{type(exc).__name__}: {exc}"],
        )
        append_ingestion_run(rec, root=root)
        log_event(logger, logging.ERROR, "openaq_ingestion_failed", error=str(exc))
        return rec
    finally:
        set_run_id(None)
