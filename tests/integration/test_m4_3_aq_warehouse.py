"""Integration tests for Module 4.3 Air Quality EDA & Feature Engineering."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb

from urbanpulse.air_quality.features import run_m4_eda_and_features


def test_m4_3_aq_eda_and_features_end_to_end() -> None:
    root = Path(__file__).resolve().parents[2]
    manifest = run_m4_eda_and_features(root=root, target_pollutant="pm25")

    assert manifest["source_data_type"] == "MODEL_PREDICTED"
    assert manifest["supported_horizons_hours"] == [1, 3, 6, 12]
    assert manifest["unsupported_horizons_hours"] == [24]

    counts = manifest["split_row_counts"]
    assert counts["train"] + counts["val"] + counts["test"] == 744

    eda_path = root / manifest["eda_report_path"]
    eda = json.loads(eda_path.read_text(encoding="utf-8"))
    assert eda["temporal_patterns"]["seasonal_comparison_supported"] is False
    assert eda["weather_pollutant_relationships"]["matched_rows"] == 720
    assert eda["weather_pollutant_relationships"]["unmatched_rows_excluded"] == 24

    con = duckdb.connect(str(root / "data" / "warehouses" / "urbanpulse.duckdb"), read_only=True)
    try:
        n_train = con.execute("SELECT COUNT(*) FROM kolkata_aq_features_pm25_train").fetchone()[0]
        n_val = con.execute("SELECT COUNT(*) FROM kolkata_aq_features_pm25_val").fetchone()[0]
        n_test = con.execute("SELECT COUNT(*) FROM kolkata_aq_features_pm25_test").fetchone()[0]
        assert (n_train, n_val, n_test) == (counts["train"], counts["val"], counts["test"])
    finally:
        con.close()
