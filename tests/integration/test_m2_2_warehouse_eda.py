"""Integration tests verifying M2.2 EDA engine against the real local DuckDB warehouse."""

from __future__ import annotations

import duckdb
import pytest

from urbanpulse.common.config import get_paths
from urbanpulse.common.provenance import DataType
from urbanpulse.eda import (
    DatasetScope,
    compute_circular_stats,
    compute_descriptive_stats,
    compute_histogram,
    compute_kde,
    compute_missingness,
    load_scope_dataset,
    load_scope_variable_series,
)


def test_all_six_warehouse_scopes_counts_and_provenance():
    pilot = load_scope_dataset(DatasetScope.PILOT_JAN_2025)
    assert pilot.provenance.row_count == 5760
    assert pilot.provenance.distinct_timestamps == 720
    assert pilot.provenance.data_type == DataType.HISTORICAL

    full_2024 = load_scope_dataset(DatasetScope.FULL_YEAR_2024)
    assert full_2024.provenance.row_count == 8784
    assert full_2024.provenance.distinct_timestamps == 8784
    assert full_2024.provenance.data_type == DataType.HISTORICAL

    cams = load_scope_dataset(DatasetScope.CAMS_JAN_2025)
    assert cams.provenance.row_count == 744
    assert cams.provenance.distinct_timestamps == 744
    assert cams.provenance.data_type == DataType.MODEL_PREDICTED
    assert "NOT ground-truth" in " ".join(cams.provenance.limitations)

    wards = load_scope_dataset(DatasetScope.WARDS)
    assert wards.provenance.row_count == 141
    assert wards.provenance.data_type == DataType.REAL_OBSERVED

    h3_7 = load_scope_dataset(DatasetScope.H3_RES7)
    assert h3_7.provenance.row_count == 195
    assert h3_7.provenance.availability_status == "PARTIALLY_AVAILABLE"

    h3_8 = load_scope_dataset(DatasetScope.H3_RES8)
    assert h3_8.provenance.row_count == 1365
    assert h3_8.provenance.availability_status == "PARTIALLY_AVAILABLE"


def test_eda_temperature_stats_match_independent_duckdb_sql():
    series, unit, prov = load_scope_variable_series(DatasetScope.PILOT_JAN_2025, "temperature_2m")
    assert unit == "°C"
    assert prov.row_count == 720
    stats_out = compute_descriptive_stats(series, variable="temperature_2m", unit=unit)

    with duckdb.connect(str(get_paths().warehouse_db), read_only=True) as con:
        sql_row = con.execute(
            """
            SELECT
                COUNT(value),
                AVG(value),
                STDDEV_SAMP(value),
                MIN(value),
                MEDIAN(value),
                MAX(value)
            FROM weather_observations
            WHERE parameter = 'temperature_2m'
            """
        ).fetchone()
    assert sql_row is not None
    assert stats_out.valid_count == int(sql_row[0])
    assert stats_out.mean == pytest.approx(float(sql_row[1]), abs=1e-4)
    assert stats_out.std == pytest.approx(float(sql_row[2]), abs=1e-4)
    assert stats_out.min == pytest.approx(float(sql_row[3]), abs=1e-4)
    assert stats_out.median == pytest.approx(float(sql_row[4]), abs=1e-4)
    assert stats_out.max == pytest.approx(float(sql_row[5]), abs=1e-4)

    hist = compute_histogram(series, variable="temperature_2m", method="fd")
    assert hist.suppressed is False
    assert sum(hist.counts) == 720

    kde = compute_kde(series, variable="temperature_2m")
    assert kde.suppressed is False


def test_real_kolkata_wind_direction_uses_circular_stats_and_precip_flags_degeneracy():
    wind_s, wind_u, _ = load_scope_variable_series(DatasetScope.PILOT_JAN_2025, "wind_direction_10m")
    c_stats = compute_circular_stats(wind_s, variable="wind_direction_10m", unit=wind_u or "°")
    assert c_stats.valid_count == 720
    assert c_stats.mean_direction_defined is True
    assert c_stats.circular_mean_deg is not None
    assert 0.0 <= c_stats.circular_mean_deg < 360.0
    assert c_stats.resultant_length is not None and 0.0 < c_stats.resultant_length <= 1.0

    # Dry January 2025 precipitation is heavily zero-inflated -> KDE suppressed & flagged!
    precip_s, precip_u, _ = load_scope_variable_series(DatasetScope.PILOT_JAN_2025, "precipitation")
    p_stats = compute_descriptive_stats(precip_s, variable="precipitation", unit=precip_u)
    assert any(d.code == "ZERO_INFLATED" for d in p_stats.diagnostics)
    assert compute_kde(precip_s, variable="precipitation").suppressed is True


def test_h3_missingness_preserves_null_osm_columns():
    h3_7 = load_scope_dataset(DatasetScope.H3_RES7)
    miss = compute_missingness(h3_7.df)
    by_col = {c.column: c for c in miss.columns}
    assert by_col["road_length_km"].missing_pct == 100.0
    assert by_col["waterway_length_km"].missing_pct == 100.0
    assert by_col["elevation_mean_m"].missing_pct == 0.0
    assert any(d.code == "COMPLETELY_NULL_COLUMNS" for d in miss.diagnostics)
