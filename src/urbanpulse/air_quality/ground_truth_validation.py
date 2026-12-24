"""Module 4.9 — Ground-Truth Station Validation & CAMS-vs-Station Audit Pipeline.

Strictly separates `REAL_OBSERVED` ground-station observations (OpenAQ v3 / CPCB)
from `MODEL_PREDICTED` Copernicus CAMS grid estimates. Never fabricates missing
station rows and reports `BLOCKED` (`PENDING_CREDENTIALS`) when no ground-truth
observations exist locally.
"""

from __future__ import annotations

import json
import math
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from urbanpulse.air_quality.data_engineering import (
    CANONICAL_POLLUTANTS,
    haversine_km,
    load_cams_dataset,
    load_openaq_dataset,
    validate_and_clean_aq_frame,
)
from urbanpulse.common.config import load_env_file
from urbanpulse.common.provenance import DataType


def evaluate_cams_against_stations(
    cams_clean_df: pd.DataFrame,
    station_clean_df: pd.DataFrame,
    *,
    max_distance_km: float = 50.0,
    min_samples: int = 24,
) -> dict[str, Any]:
    """Evaluate CAMS (`MODEL_PREDICTED`) against ground stations (`REAL_OBSERVED`).

    Evaluates each `(station_id, parameter)` independently without pooling stations
    or merging CAMS into ground-truth records. Only computes metrics where Haversine
    distance <= `max_distance_km` and exact hourly UTC overlap >= `min_samples`.
    """
    if cams_clean_df.empty or station_clean_df.empty:
        return {
            "status": "BLOCKED",
            "reason": "Empty CAMS or ground-station dataset.",
            "comparisons": [],
        }

    # Verify provenance separation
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
        valid = merged.dropna(subset=["value", "cams_value"])
        n_matched = int(len(valid))
        if n_matched < min_samples:
            comparisons.append(
                {
                    "station_id": str(stn_id),
                    "station_name": stn_name,
                    "parameter": str(param),
                    "distance_to_cams_km": dist_km,
                    "status": "INSUFFICIENT_OVERLAP",
                    "n_matched_hours": n_matched,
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
                "parameter": str(param),
                "unit": "µg/m³",
                "distance_to_cams_km": dist_km,
                "status": "EVALUATED",
                "n_matched_hours": n_matched,
                "mae": mae,
                "rmse": rmse,
                "bias_cams_minus_station": bias,
                "pearson_r": pearson_r,
                "spearman_rho": spearman_rho,
            }
        )

    evaluated_count = sum(1 for c in comparisons if c["status"] == "EVALUATED")
    return {
        "status": "COMPLETE" if evaluated_count > 0 else "PARTIALLY_COMPLETE",
        "evaluated_pairs": evaluated_count,
        "comparisons": comparisons,
    }


def run_ground_truth_validation(
    root: Path | None = None,
    *,
    save_report: bool = False,
) -> dict[str, Any]:
    """Audit OpenAQ credentials & run CAMS-vs-station validation if ground truth exists."""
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

    cams_raw_df, _ = load_cams_dataset(repo_root)
    cams_clean_df, _ = validate_and_clean_aq_frame(
        cams_raw_df,
        dataset_id="kolkata_air_quality_cams",
        data_type=DataType.MODEL_PREDICTED,
        source_name="Open-Meteo Air Quality API (Copernicus CAMS)",
    )
    station_clean_df, station_quality = validate_and_clean_aq_frame(
        openaq_raw_df,
        dataset_id="air_quality_observations",
        data_type=DataType.REAL_OBSERVED,
        source_name="OpenAQ API v3 (CPCB / WBPCB)",
    )

    eval_res = evaluate_cams_against_stations(cams_clean_df, station_clean_df)

    observed_station_ids = set(station_clean_df["station_id"].astype(str).unique())
    evaluated_pollutants = {
        str(c["parameter"]) for c in eval_res["comparisons"] if c.get("status") == "EVALUATED"
    }
    unobserved_pollutants = [p for p in CANONICAL_POLLUTANTS if p not in evaluated_pollutants]

    stations_without_obs: list[dict[str, Any]] = []
    stations_discovered_count = len(observed_station_ids)
    stations_parquet = repo_root / "data" / "processed" / "air_quality" / "kolkata_air_quality_stations.parquet"
    if stations_parquet.exists():
        stns_df = pd.read_parquet(stations_parquet)
        stations_discovered_count = int(len(stns_df))
        for _, r in stns_df.iterrows():
            sid = str(r["station_id"])
            if sid not in observed_station_ids:
                stations_without_obs.append(
                    {
                        "station_id": sid,
                        "name": str(r.get("name") or ""),
                        "provider": str(r.get("provider") or ""),
                        "datetime_last_utc": str(r.get("datetime_last_utc") or ""),
                    }
                )

    if eval_res["evaluated_pairs"] == 0:
        classification = "BLOCKED"
    elif unobserved_pollutants or stations_without_obs:
        classification = "PARTIAL"
    else:
        classification = "COMPLETE"

    result: dict[str, Any] = {
        "stage": "M4.9_ground_truth_validation",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "classification": classification,
        "openaq_api_key_configured": api_key_present,
        "openaq_parquet": str(openaq_path) if openaq_path else None,
        "openaq_rows_found": len(station_clean_df),
        "stations_discovered_count": stations_discovered_count,
        "station_count": station_quality.station_count,
        "stations_with_observations": sorted(observed_station_ids),
        "stations_without_observations": stations_without_obs,
        "evaluated_pollutants": sorted(evaluated_pollutants),
        "unobserved_pollutants": unobserved_pollutants,
        "station_quality_summary": station_quality.model_dump(mode="json"),
        **eval_res,
    }
    if save_report:
        out_path = repo_root / "artifacts" / "reports" / "air_quality" / "m4_9_ground_truth_validation.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        result["report_path"] = str(out_path)
    return result
