"""Module 4.6 — Service layer for Kolkata Air Quality Forecasting API.

Reads validated curated Parquet/DuckDB datasets, JSON evaluation artifacts,
and SHA-256-verified persisted `.joblib` models without ever retraining during
forecast requests.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from app.core.settings import get_settings
from app.schemas.aq_forecast import (
    AQActualVsPredictedPoint,
    AQActualVsPredictedResponse,
    AQEvaluationResponse,
    AQExplainabilityResponse,
    AQFeatureImportanceItem,
    AQForecastRequest,
    AQForecastResponse,
    AQGroundTruthComparisonRow,
    AQGroundTruthTimeseriesPoint,
    AQGroundTruthValidationResponse,
    AQMetadataResponse,
    AQModelMetricRow,
    AQObservationRecord,
    AQObservationsResponse,
    AQOverviewResponse,
    AQPaginationMeta,
    AQPollutantInfo,
    AQPollutantsResponse,
    AQSelectionSummary,
    AQStationInfo,
    AQStationsResponse,
)
from urbanpulse.air_quality.advanced_models import (
    ADVANCED_MODEL_NAMES,
    load_trusted_aq_model,
)
from urbanpulse.air_quality.data_engineering import CANONICAL_POLLUTANTS, sha256_file
from urbanpulse.air_quality.features import build_aq_feature_splits
from urbanpulse.common.config import get_paths

SUPPORTED_HORIZONS: tuple[int, ...] = (1, 3, 6, 12)


def _repo_root() -> Path:
    return get_paths().root


def _curated_dir() -> Path:
    return _repo_root() / "data" / "curated" / "air_quality"


def _artifacts_dir(dataset_id: str = "kolkata_air_quality_cams") -> Path:
    return _repo_root() / "artifacts" / "models" / "air_quality" / dataset_id / "m4_5_advanced"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Required M4 artifact not found: {path}")
    return dict(json.loads(path.read_text(encoding="utf-8")))


@lru_cache(maxsize=72)
def _cached_model(model_path_str: str, expected_sha256: str) -> Any:
    """Cache SHA-256-verified loaded estimators across requests."""
    _ = expected_sha256  # part of cache key so updated models reload automatically
    return load_trusted_aq_model(Path(model_path_str))


def _validate_pollutant(pollutant: str) -> str:
    p = pollutant.strip().lower()
    if p not in CANONICAL_POLLUTANTS:
        raise ValueError(
            f"Unsupported pollutant '{pollutant}'. Supported pollutants: {list(CANONICAL_POLLUTANTS)}."
        )
    return p


def _validate_horizon(horizon_hours: int, supported: list[int]) -> int:
    if horizon_hours not in supported:
        raise ValueError(
            f"Unsupported forecast horizon {horizon_hours}h for current dataset coverage. "
            f"Supported horizons: {supported} (24h is excluded while temporal span < 60 days)."
        )
    return horizon_hours


def _validate_iso_date(date_str: str | None, label: str) -> str | None:
    if date_str is None:
        return None
    try:
        parsed = datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"Invalid {label} '{date_str}'; expected YYYY-MM-DD.") from exc
    return parsed.strftime("%Y-%m-%d")


def get_overview() -> AQOverviewResponse:
    manifest = _read_json(_curated_dir() / "manifest.json")
    eval_report = _read_json(_artifacts_dir(manifest["dataset_id"]) / "advanced_evaluation_report.json")
    registry = _read_json(_artifacts_dir(manifest["dataset_id"]) / "model_registry.json")
    row_counts = manifest.get("row_counts", {})
    date_utc = manifest.get("date_range_utc", {})
    return AQOverviewResponse(
        city_id=manifest["city_id"],
        city_label="Kolkata, West Bengal, India",
        dataset_id=manifest["dataset_id"],
        data_type=manifest["data_type"],
        source_name=manifest["source_name"],
        spatial_scale=manifest["spatial_scale"],
        openaq_status=manifest["openaq_status"],
        availability_status="AVAILABLE",
        total_clean_long_rows=int(row_counts.get("clean_long_rows", 0)),
        total_aligned_rows=int(row_counts.get("aligned_wide_rows", 0)),
        matched_weather_rows=int(row_counts.get("matched_weather_rows", 0)),
        temporal_start_utc=date_utc.get("start"),
        temporal_end_utc=date_utc.get("end"),
        supported_horizons_hours=list(eval_report["supported_horizons_hours"]),
        unsupported_horizons_hours=list(eval_report["unsupported_horizons_hours"]),
        horizon_policy_note=str(eval_report["horizon_policy_note"]),
        dataset_sha256=manifest.get("output_sha256", {}).get("aligned_wide_parquet"),
        model_version=registry.get("model_version"),
        models_available_count=int(registry.get("trained_model_count", 0)),
        caveats=list(manifest.get("caveats", [])),
    )


def get_pollutants() -> AQPollutantsResponse:
    quality = _read_json(_curated_dir() / "quality_report.json")
    eval_report = _read_json(_artifacts_dir(quality["dataset_id"]) / "advanced_evaluation_report.json")
    sup = list(eval_report["supported_horizons_hours"])
    unsup = list(eval_report["unsupported_horizons_hours"])
    items = [
        AQPollutantInfo(
            parameter=s["parameter"],
            unit=s["canonical_unit"],
            total_rows=int(s["total_rows"]),
            valid_rows=int(s["valid_rows"]),
            missing_rows=int(s["missing_rows"]),
            missing_pct=float(s["missing_pct"]),
            outlier_flagged_rows=int(s["outlier_flagged_rows"]),
            min_value=s.get("min_value"),
            median_value=s.get("median_value"),
            max_value=s.get("max_value"),
            supported_horizons_hours=sup,
            unsupported_horizons_hours=unsup,
        )
        for s in quality.get("pollutant_summaries", [])
    ]
    return AQPollutantsResponse(
        dataset_id=quality["dataset_id"],
        data_type=quality["data_type"],
        pollutants=items,
    )


def get_stations() -> AQStationsResponse:
    manifest = _read_json(_curated_dir() / "manifest.json")
    aligned_path = _curated_dir() / "kolkata_aq_weather_aligned.parquet"
    if not aligned_path.exists():
        raise FileNotFoundError(f"Curated aligned parquet missing: {aligned_path}")
    df = pd.read_parquet(
        aligned_path,
        columns=[
            "station_id",
            "station_name",
            "spatial_scale",
            "latitude",
            "longitude",
            "city_id",
            "dataset_id",
            "data_type",
        ],
    ).drop_duplicates(subset=["station_id"])
    stations = [
        AQStationInfo(
            station_id=str(r["station_id"]),
            station_name=str(r["station_name"]),
            spatial_scale=str(r["spatial_scale"]),
            latitude=float(r["latitude"]),
            longitude=float(r["longitude"]),
            city_id=str(r["city_id"]),
            dataset_id=str(r["dataset_id"]),
            data_type=str(r["data_type"]),
        )
        for _, r in df.iterrows()
    ]
    return AQStationsResponse(
        city_id=manifest["city_id"],
        dataset_id=manifest["dataset_id"],
        openaq_status=manifest["openaq_status"],
        stations=stations,
        note=(
            "OpenAQ v3 ground-truth stations are PENDING_CREDENTIALS (0 rows); "
            "currently exposing the Kolkata Copernicus CAMS ~45 km grid point (MODEL_PREDICTED)."
        ),
    )


def get_observations(
    *,
    pollutant: str,
    station_id: str,
    start_date: str | None = None,
    end_date: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> AQObservationsResponse:
    p = _validate_pollutant(pollutant)
    s_date = _validate_iso_date(start_date, "start_date")
    e_date = _validate_iso_date(end_date, "end_date")
    if s_date and e_date and s_date > e_date:
        raise ValueError("start_date must be <= end_date.")

    settings = get_settings()
    if not settings.duckdb_path.exists():
        raise FileNotFoundError("DuckDB warehouse not found.")

    con = duckdb.connect(str(settings.duckdb_path), read_only=True)
    try:
        where_clauses = ["c.parameter = ?", "c.station_id = ?"]
        params: list[Any] = [p, station_id]
        if s_date:
            where_clauses.append("CAST(c.timestamp_local AS DATE) >= CAST(? AS DATE)")
            params.append(s_date)
        if e_date:
            where_clauses.append("CAST(c.timestamp_local AS DATE) <= CAST(? AS DATE)")
            params.append(e_date)
        where_sql = " AND ".join(where_clauses)

        count_row = con.execute(
            f"SELECT COUNT(*) FROM kolkata_aq_clean c WHERE {where_sql}",
            params,
        ).fetchone()
        total = int(count_row[0]) if count_row is not None else 0
        if total == 0:
            # Verify station exists
            stn_row = con.execute(
                "SELECT COUNT(*) FROM kolkata_aq_clean WHERE station_id = ?",
                [station_id],
            ).fetchone()
            stn_exists = int(stn_row[0]) if stn_row is not None else 0
            if stn_exists == 0:
                raise KeyError(f"Unknown station_id '{station_id}'.")

        rows = con.execute(
            f"""
            SELECT
                CAST(c.timestamp_utc AS VARCHAR) AS timestamp_utc,
                CAST(c.timestamp_local AS VARCHAR) AS timestamp_local,
                c.station_id,
                c.parameter,
                c.value,
                c.unit,
                c.data_type,
                c.quality_flag,
                w.temperature_2m,
                w.relative_humidity_2m,
                w.wind_speed_10m
            FROM kolkata_aq_clean c
            LEFT JOIN kolkata_aq_weather_aligned w
              ON c.timestamp_utc = w.timestamp_utc AND c.station_id = w.station_id
            WHERE {where_sql}
            ORDER BY c.timestamp_utc ASC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()
    finally:
        con.close()

    items = [
        AQObservationRecord(
            timestamp_utc=str(r[0]),
            timestamp_local=str(r[1]),
            station_id=str(r[2]),
            parameter=str(r[3]),
            value=None if r[4] is None else float(r[4]),
            unit=str(r[5]),
            data_type=str(r[6]),
            quality_flag=str(r[7]),
            temperature_2m=None if r[8] is None else float(r[8]),
            relative_humidity_2m=None if r[9] is None else float(r[9]),
            wind_speed_10m=None if r[10] is None else float(r[10]),
        )
        for r in rows
    ]
    manifest = _read_json(_curated_dir() / "manifest.json")
    return AQObservationsResponse(
        dataset_id=manifest["dataset_id"],
        data_type=manifest["data_type"],
        pollutant=p,
        station_id=station_id,
        unit="µg/m³",
        pagination=AQPaginationMeta(total=total, offset=offset, limit=limit, returned=len(items)),
        observations=items,
    )


