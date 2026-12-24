"""Integration tests verifying Module 3.2 preprocessed METR-LA splits in DuckDB."""

from __future__ import annotations

import json

import duckdb
import pytest

from urbanpulse.common.config import get_paths
from urbanpulse.eda import build_warehouse_quality_intelligence


def test_real_metr_la_preprocessed_splits_and_manifest_in_duckdb() -> None:
    paths = get_paths()
    manifest_path = paths.data_curated / "traffic" / "metr_la" / "preprocessing_manifest.json"
    if not manifest_path.exists():
        pytest.skip("Module 3.2 METR-LA preprocessing has not been executed yet.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["dataset_id"] == "metr_la"
    assert manifest["city_id"] == "los_angeles"
    assert manifest["data_type"] == "BENCHMARK_CITY"
    assert manifest["speed_unit"] == "mph"

    splits = manifest["splits"]
    total_rows = (
        splits["train"]["row_count"] + splits["val"]["row_count"] + splits["test"]["row_count"]
    )
    assert total_rows == manifest["metadata"]["total_raw_rows"]

    with duckdb.connect(str(paths.warehouse_db), read_only=True) as con:
        t_max = con.execute("SELECT MAX(timestamp_utc) FROM metr_la_train").fetchone()[0]
        v_min, v_max = con.execute(
            "SELECT MIN(timestamp_utc), MAX(timestamp_utc) FROM metr_la_val"
        ).fetchone()
        te_min = con.execute("SELECT MIN(timestamp_utc) FROM metr_la_test").fetchone()[0]
        assert t_max < v_min
        assert v_max < te_min

        # Confirm M1/M2 Kolkata warehouse quality intelligence still intact (11 datasets)
        assert build_warehouse_quality_intelligence().total_datasets == 11
