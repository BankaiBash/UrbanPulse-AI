"""Deterministic unit tests for M2.4 temporal exploratory intelligence (synthetic data only)."""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from urbanpulse.common.provenance import DataType
from urbanpulse.eda import (
    DatasetProvenance,
    DatasetScope,
    UnsupportedScopeError,
    audit_temporal_quality_from_frame,
    classify_kolkata_season,
    compute_acf_from_frame,
    compute_daily_aggregation_from_frame,
    compute_diurnal_profile_from_frame,
    compute_monthly_aggregation_from_frame,
    compute_seasonal_comparison_from_frame,
    compute_weekday_weekend_from_frame,
)
from urbanpulse.eda.temporal import compute_diurnal_profile


def _prov(
    scope: DatasetScope = DatasetScope.FULL_YEAR_2024,
    data_type: DataType = DataType.HISTORICAL,
    row_count: int = 100,
) -> DatasetProvenance:
    return DatasetProvenance(
        dataset_id="synthetic_temporal_fixture",
        dataset_scope=scope,
        warehouse_view="synthetic_temporal_view",
        data_type=data_type,
        availability_status="AVAILABLE",
        source="Synthetic Deterministic Temporal Test",
        row_count=row_count,
    )


def test_diurnal_profile_peak_trough_and_incomplete_days():
    # 3 days (72h) where value = 20 + 5 * sin(2*pi*(hour - 8)/24) => peak at hour 14 (25.0), trough at hour 2 (15.0)
    idx = pd.date_range("2025-01-01 00:00", periods=72, freq="1h", tz="Asia/Kolkata")
    vals = 20.0 + 5.0 * np.sin(2.0 * np.pi * (idx.hour.to_numpy() - 8.0) / 24.0)
    df = pd.DataFrame({"ts": idx, "temp": vals})
    # Drop 2 hours on day 2 to test incomplete-day handling without interpolation
    df = df.drop(index=[26, 27]).reset_index(drop=True)

    res = compute_diurnal_profile_from_frame(
        df, "ts", "temp", provenance=_prov(DatasetScope.PILOT_JAN_2025, row_count=len(df)), unit="°C"
    )
    assert res.sample_count == 70
    assert res.incomplete_days_count == 1
    assert res.peak_hour == 14
    assert res.peak_mean == pytest.approx(25.0, abs=1e-5)
    assert res.trough_hour == 2
    assert res.trough_mean == pytest.approx(15.0, abs=1e-5)
    assert res.diurnal_amplitude == pytest.approx(10.0, abs=1e-5)
    assert len(res.bins) == 24
    # Hours 2 and 3 missed 1 observation out of 3 days
    assert res.bins[2].valid_count == 2
    assert res.bins[2].missing_count == 1
    assert any(d.code == "INCOMPLETE_DAYS_IN_DIURNAL" for d in res.diagnostics)
    json.loads(res.model_dump_json())


def test_daily_aggregation_preserves_missing_hours_and_full_missing_day():
    # Day 1 complete (24h, value=10), Day 2 completely absent, Day 3 partial (12h, value=20)
    d1 = pd.date_range("2025-01-01 00:00", periods=24, freq="1h", tz="Asia/Kolkata")
    d3 = pd.date_range("2025-01-03 00:00", periods=12, freq="1h", tz="Asia/Kolkata")
    df = pd.DataFrame(
        {
            "ts": list(d1) + list(d3),
            "val": [10.0] * 24 + [20.0] * 12,
        }
    )

    res = compute_daily_aggregation_from_frame(
        df, "ts", "val", provenance=_prov(DatasetScope.PILOT_JAN_2025, row_count=len(df)), unit="mm"
    )
    assert res.total_days == 3
    assert res.complete_days == 1
    assert res.incomplete_days == 2
    assert res.rows[0].date == "2025-01-01"
    assert res.rows[0].is_complete is True
    assert res.rows[0].mean == 10.0
    assert res.rows[0].sum_value == 240.0

    # Day 2 MUST appear honestly as 0 valid observations / NULL stats (never interpolated!)
    assert res.rows[1].date == "2025-01-02"
    assert res.rows[1].valid_count == 0
    assert res.rows[1].missing_hours == 24
    assert res.rows[1].is_complete is False
    assert res.rows[1].mean is None

    assert res.rows[2].date == "2025-01-03"
    assert res.rows[2].valid_count == 12
    assert res.rows[2].missing_hours == 12
    assert res.rows[2].is_complete is False
    assert res.rows[2].mean == 20.0
    assert any(d.code == "INCOMPLETE_DAYS_DETECTED" for d in res.diagnostics)


