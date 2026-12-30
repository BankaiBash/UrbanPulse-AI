"""Module 7.2 — Validation, Timezone Normalization, Deduplication & Weather Alignment."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from urbanpulse.transit.models import (
    NYC_BOUNDS,
    NYC_MTA_DATASET_ID,
    NYC_TIMEZONE,
)


def validate_and_normalize_nyc_ridership(
    raw_df: pd.DataFrame,
    *,
    bounds: dict[str, float] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Validate NYC MTA hourly ridership records without fabricating missing values."""
    bbox = bounds or NYC_BOUNDS
    if raw_df.empty:
        return pd.DataFrame(), {
            "raw_rows": 0,
            "accepted_rows": 0,
            "rejected_invalid_timestamps": 0,
            "rejected_negative_ridership": 0,
            "rejected_invalid_coords": 0,
            "missing_ridership_rows": 0,
            "duplicates_removed": 0,
        }

    work = raw_df.copy()
    raw_count = int(len(work))

    # Parse local NYC wall-clock timestamp and convert to UTC
    parsed_naive = pd.to_datetime(work["transit_timestamp"], errors="coerce")
    invalid_ts_mask = parsed_naive.isna()
    valid_ts = parsed_naive.loc[~invalid_ts_mask].dt.tz_localize(
        NYC_TIMEZONE, ambiguous=False, nonexistent="shift_forward"
    )
    work["timestamp_local"] = pd.Series(pd.NaT, index=work.index, dtype=f"datetime64[ns, {NYC_TIMEZONE}]")
    work.loc[~invalid_ts_mask, "timestamp_local"] = valid_ts
    work["timestamp_utc"] = work["timestamp_local"].dt.tz_convert("UTC")

    work["ridership"] = pd.to_numeric(work["ridership"], errors="coerce")
    work["transfers"] = (
        pd.to_numeric(work["transfers"], errors="coerce")
        if "transfers" in work.columns
        else pd.Series(np.nan, index=work.index, dtype="float64")
    )
    work["latitude"] = pd.to_numeric(work["latitude"], errors="coerce")
    work["longitude"] = pd.to_numeric(work["longitude"], errors="coerce")

    neg_ridership_mask = work["ridership"].notna() & (work["ridership"] < 0.0)
    neg_transfers_mask = work["transfers"].notna() & (work["transfers"] < 0.0)
    invalid_coord_mask = (
        work["latitude"].isna()
        | work["longitude"].isna()
        | (work["latitude"] < bbox["min_lat"])
        | (work["latitude"] > bbox["max_lat"])
        | (work["longitude"] < bbox["min_lon"])
        | (work["longitude"] > bbox["max_lon"])
    )

    reject_mask = invalid_ts_mask | neg_ridership_mask | neg_transfers_mask | invalid_coord_mask
    clean = work.loc[~reject_mask].copy()

    before_dedup = int(len(clean))
    clean["station_complex_id"] = clean["station_complex_id"].astype(str).str.strip()
    clean = clean.sort_values(["timestamp_utc", "station_complex_id"]).drop_duplicates(
        subset=["station_complex_id", "timestamp_utc"], keep="first"
    )
    dups_removed = before_dedup - int(len(clean))

    clean["city"] = "new_york_city"
    clean["source"] = f"nyc_mta_{NYC_MTA_DATASET_ID}"
    clean["source_type"] = "REAL_OBSERVED"
    clean["unit"] = "passengers/hour"
    clean["crs"] = "EPSG:4326"
    clean["is_missing_ridership"] = clean["ridership"].isna()

    cols = [
        "timestamp_utc",
        "timestamp_local",
        "station_complex_id",
        "station_complex",
        "borough",
        "latitude",
        "longitude",
        "ridership",
        "transfers",
        "is_missing_ridership",
        "unit",
        "city",
        "source",
        "source_type",
        "crs",
    ]
    clean = clean[cols].reset_index(drop=True)

    quality = {
        "raw_rows": raw_count,
        "accepted_rows": int(len(clean)),
        "rejected_invalid_timestamps": int(invalid_ts_mask.sum()),
        "rejected_negative_ridership": int((neg_ridership_mask | neg_transfers_mask).sum()),
        "rejected_invalid_coords": int(invalid_coord_mask.sum()),
        "missing_ridership_rows": int(clean["is_missing_ridership"].sum()),
        "duplicates_removed": dups_removed,
        "station_count": int(clean["station_complex_id"].nunique()),
        "borough_count": int(clean["borough"].nunique()),
        "min_utc": clean["timestamp_utc"].min().isoformat() if not clean.empty else None,
        "max_utc": clean["timestamp_utc"].max().isoformat() if not clean.empty else None,
    }
    return clean, quality


