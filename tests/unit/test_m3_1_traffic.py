"""Unit tests for Module 3.1 Traffic Dataset Engineering using explicit synthetic fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from urbanpulse.common.provenance import DataType
from urbanpulse.traffic import (
    TrafficAvailabilityStatus,
    get_traffic_dataset_spec,
    ingest_traffic_dataset,
    list_traffic_datasets,
)


def test_traffic_registry_contains_metr_la_and_pems_bay_as_benchmark_city() -> None:
    specs = list_traffic_datasets()
    ids = {s.dataset_id for s in specs}
    assert {"metr_la", "pems_bay"}.issubset(ids)

    metr = get_traffic_dataset_spec("metr_la")
    assert metr.city_id == "los_angeles"
    assert metr.data_type == DataType.BENCHMARK_CITY
    assert metr.expected_sensor_count == 207
    assert metr.sampling_interval_minutes == 5
    assert metr.speed_unit == "mph"
    assert "zenodo.org/api/records/5146275" in metr.observations_url
    assert "graph_sensor_locations.csv" in metr.sensors_url

    with pytest.raises(KeyError):
        get_traffic_dataset_spec("kolkata_fake_traffic")


def test_fixture_traffic_ingestion_validation_flags_and_duckdb_registration(tmp_path: Path) -> None:
    # Build minimal synthetic METR-LA-like fixture (explicitly marked is_fixture=True)
    sen_csv = tmp_path / "fixture_sensors.csv"
    sen_csv.write_text(
        "\n".join(
            [
                "index,sensor_id,latitude,longitude",
                "0,773869,34.15497,-118.31829",
                "1,767541,34.11621,-118.23799",
                "1,767541,34.11621,-118.23799",  # intentional duplicate sensor
                "2,999999,22.57260,88.36390",  # out-of-California coordinate flag
            ]
        ),
        encoding="utf-8",
    )

    obs_csv = tmp_path / "fixture_obs.csv"
    # Includes: 5-min gap (00:05 -> 00:15), duplicate timestamp, NaN, and 0.0 mph dropout
    obs_csv.write_text(
        "\n".join(
            [
                ",773869,767541,999999",
                "2012-03-01 00:00:00,64.5,67.0,55.0",
                "2012-03-01 00:05:00,0.0,,60.0",
                "2012-03-01 00:05:00,10.0,10.0,10.0",  # duplicate timestamp
                "2012-03-01 00:15:00,62.0,65.5,58.0",  # 10-min gap -> 1 missing interval
            ]
        ),
        encoding="utf-8",
    )

    res = ingest_traffic_dataset(
        "metr_la",
        observations_csv=obs_csv,
        sensors_csv=sen_csv,
        is_fixture=True,
        root=tmp_path,
    )

    assert res.availability_status == TrafficAvailabilityStatus.FIXTURE_ONLY
    assert res.data_type == DataType.BENCHMARK_CITY
    assert res.city_id == "los_angeles"
    assert res.sensor_count == 3  # 1 duplicate sensor removed
    assert res.timestamp_count == 3  # 1 duplicate timestamp removed
    assert res.total_observations == 9  # 3 timestamps x 3 sensors
    assert res.missing_observations == 1
    assert res.zero_speed_observations == 1
    assert res.duckdb_registered is True
    assert len(res.dataset_fingerprint_sha256) == 64

    # Verify quality report JSON
    qpath = Path(res.quality_report_path or "")
    assert qpath.exists()
    qdata = json.loads(qpath.read_text(encoding="utf-8"))
    assert qdata["is_fixture"] is True
    assert qdata["availability_status"] == "FIXTURE_ONLY"
    assert qdata["duplicate_sensor_ids"] == 1
    assert qdata["invalid_coordinate_sensors"] == 1
    assert qdata["duplicate_timestamps"] == 1
    assert qdata["missing_timestamp_intervals"] == 1
    assert qdata["zero_speed_observations"] == 1

    # Verify DuckDB views and tables
    db_path = tmp_path / "data" / "warehouses" / "urbanpulse.duckdb"
    assert db_path.exists()
    with duckdb.connect(str(db_path), read_only=True) as con:
        obs_cnt = con.execute("SELECT COUNT(*) FROM metr_la_observations").fetchone()
        sen_cnt = con.execute("SELECT COUNT(*) FROM metr_la_sensors").fetchone()
        reg_row = con.execute(
            "SELECT availability_status, is_fixture, city_id, data_type FROM traffic_dataset_registry WHERE dataset_id = 'metr_la'"
        ).fetchone()
        assert obs_cnt == (9,)
        assert sen_cnt == (3,)
        assert reg_row == ("FIXTURE_ONLY", True, "los_angeles", "BENCHMARK_CITY")

    # Verify Parquet preserved 0.0 mph and NaN honestly
    obs_df = pd.read_parquet(Path(res.observations_parquet or ""))
    assert int(obs_df["is_zero_speed"].sum()) == 1
    assert int(obs_df["is_missing"].sum()) == 1
