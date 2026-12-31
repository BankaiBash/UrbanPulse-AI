"""Module 7.4 — Transit Demand Forecasting Models & Evaluation (NYC MTA Benchmark)."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from urbanpulse.common.config import get_paths
from urbanpulse.geospatial.storage import sha256_file, write_json
from urbanpulse.transit.features import (
    FORECAST_HORIZONS,
    compute_seasonal_naive_predictions,
)

BASE_NUMERIC_FEATURES: tuple[str, ...] = (
    "ridership",
    "transfers",
    "ridership_lag_1h",
    "ridership_lag_2h",
    "ridership_lag_3h",
    "ridership_lag_6h",
    "ridership_lag_12h",
    "ridership_lag_24h",
    "ridership_lag_168h",
    "transfers_lag_1h",
    "transfers_lag_24h",
    "transfers_lag_168h",
    "ridership_roll_mean_3h",
    "ridership_roll_std_3h",
    "ridership_roll_mean_past_anchors",
    "ridership_roll_std_past_anchors",
    "hour_local",
    "day_of_week",
    "is_weekend",
    "month_local",
    "is_us_federal_holiday",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "rain",
    "wind_speed_10m",
    "cloud_cover",
    "weather_code",
    "latitude",
    "longitude",
)

TRAIN_ENCODED_FEATURES: tuple[str, ...] = (
    "station_train_mean_ridership",
    "borough_code",
    "seasonal_anchor_24h",
    "seasonal_anchor_168h",
)

ALL_MODEL_FEATURES: tuple[str, ...] = BASE_NUMERIC_FEATURES + TRAIN_ENCODED_FEATURES

RANDOM_SEED = 42


def _compute_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, Any]:
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    r2 = float(r2_score(y_true, y_pred)) if len(y_true) > 1 and np.std(y_true) > 0 else 0.0
    return {
        "n_samples": int(len(y_true)),
        "mae": round(mae, 2),
        "rmse": round(rmse, 2),
        "r2": round(r2, 4),
    }


def fit_train_encoders(train_df: pd.DataFrame) -> dict[str, Any]:
    """Fit station mean ridership and borough ordinal mapping strictly on train data."""
    station_means = (
        train_df.groupby(train_df["station_complex_id"].astype(str))["ridership"]
        .mean()
        .dropna()
        .to_dict()
    )
    global_mean = float(train_df["ridership"].mean())
    boroughs = sorted(train_df["borough"].dropna().astype(str).unique().tolist())
    borough_map = {b: idx for idx, b in enumerate(boroughs)}
    return {
        "station_means": {str(k): float(v) for k, v in station_means.items()},
        "global_mean": global_mean,
        "borough_map": borough_map,
    }


def prepare_horizon_matrix(
    df: pd.DataFrame,
    horizon_hours: int,
    encoders: dict[str, Any],
    history_df: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Build causal feature matrix for horizon h with exact UTC seasonal anchors <= t."""
    work = pd.DataFrame(index=df.index)
    for col in BASE_NUMERIC_FEATURES:
        work[col] = df[col].to_numpy(dtype=np.float32)

    sids = df["station_complex_id"].astype(str)
    station_means: dict[str, float] = encoders["station_means"]
    global_mean: float = float(encoders["global_mean"])
    borough_map: dict[str, int] = encoders["borough_map"]

    work["station_train_mean_ridership"] = (
        sids.map(station_means).fillna(global_mean).to_numpy(dtype=np.float32)
    )
    work["borough_code"] = (
        df["borough"].astype(str).map(borough_map).fillna(-1).to_numpy(dtype=np.float32)
    )
    work["seasonal_anchor_24h"] = compute_seasonal_naive_predictions(
        df, horizon_hours, 24, history_df=history_df
    ).to_numpy(dtype=np.float32)
    work["seasonal_anchor_168h"] = compute_seasonal_naive_predictions(
        df, horizon_hours, 168, history_df=history_df
    ).to_numpy(dtype=np.float32)
    return work