def generate_forecast(req: AQForecastRequest) -> AQForecastResponse:
    p = _validate_pollutant(req.pollutant)
    manifest = _read_json(_curated_dir() / "manifest.json")
    dataset_id = manifest["dataset_id"]
    art_dir = _artifacts_dir(dataset_id)
    eval_report = _read_json(art_dir / "advanced_evaluation_report.json")
    _validate_horizon(req.horizon_hours, list(eval_report["supported_horizons_hours"]))

    selection = next(
        (
            s
            for s in eval_report["selections"]
            if s["pollutant"] == p and int(s["horizon_hours"]) == req.horizon_hours
        ),
        None,
    )
    if selection is None:
        raise KeyError(f"No model selection found for pollutant={p}, horizon={req.horizon_hours}h.")

    chosen_model = req.model_name.strip() if req.model_name else str(selection["selected_model"])
    if chosen_model not in ADVANCED_MODEL_NAMES:
        raise ValueError(
            f"Unsupported model_name '{chosen_model}'. Choose from {list(ADVANCED_MODEL_NAMES)}."
        )

    model_path = art_dir / "models" / f"{p}_h{req.horizon_hours}_{chosen_model}.joblib"
    if not model_path.exists():
        raise FileNotFoundError(f"Persisted model artifact missing: {model_path}")

    artifact_sha = sha256_file(model_path)
    estimator = _cached_model(str(model_path), artifact_sha)

    aligned_path = _curated_dir() / "kolkata_aq_weather_aligned.parquet"
    if not aligned_path.exists():
        raise FileNotFoundError(f"Curated aligned parquet missing: {aligned_path}")
    aligned_df = pd.read_parquet(aligned_path)
    aligned_stn = aligned_df.loc[aligned_df["station_id"] == req.station_id]
    if aligned_stn.empty:
        raise KeyError(f"Unknown station_id '{req.station_id}'.")

    _, _, test_df, split_meta = build_aq_feature_splits(aligned_stn, target_pollutant=p)
    target_col = f"target_{req.horizon_hours}h"
    valid_test = test_df.loc[test_df[target_col].notna()].reset_index(drop=True)
    if valid_test.empty:
        raise FileNotFoundError("No valid held-out test records available for forecast backtest.")

    idx = len(valid_test) - 1 if req.origin_index is None else min(req.origin_index, len(valid_test) - 1)
    row = valid_test.iloc[[idx]]
    feature_cols: list[str] = split_meta["feature_columns"]
    pred_val = float(estimator.predict(row[feature_cols])[0])
    actual_val = float(row[target_col].iloc[0])
    current_val = float(row["target_at_t"].iloc[0])

    q80_half = selection.get("conformal_80_half_width")
    is_selected = chosen_model == selection["selected_model"]
    lower_80 = round(pred_val - float(q80_half), 4) if (is_selected and q80_half is not None) else None
    upper_80 = round(pred_val + float(q80_half), 4) if (is_selected and q80_half is not None) else None

    origin_ts = pd.Timestamp(row["timestamp_utc"].iloc[0])
    target_ts = origin_ts + pd.Timedelta(hours=req.horizon_hours)

    return AQForecastResponse(
        city_id=manifest["city_id"],
        dataset_id=dataset_id,
        data_type=manifest["data_type"],
        forecast_mode="HISTORICAL_BACKTEST",
        station_id=req.station_id,
        pollutant=p,
        unit="µg/m³",
        horizon_hours=req.horizon_hours,
        model_name=chosen_model,
        is_val_selected_model=is_selected,
        model_version=str(eval_report["model_version"]),
        artifact_sha256=artifact_sha,
        origin_timestamp_utc=origin_ts.isoformat(),
        target_timestamp_utc=target_ts.isoformat(),
        forecast_generated_at_utc=datetime.now(UTC).isoformat(),
        current_value=round(current_val, 4),
        predicted_value=round(pred_val, 4),
        actual_value=round(actual_val, 4),
        absolute_error=round(abs(pred_val - actual_val), 4),
        conformal_80_half_width=q80_half if is_selected else None,
        conformal_80_lower=lower_80,
        conformal_80_upper=upper_80,
        notes=[
            "Forecast generated from SHA-256-verified persisted model (no retraining on request).",
            f"Source data_type={manifest['data_type']} (Copernicus CAMS ~45 km grid, not ground telemetry).",
        ],
    )


