"""Integration tests verifying real METR-LA DuckDB integration and M1/M2 preservation."""

from __future__ import annotations

import duckdb
import pytest

from urbanpulse.common.config import get_paths
from urbanpulse.eda import build_warehouse_quality_intelligence


def test_real_metr_la_warehouse_and_kolkata_m1_m2_preservation() -> None:
    # 1. M1/M2 Kolkata dataset_registry must remain completely intact (11 datasets)
    qi = build_warehouse_quality_intelligence()
    assert qi.total_datasets == 11

    db_path = get_paths().warehouse_db
    assert db_path.exists()

    with duckdb.connect(str(db_path), read_only=True) as con:
        tables = {
            r[0]
            for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()
        }
        if "traffic_dataset_registry" not in tables:
            pytest.skip("Real METR-LA ingestion has not been executed yet in this environment.")

        row = con.execute(
            """
            SELECT dataset_id, city_id, data_type, availability_status, is_fixture,
                   sensor_count, timestamp_count, total_observations, speed_unit
            FROM traffic_dataset_registry
            WHERE dataset_id = 'metr_la'
            """
        ).fetchone()
        assert row is not None
        assert row[0] == "metr_la"
        assert row[1] == "los_angeles"
        assert row[2] == "BENCHMARK_CITY"
        assert row[3] == "AVAILABLE"
        assert row[4] is False
        assert row[5] == 207
        assert row[6] > 30000
        assert row[7] == row[5] * row[6]
        assert row[8] == "mph"

        sen_cnt = con.execute("SELECT COUNT(*) FROM metr_la_sensors").fetchone()
        assert sen_cnt == (207,)
