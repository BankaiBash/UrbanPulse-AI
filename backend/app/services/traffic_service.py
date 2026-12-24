"""Read-only, parameterized service layer for Module 3.7 Traffic Forecasting API."""

from __future__ import annotations

import json
import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import joblib
import numpy as np
import pandas as pd

from app.schemas.traffic import (
    TrafficActualVsPredictedPoint,
    TrafficActualVsPredictedResponse,
    TrafficComparisonEntry,
    TrafficComparisonResponse,
    TrafficEvaluationResponse,
    TrafficForecastRequest,
    TrafficForecastResponse,
    TrafficModelInfo,
    TrafficModelsResponse,
    TrafficObservationRecord,
    TrafficObservationsResponse,
    TrafficOverviewResponse,
    TrafficPaginationMeta,
    TrafficSensorRecord,
    TrafficSensorsResponse,
)
from urbanpulse.common.config import get_paths
from urbanpulse.traffic.advanced_models import ADVANCED_MODEL_FEATURES, load_trusted_traffic_model
from urbanpulse.traffic.baselines import DEFAULT_LINEAR_FEATURES, predict_historical_average
from urbanpulse.traffic.registry import get_traffic_dataset_spec

_MODEL_CACHE_LOCK = threading.RLock()
_MODEL_CACHE: dict[tuple[str, int], Any] = {}


def _get_cached_model(path: Path, *, trusted_sha_required: bool = True) -> Any:
    st = path.stat()
    key = (str(path.resolve()), int(st.st_mtime_ns))
    with _MODEL_CACHE_LOCK:
        if key in _MODEL_CACHE:
            return _MODEL_CACHE[key]
    model = load_trusted_traffic_model(path) if trusted_sha_required else joblib.load(path)
    with _MODEL_CACHE_LOCK:
        _MODEL_CACHE[key] = model
    return model


def _validate_dataset_id(dataset_id: str) -> str:
    try:
        spec = get_traffic_dataset_spec(dataset_id)
        return spec.dataset_id
    except KeyError as exc:
        raise ValueError(str(exc)) from exc


def _db_tables(con: duckdb.DuckDBPyConnection) -> set[str]:
    rows = con.execute("SELECT table_name FROM information_schema.tables").fetchall()
    return {str(r[0]) for r in rows}


def _validate_iso_date(value: str | None, label: str) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {label} '{value}'. Expected ISO YYYY-MM-DD.") from exc


