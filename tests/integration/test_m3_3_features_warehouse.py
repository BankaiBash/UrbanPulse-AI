"""Integration tests verifying Module 3.3 feature matrices and DuckDB views."""

from __future__ import annotations

import json

import duckdb
import pytest

from urbanpulse.common.config import get_paths


def test_real_metr_la_feature_matrices_and_duckdb_views() -> None:
    paths = get_paths()
    manifest_path = paths.data_curated / "traffic" / "metr_la" / "feature_manifest.json"
    if not manifest_path.exists():
        pytest.skip("Module 3.3 METR-LA feature generation has not been executed yet.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["dataset_id"] == "metr_la"
    assert manifest["city_id"] == "los_angeles"
    assert manifest["data_type"] == "BENCHMARK_CITY"
    assert manifest["target_columns"] == [
        "target_speed_15m",
        "target_speed_30m",
        "target_speed_60m",
    ]

    with duckdb.connect(str(paths.warehouse_db), read_only=True) as con:
        for split in ("train", "val", "test"):
            cnt = con.execute(f"SELECT COUNT(*) FROM metr_la_features_{split}").fetchone()[0]
            assert cnt == manifest["splits"][split]["row_count"]