def get_actual_vs_predicted(
    *,
    pollutant: str,
    horizon_hours: int,
    offset: int = 0,
    limit: int = 100,
) -> AQActualVsPredictedResponse:
    p = _validate_pollutant(pollutant)
    manifest = _read_json(_curated_dir() / "manifest.json")
    art_dir = _artifacts_dir(manifest["dataset_id"])
    eval_report = _read_json(art_dir / "advanced_evaluation_report.json")
    _validate_horizon(horizon_hours, list(eval_report["supported_horizons_hours"]))

    preds_path = art_dir / "test_predictions.parquet"
    if not preds_path.exists():
        raise FileNotFoundError(f"Test predictions artifact missing: {preds_path}")
    df = pd.read_parquet(preds_path)
    sub = df.loc[(df["pollutant"] == p) & (df["horizon_hours"] == horizon_hours)].sort_values(
        "timestamp_utc"
    )
    total = int(len(sub))
    page = sub.iloc[offset : offset + limit]
    points = [
        AQActualVsPredictedPoint(
            timestamp_utc=pd.Timestamp(r["timestamp_utc"]).isoformat(),
            timestamp_local=pd.Timestamp(r["timestamp_local"]).isoformat(),
            station_id=str(r["station_id"]),
            pollutant=str(r["pollutant"]),
            horizon_hours=int(r["horizon_hours"]),
            selected_model=str(r["selected_model"]),
            actual_value=round(float(r["y_true"]), 4),
            predicted_value=round(float(r["y_pred"]), 4),
            interval_80_lower=(
                None if pd.isna(r["interval_80_lower"]) else round(float(r["interval_80_lower"]), 4)
            ),
            interval_80_upper=(
                None if pd.isna(r["interval_80_upper"]) else round(float(r["interval_80_upper"]), 4)
            ),
        )
        for _, r in page.iterrows()
    ]
    return AQActualVsPredictedResponse(
        dataset_id=manifest["dataset_id"],
        data_type=manifest["data_type"],
        pollutant=p,
        horizon_hours=horizon_hours,
        unit="µg/m³",
        pagination=AQPaginationMeta(total=total, offset=offset, limit=limit, returned=len(points)),
        points=points,
    )


