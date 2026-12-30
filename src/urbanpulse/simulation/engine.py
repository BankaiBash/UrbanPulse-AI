"""Module 9.2 — Read-only, SHA-256-verified Urban What-if Scenario Simulation Engine."""

from __future__ import annotations

import json
import math
import threading
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import duckdb
import joblib
import numpy as np
import pandas as pd

from urbanpulse.air_quality.advanced_models import load_trusted_aq_model
from urbanpulse.air_quality.features import build_aq_feature_splits
from urbanpulse.common.config import get_paths
from urbanpulse.geospatial.storage import sha256_file
from urbanpulse.simulation.catalog import get_scenario_catalog
from urbanpulse.simulation.models import (
    DomainCatalogEntry,
    ModelIntegrityError,
    PerturbationSpec,
    ScenarioArtifactUnavailableError,
    ScenarioCompareRequest,
    ScenarioCompareResult,
    ScenarioComparisonItem,
    ScenarioEntityNotFoundError,
    ScenarioProvenance,
    ScenarioRequest,
    ScenarioResult,
    ScenarioValidationError,
    ScenarioWarning,
    ScenarioXAIComparison,
    ShockMode,
    XAIContributionShift,
)
from urbanpulse.simulation.transforms import (
    apply_kolkata_aq_perturbations,
    apply_la_traffic_perturbations,
    apply_nyc_transit_perturbations,
)
from urbanpulse.simulation.validators import (
    validate_origin_timestamp_utc,
    validate_scenario_request,
)
from urbanpulse.traffic.advanced_models import ADVANCED_MODEL_FEATURES, load_trusted_traffic_model
from urbanpulse.traffic.baselines import DEFAULT_LINEAR_FEATURES
from urbanpulse.transit.explainability import explain_local_prediction, format_contribution_display
from urbanpulse.transit.features import FORECAST_HORIZONS
from urbanpulse.transit.modelling import ALL_MODEL_FEATURES, prepare_horizon_matrix

_CACHE_LOCK = threading.RLock()
_TRANSIT_MODEL_CACHE: dict[tuple[str, str, int, str], dict[str, Any]] = {}
_AQ_MODEL_CACHE: dict[tuple[str, str], Any] = {}
_TRAFFIC_MODEL_CACHE: dict[tuple[str, str], Any] = {}

DST_GAP_ISO = "2026-11-01T05:00:00+00:00"
PCT_THRESHOLDS: dict[str, float] = {
    "nyc_transit": 1.0,
    "kolkata_air_quality": 0.5,
    "la_traffic": 0.5,
}


def clear_simulation_caches() -> None:
    """Clear all in-memory verified model and report caches (used in tests)."""
    with _CACHE_LOCK:
        _TRANSIT_MODEL_CACHE.clear()
        _AQ_MODEL_CACHE.clear()
        _TRAFFIC_MODEL_CACHE.clear()
    _load_json_cached.cache_clear()


@lru_cache(maxsize=16)
def _load_json_cached(path_str: str, mtime_ns: int) -> dict[str, Any]:
    _ = mtime_ns
    return dict(json.loads(Path(path_str).read_text(encoding="utf-8")))


def _read_json(path: Path, label: str) -> dict[str, Any]:
    if not path.exists():
        raise ScenarioArtifactUnavailableError(f"Required {label} artifact is unavailable: {path.name}")
    st = path.stat()
    return _load_json_cached(str(path.resolve()), int(st.st_mtime_ns))


def _escape_pq(path: Path) -> str:
    return str(path.resolve()).replace("'", "''")


def _extract_baseline_features(
    x_baseline: pd.DataFrame,
    entry: DomainCatalogEntry,
) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for var in entry.variables:
        if var.name in x_baseline.columns:
            raw = x_baseline[var.name].iloc[0]
            if raw is None or pd.isna(raw):
                out[var.name] = None
            else:
                val = float(raw)
                out[var.name] = round(val, 4) if math.isfinite(val) else None
        else:
            out[var.name] = None
    return out


def compute_safe_pct_change(
    baseline: float,
    scenario: float,
    *,
    threshold: float,
) -> tuple[float | None, str | None]:
    """Compute percentage difference safely, avoiding division near zero and non-finite values."""
    if not (math.isfinite(baseline) and math.isfinite(scenario)):
        raise ScenarioValidationError(
            "Model produced a non-finite prediction.",
            code="NON_FINITE_PREDICTION",
        )
    if abs(baseline) < threshold:
        return (
            None,
            f"PERCENTAGE_UNDEFINED_NEAR_ZERO: |baseline| ({baseline:.4f}) < threshold ({threshold}).",
        )
    pct = ((scenario - baseline) / baseline) * 100.0
    if not math.isfinite(pct):
        return (None, "PERCENTAGE_UNDEFINED_NON_FINITE")
    return (round(pct, 2), None)