def get_traffic_overview(dataset_id: str = "metr_la", *, root: Path | None = None) -> TrafficOverviewResponse:
    ds_id = _validate_dataset_id(dataset_id)
    spec = get_traffic_dataset_spec(ds_id)
    paths = get_paths(root)

    models_resp = get_traffic_models(ds_id, root=root)
    avail_models = sum(1 for m in models_resp.models if m.available)
    eval_path = paths.root / "artifacts" / "models" / "traffic" / ds_id / "m3_6_evaluation" / "test_evaluation_summary.json"

    if not paths.warehouse_db.exists():
        return TrafficOverviewResponse(
            dataset_id=ds_id,
            display_name=spec.display_name,
            city_id=spec.city_id,
            city_label=spec.city_label,
            data_type=spec.data_type.value,
            speed_unit=spec.speed_unit,
            availability_status="UNAVAILABLE",
            models_available_count=avail_models,
            evaluation_available=eval_path.exists(),
            caveats=list(spec.caveats),
        )

    with duckdb.connect(str(paths.warehouse_db), read_only=True) as con:
        tables = _db_tables(con)
        if "traffic_dataset_registry" not in tables:
            return TrafficOverviewResponse(
                dataset_id=ds_id,
                display_name=spec.display_name,
                city_id=spec.city_id,
                city_label=spec.city_label,
                data_type=spec.data_type.value,
                speed_unit=spec.speed_unit,
                availability_status="UNAVAILABLE",
                models_available_count=avail_models,
                evaluation_available=eval_path.exists(),
                caveats=list(spec.caveats),
            )
        row = con.execute(
            """
            SELECT availability_status, is_fixture, sensor_count, timestamp_count,
                   total_observations, missing_observations, zero_speed_observations,
                   temporal_coverage_start_utc, temporal_coverage_end_utc, dataset_fingerprint_sha256
            FROM traffic_dataset_registry
            WHERE dataset_id = ?
            """,
            [ds_id],
        ).fetchone()

    if row is None:
        return TrafficOverviewResponse(
            dataset_id=ds_id,
            display_name=spec.display_name,
            city_id=spec.city_id,
            city_label=spec.city_label,
            data_type=spec.data_type.value,
            speed_unit=spec.speed_unit,
            availability_status="UNAVAILABLE",
            models_available_count=avail_models,
            evaluation_available=eval_path.exists(),
            caveats=list(spec.caveats),
        )

    return TrafficOverviewResponse(
        dataset_id=ds_id,
        display_name=spec.display_name,
        city_id=spec.city_id,
        city_label=spec.city_label,
        data_type=spec.data_type.value,
        speed_unit=spec.speed_unit,
        availability_status=str(row[0]),
        is_fixture=bool(row[1]),
        sensor_count=int(row[2] or 0),
        timestamp_count=int(row[3] or 0),
        total_observations=int(row[4] or 0),
        missing_observations=int(row[5] or 0),
        zero_speed_observations=int(row[6] or 0),
        sampling_interval_minutes=spec.sampling_interval_minutes,
        temporal_coverage_start_utc=str(row[7]) if row[7] else None,
        temporal_coverage_end_utc=str(row[8]) if row[8] else None,
        dataset_fingerprint_sha256=str(row[9]) if row[9] else None,
        models_available_count=avail_models,
        evaluation_available=eval_path.exists(),
        caveats=list(spec.caveats),
    )


def get_traffic_sensors(
    dataset_id: str = "metr_la",
    *,
    offset: int = 0,
    limit: int = 50,
    root: Path | None = None,
) -> TrafficSensorsResponse:
    ds_id = _validate_dataset_id(dataset_id)
    spec = get_traffic_dataset_spec(ds_id)
    paths = get_paths(root)
    view_name = f"{ds_id}_sensors"

    if not paths.warehouse_db.exists():
        return TrafficSensorsResponse(
            dataset_id=ds_id,
            city_id=spec.city_id,
            data_type=spec.data_type.value,
            availability_status="UNAVAILABLE",
            pagination=TrafficPaginationMeta(total=0, offset=offset, limit=limit, returned=0),
        )

    with duckdb.connect(str(paths.warehouse_db), read_only=True) as con:
        if view_name not in _db_tables(con):
            return TrafficSensorsResponse(
                dataset_id=ds_id,
                city_id=spec.city_id,
                data_type=spec.data_type.value,
                availability_status="UNAVAILABLE",
                pagination=TrafficPaginationMeta(total=0, offset=offset, limit=limit, returned=0),
            )
        total = int(con.execute(f'SELECT COUNT(*) FROM "{view_name}"').fetchone()[0])  # type: ignore[index]
        rows = con.execute(
            f"""
            SELECT sensor_id, sensor_index, latitude, longitude, coordinate_valid, city_id, data_type
            FROM "{view_name}"
            ORDER BY sensor_index, sensor_id
            LIMIT ? OFFSET ?
            """,
            [limit, offset],
        ).fetchall()

    records = [
        TrafficSensorRecord(
            sensor_id=str(r[0]),
            sensor_index=int(r[1]),
            latitude=float(r[2]),
            longitude=float(r[3]),
            coordinate_valid=bool(r[4]),
            city_id=str(r[5]),
            data_type=str(r[6]),
        )
        for r in rows
    ]
    return TrafficSensorsResponse(
        dataset_id=ds_id,
        city_id=spec.city_id,
        data_type=spec.data_type.value,
        availability_status="AVAILABLE",
        pagination=TrafficPaginationMeta(
            total=total, offset=offset, limit=limit, returned=len(records)
        ),
        sensors=records,
    )


