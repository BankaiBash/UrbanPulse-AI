"""Domain-specific data quality validation rules for Weather & Air Quality observations."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pandas as pd

from urbanpulse.common.config import CityBounds
from urbanpulse.ingestion.models import QualityStatus

# Expected canonical units per domain parameter
EXPECTED_WEATHER_UNITS: dict[str, set[str]] = {
    "temperature_2m": {"°C", "C"},
    "relative_humidity_2m": {"%"},
    "precipitation": {"mm"},
    "rain": {"mm"},
    "wind_speed_10m": {"km/h", "m/s"},
    "wind_direction_10m": {"°", "deg"},
    "surface_pressure": {"hPa"},
    "cloud_cover": {"%"},
}

WEATHER_PHYSICAL_BOUNDS: dict[str, tuple[float, float]] = {
    "temperature_2m": (-10.0, 55.0),
    "relative_humidity_2m": (0.0, 100.0),
    "precipitation": (0.0, 300.0),
    "rain": (0.0, 300.0),
    "wind_speed_10m": (0.0, 250.0),
    "wind_direction_10m": (0.0, 360.0),
    "surface_pressure": (880.0, 1080.0),
    "cloud_cover": (0.0, 100.0),
}

EXPECTED_AQ_UNITS: dict[str, set[str]] = {
    "pm25": {"µg/m³", "ug/m3", "µg/m3"},
    "pm10": {"µg/m³", "ug/m3", "µg/m3"},
    "no2": {"µg/m³", "ug/m3", "ppm", "ppb"},
    "so2": {"µg/m³", "ug/m3", "ppm", "ppb"},
    "co": {"µg/m³", "ug/m3", "ppm", "ppb", "mg/m³"},
    "o3": {"µg/m³", "ug/m3", "ppm", "ppb"},
}

AQ_PHYSICAL_MAX: dict[str, float] = {
    "pm25": 2000.0,
    "pm10": 3000.0,
    "no2": 2000.0,
    "so2": 2000.0,
    "co": 100000.0,
    "o3": 1000.0,
}


def validate_weather_dataframe(
    df: pd.DataFrame,
    bounds: CityBounds | None = None,
    *,
    run_id: str,
    city_id: str,
    source: str,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Validate weather observations, flagging rows as VALID / WARNING / INVALID.

    Never silently deletes or imputes suspicious records.
    """
    out = df.copy()
    if out.empty:
        return out, {
            "domain": "weather",
            "run_id": run_id,
            "city_id": city_id,
            "source": source,
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "total_records": 0,
            "status_counts": {"VALID": 0, "WARNING": 0, "INVALID": 0},
            "rules": {},
            "missing_hourly_intervals": 0,
        }

    notes_list: list[list[str]] = [[] for _ in range(len(out))]
    severities: list[QualityStatus] = [QualityStatus.VALID] * len(out)

    def flag(idx: int, level: QualityStatus, note: str) -> None:
        notes_list[idx].append(note)
        order = {QualityStatus.VALID: 0, QualityStatus.WARNING: 1, QualityStatus.INVALID: 2}
        if order[level] > order[severities[idx]]:
            severities[idx] = level

    invalid_ts = 0
    neg_precip = 0
    impossible_vals = 0
    unexpected_units = 0
    missing_vals = 0
    invalid_coords = 0

    dup_mask = out.duplicated(subset=["observation_id"], keep="first").tolist()
    duplicate_count = int(sum(dup_mask))

    # Timestamp parsing check
    ts_utc = pd.to_datetime(out["observed_at_utc"], utc=True, errors="coerce")

    for i, row in enumerate(out.itertuples(index=False)):
        if dup_mask[i]:
            flag(i, QualityStatus.INVALID, "duplicate_observation_id")

        if pd.isna(ts_utc.iloc[i]):
            invalid_ts += 1
            flag(i, QualityStatus.INVALID, "invalid_timestamp")

        lat = getattr(row, "latitude", None)
        lon = getattr(row, "longitude", None)
        if lat is None or lon is None or pd.isna(lat) or pd.isna(lon):
            invalid_coords += 1
            flag(i, QualityStatus.INVALID, "missing_coordinates")
        elif not (-90.0 <= float(lat) <= 90.0 and -180.0 <= float(lon) <= 180.0):
            invalid_coords += 1
            flag(i, QualityStatus.INVALID, "out_of_global_bounds")
        elif bounds is not None and not (
            bounds.min_lat <= float(lat) <= bounds.max_lat
            and bounds.min_lon <= float(lon) <= bounds.max_lon
        ):
            invalid_coords += 1
            flag(i, QualityStatus.WARNING, "outside_city_bounds")

        param = str(getattr(row, "parameter", ""))
        unit = str(getattr(row, "unit", ""))
        val = getattr(row, "value", None)

        expected = EXPECTED_WEATHER_UNITS.get(param)
        if expected is not None and unit not in expected:
            unexpected_units += 1
            flag(i, QualityStatus.WARNING, f"unexpected_unit:{unit}")

        if val is None or pd.isna(val):
            missing_vals += 1
            flag(i, QualityStatus.WARNING, "missing_value")
        else:
            fval = float(val)
            if param in {"precipitation", "rain"} and fval < 0.0:
                neg_precip += 1
                flag(i, QualityStatus.INVALID, "negative_precipitation")
            elif param in WEATHER_PHYSICAL_BOUNDS:
                lo, hi = WEATHER_PHYSICAL_BOUNDS[param]
                if fval < lo or fval > hi:
                    impossible_vals += 1
                    flag(i, QualityStatus.INVALID, f"out_of_physical_bounds:[{lo},{hi}]")

    # Missing hourly interval detection on unique valid timestamps
    valid_ts = ts_utc.dropna().drop_duplicates().sort_values()
    missing_hourly_intervals = 0
    if len(valid_ts) > 1:
        expected_range = pd.date_range(valid_ts.min(), valid_ts.max(), freq="h", tz="UTC")
        missing_hourly_intervals = int(max(0, len(expected_range) - len(valid_ts)))

    out["data_quality_status"] = [s.value for s in severities]
    out["quality_notes"] = [";".join(n) if n else None for n in notes_list]

    counts = out["data_quality_status"].value_counts().to_dict()
    report = {
        "domain": "weather",
        "run_id": run_id,
        "city_id": city_id,
        "source": source,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "total_records": int(len(out)),
        "status_counts": {
            "VALID": int(counts.get("VALID", 0)),
            "WARNING": int(counts.get("WARNING", 0)),
            "INVALID": int(counts.get("INVALID", 0)),
        },
        "missing_hourly_intervals": missing_hourly_intervals,
        "rules": {
            "invalid_timestamps": invalid_ts,
            "missing_values": missing_vals,
            "negative_precipitation": neg_precip,
            "impossible_values": impossible_vals,
            "unexpected_units": unexpected_units,
            "duplicate_observations": duplicate_count,
            "invalid_coordinates": invalid_coords,
        },
    }
    return out, report