def validate_and_normalize_nyc_weather(payload: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Normalize Open-Meteo ERA5 hourly NYC weather payload into typed UTC + local frame."""
    hourly = payload.get("hourly") or {}
    if not hourly or "time" not in hourly:
        return pd.DataFrame(), {"row_count": 0, "missing_values": 0}

    df = pd.DataFrame(hourly)
    parsed_naive = pd.to_datetime(df["time"], errors="coerce")
    valid_mask = parsed_naive.notna()
    df = df.loc[valid_mask].copy()
    ts_local = parsed_naive.loc[valid_mask].dt.tz_localize(
        NYC_TIMEZONE, ambiguous=False, nonexistent="shift_forward"
    )
    df["timestamp_local"] = ts_local
    df["timestamp_utc"] = ts_local.dt.tz_convert("UTC")
    df = df.drop(columns=["time"]).drop_duplicates(subset=["timestamp_utc"], keep="first")

    df["latitude"] = float(payload.get("latitude", 40.7128))
    df["longitude"] = float(payload.get("longitude", -74.0060))
    df["city"] = "new_york_city"
    df["source"] = "open_meteo_era5"
    df["source_type"] = "REAL_OBSERVED"
    df["underlying_product"] = "ECMWF ERA5 reanalysis (~25 km grid)"
    df = df.sort_values("timestamp_utc").reset_index(drop=True)

    weather_vars = ["temperature_2m", "relative_humidity_2m", "precipitation", "rain", "wind_speed_10m", "cloud_cover", "weather_code"]
    null_counts = {v: int(df[v].isna().sum()) for v in weather_vars if v in df.columns}
    return df, {
        "row_count": int(len(df)),
        "grid_latitude": float(df["latitude"].iloc[0]) if not df.empty else None,
        "grid_longitude": float(df["longitude"].iloc[0]) if not df.empty else None,
        "null_counts": null_counts,
        "min_utc": df["timestamp_utc"].min().isoformat() if not df.empty else None,
        "max_utc": df["timestamp_utc"].max().isoformat() if not df.empty else None,
    }


def align_nyc_ridership_and_weather(
    ridership_df: pd.DataFrame,
    weather_df: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Left-join hourly NYC ERA5 weather onto NYC ridership by exact `timestamp_utc`.

    Never interpolates missing weather observations.
    """
    weather_cols = [
        "temperature_2m",
        "relative_humidity_2m",
        "precipitation",
        "rain",
        "wind_speed_10m",
        "cloud_cover",
        "weather_code",
    ]
    if ridership_df.empty:
        return ridership_df.copy(), {"total_rows": 0, "matched_weather_rows": 0, "coverage_pct": 0.0}
    if weather_df.empty:
        out = ridership_df.copy()
        for col in weather_cols:
            out[col] = np.nan
        return out, {"total_rows": int(len(out)), "matched_weather_rows": 0, "coverage_pct": 0.0}

    w_sub = weather_df[["timestamp_utc", *[c for c in weather_cols if c in weather_df.columns]]].drop_duplicates(
        subset=["timestamp_utc"], keep="first"
    )
    merged = ridership_df.merge(w_sub, on="timestamp_utc", how="left")
    matched = int(merged["temperature_2m"].notna().sum()) if "temperature_2m" in merged.columns else 0
    total = int(len(merged))
    return merged, {
        "total_rows": total,
        "matched_weather_rows": matched,
        "coverage_pct": round(100.0 * matched / max(1, total), 2),
        "interpolation_applied": False,
    }