def get_traffic_observations(
    dataset_id: str = "metr_la",
    *,
    sensor_id: str,
    start_date: str | None = None,
    end_date: str | None = None,
    offset: int = 0,
    limit: int = 100,
    root: Path | None = None,
) -> TrafficObservationsResponse:
    ds_id = _validate_dataset_id(dataset_id)
    spec = get_traffic_dataset_spec(ds_id)
    paths = get_paths(root)

    d_start = _validate_iso_date(start_date, "start_date")
    d_end = _validate_iso_date(end_date, "end_date")
    if d_start and d_end and d_start > d_end:
        raise ValueError("start_date must be <= end_date.")

    obs_view = f"{ds_id}_observations"
    sen_view = f"{ds_id}_sensors"

    if not paths.warehouse_db.exists():
        return TrafficObservationsResponse(
            dataset_id=ds_id,
            city_id=spec.city_id,
            data_type=spec.data_type.value,
            speed_unit=spec.speed_unit,
            sensor_id=sensor_id,
            availability_status="UNAVAILABLE",
            pagination=TrafficPaginationMeta(total=0, offset=offset, limit=limit, returned=0),
        )

    with duckdb.connect(str(paths.warehouse_db), read_only=True) as con:
        tables = _db_tables(con)
        if obs_view not in tables or sen_view not in tables:
            return TrafficObservationsResponse(
                dataset_id=ds_id,
                city_id=spec.city_id,
                data_type=spec.data_type.value,
                speed_unit=spec.speed_unit,
                sensor_id=sensor_id,
                availability_status="UNAVAILABLE",
                pagination=TrafficPaginationMeta(total=0, offset=offset, limit=limit, returned=0),
            )
        exists = con.execute(
            f'SELECT 1 FROM "{sen_view}" WHERE sensor_id = ? LIMIT 1', [sensor_id]
        ).fetchone()
        if exists is None:
            raise KeyError(f"Sensor '{sensor_id}' not found in dataset '{ds_id}'.")

        where = ["sensor_id = ?"]
        params: list[Any] = [sensor_id]
        if d_start is not None:
            where.append("CAST(timestamp_utc AS DATE) >= ?")
            params.append(d_start.isoformat())
        if d_end is not None:
            where.append("CAST(timestamp_utc AS DATE) <= ?")
            params.append(d_end.isoformat())

        where_sql = " AND ".join(where)
        total = int(
            con.execute(f'SELECT COUNT(*) FROM "{obs_view}" WHERE {where_sql}', params).fetchone()[0]  # type: ignore[index]
        )
        rows = con.execute(
            f"""
            SELECT timestamp_utc, timestamp_local, sensor_id, speed_mph, unit, is_missing, is_zero_speed
            FROM "{obs_view}"
            WHERE {where_sql}
            ORDER BY timestamp_utc ASC
            LIMIT ? OFFSET ?
            """,
            [*params, limit, offset],
        ).fetchall()

    records = [
        TrafficObservationRecord(
            timestamp_utc=r[0].isoformat() if hasattr(r[0], "isoformat") else str(r[0]),
            timestamp_local=r[1].isoformat() if hasattr(r[1], "isoformat") else str(r[1]),
            sensor_id=str(r[2]),
            speed_mph=round(float(r[3]), 3) if r[3] is not None else None,
            unit=str(r[4]),
            is_missing=bool(r[5]),
            is_zero_speed=bool(r[6]),
        )
        for r in rows
    ]
    return TrafficObservationsResponse(
        dataset_id=ds_id,
        city_id=spec.city_id,
        data_type=spec.data_type.value,
        speed_unit=spec.speed_unit,
        sensor_id=sensor_id,
        availability_status="AVAILABLE",
        pagination=TrafficPaginationMeta(
            total=total, offset=offset, limit=limit, returned=len(records)
        ),
        observations=records,
    )