def test_monthly_aggregation_leap_year_2024_vs_non_leap_2025_and_incomplete_month():
    # Leap year February 2024 (29 days = 696h) + March 2024 (31 days = 744h)
    idx_2024 = pd.date_range("2024-02-01 00:00", "2024-03-31 23:00", freq="1h", tz="Asia/Kolkata")
    vals_2024 = np.where(idx_2024.month == 2, 22.0, 28.0)
    df_2024 = pd.DataFrame({"ts": idx_2024, "temp": vals_2024})

    m_2024 = compute_monthly_aggregation_from_frame(
        df_2024, "ts", "temp", provenance=_prov(DatasetScope.FULL_YEAR_2024, row_count=len(df_2024)), unit="°C"
    )
    assert m_2024.total_months == 2
    assert m_2024.complete_months == 2
    assert m_2024.incomplete_months == 0
    feb_row, mar_row = m_2024.rows
    assert feb_row.year_month == "2024-02"
    assert feb_row.days_in_month == 29
    assert feb_row.is_leap_february is True
    assert feb_row.expected_hours == 696
    assert feb_row.valid_count == 696
    assert feb_row.is_complete is True
    assert mar_row.expected_hours == 744
    assert mar_row.mom_mean_change == pytest.approx(6.0, abs=1e-6)

    # Non-leap February 2025 (28 days = 672h), truncated by 1 day (648h -> incomplete!)
    idx_2025 = pd.date_range("2025-02-01 00:00", periods=648, freq="1h", tz="Asia/Kolkata")
    df_2025 = pd.DataFrame({"ts": idx_2025, "temp": np.full(len(idx_2025), 21.0)})
    m_2025 = compute_monthly_aggregation_from_frame(
        df_2025, "ts", "temp", provenance=_prov(DatasetScope.FULL_YEAR_2024, row_count=len(df_2025))
    )
    feb25 = m_2025.rows[0]
    assert feb25.days_in_month == 28
    assert feb25.is_leap_february is False
    assert feb25.expected_hours == 672
    assert feb25.missing_hours == 24
    assert feb25.is_complete is False
    assert any(d.code == "INCOMPLETE_MONTHS_DETECTED" for d in m_2025.diagnostics)


def test_kolkata_seasonal_classification_full_year_and_jan_2025_suppression():
    # Verify IMD Kolkata month mapping
    for m in (12, 1, 2):
        assert classify_kolkata_season(m) == "Winter"
    for m in (3, 4, 5):
        assert classify_kolkata_season(m) == "Pre-monsoon"
    for m in (6, 7, 8, 9):
        assert classify_kolkata_season(m) == "Monsoon"
    for m in (10, 11):
        assert classify_kolkata_season(m) == "Post-monsoon"
    with pytest.raises(ValueError, match="Month must be between 1 and 12"):
        classify_kolkata_season(13)

    # Full leap year 2024 synthetic seasonal signal
    idx_full = pd.date_range("2024-01-01 00:00", "2024-12-31 23:00", freq="1h", tz="Asia/Kolkata")
    season_targets = {"Winter": 19.0, "Pre-monsoon": 32.0, "Monsoon": 29.0, "Post-monsoon": 25.0}
    rng = np.random.default_rng(42)
    vals = np.array([season_targets[classify_kolkata_season(int(m))] for m in idx_full.month]) + rng.normal(
        0.0, 0.5, size=len(idx_full)
    )
    df_full = pd.DataFrame({"ts": idx_full, "temp": vals})

    s_full = compute_seasonal_comparison_from_frame(
        df_full, "ts", "temp", provenance=_prov(DatasetScope.FULL_YEAR_2024, row_count=len(df_full)), unit="°C"
    )
    assert s_full.supported is True
    assert len(s_full.seasons) == 4
    by_s = {row.season: row for row in s_full.seasons}
    assert by_s["Winter"].expected_hours == 2184  # Jan 31 + Feb 29 + Dec 31 = 91d
    assert by_s["Pre-monsoon"].expected_hours == 2208
    assert by_s["Monsoon"].expected_hours == 2928
    assert by_s["Post-monsoon"].expected_hours == 1464
    assert sum(r.valid_count for r in s_full.seasons) == 8784
    assert s_full.highest_mean_season == "Pre-monsoon"
    assert s_full.lowest_mean_season == "Winter"
    assert s_full.kruskal_wallis_h is not None and s_full.kruskal_wallis_h > 1000.0
    assert s_full.kruskal_wallis_p == pytest.approx(0.0, abs=1e-6)

    # January 2025 pilot MUST suppress seasonal comparisons
    idx_jan = pd.date_range("2025-01-01 00:00", periods=720, freq="1h", tz="Asia/Kolkata")
    df_jan = pd.DataFrame({"ts": idx_jan, "temp": np.linspace(15.0, 25.0, 720)})
    s_pilot = compute_seasonal_comparison_from_frame(
        df_jan, "ts", "temp", provenance=_prov(DatasetScope.PILOT_JAN_2025, row_count=720)
    )
    assert s_pilot.supported is False
    assert s_pilot.seasons == []
    assert s_pilot.suppression_reason is not None
    assert any(d.code == "SEASONAL_ANALYSIS_SUPPRESSED" for d in s_pilot.diagnostics)

    # CAMS January 2025 must also suppress seasonal comparisons while preserving MODEL_PREDICTED provenance
    s_cams = compute_seasonal_comparison_from_frame(
        df_jan,
        "ts",
        "temp",
        provenance=_prov(DatasetScope.CAMS_JAN_2025, DataType.MODEL_PREDICTED, row_count=720),
    )
    assert s_cams.supported is False
    assert s_cams.provenance.data_type == DataType.MODEL_PREDICTED


