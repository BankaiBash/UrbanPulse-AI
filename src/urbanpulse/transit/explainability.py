"""Module 8.2 — Explainable AI (XAI) Engine for NYC MTA Transit Demand Forecasting."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.inspection import permutation_importance
from sklearn.pipeline import Pipeline

from urbanpulse.common.config import get_paths
from urbanpulse.geospatial.storage import sha256_file, write_json
from urbanpulse.transit.features import FORECAST_HORIZONS
from urbanpulse.transit.modelling import ALL_MODEL_FEATURES, prepare_horizon_matrix

FEATURE_METADATA: dict[str, dict[str, str]] = {
    "ridership": {"label": "Current Ridership at Origin", "category": "Recent Ridership", "unit": "pax/hr"},
    "transfers": {"label": "Current Transfers at Origin", "category": "Recent Ridership", "unit": "transfers/hr"},
    "ridership_lag_1h": {"label": "Ridership 1h Ago", "category": "Recent Ridership", "unit": "pax/hr"},
    "ridership_lag_2h": {"label": "Ridership 2h Ago", "category": "Recent Ridership", "unit": "pax/hr"},
    "ridership_lag_3h": {"label": "Ridership 3h Ago", "category": "Recent Ridership", "unit": "pax/hr"},
    "ridership_lag_6h": {"label": "Ridership 6h Ago", "category": "Recent Ridership", "unit": "pax/hr"},
    "ridership_lag_12h": {"label": "Ridership 12h Ago", "category": "Recent Ridership", "unit": "pax/hr"},
    "ridership_lag_24h": {"label": "Ridership 24h Ago", "category": "Recent Ridership", "unit": "pax/hr"},
    "ridership_lag_168h": {"label": "Ridership 168h Ago", "category": "Recent Ridership", "unit": "pax/hr"},
    "transfers_lag_1h": {"label": "Transfers 1h Ago", "category": "Recent Ridership", "unit": "transfers/hr"},
    "transfers_lag_24h": {"label": "Transfers 24h Ago", "category": "Recent Ridership", "unit": "transfers/hr"},
    "transfers_lag_168h": {"label": "Transfers 168h Ago", "category": "Recent Ridership", "unit": "transfers/hr"},
    "ridership_roll_mean_3h": {"label": "Rolling Mean Ridership (Past 3h)", "category": "Recent Ridership", "unit": "pax/hr"},
    "ridership_roll_std_3h": {"label": "Rolling Std Ridership (Past 3h)", "category": "Recent Ridership", "unit": "pax/hr"},
    "ridership_roll_mean_past_anchors": {"label": "Rolling Mean Ridership (Past Anchors)", "category": "Recent Ridership", "unit": "pax/hr"},
    "ridership_roll_std_past_anchors": {"label": "Rolling Std Ridership (Past Anchors)", "category": "Recent Ridership", "unit": "pax/hr"},
    "hour_local": {"label": "Local Hour (NYC)", "category": "Calendar & Holidays", "unit": "hour"},
    "day_of_week": {"label": "Day of Week", "category": "Calendar & Holidays", "unit": "index"},
    "is_weekend": {"label": "Weekend Indicator", "category": "Calendar & Holidays", "unit": "flag"},
    "month_local": {"label": "Local Month", "category": "Calendar & Holidays", "unit": "month"},
    "is_us_federal_holiday": {"label": "US Federal Holiday", "category": "Calendar & Holidays", "unit": "flag"},
    "hour_sin": {"label": "Hour Cyclical (sin)", "category": "Calendar & Holidays", "unit": "unitless"},
    "hour_cos": {"label": "Hour Cyclical (cos)", "category": "Calendar & Holidays", "unit": "unitless"},
    "dow_sin": {"label": "Weekday Cyclical (sin)", "category": "Calendar & Holidays", "unit": "unitless"},
    "dow_cos": {"label": "Weekday Cyclical (cos)", "category": "Calendar & Holidays", "unit": "unitless"},
    "temperature_2m": {"label": "Temperature (2m)", "category": "Weather", "unit": "°C"},
    "relative_humidity_2m": {"label": "Relative Humidity (2m)", "category": "Weather", "unit": "%"},
    "precipitation": {"label": "Precipitation", "category": "Weather", "unit": "mm"},
    "rain": {"label": "Rain", "category": "Weather", "unit": "mm"},
    "wind_speed_10m": {"label": "Wind Speed (10m)", "category": "Weather", "unit": "km/h"},
    "cloud_cover": {"label": "Cloud Cover", "category": "Weather", "unit": "%"},
    "weather_code": {"label": "WMO Weather Code", "category": "Weather", "unit": "code"},
    "latitude": {"label": "Station Latitude", "category": "Station Metadata", "unit": "deg"},
    "longitude": {"label": "Station Longitude", "category": "Station Metadata", "unit": "deg"},
    "station_train_mean_ridership": {"label": "Station Train Mean Ridership", "category": "Station Metadata", "unit": "pax/hr"},
    "borough_code": {"label": "Borough Code", "category": "Station Metadata", "unit": "code"},
    "seasonal_anchor_24h": {"label": "Target-Hour Ridership 24h Earlier", "category": "Seasonal Anchors", "unit": "pax/hr"},
    "seasonal_anchor_168h": {"label": "Target-Hour Ridership 168h Earlier", "category": "Seasonal Anchors", "unit": "pax/hr"},
}

XAI_LIMITATIONS: list[str] = [
    "Feature attributions reflect associative tree-split contributions (Saabas path decomposition), not causal effects.",
    "Tree-path decomposition is path-order dependent along decision trees and is not Shapley coalition-averaged.",
    "When raw model output is negative before 0.0 clipping, additive reconstruction reconciles to raw_prediction.",
    "Explanations apply strictly to the 386-station NYC MTA benchmark cohort; Kolkata ridership explanations are unsupported.",
]


def _decompose_hgb(est: HistGradientBoostingRegressor, x_row: np.ndarray) -> tuple[float, np.ndarray, float]:
    """Exact additive Saabas tree-path decomposition for HistGradientBoostingRegressor (supports NaN)."""
    contribs = np.zeros(len(x_row), dtype=np.float64)
    bias = float(est._baseline_prediction[0, 0])
    for pred_list in est._predictors:
        nodes = pred_list[0].nodes
        idx = 0
        bias += float(nodes[0]["value"])
        while not nodes[idx]["is_leaf"]:
            fidx = int(nodes[idx]["feature_idx"])
            val = x_row[fidx]
            if np.isnan(val):
                nxt = int(nodes[idx]["left"]) if nodes[idx]["missing_go_to_left"] else int(nodes[idx]["right"])
            elif val <= float(nodes[idx]["num_threshold"]):
                nxt = int(nodes[idx]["left"])
            else:
                nxt = int(nodes[idx]["right"])
            contribs[fidx] += float(nodes[nxt]["value"]) - float(nodes[idx]["value"])
            idx = nxt
    raw_pred = float(est.predict(x_row.reshape(1, -1))[0])
    return bias, contribs, raw_pred


def _decompose_rf_pipeline(pipe: Pipeline, x_df: pd.DataFrame) -> tuple[float, np.ndarray, float]:
    """Exact additive Saabas tree-path decomposition for SimpleImputer + RandomForestRegressor Pipeline."""
    if "model" not in pipe.named_steps or not isinstance(pipe.named_steps["model"], RandomForestRegressor):
        raise TypeError("Pipeline must contain a RandomForestRegressor step named 'model'.")
    rf: RandomForestRegressor = pipe.named_steps["model"]
    x_transformed = pipe.named_steps["imputer"].transform(x_df) if "imputer" in pipe.named_steps else x_df.to_numpy(dtype=np.float64)
    x_vec = np.asarray(x_transformed[0], dtype=np.float64)

    contribs = np.zeros(len(x_vec), dtype=np.float64)
    bias = 0.0
    for tree in rf.estimators_:
        tr = tree.tree_
        idx = 0
        bias += float(tr.value[0, 0, 0])
        while tr.children_left[idx] != -1:
            fidx = int(tr.feature[idx])
            nxt = int(tr.children_left[idx]) if x_vec[fidx] <= float(tr.threshold[idx]) else int(tr.children_right[idx])
            contribs[fidx] += float(tr.value[nxt, 0, 0]) - float(tr.value[idx, 0, 0])
            idx = nxt

    n_trees = float(len(rf.estimators_))
    contribs /= n_trees
    bias /= n_trees
    raw_pred = float(pipe.predict(x_df)[0])
    return bias, contribs, raw_pred


EXACT_ZERO_THRESHOLD = 1e-12
NEGLIGIBLE_DISPLAY_THRESHOLD = 5e-5
HIGH_PRECISION_THRESHOLD = 0.01


def format_contribution_display(contrib: float) -> tuple[str, str]:
    """Format contribution with precision awareness and return consistent direction label."""
    abs_val = abs(contrib)
    if abs_val <= EXACT_ZERO_THRESHOLD:
        return "0.00 pax/hr", "neutral"
    if abs_val < NEGLIGIBLE_DISPLAY_THRESHOLD:
        return "~0.0000 pax/hr (negligible)", "neutral"
    direction = "positive" if contrib > 0.0 else "negative"
    if abs_val < HIGH_PRECISION_THRESHOLD:
        return f"{contrib:+.4f} pax/hr", direction
    return f"{contrib:+.2f} pax/hr", direction


def _human_driver_text(feature_name: str, value: float | None, contrib: float, is_missing: bool) -> str:
    meta = FEATURE_METADATA.get(feature_name, {"label": feature_name, "unit": ""})
    label = meta["label"]
    unit = meta["unit"]
    formatted_c, _ = format_contribution_display(contrib)
    if is_missing:
        return f"{label} was missing (NaN) at origin; associated with {formatted_c} adjustment."
    val_str = f"{value:.2f}" if value is not None else "N/A"
    unit_str = f" {unit}" if unit and unit not in {"unitless", "flag", "code", "index"} else ""
    return f"{label} ({val_str}{unit_str}) associated with {formatted_c} relative to baseline."


def explain_local_prediction(bundle: dict[str, Any], x_row_df: pd.DataFrame) -> dict[str, Any]:
    """Compute validated, deterministic local feature attributions for a single-row feature DataFrame."""
    if tuple(bundle.get("feature_names", ())) != ALL_MODEL_FEATURES:
        raise ValueError("Model bundle feature_names do not match ALL_MODEL_FEATURES (38 features).")
    if list(x_row_df.columns) != list(ALL_MODEL_FEATURES):
        raise ValueError("Input feature matrix columns do not match ALL_MODEL_FEATURES ordering.")
    if len(x_row_df) != 1:
        raise ValueError(f"explain_local_prediction requires exactly 1 row, got {len(x_row_df)}.")

    est = bundle["estimator"]
    x_raw = x_row_df.iloc[0].to_numpy(dtype=np.float64)

    if isinstance(est, HistGradientBoostingRegressor):
        method = "tree_path_saabas_hist_gradient_boosting"
        bias, contribs, raw_pred = _decompose_hgb(est, x_raw)
    elif isinstance(est, Pipeline) and isinstance(est.named_steps.get("model"), RandomForestRegressor):
        method = "tree_path_saabas_random_forest"
        bias, contribs, raw_pred = _decompose_rf_pipeline(est, x_row_df)
    else:
        raise TypeError(f"Unsupported estimator type for M8.2 local XAI: {type(est).__name__}")

    recon = float(bias + np.sum(contribs))
    recon_error = abs(raw_pred - recon)
    if not np.isfinite(recon_error) or recon_error > 1e-4:
        raise RuntimeError(f"Additive reconstruction check failed: |raw - recon| = {recon_error:.6g}")

    total_abs = float(np.sum(np.abs(contribs)))
    missing_features: list[str] = []
    items: list[dict[str, Any]] = []

    for idx, fname in enumerate(ALL_MODEL_FEATURES):
        raw_val = x_raw[idx]
        is_missing = bool(np.isnan(raw_val))
        if is_missing:
            missing_features.append(fname)
        val_out: float | None = None if is_missing else round(float(raw_val), 4)
        c_val = float(contribs[idx])
        rel_imp = round(abs(c_val) / total_abs, 4) if total_abs > 0.0 else 0.0
        _, direction = format_contribution_display(c_val)
        meta = FEATURE_METADATA[fname]
        items.append(
            {
                "feature": fname,
                "label": meta["label"],
                "category": meta["category"],
                "value": val_out,
                "is_missing": is_missing,
                "contribution": c_val,
                "relative_importance": rel_imp,
                "direction": direction,
                "explanation": _human_driver_text(fname, val_out, c_val, is_missing),
            }
        )

    items.sort(key=lambda d: abs(float(d["contribution"])), reverse=True)
    clipped_pred = round(float(max(0.0, raw_pred)), 2)

    return {
        "method": method,
        "feature_order_verified": True,
        "feature_count": len(ALL_MODEL_FEATURES),
        "base_value": round(bias, 2),
        "raw_prediction": round(raw_pred, 2),
        "clipped_prediction": clipped_pred,
        "clipping_applied": raw_pred < 0.0,
        "reconstruction_error": float(f"{recon_error:.3e}"),
        "missing_features": missing_features,
        "contributions": items,
        "limitations": XAI_LIMITATIONS,
    }


def compute_global_permutation_importance(
    *,
    root: Path | None = None,
    n_eval_samples: int = 5000,
    n_repeats: int = 3,
    random_seed: int = 42,
) -> dict[str, Any]:
    """Compute global validation-set permutation importance across all 5 M7.4 selected models."""
    from app.services.transit_service import load_verified_model

    paths = get_paths(root)
    curated_dir = paths.data_curated / "transit"
    reports_dir = paths.root / "artifacts" / "reports" / "transit"
    reports_dir.mkdir(parents=True, exist_ok=True)

    eval_report_path = reports_dir / "m7_4_evaluation_report.json"
    report_json = json.loads(eval_report_path.read_text(encoding="utf-8"))
    selected_models = report_json["selected_models"]

    val_pq = curated_dir / "nyc_mta_features_val.parquet"
    train_pq = curated_dir / "nyc_mta_features_train.parquet"
    val_df = pd.read_parquet(val_pq)
    train_tail = pd.read_parquet(
        train_pq, columns=["station_complex_id", "timestamp_utc", "ridership"]
    )

    horizons_out: dict[str, Any] = {}
    for h in FORECAST_HORIZONS:
        sel_name = str(selected_models[f"{h}h"]["selected_model"])
        bundle, sha = load_verified_model(sel_name, h, root=root)
        tcol = f"target_{h}h"
        eligible = val_df[val_df[tcol].notna()].copy()
        if len(eligible) > n_eval_samples:
            eligible = eligible.sample(n=n_eval_samples, random_state=random_seed)

        x_val = prepare_horizon_matrix(eligible, h, bundle["encoders"], history_df=train_tail)
        y_val = eligible[tcol].to_numpy(dtype=np.float64)

        pi = permutation_importance(
            bundle["estimator"],
            x_val,
            y_val,
            n_repeats=n_repeats,
            random_state=random_seed,
            scoring="neg_root_mean_squared_error",
            n_jobs=-1,
        )
        means = pi.importances_mean
        stds = pi.importances_std
        pos_total = float(np.sum(np.maximum(means, 0.0)))

        ranked: list[dict[str, Any]] = []
        for idx, fname in enumerate(ALL_MODEL_FEATURES):
            m_val = float(means[idx])
            s_val = float(stds[idx])
            rel = round(max(0.0, m_val) / pos_total, 4) if pos_total > 0.0 else 0.0
            meta = FEATURE_METADATA[fname]
            ranked.append(
                {
                    "feature": fname,
                    "label": meta["label"],
                    "category": meta["category"],
                    "importance_rmse_delta": round(m_val, 3),
                    "importance_std": round(s_val, 3),
                    "relative_importance": rel,
                }
            )
        ranked.sort(key=lambda d: float(d["importance_rmse_delta"]), reverse=True)

        horizons_out[f"{h}h"] = {
            "horizon_hours": h,
            "model": sel_name,
            "artifact_sha256": sha,
            "method": "validation_permutation_importance_rmse",
            "n_eval_samples": int(len(x_val)),
            "n_repeats": n_repeats,
            "features": ranked,
        }

    out = {
        "stage": "M8_2_Transit_Global_XAI",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "benchmark_scope": "NYC MTA 386-station primary cohort (validation split only; test split untouched). Does not represent Kolkata.",
        "random_seed": random_seed,
        "val_parquet_sha256": sha256_file(val_pq),
        "limitations": XAI_LIMITATIONS,
        "horizons": horizons_out,
    }
    write_json(reports_dir / "m8_2_global_xai.json", out)
    return out
