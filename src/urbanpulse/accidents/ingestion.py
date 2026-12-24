"""Module 6.2 — Accident Record Ingestion, Standardization, Validation & Deduplication.

Enforces strict provenance and never fabricates accident records when none exist.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from urbanpulse.geospatial.storage import sha256_file

KOLKATA_BOUNDS: dict[str, float] = {
    "min_lon": 88.20,
    "min_lat": 22.40,
    "max_lon": 88.50,
    "max_lat": 22.72,
}

VALID_SEVERITIES: frozenset[str] = frozenset(
    {"FATAL", "GREVOUS_INJURY", "GRIEVOUS_INJURY", "MINOR_INJURY", "NON_INJURY", "UNKNOWN"}
)

ACCIDENT_SCHEMA_COLUMNS: tuple[str, ...] = (
    "accident_id",
    "city_id",
    "source",
    "provenance",
    "license",
    "timestamp_raw",
    "timestamp_utc",
    "timestamp_local",
    "is_missing_timestamp",
    "is_invalid_timestamp",
    "latitude",
    "longitude",
    "crs",
    "is_missing_coord",
    "is_out_of_bounds",
    "is_valid_spatial",
    "severity",
    "fatalities",
    "injuries",
    "ward_id",
    "h3_res7",
    "h3_res8",
    "retrieved_at_utc",
)


def empty_accident_dataframe() -> pd.DataFrame:
    """Return an empty typed DataFrame matching the canonical M6 accident schema."""
    dtypes: dict[str, str] = {
        "accident_id": "object",
        "city_id": "object",
        "source": "object",
        "provenance": "object",
        "license": "object",
        "timestamp_raw": "object",
        "timestamp_utc": "datetime64[ns, UTC]",
        "timestamp_local": "datetime64[ns, Asia/Kolkata]",
        "is_missing_timestamp": "bool",
        "is_invalid_timestamp": "bool",
        "latitude": "float64",
        "longitude": "float64",
        "crs": "object",
        "is_missing_coord": "bool",
        "is_out_of_bounds": "bool",
        "is_valid_spatial": "bool",
        "severity": "object",
        "fatalities": "float64",
        "injuries": "float64",
        "ward_id": "object",
        "h3_res7": "object",
        "h3_res8": "object",
        "retrieved_at_utc": "object",
    }
    return pd.DataFrame({col: pd.Series(dtype=dt) for col, dt in dtypes.items()})


def standardize_accident_timestamps(
    df: pd.DataFrame,
    *,
    timestamp_col: str = "timestamp",
    default_tz: str = "Asia/Kolkata",
) -> pd.DataFrame:
    """Parse and standardize accident timestamps to UTC and Asia/Kolkata.

    Missing or unparseable timestamps are flagged explicitly rather than silently
    dropped or replaced with synthetic times.
    """
    out = df.copy()
    if timestamp_col not in out.columns:
        out["timestamp_raw"] = None
        out["timestamp_utc"] = pd.Series(pd.NaT, index=out.index, dtype="datetime64[ns, UTC]")
        out["timestamp_local"] = pd.Series(
            pd.NaT, index=out.index, dtype="datetime64[ns, Asia/Kolkata]"
        )
        out["is_missing_timestamp"] = True
        out["is_invalid_timestamp"] = False
        return out

    raw = out[timestamp_col]
    out["timestamp_raw"] = raw.where(raw.notna(), None).astype("object")
    is_missing = raw.isna() | (raw.astype(str).str.strip() == "")

    parsed_utc = pd.Series(pd.NaT, index=out.index, dtype="datetime64[ns, UTC]")
    for idx, val in raw[~is_missing].items():
        try:
            ts = pd.Timestamp(val)
            if ts.tzinfo is None:
                ts = ts.tz_localize(default_tz)
            parsed_utc.loc[idx] = ts.tz_convert("UTC")
        except Exception:
            parsed_utc.loc[idx] = pd.NaT

    is_invalid = (~is_missing) & parsed_utc.isna()
    out["timestamp_utc"] = parsed_utc
    out["timestamp_local"] = parsed_utc.dt.tz_convert("Asia/Kolkata")
    out["is_missing_timestamp"] = is_missing.astype(bool)
    out["is_invalid_timestamp"] = is_invalid.astype(bool)
    return out


def validate_accident_coordinates(
    df: pd.DataFrame,
    *,
    lat_col: str = "latitude",
    lon_col: str = "longitude",
    bounds: dict[str, float] | None = None,
) -> pd.DataFrame:
    """Validate WGS84 (EPSG:4326) coordinates and flag missing or out-of-bounds rows."""
    out = df.copy()
    bbox = bounds or KOLKATA_BOUNDS

    lat = (
        pd.to_numeric(out[lat_col], errors="coerce")
        if lat_col in out.columns
        else pd.Series(np.nan, index=out.index, dtype="float64")
    )
    lon = (
        pd.to_numeric(out[lon_col], errors="coerce")
        if lon_col in out.columns
        else pd.Series(np.nan, index=out.index, dtype="float64")
    )

    is_missing = lat.isna() | lon.isna()
    is_zero_sentinel = (~is_missing) & (lat == 0.0) & (lon == 0.0)
    non_sentinel = (~is_missing) & (~is_zero_sentinel)
    is_out_of_global = non_sentinel & ((lat < -90.0) | (lat > 90.0) | (lon < -180.0) | (lon > 180.0))
    is_out_of_city = non_sentinel & (
        (lat < bbox["min_lat"])
        | (lat > bbox["max_lat"])
        | (lon < bbox["min_lon"])
        | (lon > bbox["max_lon"])
    )

    out["latitude"] = lat.astype("float64")
    out["longitude"] = lon.astype("float64")
    out["crs"] = "EPSG:4326"
    out["is_missing_coord"] = (is_missing | is_zero_sentinel).astype(bool)
    out["is_out_of_bounds"] = (is_out_of_global | is_out_of_city).astype(bool)
    out["is_valid_spatial"] = (~out["is_missing_coord"]) & (~out["is_out_of_bounds"])
    return out


def deduplicate_accident_records(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Remove duplicate accident records using documented deterministic rules.

    Rule 1: Deduplicate by non-null `accident_id` (keeping first occurrence).
    Rule 2: For records with valid timestamp and coordinates, deduplicate by
    `(timestamp_utc, round(latitude, 5), round(longitude, 5), severity)`.
    """
    if df.empty:
        return df.copy(), 0

    before = len(df)
    work = df.copy()

    if "accident_id" in work.columns:
        has_id = work["accident_id"].notna() & (work["accident_id"].astype(str).str.strip() != "")
        with_id = work[has_id].drop_duplicates(subset=["accident_id"], keep="first")
        without_id = work[~has_id]
        work = pd.concat([with_id, without_id], axis=0).sort_index()

    valid_mask = (~work["is_missing_timestamp"]) & (~work["is_invalid_timestamp"]) & work["is_valid_spatial"]
    valid_rows = work[valid_mask].copy()
    if not valid_rows.empty:
        valid_rows["_lat_r5"] = valid_rows["latitude"].round(5)
        valid_rows["_lon_r5"] = valid_rows["longitude"].round(5)
        sev_col = "severity" if "severity" in valid_rows.columns else None
        subset = ["timestamp_utc", "_lat_r5", "_lon_r5"] + ([sev_col] if sev_col else [])
        valid_rows = valid_rows.drop_duplicates(subset=subset, keep="first").drop(
            columns=["_lat_r5", "_lon_r5"]
        )
        other_rows = work[~valid_mask]
        work = pd.concat([valid_rows, other_rows], axis=0).sort_index()

    removed = before - len(work)
    return work.reset_index(drop=True), int(removed)


