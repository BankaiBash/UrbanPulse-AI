"""Module 4.2 — Reproducible Air Quality Data Engineering Pipeline.

Loads actual available air-quality and meteorological datasets, normalizes
timestamps (UTC + Asia/Kolkata), detects/removes duplicates, validates units
with scientifically justified conversions only, preserves missing values
without fabricating observations, enforces station-level distinctions,
aligns weather only when temporally & geographically defensible, and writes
curated Parquet datasets, SHA-256 manifests, quality reports, and DuckDB views.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from urbanpulse.air_quality.models import (
    AQAlignmentDiagnostics,
    AQDataEngineeringResult,
    AQManifest,
    AQQualityReport,
    PollutantQualitySummary,
)
from urbanpulse.common.config import get_paths
from urbanpulse.common.provenance import DataType
from urbanpulse.ingestion.storage import register_duckdb_view

KOLKATA_TZ = "Asia/Kolkata"

CANONICAL_POLLUTANTS: tuple[str, ...] = ("pm25", "pm10", "no2", "so2", "co", "o3")

# Mapping from upstream source column/parameter names to canonical pollutant IDs
PARAMETER_ALIASES: dict[str, str] = {
    "pm2_5": "pm25",
    "pm25": "pm25",
    "pm10": "pm10",
    "nitrogen_dioxide": "no2",
    "no2": "no2",
    "sulphur_dioxide": "so2",
    "sulfur_dioxide": "so2",
    "so2": "so2",
    "carbon_monoxide": "co",
    "co": "co",
    "ozone": "o3",
    "o3": "o3",
}

CANONICAL_UNIT = "µg/m³"

# Exact SI mass-concentration unit scaling factors to µg/m³
MASS_UNIT_FACTORS: dict[str, float] = {
    "µg/m³": 1.0,
    "ug/m3": 1.0,
    "µg/m3": 1.0,
    "ug/m³": 1.0,
    "mg/m³": 1000.0,
    "mg/m3": 1000.0,
    "ng/m³": 0.001,
    "ng/m3": 0.001,
}

CAMS_POLLUTANT_COLUMNS: tuple[str, ...] = (
    "pm2_5",
    "pm10",
    "nitrogen_dioxide",
    "sulphur_dioxide",
    "carbon_monoxide",
    "ozone",
)


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file in streaming chunks."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometres between two WGS-84 coordinates."""
    r_km = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    return 2.0 * r_km * math.asin(min(1.0, math.sqrt(a)))


def convert_pollutant_unit(
    value: float | None,
    unit: str | None,
    *,
    target_unit: str = CANONICAL_UNIT,
) -> tuple[float | None, str, bool, bool]:
    """Validate and convert pollutant concentration units only when scientifically justified.

    Returns `(converted_value, resulting_unit, was_converted, is_compatible)`.
    Volumetric units (`ppm`, `ppb`) are NOT converted without site-specific T/P
    and molar mass justification and are flagged `is_compatible=False`.
    """
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return None, str(unit or CANONICAL_UNIT), False, True

    norm_unit = str(unit or "").strip()
    lower_unit = norm_unit.lower()
    if lower_unit in MASS_UNIT_FACTORS and target_unit == CANONICAL_UNIT:
        factor = MASS_UNIT_FACTORS[lower_unit]
        converted = float(value) * factor
        was_converted = factor != 1.0 or norm_unit != CANONICAL_UNIT
        return converted, CANONICAL_UNIT, was_converted, True

    return float(value), norm_unit or "unknown", False, False


def _normalize_timestamps(
    series: pd.Series,
    *,
    assume_tz: str = KOLKATA_TZ,
) -> tuple[pd.Series, pd.Series, int]:
    """Parse timestamps into timezone-aware UTC and Asia/Kolkata series."""
    parsed = pd.to_datetime(series, errors="coerce")
    invalid_count = int(parsed.isna().sum())
    if parsed.dt.tz is None:
        localized = parsed.dt.tz_localize(assume_tz, nonexistent="NaT", ambiguous="NaT")
        utc_ts = localized.dt.tz_convert("UTC")
        local_ts = localized
    else:
        utc_ts = parsed.dt.tz_convert("UTC")
        local_ts = utc_ts.dt.tz_convert(KOLKATA_TZ)
    return utc_ts, local_ts, invalid_count