def test_acf_synthetic_diurnal_sine_and_gap_awareness():
    # Pure 24h cosine over 240 hours (10 days): lag 24 == +1.0, lag 12 == -1.0, lag 1 == cos(2*pi/24)
    idx = pd.date_range("2025-01-01 00:00", periods=240, freq="1h", tz="Asia/Kolkata")
    t = np.arange(240, dtype=np.float64)
    y = np.cos(2.0 * np.pi * t / 24.0)
    df = pd.DataFrame({"ts": idx, "y": y})

    acf_full = compute_acf_from_frame(df, "ts", "y", provenance=_prov(row_count=240), max_lag=48)
    assert len(acf_full.lags) == 48
    expected_lag1 = float(pd.Series(y).autocorr(lag=1))
    assert acf_full.lag_1_acf == pytest.approx(expected_lag1, abs=1e-5)
    assert acf_full.lag_1_acf == pytest.approx(math.cos(2.0 * math.pi / 24.0), abs=1e-3)
    assert acf_full.lag_24_acf == pytest.approx(1.0, abs=1e-4)
    assert acf_full.lags[11].lag == 12
    assert acf_full.lags[11].acf == pytest.approx(-1.0, abs=1e-4)
    assert acf_full.lags[0].pair_count == 239
    assert "causation" in acf_full.interpretation.lower()

    # Gap-awareness test: remove hours 100..109 (10-hour gap).
    # Observations 99 and 110 are 11 hours apart, NOT consecutive!
    df_gap = df.drop(index=list(range(100, 110))).reset_index(drop=True)
    acf_gap = compute_acf_from_frame(df_gap, "ts", "y", provenance=_prov(row_count=len(df_gap)), max_lag=24)

    # Expected exact lag-1 pairs: (0..98 -> 99 pairs) + (110..238 -> 129 pairs) = 228 (NOT 229!)
    assert acf_gap.lags[0].pair_count == 228
    # Verify exact match with hourly-reindexed pandas Series.autocorr
    reindexed = pd.Series(df_gap["y"].to_numpy(), index=df_gap["ts"]).reindex(idx)
    assert acf_gap.lag_1_acf == pytest.approx(float(reindexed.autocorr(lag=1)), abs=1e-5)
    assert acf_gap.lag_24_acf == pytest.approx(float(reindexed.autocorr(lag=24)), abs=1e-5)
    assert any(d.code == "MISSING_HOURLY_INTERVALS" for d in acf_gap.diagnostics)


def test_temporal_quality_detects_duplicates_out_of_order_and_invalid_timestamps():
    idx = pd.date_range("2025-01-01 00:00", periods=10, freq="1h", tz="Asia/Kolkata")
    # Build out-of-order frame with 1 duplicate timestamp, 1 missing hour (04:00), and 1 invalid timestamp
    ts_list: list[object] = [
        idx[1],
        idx[0],  # out of order
        idx[2],
        idx[2],  # duplicate
        idx[3],
        # idx[4] omitted -> missing hourly interval
        idx[5],
        "not-a-timestamp",  # invalid
        idx[6],
    ]
    vals = [1.0, 0.0, 2.0, 99.0, 3.0, 5.0, 7.0, np.nan]
    df = pd.DataFrame({"ts": ts_list, "v": vals})

    q = audit_temporal_quality_from_frame(df, "ts", "v", provenance=_prov(row_count=len(df)))
    assert q.total_rows == 8
    assert q.invalid_timestamp_count == 1
    assert q.duplicate_timestamp_count == 1
    assert q.is_monotonic_increasing is False
    assert q.expected_hourly_slots == 7  # 00:00..06:00
    assert q.observed_unique_timestamps == 6
    assert q.missing_hourly_intervals == 1
    assert q.missing_value_count == 1  # idx[6] is NaN
    codes = {d.code for d in q.diagnostics}
    assert "INVALID_TIMESTAMPS_DROPPED" in codes
    assert "OUT_OF_ORDER_TIMESTAMPS" in codes
    assert "DUPLICATE_TIMESTAMPS_DETECTED" in codes
    assert "MISSING_HOURLY_INTERVALS" in codes


