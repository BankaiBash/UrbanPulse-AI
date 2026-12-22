"""Integration tests verifying M2.4 temporal analyses against the real Kolkata DuckDB warehouse."""

from __future__ import annotations

import json

import duckdb
import pandas as pd
import pytest
from scipy import stats

from urbanpulse.common.config import get_paths
from urbanpulse.common.provenance import DataType
from urbanpulse.eda import (
    DatasetScope,
    audit_temporal_quality,
    compute_acf,
    compute_daily_aggregation,
    compute_diurnal_profile,
    compute_monthly_aggregation,
    compute_seasonal_comparison,
    compute_weekday_weekend,
)


def test_warehouse_temporal_quality_and_incomplete_month_detection():
    # Pilot Jan 2025: 720 continuous hours (Jan 1..30), 0 internal gaps, but incomplete calendar month (720/744)
    q_pilot = audit_temporal_quality(DatasetScope.PILOT_JAN_2025, "temperature_2m")
    assert q_pilot.provenance.data_type == DataType.HISTORICAL
    assert q_pilot.valid_value_count == 720
    assert q_pilot.duplicate_timestamp_count == 0
    assert q_pilot.missing_hourly_intervals == 0
    assert q_pilot.hourly_coverage_pct == 100.0

    m_pilot = compute_monthly_aggregation(DatasetScope.PILOT_JAN_2025, "temperature_2m")
    assert m_pilot.total_months == 1
    assert m_pilot.incomplete_months == 1
    assert m_pilot.rows[0].expected_hours == 744
    assert m_pilot.rows[0].valid_count == 720
    assert m_pilot.rows[0].missing_hours == 24
    assert m_pilot.rows[0].is_complete is False

    # Full year 2024: leap year 8,784 continuous hours, 12 complete months including 29-day Feb 2024
    q_2024 = audit_temporal_quality(DatasetScope.FULL_YEAR_2024, "temperature_2m")
    assert q_2024.valid_value_count == 8784
    assert q_2024.missing_hourly_intervals == 0
    m_2024 = compute_monthly_aggregation(DatasetScope.FULL_YEAR_2024, "temperature_2m")
    assert m_2024.total_months == 12
    assert m_2024.complete_months == 12
    assert m_2024.rows[1].year_month == "2024-02"
    assert m_2024.rows[1].is_leap_february is True
    assert m_2024.rows[1].expected_hours == 696
    assert m_2024.rows[1].valid_count == 696

    # CAMS Jan 2025: 744 continuous hours, complete January, MODEL_PREDICTED provenance preserved
    q_cams = audit_temporal_quality(DatasetScope.CAMS_JAN_2025, "pm2_5")
    assert q_cams.provenance.data_type == DataType.MODEL_PREDICTED
    assert q_cams.valid_value_count == 744
    assert q_cams.missing_hourly_intervals == 0
    m_cams = compute_monthly_aggregation(DatasetScope.CAMS_JAN_2025, "pm2_5")
    assert m_cams.complete_months == 1
    assert m_cams.rows[0].is_complete is True