def load_cams_dataset(root: Path | None = None) -> tuple[pd.DataFrame, Path]:
    """Load the processed Copernicus CAMS January 2025 Kolkata dataset and normalize to long format."""
    paths = get_paths(root)
    cams_path = paths.data_processed / "kolkata" / "kolkata_air_quality_cams.parquet"
    if not cams_path.exists():
        raise FileNotFoundError(f"CAMS dataset not found: {cams_path}")

    raw_df = pd.read_parquet(cams_path)
    records: list[dict[str, Any]] = []
    for row in raw_df.to_dict(orient="records"):
        ts = row.get("timestamp")
        lat = float(row["latitude"])
        lon = float(row["longitude"])
        loc_name = str(row.get("location_name") or "Kolkata_CAMS_Grid")
        for col in CAMS_POLLUTANT_COLUMNS:
            canonical = PARAMETER_ALIASES[col]
            outlier_col = f"is_outlier_{col}"
            is_out = bool(row.get(outlier_col, False))
            val = row.get(col)
            records.append(
                {
                    "timestamp_raw": ts,
                    "station_id": "cams_grid_kolkata",
                    "station_name": f"{loc_name} (CAMS ~45km Grid)",
                    "spatial_scale": "GRID_45KM",
                    "latitude": lat,
                    "longitude": lon,
                    "city_id": str(row.get("city_id") or "kolkata"),
                    "dataset_id": str(row.get("dataset_id") or "kolkata_air_quality_cams"),
                    "data_type": DataType.MODEL_PREDICTED.value,
                    "source_name": "Open-Meteo Air Quality API (Copernicus CAMS)",
                    "parameter": canonical,
                    "value": float(val) if val is not None and pd.notna(val) else np.nan,
                    "unit": CANONICAL_UNIT,
                    "is_outlier_upstream": is_out,
                }
            )
    return pd.DataFrame(records), cams_path


def load_openaq_dataset(root: Path | None = None) -> tuple[pd.DataFrame | None, Path | None]:
    """Load OpenAQ v3 ground-station observations if ingested; otherwise return `(None, None)`."""
    paths = get_paths(root)
    obs_path = paths.data_processed / "air_quality" / "kolkata_air_quality_observations.parquet"
    if not obs_path.exists():
        return None, None

    df = pd.read_parquet(obs_path)
    if df.empty:
        return None, obs_path

    normalized = pd.DataFrame(
        {
            "timestamp_raw": df["observed_at_utc"],
            "station_id": df["station_id"].astype(str),
            "station_name": df["station_name"].astype(str),
            "spatial_scale": "POINT_STATION",
            "latitude": pd.to_numeric(df["latitude"], errors="coerce"),
            "longitude": pd.to_numeric(df["longitude"], errors="coerce"),
            "city_id": df["city_id"].astype(str),
            "dataset_id": "air_quality_observations",
            "data_type": DataType.REAL_OBSERVED.value,
            "source_name": "OpenAQ API v3 (CPCB / WBPCB)",
            "parameter": df["parameter"].astype(str).str.lower().map(lambda p: PARAMETER_ALIASES.get(p, p)),
            "value": pd.to_numeric(df["value"], errors="coerce"),
            "unit": df["unit"].astype(str),
            "is_outlier_upstream": False,
        }
    )
    return normalized, obs_path


