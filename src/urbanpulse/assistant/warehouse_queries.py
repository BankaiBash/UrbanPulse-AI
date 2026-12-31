"""M10.5 — Read-only, parameterized DuckDB warehouse queries over approved views only."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

from urbanpulse.common.config import get_repo_root

DEFAULT_DUCKDB_PATH = Path("data/warehouses/urbanpulse.duckdb")

APPROVED_WAREHOUSE_VIEWS: frozenset[str] = frozenset(
    {
        "kolkata_weather_hourly",
        "v_weather_observations",
        "kolkata_air_quality_cams",
        "kolkata_aq_clean",
        "v_air_quality_observations",
        "v_air_quality_stations",
        "v_air_quality_sensors",
        "kolkata_m4_9_ground_truth_matched",
        "kolkata_wards",
        "kolkata_h3_res7",
        "kolkata_h3_res8",
        "kolkata_roads",
        "kolkata_flood_susceptibility_wards",
        "kolkata_flood_susceptibility_h3_res7",
        "kolkata_flood_susceptibility_h3_res8",
        "kolkata_accident_ward_summary",
        "kolkata_accident_modelling_wards",
        "kolkata_accident_modelling_h3_res8",
        "kolkata_transit_stops",
        "kolkata_transit_ward_summary",
        "metr_la_observations",
        "metr_la_sensors",
        "nyc_mta_hourly_ridership",
        "nyc_weather_hourly",
        "nyc_mta_features_test",
    }
)

DENYLISTED_WAREHOUSE_VIEWS: frozenset[str] = frozenset(
    {
        "air_quality_observations",
        "air_quality_stations",
        "kolkata_accident_observations",
        "kolkata_waterways",
    }
)


class DisallowedViewError(ValueError):
    """Raised when a query targets a denylisted or non-approved warehouse object."""


@dataclass(frozen=True)
class _DatasetSpec:
    dataset_id: str
    view_name: str
    city: str
    ts_col: str | None
    provenance: tuple[str, ...]
    spatial_resolution: str
    notes: str | None = None


_DATASET_SPECS: tuple[_DatasetSpec, ...] = (
    _DatasetSpec(
        "kolkata_weather_hourly",
        "kolkata_weather_hourly",
        "kolkata",
        "timestamp",
        ("MODEL_PREDICTED",),
        "city_point_era5",
        "Full-year 2024 IST ERA5 hourly reanalysis.",
    ),
    _DatasetSpec(
        "kolkata_weather_pilot",
        "v_weather_observations",
        "kolkata",
        "observed_at_utc",
        ("MODEL_PREDICTED",),
        "city_point_era5",
        "Jan 2025 ERA5 pilot (720h x 8 variables).",
    ),
    _DatasetSpec(
        "kolkata_air_quality_cams",
        "kolkata_air_quality_cams",
        "kolkata",
        "timestamp",
        ("MODEL_PREDICTED",),
        "~45km_cams_grid",
        "Jan 2025 CAMS reanalysis; coarse grid resolution.",
    ),
    _DatasetSpec(
        "kolkata_openaq",
        "v_air_quality_observations",
        "kolkata",
        "observed_at_utc",
        ("REAL_OBSERVED",),
        "17_cpcb_wbpcb_stations",
        "OpenAQ v3 ground-truth measurements (Jan-Mar 2025).",
    ),
    _DatasetSpec(
        "kolkata_m4_9_matched",
        "kolkata_m4_9_ground_truth_matched",
        "kolkata",
        "timestamp_utc",
        ("REAL_OBSERVED", "MODEL_PREDICTED"),
        "13_matched_stations",
        "OpenAQ-vs-CAMS matched validation pairs.",
    ),
    _DatasetSpec(
        "kolkata_flood_wards",
        "kolkata_flood_susceptibility_wards",
        "kolkata",
        None,
        ("RULE_BASED_INDEX",),
        "141_kmc_wards",
        "Static terrain susceptibility index (is_flood_probability=False).",
    ),
    _DatasetSpec(
        "kolkata_road_exposure_wards",
        "kolkata_accident_modelling_wards",
        "kolkata",
        None,
        ("RULE_BASED_INDEX", "STATIC_INFRASTRUCTURE"),
        "141_kmc_wards",
        "CASE_B_RELATIVE_ROAD_RISK structural exposure only; 0 accident records.",
    ),
    _DatasetSpec(
        "kolkata_transit_stops",
        "kolkata_transit_stops",
        "kolkata",
        None,
        ("STATIC_INFRASTRUCTURE",),
        "733_stops",
        "Static GTFS/OSM topology only; zero observed ridership.",
    ),
    _DatasetSpec(
        "metr_la",
        "metr_la_observations",
        "la",
        "timestamp_utc",
        ("REAL_OBSERVED", "HISTORICAL_BACKTEST"),
        "207_highway_sensors",
        "Los Angeles 2012 benchmark (5-min mph); strictly NOT Kolkata.",
    ),
    _DatasetSpec(
        "nyc_mta_ridership",
        "nyc_mta_hourly_ridership",
        "nyc",
        "timestamp_utc",
        ("REAL_OBSERVED",),
        "nyc_station_complexes",
        "NYC MTA benchmark; strictly NOT Kolkata. DST gap at 2026-11-01T05:00Z.",
    ),
    _DatasetSpec(
        "nyc_weather_hourly",
        "nyc_weather_hourly",
        "nyc",
        "timestamp_utc",
        ("MODEL_PREDICTED",),
        "nyc_point_era5",
        "NYC ERA5 reanalysis; DST gap at 2026-11-01T05:00Z.",
    ),
)

_TS_METRIC_ALLOWLIST: dict[str, dict[str, Any]] = {
    "kolkata_weather_hourly": {
        "view": "kolkata_weather_hourly",
        "city": "kolkata",
        "ts_col": "timestamp",
        "entity_col": None,
        "param_col": None,
        "provenance": ["MODEL_PREDICTED"],
        "metrics": {
            "temperature_2m": ("temperature_2m", "°C"),
            "relative_humidity_2m": ("relative_humidity_2m", "%"),
            "dewpoint_2m": ("dewpoint_2m", "°C"),
            "apparent_temperature": ("apparent_temperature", "°C"),
            "precipitation": ("precipitation", "mm"),
            "rain": ("rain", "mm"),
            "surface_pressure": ("surface_pressure", "hPa"),
            "cloud_cover": ("cloud_cover", "%"),
            "shortwave_radiation": ("shortwave_radiation", "W/m²"),
            "wind_speed_10m": ("wind_speed_10m", "km/h"),
            "wind_gusts_10m": ("wind_gusts_10m", "km/h"),
        },
    },
    "kolkata_air_quality_cams": {
        "view": "kolkata_air_quality_cams",
        "city": "kolkata",
        "ts_col": "timestamp",
        "entity_col": None,
        "param_col": None,
        "provenance": ["MODEL_PREDICTED"],
        "metrics": {
            "pm2_5": ("pm2_5", "µg/m³"),
            "pm25": ("pm2_5", "µg/m³"),
            "pm10": ("pm10", "µg/m³"),
            "nitrogen_dioxide": ("nitrogen_dioxide", "µg/m³"),
            "no2": ("nitrogen_dioxide", "µg/m³"),
            "sulphur_dioxide": ("sulphur_dioxide", "µg/m³"),
            "so2": ("sulphur_dioxide", "µg/m³"),
            "carbon_monoxide": ("carbon_monoxide", "µg/m³"),
            "co": ("carbon_monoxide", "µg/m³"),
            "ozone": ("ozone", "µg/m³"),
            "o3": ("ozone", "µg/m³"),
        },
    },
    "kolkata_openaq": {
        "view": "v_air_quality_observations",
        "city": "kolkata",
        "ts_col": "observed_at_utc",
        "entity_col": "CAST(station_id AS VARCHAR)",
        "param_col": "parameter",
        "value_col": "value",
        "provenance": ["REAL_OBSERVED"],
        "metrics": {
            "pm25": ("pm25", "µg/m³"),
            "pm10": ("pm10", "µg/m³"),
            "no2": ("no2", "µg/m³"),
            "so2": ("so2", "µg/m³"),
            "co": ("co", "µg/m³"),
            "o3": ("o3", "µg/m³"),
        },
    },
    "metr_la": {
        "view": "metr_la_observations",
        "city": "la",
        "ts_col": "timestamp_utc",
        "entity_col": "sensor_id",
        "param_col": None,
        "provenance": ["REAL_OBSERVED", "HISTORICAL_BACKTEST"],
        "metrics": {
            "speed_mph": ("speed_mph", "mph"),
        },
    },
    "nyc_mta_ridership": {
        "view": "nyc_mta_hourly_ridership",
        "city": "nyc",
        "ts_col": "timestamp_utc",
        "entity_col": "station_complex_id",
        "param_col": None,
        "provenance": ["REAL_OBSERVED"],
        "metrics": {
            "ridership": ("ridership", "entries/hour"),
            "transfers": ("transfers", "transfers/hour"),
        },
    },
}


def validate_approved_view(view_name: str) -> str:
    """Enforce explicit warehouse view allowlist and denylist."""
    cleaned = view_name.strip().lower()
    if cleaned in DENYLISTED_WAREHOUSE_VIEWS:
        raise DisallowedViewError(f"Warehouse view '{cleaned}' is explicitly denylisted.")
    if cleaned not in APPROVED_WAREHOUSE_VIEWS:
        raise DisallowedViewError(f"Warehouse view '{cleaned}' is not in the approved allowlist.")
    return cleaned


def resolve_duckdb_path(duckdb_path: Path | None = None, repo_root: Path | None = None) -> Path:
    if duckdb_path is not None:
        return duckdb_path.resolve()
    return (repo_root or get_repo_root()).resolve() / DEFAULT_DUCKDB_PATH


def _open_readonly(duckdb_path: Path) -> duckdb.DuckDBPyConnection:
    if not duckdb_path.is_file():
        raise FileNotFoundError("DuckDB warehouse file is not available.")
    con = duckdb.connect(str(duckdb_path), read_only=True)
    con.execute("SET TimeZone = 'UTC'")
    return con


def _safe_round(value: Any, digits: int = 4) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


def query_dataset_freshness_summary(
    duckdb_path: Path | None = None,
    *,
    city: str = "all",
) -> dict[str, Any]:
    """Return exact row counts and UTC bounds across approved datasets."""
    resolved = resolve_duckdb_path(duckdb_path)
    selected = [s for s in _DATASET_SPECS if city == "all" or s.city == city]
    con = _open_readonly(resolved)
    try:
        entries: list[dict[str, Any]] = []
        for spec in selected:
            view = validate_approved_view(spec.view_name)
            if spec.ts_col is not None:
                row = con.execute(
                    f"SELECT COUNT(*), MIN({spec.ts_col}), MAX({spec.ts_col}) FROM {view}"
                ).fetchone()
                assert row is not None
                count, ts_min, ts_max = int(row[0]), row[1], row[2]
                coverage_start = ts_min.isoformat() if ts_min is not None else None
                coverage_end = ts_max.isoformat() if ts_max is not None else None
            else:
                row = con.execute(f"SELECT COUNT(*) FROM {view}").fetchone()
                assert row is not None
                count = int(row[0])
                coverage_start, coverage_end = None, None
            entries.append(
                {
                    "dataset_id": spec.dataset_id,
                    "view_name": view,
                    "city": spec.city,
                    "row_count": count,
                    "available": count > 0,
                    "coverage_start_utc": coverage_start,
                    "coverage_end_utc": coverage_end,
                    "spatial_resolution": spec.spatial_resolution,
                    "provenance_badges": list(spec.provenance),
                    "notes": spec.notes,
                }
            )
    finally:
        con.close()

    unavailable = [
        {"dataset_id": "pems_bay", "city": "la", "reason": "Benchmark dataset unavailable."},
        {
            "dataset_id": "kolkata_accident_observations",
            "city": "kolkata",
            "reason": "Zero geocoded crash records (CASE_A blocked).",
        },
        {
            "dataset_id": "kolkata_waterways",
            "city": "kolkata",
            "reason": "Drainage/canal vector layer unavailable.",
        },
        {
            "dataset_id": "kolkata_transit_ridership",
            "city": "kolkata",
            "reason": "Static GTFS/OSM topology only; zero observed ridership.",
        },
    ]
    return {
        "city_filter": city,
        "datasets": entries,
        "unavailable_datasets": [
            u for u in unavailable if city == "all" or u["city"] == city
        ],
    }


def query_time_series_summary(
    duckdb_path: Path | None,
    *,
    dataset_id: str,
    metric: str,
    start_date: str | None = None,
    end_date: str | None = None,
    entity_id: str | None = None,
) -> dict[str, Any]:
    """Run strictly parameterized descriptive statistics on an approved time-series view."""
    spec = _TS_METRIC_ALLOWLIST.get(dataset_id)
    if spec is None:
        raise ValueError(f"Unsupported dataset_id '{dataset_id}'.")
    metric_key = metric.strip().lower()
    metric_info = spec["metrics"].get(metric_key)
    if metric_info is None:
        allowed = sorted(spec["metrics"].keys())
        raise ValueError(
            f"Unsupported metric '{metric}' for '{dataset_id}'. Allowed: {allowed}"
        )

    col_or_param, unit = metric_info
    view = validate_approved_view(spec["view"])
    ts_col: str = spec["ts_col"]
    entity_col: str | None = spec["entity_col"]
    param_col: str | None = spec["param_col"]

    where_clauses: list[str] = []
    params: list[Any] = []

    if param_col is not None:
        where_clauses.append(f"{param_col} = ?")
        params.append(col_or_param)
        value_expr: str = spec["value_col"]
    else:
        value_expr = col_or_param

    if entity_id is not None:
        if entity_col is None:
            raise ValueError(f"Dataset '{dataset_id}' does not support entity_id filtering.")
        where_clauses.append(f"{entity_col} = ?")
        params.append(entity_id)

    if start_date is not None:
        where_clauses.append(f"CAST({ts_col} AS DATE) >= CAST(? AS DATE)")
        params.append(start_date)
    if end_date is not None:
        where_clauses.append(f"CAST({ts_col} AS DATE) <= CAST(? AS DATE)")
        params.append(end_date)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    sql = f"""
        SELECT
            COUNT(*) AS total_rows,
            COUNT({value_expr}) AS non_null_rows,
            MIN({value_expr}) AS min_val,
            MAX({value_expr}) AS max_val,
            AVG({value_expr}) AS mean_val,
            QUANTILE_CONT({value_expr}, 0.5) AS median_val,
            QUANTILE_CONT({value_expr}, 0.95) AS p95_val,
            MIN({ts_col}) AS min_ts,
            MAX({ts_col}) AS max_ts
        FROM {view}
        {where_sql}
    """

    resolved = resolve_duckdb_path(duckdb_path)
    con = _open_readonly(resolved)
    try:
        row = con.execute(sql, params).fetchone()
    finally:
        con.close()

    assert row is not None
    total_rows = int(row[0])
    non_null_rows = int(row[1])
    null_rows = total_rows - non_null_rows
    return {
        "dataset_id": dataset_id,
        "view_name": view,
        "city": spec["city"],
        "metric": metric_key,
        "unit": unit,
        "entity_id": entity_id,
        "start_date": start_date,
        "end_date": end_date,
        "total_rows": total_rows,
        "non_null_rows": non_null_rows,
        "null_rows": null_rows,
        "min": _safe_round(row[2]),
        "max": _safe_round(row[3]),
        "mean": _safe_round(row[4]),
        "median": _safe_round(row[5]),
        "p95": _safe_round(row[6]),
        "coverage_start_utc": row[7].isoformat() if row[7] is not None else None,
        "coverage_end_utc": row[8].isoformat() if row[8] is not None else None,
        "provenance_badges": list(spec["provenance"]),
    }
