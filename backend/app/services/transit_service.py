"""Service layer for Module 7.5 — Transit Demand Forecasting API."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import duckdb
import joblib
import numpy as np
import pandas as pd

from app.schemas.transit import (
    TransitCitiesResponse,
    TransitCityDatasetInfo,
    TransitExplainMetadataResponse,
    TransitExplainResponse,
    TransitFeatureContribution,
    TransitForecastRequest,
    TransitForecastResponse,
    TransitForecastSeriesPoint,
    TransitGlobalImportanceHorizon,
    TransitGlobalImportanceItem,
    TransitGlobalImportanceResponse,
    TransitKolkataInfrastructureResponse,
    TransitKolkataWardSummary,
    TransitLimitationsResponse,
    TransitModelPerformanceRow,
    TransitModelsResponse,
    TransitObservationPoint,
    TransitObservationsResponse,
    TransitStationItem,
    TransitStationsResponse,
)
from urbanpulse.common.config import get_paths
from urbanpulse.geospatial.storage import sha256_file
from urbanpulse.transit.explainability import XAI_LIMITATIONS, explain_local_prediction
from urbanpulse.transit.features import FORECAST_HORIZONS
from urbanpulse.transit.modelling import ALL_MODEL_FEATURES, prepare_horizon_matrix

SUPPORTED_HORIZONS: tuple[int, ...] = FORECAST_HORIZONS
DST_GAP_TIMESTAMP = "2026-11-01T05:00:00+00:00"
DST_LIMITATION_TEXT = (
    "DST_FALLBACK_UPSTREAM_COLLAPSED: Upstream NYC MTA and ERA5 sources collapse the "
    "November 1, 2026 fall-back hour; 2026-11-01T05:00:00Z is preserved as an explicit gap "
    "(8,759 total UTC hours) without interpolation or fabrication."
)
NYC_BENCHMARK_DISCLAIMER = (
    "NYC MTA hourly subway ridership is used as a demand-forecasting benchmark (386-station >=95% "
    "coverage cohort). Predictions do NOT represent Kolkata passenger demand."
)

_MODEL_CACHE: dict[tuple[str, int, str], dict[str, Any]] = {}
_EXPLAIN_CACHE: dict[tuple[str, int, str, str], TransitExplainResponse] = {}


def clear_model_cache() -> None:
    """Clear in-memory verified model and explanation caches (used in tests)."""
    _MODEL_CACHE.clear()
    _EXPLAIN_CACHE.clear()
    _load_evaluation_report.cache_clear()
    _load_model_registry.cache_clear()
    _load_global_xai_report.cache_clear()


def _transit_paths(root: Path | None = None) -> dict[str, Path]:
    paths = get_paths(root)
    return {
        "curated": paths.data_curated / "transit",
        "models": paths.root / "artifacts" / "models" / "transit",
        "reports": paths.root / "artifacts" / "reports" / "transit",
    }


def _escape_pq(path: Path) -> str:
    return str(path.resolve()).replace("'", "''")


@lru_cache(maxsize=4)
def _load_evaluation_report(report_path_str: str) -> dict[str, Any]:
    path = Path(report_path_str)
    if not path.exists():
        raise FileNotFoundError("M7.4 evaluation report is unavailable.")
    return dict(json.loads(path.read_text(encoding="utf-8")))


@lru_cache(maxsize=4)
def _load_model_registry(registry_path_str: str) -> dict[str, Any]:
    path = Path(registry_path_str)
    if not path.exists():
        raise FileNotFoundError("M7.4 model registry is unavailable.")
    return dict(json.loads(path.read_text(encoding="utf-8")))


@lru_cache(maxsize=4)
def _load_global_xai_report(xai_path_str: str) -> dict[str, Any]:
    path = Path(xai_path_str)
    if not path.exists():
        raise FileNotFoundError("M8.2 global XAI importance report is unavailable.")
    return dict(json.loads(path.read_text(encoding="utf-8")))


def load_verified_model(
    model_name: str,
    horizon_hours: int,
    *,
    root: Path | None = None,
) -> tuple[dict[str, Any], str]:
    """Verify SHA-256 against model_registry.json before loading and caching a .joblib bundle."""
    if horizon_hours not in SUPPORTED_HORIZONS:
        raise ValueError(f"Unsupported horizon_hours={horizon_hours}. Supported: {list(SUPPORTED_HORIZONS)}.")

    dirs = _transit_paths(root)
    registry_path = dirs["models"] / "model_registry.json"
    registry = _load_model_registry(str(registry_path.resolve()))
    matches = [
        m
        for m in registry.get("models", [])
        if m.get("model") == model_name and int(m.get("horizon_hours", -1)) == horizon_hours
    ]
    if not matches:
        raise KeyError(f"No registered model for model={model_name!r}, horizon_hours={horizon_hours}.")

    entry = matches[0]
    expected_sha = str(entry["sha256"])
    artifact_path = dirs["models"] / str(entry["artifact_path"])
    if not artifact_path.exists():
        raise FileNotFoundError(f"Persisted model artifact missing for {model_name} h={horizon_hours}.")

    cache_key = (model_name, horizon_hours, expected_sha)
    if cache_key in _MODEL_CACHE:
        return _MODEL_CACHE[cache_key], expected_sha

    actual_sha = sha256_file(artifact_path)
    if actual_sha != expected_sha:
        raise RuntimeError(
            f"Corrupted model artifact detected for {model_name} h={horizon_hours}: SHA-256 mismatch."
        )

    bundle = joblib.load(artifact_path)
    if (
        not isinstance(bundle, dict)
        or "estimator" not in bundle
        or "encoders" not in bundle
        or tuple(bundle.get("feature_names", ())) != ALL_MODEL_FEATURES
    ):
        raise RuntimeError(f"Invalid model bundle structure or feature ordering for {model_name} h={horizon_hours}.")

    _MODEL_CACHE[cache_key] = bundle
    return bundle, expected_sha


def get_cities(*, root: Path | None = None) -> TransitCitiesResponse:
    dirs = _transit_paths(root)
    aligned_pq = dirs["curated"] / "nyc_mta_ridership_weather_aligned.parquet"
    kolkata_pq = dirs["curated"] / "kolkata_transit_stops.parquet"
    if not aligned_pq.exists():
        raise FileNotFoundError("NYC MTA transit dataset is unavailable.")

    con = duckdb.connect(":memory:")
    try:
        nyc_stats = con.execute(
            f"""
            SELECT
                COUNT(DISTINCT station_complex_id) AS stations,
                MIN(timestamp_utc)::VARCHAR AS min_ts,
                MAX(timestamp_utc)::VARCHAR AS max_ts
            FROM read_parquet('{_escape_pq(aligned_pq)}')
            """
        ).fetchone()
        kolkata_stops = 0
        if kolkata_pq.exists():
            row = con.execute(f"SELECT COUNT(*) FROM read_parquet('{_escape_pq(kolkata_pq)}')").fetchone()
            kolkata_stops = int(row[0]) if row else 0
    finally:
        con.close()

    nyc_info = TransitCityDatasetInfo(
        city="New York City",
        dataset_id="nyc_mta_hourly_ridership",
        role="demand_forecasting_benchmark",
        forecasting_supported=True,
        station_or_stop_count=386 if nyc_stats else 0,
        time_range_utc=f"{nyc_stats[1]} to {nyc_stats[2]}" if nyc_stats else None,
        coverage_note="386-station primary cohort (>=95% hourly coverage across 8,759 UTC hours; 428 total complexes ingested).",
        source="NY State Open Data / MTA Subway Hourly Ridership + Open-Meteo ERA5",
        limitations=[
            NYC_BENCHMARK_DISCLAIMER,
            DST_LIMITATION_TEXT,
        ],
    )
    kolkata_info = TransitCityDatasetInfo(
        city="Kolkata",
        dataset_id="kolkata_gtfs_static_infrastructure",
        role="static_infrastructure_only",
        forecasting_supported=False,
        station_or_stop_count=kolkata_stops,
        time_range_utc=None,
        coverage_note="Static GTFS stop and ward topology only; no observed passenger ridership time series available.",
        source="WBTC / Kolkata GTFS Static Feed",
        limitations=[
            "Demand forecasting is NOT supported for Kolkata because historical passenger/ridership observations are unavailable.",
            "Static GTFS stop counts reflect transit supply topology only, not observed demand.",
        ],
    )
    return TransitCitiesResponse(
        cities=[nyc_info, kolkata_info],
        kolkata_forecasting_supported=False,
        nyc_benchmark_disclaimer=NYC_BENCHMARK_DISCLAIMER,
    )


def get_stations(
    *,
    borough: str | None = None,
    search: str | None = None,
    offset: int = 0,
    limit: int = 500,
    root: Path | None = None,
) -> TransitStationsResponse:
    dirs = _transit_paths(root)
    test_pq = dirs["curated"] / "nyc_mta_features_test.parquet"
    aligned_pq = dirs["curated"] / "nyc_mta_ridership_weather_aligned.parquet"
    if not test_pq.exists() or not aligned_pq.exists():
        raise FileNotFoundError("NYC MTA station feature datasets are unavailable.")

    con = duckdb.connect(":memory:")
    try:
        boroughs_rows = con.execute(
            f"SELECT DISTINCT borough FROM read_parquet('{_escape_pq(test_pq)}') WHERE borough IS NOT NULL ORDER BY borough"
        ).fetchall()
        boroughs = [str(r[0]) for r in boroughs_rows]

        clauses: list[str] = []
        params: list[Any] = []
        if borough:
            clauses.append("LOWER(t.borough) = LOWER(?)")
            params.append(borough.strip())
        if search:
            clauses.append("(LOWER(t.station_complex) LIKE LOWER(?) OR LOWER(t.station_complex_id) LIKE LOWER(?))")
            pat = f"%{search.strip()}%"
            params.extend([pat, pat])
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        base_sql = f"""
            WITH cohort AS (
                SELECT DISTINCT station_complex_id
                FROM read_parquet('{_escape_pq(test_pq)}')
            ),
            stats AS (
                SELECT
                    a.station_complex_id,
                    ANY_VALUE(a.station_complex) AS station_complex,
                    ANY_VALUE(a.borough) AS borough,
                    ANY_VALUE(a.latitude) AS latitude,
                    ANY_VALUE(a.longitude) AS longitude,
                    COUNT(a.ridership) AS obs_count,
                    ROUND(100.0 * COUNT(a.ridership) / 8759.0, 2) AS coverage_pct,
                    ROUND(AVG(a.ridership), 2) AS mean_ridership
                FROM read_parquet('{_escape_pq(aligned_pq)}') a
                INNER JOIN cohort c ON a.station_complex_id = c.station_complex_id
                GROUP BY a.station_complex_id
            )
            SELECT t.* FROM stats t
            {where_sql}
        """
        total_row = con.execute(f"SELECT COUNT(*) FROM ({base_sql})", params).fetchone()
        total = int(total_row[0]) if total_row else 0
        rows = con.execute(
            f"{base_sql} ORDER BY t.borough, t.station_complex LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
    finally:
        con.close()

    stations = [
        TransitStationItem(
            station_complex_id=str(r[0]),
            station_complex=str(r[1]),
            borough=str(r[2]),
            latitude=float(r[3]),
            longitude=float(r[4]),
            observation_count=int(r[5]),
            coverage_pct=float(r[6]),
            mean_ridership=float(r[7]) if r[7] is not None else None,
        )
        for r in rows
    ]
    return TransitStationsResponse(
        city="New York City (Benchmark)",
        total=total,
        boroughs=boroughs,
        stations=stations,
    )


def get_observations(
    *,
    station_complex_id: str,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 168,
    root: Path | None = None,
) -> TransitObservationsResponse:
    dirs = _transit_paths(root)
    test_pq = dirs["curated"] / "nyc_mta_features_test.parquet"
    aligned_pq = dirs["curated"] / "nyc_mta_ridership_weather_aligned.parquet"
    if not test_pq.exists() or not aligned_pq.exists():
        raise FileNotFoundError("NYC MTA observation datasets are unavailable.")

    con = duckdb.connect(":memory:")
    try:
        exists_row = con.execute(
            f"""
            SELECT station_complex_id, ANY_VALUE(station_complex), ANY_VALUE(borough)
            FROM read_parquet('{_escape_pq(test_pq)}')
            WHERE station_complex_id = ?
            GROUP BY station_complex_id
            """,
            [station_complex_id.strip()],
        ).fetchone()
        if exists_row is None:
            raise KeyError(f"Unknown or non-cohort station_complex_id={station_complex_id!r}.")

        clauses = ["station_complex_id = ?"]
        params: list[Any] = [station_complex_id.strip()]
        if start_date:
            clauses.append("timestamp_utc >= CAST(? AS TIMESTAMPTZ)")
            params.append(start_date)
        if end_date:
            clauses.append("timestamp_utc <= CAST(? AS TIMESTAMPTZ)")
            params.append(end_date)
        where_sql = " AND ".join(clauses)

        total_row = con.execute(
            f"SELECT COUNT(*) FROM read_parquet('{_escape_pq(aligned_pq)}') WHERE {where_sql}",
            params,
        ).fetchone()
        total_available = int(total_row[0]) if total_row else 0

        rows = con.execute(
            f"""
            SELECT
                timestamp_utc::VARCHAR,
                timestamp_local::VARCHAR,
                ridership,
                transfers,
                is_missing_ridership,
                temperature_2m,
                precipitation
            FROM (
                SELECT * FROM read_parquet('{_escape_pq(aligned_pq)}')
                WHERE {where_sql}
                ORDER BY timestamp_utc DESC
                LIMIT ?
            ) sub
            ORDER BY timestamp_utc ASC
            """,
            [*params, limit],
        ).fetchall()
    finally:
        con.close()

    obs = [
        TransitObservationPoint(
            timestamp_utc=str(r[0]),
            timestamp_local=str(r[1]),
            ridership=None if r[2] is None or pd.isna(r[2]) else float(r[2]),
            transfers=None if r[3] is None or pd.isna(r[3]) else float(r[3]),
            is_missing_ridership=bool(r[4]) or r[2] is None,
            temperature_2m=None if r[5] is None or pd.isna(r[5]) else float(r[5]),
            precipitation=None if r[6] is None or pd.isna(r[6]) else float(r[6]),
        )
        for r in rows
    ]
    return TransitObservationsResponse(
        station_complex_id=str(exists_row[0]),
        station_complex=str(exists_row[1]),
        borough=str(exists_row[2]),
        unit="passengers/hour",
        city="New York City (Benchmark)",
        total_available=total_available,
        observations=obs,
        dst_gap_note=DST_LIMITATION_TEXT,
    )


def generate_forecast(
    request: TransitForecastRequest,
    *,
    root: Path | None = None,
) -> TransitForecastResponse:
    if request.horizon_hours not in SUPPORTED_HORIZONS:
        raise ValueError(
            f"Unsupported horizon_hours={request.horizon_hours}. Supported: {list(SUPPORTED_HORIZONS)}."
        )

    dirs = _transit_paths(root)
    test_pq = dirs["curated"] / "nyc_mta_features_test.parquet"
    val_pq = dirs["curated"] / "nyc_mta_features_val.parquet"
    aligned_pq = dirs["curated"] / "nyc_mta_ridership_weather_aligned.parquet"
    if not test_pq.exists() or not aligned_pq.exists():
        raise FileNotFoundError("NYC MTA feature datasets are unavailable.")

    report = _load_evaluation_report(str((dirs["reports"] / "m7_4_evaluation_report.json").resolve()))
    selected_models = report["selected_models"]

    sid = request.station_complex_id.strip()
    con = duckdb.connect(":memory:")
    try:
        station_row = con.execute(
            f"""
            SELECT station_complex_id, ANY_VALUE(station_complex), ANY_VALUE(borough)
            FROM read_parquet('{_escape_pq(test_pq)}')
            WHERE station_complex_id = ?
            GROUP BY station_complex_id
            """,
            [sid],
        ).fetchone()
        if station_row is None:
            raise KeyError(f"Unknown or non-cohort station_complex_id={sid!r}.")

        if request.origin_timestamp_utc:
            origin_ts = pd.Timestamp(request.origin_timestamp_utc)
            if origin_ts.tzinfo is None:
                origin_ts = origin_ts.tz_localize("UTC")
            else:
                origin_ts = origin_ts.tz_convert("UTC")
            origin_df = con.execute(
                f"""
                SELECT * FROM read_parquet('{_escape_pq(test_pq)}')
                WHERE station_complex_id = ? AND timestamp_utc = ?
                UNION ALL
                SELECT * FROM read_parquet('{_escape_pq(val_pq)}')
                WHERE station_complex_id = ? AND timestamp_utc = ?
                LIMIT 1
                """,
                [sid, origin_ts.to_pydatetime(), sid, origin_ts.to_pydatetime()],
            ).df()
        else:
            origin_df = con.execute(
                f"""
                SELECT * FROM read_parquet('{_escape_pq(test_pq)}')
                WHERE station_complex_id = ?
                  AND ridership IS NOT NULL
                  AND target_{request.horizon_hours}h IS NOT NULL
                ORDER BY timestamp_utc DESC
                LIMIT 1
                """,
                [sid],
            ).df()

        if origin_df.empty:
            raise ValueError(
                "Selected origin timestamp is unavailable or falls on the collapsed 2026-11-01T05:00:00Z DST gap."
            )

        origin_ts_val = pd.to_datetime(origin_df["timestamp_utc"].iloc[0], utc=True)
        if pd.isna(origin_df["ridership"].iloc[0]):
            raise ValueError(
                f"Observation at origin {origin_ts_val.isoformat()} is missing; refusing to fabricate or zero-fill."
            )

        hist_start = origin_ts_val - pd.Timedelta(hours=168)
        hist_df = con.execute(
            f"""
            SELECT station_complex_id, timestamp_utc, timestamp_local, ridership, transfers,
                   is_missing_ridership, temperature_2m, precipitation
            FROM read_parquet('{_escape_pq(aligned_pq)}')
            WHERE station_complex_id = ?
              AND timestamp_utc >= ?
              AND timestamp_utc <= ?
            ORDER BY timestamp_utc ASC
            """,
            [sid, hist_start.to_pydatetime(), origin_ts_val.to_pydatetime()],
        ).df()

        # Fetch actual future values (<= max test timestamp) if available for backtest comparison
        max_future_ts = origin_ts_val + pd.Timedelta(hours=24)
        actual_rows = con.execute(
            f"""
            SELECT timestamp_utc, ridership
            FROM read_parquet('{_escape_pq(aligned_pq)}')
            WHERE station_complex_id = ?
              AND timestamp_utc > ?
              AND timestamp_utc <= ?
            """,
            [sid, origin_ts_val.to_pydatetime(), max_future_ts.to_pydatetime()],
        ).fetchall()
    finally:
        con.close()

    actual_lookup = {
        pd.to_datetime(r[0], utc=True).isoformat(): (None if r[1] is None or pd.isna(r[1]) else float(r[1]))
        for r in actual_rows
    }
    hist_for_anchors = hist_df[["station_complex_id", "timestamp_utc", "ridership"]].copy()

    multi_horizon: list[TransitForecastSeriesPoint] = []
    requested_pred = 0.0
    requested_actual: float | None = None
    requested_model_name = ""
    requested_sha = ""
    missing_feature_cols: set[str] = set()

    for h in SUPPORTED_HORIZONS:
        sel_model = str(selected_models[f"{h}h"]["selected_model"])
        bundle, sha = load_verified_model(sel_model, h, root=root)
        x_mat = prepare_horizon_matrix(
            origin_df,
            h,
            bundle["encoders"],
            history_df=hist_for_anchors,
        )
        for col in x_mat.columns:
            if pd.isna(x_mat[col].iloc[0]):
                missing_feature_cols.add(str(col))

        pred_val = round(float(np.clip(bundle["estimator"].predict(x_mat), 0.0, None)[0]), 2)
        target_ts = (origin_ts_val + pd.Timedelta(hours=h)).isoformat()
        actual_val = actual_lookup.get(target_ts)
        s24 = x_mat["seasonal_anchor_24h"].iloc[0]
        s168 = x_mat["seasonal_anchor_168h"].iloc[0]
        pers = origin_df["ridership"].iloc[0]

        multi_horizon.append(
            TransitForecastSeriesPoint(
                horizon_hours=h,
                target_timestamp_utc=target_ts,
                predicted_ridership=pred_val,
                actual_ridership=actual_val,
                persistence_baseline=None if pd.isna(pers) else round(float(pers), 2),
                seasonal_naive_24h=None if pd.isna(s24) else round(float(s24), 2),
                seasonal_naive_168h=None if pd.isna(s168) else round(float(s168), 2),
                model_used=sel_model,
            )
        )
        if h == request.horizon_hours:
            requested_pred = pred_val
            requested_actual = actual_val
            requested_model_name = sel_model
            requested_sha = sha

    # Last 48 hours <= origin_ts for chart context
    cutoff_48 = origin_ts_val - pd.Timedelta(hours=48)
    hist_48 = hist_df[pd.to_datetime(hist_df["timestamp_utc"], utc=True) >= cutoff_48]
    history_window = [
        TransitObservationPoint(
            timestamp_utc=pd.to_datetime(r["timestamp_utc"], utc=True).isoformat(),
            timestamp_local=str(r["timestamp_local"]),
            ridership=None if pd.isna(r["ridership"]) else float(r["ridership"]),
            transfers=None if pd.isna(r["transfers"]) else float(r["transfers"]),
            is_missing_ridership=bool(r["is_missing_ridership"]) or pd.isna(r["ridership"]),
            temperature_2m=None if pd.isna(r["temperature_2m"]) else float(r["temperature_2m"]),
            precipitation=None if pd.isna(r["precipitation"]) else float(r["precipitation"]),
        )
        for _, r in hist_48.iterrows()
    ]

    missing_note = (
        f"Preserved NaN (not zero-filled) for causal features missing at origin: {sorted(missing_feature_cols)}."
        if missing_feature_cols
        else None
    )

    return TransitForecastResponse(
        city="New York City (Benchmark)",
        benchmark_disclaimer=NYC_BENCHMARK_DISCLAIMER,
        station_complex_id=str(station_row[0]),
        station_complex=str(station_row[1]),
        borough=str(station_row[2]),
        origin_timestamp_utc=origin_ts_val.isoformat(),
        requested_horizon_hours=request.horizon_hours,
        unit="passengers/hour",
        predicted_ridership=requested_pred,
        actual_ridership=requested_actual,
        selected_model=requested_model_name,
        artifact_sha256=requested_sha,
        multi_horizon_forecasts=multi_horizon,
        history_window=history_window,
        missing_features_note=missing_note,
        dst_limitation=DST_LIMITATION_TEXT,
    )


def get_models_summary(*, root: Path | None = None) -> TransitModelsResponse:
    dirs = _transit_paths(root)
    report = _load_evaluation_report(str((dirs["reports"] / "m7_4_evaluation_report.json").resolve()))
    registry = _load_model_registry(str((dirs["models"] / "model_registry.json").resolve()))

    val_map = {(r["horizon_hours"], r["model"]): r for r in report["validation_results"]}
    perf_rows: list[TransitModelPerformanceRow] = []
    for tr_row in report["test_results"]:
        vr = val_map[(tr_row["horizon_hours"], tr_row["model"])]
        perf_rows.append(
            TransitModelPerformanceRow(
                horizon_hours=int(tr_row["horizon_hours"]),
                model=str(tr_row["model"]),
                kind=tr_row["kind"],
                selected_on_val=bool(tr_row["selected_on_val"]),
                n_val_samples=int(vr["n_samples"]),
                val_mae=float(vr["mae"]),
                val_rmse=float(vr["rmse"]),
                val_r2=float(vr["r2"]),
                n_test_samples=int(tr_row["n_samples"]),
                test_mae=float(tr_row["mae"]),
                test_rmse=float(tr_row["rmse"]),
                test_r2=float(tr_row["r2"]),
            )
        )

    return TransitModelsResponse(
        benchmark_scope=str(report["benchmark_scope"]),
        random_seed=int(report["random_seed"]),
        feature_count=int(report["feature_count"]),
        selected_models=dict(report["selected_models"]),
        performance_table=perf_rows,
        station_test_summaries=dict(report["station_test_summaries"]),
        model_registry=list(registry["models"]),
    )


def get_kolkata_infrastructure(*, root: Path | None = None) -> TransitKolkataInfrastructureResponse:
    dirs = _transit_paths(root)
    stops_pq = dirs["curated"] / "kolkata_transit_stops.parquet"
    ward_pq = dirs["curated"] / "kolkata_transit_ward_summary.parquet"
    if not stops_pq.exists() or not ward_pq.exists():
        raise FileNotFoundError("Kolkata GTFS static transit datasets are unavailable.")

    con = duckdb.connect(":memory:")
    try:
        stop_row = con.execute(f"SELECT COUNT(*) FROM read_parquet('{_escape_pq(stops_pq)}')").fetchone()
        stop_count = int(stop_row[0]) if stop_row else 0
        ward_cols_info = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{_escape_pq(ward_pq)}')").fetchall()
        ward_cols = {str(r[0]) for r in ward_cols_info}
        ward_count_row = con.execute(f"SELECT COUNT(*) FROM read_parquet('{_escape_pq(ward_pq)}')").fetchone()
        ward_count = int(ward_count_row[0]) if ward_count_row else 0

        ward_id_col = "ward_no" if "ward_no" in ward_cols else ("ward_id" if "ward_id" in ward_cols else list(ward_cols)[0])
        if "total_transit_stops" in ward_cols:
            stop_col = "total_transit_stops"
        elif "stop_count" in ward_cols:
            stop_col = "stop_count"
        else:
            stop_col = "gtfs_stop_count"
        ward_name_expr = "ward_name" if "ward_name" in ward_cols else "NULL"
        route_expr = "route_count" if "route_count" in ward_cols else "NULL"
        rows = con.execute(
            f"""
            SELECT CAST({ward_id_col} AS VARCHAR), {ward_name_expr}, CAST({stop_col} AS INTEGER), {route_expr}
            FROM read_parquet('{_escape_pq(ward_pq)}')
            ORDER BY {stop_col} DESC
            LIMIT 15
            """
        ).fetchall()
    finally:
        con.close()

    wards = [
        TransitKolkataWardSummary(
            ward_no=str(r[0]),
            ward_name=str(r[1]) if r[1] is not None else None,
            stop_count=int(r[2]),
            route_count=int(r[3]) if r[3] is not None else None,
        )
        for r in rows
    ]
    return TransitKolkataInfrastructureResponse(
        city="Kolkata",
        forecasting_supported=False,
        reason=(
            "Kolkata transit data consists solely of static GTFS stops and ward-level infrastructure topology. "
            "No historical ridership or passenger demand observations exist; demand forecasting is unsupported."
        ),
        stop_count=stop_count,
        ward_count=ward_count,
        ward_summaries=wards,
        source_provenance="WBTC / Kolkata GTFS Static Feed (M7.2)",
    )


def get_limitations(*, root: Path | None = None) -> TransitLimitationsResponse:
    dirs = _transit_paths(root)
    manifest_path = dirs["curated"] / "feature_manifest.json"
    coverage: dict[str, Any] = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        coverage = {
            "primary_cohort_stations": manifest.get("primary_cohort_stations"),
            "excluded_lower_coverage_stations": manifest.get("excluded_lower_coverage_stations"),
            "splits": manifest.get("splits"),
        }

    return TransitLimitationsResponse(
        benchmark_scope=NYC_BENCHMARK_DISCLAIMER,
        dst_limitation=DST_LIMITATION_TEXT,
        kolkata_limitation=(
            "Kolkata GTFS provides static stop/ward infrastructure only. Do not interpret NYC MTA forecasts "
            "as Kolkata passenger demand."
        ),
        statistical_limitations=[
            "Aggregate RMSE (124.09-191.63 on test) is heavily weighted by high-volume Manhattan hubs compared to unweighted station mean RMSE (77.09-116.26).",
            "Pooled R2 (0.9470-0.9780) reflects both temporal accuracy and cross-station volume variance across 386 heterogeneous stations.",
            "At h=12h, 348/386 stations beat seasonal_naive_168h on MAE (383/386 on RMSE).",
        ],
        data_coverage=coverage,
    )


def explain_forecast(
    request: TransitForecastRequest,
    *,
    root: Path | None = None,
) -> TransitExplainResponse:
    """Generate deterministic, SHA-256-verified local feature attributions for a station forecast."""
    if request.horizon_hours not in SUPPORTED_HORIZONS:
        raise ValueError(
            f"Unsupported horizon_hours={request.horizon_hours}. Supported: {list(SUPPORTED_HORIZONS)}."
        )

    dirs = _transit_paths(root)
    test_pq = dirs["curated"] / "nyc_mta_features_test.parquet"
    val_pq = dirs["curated"] / "nyc_mta_features_val.parquet"
    aligned_pq = dirs["curated"] / "nyc_mta_ridership_weather_aligned.parquet"
    if not test_pq.exists() or not aligned_pq.exists():
        raise FileNotFoundError("NYC MTA feature datasets are unavailable.")

    report = _load_evaluation_report(str((dirs["reports"] / "m7_4_evaluation_report.json").resolve()))
    sel_model = str(report["selected_models"][f"{request.horizon_hours}h"]["selected_model"])
    bundle, sha = load_verified_model(sel_model, request.horizon_hours, root=root)

    sid = request.station_complex_id.strip()
    con = duckdb.connect(":memory:")
    try:
        station_row = con.execute(
            f"""
            SELECT station_complex_id, ANY_VALUE(station_complex), ANY_VALUE(borough)
            FROM read_parquet('{_escape_pq(test_pq)}')
            WHERE station_complex_id = ?
            GROUP BY station_complex_id
            """,
            [sid],
        ).fetchone()
        if station_row is None:
            raise KeyError(f"Unknown or non-cohort station_complex_id={sid!r}.")

        if request.origin_timestamp_utc:
            origin_ts = pd.Timestamp(request.origin_timestamp_utc)
            if origin_ts.tzinfo is None:
                origin_ts = origin_ts.tz_localize("UTC")
            else:
                origin_ts = origin_ts.tz_convert("UTC")
            origin_df = con.execute(
                f"""
                SELECT * FROM read_parquet('{_escape_pq(test_pq)}')
                WHERE station_complex_id = ? AND timestamp_utc = ?
                UNION ALL
                SELECT * FROM read_parquet('{_escape_pq(val_pq)}')
                WHERE station_complex_id = ? AND timestamp_utc = ?
                LIMIT 1
                """,
                [sid, origin_ts.to_pydatetime(), sid, origin_ts.to_pydatetime()],
            ).df()
        else:
            origin_df = con.execute(
                f"""
                SELECT * FROM read_parquet('{_escape_pq(test_pq)}')
                WHERE station_complex_id = ?
                  AND ridership IS NOT NULL
                  AND target_{request.horizon_hours}h IS NOT NULL
                ORDER BY timestamp_utc DESC
                LIMIT 1
                """,
                [sid],
            ).df()

        if origin_df.empty:
            raise ValueError(
                "Selected origin timestamp is unavailable or falls on the collapsed 2026-11-01T05:00:00Z DST gap."
            )

        origin_ts_val = pd.to_datetime(origin_df["timestamp_utc"].iloc[0], utc=True)
        if pd.isna(origin_df["ridership"].iloc[0]):
            raise ValueError(
                f"Observation at origin {origin_ts_val.isoformat()} is missing; refusing to fabricate or zero-fill."
            )

        cache_key = (sid, request.horizon_hours, origin_ts_val.isoformat(), sha)
        if cache_key in _EXPLAIN_CACHE:
            return _EXPLAIN_CACHE[cache_key]

        hist_start = origin_ts_val - pd.Timedelta(hours=168)
        hist_df = con.execute(
            f"""
            SELECT station_complex_id, timestamp_utc, ridership
            FROM read_parquet('{_escape_pq(aligned_pq)}')
            WHERE station_complex_id = ?
              AND timestamp_utc >= ?
              AND timestamp_utc <= ?
            ORDER BY timestamp_utc ASC
            """,
            [sid, hist_start.to_pydatetime(), origin_ts_val.to_pydatetime()],
        ).df()
    finally:
        con.close()

    x_mat = prepare_horizon_matrix(
        origin_df,
        request.horizon_hours,
        bundle["encoders"],
        history_df=hist_df,
    )
    local_xai = explain_local_prediction(bundle, x_mat)

    resp = TransitExplainResponse(
        city="New York City (Benchmark)",
        benchmark_disclaimer=NYC_BENCHMARK_DISCLAIMER,
        station_complex_id=str(station_row[0]),
        station_complex=str(station_row[1]),
        borough=str(station_row[2]),
        origin_timestamp_utc=origin_ts_val.isoformat(),
        horizon_hours=request.horizon_hours,
        selected_model=sel_model,
        artifact_sha256=sha,
        method=str(local_xai["method"]),
        feature_order_verified=bool(local_xai["feature_order_verified"]),
        feature_count=int(local_xai["feature_count"]),
        base_value=float(local_xai["base_value"]),
        raw_prediction=float(local_xai["raw_prediction"]),
        clipped_prediction=float(local_xai["clipped_prediction"]),
        clipping_applied=bool(local_xai["clipping_applied"]),
        reconstruction_error=float(local_xai["reconstruction_error"]),
        missing_features=list(local_xai["missing_features"]),
        contributions=[TransitFeatureContribution(**c) for c in local_xai["contributions"]],
        limitations=list(local_xai["limitations"]),
    )
    _EXPLAIN_CACHE[cache_key] = resp
    return resp


def get_global_importance(*, root: Path | None = None) -> TransitGlobalImportanceResponse:
    """Load cached precomputed validation permutation importance across all 5 horizons."""
    dirs = _transit_paths(root)
    xai_path = dirs["reports"] / "m8_2_global_xai.json"
    raw = _load_global_xai_report(str(xai_path.resolve()))
    horizons = {
        k: TransitGlobalImportanceHorizon(
            horizon_hours=int(v["horizon_hours"]),
            model=str(v["model"]),
            artifact_sha256=str(v["artifact_sha256"]),
            method=str(v["method"]),
            n_eval_samples=int(v["n_eval_samples"]),
            n_repeats=int(v["n_repeats"]),
            features=[TransitGlobalImportanceItem(**f) for f in v["features"]],
        )
        for k, v in raw["horizons"].items()
    }
    return TransitGlobalImportanceResponse(
        stage=str(raw["stage"]),
        generated_at_utc=str(raw["generated_at_utc"]),
        benchmark_scope=str(raw["benchmark_scope"]),
        random_seed=int(raw["random_seed"]),
        limitations=list(raw["limitations"]),
        horizons=horizons,
    )


def get_explain_metadata(*, root: Path | None = None) -> TransitExplainMetadataResponse:
    """Return supported XAI horizons, model-specific methods, and limitations."""
    dirs = _transit_paths(root)
    report = _load_evaluation_report(str((dirs["reports"] / "m7_4_evaluation_report.json").resolve()))
    selected = report["selected_models"]
    methods_by_h: dict[str, dict[str, str]] = {}
    for h in SUPPORTED_HORIZONS:
        model_name = str(selected[f"{h}h"]["selected_model"])
        local_method = (
            "tree_path_saabas_random_forest"
            if model_name == "random_forest"
            else "tree_path_saabas_hist_gradient_boosting"
        )
        methods_by_h[f"{h}h"] = {
            "model": model_name,
            "local_method": local_method,
            "global_method": "validation_permutation_importance_rmse",
        }
    return TransitExplainMetadataResponse(
        benchmark_scope=NYC_BENCHMARK_DISCLAIMER,
        kolkata_explanations_supported=False,
        supported_horizons=list(SUPPORTED_HORIZONS),
        feature_count=len(ALL_MODEL_FEATURES),
        supported_methods_by_horizon=methods_by_h,
        non_causal_disclaimer=(
            "Feature attributions measure associative model contributions along decision-tree splits, "
            "not causal effects of weather, calendar, or historical ridership."
        ),
        limitations=XAI_LIMITATIONS,
    )