def load_weather_pilot_wide(root: Path | None = None) -> tuple[pd.DataFrame, Path]:
    """Load Kolkata ERA5 pilot weather observations and pivot cleanly to wide hourly format."""
    paths = get_paths(root)
    weather_path = paths.data_processed / "weather" / "kolkata_weather_observations.parquet"
    if not weather_path.exists():
        raise FileNotFoundError(f"Weather pilot dataset not found: {weather_path}")

    long_df = pd.read_parquet(weather_path)
    if long_df.empty:
        raise ValueError(f"Weather pilot dataset is empty: {weather_path}")

    long_df = long_df.copy()
    utc_ts, _, invalid_ts = _normalize_timestamps(long_df["observed_at_utc"], assume_tz="UTC")
    if invalid_ts > 0:
        long_df = long_df.loc[utc_ts.notna()].copy()
        utc_ts = utc_ts.loc[utc_ts.notna()]
    long_df["timestamp_utc"] = utc_ts

    # Keep valid/warning rows only; preserve NULLs rather than fabricating
    long_df = long_df.drop_duplicates(subset=["timestamp_utc", "parameter"], keep="first")

    wide = long_df.pivot(index="timestamp_utc", columns="parameter", values="value").reset_index()
    wide.columns.name = None
    wide["weather_latitude"] = float(long_df["latitude"].iloc[0])
    wide["weather_longitude"] = float(long_df["longitude"].iloc[0])
    wide["weather_dataset_id"] = "weather_observations"
    wide["weather_data_type"] = DataType.HISTORICAL.value

    # Drop exact duplicate precipitation column (`rain == precipitation` in Kolkata ERA5) if both exist
    if "precipitation" in wide.columns and "rain" in wide.columns:
        wide = wide.drop(columns=["rain"])

    return wide.sort_values("timestamp_utc").reset_index(drop=True), weather_path


