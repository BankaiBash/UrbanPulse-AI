"""Module 4.9 — Multi-Station Ground-Truth Validation & CAMS-vs-Station Audit.

Strictly separates `REAL_OBSERVED` ground-station observations (OpenAQ v3 / CPCB)
from `MODEL_PREDICTED` Copernicus CAMS grid estimates. Never fabricates missing
station rows and reports `BLOCKED` when no ground-truth observations exist locally.
"""

from __future__ import annotations

import json
import math
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

from urbanpulse.air_quality.data_engineering import (
    CAMS_POLLUTANT_COLUMNS,
    CANONICAL_POLLUTANTS,
    CANONICAL_UNIT,
    PARAMETER_ALIASES,
    haversine_km,
    load_cams_dataset,
    load_openaq_dataset,
    validate_and_clean_aq_frame,
)
from urbanpulse.common.config import get_paths, load_env_file
from urbanpulse.common.provenance import DataType


def _load_all_cams_reference(repo_root: Path) -> pd.DataFrame:
    """Load Jan 2025 and optional Mar 2025 CAMS grids strictly as MODEL_PREDICTED."""
    jan_raw, _ = load_cams_dataset(repo_root)
    jan_clean, _ = validate_and_clean_aq_frame(
        jan_raw,
        dataset_id="kolkata_air_quality_cams",
        data_type=DataType.MODEL_PREDICTED,
        source_name="Open-Meteo Air Quality API (Copernicus CAMS)",
    )
    frames = [jan_clean]

    mar_path = repo_root / "data" / "processed" / "kolkata" / "kolkata_air_quality_cams_mar_2025.parquet"
    if mar_path.exists():
        mar_df = pd.read_parquet(mar_path)
        records: list[dict[str, Any]] = []
        for row in mar_df.to_dict(orient="records"):
            ts = row.get("timestamp")
            lat = float(row["latitude"])
            lon = float(row["longitude"])
            loc_name = str(row.get("location_name") or "Kolkata Grid Center")
            for col in CAMS_POLLUTANT_COLUMNS:
                canonical = PARAMETER_ALIASES[col]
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
                        "dataset_id": "kolkata_air_quality_cams_mar_2025",
                        "data_type": DataType.MODEL_PREDICTED.value,
                        "source_name": "Open-Meteo Air Quality API (Copernicus CAMS)",
                        "parameter": canonical,
                        "value": float(val) if val is not None and pd.notna(val) else np.nan,
                        "unit": CANONICAL_UNIT,
                        "is_outlier_upstream": False,
                    }
                )
        mar_clean, _ = validate_and_clean_aq_frame(
            pd.DataFrame(records),
            dataset_id="kolkata_air_quality_cams_mar_2025",
            data_type=DataType.MODEL_PREDICTED,
            source_name="Open-Meteo Air Quality API (Copernicus CAMS)",
        )
        frames.append(mar_clean)

    combined = pd.concat(frames, ignore_index=True)
    return combined.drop_duplicates(subset=["timestamp_utc", "parameter"], keep="first").reset_index(drop=True)