def load_verified_transit_bundle(
    model_name: str,
    horizon_hours: int,
    *,
    root: Path | None = None,
) -> tuple[dict[str, Any], str]:
    """Verify SHA-256 against model_registry.json before loading a persisted M7 .joblib bundle."""
    if horizon_hours not in FORECAST_HORIZONS:
        raise ScenarioValidationError(
            f"Unsupported NYC transit horizon_hours={horizon_hours}. Supported: {list(FORECAST_HORIZONS)}."
        )
    models_dir = get_paths(root).root / "artifacts" / "models" / "transit"
    registry = _read_json(models_dir / "model_registry.json", "M7.4 model registry")
    matches = [
        m
        for m in registry.get("models", [])
        if m.get("model") == model_name and int(m.get("horizon_hours", -1)) == horizon_hours
    ]
    if not matches:
        raise ScenarioArtifactUnavailableError(
            f"No registered M7.4 model for model={model_name!r}, horizon_hours={horizon_hours}."
        )
    entry = matches[0]
    expected_sha = str(entry["sha256"])
    artifact_path = models_dir / str(entry["artifact_path"])
    if not artifact_path.exists():
        raise ScenarioArtifactUnavailableError(f"Missing M7.4 model artifact: {artifact_path.name}")

    cache_key = (str(artifact_path.resolve()), model_name, horizon_hours, expected_sha)
    with _CACHE_LOCK:
        if cache_key in _TRANSIT_MODEL_CACHE:
            return _TRANSIT_MODEL_CACHE[cache_key], expected_sha

    actual_sha = sha256_file(artifact_path)
    if actual_sha != expected_sha:
        raise ModelIntegrityError(
            f"SHA-256 mismatch for {artifact_path.name}: artifact integrity check failed.",
            details={"artifact": artifact_path.name},
        )
    bundle = joblib.load(artifact_path)
    if (
        not isinstance(bundle, dict)
        or "estimator" not in bundle
        or "encoders" not in bundle
        or tuple(bundle.get("feature_names", ())) != ALL_MODEL_FEATURES
    ):
        raise ModelIntegrityError(
            f"Invalid M7.4 model bundle structure or feature ordering in {artifact_path.name}.",
            details={"artifact": artifact_path.name},
        )

    with _CACHE_LOCK:
        _TRANSIT_MODEL_CACHE[cache_key] = bundle
    return bundle, expected_sha


def load_verified_aq_estimator(
    pollutant: str,
    horizon_hours: int,
    model_name: str,
    *,
    root: Path | None = None,
) -> tuple[Any, str]:
    """Verify SHA-256 against both M4.5 registry and sidecar before loading an AQ estimator."""
    art_dir = (
        get_paths(root).root
        / "artifacts"
        / "models"
        / "air_quality"
        / "kolkata_air_quality_cams"
        / "m4_5_advanced"
    )
    registry = _read_json(art_dir / "model_registry.json", "M4.5 model registry")
    fname = f"{pollutant}_h{horizon_hours}_{model_name}.joblib"
    model_path = art_dir / "models" / fname
    if not model_path.exists():
        raise ScenarioArtifactUnavailableError(f"Missing M4.5 model artifact: {fname}")

    expected_sha = str(registry.get("model_sha256", {}).get(fname, ""))
    if not expected_sha:
        raise ModelIntegrityError(f"Model '{fname}' is missing from M4.5 model_registry.json.")

    cache_key = (str(model_path.resolve()), expected_sha)
    with _CACHE_LOCK:
        if cache_key in _AQ_MODEL_CACHE:
            return _AQ_MODEL_CACHE[cache_key], expected_sha

    actual_sha = sha256_file(model_path)
    if actual_sha != expected_sha:
        raise ModelIntegrityError(
            f"SHA-256 mismatch against registry for {fname}.",
            details={"artifact": fname},
        )
    try:
        estimator = load_trusted_aq_model(model_path)
    except ValueError as exc:
        raise ModelIntegrityError(str(exc), details={"artifact": fname}) from exc
    except FileNotFoundError as exc:
        raise ScenarioArtifactUnavailableError(str(exc)) from exc

    with _CACHE_LOCK:
        _AQ_MODEL_CACHE[cache_key] = estimator
    return estimator, expected_sha