def test_weekday_weekend_welch_mann_whitney_and_effect_sizes():
    # 2 full weeks starting Monday 2024-01-01: 10 weekdays (240h), 4 weekend days (96h)
    idx = pd.date_range("2024-01-01 00:00", periods=14 * 24, freq="1h", tz="Asia/Kolkata")
    rng = np.random.default_rng(99)
    is_we = idx.day_of_week >= 5
    vals = np.where(is_we, 25.0, 20.0) + rng.normal(0.0, 2.0, size=len(idx))
    df = pd.DataFrame({"ts": idx, "v": vals})

    res = compute_weekday_weekend_from_frame(df, "ts", "v", provenance=_prov(row_count=len(df)), unit="°C")
    assert res.weekday.valid_count == 240
    assert res.weekend.valid_count == 96

    wd_arr = vals[~is_we]
    we_arr = vals[is_we]
    exp_t = stats.ttest_ind(we_arr, wd_arr, equal_var=False)
    exp_mw = stats.mannwhitneyu(we_arr, wd_arr, alternative="two-sided")
    exp_d = (float(np.mean(we_arr)) - float(np.mean(wd_arr))) / math.sqrt(
        0.5 * (float(np.var(we_arr, ddof=1)) + float(np.var(wd_arr, ddof=1)))
    )
    exp_rb = (2.0 * float(exp_mw.statistic)) / (len(we_arr) * len(wd_arr)) - 1.0

    assert res.welch_t_stat == pytest.approx(float(exp_t.statistic), abs=1e-4)
    assert res.welch_p_value == pytest.approx(float(exp_t.pvalue), abs=1e-6)
    assert res.mann_whitney_u == pytest.approx(float(exp_mw.statistic), abs=1e-3)
    assert res.mann_whitney_p_value == pytest.approx(float(exp_mw.pvalue), abs=1e-6)
    assert res.cohens_d == pytest.approx(exp_d, abs=1e-5)
    assert res.rank_biserial_r == pytest.approx(exp_rb, abs=1e-5)
    assert res.mean_difference is not None and res.diff_ci_95_low is not None and res.diff_ci_95_high is not None
    assert res.diff_ci_95_low < res.mean_difference < res.diff_ci_95_high
    assert any(d.code == "STATISTICAL_VS_PRACTICAL_SIGNIFICANCE" for d in res.diagnostics)
    assert any(d.code == "TEMPORAL_AUTOCORRELATION_CAVEAT" for d in res.diagnostics)


def test_empty_constant_and_static_scope_guards():
    # Empty DataFrame
    df_empty = pd.DataFrame({"ts": pd.Series([], dtype="object"), "v": pd.Series([], dtype=float)})
    prov = _prov(row_count=0)
    assert compute_diurnal_profile_from_frame(df_empty, "ts", "v", provenance=prov).bins == []
    assert compute_daily_aggregation_from_frame(df_empty, "ts", "v", provenance=prov).rows == []
    assert compute_monthly_aggregation_from_frame(df_empty, "ts", "v", provenance=prov).rows == []
    assert compute_acf_from_frame(df_empty, "ts", "v", provenance=prov).lags == []
    assert compute_weekday_weekend_from_frame(df_empty, "ts", "v", provenance=prov).welch_t_stat is None

    # Constant series
    idx = pd.date_range("2024-01-01 00:00", periods=200, freq="1h", tz="Asia/Kolkata")
    df_const = pd.DataFrame({"ts": idx, "v": np.full(200, 5.0)})
    acf_c = compute_acf_from_frame(df_const, "ts", "v", provenance=_prov(row_count=200), max_lag=12)
    assert all(p.acf is None for p in acf_c.lags)
    assert any(d.code == "CONSTANT_SERIES_FOR_ACF" for d in acf_c.diagnostics)
    ww_c = compute_weekday_weekend_from_frame(df_const, "ts", "v", provenance=_prov(row_count=200))
    assert ww_c.welch_t_stat is None
    assert ww_c.mann_whitney_u is None

    # Static spatial scope must raise UnsupportedScopeError
    with pytest.raises(UnsupportedScopeError):
        compute_diurnal_profile(DatasetScope.WARDS, "area_km2")