def test_warehouse_diurnal_daily_and_acf_match_independent_pandas():
    diurnal = compute_diurnal_profile(DatasetScope.PILOT_JAN_2025, "temperature_2m")
    daily = compute_daily_aggregation(DatasetScope.PILOT_JAN_2025, "temperature_2m")
    acf = compute_acf(DatasetScope.PILOT_JAN_2025, "temperature_2m", max_lag=48)

    assert diurnal.sample_count == 720
    assert daily.total_days == 30
    assert daily.complete_days == 30
    assert len(acf.lags) == 48
    assert acf.lag_1_acf is not None and acf.lag_1_acf > 0.90
    assert acf.lag_24_acf is not None and acf.lag_24_acf > 0.70

    # Independent cross-check directly from DuckDB + Pandas
    with duckdb.connect(str(get_paths().warehouse_db), read_only=True) as con:
        raw = con.execute(
            """
            SELECT observed_at_local, value
            FROM weather_observations
            WHERE parameter = 'temperature_2m'
            ORDER BY observed_at_local
            """
        ).df()
    ts = pd.to_datetime(raw["observed_at_local"]).dt.tz_convert("Asia/Kolkata")
    s = pd.Series(raw["value"].to_numpy(dtype=float), index=ts)

    hourly_means = s.groupby(s.index.hour).mean()
    assert diurnal.peak_hour == int(hourly_means.idxmax())
    assert diurnal.peak_mean == pytest.approx(float(hourly_means.max()), abs=1e-5)
    assert diurnal.trough_hour == int(hourly_means.idxmin())
    assert diurnal.trough_mean == pytest.approx(float(hourly_means.min()), abs=1e-5)

    assert acf.lag_1_acf == pytest.approx(float(s.autocorr(lag=1)), abs=1e-5)
    assert acf.lag_24_acf == pytest.approx(float(s.autocorr(lag=24)), abs=1e-5)
    json.loads(diurnal.model_dump_json())
    json.loads(daily.model_dump_json())
    json.loads(acf.model_dump_json())


def test_warehouse_seasonal_and_weekday_weekend_across_all_three_scopes():
    # Seasonal MUST be suppressed on pilot_jan_2025 and cams_jan_2025
    s_pilot = compute_seasonal_comparison(DatasetScope.PILOT_JAN_2025, "temperature_2m")
    assert s_pilot.supported is False
    assert s_pilot.seasons == []

    s_cams = compute_seasonal_comparison(DatasetScope.CAMS_JAN_2025, "pm2_5")
    assert s_cams.supported is False
    assert s_cams.provenance.data_type == DataType.MODEL_PREDICTED

    # Seasonal MUST work cleanly on full_year_2024 with Kolkata IMD seasons
    s_2024 = compute_seasonal_comparison(DatasetScope.FULL_YEAR_2024, "temperature_2m")
    assert s_2024.supported is True
    assert s_2024.sample_count == 8784
    assert [row.season for row in s_2024.seasons] == ["Winter", "Pre-monsoon", "Monsoon", "Post-monsoon"]
    assert s_2024.highest_mean_season in {"Pre-monsoon", "Monsoon"}
    assert s_2024.lowest_mean_season == "Winter"
    assert s_2024.kruskal_wallis_h is not None and s_2024.kruskal_wallis_h > 0
    json.loads(s_2024.model_dump_json())

    # Weekday/weekend independent cross-check on full_year_2024 temperature_2m & cams pm2_5
    ww_2024 = compute_weekday_weekend(DatasetScope.FULL_YEAR_2024, "temperature_2m")
    with duckdb.connect(str(get_paths().warehouse_db), read_only=True) as con:
        df_2024 = con.execute(
            "SELECT timestamp_local, temperature_2m FROM kolkata_weather_hourly ORDER BY timestamp_local"
        ).df()
    ts_2024 = pd.to_datetime(df_2024["timestamp_local"]).dt.tz_convert("Asia/Kolkata")
    is_we = ts_2024.dt.day_of_week >= 5
    exp_t = stats.ttest_ind(
        df_2024.loc[is_we, "temperature_2m"],
        df_2024.loc[~is_we, "temperature_2m"],
        equal_var=False,
    )
    assert ww_2024.welch_t_stat == pytest.approx(float(exp_t.statistic), abs=1e-4)
    assert ww_2024.welch_p_value == pytest.approx(float(exp_t.pvalue), abs=1e-6)
    json.loads(ww_2024.model_dump_json())

    ww_cams = compute_weekday_weekend(DatasetScope.CAMS_JAN_2025, "pm2_5")
    assert ww_cams.provenance.data_type == DataType.MODEL_PREDICTED
    assert ww_cams.weekday.valid_count + ww_cams.weekend.valid_count == 744
    json.loads(ww_cams.model_dump_json())
