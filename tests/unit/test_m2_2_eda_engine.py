"""Deterministic unit tests for M2.2 EDA engine using synthetic arrays with known analytical answers."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from urbanpulse.common.provenance import DataType
from urbanpulse.eda import (
    DatasetScope,
    InvalidColumnError,
    NonNumericColumnError,
    UnsupportedScopeError,
    compute_circular_stats,
    compute_descriptive_stats,
    compute_histogram,
    compute_kde,
    compute_missingness,
    get_scope_spec,
    safe_float,
    validate_scope,
)
from urbanpulse.eda.validation import (
    EmptyDatasetError,
    InsufficientSampleError,
    check_min_sample_size,
    validate_columns_present,
    validate_non_empty,
)


def test_descriptive_stats_matches_exact_analytical_values():
    # Symmetric array [2, 4, 4, 4, 5, 5, 7, 9]: mean=5.0, sample var=32/7, sample std=sqrt(32/7)
    s = pd.Series([2.0, 4.0, 4.0, 4.0, 5.0, 5.0, 7.0, 9.0])
    res = compute_descriptive_stats(s, variable="test_metric", unit="°C")

    assert res.total_count == 8
    assert res.valid_count == 8
    assert res.missing_count == 0
    assert res.missing_pct == 0.0
    assert res.mean == pytest.approx(5.0, abs=1e-6)
    assert res.median == pytest.approx(4.5, abs=1e-6)
    assert res.variance == pytest.approx(32.0 / 7.0, abs=1e-5)
    assert res.std == pytest.approx(math.sqrt(32.0 / 7.0), abs=1e-5)
    assert res.min == 2.0
    assert res.max == 9.0
    assert res.q1 == pytest.approx(4.0, abs=1e-6)
    assert res.q3 == pytest.approx(5.5, abs=1e-6)
    assert res.iqr == pytest.approx(1.5, abs=1e-6)
    assert set(res.percentiles.keys()) == {"p01", "p05", "p25", "p50", "p75", "p95", "p99"}
    assert res.skewness is not None
    assert res.excess_kurtosis is not None
    assert res.is_constant is False


def test_descriptive_stats_symmetric_skewness_and_zero_variance_suppression():
    sym = pd.Series([-2.0, -1.0, 0.0, 1.0, 2.0])
    res_sym = compute_descriptive_stats(sym, variable="sym")
    assert res_sym.skewness == pytest.approx(0.0, abs=1e-6)
    assert res_sym.excess_kurtosis == pytest.approx(-1.2, abs=1e-4)

    const = pd.Series([5.0, 5.0, 5.0, 5.0, 5.0])
    res_const = compute_descriptive_stats(const, variable="const")
    assert res_const.is_constant is True
    assert res_const.skewness is None
    assert res_const.excess_kurtosis is None
    assert any(d.code == "ZERO_VARIANCE" for d in res_const.diagnostics)


def test_descriptive_stats_handles_missing_non_finite_zero_inflated_and_empty():
    s = pd.Series([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 2.5, np.nan, np.inf, -np.inf])
    res = compute_descriptive_stats(s, variable="precip", unit="mm")
    assert res.total_count == 13
    assert res.valid_count == 10
    assert res.missing_count == 3
    assert res.missing_pct == pytest.approx(23.08, abs=0.01)
    assert any(d.code == "HIGH_MISSINGNESS" for d in res.diagnostics)
    assert any(d.code == "ZERO_INFLATED" for d in res.diagnostics)

    empty = compute_descriptive_stats(pd.Series([], dtype="float64"), variable="empty")
    assert empty.total_count == 0
    assert empty.mean is None
    assert any(d.code == "EMPTY_SERIES" for d in empty.diagnostics)

    all_null = compute_descriptive_stats(pd.Series([None, None, None], dtype="float64"), variable="roads")
    assert all_null.valid_count == 0
    assert all_null.mean is None
    assert any(d.code == "ALL_MISSING" for d in all_null.diagnostics)


def test_circular_stats_wraparound_and_undefined_mean():
    # 359° and 1° MUST average to 0° (NOT 180° arithmetic mean!)
    wrap = pd.Series([359.0, 1.0, 359.0, 1.0])
    res = compute_circular_stats(wrap, variable="wind_direction_10m")
    assert res.mean_direction_defined is True
    assert res.circular_mean_deg == pytest.approx(0.0, abs=1e-3)
    assert res.resultant_length is not None and res.resultant_length > 0.999

    # Perfectly opposing angles (0° & 180°) -> resultant length R ≈ 0 -> undefined mean
    opposing = pd.Series([0.0, 180.0, 90.0, 270.0])
    res_undef = compute_circular_stats(opposing, variable="wind_direction_10m")
    assert res_undef.mean_direction_defined is False
    assert res_undef.circular_mean_deg is None
    assert any(d.code == "UNDEFINED_CIRCULAR_MEAN" for d in res_undef.diagnostics)


def test_histogram_fd_fixed_fallback_and_suppression():
    rng = np.random.default_rng(42)
    normal = pd.Series(rng.normal(20.0, 3.0, size=200))
    hist = compute_histogram(normal, variable="temp", method="fd")
    assert hist.suppressed is False
    assert hist.method == "fd"
    assert sum(hist.counts) == 200
    assert len(hist.bin_edges) == hist.bin_count + 1

    # Zero IQR (e.g. 90% zeros + 10% ones) triggers fixed_fallback
    skewed = pd.Series([0.0] * 90 + [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0])
    hist_fb = compute_histogram(skewed, variable="precip", method="fd", fallback_bins=10)
    assert hist_fb.suppressed is False
    assert hist_fb.method == "fixed_fallback"

    const = pd.Series([1.0] * 20)
    hist_const = compute_histogram(const, variable="const")
    assert hist_const.suppressed is True


def test_kde_normal_vs_degenerate_suppression():
    rng = np.random.default_rng(7)
    normal = pd.Series(rng.normal(15.0, 2.0, size=100))
    kde = compute_kde(normal, variable="temp", grid_points=50)
    assert kde.suppressed is False
    assert len(kde.x) == 50
    assert len(kde.density) == 50

    # >95% identical values -> suppressed cleanly
    degen = pd.Series([0.0] * 98 + [0.1, 0.2])
    kde_deg = compute_kde(degen, variable="precip")
    assert kde_deg.suppressed is True

    # Insufficient samples (< 5) -> suppressed
    tiny = pd.Series([1.0, 2.0, 3.0])
    assert compute_kde(tiny, variable="tiny").suppressed is True


def test_missingness_report_preserves_nulls_and_flags_all_null_columns():
    df = pd.DataFrame(
        {
            "a": [1.0, 2.0, np.nan, 4.0],
            "road_length_km": [None, None, None, None],
        }
    )
    rep = compute_missingness(df)
    assert rep.total_rows == 4
    assert rep.total_cells == 8
    assert rep.missing_cells == 5
    assert rep.overall_missing_pct == 62.5
    assert rep.overall_completeness_pct == 37.5
    assert any(d.code == "COMPLETELY_NULL_COLUMNS" for d in rep.diagnostics)


def test_validation_exceptions_and_provenance_separation():
    with pytest.raises(UnsupportedScopeError):
        validate_scope("invalid_table; DROP TABLE users")

    with pytest.raises(EmptyDatasetError):
        validate_non_empty(pd.DataFrame())

    with pytest.raises(InsufficientSampleError):
        check_min_sample_size(2, 5, "test")

    with pytest.raises(InvalidColumnError):
        validate_columns_present(pd.DataFrame({"a": [1]}), ["missing_col"])

    with pytest.raises(NonNumericColumnError):
        compute_descriptive_stats(pd.Series(["cat", "dog"]), variable="label")

    assert safe_float(float("nan")) is None
    assert safe_float(float("inf")) is None
    assert safe_float(3.14159265, digits=4) == 3.1416

    # Scope provenance distinctions
    assert get_scope_spec(DatasetScope.PILOT_JAN_2025).data_type == DataType.HISTORICAL
    assert get_scope_spec(DatasetScope.FULL_YEAR_2024).data_type == DataType.HISTORICAL
    assert get_scope_spec(DatasetScope.CAMS_JAN_2025).data_type == DataType.MODEL_PREDICTED
    assert get_scope_spec(DatasetScope.WARDS).data_type == DataType.REAL_OBSERVED
    assert get_scope_spec(DatasetScope.H3_RES7).availability_status == "PARTIALLY_AVAILABLE"
