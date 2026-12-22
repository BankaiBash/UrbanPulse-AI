"""Parameterized, SQL-injection-safe DuckDB analytical queries for M1.4."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb

from urbanpulse.common.config import get_paths


def _connect(root: Path | None = None) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(get_paths(root).warehouse_db), read_only=True)


def _fetch_dicts(cur: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    cols = [d[0] for d in cur.description or []]
    rows: list[dict[str, Any]] = []
    for raw in cur.fetchall():
        item: dict[str, Any] = {}
        for c, v in zip(cols, raw, strict=False):
            item[c] = v.isoformat() if hasattr(v, "isoformat") else v
        rows.append(item)
    return rows


def get_warehouse_summary(root: Path | None = None) -> dict[str, Any]:
    with _connect(root) as con:
        reg = _fetch_dicts(con.execute("SELECT * FROM dataset_registry ORDER BY dataset_id"))
        runs_row = con.execute("SELECT COUNT(*) FROM ingestion_runs").fetchone()
        runs_cnt = int(runs_row[0]) if runs_row else 0
    breakdown: dict[str, int] = {}
    for item in reg:
        st = str(item.get("availability_status", "UNKNOWN"))
        breakdown[st] = breakdown.get(st, 0) + 1
    return {
        "total_datasets": len(reg),
        "availability_breakdown": breakdown,
        "ingestion_runs_recorded": runs_cnt,
        "datasets": [
            {
                "dataset_id": r["dataset_id"],
                "availability_status": r["availability_status"],
                "record_count": r["record_count"],
                "provenance": r["provenance"],
            }
            for r in reg
        ],
    }


def get_dataset_registry(
    availability_status: str | None = None,
    root: Path | None = None,
) -> list[dict[str, Any]]:
    with _connect(root) as con:
        if availability_status:
            cur = con.execute(
                "SELECT * FROM dataset_registry WHERE UPPER(availability_status) = UPPER(?) ORDER BY dataset_id",
                [availability_status],
            )
        else:
            cur = con.execute("SELECT * FROM dataset_registry ORDER BY dataset_id")
        return _fetch_dicts(cur)


def get_quality_results(root: Path | None = None) -> list[dict[str, Any]]:
    with _connect(root) as con:
        return _fetch_dicts(con.execute("SELECT * FROM data_quality_results ORDER BY dataset_id"))


def get_ingestion_history(limit: int = 50, root: Path | None = None) -> list[dict[str, Any]]:
    safe_limit = max(1, min(200, int(limit)))
    with _connect(root) as con:
        return _fetch_dicts(
            con.execute(
                "SELECT * FROM ingestion_runs ORDER BY started_at_utc DESC LIMIT ?",
                [safe_limit],
            )
        )


def get_weather_aggregates(
    *,
    granularity: str = "daily",
    parameter: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 100,
    root: Path | None = None,
) -> list[dict[str, Any]]:
    safe_limit = max(1, min(500, int(limit)))
    date_expr = (
        "STRFTIME(observed_at_local, '%Y-%m')"
        if granularity == "monthly"
        else "STRFTIME(observed_at_local, '%Y-%m-%d')"
    )
    clauses: list[str] = []
    params: list[Any] = []
    if parameter:
        clauses.append("LOWER(parameter) = LOWER(?)")
        params.append(parameter)
    if start_date:
        clauses.append("STRFTIME(observed_at_local, '%Y-%m-%d') >= ?")
        params.append(start_date)
    if end_date:
        clauses.append("STRFTIME(observed_at_local, '%Y-%m-%d') <= ?")
        params.append(end_date)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(safe_limit)
    with _connect(root) as con:
        cur = con.execute(
            f"""
            SELECT
                {date_expr} AS period,
                parameter,
                MAX(unit) AS unit,
                COUNT(*) AS total_rows,
                COUNT(value) AS non_null_rows,
                ROUND(MIN(value), 3) AS min_val,
                ROUND(AVG(value), 3) AS avg_val,
                ROUND(MAX(value), 3) AS max_val
            FROM weather_observations
            {where_sql}
            GROUP BY period, parameter
            ORDER BY period ASC, parameter ASC
            LIMIT ?
            """,
            params,
        )
        return _fetch_dicts(cur)


def get_air_quality_aggregates(
    *,
    station_id: int | None = None,
    pollutant: str | None = None,
    limit: int = 100,
    root: Path | None = None,
) -> list[dict[str, Any]]:
    safe_limit = max(1, min(500, int(limit)))
    clauses: list[str] = []
    params: list[Any] = []
    if station_id is not None:
        clauses.append("station_id = ?")
        params.append(station_id)
    if pollutant:
        clauses.append("LOWER(parameter) = LOWER(?)")
        params.append(pollutant)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(safe_limit)
    with _connect(root) as con:
        cur = con.execute(
            f"""
            SELECT
                STRFTIME(observed_at_local, '%Y-%m-%d') AS date,
                station_id,
                parameter,
                MAX(unit) AS unit,
                COUNT(*) AS total_rows,
                ROUND(AVG(value), 3) AS avg_val,
                ROUND(MAX(value), 3) AS max_val
            FROM air_quality_observations
            {where_sql}
            GROUP BY date, station_id, parameter
            ORDER BY date ASC
            LIMIT ?
            """,
            params,
        )
        return _fetch_dicts(cur)


def get_spatial_aggregates(
    *,
    resolution: int = 7,
    limit: int = 100,
    root: Path | None = None,
) -> list[dict[str, Any]]:
    safe_res = 7 if resolution != 8 else 8
    safe_limit = max(1, min(500, int(limit)))
    table_name = f"kolkata_h3_res{safe_res}"
    with _connect(root) as con:
        cur = con.execute(
            f"""
            SELECT
                h3_index,
                resolution,
                cell_area_km2,
                ward_count,
                intersecting_wards,
                road_data_available,
                road_length_km,
                waterway_data_available,
                waterway_length_km,
                elevation_data_available,
                elevation_mean_m,
                elevation_min_m,
                elevation_max_m,
                slope_mean_deg,
                reference_point_count
            FROM {table_name}
            ORDER BY ward_count DESC, h3_index ASC
            LIMIT ?
            """,
            [safe_limit],
        )
        return _fetch_dicts(cur)


def get_coverage_matrix(root: Path | None = None) -> list[dict[str, Any]]:
    with _connect(root) as con:
        return _fetch_dicts(
            con.execute(
                """
                SELECT
                    dataset_id,
                    city_id,
                    geographic_coverage,
                    temporal_coverage,
                    availability_status,
                    record_count,
                    crs
                FROM dataset_registry
                ORDER BY dataset_id
                """
            )
        )


def get_lineage(root: Path | None = None) -> list[dict[str, Any]]:
    return [
        {
            "target": "weather_observations",
            "upstream": ["Open-Meteo ERA5 API", "data/raw/weather/*.json", "kolkata_weather_observations.parquet"],
        },
        {
            "target": "air_quality_observations",
            "upstream": ["OpenAQ API v3 (pending OPENAQ_API_KEY)", "data/raw/air_quality/"],
        },
        {
            "target": "kolkata_wards",
            "upstream": ["DataMeet kolkata.geojson", "kolkata_wards.parquet"],
        },
        {
            "target": "kolkata_elevation",
            "upstream": ["Copernicus DEM GLO-30 COG", "kolkata_copernicus_glo30_clipped.tif", "kolkata_slope_degrees.tif"],
        },
        {
            "target": "kolkata_h3_res7 / kolkata_h3_res8",
            "upstream": ["kolkata_wards", "kolkata_elevation", "kolkata_roads (NULL/unavailable)", "kolkata_waterways (NULL/unavailable)"],
        },
    ]