def evaluate_cams_against_stations(
    cams_clean_df: pd.DataFrame,
    station_clean_df: pd.DataFrame,
    *,
    max_distance_km: float = 50.0,
    min_samples: int = 24,
) -> dict[str, Any]:
    """Evaluate CAMS (`MODEL_PREDICTED`) against ground stations (`REAL_OBSERVED`).

    Evaluates each `(station_id, parameter)` independently without pooling stations.
    """
    if cams_clean_df.empty or station_clean_df.empty:
        return {
            "status": "BLOCKED",
            "reason": "Empty CAMS or ground-station dataset.",
            "comparisons": [],
            "matched_series": pd.DataFrame(),
        }

    if set(cams_clean_df["data_type"].unique()) != {DataType.MODEL_PREDICTED.value}:
        raise ValueError("CAMS reference DataFrame must have data_type == MODEL_PREDICTED.")
    if set(station_clean_df["data_type"].unique()) != {DataType.REAL_OBSERVED.value}:
        raise ValueError("Ground-station DataFrame must have data_type == REAL_OBSERVED.")

    cams_lat = float(cams_clean_df["latitude"].iloc[0])
    cams_lon = float(cams_clean_df["longitude"].iloc[0])

    cams_sub = cams_clean_df[["timestamp_utc", "parameter", "value"]].rename(
        columns={"value": "cams_value"}
    )

    comparisons: list[dict[str, Any]] = []
    matched_frames: list[pd.DataFrame] = []

    for (stn_id, param), grp in station_clean_df.groupby(["station_id", "parameter"], sort=True):
        if str(param) not in CANONICAL_POLLUTANTS:
            continue
        stn_lat = float(grp["latitude"].iloc[0])
        stn_lon = float(grp["longitude"].iloc[0])
        stn_name = str(grp["station_name"].iloc[0])
        dist_km = round(haversine_km(stn_lat, stn_lon, cams_lat, cams_lon), 3)

        if dist_km > max_distance_km:
            comparisons.append(
                {
                    "station_id": str(stn_id),
                    "station_name": stn_name,
                    "station_latitude": stn_lat,
                    "station_longitude": stn_lon,
                    "parameter": str(param),
                    "distance_to_cams_km": dist_km,
                    "status": "SKIPPED_DISTANCE_EXCEEDED",
                    "n_matched_hours": 0,
                }
            )
            continue

        merged = grp[["timestamp_utc", "value"]].merge(
            cams_sub.loc[cams_sub["parameter"] == param, ["timestamp_utc", "cams_value"]],
            on="timestamp_utc",
            how="inner",
        )
        valid = merged.dropna(subset=["value", "cams_value"]).sort_values("timestamp_utc")
        n_matched = int(len(valid))

        # Expected hours across the station's active CAMS-covered period (minimum 744h for a 31-day month)
        if not valid.empty:
            min_ts = valid["timestamp_utc"].min()
            max_ts = valid["timestamp_utc"].max()
            cams_span_cnt = int(
                (
                    (cams_sub["parameter"] == param)
                    & (cams_sub["timestamp_utc"] >= min_ts)
                    & (cams_sub["timestamp_utc"] <= max_ts)
                ).sum()
            )
            expected_hours = max(cams_span_cnt, min(744, max(1, cams_span_cnt)))
        else:
            expected_hours = 744

        coverage_pct = round(min(100.0, 100.0 * n_matched / max(1, expected_hours)), 2)
        missingness_pct = round(max(0.0, 100.0 - coverage_pct), 2)

        if n_matched < min_samples:
            comparisons.append(
                {
                    "station_id": str(stn_id),
                    "station_name": stn_name,
                    "station_latitude": stn_lat,
                    "station_longitude": stn_lon,
                    "parameter": str(param),
                    "distance_to_cams_km": dist_km,
                    "status": "INSUFFICIENT_OVERLAP",
                    "n_matched_hours": n_matched,
                    "temporal_coverage_pct": coverage_pct,
                    "missingness_pct": missingness_pct,
                }
            )
            continue

        obs = valid["value"].to_numpy(dtype="float64")
        pred = valid["cams_value"].to_numpy(dtype="float64")
        diff = pred - obs
        mae = round(float(np.mean(np.abs(diff))), 4)
        rmse = round(float(math.sqrt(float(np.mean(diff**2)))), 4)
        bias = round(float(np.mean(diff)), 4)

        pearson_r: float | None = None
        spearman_rho: float | None = None
        if float(np.std(obs)) > 0.0 and float(np.std(pred)) > 0.0:
            r_val, _ = stats.pearsonr(obs, pred)
            rho_val, _ = stats.spearmanr(obs, pred)
            pearson_r = round(float(r_val), 4)
            spearman_rho = round(float(rho_val), 4)

        comparisons.append(
            {
                "station_id": str(stn_id),
                "station_name": stn_name,
                "station_latitude": stn_lat,
                "station_longitude": stn_lon,
                "parameter": str(param),
                "unit": CANONICAL_UNIT,
                "distance_to_cams_km": dist_km,
                "status": "EVALUATED",
                "n_matched_hours": n_matched,
                "expected_window_hours": expected_hours,
                "temporal_coverage_pct": coverage_pct,
                "missingness_pct": missingness_pct,
                "period_start_utc": valid["timestamp_utc"].min().isoformat(),
                "period_end_utc": valid["timestamp_utc"].max().isoformat(),
                "mae": mae,
                "rmse": rmse,
                "bias_cams_minus_station": bias,
                "pearson_r": pearson_r,
                "spearman_rho": spearman_rho,
            }
        )

        ts_df = pd.DataFrame(
            {
                "timestamp_utc": valid["timestamp_utc"],
                "timestamp_local": valid["timestamp_utc"].dt.tz_convert("Asia/Kolkata"),
                "station_id": str(stn_id),
                "station_name": stn_name,
                "parameter": str(param),
                "openaq_value": obs,
                "cams_value": pred,
                "unit": CANONICAL_UNIT,
                "openaq_provenance": DataType.REAL_OBSERVED.value,
                "cams_provenance": DataType.MODEL_PREDICTED.value,
            }
        )
        matched_frames.append(ts_df)

    evaluated_count = sum(1 for c in comparisons if c["status"] == "EVALUATED")
    matched_series = pd.concat(matched_frames, ignore_index=True) if matched_frames else pd.DataFrame()
    return {
        "status": "COMPLETE" if evaluated_count > 0 else "PARTIALLY_COMPLETE",
        "evaluated_pairs": evaluated_count,
        "comparisons": comparisons,
        "matched_series": matched_series,
    }