def validate_air_quality_dataframe(
    df: pd.DataFrame,
    bounds: CityBounds | None = None,
    *,
    run_id: str,
    city_id: str,
    source: str,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Validate air quality observations, flagging rows as VALID / WARNING / INVALID.

    Never silently deletes or imputes suspicious records.
    """
    out = df.copy()
    if out.empty:
        return out, {
            "domain": "air_quality",
            "run_id": run_id,
            "city_id": city_id,
            "source": source,
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "total_records": 0,
            "status_counts": {"VALID": 0, "WARNING": 0, "INVALID": 0},
            "rules": {},
            "station_coverage_gaps": {},
        }

    notes_list: list[list[str]] = [[] for _ in range(len(out))]
    severities: list[QualityStatus] = [QualityStatus.VALID] * len(out)

    def flag(idx: int, level: QualityStatus, note: str) -> None:
        notes_list[idx].append(note)
        order = {QualityStatus.VALID: 0, QualityStatus.WARNING: 1, QualityStatus.INVALID: 2}
        if order[level] > order[severities[idx]]:
            severities[idx] = level

    invalid_ts = 0
    missing_sensor_meta = 0
    negative_pollutants = 0
    unexpected_units = 0
    invalid_coords = 0
    missing_vals = 0
    param_inconsistencies = 0

    dup_mask = out.duplicated(subset=["observation_id"], keep="first").tolist()
    duplicate_count = int(sum(dup_mask))
    ts_utc = pd.to_datetime(out["observed_at_utc"], utc=True, errors="coerce")

    for i, row in enumerate(out.itertuples(index=False)):
        if dup_mask[i]:
            flag(i, QualityStatus.INVALID, "duplicate_measurement")

        if pd.isna(ts_utc.iloc[i]):
            invalid_ts += 1
            flag(i, QualityStatus.INVALID, "invalid_timestamp")

        station_id = getattr(row, "station_id", None)
        sensor_id = getattr(row, "sensor_id", None)
        if station_id is None or pd.isna(station_id) or sensor_id is None or pd.isna(sensor_id):
            missing_sensor_meta += 1
            flag(i, QualityStatus.WARNING, "missing_sensor_metadata")

        lat = getattr(row, "latitude", None)
        lon = getattr(row, "longitude", None)
        if lat is None or lon is None or pd.isna(lat) or pd.isna(lon):
            invalid_coords += 1
            flag(i, QualityStatus.WARNING, "missing_coordinates")
        elif not (-90.0 <= float(lat) <= 90.0 and -180.0 <= float(lon) <= 180.0):
            invalid_coords += 1
            flag(i, QualityStatus.INVALID, "out_of_global_bounds")
        elif bounds is not None and not (
            bounds.min_lat <= float(lat) <= bounds.max_lat
            and bounds.min_lon <= float(lon) <= bounds.max_lon
        ):
            invalid_coords += 1
            flag(i, QualityStatus.WARNING, "outside_city_bounds")

        param = str(getattr(row, "parameter", "")).lower().strip()
        unit = str(getattr(row, "unit", "")).strip()
        val = getattr(row, "value", None)

        if param not in EXPECTED_AQ_UNITS:
            param_inconsistencies += 1
            flag(i, QualityStatus.WARNING, f"unrecognized_parameter:{param}")
        elif unit not in EXPECTED_AQ_UNITS[param]:
            unexpected_units += 1
            flag(i, QualityStatus.WARNING, f"unexpected_unit:{unit}")

        if val is None or pd.isna(val):
            missing_vals += 1
            flag(i, QualityStatus.WARNING, "missing_value")
        else:
            fval = float(val)
            if fval < 0.0:
                negative_pollutants += 1
                flag(i, QualityStatus.INVALID, "negative_pollutant_value")
            elif param in AQ_PHYSICAL_MAX and fval > AQ_PHYSICAL_MAX[param]:
                flag(i, QualityStatus.WARNING, f"extreme_value_gt_{AQ_PHYSICAL_MAX[param]}")

    # Station-level hourly coverage gaps
    station_gaps: dict[str, int] = {}
    if "station_id" in out.columns:
        valid_frame = out.assign(_ts=ts_utc).dropna(subset=["_ts"])
        for st_id, grp in valid_frame.groupby("station_id", dropna=True):
            unique_ts = grp["_ts"].drop_duplicates().sort_values()
            if len(unique_ts) > 1:
                expected_h = len(pd.date_range(unique_ts.min(), unique_ts.max(), freq="h", tz="UTC"))
                gap = max(0, expected_h - len(unique_ts))
                if gap > 0:
                    station_gaps[str(st_id)] = int(gap)

    out["data_quality_status"] = [s.value for s in severities]
    out["quality_notes"] = [";".join(n) if n else None for n in notes_list]

    counts = out["data_quality_status"].value_counts().to_dict()
    report = {
        "domain": "air_quality",
        "run_id": run_id,
        "city_id": city_id,
        "source": source,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "total_records": int(len(out)),
        "status_counts": {
            "VALID": int(counts.get("VALID", 0)),
            "WARNING": int(counts.get("WARNING", 0)),
            "INVALID": int(counts.get("INVALID", 0)),
        },
        "station_coverage_gaps": station_gaps,
        "rules": {
            "invalid_timestamps": invalid_ts,
            "missing_values": missing_vals,
            "missing_sensor_metadata": missing_sensor_meta,
            "duplicate_measurements": duplicate_count,
            "unexpected_units": unexpected_units,
            "invalid_coordinates": invalid_coords,
            "negative_pollutant_values": negative_pollutants,
            "parameter_inconsistencies": param_inconsistencies,
        },
    }
    return out, report