def get_evaluation() -> AQEvaluationResponse:
    manifest = _read_json(_curated_dir() / "manifest.json")
    eval_report = _read_json(_artifacts_dir(manifest["dataset_id"]) / "advanced_evaluation_report.json")
    selections = [
        AQSelectionSummary(
            pollutant=s["pollutant"],
            horizon_hours=int(s["horizon_hours"]),
            selected_model=s["selected_model"],
            val_rmse=float(s["val_rmse"]),
            test_metrics=dict(s["test_metrics"]),
            best_baseline_name=s["best_baseline_name"],
            best_baseline_test_rmse=float(s["best_baseline_test_rmse"]),
            beats_best_baseline=bool(s["beats_best_baseline"]),
            rmse_improvement_vs_best_baseline_pct=s.get("rmse_improvement_vs_best_baseline_pct"),
            conformal_80_half_width=s.get("conformal_80_half_width"),
            test_conformal_80_coverage_pct=s.get("test_conformal_80_coverage_pct"),
        )
        for s in eval_report["selections"]
    ]
    test_rows = [AQModelMetricRow(**r) for r in eval_report["test_results"]]
    return AQEvaluationResponse(
        dataset_id=manifest["dataset_id"],
        data_type=manifest["data_type"],
        model_version=str(eval_report["model_version"]),
        selection_criterion=str(eval_report["selection_criterion"]),
        supported_horizons_hours=list(eval_report["supported_horizons_hours"]),
        unsupported_horizons_hours=list(eval_report["unsupported_horizons_hours"]),
        selections=selections,
        test_results=test_rows,
        underperformance_findings=list(eval_report.get("underperformance_findings", [])),
    )


