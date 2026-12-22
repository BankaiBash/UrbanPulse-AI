"""Integration tests verifying M2.3 EDA analyses against the real Kolkata DuckDB warehouse."""

from __future__ import annotations

import json

import duckdb
import pytest
from scipy import stats

from urbanpulse.common.config import get_paths
from urbanpulse.common.provenance import DataType
from urbanpulse.eda import (
    DatasetScope,
    analyze_bivariate,
    analyze_univariate,
    compute_correlation_matrix,
    compute_pca,
    compute_vif,
)


def test_real_warehouse_univariate_across_all_three_temporal_scopes():
    # 1. Pilot Jan 2025 ERA5 (HISTORICAL)
    u_pilot = analyze_univariate(DatasetScope.PILOT_JAN_2025, "temperature_2m")
    assert u_pilot.provenance.data_type == DataType.HISTORICAL
    assert u_pilot.descriptive.valid_count == 720
    assert u_pilot.unit == "°C"
    assert u_pilot.circular is None
    assert u_pilot.histogram.suppressed is False
    json.loads(u_pilot.model_dump_json())

    # Wind direction automatically attaches circular stats
    u_wind = analyze_univariate(DatasetScope.PILOT_JAN_2025, "wind_direction_10m")
    assert u_wind.circular is not None
    assert u_wind.circular.valid_count == 720
    assert u_wind.circular.mean_direction_defined is True

    # 2. Full-Year 2024 ERA5 (HISTORICAL, kept strictly separate from pilot)
    u_2024 = analyze_univariate(DatasetScope.FULL_YEAR_2024, "temperature_2m")
    assert u_2024.provenance.data_type == DataType.HISTORICAL
    assert u_2024.descriptive.valid_count == 8784
    assert u_2024.provenance.dataset_scope == DatasetScope.FULL_YEAR_2024

    # 3. CAMS Jan 2025 (MODEL_PREDICTED, never OpenAQ ground truth)
    u_cams = analyze_univariate(DatasetScope.CAMS_JAN_2025, "pm2_5")
    assert u_cams.provenance.data_type == DataType.MODEL_PREDICTED
    assert u_cams.descriptive.valid_count == 744
    assert "NOT ground-truth" in " ".join(u_cams.provenance.limitations)
    json.loads(u_cams.model_dump_json())


def test_real_warehouse_bivariate_matches_independent_scipy_and_preserves_caveats():
    res = analyze_bivariate(
        DatasetScope.PILOT_JAN_2025,
        "temperature_2m",
        "relative_humidity_2m",
        max_scatter_points=250,
    )
    assert res.provenance.data_type == DataType.HISTORICAL
    assert res.sample_size == 720
    assert res.dropped_missing_pairs == 0
    assert res.scatter.total_valid_pairs == 720
    assert res.scatter.displayed_pairs == 250
    assert res.scatter.downsampled is True
    assert any(d.code == "TEMPORAL_AUTOCORRELATION_CAVEAT" for d in res.diagnostics)

    # Independent cross-check directly from DuckDB + SciPy
    with duckdb.connect(str(get_paths().warehouse_db), read_only=True) as con:
        rows = con.execute(
            """
            SELECT observed_at_utc, parameter, value
            FROM weather_observations
            WHERE parameter IN ('temperature_2m', 'relative_humidity_2m')
            ORDER BY observed_at_utc
            """
        ).df()
    piv = rows.pivot(index="observed_at_utc", columns="parameter", values="value").dropna()
    exp_pr = stats.pearsonr(piv["temperature_2m"], piv["relative_humidity_2m"])
    exp_sr = stats.spearmanr(piv["temperature_2m"], piv["relative_humidity_2m"])

    assert res.pearson_r == pytest.approx(float(exp_pr.statistic), abs=1e-5)
    assert res.spearman_rho == pytest.approx(float(exp_sr.statistic), abs=1e-5)
    assert res.pearson_r is not None and res.pearson_r < 0.0  # warm daytime -> lower RH in Jan Kolkata
    json.loads(res.model_dump_json())

    # CAMS bivariate preserves MODEL_PREDICTED provenance
    cams_biv = analyze_bivariate(DatasetScope.CAMS_JAN_2025, "pm2_5", "pm10")
    assert cams_biv.provenance.data_type == DataType.MODEL_PREDICTED
    assert cams_biv.sample_size == 744
    assert cams_biv.pearson_r is not None and cams_biv.pearson_r > 0.8


def test_real_warehouse_multivariate_corr_vif_and_pca_across_scopes():
    for scope, expected_type, expected_n in [
        (DatasetScope.PILOT_JAN_2025, DataType.HISTORICAL, 720),
        (DatasetScope.FULL_YEAR_2024, DataType.HISTORICAL, 8784),
        (DatasetScope.CAMS_JAN_2025, DataType.MODEL_PREDICTED, 744),
    ]:
        corr_p = compute_correlation_matrix(scope, method="pearson")
        corr_s = compute_correlation_matrix(scope, method="spearman")
        assert corr_p.provenance.data_type == expected_type
        assert corr_s.provenance.data_type == expected_type
        assert len(corr_p.variables) >= 5
        assert "wind_direction_10m" not in corr_p.variables
        # JSON round-trip guarantees zero NaN / Infinity values
        json.loads(corr_p.model_dump_json())
        json.loads(corr_s.model_dump_json())

        vif = compute_vif(scope)
        assert vif.provenance.data_type == expected_type
        assert vif.sample_size_used == expected_n
        assert vif.rows_dropped_missing == 0
        assert len(vif.items) == len(vif.included_variables)
        json.loads(vif.model_dump_json())

        pca = compute_pca(scope, max_scores=300)
        assert pca.provenance.data_type == expected_type
        assert pca.standardized is True
        assert pca.sample_size_used == expected_n
        assert pca.rows_dropped_missing == 0
        assert pca.n_components == len(pca.included_variables)
        assert sum(pca.explained_variance_ratio) == pytest.approx(1.0, abs=1e-4)
        assert pca.cumulative_explained_variance[-1] == pytest.approx(1.0, abs=1e-4)
        assert pca.scores_total == expected_n
        assert pca.scores_displayed <= 300
        assert pca.scores_downsampled is True
        json.loads(pca.model_dump_json())
