"""Integration tests for Module 4.2 Air Quality Data Engineering against the warehouse."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb

from urbanpulse.air_quality.data_engineering import run_m4_data_engineering, sha256_file


def test_m4_2_air_quality_engineering_end_to_end() -> None:
    root = Path(__file__).resolve().parents[2]
    result = run_m4_data_engineering(root=root)

    assert result.openaq_status in {"PENDING_CREDENTIALS", "AVAILABLE"}
    assert result.clean_long_rows == 744 * 6  # 4,464 pollutant rows
    assert result.aligned_wide_rows == 744
    assert result.matched_weather_rows == 720  # Jan 1-30 IST overlap; Jan 31 NULL
    assert set(result.pollutant_parquet_paths) == {"pm25", "pm10", "no2", "so2", "co", "o3"}

    manifest = json.loads(Path(result.manifest_path).read_text(encoding="utf-8"))
    assert manifest["data_type"] == "MODEL_PREDICTED"
    assert manifest["dataset_id"] == "kolkata_air_quality_cams"
    assert manifest["openaq_status"] in {"PENDING_CREDENTIALS", "AVAILABLE"}
    assert len(manifest["output_sha256"]["clean_long_parquet"]) == 64
    assert (
        manifest["output_sha256"]["clean_long_parquet"]
        == sha256_file(Path(result.clean_long_parquet_path))
    )

    quality = json.loads(Path(result.quality_report_path).read_text(encoding="utf-8"))
    assert quality["duplicate_rows_detected"] == 0
    assert quality["cadence_gaps_detected"] == 0
    assert quality["alignment"]["alignment_status"] == "PARTIAL_TEMPORAL_OVERLAP"
    assert quality["alignment"]["geographically_defensible"] is True
    assert quality["alignment"]["unmatched_aq_rows"] == 24

    con = duckdb.connect(str(root / "data" / "warehouses" / "urbanpulse.duckdb"), read_only=True)
    try:
        assert con.execute("SELECT COUNT(*) FROM kolkata_aq_clean").fetchone()[0] == 4464
        assert con.execute("SELECT COUNT(*) FROM kolkata_aq_weather_aligned").fetchone()[0] == 744
        null_weather = con.execute(
            "SELECT COUNT(*) FROM kolkata_aq_weather_aligned WHERE temperature_2m IS NULL"
        ).fetchone()[0]
        assert null_weather == 24
    finally:
        con.close()