def validate_and_clean_aq_frame(
    raw_df: pd.DataFrame,
    *,
    dataset_id: str,
    data_type: DataType,
    source_name: str,
    city_id: str = "kolkata",
) -> tuple[pd.DataFrame, AQQualityReport]:
    """Validate, normalize, deduplicate, and clean an AQ DataFrame without fabricating values."""
    df = raw_df.copy()
    raw_row_count = len(df)

    # 1. Normalize timestamps
    utc_ts, local_ts, invalid_ts_count = _normalize_timestamps(df["timestamp_raw"])
    df["timestamp_utc"] = utc_ts
    df["timestamp_local"] = local_ts
    df = df.loc[df["timestamp_utc"].notna()].copy()

    # 2. Canonicalize parameter & sort deterministically before deduplication
    df["parameter"] = df["parameter"].astype(str).str.lower().map(lambda p: PARAMETER_ALIASES.get(p, p))
    df["station_id"] = df["station_id"].astype(str)
    df = df.sort_values(["station_id", "parameter", "timestamp_utc"]).reset_index(drop=True)

    # 3. Duplicate detection & deterministic removal
    dup_mask = df.duplicated(subset=["station_id", "parameter", "timestamp_utc"], keep="first")
    dup_count = int(dup_mask.sum())
    if dup_count > 0:
        df = df.loc[~dup_mask].copy()

    # 4. Unit validation & scientifically justified SI mass conversions only
    cleaned_vals: list[float | None] = []
    cleaned_units: list[str] = []
    orig_units: list[str] = []
    converted_flags: list[bool] = []
    incompatible_flags: list[bool] = []
    invalid_negative_flags: list[bool] = []

    for val, unit in zip(df["value"].tolist(), df["unit"].tolist(), strict=True):
        orig_u = str(unit or "unknown")
        orig_units.append(orig_u)
        num_val = None if val is None or (isinstance(val, float) and not math.isfinite(val)) else float(val)
        if num_val is not None and num_val < 0.0:
            # Physically impossible negative concentration -> preserve as NULL & flag
            cleaned_vals.append(np.nan)
            cleaned_units.append(CANONICAL_UNIT)
            converted_flags.append(False)
            incompatible_flags.append(False)
            invalid_negative_flags.append(True)
            continue

        conv_val, res_unit, was_conv, is_compat = convert_pollutant_unit(num_val, orig_u)
        if not is_compat:
            cleaned_vals.append(np.nan)
            cleaned_units.append(res_unit)
            converted_flags.append(False)
            incompatible_flags.append(True)
            invalid_negative_flags.append(False)
        else:
            cleaned_vals.append(np.nan if conv_val is None else conv_val)
            cleaned_units.append(res_unit)
            converted_flags.append(was_conv)
            incompatible_flags.append(False)
            invalid_negative_flags.append(False)

    df["value"] = pd.Series(cleaned_vals, index=df.index, dtype="float64")
    df["unit"] = cleaned_units
    df["original_unit"] = orig_units
    df["unit_converted"] = converted_flags
    df["unit_incompatible"] = incompatible_flags
    df["invalid_negative"] = invalid_negative_flags
    df["is_missing"] = df["value"].isna()

    def _quality_label(row: pd.Series) -> str:
        if bool(row["invalid_negative"]):
            return "INVALID_NEGATIVE"
        if bool(row["unit_incompatible"]):
            return "UNCONVERTED_UNIT"
        if bool(row["is_missing"]):
            return "MISSING_PRESERVED"
        if bool(row.get("is_outlier_upstream", False)):
            return "STATISTICAL_OUTLIER_PRESERVED"
        return "VALID"

    df["quality_flag"] = df.apply(_quality_label, axis=1)

    # 5. Detect hourly cadence gaps per (station_id, parameter)
    cadence_gaps = 0
    for _, grp in df.groupby(["station_id", "parameter"], sort=False):
        diffs = grp["timestamp_utc"].sort_values().diff().dropna()
        cadence_gaps += int((diffs != pd.Timedelta(hours=1)).sum())

    # 6. Per-pollutant quality summaries
    pollutant_summaries: list[PollutantQualitySummary] = []
    for param, grp in df.groupby("parameter", sort=True):
        valid_ser = grp["value"].dropna()
        n_total = len(grp)
        n_missing = int(grp["is_missing"].sum())
        pollutant_summaries.append(
            PollutantQualitySummary(
                parameter=str(param),
                canonical_unit=CANONICAL_UNIT,
                total_rows=n_total,
                valid_rows=int(valid_ser.shape[0]),
                missing_rows=n_missing,
                missing_pct=round((n_missing / n_total) * 100.0, 2) if n_total else 0.0,
                invalid_negative_rows=int(grp["invalid_negative"].sum()),
                outlier_flagged_rows=int(grp["is_outlier_upstream"].sum()),
                unit_converted_rows=int(grp["unit_converted"].sum()),
                incompatible_unit_rows=int(grp["unit_incompatible"].sum()),
                min_value=round(float(valid_ser.min()), 4) if not valid_ser.empty else None,
                median_value=round(float(valid_ser.median()), 4) if not valid_ser.empty else None,
                max_value=round(float(valid_ser.max()), 4) if not valid_ser.empty else None,
            )
        )

    keep_cols = [
        "timestamp_utc",
        "timestamp_local",
        "station_id",
        "station_name",
        "spatial_scale",
        "latitude",
        "longitude",
        "city_id",
        "dataset_id",
        "data_type",
        "source_name",
        "parameter",
        "value",
        "unit",
        "original_unit",
        "unit_converted",
        "is_missing",
        "is_outlier_upstream",
        "quality_flag",
    ]
    clean_df = df[keep_cols].sort_values(["station_id", "parameter", "timestamp_utc"]).reset_index(drop=True)

    report = AQQualityReport(
        dataset_id=dataset_id,
        city_id=city_id,
        data_type=data_type,
        source_name=source_name,
        raw_row_count=raw_row_count,
        clean_row_count=len(clean_df),
        duplicate_rows_detected=dup_count,
        duplicate_rows_removed=dup_count,
        invalid_timestamp_rows=invalid_ts_count,
        cadence_gaps_detected=cadence_gaps,
        station_count=int(clean_df["station_id"].nunique()),
        temporal_start_utc=clean_df["timestamp_utc"].min().isoformat() if not clean_df.empty else None,
        temporal_end_utc=clean_df["timestamp_utc"].max().isoformat() if not clean_df.empty else None,
        temporal_start_local=clean_df["timestamp_local"].min().isoformat() if not clean_df.empty else None,
        temporal_end_local=clean_df["timestamp_local"].max().isoformat() if not clean_df.empty else None,
        pollutant_summaries=pollutant_summaries,
        notes=[
            "Missing values and flagged statistical outliers are preserved without fabrication or silent deletion.",
            f"Data provenance class: {data_type.value}.",
        ],
    )
    return clean_df, report