def get_traffic_models(dataset_id: str = "metr_la", *, root: Path | None = None) -> TrafficModelsResponse:
    ds_id = _validate_dataset_id(dataset_id)
    spec = get_traffic_dataset_spec(ds_id)
    paths = get_paths(root)
    base_dir = paths.root / "artifacts" / "models" / "traffic" / ds_id / "m3_4_baselines"
    adv_dir = paths.root / "artifacts" / "models" / "traffic" / ds_id / "m3_5_advanced"

    adv_report: dict[str, Any] = {}
    adv_rep_path = adv_dir / "advanced_evaluation_report.json"
    if adv_rep_path.exists():
        adv_report = json.loads(adv_rep_path.read_text(encoding="utf-8"))

    models: list[TrafficModelInfo] = []
    for h_min in (15, 30, 60):
        pers_ok = (base_dir / "persistence_config.json").exists()
        models.append(
            TrafficModelInfo(
                model_name="persistence",
                horizon_minutes=h_min,
                available=pers_ok,
                model_version="m3_4_baseline" if pers_ok else None,
                eval_split_status="AVAILABLE" if pers_ok else "UNAVAILABLE",
            )
        )
        ha_ok = (base_dir / "historical_average_lookup.parquet").exists()
        models.append(
            TrafficModelInfo(
                model_name="historical_average",
                horizon_minutes=h_min,
                available=ha_ok,
                model_version="m3_4_baseline" if ha_ok else None,
                eval_split_status="AVAILABLE" if ha_ok else "UNAVAILABLE",
            )
        )
        lr_ok = (base_dir / f"linear_regression_{h_min}m.joblib").exists()
        models.append(
            TrafficModelInfo(
                model_name="linear_regression",
                horizon_minutes=h_min,
                available=lr_ok,
                model_version="m3_4_baseline" if lr_ok else None,
                eval_split_status="AVAILABLE" if lr_ok else "UNAVAILABLE",
            )
        )
        for adv_name in ("hist_gradient_boosting", "random_forest"):
            art_p = adv_dir / f"{adv_name}_{h_min}m.joblib"
            sha_p = art_p.with_suffix(".joblib.sha256")
            sha_val = sha_p.read_text(encoding="utf-8").strip() if sha_p.exists() else None
            ok = art_p.exists() and sha_val is not None
            models.append(
                TrafficModelInfo(
                    model_name=adv_name,
                    horizon_minutes=h_min,
                    available=ok,
                    artifact_sha256=sha_val,
                    model_version=str(adv_report.get("run_id", "m3_5_advanced")) if ok else None,
                    eval_split_status="AVAILABLE" if ok else "UNAVAILABLE",
                )
            )

    any_avail = any(m.available for m in models)
    return TrafficModelsResponse(
        dataset_id=ds_id,
        city_id=spec.city_id,
        data_type=spec.data_type.value,
        availability_status="AVAILABLE" if any_avail else "UNAVAILABLE",
        models=models,
    )


