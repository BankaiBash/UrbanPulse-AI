"""M2.3 — Univariate exploratory analysis built on the M2.2 statistical engine."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from urbanpulse.eda.data_loader import load_scope_variable_series
from urbanpulse.eda.models import (
    CircularStats,
    DatasetProvenance,
    DatasetScope,
    DiagnosticMessage,
    IqrOutlierBounds,
    UnivariateAnalysisResult,
)
from urbanpulse.eda.statistics import (
    compute_circular_stats,
    compute_descriptive_stats,
    compute_histogram,
    compute_kde,
)
from urbanpulse.eda.validation import safe_float, validate_numeric_series

CIRCULAR_VARIABLES = {"wind_direction_10m"}


def compute_iqr_outliers(series: pd.Series, variable: str) -> IqrOutlierBounds:
    """Compute Tukey 1.5×IQR outlier fences and counts without labeling outliers as errors."""
    numeric = validate_numeric_series(series, name=variable)
    arr = numeric.to_numpy(dtype=np.float64, na_value=np.nan)
    finite = arr[np.isfinite(arr)]
    n = int(finite.size)
    if n < 4:
        return IqrOutlierBounds(
            note=(
                "Insufficient valid observations (< 4) to compute IQR outlier fences."
            )
        )

    q1, q3 = np.percentile(finite, [25.0, 75.0])
    iqr = float(q3 - q1)
    lower = float(q1 - 1.5 * iqr)
    upper = float(q3 + 1.5 * iqr)
    below = int(np.sum(finite < lower))
    above = int(np.sum(finite > upper))
    total_flagged = below + above
    return IqrOutlierBounds(
        lower_fence=safe_float(lower),
        upper_fence=safe_float(upper),
        below_lower_count=below,
        above_upper_count=above,
        total_flagged_count=total_flagged,
        flagged_pct=round(total_flagged / n * 100.0, 2),
    )


def analyze_univariate_series(
    series: pd.Series,
    *,
    variable: str,
    provenance: DatasetProvenance,
    unit: str | None = None,
    bins: int = 20,
    kde_points: int = 100,
) -> UnivariateAnalysisResult:
    """Run full univariate analysis on a Series using M2.2 statistical foundations."""
    desc = compute_descriptive_stats(series, variable=variable, unit=unit)
    hist = compute_histogram(series, variable=variable, method="fd", fallback_bins=bins)
    kde = compute_kde(series, variable=variable, grid_points=kde_points)
    iqr_out = compute_iqr_outliers(series, variable=variable)

    diagnostics: list[DiagnosticMessage] = list(desc.diagnostics)
    circular: CircularStats | None = None
    if variable.lower() in CIRCULAR_VARIABLES:
        circular = compute_circular_stats(series, variable=variable, unit=unit or "°")
        diagnostics.extend(circular.diagnostics)
        diagnostics.append(
            DiagnosticMessage(
                code="CIRCULAR_VARIABLE",
                severity="info",
                message=(
                    f"'{variable}' is a circular angular variable (0° ≡ 360°); "
                    "use circular_mean_deg rather than linear arithmetic mean."
                ),
            )
        )

    if iqr_out.total_flagged_count > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="IQR_OUTLIERS_DETECTED",
                severity="info",
                message=(
                    f"{iqr_out.total_flagged_count:,} observation(s) ({iqr_out.flagged_pct:.2f}%) "
                    "fall outside 1.5×IQR fences; inspect as potential physical extremes rather than errors."
                ),
            )
        )

    if hist.suppressed and hist.suppression_reason:
        diagnostics.append(
            DiagnosticMessage(
                code="HISTOGRAM_SUPPRESSED",
                severity="info",
                message=hist.suppression_reason,
            )
        )
    if kde.suppressed and kde.suppression_reason:
        diagnostics.append(
            DiagnosticMessage(
                code="KDE_SUPPRESSED",
                severity="info",
                message=kde.suppression_reason,
            )
        )

    return UnivariateAnalysisResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        variable=variable,
        unit=unit,
        descriptive=desc,
        circular=circular,
        histogram=hist,
        kde=kde,
        iqr_outliers=iqr_out,
        diagnostics=diagnostics,
    )


def analyze_univariate(
    scope: str | DatasetScope,
    variable: str,
    *,
    bins: int = 20,
    kde_points: int = 100,
    root: Path | None = None,
) -> UnivariateAnalysisResult:
    """Load an allowlisted warehouse scope variable and run full univariate analysis."""
    series, unit, provenance = load_scope_variable_series(scope, variable, root=root)
    return analyze_univariate_series(
        series,
        variable=variable,
        provenance=provenance,
        unit=unit,
        bins=bins,
        kde_points=kde_points,
    )