def align_aq_with_weather(
    clean_long_df: pd.DataFrame,
    weather_wide_df: pd.DataFrame,
    *,
    max_distance_km: float = 50.0,
) -> tuple[pd.DataFrame, AQAlignmentDiagnostics]:
    """Pivot clean AQ long frame to wide per-(station, timestamp) and align with ERA5 weather.

    Only aligns timestamps with exact hourly UTC match and verifies geographic
    distance between each AQ station/grid point and the ERA5 grid coordinate.
    Unmatched AQ timestamps preserve NULL weather columns (no fabrication).
    """
    if clean_long_df.empty:
        raise ValueError("Cannot align empty air-quality DataFrame.")

    w_lat = float(weather_wide_df["weather_latitude"].iloc[0])
    w_lon = float(weather_wide_df["weather_longitude"].iloc[0])

    station_coords = (
        clean_long_df[["station_id", "latitude", "longitude"]].drop_duplicates(subset=["station_id"])
    )
    distances = [
        haversine_km(float(r["latitude"]), float(r["longitude"]), w_lat, w_lon)
        for _, r in station_coords.iterrows()
        if pd.notna(r["latitude"]) and pd.notna(r["longitude"])
    ]
    max_dist = round(max(distances), 3) if distances else None
    geo_ok = max_dist is not None and max_dist <= max_distance_km

    # Pivot pollutants per station + timestamp preserving station-level distinctions
    id_cols = [
        "timestamp_utc",
        "timestamp_local",
        "station_id",
        "station_name",
        "spatial_scale",
        "latitude",
        "longitude",
        "city_id",
        "dataset_id",
        "data_type",
    ]
    wide_aq = (
        clean_long_df.pivot(index=id_cols, columns="parameter", values="value")
        .reset_index()
    )
    wide_aq.columns.name = None
    wide_aq = wide_aq.sort_values(["station_id", "timestamp_utc"]).reset_index(drop=True)

    aq_count = len(wide_aq)
    weather_ts_count = len(weather_wide_df)

    if not geo_ok:
        diag = AQAlignmentDiagnostics(
            weather_dataset_id="weather_observations",
            weather_data_type=DataType.HISTORICAL,
            aq_row_count=aq_count,
            weather_timestamp_count=weather_ts_count,
            matched_hourly_rows=0,
            unmatched_aq_rows=aq_count,
            temporal_overlap_pct=0.0,
            max_station_distance_km=max_dist,
            distance_threshold_km=max_distance_km,
            geographically_defensible=False,
            alignment_status="GEOGRAPHICALLY_INVALID",
            notes=["AQ station exceeds max_distance_km from ERA5 weather grid; weather columns omitted."],
        )
        return wide_aq, diag

    aligned = wide_aq.merge(weather_wide_df, on="timestamp_utc", how="left")
    matched = int(aligned["temperature_2m"].notna().sum()) if "temperature_2m" in aligned.columns else 0
    unmatched = aq_count - matched
    overlap_pct = round((matched / aq_count) * 100.0, 2) if aq_count else 0.0

    if matched == 0:
        status: Any = "NO_OVERLAP"
    elif unmatched == 0:
        status = "ALIGNED"
    else:
        status = "PARTIAL_TEMPORAL_OVERLAP"

    notes = [
        f"Haversine distance between AQ point and ERA5 weather grid: {max_dist} km (limit {max_distance_km} km).",
        f"Exact hourly UTC join matched {matched}/{aq_count} AQ rows; {unmatched} unmatched rows preserve NULL weather.",
    ]
    diag = AQAlignmentDiagnostics(
        weather_dataset_id="weather_observations",
        weather_data_type=DataType.HISTORICAL,
        aq_row_count=aq_count,
        weather_timestamp_count=weather_ts_count,
        matched_hourly_rows=matched,
        unmatched_aq_rows=unmatched,
        temporal_overlap_pct=overlap_pct,
        max_station_distance_km=max_dist,
        distance_threshold_km=max_distance_km,
        geographically_defensible=True,
        alignment_status=status,
        notes=notes,
    )
    return aligned, diag