def run_traffic_forecast(
    req: TrafficForecastRequest,
    *,
    root: Path | None = None,
) -> TrafficForecastResponse:
    ds_id = _validate_dataset_id(req.dataset_id)
    spec = get_traffic_dataset_spec(ds_id)
    paths = get_paths(root)

    feat_view = f"{ds_id}_features_test"
    if not paths.warehouse_db.exists():
        raise FileNotFoundError(f"DuckDB warehouse not found for dataset '{ds_id}'.")

    with duckdb.connect(str(paths.warehouse_db), read_only=True) as con:
        tables = _db_tables(con)
        if feat_view not in tables:
            raise FileNotFoundError(f"Feature view '{feat_view}' unavailable in warehouse.")

        target_col = f"target_speed_{req.horizon_minutes}m"
        if req.origin_timestamp_utc is not None:
            try:
                ts_parsed = pd.Timestamp(req.origin_timestamp_utc)
                if ts_parsed.tzinfo is None:
                    ts_parsed = ts_parsed.tz_localize("UTC")
                else:
                    ts_parsed = ts_parsed.tz_convert("UTC")
            except Exception as exc:
                raise ValueError(f"Invalid origin_timestamp_utc '{req.origin_timestamp_utc}'.") from exc
            row_df = con.execute(
                f'SELECT * FROM "{feat_view}" WHERE sensor_id = ? AND timestamp_utc = ? LIMIT 1',
                [req.sensor_id, ts_parsed.to_pydatetime()],
            ).df()
        else:
            row_df = con.execute(
                f"""
                SELECT * FROM "{feat_view}"
                WHERE sensor_id = ? AND "{target_col}" IS NOT NULL
                ORDER BY timestamp_utc DESC
                LIMIT 1
                """,
                [req.sensor_id],
            ).df()

    if row_df.empty:
        raise KeyError(
            f"No feature record found for sensor '{req.sensor_id}' in '{feat_view}'."
        )

    origin_ts = pd.Timestamp(row_df.loc[0, "timestamp_utc"]).tz_convert("UTC")
    target_ts = origin_ts + timedelta(minutes=req.horizon_minutes)
    current_speed = float(row_df.loc[0, "speed_at_t_mph"])
    actual_val = row_df.loc[0, target_col]
    actual_speed = round(float(actual_val), 3) if pd.notna(actual_val) else None

    base_dir = paths.root / "artifacts" / "models" / "traffic" / ds_id / "m3_4_baselines"
    adv_dir = paths.root / "artifacts" / "models" / "traffic" / ds_id / "m3_5_advanced"

    if req.model_name == "persistence":
        pred_speed = current_speed
        model_version = "m3_4_persistence"
    elif req.model_name == "historical_average":
        ha_pq = base_dir / "historical_average_lookup.parquet"
        if not ha_pq.exists():
            raise FileNotFoundError("Historical average lookup artifact is unavailable.")
        ha_df = pd.read_parquet(ha_pq)
        global_m = float(ha_df["hist_mean_mph"].mean())
        sen_m = ha_df.groupby("sensor_id", as_index=False)["hist_mean_mph"].mean().rename(
            columns={"hist_mean_mph": "sensor_mean_mph"}
        )
        pred_speed = float(predict_historical_average(row_df, ha_df, sen_m, global_m)[0])
        model_version = "m3_4_historical_average"
    elif req.model_name == "linear_regression":
        lr_path = base_dir / f"linear_regression_{req.horizon_minutes}m.joblib"
        if not lr_path.exists():
            raise FileNotFoundError(f"Model artifact missing: {lr_path.name}")
        model = _get_cached_model(lr_path, trusted_sha_required=False)
        x_in = row_df[list(DEFAULT_LINEAR_FEATURES)].to_numpy(dtype=np.float32)
        pred_speed = float(model.predict(x_in)[0])
        model_version = "m3_4_linear_regression"
    else:
        adv_path = adv_dir / f"{req.model_name}_{req.horizon_minutes}m.joblib"
        if not adv_path.exists():
            raise FileNotFoundError(f"Trusted model artifact missing: {adv_path.name}")
        model = _get_cached_model(adv_path, trusted_sha_required=True)
        x_in = row_df[list(ADVANCED_MODEL_FEATURES)].to_numpy(dtype=np.float32)
        pred_speed = float(model.predict(x_in)[0])
        sha_path = adv_path.with_suffix(".joblib.sha256")
        sha_short = sha_path.read_text(encoding="utf-8").strip()[:12] if sha_path.exists() else "unknown"
        model_version = f"m3_5_{req.model_name}_{sha_short}"

    pred_rounded = round(pred_speed, 3)
    abs_err = round(abs(actual_speed - pred_rounded), 3) if actual_speed is not None else None

    return TrafficForecastResponse(
        dataset_id=ds_id,
        city_id=spec.city_id,
        city_label=spec.city_label,
        data_type=spec.data_type.value,
        forecast_mode="HISTORICAL_BACKTEST",
        sensor_id=req.sensor_id,
        horizon_minutes=req.horizon_minutes,
        model_name=req.model_name,
        model_version=model_version,
        origin_timestamp_utc=origin_ts.isoformat(),
        target_timestamp_utc=target_ts.isoformat(),
        forecast_generated_at_utc=datetime.now(UTC).isoformat(),
        current_speed_mph=round(current_speed, 3),
        predicted_speed_mph=pred_rounded,
        actual_speed_mph=actual_speed,
        absolute_error_mph=abs_err,
        speed_unit=spec.speed_unit,
        notes=[
            "HISTORICAL_BACKTEST: Prediction computed from archived 2012 METR-LA test features (not a live Los Angeles highway feed).",
            "Benchmark city (Los Angeles County) — never Kolkata traffic.",
        ],
    )


