"""Reproducible Module 1 end-to-end Urban Data Engineering pipeline."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from urbanpulse.common.config import get_paths, load_city_config
from urbanpulse.common.logging_utils import get_logger, log_event
from urbanpulse.data_engineering.ingestion import (
    compute_sha256,
    fetch_dataset,
    find_latest_raw_file,
    ingest_local_file,
    load_raw_dataframe,
    load_raw_manifest,
)
from urbanpulse.data_engineering.quality import compute_quality_score
from urbanpulse.data_engineering.schemas import DatasetSpec, get_dataset_spec
from urbanpulse.data_engineering.validators import (
    detect_duplicates,
    detect_missing_values,
    detect_outliers_and_bounds,
    normalize_column_names,
    standardize_timestamps,
    validate_coordinates,
    validate_schema,
)

logger = get_logger("urbanpulse.pipeline")


def _safe_json_records(df: pd.DataFrame, max_rows: int = 200) -> list[dict[str, Any]]:
    """Convert DataFrame slice into JSON-safe Python records without NaN/Timestamp errors."""
    sliced = df.head(max_rows).copy()
    for col in sliced.columns:
        if isinstance(sliced[col].dtype, pd.DatetimeTZDtype) or pd.api.types.is_datetime64_any_dtype(
            sliced[col]
        ):
            sliced[col] = sliced[col].astype("object").where(sliced[col].notna(), None)
            sliced[col] = sliced[col].apply(
                lambda v: v.isoformat() if hasattr(v, "isoformat") and v is not None else None
            )
    records = sliced.replace({np.nan: None, np.inf: None, -np.inf: None}).to_dict(orient="records")
    return records


def _record_step(
    steps: list[dict[str, Any]],
    step_name: str,
    status: str,
    started: float,
    detail: str,
    callback: Callable[[list[dict[str, Any]]], None] | None = None,
) -> None:
    duration_ms = round((time.perf_counter() - started) * 1000.0, 1)
    steps.append(
        {
            "step": step_name,
            "status": status,
            "duration_ms": duration_ms,
            "detail": detail,
            "completed_at": datetime.now(UTC).isoformat(),
        }
    )
    log_event(
        logger,
        logging.INFO if status != "failed" else logging.ERROR,
        f"pipeline_step:{step_name}",
        status=status,
        duration_ms=duration_ms,
        detail=detail,
    )
    if callback is not None:
        callback(list(steps))


def _update_duckdb_view(warehouse_db: Path, view_name: str, parquet_path: Path) -> None:
    """Register or refresh a DuckDB view pointing directly at the processed Parquet file."""
    warehouse_db.parent.mkdir(parents=True, exist_ok=True)
    escaped_path = str(parquet_path.resolve()).replace("'", "''")
    safe_view = "".join(c if c.isalnum() or c == "_" else "_" for c in view_name)
    con = duckdb.connect(str(warehouse_db))
    try:
        con.execute(
            f"CREATE OR REPLACE VIEW {safe_view} AS SELECT * FROM read_parquet('{escaped_path}')"
        )
    finally:
        con.close()


def _save_report_artifacts(
    dataset_id: str,
    report: dict[str, Any],
    raw_preview_df: pd.DataFrame,
    processed_preview_df: pd.DataFrame,
    root: Path | None = None,
) -> Path:
    report_dir = get_paths(root).artifacts_reports / dataset_id
    report_dir.mkdir(parents=True, exist_ok=True)

    report_path = report_dir / "quality_report.json"
    report_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    # Persist compact previews for fast API reads
    (report_dir / "raw_preview.json").write_text(
        json.dumps(_safe_json_records(raw_preview_df, 200), default=str), encoding="utf-8"
    )
    (report_dir / "processed_preview.json").write_text(
        json.dumps(_safe_json_records(processed_preview_df, 200), default=str), encoding="utf-8"
    )
    return report_path


def run_pipeline(
    dataset_id: str,
    *,
    input_file: Path | None = None,
    fetch_live: bool = False,
    start_date: str | None = None,
    end_date: str | None = None,
    root: Path | None = None,
    on_step: Callable[[list[dict[str, Any]]], None] | None = None,
) -> dict[str, Any]:
    """Execute the complete reproducible Module 1 pipeline for a registered dataset."""
    run_started = time.perf_counter()
    spec: DatasetSpec = get_dataset_spec(dataset_id)
    city = load_city_config(spec.city_id, root=root)
    paths = get_paths(root)

    steps: list[dict[str, Any]] = []
    transformations: list[dict[str, str]] = []

    log_event(logger, logging.INFO, "pipeline_start", dataset_id=dataset_id, city_id=city.city_id)

    # 1. Resolve or acquire immutable raw file
    t0 = time.perf_counter()
    manifest: dict[str, Any] | None = None
    raw_file: Path
    if input_file is not None:
        raw_file, manifest = ingest_local_file(spec, city, input_file, root=root)
        acq_detail = f"Ingested local file into raw storage: {raw_file.name}"
    elif fetch_live:
        raw_file, manifest = fetch_dataset(
            spec, city, start_date=start_date, end_date=end_date, root=root
        )
        acq_detail = f"Fetched live data from {spec.source_name}: {raw_file.name}"
    else:
        found_raw = find_latest_raw_file(dataset_id, city.city_id, root=root)
        if found_raw is None:
            raise FileNotFoundError(
                f"No raw data found for '{dataset_id}'. Pass fetch_live=True or input_file."
            )
        raw_file = found_raw
        manifest = load_raw_manifest(dataset_id, city.city_id, root=root)
        acq_detail = f"Loaded existing immutable raw file: {raw_file.name}"
    _record_step(steps, "acquire_raw", "completed", t0, acq_detail, on_step)

    # 2. Load raw DataFrame (raw file stays untouched)
    t0 = time.perf_counter()
    raw_df = load_raw_dataframe(raw_file, spec)
    raw_row_count = int(len(raw_df))
    raw_col_count = int(len(raw_df.columns))
    if raw_row_count == 0:
        raise ValueError(f"Raw dataset '{raw_file.name}' contains zero rows.")
    _record_step(
        steps,
        "load_raw",
        "completed",
        t0,
        f"Loaded {raw_row_count:,} raw rows × {raw_col_count} columns.",
        on_step,
    )

    # 3. Column name standardization
    t0 = time.perf_counter()
    work_df, rename_map = normalize_column_names(raw_df)
    renamed_cols = {k: v for k, v in rename_map.items() if k != v}
    if renamed_cols:
        transformations.append(
            {
                "name": "normalize_column_names",
                "detail": f"Normalized {len(renamed_cols)} column header(s) to snake_case.",
                "affected": json.dumps(renamed_cols),
            }
        )
    raw_missing_report = detect_missing_values(work_df)
    _record_step(
        steps,
        "normalize_schema",
        "completed",
        t0,
        f"Normalized headers ({len(renamed_cols)} renamed).",
        on_step,
    )

    # 4. Schema validation
    t0 = time.perf_counter()
    schema_report = validate_schema(work_df, spec.required_columns)
    schema_status = "completed" if schema_report["valid"] else "warning"
    _record_step(
        steps,
        "validate_schema",
        schema_status,
        t0,
        (
            "All required columns present."
            if schema_report["valid"]
            else f"Missing required columns: {', '.join(schema_report['missing_columns'])}"
        ),
        on_step,
    )

    # 5. Timestamp standardization (UTC + local city timezone)
    t0 = time.perf_counter()
    work_df, timestamp_report = standardize_timestamps(
        work_df, spec.timestamp_column, assume_tz=spec.assume_timestamp_tz
    )
    if timestamp_report["column_found"]:
        transformations.append(
            {
                "name": "standardize_timestamps",
                "detail": (
                    f"Converted '{spec.timestamp_column}' to UTC and added 'timestamp_local' "
                    f"({spec.assume_timestamp_tz}). Invalid unparseable count: "
                    f"{timestamp_report['invalid_count']}."
                ),
                "affected": f"{timestamp_report['valid_count']} valid / {timestamp_report['invalid_count']} invalid",
            }
        )
    ts_status = "completed" if timestamp_report["invalid_count"] == 0 else "warning"
    _record_step(
        steps,
        "standardize_timestamps",
        ts_status,
        t0,
        f"{timestamp_report['valid_count']:,} valid timestamps ({timestamp_report['validity_pct']}%).",
        on_step,
    )

    # 6. Coordinate validation
    t0 = time.perf_counter()
    coord_report = validate_coordinates(
        work_df, spec.lat_column, spec.lon_column, bounds=city.bounds
    )
    coord_status = (
        "completed"
        if (not coord_report["applicable"] or coord_report["validity_pct"] >= 99.0)
        else "warning"
    )
    _record_step(
        steps,
        "validate_coordinates",
        coord_status,
        t0,
        (
            f"{coord_report['unique_points']} unique valid coordinate point(s) ({coord_report['validity_pct']}%)."
            if coord_report["applicable"]
            else "No coordinate columns present; skipped."
        ),
        on_step,
    )

    # 7. Duplicate detection (before dedup)
    t0 = time.perf_counter()
    duplicate_report = detect_duplicates(work_df, spec.unique_key_columns)
    dup_status = "completed" if duplicate_report["key_duplicate_rows"] == 0 else "warning"
    _record_step(
        steps,
        "detect_duplicates",
        dup_status,
        t0,
        (
            f"Exact row duplicates: {duplicate_report['exact_duplicate_rows']}; "
            f"key duplicates: {duplicate_report['key_duplicate_rows']}."
        ),
        on_step,
    )

    # 8. Deterministic cleaning & documented transformations
    t0 = time.perf_counter()
    key_cols = [c for c in spec.unique_key_columns if c in work_df.columns]
    if duplicate_report["key_duplicate_rows"] > 0 and key_cols:
        before_n = len(work_df)
        work_df = work_df.drop_duplicates(subset=key_cols, keep="first").reset_index(drop=True)
        removed_n = before_n - len(work_df)
        transformations.append(
            {
                "name": "deduplicate_by_key",
                "detail": (
                    f"Removed {removed_n} duplicate row(s) matching business key {key_cols} "
                    "(kept first occurrence; raw file unchanged)."
                ),
                "affected": f"-{removed_n} rows",
            }
        )

    # Sort chronologically if timestamp present
    if spec.timestamp_column in work_df.columns:
        work_df = work_df.sort_values(
            by=spec.timestamp_column, ascending=True, na_position="last"
        ).reset_index(drop=True)
        transformations.append(
            {
                "name": "sort_chronological",
                "detail": f"Sorted records chronologically by '{spec.timestamp_column}' (UTC).",
                "affected": f"{len(work_df)} rows",
            }
        )

    # Attach provenance metadata columns
    work_df["city_id"] = city.city_id
    work_df["dataset_id"] = spec.dataset_id
    work_df["data_type"] = spec.data_type.value
    transformations.append(
        {
            "name": "attach_provenance_columns",
            "detail": (
                f"Added 'city_id={city.city_id}', 'dataset_id={spec.dataset_id}', "
                f"and 'data_type={spec.data_type.value}'."
            ),
            "affected": "3 metadata columns",
        }
    )

    # Outlier & physical bounds detection (FLAG ONLY — zero silent deletion)
    work_df, outlier_report = detect_outliers_and_bounds(work_df, spec.numeric_bounds)
    if outlier_report["flagged_rows"] > 0:
        transformations.append(
            {
                "name": "flag_outliers_and_bounds",
                "detail": (
                    f"Flagged {outlier_report['flagged_rows']} row(s) with IQR outliers or "
                    "physical-bound violations via boolean columns. Original values preserved."
                ),
                "affected": f"{outlier_report['flagged_rows']} flagged rows",
            }
        )
    processed_missing_report = detect_missing_values(work_df)
    _record_step(
        steps,
        "transform_and_flag",
        "completed",
        t0,
        (
            f"Clean dataset: {len(work_df):,} rows × {len(work_df.columns)} cols; "
            f"{outlier_report['flagged_rows']} row(s) flagged for review."
        ),
        on_step,
    )

    # 9. Documented Data Quality Score
    t0 = time.perf_counter()
    quality_score = compute_quality_score(
        schema_report=schema_report,
        missing_report=raw_missing_report,
        duplicate_report=duplicate_report,
        timestamp_report=timestamp_report,
        outlier_report=outlier_report,
        coord_report=coord_report,
    )
    _record_step(
        steps,
        "compute_quality_score",
        "completed",
        t0,
        f"Quality Score: {quality_score['overall_score']}/100 (Grade {quality_score['grade']} — {quality_score['label']}).",
        on_step,
    )

    # 10. Persist processed Parquet + DuckDB view + JSON quality report
    t0 = time.perf_counter()
    processed_dir = paths.data_processed / city.city_id
    processed_dir.mkdir(parents=True, exist_ok=True)
    parquet_path = processed_dir / f"{spec.dataset_id}.parquet"
    work_df.to_parquet(parquet_path, index=False)

    _update_duckdb_view(paths.warehouse_db, spec.dataset_id, parquet_path)

    # Build real coordinate summary for map preview
    coord_points: list[dict[str, Any]] = []
    if coord_report["applicable"] and spec.lat_column and spec.lon_column:
        lat_s = pd.to_numeric(work_df[spec.lat_column], errors="coerce")
        lon_s = pd.to_numeric(work_df[spec.lon_column], errors="coerce")
        tmp = pd.DataFrame(
            {
                "latitude": lat_s,
                "longitude": lon_s,
                "location_name": (
                    work_df[spec.location_name_column].astype(str)
                    if spec.location_name_column and spec.location_name_column in work_df.columns
                    else city.display_name
                ),
            }
        ).dropna(subset=["latitude", "longitude"])
        grouped = (
            tmp.groupby(["location_name", "latitude", "longitude"], as_index=False)
            .size()
            .rename(columns={"size": "record_count"})
        )
        coord_points = grouped.head(200).to_dict(orient="records")

    total_duration_ms = round((time.perf_counter() - run_started) * 1000.0, 1)
    report: dict[str, Any] = {
        "dataset": {
            "dataset_id": spec.dataset_id,
            "display_name": spec.display_name,
            "description": spec.description,
            "city_id": city.city_id,
            "city_display_name": city.display_name,
            "source_name": spec.source_name,
            "source_url": spec.source_url,
            "license": spec.license,
            "data_type": spec.data_type.value,
            "module": spec.module,
            "temporal_resolution": spec.temporal_resolution,
            "spatial_resolution": spec.spatial_resolution,
            "storage_crs": city.storage_crs,
            "metric_crs": city.metric_crs,
            "caveats": spec.caveats,
        },
        "run_metadata": {
            "run_at_utc": datetime.now(UTC).isoformat(),
            "total_duration_ms": total_duration_ms,
            "raw_file": str(raw_file.relative_to(paths.root)).replace("\\", "/"),
            "raw_file_bytes": raw_file.stat().st_size,
            "raw_sha256": manifest.get("sha256") if manifest else compute_sha256(raw_file),
            "processed_parquet": str(parquet_path.relative_to(paths.root)).replace("\\", "/"),
            "processed_parquet_bytes": parquet_path.stat().st_size,
            "duckdb_view": spec.dataset_id,
            "duckdb_path": str(paths.warehouse_db.relative_to(paths.root)).replace("\\", "/"),
            "manifest": manifest,
        },
        "comparison": {
            "before": {
                "row_count": raw_row_count,
                "column_count": raw_col_count,
                "missing_cells": raw_missing_report["total_missing_cells"],
                "missing_pct": raw_missing_report["overall_missing_pct"],
                "duplicate_rows": duplicate_report["key_duplicate_rows"],
                "timestamp_valid_pct": timestamp_report["validity_pct"],
                "format": raw_file.suffix.lstrip(".").upper(),
            },
            "after": {
                "row_count": int(len(work_df)),
                "column_count": int(len(work_df.columns)),
                "missing_cells": processed_missing_report["total_missing_cells"],
                "missing_pct": processed_missing_report["overall_missing_pct"],
                "duplicate_rows": 0 if key_cols else duplicate_report["key_duplicate_rows"],
                "flagged_rows": outlier_report["flagged_rows"],
                "format": "PARQUET",
            },
        },
        "schema_validation": schema_report,
        "missing_values": raw_missing_report,
        "duplicates": duplicate_report,
        "timestamps": timestamp_report,
        "coordinates": coord_report,
        "coordinate_points": coord_points,
        "outliers": outlier_report,
        "quality_score": quality_score,
        "transformations": transformations,
        "steps": steps,
    }

    _record_step(
        steps,
        "persist_outputs",
        "completed",
        t0,
        f"Saved Parquet ({parquet_path.stat().st_size:,} bytes), updated DuckDB view '{spec.dataset_id}', and saved quality report.",
        on_step,
    )
    report["steps"] = steps
    report["run_metadata"]["total_duration_ms"] = round(
        (time.perf_counter() - run_started) * 1000.0, 1
    )

    _save_report_artifacts(spec.dataset_id, report, raw_df, work_df, root=root)
    log_event(
        logger,
        logging.INFO,
        "pipeline_complete",
        dataset_id=dataset_id,
        quality_score=quality_score["overall_score"],
        rows_out=len(work_df),
        duration_ms=report["run_metadata"]["total_duration_ms"],
    )
    return report
