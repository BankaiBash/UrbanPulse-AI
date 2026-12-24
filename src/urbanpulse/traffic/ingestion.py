"""Module 3.1 — Reproducible traffic benchmark download, validation, Parquet & DuckDB ingestion."""

from __future__ import annotations

import hashlib
import logging
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import httpx
import numpy as np
import pandas as pd

from urbanpulse.common.config import get_paths
from urbanpulse.common.logging_utils import get_logger, log_event
from urbanpulse.ingestion.models import IngestionRunRecord
from urbanpulse.ingestion.storage import append_ingestion_run, write_manifest, write_quality_report
from urbanpulse.traffic.models import (
    TrafficAvailabilityStatus,
    TrafficDatasetSpec,
    TrafficIngestionResult,
    TrafficQualityReport,
)
from urbanpulse.traffic.registry import get_traffic_dataset_spec

logger = get_logger("urbanpulse.traffic.ingestion")


def _file_hashes(path: Path) -> tuple[str, str, int]:
    """Return `(sha256_hex, md5_hex, size_bytes)` by streaming the file."""
    sha = hashlib.sha256()
    md5 = hashlib.md5()
    size = 0
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            sha.update(chunk)
            md5.update(chunk)
            size += len(chunk)
    return sha.hexdigest(), md5.hexdigest(), size