def get_traffic_evaluation(dataset_id: str = "metr_la", *, root: Path | None = None) -> TrafficEvaluationResponse:
    ds_id = _validate_dataset_id(dataset_id)
    spec = get_traffic_dataset_spec(ds_id)
    paths = get_paths(root)
    eval_path = paths.root / "artifacts" / "models" / "traffic" / ds_id / "m3_6_evaluation" / "test_evaluation_summary.json"
    if not eval_path.exists():
        return TrafficEvaluationResponse(
            dataset_id=ds_id,
            city_id=spec.city_id,
            data_type=spec.data_type.value,
            availability_status="UNAVAILABLE",
            message="Held-out test evaluation report has not been generated yet.",
        )
    summary = json.loads(eval_path.read_text(encoding="utf-8"))
    return TrafficEvaluationResponse(
        dataset_id=ds_id,
        city_id=spec.city_id,
        data_type=spec.data_type.value,
        availability_status="AVAILABLE",
        summary=summary,
    )


def get_traffic_comparison(
    dataset_id: str = "metr_la",
    *,
    horizon_minutes: int | None = None,
    root: Path | None = None,
) -> TrafficComparisonResponse:
    ds_id = _validate_dataset_id(dataset_id)
    if horizon_minutes is not None and horizon_minutes not in {15, 30, 60}:
        raise ValueError("horizon_minutes must be one of 15, 30, or 60.")
    spec = get_traffic_dataset_spec(ds_id)
    eval_resp = get_traffic_evaluation(ds_id, root=root)
    if eval_resp.availability_status != "AVAILABLE" or eval_resp.summary is None:
        return TrafficComparisonResponse(
            dataset_id=ds_id,
            city_id=spec.city_id,
            data_type=spec.data_type.value,
            speed_unit=spec.speed_unit,
            eval_split="test",
            availability_status="UNAVAILABLE",
        )

    s = eval_resp.summary
    rows: list[TrafficComparisonEntry] = []
    for ev in s.get("evaluations", []):
        if horizon_minutes is not None and ev["horizon_minutes"] != horizon_minutes:
            continue
        m = ev["metrics"]
        rows.append(
            TrafficComparisonEntry(
                horizon_minutes=int(ev["horizon_minutes"]),
                model_name=str(ev["model_name"]),
                is_validation_selected=bool(ev["is_validation_selected"]),
                mae=float(m["mae"]),
                rmse=float(m["rmse"]),
                r2=m.get("r2"),
                mape_pct=m.get("mape_pct"),
                smape_pct=float(m["smape_pct"]),
                rmse_improvement_vs_persistence_pct=float(ev["rmse_improvement_vs_persistence_pct"]),
                underperforms_persistence_mae=bool(ev["underperforms_persistence_mae"]),
                underperforms_persistence_rmse=bool(ev["underperforms_persistence_rmse"]),
            )
        )

    return TrafficComparisonResponse(
        dataset_id=ds_id,
        city_id=spec.city_id,
        data_type=spec.data_type.value,
        speed_unit=spec.speed_unit,
        eval_split=str(s.get("eval_split", "test")),
        availability_status="AVAILABLE",
        validation_selected_models=dict(s.get("validation_selected_models", {})),
        test_best_models_by_rmse=dict(s.get("test_best_models_by_rmse", {})),
        test_best_models_by_mae=dict(s.get("test_best_models_by_mae", {})),
        comparisons=rows,
        underperformance_findings=list(s.get("underperformance_findings", [])),
    )


