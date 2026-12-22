"""FastAPI endpoints reading real M1.2 Weather & Air Quality data from DuckDB."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.core.settings import get_settings
from app.db.duckdb_client import duckdb_connection
from app.schemas.ingestion import (
    DomainSummaryResponse,
    ItemsResponse,
    ObservationsPageResponse,
)
from urbanpulse.ingestion.storage import load_ingestion_runs, load_quality_reports

router = APIRouter(prefix="/api/v1", tags=["ingestion"])


def _validate_date_range(start_date: str | None, end_date: str | None) -> None:
    parsed_start: date | None = None
    parsed_end: date | None = None
    if start_date is not None:
        try:
            parsed_start = date.fromisoformat(start_date)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid start_date '{start_date}'. Expected ISO format YYYY-MM-DD.",
            ) from exc
    if end_date is not None:
        try:
            parsed_end = date.fromisoformat(end_date)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid end_date '{end_date}'. Expected ISO format YYYY-MM-DD.",
            ) from exc
    if parsed_start and parsed_end and parsed_start > parsed_end:
        raise HTTPException(
            status_code=400,
            detail=f"start_date ({start_date}) must not be after end_date ({end_date}).",
        )


def _view_exists(view_name: str) -> bool:
    settings = get_settings()
    try:
        with duckdb_connection(settings, read_only=True) as con:
            rows = con.execute(
                "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = ?",
                [view_name],
            ).fetchall()
            return bool(rows and rows[0][0] > 0)
    except Exception:
        return False


def _serialize_rows(columns: list[str], raw_rows: list[tuple[Any, ...]]) -> list[dict[str, Any]]:
    serialized: list[dict[str, Any]] = []
    for raw in raw_rows:
        item: dict[str, Any] = {}
        for col, val in zip(columns, raw, strict=False):
            if hasattr(val, "isoformat"):
                item[col] = val.isoformat()
            else:
                item[col] = val
        serialized.append(item)
    return serialized


@router.get("/weather/summary", response_model=DomainSummaryResponse)
def weather_summary() -> DomainSummaryResponse:
    settings = get_settings()
    if not _view_exists("v_weather_observations"):
        return DomainSummaryResponse(
            domain="weather",
            city_id=settings.default_city,
            available=False,
            message="No ingested weather observations found. Run ingest-weather first.",
        )

    with duckdb_connection(settings) as con:
        stats = con.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN data_quality_status = 'VALID' THEN 1 ELSE 0 END) AS valid_cnt,
                SUM(CASE WHEN data_quality_status = 'WARNING' THEN 1 ELSE 0 END) AS warn_cnt,
                SUM(CASE WHEN data_quality_status = 'INVALID' THEN 1 ELSE 0 END) AS inv_cnt,
                MIN(observed_at_utc) AS min_ts,
                MAX(observed_at_utc) AS max_ts
            FROM v_weather_observations
            """
        ).fetchone()
        params = [
            str(r[0])
            for r in con.execute(
                "SELECT DISTINCT parameter FROM v_weather_observations ORDER BY parameter"
            ).fetchall()
        ]
    assert stats is not None
    return DomainSummaryResponse(
        domain="weather",
        city_id=settings.default_city,
        available=True,
        record_count=int(stats[0] or 0),
        valid_count=int(stats[1] or 0),
        warning_count=int(stats[2] or 0),
        invalid_count=int(stats[3] or 0),
        coverage_start_utc=stats[4].isoformat() if hasattr(stats[4], "isoformat") else stats[4],
        coverage_end_utc=stats[5].isoformat() if hasattr(stats[5], "isoformat") else stats[5],
        parameters=params,
    )


@router.get("/weather/observations", response_model=ObservationsPageResponse)
def weather_observations(
    parameter: str | None = Query(default=None),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=500),
) -> ObservationsPageResponse:
    _validate_date_range(start_date, end_date)
    settings = get_settings()
    if not _view_exists("v_weather_observations"):
        return ObservationsPageResponse(domain="weather", total=0, offset=offset, limit=limit, rows=[])

    clauses: list[str] = []
    params: list[Any] = []
    if parameter:
        clauses.append("LOWER(parameter) = LOWER(?)")
        params.append(parameter)
    if start_date:
        clauses.append("observed_at_utc >= CAST(? AS TIMESTAMPTZ)")
        params.append(f"{start_date}T00:00:00Z")
    if end_date:
        clauses.append("observed_at_utc <= CAST(? AS TIMESTAMPTZ)")
        params.append(f"{end_date}T23:59:59Z")

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with duckdb_connection(settings) as con:
        total_row = con.execute(
            f"SELECT COUNT(*) FROM v_weather_observations {where_sql}", params
        ).fetchone()
        total = int(total_row[0]) if total_row else 0
        cursor = con.execute(
            f"""
            SELECT * FROM v_weather_observations
            {where_sql}
            ORDER BY observed_at_utc ASC, parameter ASC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        )
        cols = [d[0] for d in cursor.description or []]
        rows = _serialize_rows(cols, cursor.fetchall())
    return ObservationsPageResponse(domain="weather", total=total, offset=offset, limit=limit, rows=rows)


@router.get("/air-quality/summary", response_model=DomainSummaryResponse)
def air_quality_summary() -> DomainSummaryResponse:
    settings = get_settings()
    if not _view_exists("v_air_quality_observations"):
        return DomainSummaryResponse(
            domain="air_quality",
            city_id=settings.default_city,
            available=False,
            message=(
                "No ingested OpenAQ v3 air quality observations found. "
                "Configure OPENAQ_API_KEY in .env and run ingest-air-quality."
            ),
        )

    with duckdb_connection(settings) as con:
        stats = con.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN data_quality_status = 'VALID' THEN 1 ELSE 0 END) AS valid_cnt,
                SUM(CASE WHEN data_quality_status = 'WARNING' THEN 1 ELSE 0 END) AS warn_cnt,
                SUM(CASE WHEN data_quality_status = 'INVALID' THEN 1 ELSE 0 END) AS inv_cnt,
                MIN(observed_at_utc) AS min_ts,
                MAX(observed_at_utc) AS max_ts,
                COUNT(DISTINCT station_id) AS stations_cnt
            FROM v_air_quality_observations
            """
        ).fetchone()
        params = [
            str(r[0])
            for r in con.execute(
                "SELECT DISTINCT parameter FROM v_air_quality_observations ORDER BY parameter"
            ).fetchall()
        ]
    assert stats is not None
    return DomainSummaryResponse(
        domain="air_quality",
        city_id=settings.default_city,
        available=True,
        record_count=int(stats[0] or 0),
        valid_count=int(stats[1] or 0),
        warning_count=int(stats[2] or 0),
        invalid_count=int(stats[3] or 0),
        coverage_start_utc=stats[4].isoformat() if hasattr(stats[4], "isoformat") else stats[4],
        coverage_end_utc=stats[5].isoformat() if hasattr(stats[5], "isoformat") else stats[5],
        stations_count=int(stats[6] or 0),
        parameters=params,
    )