def _eligible_eval_mask(
    df: pd.DataFrame, x_df: pd.DataFrame, target_col: str
) -> pd.Series:
    """Ensure identical eligible rows across Persistence, Seasonal-Naive, and ML models."""
    return (
        df[target_col].notna()
        & df["ridership"].notna()
        & x_df["seasonal_anchor_24h"].notna()
        & x_df["seasonal_anchor_168h"].notna()
    )


def _build_estimators(random_seed: int = RANDOM_SEED) -> dict[str, Any]:
    return {
        "ridge": Pipeline(
            steps=[
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("model", Ridge(alpha=10.0, random_state=random_seed)),
            ]
        ),
        "random_forest": Pipeline(
            steps=[
                ("imputer", SimpleImputer(strategy="median")),
                (
                    "model",
                    RandomForestRegressor(
                        n_estimators=50,
                        max_depth=16,
                        max_samples=200_000,
                        min_samples_leaf=5,
                        random_state=random_seed,
                        n_jobs=-1,
                    ),
                ),
            ]
        ),
        "hist_gradient_boosting": HistGradientBoostingRegressor(
            max_iter=200,
            max_depth=8,
            learning_rate=0.08,
            min_samples_leaf=20,
            random_state=random_seed,
        ),
    }


def _station_level_summary(
    eval_meta: pd.DataFrame, y_true: np.ndarray, y_pred: np.ndarray
) -> dict[str, Any]:
    frame = pd.DataFrame(
        {
            "station_complex_id": eval_meta["station_complex_id"].astype(str).to_numpy(),
            "station_complex": eval_meta["station_complex"].astype(str).to_numpy(),
            "borough": eval_meta["borough"].astype(str).to_numpy(),
            "abs_err": np.abs(y_pred - y_true),
            "sq_err": (y_pred - y_true) ** 2,
        }
    )
    grouped = (
        frame.groupby(["station_complex_id", "station_complex", "borough"], as_index=False)
        .agg(
            n_samples=("abs_err", "count"),
            mae=("abs_err", "mean"),
            mse=("sq_err", "mean"),
        )
    )
    grouped["rmse"] = np.sqrt(grouped["mse"])
    grouped["mae"] = grouped["mae"].round(2)
    grouped["rmse"] = grouped["rmse"].round(2)

    top_worst = grouped.sort_values("rmse", ascending=False).head(5)[
        ["station_complex_id", "station_complex", "borough", "n_samples", "mae", "rmse"]
    ]
    top_best = grouped.sort_values("rmse", ascending=True).head(5)[
        ["station_complex_id", "station_complex", "borough", "n_samples", "mae", "rmse"]
    ]
    return {
        "station_count": int(len(grouped)),
        "median_station_mae": round(float(grouped["mae"].median()), 2),
        "p90_station_mae": round(float(grouped["mae"].quantile(0.90)), 2),
        "median_station_rmse": round(float(grouped["rmse"].median()), 2),
        "p90_station_rmse": round(float(grouped["rmse"].quantile(0.90)), 2),
        "highest_rmse_stations": top_worst.to_dict(orient="records"),
        "lowest_rmse_stations": top_best.to_dict(orient="records"),
    }