def load_verified_traffic_estimator(
    model_name: str,
    horizon_minutes: int,
    *,
    root: Path | None = None,
) -> tuple[Any, str]:
    """Safely load a verified M3 METR-LA traffic estimator from inside trusted artifact dirs."""
    traffic_root = (get_paths(root).root / "artifacts" / "models" / "traffic").resolve()
    if model_name == "linear_regression":
        path = traffic_root / "metr_la" / "m3_4_baselines" / f"linear_regression_{horizon_minutes}m.joblib"
        resolved = path.resolve()
        try:
            resolved.relative_to(traffic_root)
        except ValueError as exc:
            raise ModelIntegrityError("Traffic model path escapes trusted artifacts directory.") from exc
        if not resolved.exists():
            raise ScenarioArtifactUnavailableError(f"Missing M3.4 model artifact: {resolved.name}")
        digest = sha256_file(resolved)
        cache_key = (str(resolved), digest)
        with _CACHE_LOCK:
            if cache_key in _TRAFFIC_MODEL_CACHE:
                return _TRAFFIC_MODEL_CACHE[cache_key], digest
        model = joblib.load(resolved)
        with _CACHE_LOCK:
            _TRAFFIC_MODEL_CACHE[cache_key] = model
        return model, digest

    path = traffic_root / "metr_la" / "m3_5_advanced" / f"{model_name}_{horizon_minutes}m.joblib"
    if not path.exists():
        raise ScenarioArtifactUnavailableError(f"Missing M3.5 model artifact: {path.name}")
    sidecar = path.with_suffix(".joblib.sha256")
    if not sidecar.exists():
        raise ModelIntegrityError(f"Missing SHA-256 sidecar for {path.name}.")
    expected_sha = sidecar.read_text(encoding="utf-8").strip()
    cache_key = (str(path.resolve()), expected_sha)
    with _CACHE_LOCK:
        if cache_key in _TRAFFIC_MODEL_CACHE:
            return _TRAFFIC_MODEL_CACHE[cache_key], expected_sha
    try:
        model = load_trusted_traffic_model(path, trusted_root=traffic_root)
    except ValueError as exc:
        raise ModelIntegrityError(str(exc), details={"artifact": path.name}) from exc
    except FileNotFoundError as exc:
        raise ScenarioArtifactUnavailableError(str(exc)) from exc
    with _CACHE_LOCK:
        _TRAFFIC_MODEL_CACHE[cache_key] = model
    return model, expected_sha


def _build_xai_comparison(
    bundle: dict[str, Any],
    x_baseline: pd.DataFrame,
    x_scenario: pd.DataFrame,
    *,
    top_k: int = 12,
) -> ScenarioXAIComparison:
    base_xai = explain_local_prediction(bundle, x_baseline)
    scen_xai = explain_local_prediction(bundle, x_scenario)

    b_map = {c["feature"]: c for c in base_xai["contributions"]}
    s_map = {c["feature"]: c for c in scen_xai["contributions"]}
    shifts: list[XAIContributionShift] = []
    for fname, bc in b_map.items():
        sc = s_map[fname]
        b_val = float(bc["contribution"])
        s_val = float(sc["contribution"])
        delta = s_val - b_val
        disp, direction = format_contribution_display(delta)
        shifts.append(
            XAIContributionShift(
                feature=fname,
                label=str(bc["label"]),
                category=str(bc["category"]),
                baseline_contribution=b_val,
                scenario_contribution=s_val,
                delta_contribution=delta,
                delta_display=disp,
                direction=direction,  # type: ignore[arg-type]
            )
        )
    shifts.sort(key=lambda item: abs(item.delta_contribution), reverse=True)
    return ScenarioXAIComparison(
        method=str(base_xai["method"]),
        feature_count=int(base_xai["feature_count"]),
        baseline_base_value=float(base_xai["base_value"]),
        baseline_raw_prediction=float(base_xai["raw_prediction"]),
        baseline_reconstruction_error=float(base_xai["reconstruction_error"]),
        scenario_base_value=float(scen_xai["base_value"]),
        scenario_raw_prediction=float(scen_xai["raw_prediction"]),
        scenario_reconstruction_error=float(scen_xai["reconstruction_error"]),
        top_shifts=shifts[:top_k],
        limitations=list(base_xai["limitations"]),
    )


