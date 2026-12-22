"""M2.3 — Multivariate analysis: correlation matrices, VIF, and standardized PCA."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler

from urbanpulse.eda.bivariate import load_wide_frame_for_scope
from urbanpulse.eda.models import (
    CorrelationMatrixResult,
    DatasetProvenance,
    DatasetScope,
    DiagnosticMessage,
    PcaResult,
    VifItem,
    VifResult,
)
from urbanpulse.eda.validation import (
    InvalidColumnError,
    is_constant_series,
    safe_float,
    validate_numeric_series,
)

EXCLUDED_NON_FEATURE_COLS = {
    "latitude",
    "longitude",
    "center_lat",
    "center_lon",
    "resolution",
    "weather_code",
    "bbox_min_lon",
    "bbox_min_lat",
    "bbox_max_lon",
    "bbox_max_lat",
}
CIRCULAR_COLS = {"wind_direction_10m"}


def _select_candidate_numeric_columns(
    df: pd.DataFrame,
    variables: list[str] | None,
    *,
    exclude_circular: bool = True,
) -> tuple[list[str], dict[str, str]]:
    """Identify eligible numeric columns and record explicit exclusion reasons."""
    excluded: dict[str, str] = {}
    if variables is not None:
        missing = [c for c in variables if c not in df.columns]
        if missing:
            raise InvalidColumnError(f"Requested variable(s) not found in dataset: {missing}")
        candidates = list(variables)
    else:
        candidates = [
            str(c)
            for c in df.columns
            if pd.api.types.is_numeric_dtype(df[c])
            and not pd.api.types.is_bool_dtype(df[c])
            and str(c) not in EXCLUDED_NON_FEATURE_COLS
            and not str(c).startswith("is_outlier_")
            and not str(c).startswith("is_range_")
        ]

    eligible: list[str] = []
    for col in candidates:
        if exclude_circular and col.lower() in CIRCULAR_COLS:
            excluded[col] = "circular_angular_variable"
            continue
        series = validate_numeric_series(df[col], name=col)
        arr = series.to_numpy(dtype=np.float64, na_value=np.nan)
        finite = arr[np.isfinite(arr)]
        if finite.size == 0:
            excluded[col] = "all_missing_null"
            continue
        if is_constant_series(finite):
            excluded[col] = "zero_variance_constant"
            continue
        eligible.append(col)

    return eligible, excluded


def compute_correlation_matrix_from_frame(
    df: pd.DataFrame,
    *,
    provenance: DatasetProvenance,
    variables: list[str] | None = None,
    method: str = "pearson",
) -> CorrelationMatrixResult:
    """Compute pairwise Pearson or Spearman correlation matrix with exact pairwise n."""
    if method not in {"pearson", "spearman"}:
        raise ValueError("method must be 'pearson' or 'spearman'.")

    eligible, excluded = _select_candidate_numeric_columns(df, variables, exclude_circular=True)
    diagnostics: list[DiagnosticMessage] = []
    if excluded:
        diagnostics.append(
            DiagnosticMessage(
                code="VARIABLES_EXCLUDED",
                severity="info",
                message=f"Excluded {len(excluded)} variable(s) from correlation matrix: {excluded}.",
            )
        )

    k = len(eligible)
    matrix: list[list[float | None]] = [[None] * k for _ in range(k)]
    counts: list[list[int]] = [[0] * k for _ in range(k)]

    arrays = [
        validate_numeric_series(df[c], name=c).to_numpy(dtype=np.float64, na_value=np.nan)
        for c in eligible
    ]

    for i in range(k):
        for j in range(i, k):
            mask = np.isfinite(arrays[i]) & np.isfinite(arrays[j])
            n_ij = int(np.sum(mask))
            counts[i][j] = counts[j][i] = n_ij
            if i == j:
                val = 1.0 if n_ij >= 2 else None
            elif n_ij < 3:
                val = None
            else:
                xi = arrays[i][mask]
                xj = arrays[j][mask]
                if is_constant_series(xi) or is_constant_series(xj):
                    val = None
                elif method == "pearson":
                    val = safe_float(stats.pearsonr(xi, xj).statistic)
                else:
                    val = safe_float(stats.spearmanr(xi, xj).statistic)
            matrix[i][j] = matrix[j][i] = val

    return CorrelationMatrixResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        method=method,
        variables=eligible,
        excluded_variables=excluded,
        matrix=matrix,
        sample_counts=counts,
        diagnostics=diagnostics,
    )


def compute_vif_from_frame(
    df: pd.DataFrame,
    *,
    provenance: DatasetProvenance,
    variables: list[str] | None = None,
) -> VifResult:
    """Compute Variance Inflation Factors (with intercept) on complete-case predictors."""
    eligible, excluded = _select_candidate_numeric_columns(df, variables, exclude_circular=True)
    diagnostics: list[DiagnosticMessage] = []

    if len(eligible) < 2:
        diagnostics.append(
            DiagnosticMessage(
                code="INSUFFICIENT_PREDICTORS_FOR_VIF",
                severity="warning",
                message=f"VIF requires at least 2 non-constant predictors; found {len(eligible)}.",
            )
        )
        return VifResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            sample_size_used=0,
            rows_dropped_missing=int(len(df)),
            included_variables=eligible,
            excluded_variables=excluded,
            items=[],
            diagnostics=diagnostics,
        )

    sub = df[eligible].apply(lambda s: validate_numeric_series(s, name=str(s.name)))
    arr = sub.to_numpy(dtype=np.float64, na_value=np.nan)
    complete_mask = np.all(np.isfinite(arr), axis=1)
    clean = arr[complete_mask]
    n_used = int(clean.shape[0])
    n_dropped = int(len(df) - n_used)

    if n_dropped > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="COMPLETE_CASE_DROPPED_ROWS",
                severity="info",
                message=f"Dropped {n_dropped:,} incomplete row(s) for VIF without silent imputation.",
            )
        )

    # Re-check constant columns after complete-case filtering
    post_eligible: list[str] = []
    post_indices: list[int] = []
    for idx, col in enumerate(eligible):
        if is_constant_series(clean[:, idx]):
            excluded[col] = "zero_variance_after_complete_case"
        else:
            post_eligible.append(col)
            post_indices.append(idx)

    p = len(post_eligible)
    if p < 2 or n_used < p + 2:
        diagnostics.append(
            DiagnosticMessage(
                code="UNSUITABLE_MATRIX_FOR_VIF",
                severity="warning",
                message=(
                    f"Insufficient complete observations (n={n_used}) for {p} predictor(s); "
                    f"requires n >= {p + 2} and p >= 2."
                ),
            )
        )
        return VifResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            sample_size_used=n_used,
            rows_dropped_missing=n_dropped,
            included_variables=post_eligible,
            excluded_variables=excluded,
            items=[],
            diagnostics=diagnostics,
        )

    x_mat = clean[:, post_indices]
    items: list[VifItem] = []
    high_vif_cols: list[str] = []

    for j, col in enumerate(post_eligible):
        y_j = x_mat[:, j]
        others = np.delete(x_mat, j, axis=1)
        design = np.column_stack([np.ones(n_used), others])  # explicit intercept
        coef, *_ = np.linalg.lstsq(design, y_j, rcond=None)
        y_hat = design @ coef
        ss_res = float(np.sum((y_j - y_hat) ** 2))
        ss_tot = float(np.sum((y_j - np.mean(y_j)) ** 2))
        r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else 1.0
        denom = 1.0 - r2
        if denom <= 1e-12:
            items.append(
                VifItem(
                    variable=col,
                    vif=None,
                    severity="PERFECT_COLLINEARITY",
                    note="Exact linear combination of other predictors (R² ≈ 1.0; infinite VIF).",
                )
            )
            high_vif_cols.append(col)
        else:
            vif_val = safe_float(1.0 / denom, digits=4)
            assert vif_val is not None
            if vif_val >= 10.0:
                sev = "HIGH"
                note = "Severe multicollinearity (VIF >= 10); consider pruning or regularizing."
                high_vif_cols.append(col)
            elif vif_val >= 5.0:
                sev = "MODERATE"
                note = "Moderate multicollinearity (5 <= VIF < 10)."
            else:
                sev = "LOW"
                note = "Low multicollinearity (VIF < 5)."
            items.append(VifItem(variable=col, vif=vif_val, severity=sev, note=note))

    if high_vif_cols:
        diagnostics.append(
            DiagnosticMessage(
                code="HIGH_MULTICOLLINEARITY",
                severity="warning",
                message=f"High or perfect multicollinearity detected in: {', '.join(high_vif_cols)}.",
            )
        )

    return VifResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        sample_size_used=n_used,
        rows_dropped_missing=n_dropped,
        included_variables=post_eligible,
        excluded_variables=excluded,
        items=items,
        diagnostics=diagnostics,
    )


def compute_pca_from_frame(
    df: pd.DataFrame,
    *,
    provenance: DatasetProvenance,
    variables: list[str] | None = None,
    max_scores: int = 500,
    min_samples: int = 10,
) -> PcaResult:
    """Perform standardized, complete-case, deterministic PCA via scikit-learn."""
    eligible, excluded = _select_candidate_numeric_columns(df, variables, exclude_circular=True)
    diagnostics: list[DiagnosticMessage] = []

    if len(eligible) < 2:
        diagnostics.append(
            DiagnosticMessage(
                code="INSUFFICIENT_VARIABLES_FOR_PCA",
                severity="warning",
                message=f"PCA requires at least 2 non-constant numeric variables; found {len(eligible)}.",
            )
        )
        return PcaResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            sample_size_used=0,
            rows_dropped_missing=int(len(df)),
            included_variables=eligible,
            excluded_variables=excluded,
            diagnostics=diagnostics,
        )

    sub = df[eligible].apply(lambda s: validate_numeric_series(s, name=str(s.name)))
    arr = sub.to_numpy(dtype=np.float64, na_value=np.nan)
    complete_mask = np.all(np.isfinite(arr), axis=1)
    clean = arr[complete_mask]
    n_used = int(clean.shape[0])
    n_dropped = int(len(df) - n_used)

    if n_dropped > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="COMPLETE_CASE_DROPPED_ROWS",
                severity="info",
                message=f"Dropped {n_dropped:,} row(s) with missing values prior to PCA (no silent imputation).",
            )
        )

    post_eligible: list[str] = []
    post_indices: list[int] = []
    for idx, col in enumerate(eligible):
        if is_constant_series(clean[:, idx]):
            excluded[col] = "zero_variance_after_complete_case"
        else:
            post_eligible.append(col)
            post_indices.append(idx)

    p = len(post_eligible)
    if p < 2 or n_used < max(min_samples, p + 1):
        diagnostics.append(
            DiagnosticMessage(
                code="INSUFFICIENT_SAMPLES_FOR_PCA",
                severity="warning",
                message=(
                    f"Insufficient complete-case observations (n={n_used}) for {p} variables "
                    f"(requires n >= {max(min_samples, p + 1)} and p >= 2)."
                ),
            )
        )
        return PcaResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            sample_size_used=n_used,
            rows_dropped_missing=n_dropped,
            included_variables=post_eligible,
            excluded_variables=excluded,
            diagnostics=diagnostics,
        )

    x_clean = clean[:, post_indices]
    scaler = StandardScaler()
    x_scaled = scaler.fit_transform(x_clean)

    pca = PCA(svd_solver="full", random_state=42)
    scores_mat = pca.fit_transform(x_scaled)

    # Canonicalize component signs (largest absolute loading per component positive) for deterministic output
    components = pca.components_.copy()
    for c_idx in range(components.shape[0]):
        max_abs_i = int(np.argmax(np.abs(components[c_idx])))
        if components[c_idx, max_abs_i] < 0:
            components[c_idx] *= -1.0
            scores_mat[:, c_idx] *= -1.0

    evr = [round(float(v), 6) for v in pca.explained_variance_ratio_]
    cum_evr = [round(float(v), 6) for v in np.cumsum(pca.explained_variance_ratio_)]
    loadings = {
        f"PC{i + 1}": [round(float(v), 6) for v in components[i]]
        for i in range(components.shape[0])
    }

    cap = max(10, int(max_scores))
    if n_used <= cap:
        idx_sample = np.arange(n_used, dtype=int)
        downsampled = False
    else:
        idx_sample = np.unique(np.linspace(0, n_used - 1, num=cap, dtype=int))
        downsampled = True
        diagnostics.append(
            DiagnosticMessage(
                code="PCA_SCORES_DOWNSAMPLED",
                severity="info",
                message=(
                    f"Score payload deterministically downsampled to {len(idx_sample):,} of {n_used:,} rows; "
                    "PCA itself was fit on all complete-case rows."
                ),
            )
        )

    n_score_cols = min(3, scores_mat.shape[1])
    score_rows = [
        {f"PC{c + 1}": round(float(scores_mat[r, c]), 6) for c in range(n_score_cols)}
        for r in idx_sample
    ]

    if excluded:
        diagnostics.append(
            DiagnosticMessage(
                code="VARIABLES_EXCLUDED",
                severity="info",
                message=f"Excluded {len(excluded)} variable(s) from PCA: {excluded}.",
            )
        )

    return PcaResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        standardized=True,
        sample_size_used=n_used,
        rows_dropped_missing=n_dropped,
        included_variables=post_eligible,
        excluded_variables=excluded,
        n_components=int(components.shape[0]),
        explained_variance_ratio=evr,
        cumulative_explained_variance=cum_evr,
        loadings=loadings,
        scores_total=n_used,
        scores_displayed=len(score_rows),
        scores_downsampled=downsampled,
        scores=score_rows,
        diagnostics=diagnostics,
    )


def compute_correlation_matrix(
    scope: str | DatasetScope,
    *,
    variables: list[str] | None = None,
    method: str = "pearson",
    root: Path | None = None,
) -> CorrelationMatrixResult:
    """Load an allowlisted warehouse scope and compute pairwise correlation matrix."""
    wide_df, provenance, _ = load_wide_frame_for_scope(scope, root=root)
    return compute_correlation_matrix_from_frame(
        wide_df, provenance=provenance, variables=variables, method=method
    )


def compute_vif(
    scope: str | DatasetScope,
    *,
    variables: list[str] | None = None,
    root: Path | None = None,
) -> VifResult:
    """Load an allowlisted warehouse scope and compute predictor VIFs."""
    wide_df, provenance, _ = load_wide_frame_for_scope(scope, root=root)
    return compute_vif_from_frame(wide_df, provenance=provenance, variables=variables)


def compute_pca(
    scope: str | DatasetScope,
    *,
    variables: list[str] | None = None,
    max_scores: int = 500,
    root: Path | None = None,
) -> PcaResult:
    """Load an allowlisted warehouse scope and compute standardized complete-case PCA."""
    wide_df, provenance, _ = load_wide_frame_for_scope(scope, root=root)
    return compute_pca_from_frame(
        wide_df, provenance=provenance, variables=variables, max_scores=max_scores
    )
