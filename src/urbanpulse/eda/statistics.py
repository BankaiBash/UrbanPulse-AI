"""Mathematically rigorous statistical foundations for Module 2 Exploratory Data Intelligence."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import stats

from urbanpulse.eda.models import (
    CircularStats,
    ColumnMissingness,
    DescriptiveStats,
    DiagnosticMessage,
    HistogramResult,
    KdeResult,
    MissingnessReport,
)
from urbanpulse.eda.validation import (
    is_constant_series,
    safe_float,
    validate_numeric_series,
)

PERCENTILE_LEVELS: tuple[tuple[str, float], ...] = (
    ("p01", 1.0),
    ("p05", 5.0),
    ("p25", 25.0),
    ("p50", 50.0),
    ("p75", 75.0),
    ("p95", 95.0),
    ("p99", 99.0),
)


def _extract_finite_array(series: pd.Series, name: str) -> tuple[np.ndarray, int, int]:
    """Return `(finite_values, total_count, non_finite_or_missing_count)`."""
    numeric = validate_numeric_series(series, name=name)
    total = int(len(numeric))
    raw_arr = numeric.to_numpy(dtype=np.float64, na_value=np.nan)
    finite = raw_arr[np.isfinite(raw_arr)]
    missing = total - int(finite.size)
    return finite, total, missing


def compute_descriptive_stats(
    series: pd.Series,
    *,
    variable: str,
    unit: str | None = None,
) -> DescriptiveStats:
    """Compute descriptive statistics, percentiles, shape metrics, and data-driven diagnostics."""
    finite, total, missing = _extract_finite_array(series, variable)
    valid_count = int(finite.size)
    missing_pct = round((missing / total * 100.0) if total > 0 else 0.0, 2)
    diagnostics: list[DiagnosticMessage] = []

    if total == 0:
        diagnostics.append(
            DiagnosticMessage(
                code="EMPTY_SERIES",
                severity="warning",
                message=f"Variable '{variable}' contains zero records.",
            )
        )
        return DescriptiveStats(
            variable=variable,
            unit=unit,
            total_count=0,
            valid_count=0,
            missing_count=0,
            missing_pct=0.0,
            diagnostics=diagnostics,
        )

    if missing_pct >= 20.0:
        diagnostics.append(
            DiagnosticMessage(
                code="HIGH_MISSINGNESS",
                severity="warning",
                message=f"{missing_pct:.1f}% of values ({missing:,}/{total:,}) are missing or non-finite.",
            )
        )

    if valid_count == 0:
        diagnostics.append(
            DiagnosticMessage(
                code="ALL_MISSING",
                severity="warning",
                message=f"All {total:,} records for '{variable}' are missing (NULL); statistics are undefined.",
            )
        )
        return DescriptiveStats(
            variable=variable,
            unit=unit,
            total_count=total,
            valid_count=0,
            missing_count=missing,
            missing_pct=missing_pct,
            diagnostics=diagnostics,
        )

    constant = is_constant_series(finite)
    zero_fraction = round(float(np.mean(finite == 0.0)), 4)

    mean_val = safe_float(np.mean(finite))
    median_val = safe_float(np.median(finite))
    min_val = safe_float(np.min(finite))
    max_val = safe_float(np.max(finite))
    var_val = safe_float(np.var(finite, ddof=1)) if valid_count >= 2 else None
    std_val = safe_float(np.std(finite, ddof=1)) if valid_count >= 2 else None

    pct_map: dict[str, float | None] = {}
    for label, q in PERCENTILE_LEVELS:
        pct_map[label] = safe_float(np.percentile(finite, q))

    q1 = pct_map["p25"]
    q3 = pct_map["p75"]
    iqr_val = safe_float(q3 - q1) if (q1 is not None and q3 is not None) else None

    # Suppress misleading skewness/kurtosis on constant or tiny samples
    skew_val: float | None = None
    kurt_val: float | None = None
    if constant:
        diagnostics.append(
            DiagnosticMessage(
                code="ZERO_VARIANCE",
                severity="warning",
                message=f"All {valid_count:,} valid observations equal {min_val}; skewness and kurtosis suppressed.",
            )
        )
    elif valid_count < 4:
        diagnostics.append(
            DiagnosticMessage(
                code="INSUFFICIENT_SAMPLE_SHAPE",
                severity="warning",
                message=f"Only {valid_count} valid observation(s); higher-order shape metrics suppressed (requires >= 4).",
            )
        )
    else:
        skew_val = safe_float(stats.skew(finite, bias=False))
        kurt_val = safe_float(stats.kurtosis(finite, fisher=True, bias=False))

    if zero_fraction >= 0.80 and not constant:
        diagnostics.append(
            DiagnosticMessage(
                code="ZERO_INFLATED",
                severity="info",
                message=(
                    f"{zero_fraction * 100:.1f}% of valid observations are exactly 0; "
                    "distribution is heavily zero-inflated — interpret mean/kurtosis cautiously."
                ),
            )
        )

    return DescriptiveStats(
        variable=variable,
        unit=unit,
        total_count=total,
        valid_count=valid_count,
        missing_count=missing,
        missing_pct=missing_pct,
        mean=mean_val,
        median=median_val,
        variance=var_val,
        std=std_val,
        min=min_val,
        max=max_val,
        q1=q1,
        q3=q3,
        iqr=iqr_val,
        percentiles=pct_map,
        skewness=skew_val,
        excess_kurtosis=kurt_val,
        is_constant=constant,
        zero_fraction=zero_fraction,
        diagnostics=diagnostics,
    )


def compute_circular_stats(
    series: pd.Series,
    *,
    variable: str = "wind_direction_10m",
    unit: str = "°",
    resultant_threshold: float = 1e-6,
) -> CircularStats:
    """Compute circular mean direction [0, 360) and resultant vector length R.

    Never uses arithmetic mean for angular data (handles 0°/360° wrap-around).
    """
    finite, total, missing = _extract_finite_array(series, variable)
    valid_count = int(finite.size)
    missing_pct = round((missing / total * 100.0) if total > 0 else 0.0, 2)
    diagnostics: list[DiagnosticMessage] = []

    if valid_count == 0:
        diagnostics.append(
            DiagnosticMessage(
                code="NO_VALID_ANGLES",
                severity="warning",
                message=f"No valid directional observations available for '{variable}'.",
            )
        )
        return CircularStats(
            variable=variable,
            unit=unit,
            total_count=total,
            valid_count=0,
            missing_count=missing,
            missing_pct=missing_pct,
            mean_direction_defined=False,
            diagnostics=diagnostics,
        )

    radians = np.deg2rad(np.mod(finite, 360.0))
    sin_mean = float(np.mean(np.sin(radians)))
    cos_mean = float(np.mean(np.cos(radians)))
    resultant = math.hypot(sin_mean, cos_mean)

    if resultant <= resultant_threshold:
        diagnostics.append(
            DiagnosticMessage(
                code="UNDEFINED_CIRCULAR_MEAN",
                severity="warning",
                message=(
                    f"Resultant vector length R={resultant:.6f} is effectively zero "
                    "(opposing or uniform directions); mean wind direction is undefined."
                ),
            )
        )
        return CircularStats(
            variable=variable,
            unit=unit,
            total_count=total,
            valid_count=valid_count,
            missing_count=missing,
            missing_pct=missing_pct,
            circular_mean_deg=None,
            resultant_length=safe_float(resultant),
            circular_std_rad=None,
            mean_direction_defined=False,
            diagnostics=diagnostics,
        )

    angle_rad = math.atan2(sin_mean, cos_mean)
    mean_deg = math.degrees(angle_rad) % 360.0
    # Guard against floating point returning 360.0 instead of 0.0
    if math.isclose(mean_deg, 360.0, abs_tol=1e-9):
        mean_deg = 0.0

    clamped_r = min(1.0, max(1e-12, resultant))
    circ_std = math.sqrt(-2.0 * math.log(clamped_r)) if clamped_r < 1.0 else 0.0

    if resultant < 0.25:
        diagnostics.append(
            DiagnosticMessage(
                code="HIGH_DIRECTIONAL_DISPERSION",
                severity="info",
                message=(
                    f"Low directional concentration (R={resultant:.3f}); "
                    "directions vary widely around the compass."
                ),
            )
        )

    return CircularStats(
        variable=variable,
        unit=unit,
        total_count=total,
        valid_count=valid_count,
        missing_count=missing,
        missing_pct=missing_pct,
        circular_mean_deg=safe_float(mean_deg, digits=3),
        resultant_length=safe_float(resultant, digits=6),
        circular_std_rad=safe_float(circ_std, digits=6),
        mean_direction_defined=True,
        diagnostics=diagnostics,
    )


def compute_histogram(
    series: pd.Series,
    *,
    variable: str,
    method: str = "fd",
    fallback_bins: int = 20,
    max_bins: int = 60,
) -> HistogramResult:
    """Compute histogram using Freedman–Diaconis rule with fixed-bin fallback."""
    finite, _, _ = _extract_finite_array(series, variable)
    if finite.size == 0:
        return HistogramResult(
            variable=variable,
            method=method,
            bin_count=0,
            suppressed=True,
            suppression_reason="No valid observations available.",
        )
    if is_constant_series(finite):
        return HistogramResult(
            variable=variable,
            method=method,
            bin_count=0,
            suppressed=True,
            suppression_reason="Zero-variance constant distribution; histogram suppressed.",
        )

    chosen_method = method
    n_bins = max(1, min(max_bins, int(fallback_bins)))
    if method == "fd":
        q75, q25 = np.percentile(finite, [75, 25])
        iqr = float(q75 - q25)
        span = float(np.max(finite) - np.min(finite))
        if iqr > 0.0 and span > 0.0:
            width = 2.0 * iqr / (finite.size ** (1.0 / 3.0))
            if width > 0.0:
                n_bins = max(2, min(max_bins, int(math.ceil(span / width))))
            else:
                chosen_method = "fixed_fallback"
        else:
            chosen_method = "fixed_fallback"

    counts, edges = np.histogram(finite, bins=n_bins)
    return HistogramResult(
        variable=variable,
        method=chosen_method,
        bin_count=int(len(counts)),
        bin_edges=[round(float(e), 6) for e in edges],
        counts=[int(c) for c in counts],
        suppressed=False,
    )


def compute_kde(
    series: pd.Series,
    *,
    variable: str,
    grid_points: int = 100,
) -> KdeResult:
    """Compute Gaussian KDE when mathematically well-defined; suppress degenerate cases."""
    finite, _, _ = _extract_finite_array(series, variable)
    if finite.size < 5:
        return KdeResult(
            variable=variable,
            suppressed=True,
            suppression_reason=f"Insufficient valid samples ({finite.size} < 5) for KDE.",
        )
    if is_constant_series(finite):
        return KdeResult(
            variable=variable,
            suppressed=True,
            suppression_reason="Zero-variance distribution; KDE suppressed.",
        )

    # Check extreme degeneracy (>95% identical mode value, e.g., dry-month precipitation)
    _, counts = np.unique(finite, return_counts=True)
    if float(np.max(counts)) / float(finite.size) > 0.95:
        return KdeResult(
            variable=variable,
            suppressed=True,
            suppression_reason="Degenerate distribution (>95% identical values); KDE suppressed.",
        )

    try:
        kde = stats.gaussian_kde(finite)
        lo, hi = float(np.min(finite)), float(np.max(finite))
        grid = np.linspace(lo, hi, max(10, grid_points))
        density = kde(grid)
    except Exception as exc:
        return KdeResult(
            variable=variable,
            suppressed=True,
            suppression_reason=f"KDE estimation failed ({type(exc).__name__}).",
        )

    return KdeResult(
        variable=variable,
        x=[round(float(v), 6) for v in grid],
        density=[round(float(d), 6) for d in density],
        suppressed=False,
    )


def compute_missingness(df: pd.DataFrame) -> MissingnessReport:
    """Compute column-level and dataset-level missing-value statistics without imputation."""
    total_rows = int(len(df))
    total_cols = int(len(df.columns))
    total_cells = total_rows * total_cols
    col_items: list[ColumnMissingness] = []
    missing_cells = 0
    cols_with_missing = 0

    for col in df.columns:
        s = df[col]
        if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
            arr = pd.to_numeric(s, errors="coerce").to_numpy(dtype=np.float64, na_value=np.nan)
            miss_cnt = int(np.sum(~np.isfinite(arr)))
        else:
            miss_cnt = int(s.isna().sum())
        valid_cnt = total_rows - miss_cnt
        miss_pct = round((miss_cnt / total_rows * 100.0) if total_rows > 0 else 0.0, 2)
        missing_cells += miss_cnt
        if miss_cnt > 0:
            cols_with_missing += 1
        col_items.append(
            ColumnMissingness(
                column=str(col),
                dtype=str(s.dtype),
                total_count=total_rows,
                valid_count=valid_cnt,
                missing_count=miss_cnt,
                missing_pct=miss_pct,
            )
        )

    valid_cells = total_cells - missing_cells
    overall_missing_pct = round((missing_cells / total_cells * 100.0) if total_cells > 0 else 0.0, 2)
    overall_completeness_pct = round(100.0 - overall_missing_pct if total_cells > 0 else 0.0, 2)
    diagnostics: list[DiagnosticMessage] = []
    if cols_with_missing > 0:
        all_null_cols = [c.column for c in col_items if c.missing_pct == 100.0]
        if all_null_cols:
            diagnostics.append(
                DiagnosticMessage(
                    code="COMPLETELY_NULL_COLUMNS",
                    severity="warning",
                    message=(
                        f"Column(s) completely NULL (100% missing): {', '.join(all_null_cols)}. "
                        "Values preserved as NULL (not zero-filled)."
                    ),
                )
            )

    return MissingnessReport(
        total_rows=total_rows,
        total_columns=total_cols,
        total_cells=total_cells,
        valid_cells=valid_cells,
        missing_cells=missing_cells,
        overall_completeness_pct=overall_completeness_pct,
        overall_missing_pct=overall_missing_pct,
        columns_with_missing=cols_with_missing,
        columns=col_items,
        diagnostics=diagnostics,
    )