def train_and_evaluate_m7_models(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    test_df: pd.DataFrame,
    *,
    models_dir: Path,
    horizons: tuple[int, ...] = FORECAST_HORIZONS,
    estimators_override: dict[str, Any] | None = None,
    random_seed: int = RANDOM_SEED,
) -> dict[str, Any]:
    """Train baselines & ML models on train, select on val RMSE, evaluate once on test."""
    models_dir.mkdir(parents=True, exist_ok=True)
    encoders = fit_train_encoders(train_df)

    # Tail history windows strictly <= split start for exact UTC seasonal anchors
    train_tail = train_df[["station_complex_id", "timestamp_utc", "ridership"]].copy()
    val_tail = val_df[["station_complex_id", "timestamp_utc", "ridership"]].copy()

    validation_results: list[dict[str, Any]] = []
    test_results: list[dict[str, Any]] = []
    selected_models: dict[str, Any] = {}
    station_summaries: dict[str, Any] = {}
    model_registry: list[dict[str, Any]] = []

    for h in horizons:
        tcol = f"target_{h}h"
        train_valid = train_df[tcol].notna()
        tr_sub = train_df.loc[train_valid]
        x_train = prepare_horizon_matrix(tr_sub, h, encoders, history_df=None)
        y_train = tr_sub[tcol].to_numpy(dtype=np.float64)

        x_val_all = prepare_horizon_matrix(val_df, h, encoders, history_df=train_tail)
        val_mask = _eligible_eval_mask(val_df, x_val_all, tcol)
        x_val = x_val_all.loc[val_mask]
        y_val = val_df.loc[val_mask, tcol].to_numpy(dtype=np.float64)

        x_test_all = prepare_horizon_matrix(test_df, h, encoders, history_df=val_tail)
        test_mask = _eligible_eval_mask(test_df, x_test_all, tcol)
        x_test = x_test_all.loc[test_mask]
        y_test = test_df.loc[test_mask, tcol].to_numpy(dtype=np.float64)

        # Non-learned baselines on identical eligible validation & test rows
        val_candidates: dict[str, tuple[dict[str, Any], np.ndarray]] = {}
        test_preds_by_model: dict[str, np.ndarray] = {}

        for bname, val_pred, test_pred in (
            (
                "persistence_t",
                val_df.loc[val_mask, "ridership"].to_numpy(dtype=np.float64),
                test_df.loc[test_mask, "ridership"].to_numpy(dtype=np.float64),
            ),
            (
                "seasonal_naive_24h",
                x_val["seasonal_anchor_24h"].to_numpy(dtype=np.float64),
                x_test["seasonal_anchor_24h"].to_numpy(dtype=np.float64),
            ),
            (
                "seasonal_naive_168h",
                x_val["seasonal_anchor_168h"].to_numpy(dtype=np.float64),
                x_test["seasonal_anchor_168h"].to_numpy(dtype=np.float64),
            ),
        ):
            vm = _compute_metrics(y_val, val_pred)
            validation_results.append({"horizon_hours": h, "model": bname, "kind": "baseline", **vm})
            val_candidates[bname] = (vm, val_pred)
            test_preds_by_model[bname] = test_pred

        # Fit ML models strictly on train_df
        estimators = (
            estimators_override
            if estimators_override is not None
            else _build_estimators(random_seed=random_seed)
        )
        for mname, est in estimators.items():
            t0 = time.perf_counter()
            est.fit(x_train, y_train)
            train_sec = round(time.perf_counter() - t0, 2)

            val_pred = np.clip(est.predict(x_val), 0.0, None)
            vm = _compute_metrics(y_val, val_pred)
            validation_results.append(
                {
                    "horizon_hours": h,
                    "model": mname,
                    "kind": "ml",
                    "train_samples": int(len(x_train)),
                    "training_seconds": train_sec,
                    **vm,
                }
            )
            val_candidates[mname] = (vm, val_pred)

            artifact_path = models_dir / f"m7_4_{mname}_h{h}.joblib"
            joblib.dump(
                {
                    "estimator": est,
                    "encoders": encoders,
                    "feature_names": list(ALL_MODEL_FEATURES),
                    "horizon_hours": h,
                    "model_name": mname,
                    "random_seed": random_seed,
                    "trained_at_utc": datetime.now(UTC).isoformat(),
                },
                artifact_path,
                compress=3,
            )
            model_registry.append(
                {
                    "horizon_hours": h,
                    "model": mname,
                    "artifact_path": artifact_path.name,
                    "sha256": sha256_file(artifact_path),
                    "train_samples": int(len(x_train)),
                    "training_seconds": train_sec,
                }
            )
            test_preds_by_model[mname] = np.clip(est.predict(x_test), 0.0, None)

        # Select best model on validation RMSE
        best_name = min(val_candidates, key=lambda k: val_candidates[k][0]["rmse"])
        best_val_metrics = val_candidates[best_name][0]
        best_baseline_name = min(
            ("persistence_t", "seasonal_naive_24h", "seasonal_naive_168h"),
            key=lambda k: val_candidates[k][0]["rmse"],
        )
        best_baseline_rmse = val_candidates[best_baseline_name][0]["rmse"]

        # One-shot untouched test evaluation
        for mname, test_pred in test_preds_by_model.items():
            tm = _compute_metrics(y_test, test_pred)
            test_results.append(
                {
                    "horizon_hours": h,
                    "model": mname,
                    "kind": "baseline"
                    if mname in {"persistence_t", "seasonal_naive_24h", "seasonal_naive_168h"}
                    else "ml",
                    "selected_on_val": mname == best_name,
                    **tm,
                }
            )

        best_test_metrics = _compute_metrics(y_test, test_preds_by_model[best_name])
        selected_models[f"{h}h"] = {
            "horizon_hours": h,
            "selected_model": best_name,
            "selection_criterion": "lowest_validation_rmse",
            "best_baseline": best_baseline_name,
            "best_baseline_val_rmse": best_baseline_rmse,
            "val_metrics": best_val_metrics,
            "test_metrics": best_test_metrics,
            "beats_all_baselines_on_val": best_name
            not in {"persistence_t", "seasonal_naive_24h", "seasonal_naive_168h"},
        }
        station_summaries[f"{h}h"] = _station_level_summary(
            test_df.loc[test_mask, ["station_complex_id", "station_complex", "borough"]],
            y_test,
            test_preds_by_model[best_name],
        )

    return {
        "stage": "M7_4_Transit_Demand_Forecasting",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "benchmark_scope": "NYC MTA hourly subway ridership (386-station >=95% coverage cohort). Does not represent Kolkata.",
        "random_seed": random_seed,
        "feature_count": len(ALL_MODEL_FEATURES),
        "feature_names": list(ALL_MODEL_FEATURES),
        "horizons_hours": list(horizons),
        "validation_results": validation_results,
        "selected_models": selected_models,
        "test_results": test_results,
        "station_test_summaries": station_summaries,
        "model_registry": model_registry,
    }


