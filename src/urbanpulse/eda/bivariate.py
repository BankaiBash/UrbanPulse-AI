"""M2.3 — Bivariate correlation, Fisher-z CIs, and deterministic scatter payloads."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from urbanpulse.eda.data_loader import get_scope_spec, load_scope_dataset
from urbanpulse.eda.models import (
    BivariateAnalysisResult,
    DatasetProvenance,
    DatasetScope,
    DiagnosticMessage,
    ScatterPayload,
)
from urbanpulse.eda.validation import (
    InvalidColumnError,
    is_constant_series,
    safe_float,
    validate_numeric_series,
)

Z_95 = 1.959963984540054


def _fisher_z_ci(r: float, n: int) -> tuple[float | None, float | None]:
    """Compute Fisher z-transformed 95% confidence interval for Pearson r."""
    if n < 4 or not math.isfinite(r):
        return None, None
    if abs(r) >= 1.0 - 1e-12:
        val = 1.0 if r > 0 else -1.0
        return val, val
    z = math.atanh(r)
    se = 1.0 / math.sqrt(n - 3)
    lo = math.tanh(z - Z_95 * se)
    hi = math.tanh(z + Z_95 * se)
    return safe_float(lo, 6), safe_float(hi, 6)


def _describe_correlation(r: float | None, rho: float | None, n: int) -> str:
    if r is None and rho is None:
        return (
            f"Correlation is undefined for n={n} valid pairs (insufficient samples or constant variable)."
        )
    ref = r if r is not None else rho
    assert ref is not None
    mag = abs(ref)
    if mag < 0.10:
        strength = "negligible"
    elif mag < 0.30:
        strength = "weak"
    elif mag < 0.50:
        strength = "moderate"
    elif mag < 0.70:
        strength = "moderately strong"
    else:
        strength = "strong"
    direction = "positive" if ref > 0 else "negative" if ref < 0 else "zero"
    base = (
        f"Exploratory {strength} {direction} association (n={n:,}; "
        f"Pearson r={r if r is not None else 'n/a'}, Spearman rho={rho if rho is not None else 'n/a'}). "
        "Association does not establish causation or guarantee predictive power."
    )
    return base


def _build_scatter_payload(
    x_arr: np.ndarray,
    y_arr: np.ndarray,
    max_points: int,
) -> ScatterPayload:
    n = int(x_arr.size)
    if n == 0:
        return ScatterPayload(
            total_valid_pairs=0,
            displayed_pairs=0,
            downsampled=False,
            sampling_method="none",
            points=[],
        )
    cap = max(10, int(max_points))
    if n <= cap:
        indices = np.arange(n, dtype=int)
        downsampled = False
        method = "full_sample"
    else:
        indices = np.linspace(0, n - 1, num=cap, dtype=int)
        indices = np.unique(indices)
        downsampled = True
        method = "deterministic_uniform_index_stride"

    points = [
        {"x": round(float(x_arr[i]), 6), "y": round(float(y_arr[i]), 6)}
        for i in indices
    ]
    return ScatterPayload(
        total_valid_pairs=n,
        displayed_pairs=len(points),
        downsampled=downsampled,
        sampling_method=method,
        points=points,
    )


def analyze_bivariate_frame(
    df: pd.DataFrame,
    x_variable: str,
    y_variable: str,
    *,
    provenance: DatasetProvenance,
    x_unit: str | None = None,
    y_unit: str | None = None,
    max_scatter_points: int = 500,
    is_temporal_series: bool = False,
) -> BivariateAnalysisResult:
    """Compute Pearson/Spearman correlations, Fisher-z 95% CI, OLS reference, and scatter data."""
    if x_variable not in df.columns or y_variable not in df.columns:
        missing = [c for c in (x_variable, y_variable) if c not in df.columns]
        raise InvalidColumnError(f"Missing column(s) for bivariate analysis: {missing}")

    x_num = validate_numeric_series(df[x_variable], name=x_variable)
    y_num = validate_numeric_series(df[y_variable], name=y_variable)
    x_raw = x_num.to_numpy(dtype=np.float64, na_value=np.nan)
    y_raw = y_num.to_numpy(dtype=np.float64, na_value=np.nan)

    valid_mask = np.isfinite(x_raw) & np.isfinite(y_raw)
    x_val = x_raw[valid_mask]
    y_val = y_raw[valid_mask]
    n = int(x_val.size)
    dropped = int(len(df) - n)

    diagnostics: list[DiagnosticMessage] = []
    if dropped > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="PAIRWISE_MISSING_DROPPED",
                severity="info",
                message=f"Excluded {dropped:,} row(s) with missing or non-finite values in '{x_variable}' or '{y_variable}'.",
            )
        )
    if is_temporal_series:
        diagnostics.append(
            DiagnosticMessage(
                code="TEMPORAL_AUTOCORRELATION_CAVEAT",
                severity="warning",
                message=(
                    "Hourly meteorological observations are temporally autocorrelated (non-i.i.d.); "
                    "standard p-values and Fisher-z confidence intervals are exploratory indicators only."
                ),
            )
        )

    pearson_r: float | None = None
    pearson_p: float | None = None
    ci_lo: float | None = None
    ci_hi: float | None = None
    spearman_rho: float | None = None
    spearman_p: float | None = None
    ols_slope: float | None = None
    ols_intercept: float | None = None

    if n < 3:
        diagnostics.append(
            DiagnosticMessage(
                code="INSUFFICIENT_PAIRS",
                severity="warning",
                message=f"Only {n} valid observation pair(s); correlation requires at least 3.",
            )
        )
    elif is_constant_series(x_val) or is_constant_series(y_val):
        diagnostics.append(
            DiagnosticMessage(
                code="CONSTANT_VARIABLE",
                severity="warning",
                message=(
                    f"At least one variable ('{x_variable}' or '{y_variable}') has zero variance; "
                    "correlation coefficients are undefined."
                ),
            )
        )
    else:
        pr = stats.pearsonr(x_val, y_val)
        pearson_r = safe_float(pr.statistic)
        pearson_p = safe_float(pr.pvalue, digits=8)
        if pearson_r is not None:
            ci_lo, ci_hi = _fisher_z_ci(pearson_r, n)

        sr = stats.spearmanr(x_val, y_val)
        spearman_rho = safe_float(sr.statistic)
        spearman_p = safe_float(sr.pvalue, digits=8)

        slope, intercept = np.polyfit(x_val, y_val, 1)
        ols_slope = safe_float(slope)
        ols_intercept = safe_float(intercept)

        if pearson_r is not None and spearman_rho is not None and abs(pearson_r - spearman_rho) >= 0.20:
            diagnostics.append(
                DiagnosticMessage(
                    code="LINEAR_MONOTONIC_DIVERGENCE",
                    severity="info",
                    message=(
                        f"Pearson r ({pearson_r:.3f}) and Spearman rho ({spearman_rho:.3f}) diverge; "
                        "relationship may be non-linear or influenced by tail outliers."
                    ),
                )
            )
        if pearson_p is not None and pearson_p < 0.05 and pearson_r is not None and abs(pearson_r) < 0.15:
            diagnostics.append(
                DiagnosticMessage(
                    code="NEGLIGIBLE_PRACTICAL_EFFECT",
                    severity="info",
                    message=(
                        "Small p-value reflects sample size rather than substantial practical magnitude (|r| < 0.15)."
                    ),
                )
            )

    scatter = _build_scatter_payload(x_val, y_val, max_scatter_points)
    if scatter.downsampled:
        diagnostics.append(
            DiagnosticMessage(
                code="SCATTER_DOWNSAMPLED",
                severity="info",
                message=(
                    f"Scatter payload deterministically downsampled to {scatter.displayed_pairs:,} "
                    f"of {scatter.total_valid_pairs:,} pairs; all correlation statistics use the full sample."
                ),
            )
        )

    return BivariateAnalysisResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        x_variable=x_variable,
        y_variable=y_variable,
        x_unit=x_unit,
        y_unit=y_unit,
        sample_size=n,
        dropped_missing_pairs=dropped,
        pearson_r=pearson_r,
        pearson_p_value=pearson_p,
        pearson_ci_95_low=ci_lo,
        pearson_ci_95_high=ci_hi,
        spearman_rho=spearman_rho,
        spearman_p_value=spearman_p,
        ols_slope=ols_slope,
        ols_intercept=ols_intercept,
        interpretation=_describe_correlation(pearson_r, spearman_rho, n),
        scatter=scatter,
        diagnostics=diagnostics,
    )


def load_wide_frame_for_scope(
    scope: str | DatasetScope,
    *,
    root: Path | None = None,
) -> tuple[pd.DataFrame, DatasetProvenance, bool]:
    """Load a wide numeric DataFrame for any supported scope (pivoting long-form pilot safely)."""
    spec = get_scope_spec(scope)
    loaded = load_scope_dataset(spec.scope, root=root)
    is_temporal = spec.timestamp_col is not None

    if spec.is_long_format:
        pivoted = (
            loaded.df.pivot_table(
                index="observed_at_utc",
                columns="parameter",
                values="value",
                aggfunc="first",
            )
            .sort_index()
            .reset_index(drop=True)
        )
        pivoted.columns = [str(c) for c in pivoted.columns]
        return pivoted, loaded.provenance, is_temporal

    return loaded.df, loaded.provenance, is_temporal


def analyze_bivariate(
    scope: str | DatasetScope,
    x_variable: str,
    y_variable: str,
    *,
    max_scatter_points: int = 500,
    root: Path | None = None,
) -> BivariateAnalysisResult:
    """Load an allowlisted scope and run bivariate correlation & scatter analysis."""
    wide_df, provenance, is_temporal = load_wide_frame_for_scope(scope, root=root)
    return analyze_bivariate_frame(
        wide_df,
        x_variable,
        y_variable,
        provenance=provenance,
        x_unit=provenance.units.get(x_variable),
        y_unit=provenance.units.get(y_variable),
        max_scatter_points=max_scatter_points,
        is_temporal_series=is_temporal,
    )