def _prepare_nyc_context(
    entity_id: str,
    horizon: int,
    model_name: str | None,
    origin_timestamp_utc: str | None,
    entry: DomainCatalogEntry,
    *,
    root: Path | None = None,
) -> dict[str, Any]:
    paths = get_paths(root)
    curated_dir = paths.data_curated / "transit"
    test_pq = curated_dir / "nyc_mta_features_test.parquet"
    val_pq = curated_dir / "nyc_mta_features_val.parquet"
    aligned_pq = curated_dir / "nyc_mta_ridership_weather_aligned.parquet"
    if not test_pq.exists() or not aligned_pq.exists():
        raise ScenarioArtifactUnavailableError("NYC MTA curated transit datasets are unavailable.")

    report = _read_json(
        paths.root / "artifacts" / "reports" / "transit" / "m7_4_evaluation_report.json",
        "M7.4 evaluation report",
    )
    sel_model = (
        model_name.strip()
        if model_name
        else str(report["selected_models"][f"{horizon}h"]["selected_model"])
    )
    bundle, artifact_sha = load_verified_transit_bundle(sel_model, horizon, root=root)
    sid = entity_id.strip()

    with duckdb.connect(":memory:") as con:
        stn = con.execute(
            f"""
            SELECT station_complex_id FROM read_parquet('{_escape_pq(test_pq)}')
            WHERE station_complex_id = ? LIMIT 1
            """,
            [sid],
        ).fetchone()
        if stn is None:
            raise ScenarioEntityNotFoundError(
                f"Unknown or non-cohort NYC station_complex_id='{sid}'."
            )

        if origin_timestamp_utc is not None:
            origin_ts = validate_origin_timestamp_utc(origin_timestamp_utc)
            if origin_ts.isoformat() == DST_GAP_ISO:
                raise ScenarioValidationError(
                    "Selected origin falls on the collapsed 2026-11-01T05:00:00Z DST gap "
                    "(DST_FALLBACK_UPSTREAM_COLLAPSED) and cannot be used.",
                    code="DST_GAP_ORIGIN",
                )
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
                  AND target_{horizon}h IS NOT NULL
                ORDER BY timestamp_utc DESC
                LIMIT 1
                """,
                [sid],
            ).df()

        if origin_df.empty:
            raise ScenarioValidationError(
                "Requested origin timestamp is unavailable or falls on the collapsed "
                "2026-11-01T05:00:00Z DST gap.",
                code="ORIGIN_UNAVAILABLE",
            )
        origin_ts_val = pd.to_datetime(origin_df["timestamp_utc"].iloc[0], utc=True)
        if pd.isna(origin_df["ridership"].iloc[0]):
            raise ScenarioValidationError(
                f"Ridership observation at origin {origin_ts_val.isoformat()} is missing; "
                "refusing to fabricate or zero-fill.",
                code="MISSING_ORIGIN_OBSERVATION",
            )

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

    x_baseline = prepare_horizon_matrix(
        origin_df,
        horizon,
        bundle["encoders"],
        history_df=hist_df,
    )
    raw_base = float(bundle["estimator"].predict(x_baseline)[0])
    target_ts = (origin_ts_val + pd.Timedelta(hours=horizon)).isoformat()
    return {
        "entry": entry,
        "sid": sid,
        "horizon": horizon,
        "sel_model": sel_model,
        "bundle": bundle,
        "artifact_sha": artifact_sha,
        "origin_ts_val": origin_ts_val,
        "target_ts": target_ts,
        "x_baseline": x_baseline,
        "baseline_features": _extract_baseline_features(x_baseline, entry),
        "raw_base": raw_base,
        "base_pred": round(max(0.0, raw_base), 2),
    }


def _run_nyc_variant(
    ctx: dict[str, Any],
    perturbations: list[PerturbationSpec],
    mode: ShockMode,
    include_xai: bool,
) -> ScenarioResult:
    entry: DomainCatalogEntry = ctx["entry"]
    x_baseline: pd.DataFrame = ctx["x_baseline"]
    bundle: dict[str, Any] = ctx["bundle"]
    sel_model: str = ctx["sel_model"]
    horizon: int = ctx["horizon"]

    x_scenario, changed, tier, warnings = apply_nyc_transit_perturbations(
        x_baseline,
        perturbations,
        mode=mode,
        catalog_entry=entry,
    )
    raw_base: float = ctx["raw_base"]
    base_pred: float = ctx["base_pred"]
    raw_scen = float(bundle["estimator"].predict(x_scenario)[0])
    scen_pred = round(max(0.0, raw_scen), 2)
    abs_diff = round(scen_pred - base_pred, 2)
    pct_diff, pct_note = compute_safe_pct_change(
        base_pred, scen_pred, threshold=PCT_THRESHOLDS["nyc_transit"]
    )

    xai_comp: ScenarioXAIComparison | None = None
    if include_xai:
        if sel_model in {"hist_gradient_boosting", "random_forest"}:
            xai_comp = _build_xai_comparison(bundle, x_baseline, x_scenario)
        else:
            warnings.append(
                ScenarioWarning(
                    code="XAI_UNSUPPORTED_MODEL",
                    severity="INFO",
                    feature=None,
                    message=(
                        f"M8 tree-path XAI supports HistGradientBoosting and RandomForest only, "
                        f"not '{sel_model}'."
                    ),
                )
            )

    return ScenarioResult(
        domain="nyc_transit",
        city_label=entry.city_label,
        data_type=entry.data_type,
        unit="passengers/hour",
        horizon=horizon,
        horizon_unit="hours",
        mode=mode,
        plausibility_tier=tier,
        baseline_prediction=base_pred,
        scenario_prediction=scen_pred,
        absolute_difference=abs_diff,
        percentage_difference=pct_diff,
        percentage_note=pct_note,
        baseline_clipped=raw_base < 0.0,
        scenario_clipped=raw_scen < 0.0,
        baseline_features=dict(ctx["baseline_features"]),
        changed_features=changed,
        warnings=warnings,
        xai_comparison=xai_comp,
        provenance=ScenarioProvenance(
            domain="nyc_transit",
            city_id="new_york_city",
            city_label=entry.city_label,
            dataset_id="nyc_mta_hourly_ridership",
            data_type=entry.data_type,
            entity_id=ctx["sid"],
            model_name=sel_model,
            model_version=f"m7_4_{sel_model}_h{horizon}",
            artifact_sha256=ctx["artifact_sha"],
            feature_count=len(ALL_MODEL_FEATURES),
            horizon=horizon,
            horizon_unit="hours",
            origin_timestamp_utc=ctx["origin_ts_val"].isoformat(),
            target_timestamp_utc=ctx["target_ts"],
            simulated_at_utc=datetime.now(UTC).isoformat(),
        ),
        limitations=list(entry.limitations),
    )


def _prepare_kolkata_aq_context(
    entity_id: str,
    pollutant: str,
    horizon: int,
    model_name: str | None,
    origin_timestamp_utc: str | None,
    entry: DomainCatalogEntry,
    *,
    root: Path | None = None,
) -> dict[str, Any]:
    paths = get_paths(root)
    aligned_path = paths.data_curated / "air_quality" / "kolkata_aq_weather_aligned.parquet"
    if not aligned_path.exists():
        raise ScenarioArtifactUnavailableError("Kolkata aligned AQ Parquet is unavailable.")

    art_dir = (
        paths.root
        / "artifacts"
        / "models"
        / "air_quality"
        / "kolkata_air_quality_cams"
        / "m4_5_advanced"
    )
    eval_report = _read_json(art_dir / "advanced_evaluation_report.json", "M4.5 evaluation report")
    selection = next(
        (
            s
            for s in eval_report.get("selections", [])
            if s["pollutant"] == pollutant and int(s["horizon_hours"]) == horizon
        ),
        None,
    )
    if selection is None:
        raise ScenarioEntityNotFoundError(
            f"No M4.5 model selection found for pollutant='{pollutant}', horizon={horizon}h."
        )

    sel_model = model_name.strip() if model_name else str(selection["selected_model"])
    estimator, artifact_sha = load_verified_aq_estimator(pollutant, horizon, sel_model, root=root)

    aligned_df = pd.read_parquet(aligned_path)
    stn_id = entity_id.strip()
    aligned_stn = aligned_df.loc[aligned_df["station_id"] == stn_id].copy()
    if aligned_stn.empty:
        raise ScenarioEntityNotFoundError(f"Unknown Kolkata air quality station_id='{stn_id}'.")

    train_df, val_df, test_df, split_meta = build_aq_feature_splits(
        aligned_stn, target_pollutant=pollutant
    )
    feature_cols: list[str] = list(split_meta["feature_columns"])
    target_col = f"target_{horizon}h"

    full_causal = pd.concat([train_df, val_df, test_df], ignore_index=True)
    full_causal["timestamp_utc"] = pd.to_datetime(full_causal["timestamp_utc"], utc=True)
    full_causal = full_causal.sort_values("timestamp_utc").reset_index(drop=True)

    if origin_timestamp_utc is not None:
        origin_ts = validate_origin_timestamp_utc(origin_timestamp_utc)
        matches = full_causal.index[full_causal["timestamp_utc"] == origin_ts].tolist()
        if not matches:
            raise ScenarioValidationError(
                f"Origin timestamp {origin_ts.isoformat()} is not available for station '{stn_id}'.",
                code="ORIGIN_UNAVAILABLE",
            )
        origin_idx = int(matches[0])
    else:
        test_ts_set = set(pd.to_datetime(test_df["timestamp_utc"], utc=True))
        eligible = full_causal.index[
            full_causal["timestamp_utc"].isin(test_ts_set)
            & full_causal[target_col].notna()
            & (full_causal["weather_available_at_t"] == 1)
        ].tolist()
        if not eligible:
            raise ScenarioArtifactUnavailableError(
                "No valid weather-matched held-out test origins available for Kolkata AQ."
            )
        origin_idx = int(eligible[-1])

    row = full_causal.iloc[[origin_idx]]
    origin_ts_val = pd.to_datetime(row["timestamp_utc"].iloc[0], utc=True)
    x_baseline = row[feature_cols].copy(deep=True)
    trailing_pol = full_causal["target_at_t"].iloc[: origin_idx + 1].to_numpy(dtype=np.float64)
    wdir_raw = row["wind_direction_10m"].iloc[0] if "wind_direction_10m" in row.columns else np.nan
    wdir_deg = None if pd.isna(wdir_raw) else float(wdir_raw)

    raw_base = float(estimator.predict(x_baseline)[0])
    target_ts = (origin_ts_val + pd.Timedelta(hours=horizon)).isoformat()
    return {
        "entry": entry,
        "stn_id": stn_id,
        "pollutant": pollutant,
        "horizon": horizon,
        "sel_model": sel_model,
        "model_version": str(eval_report["model_version"]),
        "estimator": estimator,
        "artifact_sha": artifact_sha,
        "feature_cols": feature_cols,
        "x_baseline": x_baseline,
        "baseline_features": _extract_baseline_features(x_baseline, entry),
        "trailing_pol": trailing_pol,
        "wdir_deg": wdir_deg,
        "beats_base": bool(selection.get("beats_best_baseline", False)),
        "origin_ts_val": origin_ts_val,
        "target_ts": target_ts,
        "base_pred": round(raw_base, 4),
    }


def _run_kolkata_aq_variant(
    ctx: dict[str, Any],
    perturbations: list[PerturbationSpec],
    mode: ShockMode,
    include_xai: bool,
) -> ScenarioResult:
    entry: DomainCatalogEntry = ctx["entry"]
    x_baseline: pd.DataFrame = ctx["x_baseline"]
    feature_cols: list[str] = ctx["feature_cols"]
    base_pred: float = ctx["base_pred"]

    x_scenario, changed, tier, warnings = apply_kolkata_aq_perturbations(
        ctx["trailing_pol"],
        ctx["wdir_deg"],
        x_baseline,
        feature_cols,
        perturbations=perturbations,
        mode=mode,
        catalog_entry=entry,
        aq_beats_baseline=ctx["beats_base"],
    )

    if include_xai:
        warnings.append(
            ScenarioWarning(
                code="XAI_UNSUPPORTED_DOMAIN",
                severity="INFO",
                feature=None,
                message="Local M8 XAI attribution shifts are supported for NYC MTA Transit only.",
            )
        )

    raw_scen = float(ctx["estimator"].predict(x_scenario)[0])
    scen_pred = round(raw_scen, 4)
    if scen_pred < 0.0:
        warnings.append(
            ScenarioWarning(
                code="NEGATIVE_MODEL_EXTRAPOLATION",
                severity="WARNING",
                feature=None,
                message=(
                    f"Unclipped model output ({scen_pred:.2f} µg/m³) is negative due to linear "
                    "extrapolation outside training support."
                ),
            )
        )
    abs_diff = round(scen_pred - base_pred, 4)
    pct_diff, pct_note = compute_safe_pct_change(
        base_pred, scen_pred, threshold=PCT_THRESHOLDS["kolkata_air_quality"]
    )

    return ScenarioResult(
        domain="kolkata_air_quality",
        city_label=entry.city_label,
        data_type=entry.data_type,
        unit="µg/m³",
        horizon=ctx["horizon"],
        horizon_unit="hours",
        mode=mode,
        plausibility_tier=tier,
        baseline_prediction=base_pred,
        scenario_prediction=scen_pred,
        absolute_difference=abs_diff,
        percentage_difference=pct_diff,
        percentage_note=pct_note,
        baseline_clipped=False,
        scenario_clipped=False,
        baseline_features=dict(ctx["baseline_features"]),
        changed_features=changed,
        warnings=warnings,
        xai_comparison=None,
        provenance=ScenarioProvenance(
            domain="kolkata_air_quality",
            city_id="kolkata",
            city_label=entry.city_label,
            dataset_id="kolkata_air_quality_cams",
            data_type=entry.data_type,
            entity_id=ctx["stn_id"],
            pollutant=ctx["pollutant"],
            model_name=ctx["sel_model"],
            model_version=ctx["model_version"],
            artifact_sha256=ctx["artifact_sha"],
            feature_count=len(feature_cols),
            horizon=ctx["horizon"],
            horizon_unit="hours",
            origin_timestamp_utc=ctx["origin_ts_val"].isoformat(),
            target_timestamp_utc=ctx["target_ts"],
            simulated_at_utc=datetime.now(UTC).isoformat(),
        ),
        limitations=list(entry.limitations),
    )


def _prepare_la_traffic_context(
    entity_id: str,
    horizon: int,
    model_name: str | None,
    origin_timestamp_utc: str | None,
    entry: DomainCatalogEntry,
    *,
    root: Path | None = None,
) -> dict[str, Any]:
    paths = get_paths(root)
    feat_test_pq = paths.data_curated / "traffic" / "metr_la" / "features_test.parquet"
    if not feat_test_pq.exists():
        raise ScenarioArtifactUnavailableError("LA METR-LA features_test.parquet is unavailable.")

    eval_summary = _read_json(
        paths.root / "artifacts" / "models" / "traffic" / "metr_la" / "m3_6_evaluation" / "test_evaluation_summary.json",
        "M3.6 evaluation summary",
    )
    sel_model = (
        model_name.strip()
        if model_name
        else str(eval_summary["validation_selected_models"][f"{horizon}m"])
    )
    model, artifact_sha = load_verified_traffic_estimator(sel_model, horizon, root=root)
    sensor_id = entity_id.strip()
    target_col = f"target_speed_{horizon}m"

    with duckdb.connect(":memory:") as con:
        exists = con.execute(
            f"SELECT 1 FROM read_parquet('{_escape_pq(feat_test_pq)}') WHERE sensor_id = ? LIMIT 1",
            [sensor_id],
        ).fetchone()
        if exists is None:
            raise ScenarioEntityNotFoundError(f"Unknown LA METR-LA sensor_id='{sensor_id}'.")

        if origin_timestamp_utc is not None:
            origin_ts = validate_origin_timestamp_utc(origin_timestamp_utc)
            row_df = con.execute(
                f"""
                SELECT * FROM read_parquet('{_escape_pq(feat_test_pq)}')
                WHERE sensor_id = ? AND timestamp_utc = ?
                LIMIT 1
                """,
                [sensor_id, origin_ts.to_pydatetime()],
            ).df()
        else:
            row_df = con.execute(
                f"""
                SELECT * FROM read_parquet('{_escape_pq(feat_test_pq)}')
                WHERE sensor_id = ? AND "{target_col}" IS NOT NULL
                ORDER BY timestamp_utc DESC
                LIMIT 1
                """,
                [sensor_id],
            ).df()

        if row_df.empty:
            raise ScenarioValidationError(
                f"Requested origin timestamp is unavailable for LA sensor '{sensor_id}'.",
                code="ORIGIN_UNAVAILABLE",
            )
        origin_ts_val = pd.Timestamp(row_df.loc[0, "timestamp_utc"]).tz_convert("UTC")

        hist_rows = con.execute(
            f"""
            SELECT speed_at_t_mph FROM (
                SELECT timestamp_utc, speed_at_t_mph
                FROM read_parquet('{_escape_pq(feat_test_pq)}')
                WHERE sensor_id = ? AND timestamp_utc <= ?
                ORDER BY timestamp_utc DESC
                LIMIT 25
            ) sub
            ORDER BY timestamp_utc ASC
            """,
            [sensor_id, origin_ts_val.to_pydatetime()],
        ).fetchall()

    trailing_speeds = np.asarray(
        [np.nan if r[0] is None else float(r[0]) for r in hist_rows], dtype=np.float64
    )
    feature_cols = (
        list(DEFAULT_LINEAR_FEATURES)
        if sel_model == "linear_regression"
        else list(ADVANCED_MODEL_FEATURES)
    )
    x_baseline = row_df[feature_cols].copy(deep=True)
    raw_base = float(model.predict(x_baseline.to_numpy(dtype=np.float32))[0])
    target_ts = (origin_ts_val + timedelta(minutes=horizon)).isoformat()
    return {
        "entry": entry,
        "sensor_id": sensor_id,
        "horizon": horizon,
        "sel_model": sel_model,
        "model": model,
        "artifact_sha": artifact_sha,
        "feature_cols": feature_cols,
        "x_baseline": x_baseline,
        "baseline_features": _extract_baseline_features(x_baseline, entry),
        "trailing_speeds": trailing_speeds,
        "origin_ts_val": origin_ts_val,
        "target_ts": target_ts,
        "base_pred": round(raw_base, 3),
    }


def _run_la_traffic_variant(
    ctx: dict[str, Any],
    perturbations: list[PerturbationSpec],
    mode: ShockMode,
    include_xai: bool,
) -> ScenarioResult:
    entry: DomainCatalogEntry = ctx["entry"]
    x_baseline: pd.DataFrame = ctx["x_baseline"]
    base_pred: float = ctx["base_pred"]
    sel_model: str = ctx["sel_model"]
    artifact_sha: str = ctx["artifact_sha"]

    x_scenario, changed, tier, warnings = apply_la_traffic_perturbations(
        ctx["trailing_speeds"],
        x_baseline,
        perturbations=perturbations,
        mode=mode,
        catalog_entry=entry,
    )

    if include_xai:
        warnings.append(
            ScenarioWarning(
                code="XAI_UNSUPPORTED_DOMAIN",
                severity="INFO",
                feature=None,
                message="Local M8 XAI attribution shifts are supported for NYC MTA Transit only.",
            )
        )

    scen_pred = round(float(ctx["model"].predict(x_scenario.to_numpy(dtype=np.float32))[0]), 3)
    abs_diff = round(scen_pred - base_pred, 3)
    pct_diff, pct_note = compute_safe_pct_change(
        base_pred, scen_pred, threshold=PCT_THRESHOLDS["la_traffic"]
    )

    return ScenarioResult(
        domain="la_traffic",
        city_label=entry.city_label,
        data_type=entry.data_type,
        unit="mph",
        horizon=ctx["horizon"],
        horizon_unit="minutes",
        mode=mode,
        plausibility_tier=tier,
        baseline_prediction=base_pred,
        scenario_prediction=scen_pred,
        absolute_difference=abs_diff,
        percentage_difference=pct_diff,
        percentage_note=pct_note,
        baseline_clipped=False,
        scenario_clipped=False,
        baseline_features=dict(ctx["baseline_features"]),
        changed_features=changed,
        warnings=warnings,
        xai_comparison=None,
        provenance=ScenarioProvenance(
            domain="la_traffic",
            city_id="los_angeles",
            city_label=entry.city_label,
            dataset_id="metr_la",
            data_type=entry.data_type,
            entity_id=ctx["sensor_id"],
            model_name=sel_model,
            model_version=f"m3_{'4' if sel_model == 'linear_regression' else '5'}_{sel_model}_{artifact_sha[:12]}",
            artifact_sha256=artifact_sha,
            feature_count=len(ctx["feature_cols"]),
            horizon=ctx["horizon"],
            horizon_unit="minutes",
            origin_timestamp_utc=ctx["origin_ts_val"].isoformat(),
            target_timestamp_utc=ctx["target_ts"],
            simulated_at_utc=datetime.now(UTC).isoformat(),
        ),
        limitations=list(entry.limitations),
    )


def simulate_scenario(
    request: ScenarioRequest,
    *,
    root: Path | None = None,
) -> ScenarioResult:
    """Execute a validated, read-only baseline-versus-scenario sensitivity estimate."""
    catalog = get_scenario_catalog(root=root)
    entry = validate_scenario_request(request, catalog, root=root)
    if entry.domain == "nyc_transit":
        ctx = _prepare_nyc_context(
            request.entity_id,
            request.horizon,
            request.model_name,
            request.origin_timestamp_utc,
            entry,
            root=root,
        )
        return _run_nyc_variant(ctx, request.perturbations, request.mode, request.include_xai)
    if entry.domain == "kolkata_air_quality":
        assert request.pollutant is not None
        ctx = _prepare_kolkata_aq_context(
            request.entity_id,
            request.pollutant.strip().lower(),
            request.horizon,
            request.model_name,
            request.origin_timestamp_utc,
            entry,
            root=root,
        )
        return _run_kolkata_aq_variant(ctx, request.perturbations, request.mode, request.include_xai)
    ctx = _prepare_la_traffic_context(
        request.entity_id,
        request.horizon,
        request.model_name,
        request.origin_timestamp_utc,
        entry,
        root=root,
    )
    return _run_la_traffic_variant(ctx, request.perturbations, request.mode, request.include_xai)


def compare_scenarios(
    request: ScenarioCompareRequest,
    *,
    root: Path | None = None,
) -> ScenarioCompareResult:
    """Compare 1-4 named scenario variants against one shared baseline and model artifact."""
    seen_names: set[str] = set()
    for variant in request.scenarios:
        norm = variant.name.strip().lower()
        if norm in seen_names:
            raise ScenarioValidationError(
                f"Duplicate scenario variant name '{variant.name}'. Each variant must have a unique name.",
                code="DUPLICATE_VARIANT_NAME",
                details={"name": variant.name},
            )
        seen_names.add(norm)

    catalog = get_scenario_catalog(root=root)
    # Validate every variant up front before loading baseline data/models
    entry: DomainCatalogEntry | None = None
    for variant in request.scenarios:
        single_req = ScenarioRequest(
            domain=request.domain,
            entity_id=request.entity_id,
            horizon=request.horizon,
            pollutant=request.pollutant,
            model_name=request.model_name,
            origin_timestamp_utc=request.origin_timestamp_utc,
            mode=variant.mode,
            include_xai=request.include_xai,
            perturbations=variant.perturbations,
        )
        entry = validate_scenario_request(single_req, catalog, root=root)
    assert entry is not None

    if entry.domain == "nyc_transit":
        ctx = _prepare_nyc_context(
            request.entity_id,
            request.horizon,
            request.model_name,
            request.origin_timestamp_utc,
            entry,
            root=root,
        )
        runner = _run_nyc_variant
    elif entry.domain == "kolkata_air_quality":
        assert request.pollutant is not None
        ctx = _prepare_kolkata_aq_context(
            request.entity_id,
            request.pollutant.strip().lower(),
            request.horizon,
            request.model_name,
            request.origin_timestamp_utc,
            entry,
            root=root,
        )
        runner = _run_kolkata_aq_variant
    else:
        ctx = _prepare_la_traffic_context(
            request.entity_id,
            request.horizon,
            request.model_name,
            request.origin_timestamp_utc,
            entry,
            root=root,
        )
        runner = _run_la_traffic_variant

    items: list[ScenarioComparisonItem] = []
    for variant in request.scenarios:
        v_res = runner(ctx, variant.perturbations, variant.mode, request.include_xai)
        items.append(ScenarioComparisonItem(name=variant.name, result=v_res))

    first = items[0].result
    return ScenarioCompareResult(
        domain=first.domain,
        city_label=first.city_label,
        data_type=first.data_type,
        unit=first.unit,
        horizon=first.horizon,
        horizon_unit=first.horizon_unit,
        baseline_prediction=first.baseline_prediction,
        baseline_features=first.baseline_features,
        provenance=first.provenance,
        comparisons=items,
        limitations=first.limitations,
    )


def simulate_multi_horizon_transit(
    *,
    station_complex_id: str,
    perturbations: list[Any],
    origin_timestamp_utc: str | None = None,
    mode: Any = "origin_only",
    include_xai: bool = False,
    root: Path | None = None,
) -> list[ScenarioResult]:
    """Run a single NYC MTA transit scenario across all 5 supported horizons (1h-24h)."""
    results: list[ScenarioResult] = []
    for h in FORECAST_HORIZONS:
        req = ScenarioRequest(
            domain="nyc_transit",
            entity_id=station_complex_id,
            horizon=h,
            origin_timestamp_utc=origin_timestamp_utc,
            mode=mode,
            include_xai=include_xai,
            perturbations=perturbations,
        )
        results.append(simulate_scenario(req, root=root))
    return results