def get_actual_vs_predicted(
    dataset_id: str = "metr_la",
    *,
    sensor_id: str | None = None,
    horizon_minutes: int = 15,
    offset: int = 0,
    limit: int = 100,
    root: Path | None = None,
) -> TrafficActualVsPredictedResponse:
    ds_id = _validate_dataset_id(dataset_id)
    if horizon_minutes not in {15, 30, 60}:
        raise ValueError("horizon_minutes must be one of 15, 30, or 60.")
    spec = get_traffic_dataset_spec(ds_id)
    paths = get_paths(root)
    avp_pq = paths.root / "artifacts" / "models" / "traffic" / ds_id / "m3_6_evaluation" / "test_actual_vs_predicted.parquet"

    if not avp_pq.exists():
        return TrafficActualVsPredictedResponse(
            dataset_id=ds_id,
            city_id=spec.city_id,
            data_type=spec.data_type.value,
            speed_unit=spec.speed_unit,
            availability_status="UNAVAILABLE",
            sensor_id=sensor_id or "",
            horizon_minutes=horizon_minutes,
            pagination=TrafficPaginationMeta(total=0, offset=offset, limit=limit, returned=0),
        )

    df = pd.read_parquet(avp_pq)
    df = df.loc[df["horizon_minutes"] == horizon_minutes].copy()
    if df.empty:
        return TrafficActualVsPredictedResponse(
            dataset_id=ds_id,
            city_id=spec.city_id,
            data_type=spec.data_type.value,
            speed_unit=spec.speed_unit,
            availability_status="UNAVAILABLE",
            sensor_id=sensor_id or "",
            horizon_minutes=horizon_minutes,
            pagination=TrafficPaginationMeta(total=0, offset=offset, limit=limit, returned=0),
        )

    chosen_sensor = sensor_id or str(sorted(df["sensor_id"].astype(str).unique())[0])
    sub = df.loc[df["sensor_id"].astype(str) == chosen_sensor].sort_values("timestamp_utc")
    if sub.empty:
        raise KeyError(
            f"Sensor '{chosen_sensor}' not found in sample actual-vs-predicted artifact."
        )

    total = int(len(sub))
    sliced = sub.iloc[offset : offset + limit]
    pred_cols = [c for c in sliced.columns if c.startswith("pred_") and c.endswith("_mph")]

    points: list[TrafficActualVsPredictedPoint] = []
    for _, r in sliced.iterrows():
        preds = {
            c.removeprefix("pred_").removesuffix("_mph"): round(float(r[c]), 3)
            for c in pred_cols
            if pd.notna(r[c])
        }
        points.append(
            TrafficActualVsPredictedPoint(
                timestamp_utc=pd.Timestamp(r["timestamp_utc"]).isoformat(),
                timestamp_local=pd.Timestamp(r["timestamp_local"]).isoformat(),
                sensor_id=str(r["sensor_id"]),
                horizon_minutes=int(r["horizon_minutes"]),
                actual_speed_mph=round(float(r["actual_speed_mph"]), 3) if pd.notna(r["actual_speed_mph"]) else None,
                predictions_mph=preds,
            )
        )

    return TrafficActualVsPredictedResponse(
        dataset_id=ds_id,
        city_id=spec.city_id,
        data_type=spec.data_type.value,
        speed_unit=spec.speed_unit,
        availability_status="AVAILABLE",
        sensor_id=chosen_sensor,
        horizon_minutes=horizon_minutes,
        pagination=TrafficPaginationMeta(
            total=total, offset=offset, limit=limit, returned=len(points)
        ),
        points=points,
    )
