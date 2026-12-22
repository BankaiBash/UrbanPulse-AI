"""M2.6 — Multi-method statistical anomaly detection (Tukey IQR, Z-score, Robust MAD) with consensus."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from urbanpulse.eda.data_loader import get_scope_spec, load_scope_dataset
from urbanpulse.eda.geospatial import _load_spatial_geodataframe, load_kolkata_wards_with_terrain
from urbanpulse.eda.models import (
    AnomalyDetectionResult,
    AnomalyMethodSummary,
    AnomalyRecord,
    AnomalyTemporalBucket,
    DatasetProvenance,
    DatasetScope,
    DiagnosticMessage,
)
from urbanpulse.eda.statistics import compute_descriptive_stats
from urbanpulse.eda.validation import (
    InvalidColumnError,
    is_constant_series,
    safe_float,
    validate_numeric_series,
)

ANOMALY_LABEL = "Statistical Anomaly (Inspect)"
MAD_CONSISTENCY_CONSTANT = 0.6744897501960817  # Phi^-1(0.75)
DEFAULT_TIMEZONE = "Asia/Kolkata"


def _format_local_timestamps(
    series: pd.Series,
    timezone: str = DEFAULT_TIMEZONE,
) -> tuple[list[str | None], pd.DatetimeIndex | None]:
    parsed = pd.to_datetime(series, errors="coerce")
    if parsed.isna().all():
        return [None] * len(series), None

    if getattr(parsed.dt, "tz", None) is None:
        try:
            utc_p = pd.to_datetime(series, errors="coerce", utc=True)
            if series.astype(str).str.contains(r"[+-]\d{2}:?\d{2}|Z$", regex=True).any():
                local = utc_p.dt.tz_convert(timezone)
            else:
                local = parsed.dt.tz_localize(timezone)
        except Exception:
            local = parsed.dt.tz_localize(timezone)
    else:
        local = parsed.dt.tz_convert(timezone)

    iso_list = [ts.isoformat() if pd.notna(ts) else None for ts in local]
    return iso_list, pd.DatetimeIndex(local)


def detect_anomalies_from_frame(
    df: pd.DataFrame,
    variable: str,
    *,
    provenance: DatasetProvenance,
    unit: str | None = None,
    timestamp_col: str | None = None,
    spatial_id_col: str | None = None,
    iqr_multiplier: float = 1.5,
    z_threshold: float = 3.0,
    mad_threshold: float = 3.5,
    min_consensus_methods: int = 2,
    max_records: int = 100,
    timezone: str = DEFAULT_TIMEZONE,
) -> AnomalyDetectionResult:
    """Detect statistical anomalies using Tukey IQR, Standard Z-score, and Modified Z-score (MAD).

    Never deletes observations or classifies statistical outliers as corrupted data;
    all flagged observations carry the label 'Statistical Anomaly (Inspect)'.
    """
    if variable not in df.columns:
        raise InvalidColumnError(f"Variable '{variable}' not found in dataset.")
    if iqr_multiplier <= 0 or z_threshold <= 0 or mad_threshold <= 0:
        raise ValueError("Anomaly thresholds (iqr_multiplier, z_threshold, mad_threshold) must be > 0.")
    if min_consensus_methods < 1 or min_consensus_methods > 3:
        raise ValueError("min_consensus_methods must be between 1 and 3.")

    total_rows = int(len(df))
    numeric = validate_numeric_series(df[variable], name=variable)
    vals = numeric.to_numpy(dtype=np.float64, na_value=np.nan)
    finite_mask = np.isfinite(vals)
    finite = vals[finite_mask]
    valid_count = int(finite.size)
    missing_count = total_rows - valid_count
    missing_pct = round((missing_count / total_rows * 100.0) if total_rows > 0 else 0.0, 2)

    # Reuse M2.2 descriptive statistics engine
    desc = compute_descriptive_stats(numeric, variable=variable, unit=unit)
    diagnostics: list[DiagnosticMessage] = list(desc.diagnostics)
    diagnostics.append(
        DiagnosticMessage(
            code="STATISTICAL_EXTREME_NON_ERROR_NOTE",
            severity="info",
            message=(
                "Flagged records are labeled 'Statistical Anomaly (Inspect)' rather than data errors; "
                "extreme observations may represent genuine meteorological, air-quality, or urban events."
            ),
        )
    )

    if valid_count == 0:
        methods = [
            AnomalyMethodSummary(
                method="tukey_iqr",
                applicable=False,
                suppression_reason="No valid finite observations.",
                threshold_description=f"k = {iqr_multiplier} × IQR",
            ),
            AnomalyMethodSummary(
                method="z_score",
                applicable=False,
                suppression_reason="No valid finite observations.",
                threshold_description=f"|z| > {z_threshold}",
            ),
            AnomalyMethodSummary(
                method="modified_z_mad",
                applicable=False,
                suppression_reason="No valid finite observations.",
                threshold_description=f"|M| > {mad_threshold}",
            ),
        ]
        return AnomalyDetectionResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            label=ANOMALY_LABEL,
            total_rows=total_rows,
            valid_count=0,
            missing_count=missing_count,
            missing_pct=missing_pct,
            iqr_multiplier=iqr_multiplier,
            z_threshold=z_threshold,
            mad_threshold=mad_threshold,
            min_consensus_methods=min_consensus_methods,
            applicable_method_count=0,
            methods=methods,
            consensus_possible=False,
            diagnostics=diagnostics,
        )

    median_val = float(np.median(finite))
    mean_val = float(np.mean(finite))
    std_val = float(np.std(finite, ddof=1)) if valid_count >= 2 else 0.0
    mad_val = float(np.median(np.abs(finite - median_val)))
    const = is_constant_series(finite)

    if desc.skewness is not None and abs(desc.skewness) > 1.0:
        diagnostics.append(
            DiagnosticMessage(
                code="SKEWED_ZSCORE_CAVEAT",
                severity="warning",
                message=(
                    f"Distribution is substantially skewed (skewness={desc.skewness:.3f}); "
                    "standard Z-score assumes approximate symmetry—prioritize Modified Z-score (MAD) "
                    "and Tukey IQR alongside consensus flags."
                ),
            )
        )

    # --- Method 1: Tukey IQR ---
    iqr_flags = np.zeros(total_rows, dtype=bool)
    iqr_lo: float | None = None
    iqr_hi: float | None = None
    if valid_count < 4:
        iqr_summary = AnomalyMethodSummary(
            method="tukey_iqr",
            applicable=False,
            suppression_reason="Requires at least 4 valid observations.",
            threshold_description=f"k = {iqr_multiplier} × IQR",
        )
    elif const:
        iqr_summary = AnomalyMethodSummary(
            method="tukey_iqr",
            applicable=False,
            suppression_reason="Constant zero-variance series.",
            threshold_description=f"k = {iqr_multiplier} × IQR",
        )
    else:
        q1, q3 = np.percentile(finite, [25.0, 75.0])
        iqr = float(q3 - q1)
        if iqr <= 1e-12:
            iqr_summary = AnomalyMethodSummary(
                method="tukey_iqr",
                applicable=False,
                suppression_reason=(
                    "IQR is zero (heavily zero-inflated or degenerate core); "
                    "Tukey fences would collapse to a single value."
                ),
                threshold_description=f"k = {iqr_multiplier} × IQR",
            )
        else:
            iqr_lo = float(q1 - iqr_multiplier * iqr)
            iqr_hi = float(q3 + iqr_multiplier * iqr)
            iqr_flags = finite_mask & ((vals < iqr_lo) | (vals > iqr_hi))
            cnt = int(np.sum(iqr_flags))
            iqr_summary = AnomalyMethodSummary(
                method="tukey_iqr",
                applicable=True,
                threshold_description=f"k = {iqr_multiplier} × IQR",
                lower_bound=safe_float(iqr_lo),
                upper_bound=safe_float(iqr_hi),
                flagged_count=cnt,
                flagged_pct=round(cnt / valid_count * 100.0, 2),
            )

    # --- Method 2: Standard Z-score ---
    z_flags = np.zeros(total_rows, dtype=bool)
    z_scores = np.full(total_rows, np.nan, dtype=np.float64)
    if valid_count < 5:
        z_summary = AnomalyMethodSummary(
            method="z_score",
            applicable=False,
            suppression_reason="Requires at least 5 valid observations.",
            threshold_description=f"|z| > {z_threshold}",
        )
    elif const or std_val <= 1e-12:
        z_summary = AnomalyMethodSummary(
            method="z_score",
            applicable=False,
            suppression_reason="Zero sample standard deviation (constant series).",
            threshold_description=f"|z| > {z_threshold}",
        )
    else:
        z_scores[finite_mask] = (vals[finite_mask] - mean_val) / std_val
        z_flags = finite_mask & (np.abs(z_scores) > z_threshold)
        cnt = int(np.sum(z_flags))
        z_summary = AnomalyMethodSummary(
            method="z_score",
            applicable=True,
            threshold_description=f"|z| > {z_threshold}",
            lower_bound=safe_float(mean_val - z_threshold * std_val),
            upper_bound=safe_float(mean_val + z_threshold * std_val),
            flagged_count=cnt,
            flagged_pct=round(cnt / valid_count * 100.0, 2),
        )

    # --- Method 3: Modified Z-score using MAD ---
    mad_flags = np.zeros(total_rows, dtype=bool)
    mod_z_scores = np.full(total_rows, np.nan, dtype=np.float64)
    if valid_count < 5:
        mad_summary = AnomalyMethodSummary(
            method="modified_z_mad",
            applicable=False,
            suppression_reason="Requires at least 5 valid observations.",
            threshold_description=f"|M| > {mad_threshold}",
        )
    elif const or mad_val <= 1e-12:
        mad_summary = AnomalyMethodSummary(
            method="modified_z_mad",
            applicable=False,
            suppression_reason=(
                "MAD is zero (>= 50% of values equal the median); Modified Z-score is undefined."
            ),
            threshold_description=f"|M| > {mad_threshold}",
        )
    else:
        mod_z_scores[finite_mask] = (
            MAD_CONSISTENCY_CONSTANT * (vals[finite_mask] - median_val) / mad_val
        )
        mad_flags = finite_mask & (np.abs(mod_z_scores) > mad_threshold)
        cnt = int(np.sum(mad_flags))
        half_span = mad_threshold * mad_val / MAD_CONSISTENCY_CONSTANT
        mad_summary = AnomalyMethodSummary(
            method="modified_z_mad",
            applicable=True,
            threshold_description=f"|M| > {mad_threshold}",
            lower_bound=safe_float(median_val - half_span),
            upper_bound=safe_float(median_val + half_span),
            flagged_count=cnt,
            flagged_pct=round(cnt / valid_count * 100.0, 2),
        )

    methods = [iqr_summary, z_summary, mad_summary]
    applicable_count = sum(1 for m in methods if m.applicable)
    consensus_possible = applicable_count >= min_consensus_methods
    if not consensus_possible:
        diagnostics.append(
            DiagnosticMessage(
                code="CONSENSUS_NOT_APPLICABLE",
                severity="warning",
                message=(
                    f"Only {applicable_count} detection method(s) applicable for '{variable}' "
                    f"(consensus requires >= {min_consensus_methods}); review individual method summaries."
                ),
            )
        )

    method_counts = iqr_flags.astype(int) + z_flags.astype(int) + mad_flags.astype(int)
    any_flagged_mask = method_counts >= 1
    consensus_mask = method_counts >= min_consensus_methods

    any_flagged_count = int(np.sum(any_flagged_mask))
    consensus_count = int(np.sum(consensus_mask))

    iso_timestamps: list[str | None] = [None] * total_rows
    ts_index: pd.DatetimeIndex | None = None
    if timestamp_col and timestamp_col in df.columns:
        iso_timestamps, ts_index = _format_local_timestamps(df[timestamp_col], timezone=timezone)

    spatial_ids: list[str | None] = (
        [str(v) if pd.notna(v) else None for v in df[spatial_id_col].tolist()]
        if spatial_id_col and spatial_id_col in df.columns
        else [None] * total_rows
    )

    # Temporal distribution of flagged anomalies (monthly for >62-day spans, else daily)
    temporal_buckets: list[AnomalyTemporalBucket] = []
    if ts_index is not None and any_flagged_count > 0:
        valid_ts = ts_index.dropna()
        if not valid_ts.empty:
            span_days = (valid_ts.max() - valid_ts.min()).total_seconds() / 86400.0
            fmt = "%Y-%m" if span_days > 62.0 else "%Y-%m-%d"
            bucket_totals: dict[str, int] = {}
            bucket_cons: dict[str, int] = {}
            for idx in np.flatnonzero(any_flagged_mask):
                t_val = ts_index[int(idx)]
                if pd.isna(t_val):
                    continue
                key = t_val.strftime(fmt)
                bucket_totals[key] = bucket_totals.get(key, 0) + 1
                if bool(consensus_mask[int(idx)]):
                    bucket_cons[key] = bucket_cons.get(key, 0) + 1
            for key in sorted(bucket_totals.keys()):
                temporal_buckets.append(
                    AnomalyTemporalBucket(
                        period=key,
                        total_flagged=bucket_totals[key],
                        consensus_flagged=bucket_cons.get(key, 0),
                    )
                )

    # Build explainable anomaly records sorted by consensus & severity
    flagged_indices = np.flatnonzero(any_flagged_mask)
    ranked_indices = sorted(
        (int(i) for i in flagged_indices),
        key=lambda i: (
            -int(consensus_mask[i]),
            -int(method_counts[i]),
            -abs(float(vals[i]) - median_val),
        ),
    )

    cap = max(1, int(max_records))
    if len(ranked_indices) > cap:
        diagnostics.append(
            DiagnosticMessage(
                code="ANOMALY_RECORDS_TRUNCATED",
                severity="info",
                message=(
                    f"Returning top {cap:,} of {len(ranked_indices):,} flagged observations "
                    "(prioritizing consensus anomalies and largest deviation from median); "
                    "summary counts reflect the full dataset."
                ),
            )
        )

    unit_suffix = f" {unit}" if unit else ""
    records: list[AnomalyRecord] = []
    for i in ranked_indices[:cap]:
        obs = float(vals[i])
        dev_med = obs - median_val
        direction = "HIGH" if dev_med >= 0 else "LOW"
        triggered: list[str] = []
        crossed: dict[str, str] = {}
        iqr_dist: float | None = None

        if bool(iqr_flags[i]):
            triggered.append("tukey_iqr")
            assert iqr_lo is not None and iqr_hi is not None
            if obs > iqr_hi:
                iqr_dist = obs - iqr_hi
                crossed["tukey_iqr"] = f"> upper fence {iqr_hi:.3f}{unit_suffix}"
            else:
                iqr_dist = iqr_lo - obs
                crossed["tukey_iqr"] = f"< lower fence {iqr_lo:.3f}{unit_suffix}"
        if bool(z_flags[i]):
            triggered.append("z_score")
            crossed["z_score"] = f"|z| = {abs(float(z_scores[i])):.2f} > {z_threshold}"
        if bool(mad_flags[i]):
            triggered.append("modified_z_mad")
            crossed["modified_z_mad"] = f"|M| = {abs(float(mod_z_scores[i])):.2f} > {mad_threshold}"

        is_cons = len(triggered) >= min_consensus_methods
        loc_parts: list[str] = []
        if iso_timestamps[i] is not None:
            loc_parts.append(f"at {iso_timestamps[i]}")
        if spatial_ids[i] is not None:
            loc_parts.append(f"for unit {spatial_ids[i]}")
        loc_str = f" ({', '.join(loc_parts)})" if loc_parts else ""

        cons_str = "Consensus anomaly" if is_cons else "Single-method statistical outlier"
        explanation = (
            f"{cons_str} for '{variable}'{loc_str}: observed {obs:.3f}{unit_suffix} "
            f"({dev_med:+.3f}{unit_suffix} from median {median_val:.3f}{unit_suffix}), "
            f"flagged by {', '.join(triggered)}. Inspect as a potential physical extreme; "
            "statistical flagging does not prove error or causation."
        )

        records.append(
            AnomalyRecord(
                label=ANOMALY_LABEL,
                dataset_scope=provenance.dataset_scope,
                provenance_data_type=provenance.data_type,
                variable=variable,
                unit=unit,
                record_index=i,
                timestamp=iso_timestamps[i],
                spatial_id=spatial_ids[i],
                observed_value=round(obs, 6),
                direction=direction,
                flagged_by_methods=triggered,
                method_count=len(triggered),
                is_consensus=is_cons,
                z_score=safe_float(float(z_scores[i]), digits=4) if np.isfinite(z_scores[i]) else None,
                modified_z_score=(
                    safe_float(float(mod_z_scores[i]), digits=4) if np.isfinite(mod_z_scores[i]) else None
                ),
                deviation_from_median=safe_float(dev_med, digits=4),
                iqr_distance_beyond_fence=safe_float(iqr_dist, digits=4),
                thresholds_crossed=crossed,
                explanation=explanation,
            )
        )

    return AnomalyDetectionResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        variable=variable,
        unit=unit,
        label=ANOMALY_LABEL,
        total_rows=total_rows,
        valid_count=valid_count,
        missing_count=missing_count,
        missing_pct=missing_pct,
        median=safe_float(median_val),
        mean=safe_float(mean_val),
        std=safe_float(std_val) if valid_count >= 2 else None,
        mad=safe_float(mad_val),
        skewness=desc.skewness,
        iqr_multiplier=iqr_multiplier,
        z_threshold=z_threshold,
        mad_threshold=mad_threshold,
        min_consensus_methods=min_consensus_methods,
        applicable_method_count=applicable_count,
        methods=methods,
        any_method_flagged_count=any_flagged_count,
        any_method_flagged_pct=round(any_flagged_count / valid_count * 100.0, 2),
        consensus_flagged_count=consensus_count,
        consensus_flagged_pct=round(consensus_count / valid_count * 100.0, 2),
        consensus_possible=consensus_possible,
        temporal_distribution=temporal_buckets,
        anomalies=records,
        diagnostics=diagnostics,
    )


def detect_anomalies(
    scope: str | DatasetScope,
    variable: str,
    *,
    iqr_multiplier: float = 1.5,
    z_threshold: float = 3.0,
    mad_threshold: float = 3.5,
    min_consensus_methods: int = 2,
    max_records: int = 100,
    root: Path | None = None,
) -> AnomalyDetectionResult:
    """Run multi-method anomaly detection on any allowlisted warehouse scope variable."""
    spec = get_scope_spec(scope)
    if spec.scope == DatasetScope.WARDS:
        gdf, prov = load_kolkata_wards_with_terrain(root=root)
        unit = {
            "area_km2": "km²",
            "elevation_mean_m": "m",
            "elevation_median_m": "m",
            "slope_mean_deg": "°",
        }.get(variable)
        return detect_anomalies_from_frame(
            pd.DataFrame(gdf.drop(columns=[gdf.geometry.name])),
            variable,
            provenance=prov,
            unit=unit,
            spatial_id_col="ward_id",
            iqr_multiplier=iqr_multiplier,
            z_threshold=z_threshold,
            mad_threshold=mad_threshold,
            min_consensus_methods=min_consensus_methods,
            max_records=max_records,
        )

    if spec.scope in {DatasetScope.H3_RES7, DatasetScope.H3_RES8}:
        gdf, prov = _load_spatial_geodataframe(spec.scope, root=root)
        return detect_anomalies_from_frame(
            pd.DataFrame(gdf.drop(columns=[gdf.geometry.name])),
            variable,
            provenance=prov,
            unit=prov.units.get(variable),
            spatial_id_col="h3_index",
            iqr_multiplier=iqr_multiplier,
            z_threshold=z_threshold,
            mad_threshold=mad_threshold,
            min_consensus_methods=min_consensus_methods,
            max_records=max_records,
        )

    if spec.is_long_format:
        loaded = load_scope_dataset(spec.scope, parameter=variable, root=root)
        if loaded.df.empty:
            raise InvalidColumnError(f"Parameter '{variable}' not found in '{spec.scope.value}'.")
        frame = loaded.df[[spec.timestamp_col, "value"]].rename(columns={"value": variable})
        return detect_anomalies_from_frame(
            frame,
            variable,
            provenance=loaded.provenance,
            unit=loaded.provenance.units.get(variable),
            timestamp_col=spec.timestamp_col,
            iqr_multiplier=iqr_multiplier,
            z_threshold=z_threshold,
            mad_threshold=mad_threshold,
            min_consensus_methods=min_consensus_methods,
            max_records=max_records,
        )

    cols = [c for c in [spec.timestamp_col, variable] if c is not None]
    loaded = load_scope_dataset(spec.scope, columns=cols, root=root)
    return detect_anomalies_from_frame(
        loaded.df,
        variable,
        provenance=loaded.provenance,
        unit=loaded.provenance.units.get(variable),
        timestamp_col=spec.timestamp_col,
        iqr_multiplier=iqr_multiplier,
        z_threshold=z_threshold,
        mad_threshold=mad_threshold,
        min_consensus_methods=min_consensus_methods,
        max_records=max_records,
    )


def detect_scope_anomalies_summary(
    scope: str | DatasetScope,
    *,
    variables: list[str] | None = None,
    max_records_per_variable: int = 20,
    root: Path | None = None,
) -> list[AnomalyDetectionResult]:
    """Run anomaly detection across multiple variables in an allowlisted warehouse scope."""
    spec = get_scope_spec(scope)
    if variables is None:
        if spec.scope == DatasetScope.WARDS:
            target_vars = ["area_km2", "elevation_mean_m", "slope_mean_deg"]
        else:
            target_vars = list(spec.default_units.keys())
    else:
        target_vars = list(variables)

    return [
        detect_anomalies(spec.scope, var, max_records=max_records_per_variable, root=root)
        for var in target_vars
    ]