def _download_stream(
    url: str,
    dest: Path,
    *,
    timeout_seconds: float = 120.0,
    max_attempts: int = 3,
) -> Path:
    """Stream a remote file to disk atomically via a temporary part file."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(dest.suffix + ".part")
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            with httpx.Client(timeout=timeout_seconds, follow_redirects=True) as client:
                with client.stream("GET", url) as resp:
                    resp.raise_for_status()
                    with tmp_path.open("wb") as fh:
                        for chunk in resp.iter_bytes(chunk_size=1024 * 512):
                            fh.write(chunk)
            tmp_path.replace(dest)
            return dest
        except Exception as exc:
            last_exc = exc
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            if attempt < max_attempts:
                time.sleep(1.5 * attempt)
    raise RuntimeError(f"Failed to download {url} after {max_attempts} attempts: {last_exc}")


def download_traffic_raw(
    dataset_id: str = "metr_la",
    *,
    force: bool = False,
    root: Path | None = None,
) -> dict[str, Any]:
    """Download immutable raw traffic observations and sensor coordinates with checksum manifest."""
    spec = get_traffic_dataset_spec(dataset_id)
    paths = get_paths(root)
    raw_dir = paths.data_raw / "traffic" / dataset_id
    raw_dir.mkdir(parents=True, exist_ok=True)

    obs_raw = raw_dir / f"{dataset_id}.csv"
    sensors_raw = raw_dir / f"{dataset_id}_sensor_locations.csv"

    if force or not obs_raw.exists():
        log_event(logger, logging.INFO, "traffic_download_start", dataset_id=dataset_id, target="observations")
        _download_stream(spec.observations_url, obs_raw, timeout_seconds=180.0)
    if force or not sensors_raw.exists():
        log_event(logger, logging.INFO, "traffic_download_start", dataset_id=dataset_id, target="sensors")
        _download_stream(spec.sensors_url, sensors_raw, timeout_seconds=60.0)

    obs_sha256, obs_md5, obs_bytes = _file_hashes(obs_raw)
    sen_sha256, sen_md5, sen_bytes = _file_hashes(sensors_raw)

    if spec.expected_md5_observations and obs_md5 != spec.expected_md5_observations:
        raise ValueError(
            f"Checksum mismatch for {obs_raw.name}: expected MD5 {spec.expected_md5_observations}, got {obs_md5}"
        )

    combined_fp = hashlib.sha256(f"{obs_sha256}:{sen_sha256}".encode()).hexdigest()
    manifest = {
        "dataset_id": spec.dataset_id,
        "city_id": spec.city_id,
        "data_type": spec.data_type.value,
        "source_name": spec.source_name,
        "license": spec.license,
        "observations_file": obs_raw.name,
        "observations_url": spec.observations_url,
        "observations_bytes": obs_bytes,
        "observations_sha256": obs_sha256,
        "observations_md5": obs_md5,
        "sensors_file": sensors_raw.name,
        "sensors_url": spec.sensors_url,
        "sensors_bytes": sen_bytes,
        "sensors_sha256": sen_sha256,
        "sensors_md5": sen_md5,
        "dataset_fingerprint_sha256": combined_fp,
        "retrieved_at_utc": datetime.now(UTC).isoformat(),
    }
    write_manifest(raw_dir / "manifest.json", manifest)
    return manifest


def _parse_sensors_csv(sensors_path: Path, spec: TrafficDatasetSpec) -> tuple[pd.DataFrame, int, int]:
    """Parse METR-LA (`index,sensor_id,latitude,longitude`) or PEMS-BAY (`id,lat,lon`) sensor CSV."""
    df = pd.read_csv(sensors_path)
    cols_lower = {c.lower().strip(): c for c in df.columns}
    if {"sensor_id", "latitude", "longitude"}.issubset(cols_lower):
        norm = pd.DataFrame(
            {
                "sensor_index": (
                    pd.to_numeric(df[cols_lower["index"]], errors="coerce").astype("Int64")
                    if "index" in cols_lower
                    else pd.Series(range(len(df)), dtype="Int64")
                ),
                "sensor_id": df[cols_lower["sensor_id"]].astype(str).str.strip(),
                "latitude": pd.to_numeric(df[cols_lower["latitude"]], errors="coerce"),
                "longitude": pd.to_numeric(df[cols_lower["longitude"]], errors="coerce"),
            }
        )
    else:
        # PEMS-BAY headerless format: sensor_id,latitude,longitude
        raw_no_hdr = pd.read_csv(sensors_path, header=None, names=["sensor_id", "latitude", "longitude"])
        norm = pd.DataFrame(
            {
                "sensor_index": pd.Series(range(len(raw_no_hdr)), dtype="Int64"),
                "sensor_id": raw_no_hdr["sensor_id"].astype(str).str.strip(),
                "latitude": pd.to_numeric(raw_no_hdr["latitude"], errors="coerce"),
                "longitude": pd.to_numeric(raw_no_hdr["longitude"], errors="coerce"),
            }
        )

    dup_sensors = int(norm["sensor_id"].duplicated().sum())
    if dup_sensors > 0:
        norm = norm.drop_duplicates(subset=["sensor_id"], keep="first").reset_index(drop=True)

    valid_coords = (
        norm["latitude"].between(-90.0, 90.0, inclusive="both")
        & norm["longitude"].between(-180.0, 180.0, inclusive="both")
    )
    # Geographic sanity check for California benchmark bounds (lat 32..42, lon -125..-114)
    in_ca_bounds = norm["latitude"].between(32.0, 42.0) & norm["longitude"].between(-125.0, -114.0)
    invalid_coord_count = int((~valid_coords | ~in_ca_bounds).sum())
    norm["coordinate_valid"] = valid_coords & in_ca_bounds
    norm["city_id"] = spec.city_id
    norm["dataset_id"] = spec.dataset_id
    norm["data_type"] = spec.data_type.value
    norm["source"] = spec.source_name
    return norm, dup_sensors, invalid_coord_count


def _register_traffic_duckdb(
    *,
    db_path: Path,
    spec: TrafficDatasetSpec,
    sensors_parquet: Path,
    observations_parquet: Path,
    report: TrafficQualityReport,
    manifest: dict[str, Any],
) -> None:
    """Register traffic views and benchmark metadata tables in DuckDB without modifying M1/M2 tables."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    sen_sql = str(sensors_parquet.resolve()).replace("'", "''")
    obs_sql = str(observations_parquet.resolve()).replace("'", "''")
    sen_view = f"{spec.dataset_id}_sensors"
    obs_view = f"{spec.dataset_id}_observations"

    con = duckdb.connect(str(db_path))
    try:
        con.execute(f"CREATE OR REPLACE VIEW {sen_view} AS SELECT * FROM read_parquet('{sen_sql}')")
        con.execute(f"CREATE OR REPLACE VIEW {obs_view} AS SELECT * FROM read_parquet('{obs_sql}')")

        con.execute(
            """
            CREATE TABLE IF NOT EXISTS traffic_dataset_registry (
                dataset_id VARCHAR PRIMARY KEY,
                display_name VARCHAR,
                city_id VARCHAR,
                data_type VARCHAR,
                availability_status VARCHAR,
                is_fixture BOOLEAN,
                source VARCHAR,
                license VARCHAR,
                sensor_count BIGINT,
                timestamp_count BIGINT,
                total_observations BIGINT,
                missing_observations BIGINT,
                zero_speed_observations BIGINT,
                speed_unit VARCHAR,
                sampling_interval_minutes INTEGER,
                temporal_coverage_start_utc VARCHAR,
                temporal_coverage_end_utc VARCHAR,
                dataset_fingerprint_sha256 VARCHAR,
                updated_at_utc VARCHAR
            )
            """
        )
        con.execute("DELETE FROM traffic_dataset_registry WHERE dataset_id = ?", [spec.dataset_id])
        con.execute(
            """
            INSERT INTO traffic_dataset_registry VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                spec.dataset_id,
                spec.display_name,
                spec.city_id,
                spec.data_type.value,
                report.availability_status.value,
                report.is_fixture,
                spec.source_name,
                spec.license,
                report.sensor_count,
                report.timestamp_count,
                report.total_observations,
                report.missing_observations,
                report.zero_speed_observations,
                spec.speed_unit,
                spec.sampling_interval_minutes,
                report.temporal_coverage_start_utc,
                report.temporal_coverage_end_utc,
                report.dataset_fingerprint_sha256,
                manifest.get("processed_at_utc", report.generated_at_utc),
            ],
        )

        con.execute(
            """
            CREATE TABLE IF NOT EXISTS traffic_quality_reports (
                dataset_id VARCHAR PRIMARY KEY,
                availability_status VARCHAR,
                is_fixture BOOLEAN,
                missing_pct DOUBLE,
                zero_speed_pct DOUBLE,
                missing_timestamp_intervals BIGINT,
                duplicate_timestamps BIGINT,
                duplicate_sensor_ids BIGINT,
                invalid_coordinate_sensors BIGINT,
                min_speed_mph DOUBLE,
                max_speed_mph DOUBLE,
                mean_speed_mph DOUBLE,
                dataset_fingerprint_sha256 VARCHAR,
                generated_at_utc VARCHAR
            )
            """
        )
        con.execute("DELETE FROM traffic_quality_reports WHERE dataset_id = ?", [spec.dataset_id])
        con.execute(
            """
            INSERT INTO traffic_quality_reports VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                spec.dataset_id,
                report.availability_status.value,
                report.is_fixture,
                report.missing_pct,
                report.zero_speed_pct,
                report.missing_timestamp_intervals,
                report.duplicate_timestamps,
                report.duplicate_sensor_ids,
                report.invalid_coordinate_sensors,
                report.min_speed_mph,
                report.max_speed_mph,
                report.mean_speed_mph,
                report.dataset_fingerprint_sha256,
                report.generated_at_utc,
            ],
        )
    finally:
        con.close()


