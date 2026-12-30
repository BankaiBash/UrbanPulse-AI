"""Integration tests for Module 7.3 Transit EDA & Feature Engineering Warehouse."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb


def test_m7_3_eda_and_features_warehouse() -> None:
    root = Path(__file__).resolve().parents[2]
    eda_path = root / "artifacts" / "reports" / "transit" / "m7_3_eda_report.json"
    feat_path = root / "data" / "curated" / "transit" / "feature_manifest.json"
    assert eda_path.exists()
    assert feat_path.exists()

    eda = json.loads(eda_path.read_text(encoding="utf-8"))
    feat = json.loads(feat_path.read_text(encoding="utf-8"))

    assert eda["station_cohorts"]["total_stations"] == 428
    assert eda["station_cohorts"]["primary_cohort_ge95pct"] == 386
    assert eda["station_cohorts"]["lower_coverage_lt95pct"] == 42
    assert eda["kolkata_infrastructure_summary"]["ridership_records"] == 0
    assert feat["primary_cohort_stations"] == 386
    assert feat["splits"]["train_end_utc"] < feat["splits"]["val_start_utc"]
    assert feat["splits"]["val_end_utc"] < feat["splits"]["test_start_utc"]

    for fig_rel in eda["figures"].values():
        assert (root / fig_rel).exists()

    con = duckdb.connect(str(root / "data" / "warehouses" / "urbanpulse.duckdb"), read_only=True)
    try:
        assert con.execute("SELECT COUNT(*) FROM nyc_mta_features_train").fetchone()[0] == feat["splits"]["train_rows"]
        assert con.execute("SELECT COUNT(*) FROM nyc_mta_features_val").fetchone()[0] == feat["splits"]["val_rows"]
        assert con.execute("SELECT COUNT(*) FROM nyc_mta_features_test").fetchone()[0] == feat["splits"]["test_rows"]
    finally:
        con.close()