@router.get("/air-quality/observations", response_model=ObservationsPageResponse)
def air_quality_observations(
    station_id: int | None = Query(default=None),
    pollutant: str | None = Query(default=None),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=500),
) -> ObservationsPageResponse:
    _validate_date_range(start_date, end_date)
    settings = get_settings()
    if not _view_exists("v_air_quality_observations"):
        return ObservationsPageResponse(
            domain="air_quality", total=0, offset=offset, limit=limit, rows=[]
        )

    clauses: list[str] = []
    params: list[Any] = []
    if station_id is not None:
        clauses.append("station_id = ?")
        params.append(station_id)
    if pollutant:
        clauses.append("LOWER(parameter) = LOWER(?)")
        params.append(pollutant)
    if start_date:
        clauses.append("observed_at_utc >= CAST(? AS TIMESTAMPTZ)")
        params.append(f"{start_date}T00:00:00Z")
    if end_date:
        clauses.append("observed_at_utc <= CAST(? AS TIMESTAMPTZ)")
        params.append(f"{end_date}T23:59:59Z")

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with duckdb_connection(settings) as con:
        total_row = con.execute(
            f"SELECT COUNT(*) FROM v_air_quality_observations {where_sql}", params
        ).fetchone()
        total = int(total_row[0]) if total_row else 0
        cursor = con.execute(
            f"""
            SELECT * FROM v_air_quality_observations
            {where_sql}
            ORDER BY observed_at_utc ASC, parameter ASC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        )
        cols = [d[0] for d in cursor.description or []]
        rows = _serialize_rows(cols, cursor.fetchall())
    return ObservationsPageResponse(
        domain="air_quality", total=total, offset=offset, limit=limit, rows=rows
    )


@router.get("/air-quality/stations", response_model=ItemsResponse)
def air_quality_stations() -> ItemsResponse:
    settings = get_settings()
    if not _view_exists("v_air_quality_stations"):
        return ItemsResponse(
            count=0,
            items=[],
            message="No OpenAQ stations discovered yet. Set OPENAQ_API_KEY and run discover-stations.",
        )
    with duckdb_connection(settings) as con:
        cursor = con.execute("SELECT * FROM v_air_quality_stations ORDER BY station_id ASC")
        cols = [d[0] for d in cursor.description or []]
        items = _serialize_rows(cols, cursor.fetchall())
    return ItemsResponse(count=len(items), items=items)


@router.get("/air-quality/sensors", response_model=ItemsResponse)
def air_quality_sensors(station_id: int | None = Query(default=None)) -> ItemsResponse:
    settings = get_settings()
    if not _view_exists("v_air_quality_sensors"):
        return ItemsResponse(
            count=0,
            items=[],
            message="No OpenAQ sensors discovered yet. Set OPENAQ_API_KEY and run discover-sensors.",
        )
    with duckdb_connection(settings) as con:
        if station_id is not None:
            cursor = con.execute(
                "SELECT * FROM v_air_quality_sensors WHERE station_id = ? ORDER BY sensor_id ASC",
                [station_id],
            )
        else:
            cursor = con.execute("SELECT * FROM v_air_quality_sensors ORDER BY sensor_id ASC")
        cols = [d[0] for d in cursor.description or []]
        items = _serialize_rows(cols, cursor.fetchall())
    return ItemsResponse(count=len(items), items=items)


@router.get("/ingestion/runs", response_model=ItemsResponse)
def ingestion_runs(limit: int = Query(default=50, ge=1, le=200)) -> ItemsResponse:
    runs = load_ingestion_runs(limit=limit)
    return ItemsResponse(count=len(runs), items=runs)


@router.get("/ingestion/quality", response_model=ItemsResponse)
def ingestion_quality() -> ItemsResponse:
    reports = load_quality_reports()
    return ItemsResponse(count=len(reports), items=reports)