def ingest_traffic_dataset(
    dataset_id: str = "metr_la",
    *,
    download: bool = False,
    force_download: bool = False,
    observations_csv: Path | None = None,
    sensors_csv: Path | None = None,
    is_fixture: bool = False,
    root: Path | None = None,
) -> TrafficIngestionResult:
    """Validate, normalize, store Parquet, and register a Module 3 traffic dataset in DuckDB."""
    started_perf = time.perf_counter()
    started_utc = datetime.now(UTC).isoformat()
    run_id = f"m3_traffic_{uuid.uuid4().hex[:12]}"
    spec: TrafficDatasetSpec = get_traffic_dataset_spec(dataset_id)
    paths = get_paths(root)

    raw_dir = paths.data_raw / "traffic" / dataset_id
    proc_dir = paths.data_processed / "traffic" / dataset_id
    proc_dir.mkdir(parents=True, exist_ok=True)

    obs_path = observations_csv or (raw_dir / f"{dataset_id}.csv")
    sen_path = sensors_csv or (raw_dir / f"{dataset_id}_sensor_locations.csv")

    if download and observations_csv is None and sensors_csv is None:
        download_traffic_raw(dataset_id, force=force_download, root=root)

    if not obs_path.exists() or not sen_path.exists():
        raise FileNotFoundError(
            f"Raw traffic files not found for '{dataset_id}'. Expected {obs_path} and {sen_path}. "
            "Pass download=True or supply local CSV paths."
        )

    obs_sha256, _, _ = _file_hashes(obs_path)
    sen_sha256, _, _ = _file_hashes(sen_path)
    fingerprint = hashlib.sha256(f"{obs_sha256}:{sen_sha256}".encode()).hexdigest()

    sensors_df, dup_sensors, invalid_coords = _parse_sensors_csv(sen_path, spec)

    wide_df = pd.read_csv(obs_path)
    if wide_df.empty or len(wide_df.columns) < 2:
        raise ValueError(f"Traffic observations CSV '{obs_path}' has insufficient columns or rows.")

    ts_col = wide_df.columns[0]
    sensor_cols = [str(c).strip() for c in wide_df.columns[1:]]
    wide_df.columns = [ts_col, *sensor_cols]

    # Timestamp parsing & localization (America/Los_Angeles -> UTC)
    parsed_local = pd.to_datetime(wide_df[ts_col], errors="coerce")
    invalid_ts = int(parsed_local.isna().sum())
    if invalid_ts > 0:
        wide_df = wide_df.loc[parsed_local.notna()].copy()
        parsed_local = parsed_local.loc[parsed_local.notna()]

    localized = parsed_local.dt.tz_localize(
        spec.timezone, ambiguous="NaT", nonexistent="shift_forward"
    )
    wide_df["_ts_local"] = localized
    wide_df = wide_df.loc[wide_df["_ts_local"].notna()].copy()
    wide_df["_ts_utc"] = wide_df["_ts_local"].dt.tz_convert("UTC")

    dup_timestamps = int(wide_df["_ts_utc"].duplicated().sum())
    if dup_timestamps > 0:
        wide_df = wide_df.drop_duplicates(subset=["_ts_utc"], keep="first")

    wide_df = wide_df.sort_values("_ts_utc", ascending=True).reset_index(drop=True)

    # Sampling frequency validation
    ts_utc_series = wide_df["_ts_utc"]
    diffs = ts_utc_series.diff().dropna().dt.total_seconds()
    expected_step = spec.sampling_interval_minutes * 60
    missing_intervals = int((diffs > expected_step * 1.1).sum())
    if len(ts_utc_series) >= 2:
        span_seconds = (ts_utc_series.iloc[-1] - ts_utc_series.iloc[0]).total_seconds()
        expected_ts_count = int(round(span_seconds / expected_step)) + 1
    else:
        expected_ts_count = int(len(ts_utc_series))

    # Sensor cross-check
    meta_ids = set(sensors_df["sensor_id"].tolist())
    obs_ids = set(sensor_cols)
    matched_ids = sorted(meta_ids & obs_ids)
    unmatched_obs = sorted(obs_ids - meta_ids)
    unmatched_meta = sorted(meta_ids - obs_ids)

    # Melt to tidy long format preserving missing & 0.0 mph dropout flags (never deleting!)
    long_df = wide_df.melt(
        id_vars=["_ts_utc", "_ts_local"],
        value_vars=sensor_cols,
        var_name="sensor_id",
        value_name="speed_mph",
    )
    long_df = long_df.rename(columns={"_ts_utc": "timestamp_utc", "_ts_local": "timestamp_local"})
    long_df["speed_mph"] = pd.to_numeric(long_df["speed_mph"], errors="coerce").astype("float32")
    long_df["unit"] = spec.speed_unit
    long_df["city_id"] = spec.city_id
    long_df["dataset_id"] = spec.dataset_id
    long_df["data_type"] = spec.data_type.value
    long_df["is_missing"] = long_df["speed_mph"].isna()
    long_df["is_zero_speed"] = long_df["speed_mph"].eq(0.0).fillna(False)

    total_obs = int(len(long_df))
    missing_obs = int(long_df["is_missing"].sum())
    valid_non_null = total_obs - missing_obs
    zero_speed_obs = int(long_df["is_zero_speed"].sum())
    missing_pct = round((missing_obs / total_obs * 100.0) if total_obs else 0.0, 4)
    zero_pct = round((zero_speed_obs / total_obs * 100.0) if total_obs else 0.0, 4)

    non_null_vals = long_df["speed_mph"].dropna().to_numpy(dtype=np.float64)
    min_speed = round(float(np.min(non_null_vals)), 3) if len(non_null_vals) else None
    max_speed = round(float(np.max(non_null_vals)), 3) if len(non_null_vals) else None
    mean_speed = round(float(np.mean(non_null_vals)), 3) if len(non_null_vals) else None

    availability = (
        TrafficAvailabilityStatus.FIXTURE_ONLY
        if is_fixture
        else TrafficAvailabilityStatus.AVAILABLE
    )

    warnings: list[str] = []
    if is_fixture:
        warnings.append("FIXTURE_ONLY: Ingested from synthetic/local test fixture, not real Caltrans data.")
    if zero_speed_obs > 0:
        warnings.append(
            f"Detected {zero_speed_obs:,} zero-speed (0.0 mph) observations ({zero_pct:.2f}%); "
            "preserved and flagged via is_zero_speed=True (typical PeMS sensor dropouts)."
        )
    if missing_intervals > 0:
        warnings.append(f"Detected {missing_intervals} timestamp interval gap(s) > {expected_step}s.")
    if unmatched_obs or unmatched_meta:
        warnings.append(
            f"Sensor ID mismatch: {len(unmatched_obs)} unmatched in observations, "
            f"{len(unmatched_meta)} unmatched in metadata."
        )

    sensors_parquet = proc_dir / f"{dataset_id}_sensors.parquet"
    obs_parquet = proc_dir / f"{dataset_id}_observations.parquet"
    sensors_df.to_parquet(sensors_parquet, index=False)
    long_df.to_parquet(obs_parquet, index=False, compression="zstd")

    now_utc = datetime.now(UTC).isoformat()
    report = TrafficQualityReport(
        dataset_id=spec.dataset_id,
        city_id=spec.city_id,
        data_type=spec.data_type,
        availability_status=availability,
        is_fixture=is_fixture,
        sensor_count=int(len(sensors_df)),
        matched_sensor_count=len(matched_ids),
        unmatched_observation_sensors=unmatched_obs,
        unmatched_metadata_sensors=unmatched_meta,
        duplicate_sensor_ids=dup_sensors,
        invalid_coordinate_sensors=invalid_coords,
        timestamp_count=int(len(ts_utc_series)),
        expected_timestamp_count=expected_ts_count,
        missing_timestamp_intervals=missing_intervals,
        duplicate_timestamps=dup_timestamps,
        sampling_interval_seconds=expected_step,
        temporal_coverage_start_utc=(
            ts_utc_series.iloc[0].isoformat() if len(ts_utc_series) else None
        ),
        temporal_coverage_end_utc=(
            ts_utc_series.iloc[-1].isoformat() if len(ts_utc_series) else None
        ),
        total_observations=total_obs,
        valid_non_null_observations=valid_non_null,
        missing_observations=missing_obs,
        missing_pct=missing_pct,
        zero_speed_observations=zero_speed_obs,
        zero_speed_pct=zero_pct,
        min_speed_mph=min_speed,
        max_speed_mph=max_speed,
        mean_speed_mph=mean_speed,
        dataset_fingerprint_sha256=fingerprint,
        generated_at_utc=now_utc,
        notes=list(spec.caveats) + warnings,
    )

    manifest_path = proc_dir / "manifest.json"
    processed_manifest = {
        "run_id": run_id,
        "dataset_id": spec.dataset_id,
        "city_id": spec.city_id,
        "data_type": spec.data_type.value,
        "availability_status": availability.value,
        "is_fixture": is_fixture,
        "dataset_fingerprint_sha256": fingerprint,
        "sensors_parquet": str(sensors_parquet),
        "observations_parquet": str(obs_parquet),
        "sensor_count": int(len(sensors_df)),
        "timestamp_count": int(len(ts_utc_series)),
        "total_observations": total_obs,
        "processed_at_utc": now_utc,
    }
    write_manifest(manifest_path, processed_manifest)
    quality_path = write_quality_report("traffic", dataset_id, report.model_dump(), root=root)

    _register_traffic_duckdb(
        db_path=paths.warehouse_db,
        spec=spec,
        sensors_parquet=sensors_parquet,
        observations_parquet=obs_parquet,
        report=report,
        manifest=processed_manifest,
    )

    duration_ms = round((time.perf_counter() - started_perf) * 1000.0, 2)
    append_ingestion_run(
        IngestionRunRecord(
            run_id=run_id,
            operation="ingest_traffic_benchmark",
            domain="traffic",
            source=spec.source_name,
            city_id=spec.city_id,
            status="warning" if warnings else "succeeded",
            started_at_utc=started_utc,
            finished_at_utc=datetime.now(UTC).isoformat(),
            duration_ms=duration_ms,
            records_retrieved=total_obs,
            records_accepted=total_obs,
            records_rejected=invalid_ts,
            warnings=warnings,
            output_files=[str(sensors_parquet), str(obs_parquet), str(quality_path)],
            metadata={
                "dataset_id": spec.dataset_id,
                "availability_status": availability.value,
                "fingerprint_sha256": fingerprint,
            },
        ),
        root=root,
    )

    log_event(
        logger,
        logging.INFO,
        "traffic_ingestion_complete",
        run_id=run_id,
        dataset_id=spec.dataset_id,
        availability=availability.value,
        sensors=len(sensors_df),
        observations=total_obs,
    )

    return TrafficIngestionResult(
        run_id=run_id,
        dataset_id=spec.dataset_id,
        city_id=spec.city_id,
        data_type=spec.data_type,
        availability_status=availability,
        sensor_count=int(len(sensors_df)),
        timestamp_count=int(len(ts_utc_series)),
        total_observations=total_obs,
        missing_observations=missing_obs,
        zero_speed_observations=zero_speed_obs,
        dataset_fingerprint_sha256=fingerprint,
        sensors_parquet=str(sensors_parquet),
        observations_parquet=str(obs_parquet),
        manifest_path=str(manifest_path),
        quality_report_path=str(quality_path),
        duckdb_registered=True,
        warnings=warnings,
    )