def get_explainability(*, pollutant: str, horizon_hours: int) -> AQExplainabilityResponse:
    p = _validate_pollutant(pollutant)
    manifest = _read_json(_curated_dir() / "manifest.json")
    eval_report = _read_json(_artifacts_dir(manifest["dataset_id"]) / "advanced_evaluation_report.json")
    _validate_horizon(horizon_hours, list(eval_report["supported_horizons_hours"]))

    selection = next(
        (
            s
            for s in eval_report["selections"]
            if s["pollutant"] == p and int(s["horizon_hours"]) == horizon_hours
        ),
        None,
    )
    if selection is None:
        raise KeyError(f"No explainability found for pollutant={p}, horizon={horizon_hours}h.")

    items = [AQFeatureImportanceItem(**f) for f in selection.get("top_features", [])]
    return AQExplainabilityResponse(
        dataset_id=manifest["dataset_id"],
        data_type=manifest["data_type"],
        pollutant=p,
        horizon_hours=horizon_hours,
        selected_model=str(selection["selected_model"]),
        model_version=str(eval_report["model_version"]),
        top_features=items,
        notes=[
            "Feature importances computed without touching the held-out test set.",
            "Copernicus CAMS is a MODEL_PREDICTED ~45 km dataset; importances reflect CAMS atmospheric dynamics.",
        ],
    )