def run_m7_4_modelling(
    *,
    root: Path | None = None,
    track_experiment: bool = False,
    tracker_dir: Path | None = None,
) -> dict[str, Any]:
    """Load M7.3 feature Parquets, train/select M7.4 models, and persist artifacts & report."""
    paths = get_paths(root)
    curated_dir = paths.data_curated / "transit"
    models_dir = paths.root / "artifacts" / "models" / "transit"
    reports_dir = paths.root / "artifacts" / "reports" / "transit"
    reports_dir.mkdir(parents=True, exist_ok=True)

    train_pq = curated_dir / "nyc_mta_features_train.parquet"
    val_pq = curated_dir / "nyc_mta_features_val.parquet"
    test_pq = curated_dir / "nyc_mta_features_test.parquet"

    train_df = pd.read_parquet(train_pq)
    val_df = pd.read_parquet(val_pq)
    test_df = pd.read_parquet(test_pq)

    report = train_and_evaluate_m7_models(
        train_df, val_df, test_df, models_dir=models_dir
    )
    report["dataset_fingerprints"] = {
        "train_parquet_sha256": sha256_file(train_pq),
        "val_parquet_sha256": sha256_file(val_pq),
        "test_parquet_sha256": sha256_file(test_pq),
    }

    write_json(
        models_dir / "model_registry.json",
        {
            "generated_at_utc": report["generated_at_utc"],
            "random_seed": report["random_seed"],
            "models": report["model_registry"],
        },
    )
    write_json(reports_dir / "m7_4_evaluation_report.json", report)
    if track_experiment:
        from urbanpulse.mlops.adapters import import_m7_transit_experiments
        from urbanpulse.mlops.tracker import ExperimentTracker

        import_m7_transit_experiments(ExperimentTracker(tracker_dir, repo_root=paths.root), root=paths.root)
    return report
