"""Pure, non-mutating coupled feature transformations for M9.2 scenarios."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from urbanpulse.simulation.models import (
    ChangedFeatureItem,
    DomainCatalogEntry,
    PerturbationSpec,
    PlausibilityTier,
    ScenarioValidationError,
    ScenarioWarning,
    ShockMode,
    VariableSpec,
)
from urbanpulse.simulation.validators import (
    apply_and_validate_scalar,
    assess_distribution_and_coherence,
)
from urbanpulse.transit.modelling import ALL_MODEL_FEATURES

_NYC_DERIVED_META: dict[str, tuple[str, str]] = {
    "rain": ("Liquid Rain", "mm/h"),
    "precipitation": ("Total Precipitation", "mm/h"),
    "ridership_lag_1h": ("Ridership 1h Ago", "pax/hr"),
    "ridership_lag_2h": ("Ridership 2h Ago", "pax/hr"),
    "ridership_lag_3h": ("Ridership 3h Ago", "pax/hr"),
    "ridership_lag_6h": ("Ridership 6h Ago", "pax/hr"),
    "ridership_lag_12h": ("Ridership 12h Ago", "pax/hr"),
    "ridership_lag_24h": ("Ridership 24h Ago", "pax/hr"),
    "transfers_lag_1h": ("Transfers 1h Ago", "transfers/hr"),
    "transfers_lag_24h": ("Transfers 24h Ago", "transfers/hr"),
    "ridership_roll_mean_3h": ("Rolling Mean Ridership (Past 3h)", "pax/hr"),
    "ridership_roll_std_3h": ("Rolling Std Ridership (Past 3h)", "pax/hr"),
    "ridership_roll_mean_past_anchors": ("Rolling Mean Ridership (Past Anchors)", "pax/hr"),
    "ridership_roll_std_past_anchors": ("Rolling Std Ridership (Past Anchors)", "pax/hr"),
}

_AQ_DERIVED_META: dict[str, tuple[str, str]] = {
    "wind_u": ("Eastward Wind Component (u)", "km/h"),
    "wind_v": ("Northward Wind Component (v)", "km/h"),
    **{f"lag_{k}h": (f"Pollutant Lag {k}h", "µg/m³") for k in (1, 2, 3, 6, 12, 24)},
    **{f"roll_mean_{w}h": (f"Rolling Mean ({w}h)", "µg/m³") for w in (3, 6, 12, 24)},
    **{f"roll_std_{w}h": (f"Rolling Std ({w}h)", "µg/m³") for w in (3, 6, 12, 24)},
}

_TRAFFIC_DERIVED_META: dict[str, tuple[str, str]] = {
    **{f"speed_lag_{k}": (f"Speed Lag {k*5}m", "mph") for k in (1, 2, 3, 6, 12, 24)},
    **{f"speed_diff_{k}": (f"Speed Diff {k*5}m", "mph") for k in (1, 3, 6, 12)},
    **{f"speed_roll_mean_{w}": (f"Rolling Mean Speed ({w*5}m)", "mph") for w in (3, 6, 12)},
    **{f"speed_roll_std_{w}": (f"Rolling Std Speed ({w*5}m)", "mph") for w in (3, 6, 12)},
    **{f"speed_roll_min_{w}": (f"Rolling Min Speed ({w*5}m)", "mph") for w in (3, 6, 12)},
    **{f"speed_roll_max_{w}": (f"Rolling Max Speed ({w*5}m)", "mph") for w in (3, 6, 12)},
    "is_congested_at_t": ("Congestion Indicator at Origin", "flag"),
    "is_zero_speed_at_t": ("Zero-Speed Indicator at Origin", "flag"),
    "congestion_rate_roll_12": ("Rolling Congestion Rate (60m)", "fraction"),
    "zero_speed_rate_roll_12": ("Rolling Zero-Speed Rate (60m)", "fraction"),
}


def _opt_float(val: Any) -> float | None:
    if val is None or pd.isna(val):
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def _collect_changed_features(
    base_df: pd.DataFrame,
    scen_df: pd.DataFrame,
    user_cols: set[str],
    var_map: dict[str, VariableSpec],
    derived_meta: dict[str, tuple[str, str]],
) -> list[ChangedFeatureItem]:
    items: list[ChangedFeatureItem] = []
    for col in base_df.columns:
        b = _opt_float(base_df[col].iloc[0])
        s = _opt_float(scen_df[col].iloc[0])
        if b is None and s is None:
            continue
        if b is not None and s is not None and abs(s - b) <= 1e-6:
            continue
        delta = round(s - b, 4) if (b is not None and s is not None) else None
        if col in user_cols and col in var_map:
            label, unit = var_map[col].label, var_map[col].unit
            origin: Any = "user_perturbed"
        elif col in derived_meta:
            label, unit = derived_meta[col]
            origin = "derived_recomputed"
        else:
            label, unit = col, ""
            origin = "derived_recomputed"
        items.append(
            ChangedFeatureItem(
                feature=col,
                label=label,
                unit=unit,
                baseline_value=round(b, 4) if b is not None else None,
                scenario_value=round(s, 4) if s is not None else None,
                delta=delta,
                origin=origin,
            )
        )
    return items


def _row_to_opt_dict(df: pd.DataFrame) -> dict[str, float | None]:
    return {col: _opt_float(df[col].iloc[0]) for col in df.columns}


def _recompute_nyc_rolling_from_lags(df: pd.DataFrame) -> None:
    lag_vals_3 = [_opt_float(df[f"ridership_lag_{k}h"].iloc[0]) for k in (1, 2, 3)]
    if all(v is not None for v in lag_vals_3):
        arr3 = np.asarray(lag_vals_3, dtype=np.float64)
        df["ridership_roll_mean_3h"] = np.float32(np.mean(arr3))
        df["ridership_roll_std_3h"] = np.float32(np.std(arr3, ddof=1))
    else:
        df["ridership_roll_mean_3h"] = np.float32(np.nan)
        df["ridership_roll_std_3h"] = np.float32(np.nan)

    lag_vals_p = [_opt_float(df[f"ridership_lag_{k}h"].iloc[0]) for k in (1, 2, 3, 6, 12, 24)]
    if all(v is not None for v in lag_vals_p):
        arrp = np.asarray(lag_vals_p, dtype=np.float64)
        df["ridership_roll_mean_past_anchors"] = np.float32(np.mean(arrp))
        df["ridership_roll_std_past_anchors"] = np.float32(np.std(arrp, ddof=1))
    else:
        df["ridership_roll_mean_past_anchors"] = np.float32(np.nan)
        df["ridership_roll_std_past_anchors"] = np.float32(np.nan)


def apply_nyc_transit_perturbations(
    x_baseline: pd.DataFrame,
    perturbations: list[PerturbationSpec],
    *,
    mode: ShockMode,
    catalog_entry: DomainCatalogEntry,
) -> tuple[pd.DataFrame, list[ChangedFeatureItem], PlausibilityTier, list[ScenarioWarning]]:
    """Apply validated perturbations to a single-row M7 feature matrix without mutating input."""
    if len(x_baseline) != 1:
        raise ScenarioValidationError(
            f"Expected single-row NYC feature matrix, got {len(x_baseline)} rows."
        )
    if tuple(x_baseline.columns) != ALL_MODEL_FEATURES:
        raise ScenarioValidationError(
            "NYC feature matrix columns do not match ALL_MODEL_FEATURES ordering."
        )

    var_map = {v.name: v for v in catalog_entry.variables}
    x_scen = x_baseline.copy(deep=True)
    user_cols: set[str] = set()
    perturbed_values: dict[str, float] = {}
    extra_warnings: list[ScenarioWarning] = []

    for spec in perturbations:
        base_val = _opt_float(x_baseline[spec.feature].iloc[0])
        new_val = apply_and_validate_scalar(base_val, spec, var_map[spec.feature])
        x_scen[spec.feature] = np.float32(new_val)
        user_cols.add(spec.feature)
        perturbed_values[spec.feature] = new_val

    # Precipitation / rain coupling & temperature phase consistency
    temp_new = _opt_float(x_scen["temperature_2m"].iloc[0])
    precip_base = _opt_float(x_baseline["precipitation"].iloc[0]) or 0.0
    rain_base = _opt_float(x_baseline["rain"].iloc[0]) or 0.0
    precip_new = _opt_float(x_scen["precipitation"].iloc[0]) or 0.0
    rain_new = _opt_float(x_scen["rain"].iloc[0]) or 0.0

    if "precipitation" in user_cols and "rain" in user_cols:
        if rain_new > precip_new + 1e-6:
            raise ScenarioValidationError(
                f"Liquid rain ({rain_new:.2f} mm/h) cannot exceed total precipitation ({precip_new:.2f} mm/h).",
                code="PHYSICAL_COUPLING_VIOLATION",
            )
    elif "precipitation" in user_cols and "rain" not in user_cols:
        if temp_new is not None and temp_new <= 0.0:
            x_scen["rain"] = np.float32(0.0)
            if precip_new > 0.0:
                extra_warnings.append(
                    ScenarioWarning(
                        code="PRECIPITATION_PHASE_SNOW",
                        severity="INFO",
                        feature="rain",
                        message=(
                            f"Temperature ({temp_new:.1f}°C) <= 0°C: coupled rain set to 0.0 mm/h "
                            "(precipitation treated as frozen/snow regime)."
                        ),
                    )
                )
        elif temp_new is not None and temp_new > 2.0:
            x_scen["rain"] = np.float32(precip_new)
        else:
            x_scen["rain"] = np.float32(min(rain_base, precip_new))
            if precip_new > rain_base:
                extra_warnings.append(
                    ScenarioWarning(
                        code="PRECIPITATION_PHASE_MIXED",
                        severity="INFO",
                        feature="rain",
                        message=(
                            f"Temperature ({temp_new:.1f}°C) is in mixed-phase band (0-2°C); "
                            "rain clamped to <= precipitation without auto-converting full amount to rain."
                        ),
                    )
                )
    elif "rain" in user_cols and "precipitation" not in user_cols:
        if rain_new > precip_base:
            x_scen["precipitation"] = np.float32(rain_new)
            extra_warnings.append(
                ScenarioWarning(
                    code="PRECIPITATION_RAISED_FOR_RAIN",
                    severity="INFO",
                    feature="precipitation",
                    message=(
                        f"Total precipitation raised from {precip_base:.2f} to {rain_new:.2f} mm/h "
                        "to satisfy physical constraint rain <= precipitation."
                    ),
                )
            )

    # Sustained demand window coupling (optional mode)
    if mode == "sustained_window":
        if "ridership" in user_cols:
            base_r = _opt_float(x_baseline["ridership"].iloc[0])
            new_r = _opt_float(x_scen["ridership"].iloc[0])
            if new_r is not None and base_r is not None:
                for k in (1, 2, 3, 6, 12, 24):
                    col = f"ridership_lag_{k}h"
                    lv = _opt_float(x_baseline[col].iloc[0])
                    if lv is None:
                        continue
                    if base_r > 0.0:
                        scaled = max(0.0, lv * (new_r / base_r))
                    else:
                        scaled = max(0.0, lv + (new_r - base_r))
                    x_scen[col] = np.float32(scaled)
                _recompute_nyc_rolling_from_lags(x_scen)

        if "transfers" in user_cols:
            base_tr = _opt_float(x_baseline["transfers"].iloc[0])
            new_tr = _opt_float(x_scen["transfers"].iloc[0])
            if new_tr is not None and base_tr is not None:
                for k in (1, 24):
                    col = f"transfers_lag_{k}h"
                    lv = _opt_float(x_baseline[col].iloc[0])
                    if lv is None:
                        continue
                    if base_tr > 0.0:
                        scaled = max(0.0, lv * (new_tr / base_tr))
                    else:
                        scaled = max(0.0, lv + (new_tr - base_tr))
                    x_scen[col] = np.float32(scaled)

    station_mean = _opt_float(x_baseline["station_train_mean_ridership"].iloc[0])
    tier, warnings = assess_distribution_and_coherence(
        domain="nyc_transit",
        perturbed_values=perturbed_values,
        full_scenario_row=_row_to_opt_dict(x_scen),
        var_map=var_map,
        station_train_mean=station_mean,
    )
    warnings.extend(extra_warnings)
    changed = _collect_changed_features(x_baseline, x_scen, user_cols, var_map, _NYC_DERIVED_META)
    return x_scen, changed, tier, warnings


def _apply_scalar_op_array(values: np.ndarray, spec: PerturbationSpec, p_min: float, p_max: float) -> np.ndarray:
    out = values.astype(np.float64).copy()
    mask = np.isfinite(out)
    if spec.op == "delta":
        out[mask] = out[mask] + spec.value
    elif spec.op == "pct_delta":
        out[mask] = out[mask] * (1.0 + spec.value / 100.0)
    else:
        out[mask] = spec.value
    out[mask] = np.clip(out[mask], p_min, p_max)
    return out


def apply_kolkata_aq_perturbations(
    trailing_pollutant_values: np.ndarray,
    wind_direction_deg: float | None,
    x_baseline: pd.DataFrame,
    feature_cols: list[str],
    *,
    perturbations: list[PerturbationSpec],
    mode: ShockMode,
    catalog_entry: DomainCatalogEntry,
    aq_beats_baseline: bool | None = None,
) -> tuple[pd.DataFrame, list[ChangedFeatureItem], PlausibilityTier, list[ScenarioWarning]]:
    """Apply validated perturbations to a single-row M4 feature matrix without mutating input."""
    if len(x_baseline) != 1:
        raise ScenarioValidationError(
            f"Expected single-row AQ feature matrix, got {len(x_baseline)} rows."
        )
    if list(x_baseline.columns) != list(feature_cols):
        raise ScenarioValidationError("AQ feature matrix columns do not match expected feature_cols.")

    weather_avail = _opt_float(x_baseline["weather_available_at_t"].iloc[0])
    weather_edits = [p.feature for p in perturbations if p.feature in {"temperature_2m", "relative_humidity_2m", "wind_speed_10m"}]
    if weather_edits and (weather_avail is None or weather_avail < 0.5):
        raise ScenarioValidationError(
            "Cannot apply weather perturbations at this origin because weather observations are "
            "missing (weather_available_at_t=0, e.g., 2025-01-31 IST).",
            code="MISSING_WEATHER_ORIGIN",
            details={"blocked_features": weather_edits},
        )
    if "wind_speed_10m" in weather_edits and (wind_direction_deg is None or not math.isfinite(wind_direction_deg)):
        raise ScenarioValidationError(
            "Cannot perturb wind_speed_10m because baseline wind_direction_10m is missing.",
            code="MISSING_WIND_DIRECTION",
        )

    var_map = {v.name: v for v in catalog_entry.variables}
    x_scen = x_baseline.copy(deep=True)
    user_cols: set[str] = set()
    perturbed_values: dict[str, float] = {}

    for spec in perturbations:
        base_val = _opt_float(x_baseline[spec.feature].iloc[0])
        new_val = apply_and_validate_scalar(base_val, spec, var_map[spec.feature])
        x_scen[spec.feature] = float(new_val)
        user_cols.add(spec.feature)
        perturbed_values[spec.feature] = new_val

        if spec.feature == "wind_speed_10m" and wind_direction_deg is not None:
            wdir_rad = math.radians(wind_direction_deg)
            x_scen["wind_u"] = float(-new_val * math.sin(wdir_rad))
            x_scen["wind_v"] = float(-new_val * math.cos(wdir_rad))

        if spec.feature == "target_at_t":
            mod_series = np.asarray(trailing_pollutant_values, dtype=np.float64).copy()
            if len(mod_series) == 0:
                raise ScenarioValidationError("Trailing pollutant history is empty.")
            if mode == "sustained_window":
                win_len = min(24, len(mod_series))
                mod_series[-win_len:] = _apply_scalar_op_array(
                    mod_series[-win_len:],
                    spec,
                    var_map[spec.feature].physical_min,
                    var_map[spec.feature].physical_max,
                )
                for lag in (1, 2, 3, 6, 12, 24):
                    if len(mod_series) > lag:
                        lv = mod_series[-1 - lag]
                        x_scen[f"lag_{lag}h"] = float(lv) if math.isfinite(lv) else np.nan
            else:
                mod_series[-1] = new_val

            for win in (3, 6, 12, 24):
                tail = mod_series[-win:]
                valid = tail[np.isfinite(tail)]
                if len(valid) > 0:
                    x_scen[f"roll_mean_{win}h"] = float(np.mean(valid))
                    x_scen[f"roll_std_{win}h"] = float(np.std(valid, ddof=0))
                else:
                    x_scen[f"roll_mean_{win}h"] = np.nan
                    x_scen[f"roll_std_{win}h"] = 0.0

    tier, warnings = assess_distribution_and_coherence(
        domain="kolkata_air_quality",
        perturbed_values=perturbed_values,
        full_scenario_row=_row_to_opt_dict(x_scen),
        var_map=var_map,
        aq_beats_baseline=aq_beats_baseline,
    )
    changed = _collect_changed_features(x_baseline, x_scen, user_cols, var_map, _AQ_DERIVED_META)
    return x_scen, changed, tier, warnings


def apply_la_traffic_perturbations(
    trailing_speeds: np.ndarray,
    x_baseline: pd.DataFrame,
    *,
    perturbations: list[PerturbationSpec],
    mode: ShockMode,
    catalog_entry: DomainCatalogEntry,
) -> tuple[pd.DataFrame, list[ChangedFeatureItem], PlausibilityTier, list[ScenarioWarning]]:
    """Apply validated speed shocks to a single-row M3 feature matrix without mutating input."""
    if len(x_baseline) != 1:
        raise ScenarioValidationError(
            f"Expected single-row traffic feature matrix, got {len(x_baseline)} rows."
        )

    var_map = {v.name: v for v in catalog_entry.variables}
    x_scen = x_baseline.copy(deep=True)
    user_cols: set[str] = set()
    perturbed_values: dict[str, float] = {}

    for spec in perturbations:
        base_val = _opt_float(x_baseline[spec.feature].iloc[0])
        new_val = apply_and_validate_scalar(base_val, spec, var_map[spec.feature])
        user_cols.add(spec.feature)
        perturbed_values[spec.feature] = new_val

        mod_speeds = np.asarray(trailing_speeds, dtype=np.float64).copy()
        if len(mod_speeds) == 0:
            raise ScenarioValidationError("Trailing speed history is empty.")

        if mode == "sustained_window":
            win_len = min(12, len(mod_speeds))
            # Clamp sustained window speeds to physical domain [0.0, 75.0] mph
            mod_speeds[-win_len:] = _apply_scalar_op_array(
                mod_speeds[-win_len:],
                spec,
                var_map[spec.feature].physical_min,
                var_map[spec.feature].physical_max,
            )
            for lag in (1, 2, 3, 6, 12):
                if len(mod_speeds) > lag and f"speed_lag_{lag}" in x_scen.columns:
                    lv = mod_speeds[-1 - lag]
                    x_scen[f"speed_lag_{lag}"] = np.float32(lv) if math.isfinite(lv) else np.float32(np.nan)
        else:
            mod_speeds[-1] = new_val

        spd_t = float(mod_speeds[-1])
        x_scen["speed_at_t_mph"] = np.float32(spd_t)

        # Speed diffs relative to (potentially updated) lags
        for dl in (1, 3, 6, 12):
            lag_col = f"speed_lag_{dl}"
            diff_col = f"speed_diff_{dl}"
            if lag_col in x_scen.columns and diff_col in x_scen.columns:
                lv = _opt_float(x_scen[lag_col].iloc[0])
                x_scen[diff_col] = np.float32(spd_t - lv) if lv is not None else np.float32(np.nan)

        # Rolling stats over trailing windows ending at t (ddof=0, min_periods=1)
        for win in (3, 6, 12):
            tail = mod_speeds[-win:]
            valid = tail[np.isfinite(tail)]
            if len(valid) > 0:
                x_scen[f"speed_roll_mean_{win}"] = np.float32(np.mean(valid))
                x_scen[f"speed_roll_std_{win}"] = np.float32(np.std(valid, ddof=0))
                x_scen[f"speed_roll_min_{win}"] = np.float32(np.min(valid))
                x_scen[f"speed_roll_max_{win}"] = np.float32(np.max(valid))

        # Congestion & zero-speed flags (METR-LA threshold 25.0 mph, strictly 0 < v < 25)
        x_scen["is_congested_at_t"] = np.int8(1 if (0.0 < spd_t < 25.0) else 0)
        x_scen["is_zero_speed_at_t"] = np.int8(1 if spd_t == 0.0 else 0)
        tail12 = mod_speeds[-12:]
        is_cong_12 = np.isfinite(tail12) & (tail12 > 0.0) & (tail12 < 25.0)
        is_zero_12 = np.isfinite(tail12) & (tail12 == 0.0)
        x_scen["congestion_rate_roll_12"] = np.float32(np.mean(is_cong_12))
        x_scen["zero_speed_rate_roll_12"] = np.float32(np.mean(is_zero_12))

    tier, warnings = assess_distribution_and_coherence(
        domain="la_traffic",
        perturbed_values=perturbed_values,
        full_scenario_row=_row_to_opt_dict(x_scen),
        var_map=var_map,
    )
    changed = _collect_changed_features(x_baseline, x_scen, user_cols, var_map, _TRAFFIC_DERIVED_META)
    return x_scen, changed, tier, warnings