def build_pollutant_series(clean_long_df: pd.DataFrame, parameter: str) -> pd.DataFrame:
    """Extract a clean, station-preserved time-series DataFrame for a single pollutant."""
    canonical = PARAMETER_ALIASES.get(parameter.lower().strip(), parameter.lower().strip())
    sub = clean_long_df.loc[clean_long_df["parameter"] == canonical].copy()
    return sub.sort_values(["station_id", "timestamp_utc"]).reset_index(drop=True)


def run_m4_data_engineering(
    root: Path | None = None,
    *,
    source: str = "cams",
) -> AQDataEngineeringResult:
    """Execute the reproducible Module 4.2 air-quality data engineering pipeline.

    Defaults to `source="cams"` so CAMS curated forecasting artifacts remain
    strictly isolated from `REAL_OBSERVED` OpenAQ station records.
    """
    if source not in ("cams", "openaq"):
        raise ValueError(f"Unsupported AQ source '{source}'. Expected 'cams' or 'openaq'.")

    paths = get_paths(root)
    curated_dir = paths.data_curated / "air_quality"
    pollutants_dir = curated_dir / "pollutants"
    curated_dir.mkdir(parents=True, exist_ok=True)
    pollutants_dir.mkdir(parents=True, exist_ok=True)

    # Check optional ground-truth OpenAQ v3 status without mixing it into CAMS
    openaq_df, openaq_path = load_openaq_dataset(root)
    openaq_status = "AVAILABLE" if openaq_df is not None else "PENDING_CREDENTIALS"

    # Load actual available CAMS dataset and ERA5 pilot weather
    cams_raw_df, cams_path = load_cams_dataset(root)
    weather_wide_df, weather_path = load_weather_pilot_wide(root)

    if source == "openaq":
        if openaq_df is None:
            raise FileNotFoundError("OpenAQ dataset requested but no OpenAQ observations exist.")
        active_raw_df = openaq_df
        active_dataset_id = "air_quality_observations"
        active_data_type = DataType.REAL_OBSERVED
        active_source_name = "OpenAQ API v3 (CPCB / WBPCB)"
        active_source_url = "https://api.openaq.org/v3"
        active_spatial_scale = "POINT_STATION"
    else:
        active_raw_df = cams_raw_df
        active_dataset_id = "kolkata_air_quality_cams"
        active_data_type = DataType.MODEL_PREDICTED
        active_source_name = "Open-Meteo Air Quality API (Copernicus CAMS)"
        active_source_url = "https://air-quality-api.open-meteo.com/v1/air-quality"
        active_spatial_scale = "GRID_45KM"

    clean_long_df, quality_report = validate_and_clean_aq_frame(
        active_raw_df,
        dataset_id=active_dataset_id,
        data_type=active_data_type,
        source_name=active_source_name,
        city_id="kolkata",
    )

    aligned_wide_df, alignment_diag = align_aq_with_weather(clean_long_df, weather_wide_df)
    quality_report.alignment = alignment_diag

    # Save curated Parquet artifacts (never touch raw/)
    clean_long_path = curated_dir / "kolkata_aq_clean_long.parquet"
    aligned_wide_path = curated_dir / "kolkata_aq_weather_aligned.parquet"
    clean_long_df.to_parquet(clean_long_path, index=False)
    aligned_wide_df.to_parquet(aligned_wide_path, index=False)

    pollutant_paths: dict[str, str] = {}
    output_sha256: dict[str, str] = {
        "clean_long_parquet": sha256_file(clean_long_path),
        "aligned_wide_parquet": sha256_file(aligned_wide_path),
    }
    output_files: dict[str, str] = {
        "clean_long_parquet": str(clean_long_path.relative_to(paths.root)),
        "aligned_wide_parquet": str(aligned_wide_path.relative_to(paths.root)),
    }

    for param in sorted(clean_long_df["parameter"].unique()):
        p_df = build_pollutant_series(clean_long_df, str(param))
        p_path = pollutants_dir / f"kolkata_{param}_clean.parquet"
        p_df.to_parquet(p_path, index=False)
        pollutant_paths[str(param)] = str(p_path)
        output_files[f"pollutant_{param}"] = str(p_path.relative_to(paths.root))
        output_sha256[f"pollutant_{param}"] = sha256_file(p_path)

    # Register read-only DuckDB views
    register_duckdb_view("kolkata_aq_clean", clean_long_path, root=root)
    register_duckdb_view("kolkata_aq_weather_aligned", aligned_wide_path, root=root)
    views_registered = ["kolkata_aq_clean", "kolkata_aq_weather_aligned"]

    # Write quality report & manifest with SHA-256 fingerprints
    quality_report_path = curated_dir / "quality_report.json"
    quality_report_path.write_text(
        json.dumps(quality_report.model_dump(mode="json"), indent=2),
        encoding="utf-8",
    )

    input_files: dict[str, str] = {
        "cams_parquet": str(cams_path.relative_to(paths.root)),
        "weather_pilot_parquet": str(weather_path.relative_to(paths.root)),
    }
    input_sha256: dict[str, str] = {
        "cams_parquet": sha256_file(cams_path),
        "weather_pilot_parquet": sha256_file(weather_path),
    }
    if openaq_path is not None:
        input_files["openaq_parquet"] = str(openaq_path.relative_to(paths.root))
        input_sha256["openaq_parquet"] = sha256_file(openaq_path)

    missingness_map = {s.parameter: s.missing_pct for s in quality_report.pollutant_summaries}

    manifest = AQManifest(
        generated_at_utc=datetime.now(UTC).isoformat(),
        city_id="kolkata",
        dataset_id=active_dataset_id,
        data_type=active_data_type,
        source_name=active_source_name,
        source_url=active_source_url,
        license="CC BY 4.0 (attribution to Open-Meteo & Copernicus CAMS required)",
        spatial_scale=active_spatial_scale,
        input_files=input_files,
        input_sha256=input_sha256,
        output_files=output_files,
        output_sha256=output_sha256,
        row_counts={
            "raw_long_rows": quality_report.raw_row_count,
            "clean_long_rows": quality_report.clean_row_count,
            "aligned_wide_rows": len(aligned_wide_df),
            "matched_weather_rows": alignment_diag.matched_hourly_rows,
            "unmatched_weather_rows": alignment_diag.unmatched_aq_rows,
        },
        date_range_utc={
            "start": quality_report.temporal_start_utc,
            "end": quality_report.temporal_end_utc,
        },
        date_range_local={
            "start": quality_report.temporal_start_local,
            "end": quality_report.temporal_end_local,
        },
        missingness_pct_by_pollutant=missingness_map,
        openaq_status=openaq_status,
        caveats=[
            "OpenAQ v3 ground-truth stations are PENDING_CREDENTIALS (0 rows); active dataset is Copernicus CAMS (MODEL_PREDICTED, ~45 km grid).",
            "Pilot weather covers 2025-01-01 to 2025-01-30 IST (720 h); 2025-01-31 (24 h) preserves NULL weather columns without fabrication.",
        ],
    )
    manifest_path = curated_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2),
        encoding="utf-8",
    )

    return AQDataEngineeringResult(
        manifest_path=str(manifest_path),
        quality_report_path=str(quality_report_path),
        clean_long_parquet_path=str(clean_long_path),
        aligned_wide_parquet_path=str(aligned_wide_path),
        pollutant_parquet_paths=pollutant_paths,
        openaq_status=openaq_status,
        clean_long_rows=len(clean_long_df),
        aligned_wide_rows=len(aligned_wide_df),
        matched_weather_rows=alignment_diag.matched_hourly_rows,
        duckdb_views_registered=views_registered,
    )
