"""Deterministic unit tests for M2.3 univariate, bivariate, and multivariate EDA modules."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest

from urbanpulse.common.provenance import DataType
from urbanpulse.eda import (
    DatasetProvenance,
    DatasetScope,
    InvalidColumnError,
    analyze_bivariate_frame,
    analyze_univariate_series,
    compute_correlation_matrix_from_frame,
    compute_iqr_outliers,
    compute_pca_from_frame,
    compute_vif_from_frame,
)


def _dummy_provenance(
    scope: DatasetScope = DatasetScope.PILOT_JAN_2025,
    data_type: DataType = DataType.HISTORICAL,
    row_count: int = 100,
) -> DatasetProvenance:
    return DatasetProvenance(
        dataset_id="synthetic_unit_test",
        dataset_scope=scope,
        warehouse_view="synthetic_view",
        data_type=data_type,
        availability_status="AVAILABLE",
        source="Synthetic Deterministic Test Fixture",
        row_count=row_count,
    )


# ---------------------------------------------------------------------------
# Univariate Analysis Tests
# ---------------------------------------------------------------------------


def test_univariate_known_stats_histogram_and_iqr_outliers():
    # Base core [10, 11, 12, 13, 14, 15, 16, 17, 18, 19] + two clear extreme values (-20, 60)
    vals = [-20.0, 10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0, 18.0, 19.0, 60.0]
    s = pd.Series(vals, dtype=float)
    prov = _dummy_provenance(row_count=len(vals))

    res = analyze_univariate_series(s, variable="temperature_2m", provenance=prov, unit="°C")

    assert res.variable == "temperature_2m"
    assert res.unit == "°C"
    assert res.dataset_scope == DatasetScope.PILOT_JAN_2025
    assert res.provenance.data_type == DataType.HISTORICAL
    assert res.descriptive.valid_count == 12
    assert res.descriptive.missing_count == 0
    assert res.descriptive.mean == pytest.approx(sum(vals) / len(vals), abs=1e-5)
    assert res.descriptive.median == pytest.approx(14.5, abs=1e-5)
    assert res.circular is None
    assert res.histogram.suppressed is False
    assert sum(res.histogram.counts) == 12

    # Verify Tukey 1.5*IQR fences independently
    q1, q3 = np.percentile(vals, [25.0, 75.0])
    iqr = float(q3 - q1)
    assert res.iqr_outliers.lower_fence == pytest.approx(q1 - 1.5 * iqr, abs=1e-5)
    assert res.iqr_outliers.upper_fence == pytest.approx(q3 + 1.5 * iqr, abs=1e-5)
    assert res.iqr_outliers.below_lower_count == 1
    assert res.iqr_outliers.above_upper_count == 1
    assert res.iqr_outliers.total_flagged_count == 2
    assert res.iqr_outliers.flagged_pct == pytest.approx(2 / 12 * 100.0, abs=0.01)
    assert "extremes" in res.iqr_outliers.note.lower()
    assert any(d.code == "IQR_OUTLIERS_DETECTED" for d in res.diagnostics)

    # Confirm valid JSON output without NaN/Infinity
    json.loads(res.model_dump_json())


def test_univariate_missing_values_zero_inflated_constant_and_insufficient():
    prov = _dummy_provenance(row_count=20)

    # Zero-inflated with NaNs
    z_series = pd.Series([0.0] * 16 + [1.2, 3.4, np.nan, np.nan])
    z_res = analyze_univariate_series(z_series, variable="precipitation", provenance=prov, unit="mm")
    assert z_res.descriptive.valid_count == 18
    assert z_res.descriptive.missing_count == 2
    assert z_res.descriptive.zero_fraction is not None and z_res.descriptive.zero_fraction > 0.8
    assert any(d.code == "ZERO_INFLATED" for d in z_res.diagnostics)

    # Constant distribution -> histogram and KDE suppressed
    c_series = pd.Series([42.0] * 15)
    c_res = analyze_univariate_series(c_series, variable="const_var", provenance=prov)
    assert c_res.descriptive.is_constant is True
    assert c_res.histogram.suppressed is True
    assert c_res.kde.suppressed is True
    assert any(d.code == "HISTOGRAM_SUPPRESSED" for d in c_res.diagnostics)
    assert any(d.code == "KDE_SUPPRESSED" for d in c_res.diagnostics)

    # Empty & tiny (<4) series for IQR outliers
    empty_res = analyze_univariate_series(pd.Series([], dtype=float), variable="empty_var", provenance=prov)
    assert empty_res.descriptive.valid_count == 0
    assert empty_res.iqr_outliers.lower_fence is None
    assert empty_res.iqr_outliers.upper_fence is None

    tiny_iqr = compute_iqr_outliers(pd.Series([1.0, 2.0, 3.0]), variable="tiny")
    assert tiny_iqr.lower_fence is None
    assert tiny_iqr.total_flagged_count == 0


def test_univariate_attaches_circular_stats_for_wind_direction():
    # Angles straddling 0°/360° boundary -> circular mean should be 0° (not 180°)
    angles = pd.Series([355.0, 358.0, 2.0, 5.0] * 5)
    prov = _dummy_provenance(row_count=len(angles))
    res = analyze_univariate_series(angles, variable="wind_direction_10m", provenance=prov, unit="°")

    assert res.circular is not None
    assert res.circular.mean_direction_defined is True
    assert res.circular.circular_mean_deg is not None
    assert min(res.circular.circular_mean_deg, 360.0 - res.circular.circular_mean_deg) < 1.0
    assert any(d.code == "CIRCULAR_VARIABLE" for d in res.diagnostics)


# ---------------------------------------------------------------------------
# Bivariate Analysis Tests
# ---------------------------------------------------------------------------


def test_bivariate_perfect_positive_negative_and_zero_correlation():
    prov = _dummy_provenance(row_count=20)
    x = np.arange(1.0, 21.0)

    # Perfect positive: y = 2x + 3
    df_pos = pd.DataFrame({"x": x, "y": 2.0 * x + 3.0})
    r_pos = analyze_bivariate_frame(df_pos, "x", "y", provenance=prov)
    assert r_pos.sample_size == 20
    assert r_pos.pearson_r == pytest.approx(1.0, abs=1e-6)
    assert r_pos.spearman_rho == pytest.approx(1.0, abs=1e-6)
    assert r_pos.pearson_ci_95_low == 1.0
    assert r_pos.pearson_ci_95_high == 1.0
    assert r_pos.ols_slope == pytest.approx(2.0, abs=1e-5)
    assert r_pos.ols_intercept == pytest.approx(3.0, abs=1e-5)
    assert "causation" in r_pos.interpretation.lower()

    # Perfect negative: y = -3x + 10
    df_neg = pd.DataFrame({"x": x, "y": -3.0 * x + 10.0})
    r_neg = analyze_bivariate_frame(df_neg, "x", "y", provenance=prov)
    assert r_neg.pearson_r == pytest.approx(-1.0, abs=1e-6)
    assert r_neg.spearman_rho == pytest.approx(-1.0, abs=1e-6)
    assert r_neg.pearson_ci_95_low == -1.0
    assert r_neg.pearson_ci_95_high == -1.0
    assert r_neg.ols_slope == pytest.approx(-3.0, abs=1e-5)

    # Symmetric zero correlation: x symmetric around 0, y = x^2 -> Cov(x, x^2) = 0
    xs = np.array([-4.0, -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0])
    df_zero = pd.DataFrame({"x": xs, "y": xs**2})
    r_zero = analyze_bivariate_frame(df_zero, "x", "y", provenance=prov)
    assert r_zero.pearson_r == pytest.approx(0.0, abs=1e-6)
    assert r_zero.spearman_rho == pytest.approx(0.0, abs=1e-6)
    assert r_zero.pearson_p_value == pytest.approx(1.0, abs=1e-5)


def test_bivariate_pearson_vs_spearman_and_fisher_z_ci_exactness():
    prov = _dummy_provenance(row_count=30)
    # Strongly non-linear monotonic curve: y = exp(0.5 * x) -> Spearman rho == 1.0, Pearson r < 0.8
    x = np.linspace(0.0, 20.0, 30)
    y = np.exp(0.5 * x)
    df = pd.DataFrame({"x": x, "y": y})

    res = analyze_bivariate_frame(df, "x", "y", provenance=prov, is_temporal_series=True)
    assert res.spearman_rho == pytest.approx(1.0, abs=1e-6)
    assert res.pearson_r is not None and res.pearson_r < 0.75
    assert any(d.code == "LINEAR_MONOTONIC_DIVERGENCE" for d in res.diagnostics)
    assert any(d.code == "TEMPORAL_AUTOCORRELATION_CAVEAT" for d in res.diagnostics)

    # Independently verify Fisher-z 95% CI formula
    z = math.atanh(res.pearson_r)
    se = 1.0 / math.sqrt(30 - 3)
    expected_lo = math.tanh(z - 1.959963984540054 * se)
    expected_hi = math.tanh(z + 1.959963984540054 * se)
    assert res.pearson_ci_95_low == pytest.approx(expected_lo, abs=1e-5)
    assert res.pearson_ci_95_high == pytest.approx(expected_hi, abs=1e-5)


def test_bivariate_constant_missing_insufficient_and_deterministic_downsampling():
    prov = _dummy_provenance(row_count=1200)

    # Constant variable
    df_const = pd.DataFrame({"a": [1.0, 2.0, 3.0, 4.0, 5.0], "b": [7.0, 7.0, 7.0, 7.0, 7.0]})
    res_const = analyze_bivariate_frame(df_const, "a", "b", provenance=prov)
    assert res_const.pearson_r is None
    assert res_const.spearman_rho is None
    assert any(d.code == "CONSTANT_VARIABLE" for d in res_const.diagnostics)

    # Insufficient pairs (< 3 valid)
    df_small = pd.DataFrame({"a": [1.0, 2.0, np.nan], "b": [3.0, 4.0, 5.0]})
    res_small = analyze_bivariate_frame(df_small, "a", "b", provenance=prov)
    assert res_small.sample_size == 2
    assert res_small.dropped_missing_pairs == 1
    assert res_small.pearson_r is None
    assert any(d.code == "INSUFFICIENT_PAIRS" for d in res_small.diagnostics)
    assert any(d.code == "PAIRWISE_MISSING_DROPPED" for d in res_small.diagnostics)

    # Deterministic scatterplot downsampling with full-sample correlation
    rng = np.random.default_rng(123)
    n = 1200
    x = rng.normal(0.0, 1.0, size=n)
    y = 0.6 * x + rng.normal(0.0, 0.8, size=n)
    df_big = pd.DataFrame({"x": x, "y": y})

    r1 = analyze_bivariate_frame(df_big, "x", "y", provenance=prov, max_scatter_points=200)
    r2 = analyze_bivariate_frame(df_big, "x", "y", provenance=prov, max_scatter_points=200)
    assert r1.sample_size == 1200
    assert r1.scatter.total_valid_pairs == 1200
    assert r1.scatter.displayed_pairs == 200
    assert r1.scatter.downsampled is True
    assert r1.scatter.points == r2.scatter.points
    assert any(d.code == "SCATTER_DOWNSAMPLED" for d in r1.diagnostics)

    # Missing column raises InvalidColumnError
    with pytest.raises(InvalidColumnError):
        analyze_bivariate_frame(df_const, "a", "does_not_exist", provenance=prov)


# ---------------------------------------------------------------------------
# Multivariate Analysis Tests: Correlation Matrix, VIF, PCA
# ---------------------------------------------------------------------------


def test_correlation_matrix_pairwise_counts_and_exclusions():
    prov = _dummy_provenance(row_count=10)
    df = pd.DataFrame(
        {
            "a": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, np.nan, 10.0],
            "b": [2.0, 4.0, 6.0, 8.0, 10.0, 12.0, 14.0, np.nan, 18.0, 20.0],
            "c": [10.0, 9.0, 8.0, 7.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.0],
            "const_col": [5.0] * 10,
            "wind_direction_10m": [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0],
        }
    )

    pearson = compute_correlation_matrix_from_frame(df, provenance=prov, method="pearson")
    assert pearson.variables == ["a", "b", "c"]
    assert pearson.excluded_variables["const_col"] == "zero_variance_constant"
    assert pearson.excluded_variables["wind_direction_10m"] == "circular_angular_variable"

    # Diagonal is 1.0, a vs b == 1.0 with 8 overlapping valid pairs, a vs c == -1.0 with 9 valid pairs
    assert pearson.matrix[0][0] == 1.0
    assert pearson.matrix[0][1] == pytest.approx(1.0, abs=1e-6)
    assert pearson.matrix[0][2] == pytest.approx(-1.0, abs=1e-6)
    assert pearson.sample_counts[0][0] == 9
    assert pearson.sample_counts[1][1] == 9
    assert pearson.sample_counts[0][1] == 8
    assert pearson.sample_counts[0][2] == 9

    spearman = compute_correlation_matrix_from_frame(df, provenance=prov, method="spearman")
    assert spearman.method == "spearman"
    assert spearman.matrix[0][1] == pytest.approx(1.0, abs=1e-6)
    assert spearman.matrix[0][2] == pytest.approx(-1.0, abs=1e-6)

    with pytest.raises(ValueError, match="method must be"):
        compute_correlation_matrix_from_frame(df, provenance=prov, method="kendall")


def test_vif_analytical_accuracy_multicollinearity_perfect_collinearity_and_guards():
    prov = _dummy_provenance(row_count=200)
    rng = np.random.default_rng(42)

    # Construct two predictors with known R^2: x2 = x1 + e where Var(x1)≈1, Var(e)≈0.04 => R^2 ≈ 1/(1+0.04) = 0.9615, VIF ≈ 26
    n = 400
    x1 = rng.normal(0.0, 1.0, size=n)
    x2 = x1 + rng.normal(0.0, 0.2, size=n)
    x3 = rng.normal(0.0, 1.0, size=n)  # orthogonal/independent -> VIF ≈ 1.0
    df = pd.DataFrame({"x1": x1, "x2": x2, "x3": x3, "const": np.ones(n)})

    # Compute exact analytical VIF for x1 regressed on [1, x2, x3]
    design = np.column_stack([np.ones(n), x2, x3])
    coef, *_ = np.linalg.lstsq(design, x1, rcond=None)
    ss_res = float(np.sum((x1 - design @ coef) ** 2))
    ss_tot = float(np.sum((x1 - np.mean(x1)) ** 2))
    expected_vif_x1 = 1.0 / (1.0 - (1.0 - ss_res / ss_tot))

    res = compute_vif_from_frame(df, provenance=prov)
    assert res.sample_size_used == n
    assert res.rows_dropped_missing == 0
    assert res.excluded_variables["const"] == "zero_variance_constant"
    by_name = {item.variable: item for item in res.items}
    assert by_name["x1"].vif == pytest.approx(expected_vif_x1, rel=1e-4)
    assert by_name["x1"].severity == "HIGH"
    assert by_name["x2"].severity == "HIGH"
    assert by_name["x3"].vif is not None and by_name["x3"].vif < 1.2
    assert by_name["x3"].severity == "LOW"
    assert any(d.code == "HIGH_MULTICOLLINEARITY" for d in res.diagnostics)

    # Perfect collinearity: z3 = 2*z1 + 3*z2 -> must NOT produce inf/crash, returns PERFECT_COLLINEARITY with vif=None
    df_perf = pd.DataFrame({"z1": x1, "z2": x3, "z3": 2.0 * x1 + 3.0 * x3})
    res_perf = compute_vif_from_frame(df_perf, provenance=prov)
    for item in res_perf.items:
        assert item.severity == "PERFECT_COLLINEARITY"
        assert item.vif is None
    json.loads(res_perf.model_dump_json())

    # Unsuitable matrix (too few rows: n=3 for 2 predictors requires n >= 4)
    df_tiny = pd.DataFrame({"a": [1.0, 2.0, 3.0], "b": [2.0, 5.0, 4.0]})
    res_tiny = compute_vif_from_frame(df_tiny, provenance=prov)
    assert res_tiny.items == []
    assert any(d.code == "UNSUITABLE_MATRIX_FOR_VIF" for d in res_tiny.diagnostics)


def test_pca_standardization_complete_case_determinism_and_guards():
    prov = _dummy_provenance(row_count=120)
    rng = np.random.default_rng(7)
    n = 120
    f1 = rng.normal(0.0, 1.0, size=n)
    f2 = 0.85 * f1 + rng.normal(0.0, 0.3, size=n)
    f3 = rng.normal(0.0, 1.0, size=n)

    df_base = pd.DataFrame({"f1": f1, "f2": f2, "f3": f3, "const_col": np.full(n, 9.0)})
    # Scale f3 by 10,000x to verify StandardScaler makes PCA scale-invariant
    df_scaled_units = pd.DataFrame({"f1": f1, "f2": f2, "f3": f3 * 10000.0, "const_col": np.full(n, 9.0)})

    pca_1 = compute_pca_from_frame(df_base, provenance=prov, max_scores=50)
    pca_2 = compute_pca_from_frame(df_scaled_units, provenance=prov, max_scores=50)

    assert pca_1.standardized is True
    assert pca_1.sample_size_used == n
    assert pca_1.rows_dropped_missing == 0
    assert pca_1.included_variables == ["f1", "f2", "f3"]
    assert pca_1.excluded_variables["const_col"] == "zero_variance_constant"
    assert pca_1.n_components == 3
    assert sum(pca_1.explained_variance_ratio) == pytest.approx(1.0, abs=1e-5)
    assert pca_1.cumulative_explained_variance[-1] == pytest.approx(1.0, abs=1e-5)
    assert all(len(v) == 3 for v in pca_1.loadings.values())

    # Scale invariance + determinism check
    assert pca_1.explained_variance_ratio == pytest.approx(pca_2.explained_variance_ratio, abs=1e-5)
    for pc_key in pca_1.loadings:
        assert pca_1.loadings[pc_key] == pytest.approx(pca_2.loadings[pc_key], abs=1e-5)

    # Score downsampling disclosure
    assert pca_1.scores_total == 120
    assert pca_1.scores_displayed == 50
    assert pca_1.scores_downsampled is True
    assert any(d.code == "PCA_SCORES_DOWNSAMPLED" for d in pca_1.diagnostics)

    # Missing values dropped without silent imputation
    df_missing = df_base.copy()
    df_missing.loc[[0, 5, 10], "f1"] = np.nan
    df_missing.loc[[10, 20], "f2"] = np.nan  # 4 unique rows dropped: 0, 5, 10, 20
    pca_miss = compute_pca_from_frame(df_missing, provenance=prov)
    assert pca_miss.sample_size_used == n - 4
    assert pca_miss.rows_dropped_missing == 4
    assert any(d.code == "COMPLETE_CASE_DROPPED_ROWS" for d in pca_miss.diagnostics)

    # Insufficient observations guard
    df_few = df_base.iloc[:5].copy()
    pca_few = compute_pca_from_frame(df_few, provenance=prov)
    assert pca_few.n_components == 0
    assert any(d.code == "INSUFFICIENT_SAMPLES_FOR_PCA" for d in pca_few.diagnostics)
