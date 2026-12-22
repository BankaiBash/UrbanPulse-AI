"""Pure, testable data validation and diagnostic routines for Module 1."""

from __future__ import annotations

import re
from typing import Any

import pandas as pd

from urbanpulse.common.config import CityBounds
from urbanpulse.data_engineering.schemas import ColumnBounds


def to_snake_case(name: str) -> str:
    """Normalize arbitrary column headers into clean snake_case identifiers."""
    cleaned = re.sub(r"[^0-9a-zA-Z]+", "_", name.strip()).strip("_").lower()
    cleaned = re.sub(r"_+", "_", cleaned)
    return cleaned or "unnamed_col"


def normalize_column_names(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    """Return a copy with snake_case column names and the rename mapping."""
    rename_map: dict[str, str] = {}
    seen: dict[str, int] = {}
    new_cols: list[str] = []
    for col in df.columns:
        base = to_snake_case(str(col))
        if base in seen:
            seen[base] += 1
            target = f"{base}_{seen[base]}"
        else:
            seen[base] = 0
            target = base
        rename_map[str(col)] = target
        new_cols.append(target)
    out = df.copy()
    out.columns = new_cols
    return out, rename_map


def validate_schema(
    df: pd.DataFrame,
    required_columns: tuple[str, ...],
) -> dict[str, Any]:
    """Check presence of required columns and summarize dtypes."""
    present = list(df.columns)
    missing = [col for col in required_columns if col not in df.columns]
    extra = [col for col in present if col not in required_columns]
    dtypes = {col: str(dtype) for col, dtype in df.dtypes.items()}
    return {
        "valid": len(missing) == 0,
        "required_columns": list(required_columns),
        "present_columns": present,
        "missing_columns": missing,
        "extra_columns": extra,
        "dtypes": dtypes,
        "column_count": len(present),
    }


def detect_missing_values(df: pd.DataFrame) -> dict[str, Any]:
    """Compute per-column and overall missing value statistics without altering values."""
    total_rows = int(len(df))
    total_cells = int(total_rows * len(df.columns)) if len(df.columns) > 0 else 0
    total_missing = int(df.isna().sum().sum()) if total_cells > 0 else 0
    per_column: list[dict[str, Any]] = []
    for col in df.columns:
        null_count = int(df[col].isna().sum())
        null_pct = round((null_count / total_rows * 100.0) if total_rows > 0 else 0.0, 2)
        per_column.append(
            {
                "column": col,
                "dtype": str(df[col].dtype),
                "missing_count": null_count,
                "missing_pct": null_pct,
                "non_null_count": total_rows - null_count,
            }
        )
    overall_pct = round((total_missing / total_cells * 100.0) if total_cells > 0 else 0.0, 2)
    return {
        "total_rows": total_rows,
        "total_cells": total_cells,
        "total_missing_cells": total_missing,
        "overall_missing_pct": overall_pct,
        "columns_with_missing": sum(1 for c in per_column if c["missing_count"] > 0),
        "per_column": per_column,
    }


def detect_duplicates(
    df: pd.DataFrame,
    key_columns: tuple[str, ...],
) -> dict[str, Any]:
    """Detect both full-row duplicates and business-key duplicates."""
    total_rows = int(len(df))
    exact_dups = int(df.duplicated(keep="first").sum()) if total_rows > 0 else 0
    usable_keys = [col for col in key_columns if col in df.columns]
    if usable_keys and total_rows > 0:
        key_dups = int(df.duplicated(subset=usable_keys, keep="first").sum())
    else:
        key_dups = 0
    key_dup_pct = round((key_dups / total_rows * 100.0) if total_rows > 0 else 0.0, 2)
    return {
        "total_rows": total_rows,
        "exact_duplicate_rows": exact_dups,
        "key_columns_checked": usable_keys,
        "key_duplicate_rows": key_dups,
        "key_duplicate_pct": key_dup_pct,
    }


def standardize_timestamps(
    df: pd.DataFrame,
    timestamp_column: str,
    assume_tz: str = "Asia/Kolkata",
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Parse timestamp column into standardized UTC and local timezone columns.

    Naive timestamps are localized to `assume_tz` (default `Asia/Kolkata`).
    Unparseable values become NaT and are explicitly counted.
    """
    out = df.copy()
    if timestamp_column not in out.columns:
        return out, {
            "column_found": False,
            "timestamp_column": timestamp_column,
            "valid_count": 0,
            "invalid_count": int(len(out)),
            "validity_pct": 0.0,
            "min_timestamp_utc": None,
            "max_timestamp_utc": None,
            "monotonic_increasing": False,
            "detected_gap_hours": 0,
            "timezone_assumed": assume_tz,
        }

    raw_series = out[timestamp_column]
    parsed = pd.to_datetime(raw_series, errors="coerce", format="mixed")

    if isinstance(parsed.dtype, pd.DatetimeTZDtype):
        ts_utc = parsed.dt.tz_convert("UTC")
    else:
        # Handle naive timestamps carefully with DST-safe fallback
        ts_utc = parsed.dt.tz_localize(
            assume_tz, ambiguous="NaT", nonexistent="NaT"
        ).dt.tz_convert("UTC")

    ts_local = ts_utc.dt.tz_convert(assume_tz)
    out[timestamp_column] = ts_utc
    out["timestamp_local"] = ts_local

    total_rows = int(len(out))
    invalid_count = int(ts_utc.isna().sum())
    valid_count = total_rows - invalid_count
    validity_pct = round((valid_count / total_rows * 100.0) if total_rows > 0 else 0.0, 2)

    valid_ts = ts_utc.dropna()
    is_monotonic = bool(valid_ts.is_monotonic_increasing) if len(valid_ts) > 1 else True
    gap_hours = 0
    if len(valid_ts) > 1:
        unique_sorted = valid_ts.drop_duplicates().sort_values()
        diffs = unique_sorted.diff().dropna()
        big_gaps = diffs[diffs > pd.Timedelta(hours=1)]
        if len(big_gaps) > 0:
            gap_hours = int(
                round(
                    sum((g.total_seconds() / 3600.0) - 1.0 for g in big_gaps)
                )
            )

    return out, {
        "column_found": True,
        "timestamp_column": timestamp_column,
        "valid_count": valid_count,
        "invalid_count": invalid_count,
        "validity_pct": validity_pct,
        "min_timestamp_utc": valid_ts.min().isoformat() if len(valid_ts) > 0 else None,
        "max_timestamp_utc": valid_ts.max().isoformat() if len(valid_ts) > 0 else None,
        "monotonic_increasing": is_monotonic,
        "detected_gap_hours": gap_hours,
        "timezone_assumed": assume_tz,
    }


def validate_coordinates(
    df: pd.DataFrame,
    lat_column: str | None,
    lon_column: str | None,
    bounds: CityBounds | None = None,
) -> dict[str, Any]:
    """Validate geographic coordinates against global bounds and city bounding box."""
    total_rows = int(len(df))
    if (
        not lat_column
        or not lon_column
        or lat_column not in df.columns
        or lon_column not in df.columns
    ):
        return {
            "applicable": False,
            "lat_column": lat_column,
            "lon_column": lon_column,
            "valid_count": 0,
            "missing_count": 0,
            "out_of_global_bounds_count": 0,
            "out_of_city_bounds_count": 0,
            "validity_pct": 100.0,
            "unique_points": 0,
        }

    lat = pd.to_numeric(df[lat_column], errors="coerce")
    lon = pd.to_numeric(df[lon_column], errors="coerce")
    missing_mask = lat.isna() | lon.isna()
    global_ok = (~missing_mask) & lat.between(-90.0, 90.0) & lon.between(-180.0, 180.0)
    out_of_global = int((~missing_mask & ~global_ok).sum())

    if bounds is not None:
        city_ok = (
            global_ok
            & lat.between(bounds.min_lat, bounds.max_lat)
            & lon.between(bounds.min_lon, bounds.max_lon)
        )
        out_of_city = int((global_ok & ~city_ok).sum())
        valid_mask = city_ok
    else:
        out_of_city = 0
        valid_mask = global_ok

    valid_count = int(valid_mask.sum())
    missing_count = int(missing_mask.sum())
    validity_pct = round((valid_count / total_rows * 100.0) if total_rows > 0 else 0.0, 2)

    valid_pairs = pd.DataFrame({"lat": lat[valid_mask], "lon": lon[valid_mask]}).drop_duplicates()
    return {
        "applicable": True,
        "lat_column": lat_column,
        "lon_column": lon_column,
        "total_rows": total_rows,
        "valid_count": valid_count,
        "missing_count": missing_count,
        "out_of_global_bounds_count": out_of_global,
        "out_of_city_bounds_count": out_of_city,
        "validity_pct": validity_pct,
        "unique_points": int(len(valid_pairs)),
        "city_bounds": bounds.model_dump() if bounds else None,
    }


def detect_outliers_and_bounds(
    df: pd.DataFrame,
    numeric_bounds: dict[str, ColumnBounds] | None = None,
    iqr_multiplier: float = 1.5,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Flag physical out-of-range values and IQR statistical outliers.

    Preserves all original numeric values untouched and adds boolean flag columns
    only where anomalies exist (plus an overall `has_quality_flag` column).
    """
    out = df.copy()
    bounds = numeric_bounds or {}
    per_column: list[dict[str, Any]] = []
    total_range_violations = 0
    total_iqr_outliers = 0
    total_numeric_values = 0

    combined_flag = pd.Series(False, index=out.index)

    numeric_cols = [
        col
        for col in out.columns
        if col in bounds or pd.api.types.is_numeric_dtype(out[col])
    ]
    # Exclude coordinate / internal flag columns from IQR outlier reporting
    skip_cols = {"latitude", "longitude", "is_duplicate_key"}
    numeric_cols = [
        c for c in numeric_cols if c not in skip_cols and not c.startswith("is_outlier_") and not c.startswith("is_range_")
    ]

    for col in numeric_cols:
        series = pd.to_numeric(out[col], errors="coerce")
        valid = series.dropna()
        n_valid = int(len(valid))
        if n_valid == 0:
            continue
        total_numeric_values += n_valid

        col_bound = bounds.get(col)
        range_mask = pd.Series(False, index=out.index)
        if col_bound is not None:
            if col_bound.min_value is not None:
                range_mask |= series < col_bound.min_value
            if col_bound.max_value is not None:
                range_mask |= series > col_bound.max_value
        range_count = int(range_mask.fillna(False).sum())
        total_range_violations += range_count

        q1 = float(valid.quantile(0.25))
        q3 = float(valid.quantile(0.75))
        iqr = q3 - q1
        lower = q1 - iqr_multiplier * iqr
        upper = q3 + iqr_multiplier * iqr
        if iqr > 0:
            iqr_mask = (series < lower) | (series > upper)
        else:
            iqr_mask = pd.Series(False, index=out.index)
        iqr_count = int(iqr_mask.fillna(False).sum())
        total_iqr_outliers += iqr_count

        if range_count > 0:
            out[f"is_range_violation_{col}"] = range_mask.fillna(False)
            combined_flag |= range_mask.fillna(False)
        if iqr_count > 0:
            out[f"is_outlier_{col}"] = iqr_mask.fillna(False)
            combined_flag |= iqr_mask.fillna(False)

        per_column.append(
            {
                "column": col,
                "unit": col_bound.unit if col_bound else "",
                "valid_count": n_valid,
                "min": round(float(valid.min()), 4),
                "max": round(float(valid.max()), 4),
                "mean": round(float(valid.mean()), 4),
                "median": round(float(valid.median()), 4),
                "q1": round(q1, 4),
                "q3": round(q3, 4),
                "iqr_lower": round(lower, 4),
                "iqr_upper": round(upper, 4),
                "iqr_outlier_count": iqr_count,
                "iqr_outlier_pct": round(iqr_count / n_valid * 100.0, 2),
                "physical_min": col_bound.min_value if col_bound else None,
                "physical_max": col_bound.max_value if col_bound else None,
                "range_violation_count": range_count,
            }
        )

    out["has_quality_flag"] = combined_flag
    range_violation_pct = round(
        (total_range_violations / total_numeric_values * 100.0) if total_numeric_values > 0 else 0.0,
        3,
    )
    iqr_outlier_pct = round(
        (total_iqr_outliers / total_numeric_values * 100.0) if total_numeric_values > 0 else 0.0,
        3,
    )

    return out, {
        "method": f"Physical domain bounds + Tukey IQR ({iqr_multiplier}×IQR)",
        "policy": "Flag only — suspicious values are preserved verbatim for analyst review",
        "total_numeric_values_checked": total_numeric_values,
        "total_range_violations": total_range_violations,
        "range_violation_pct": range_violation_pct,
        "total_iqr_outliers": total_iqr_outliers,
        "iqr_outlier_pct": iqr_outlier_pct,
        "flagged_rows": int(combined_flag.sum()),
        "per_column": per_column,
    }