def get_metadata() -> AQMetadataResponse:
    manifest = _read_json(_curated_dir() / "manifest.json")
    registry = _read_json(_artifacts_dir(manifest["dataset_id"]) / "model_registry.json")
    return AQMetadataResponse(
        city_id=manifest["city_id"],
        dataset_id=manifest["dataset_id"],
        data_type=manifest["data_type"],
        openaq_status=manifest["openaq_status"],
        manifest=manifest,
        model_registry=registry,
    )


def get_ground_truth_validation(
    *,
    station_id: str | None = None,
    pollutant: str = "pm25",
    limit: int = 168,
) -> AQGroundTruthValidationResponse:
    p = _validate_pollutant(pollutant)
    report_path = get_paths().root / "artifacts" / "reports" / "air_quality" / "m4_9_ground_truth_validation.json"
    if not report_path.exists():
        raise FileNotFoundError("M4.9 ground-truth validation report is not available.")
    rep = _read_json(report_path)

    comparisons = [AQGroundTruthComparisonRow(**c) for c in rep.get("comparisons", [])]
    eval_stations = sorted({c.station_id for c in comparisons if c.status == "EVALUATED"})
    sel_station = station_id.strip() if station_id else (eval_stations[0] if eval_stations else "8172")
    if eval_stations and sel_station not in eval_stations:
        raise KeyError(f"Station '{sel_station}' has no evaluated ground-truth records.")

    ts_points: list[AQGroundTruthTimeseriesPoint] = []
    ts_pq = _curated_dir() / "kolkata_m4_9_matched_timeseries.parquet"
    if ts_pq.exists():
        ts_df = pd.read_parquet(ts_pq)
        sub = ts_df[(ts_df["station_id"].astype(str) == sel_station) & (ts_df["parameter"] == p)].sort_values(
            "timestamp_utc"
        )
        if not sub.empty:
            for r in sub.tail(limit).itertuples(index=False):
                ts_points.append(
                    AQGroundTruthTimeseriesPoint(
                        timestamp_local=pd.Timestamp(r.timestamp_local).isoformat(),
                        openaq_value=round(float(r.openaq_value), 3),
                        cams_value=round(float(r.cams_value), 3),
                    )
                )

    return AQGroundTruthValidationResponse(
        classification=str(rep["classification"]),
        openaq_rows_found=int(rep["openaq_rows_found"]),
        matched_timeseries_rows=int(rep.get("matched_timeseries_rows", 0)),
        station_count=int(rep["station_count"]),
        stations_discovered_count=int(rep["stations_discovered_count"]),
        evaluated_pairs=int(rep["evaluated_pairs"]),
        evaluated_pollutants=list(rep["evaluated_pollutants"]),
        unobserved_pollutants=list(rep["unobserved_pollutants"]),
        cams_grid_coordinate=dict(rep.get("cams_grid_coordinate", {})),
        selected_station_id=sel_station,
        selected_pollutant=p,
        comparisons=comparisons,
        retired_stations_without_2025_data=list(rep.get("retired_stations_without_2025_data", [])),
        timeseries=ts_points,
        jan_2025_baseline=dict(rep.get("jan_2025_baseline", {})),
        provenance_note=(
            "OpenAQ v3 CPCB/WBPCB stations (REAL_OBSERVED) are strictly separated from "
            "Open-Meteo Copernicus CAMS ~45 km grid predictions (MODEL_PREDICTED)."
        ),
    )