def _register_matched_view(parquet_path: Path, *, root: Path | None = None) -> None:
    db_path = get_paths(root).warehouse_db
    db_path.parent.mkdir(parents=True, exist_ok=True)
    escaped = str(parquet_path.resolve()).replace("'", "''")
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            f"CREATE OR REPLACE VIEW kolkata_m4_9_ground_truth_matched AS SELECT * FROM read_parquet('{escaped}')"
        )
    finally:
        con.close()


def run_ground_truth_validation(
    root: Path | None = None,
    *,
    save_report: bool = False,
) -> dict[str, Any]:
    """Audit OpenAQ credentials & run multi-station CAMS-vs-station validation."""
    repo_root = root or Path.cwd()
    load_env_file(repo_root)
    api_key_present = bool(os.getenv("OPENAQ_API_KEY", "").strip())

    openaq_raw_df, openaq_path = load_openaq_dataset(repo_root)
    if openaq_raw_df is None or openaq_raw_df.empty:
        return {
            "stage": "M4.9_ground_truth_validation",
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "classification": "BLOCKED",
            "openaq_api_key_configured": api_key_present,
            "openaq_rows_found": 0,
            "reason": (
                "OPENAQ_API_KEY is not configured in .env and no ingested ground-station "
                "observations exist locally. Ground-truth validation cannot run without real data."
            ),
            "comparisons": [],
        }

    cams_clean_df = _load_all_cams_reference(repo_root)
    station_clean_df, station_quality = validate_and_clean_aq_frame(
        openaq_raw_df,
        dataset_id="air_quality_observations",
        data_type=DataType.REAL_OBSERVED,
        source_name="OpenAQ API v3 (CPCB / WBPCB)",
    )

    eval_res = evaluate_cams_against_stations(cams_clean_df, station_clean_df)
    matched_series: pd.DataFrame = eval_res.pop("matched_series")

    # Preserve Jan 2025 baseline subset summary
    jan_cams = cams_clean_df[cams_clean_df["timestamp_utc"] < pd.Timestamp("2025-02-01T00:00:00Z")]
    jan_oaq = station_clean_df[station_clean_df["timestamp_utc"] < pd.Timestamp("2025-02-01T00:00:00Z")]
    jan_eval = evaluate_cams_against_stations(jan_cams, jan_oaq)
    jan_eval.pop("matched_series", None)

    observed_station_ids = set(station_clean_df["station_id"].astype(str).unique())
    evaluated_pollutants = {
        str(c["parameter"]) for c in eval_res["comparisons"] if c.get("status") == "EVALUATED"
    }
    unobserved_pollutants = [p for p in CANONICAL_POLLUTANTS if p not in evaluated_pollutants]

    retired_stations_without_obs: list[dict[str, Any]] = []
    active_stations_without_obs: list[dict[str, Any]] = []
    stations_discovered_count = len(observed_station_ids)
    stations_parquet = repo_root / "data" / "processed" / "air_quality" / "kolkata_air_quality_stations.parquet"
    if stations_parquet.exists():
        stns_df = pd.read_parquet(stations_parquet)
        stations_discovered_count = int(len(stns_df))
        for _, r in stns_df.iterrows():
            sid = str(r["station_id"])
            if sid not in observed_station_ids:
                last_str = str(r.get("datetime_last_utc") or "")
                last_dt = pd.to_datetime(last_str, utc=True, errors="coerce")
                entry = {
                    "station_id": sid,
                    "name": str(r.get("name") or ""),
                    "provider": str(r.get("provider") or ""),
                    "datetime_last_utc": last_str,
                }
                if pd.notna(last_dt) and last_dt < pd.Timestamp("2025-01-01T00:00:00Z"):
                    retired_stations_without_obs.append(entry)
                else:
                    active_stations_without_obs.append(entry)

    if eval_res["evaluated_pairs"] == 0:
        classification = "BLOCKED"
    elif unobserved_pollutants or active_stations_without_obs:
        classification = "PARTIAL"
    else:
        classification = "COMPLETE"

    matched_parquet_rel = "data/curated/air_quality/kolkata_m4_9_matched_timeseries.parquet"
    if save_report and not matched_series.empty:
        matched_pq = repo_root / matched_parquet_rel
        matched_pq.parent.mkdir(parents=True, exist_ok=True)
        matched_series.to_parquet(matched_pq, index=False)
        _register_matched_view(matched_pq, root=repo_root)

    cams_grid_lat = float(cams_clean_df["latitude"].iloc[0])
    cams_grid_lon = float(cams_clean_df["longitude"].iloc[0])

    result: dict[str, Any] = {
        "stage": "M4.9_ground_truth_validation",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "classification": classification,
        "openaq_api_key_configured": api_key_present,
        "openaq_parquet": str(openaq_path) if openaq_path else None,
        "openaq_rows_found": len(station_clean_df),
        "matched_timeseries_rows": int(len(matched_series)),
        "cams_grid_coordinate": {"latitude": cams_grid_lat, "longitude": cams_grid_lon, "resolution": "~45 km"},
        "stations_discovered_count": stations_discovered_count,
        "station_count": station_quality.station_count,
        "stations_with_observations": sorted(observed_station_ids),
        "active_stations_without_observations": active_stations_without_obs,
        "retired_stations_without_2025_data": retired_stations_without_obs,
        "evaluated_pollutants": sorted(evaluated_pollutants),
        "unobserved_pollutants": unobserved_pollutants,
        "station_quality_summary": station_quality.model_dump(mode="json"),
        "jan_2025_baseline": jan_eval,
        **eval_res,
    }
    if save_report:
        out_path = repo_root / "artifacts" / "reports" / "air_quality" / "m4_9_ground_truth_validation.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        result["report_path"] = str(out_path)
    return result
