"""Unit tests for end-to-end Module 1 pipeline execution and raw preservation."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from urbanpulse.data_engineering.pipeline import run_pipeline


def _seed_city_config(root: Path) -> None:
    cfg_dir = root / "configs" / "cities"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "kolkata.yaml").write_text(
        """city_id: kolkata
display_name: Kolkata, India
country: India
timezone: Asia/Kolkata
storage_crs: EPSG:4326
metric_crs: EPSG:32645
center:
  latitude: 22.5726
  longitude: 88.3639
bounds:
  min_lat: 22.40
  max_lat: 22.72
  min_lon: 88.20
  max_lon: 88.50
reference_points: []
""",
        encoding="utf-8",
    )


def test_pipeline_preserves_raw_deduplicates_writes_parquet_and_duckdb(tmp_path: Path):
    _seed_city_config(tmp_path)
    src_csv = tmp_path / "sample_weather.csv"
    df = pd.DataFrame(
        {
            "Timestamp": [
                "2024-06-01 00:00",
                "2024-06-01 00:00",  # duplicate key
                "2024-06-01 01:00",
                "2024-06-01 02:00",
                "2024-06-01 03:00",
            ],
            "temperature_2m": [28.5, 28.5, 28.2, None, 27.9],
            "relative_humidity_2m": [82, 82, 84, 85, 86],
            "precipitation": [0.0, 0.0, 2.4, 0.0, 0.0],
            "rain": [0.0, 0.0, 2.4, 0.0, 0.0],
            "surface_pressure": [1002.1, 1002.1, 1002.0, 1001.8, 1001.5],
            "wind_speed_10m": [11.2, 11.2, 12.0, 10.5, 9.8],
            "wind_direction_10m": [180, 180, 185, 190, 175],
            "latitude": [22.57] * 5,
            "longitude": [88.36] * 5,
        }
    )
    df.to_csv(src_csv, index=False)

    report = run_pipeline(
        "kolkata_weather_hourly",
        input_file=src_csv,
        root=tmp_path,
    )

    # Raw preserved untouched
    raw_file = tmp_path / report["run_metadata"]["raw_file"]
    assert raw_file.exists()
    assert len(pd.read_csv(raw_file)) == 5

    # Clean Parquet persisted & deduplicated
    assert report["comparison"]["before"]["row_count"] == 5
    assert report["comparison"]["after"]["row_count"] == 4
    parquet_path = tmp_path / report["run_metadata"]["processed_parquet"]
    assert parquet_path.exists()
    clean_df = pd.read_parquet(parquet_path)
    assert len(clean_df) == 4
    assert "data_type" in clean_df.columns
    assert "timestamp_local" in clean_df.columns

    # DuckDB view queryable
    db_path = tmp_path / report["run_metadata"]["duckdb_path"]
    assert db_path.exists()
    con = duckdb.connect(str(db_path))
    try:
        cnt = con.execute("SELECT COUNT(*) FROM kolkata_weather_hourly").fetchone()[0]
    finally:
        con.close()
    assert cnt == 4

    # Quality report & transformations documented
    tx_names = [t["name"] for t in report["transformations"]]
    assert "normalize_column_names" in tx_names
    assert "standardize_timestamps" in tx_names
    assert "deduplicate_by_key" in tx_names
    assert report["quality_score"]["overall_score"] > 0

    saved_report = tmp_path / "artifacts" / "reports" / "pipelines" / "kolkata_weather_hourly" / "quality_report.json"
    assert saved_report.exists()
    loaded = json.loads(saved_report.read_text(encoding="utf-8"))
    assert loaded["dataset"]["dataset_id"] == "kolkata_weather_hourly"


def test_pipeline_rejects_empty_csv(tmp_path: Path):
    _seed_city_config(tmp_path)
    empty_csv = tmp_path / "empty.csv"
    empty_csv.write_text("timestamp,temperature_2m\n", encoding="utf-8")
    with pytest.raises(ValueError, match="zero rows"):
        run_pipeline("kolkata_weather_hourly", input_file=empty_csv, root=tmp_path)


def test_pipeline_rejects_unknown_dataset(tmp_path: Path):
    with pytest.raises(KeyError, match="Unknown dataset"):
        run_pipeline("nonexistent_dataset", root=tmp_path)