def ingest_accident_records(
    source_path: Path | None,
    *,
    city_id: str = "kolkata",
    source_name: str = "UNAVAILABLE",
    license_name: str = "UNAVAILABLE",
    provenance: str = "REAL_OBSERVED",
    bounds: dict[str, float] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load, standardize, validate, and deduplicate genuine accident records.

    When `source_path` is None, returns an empty typed DataFrame and an explicit
    UNAVAILABLE quality report without fabricating any records.
    """
    retrieved_at = datetime.now(UTC).isoformat()
    if source_path is None:
        return empty_accident_dataframe(), {
            "availability_status": "UNAVAILABLE",
            "city_id": city_id,
            "source": source_name,
            "provenance": provenance,
            "raw_record_count": 0,
            "deduplicated_record_count": 0,
            "duplicates_removed": 0,
            "valid_spatial_count": 0,
            "valid_temporal_count": 0,
            "missing_coord_count": 0,
            "out_of_bounds_count": 0,
            "missing_timestamp_count": 0,
            "invalid_timestamp_count": 0,
            "source_sha256": None,
            "retrieved_at_utc": retrieved_at,
            "note": "No geocoded historical accident dataset is available for Kolkata.",
        }

    if not source_path.exists():
        raise FileNotFoundError(f"Accident source file not found: {source_path}")

    raw_df = (
        pd.read_parquet(source_path)
        if source_path.suffix.lower() == ".parquet"
        else pd.read_csv(source_path)
    )
    raw_count = int(len(raw_df))
    df = standardize_accident_timestamps(raw_df)
    df = validate_accident_coordinates(df, bounds=bounds or KOLKATA_BOUNDS)

    if "accident_id" not in df.columns:
        df["accident_id"] = [f"acc_{i}" for i in range(len(df))]
    if "severity" not in df.columns:
        df["severity"] = "UNKNOWN"
    else:
        df["severity"] = df["severity"].fillna("UNKNOWN").astype(str).str.upper()
    for num_col in ("fatalities", "injuries"):
        if num_col not in df.columns:
            df[num_col] = np.nan
        else:
            df[num_col] = pd.to_numeric(df[num_col], errors="coerce")

    df["city_id"] = city_id
    df["source"] = source_name
    df["provenance"] = provenance
    df["license"] = license_name
    df["ward_id"] = None
    df["h3_res7"] = None
    df["h3_res8"] = None
    df["retrieved_at_utc"] = retrieved_at

    dedup_df, duplicates_removed = deduplicate_accident_records(df)
    for col in ACCIDENT_SCHEMA_COLUMNS:
        if col not in dedup_df.columns:
            dedup_df[col] = None
    dedup_df = dedup_df[list(ACCIDENT_SCHEMA_COLUMNS)]

    valid_temporal = int((~dedup_df["is_missing_timestamp"] & ~dedup_df["is_invalid_timestamp"]).sum())
    report = {
        "availability_status": "AVAILABLE" if len(dedup_df) > 0 else "EMPTY",
        "city_id": city_id,
        "source": source_name,
        "provenance": provenance,
        "raw_record_count": raw_count,
        "deduplicated_record_count": int(len(dedup_df)),
        "duplicates_removed": duplicates_removed,
        "valid_spatial_count": int(dedup_df["is_valid_spatial"].sum()),
        "valid_temporal_count": valid_temporal,
        "missing_coord_count": int(dedup_df["is_missing_coord"].sum()),
        "out_of_bounds_count": int(dedup_df["is_out_of_bounds"].sum()),
        "missing_timestamp_count": int(dedup_df["is_missing_timestamp"].sum()),
        "invalid_timestamp_count": int(dedup_df["is_invalid_timestamp"].sum()),
        "source_sha256": sha256_file(source_path),
        "retrieved_at_utc": retrieved_at,
    }
    return dedup_df, report
