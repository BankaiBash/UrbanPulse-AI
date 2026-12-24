"""Integration tests for Module 6.2 Accident & Road-Network Data Engineering."""

from __future__ import annotations

from pathlib import Path

import duckdb
import geopandas as gpd
import pandas as pd

from urbanpulse.accidents.data_engineering import run_m6_data_engineering


def test_m6_2_accident_data_engineering_end_to_end() -> None:
    root = Path(__file__).resolve().parents[2]
    manifest = run_m6_data_engineering(root=root)

    assert manifest["accident_quality_report"]["availability_status"] == "UNAVAILABLE"
    assert manifest["roads_available"] is False
    assert manifest["outputs"]["observations"]["row_count"] == 0
    assert manifest["outputs"]["wards"]["row_count"] == 141
    assert manifest["outputs"]["h3_res7"]["row_count"] == 195
    assert manifest["outputs"]["h3_res8"]["row_count"] == 1365
    assert len(manifest["missing_inputs"]) == 4

    obs_df = pd.read_parquet(root / manifest["outputs"]["observations"]["parquet"])
    assert obs_df.empty

    wards_gdf = gpd.read_parquet(root / manifest["outputs"]["wards"]["parquet"])
    assert len(wards_gdf) == 141
    assert (~wards_gdf["road_data_available"]).all()
    assert wards_gdf["road_length_km"].isna().all()
    assert wards_gdf["intersection_count"].isna().all()
    assert (~wards_gdf["accident_data_available"]).all()
    assert wards_gdf["accident_count"].isna().all()

    con = duckdb.connect(str(root / "data" / "warehouses" / "urbanpulse.duckdb"), read_only=True)
    try:
        assert con.execute("SELECT COUNT(*) FROM kolkata_accident_observations").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM kolkata_accident_ward_summary").fetchone()[0] == 141
        assert con.execute("SELECT COUNT(*) FROM kolkata_accident_h3_res7").fetchone()[0] == 195
        assert con.execute("SELECT COUNT(*) FROM kolkata_accident_h3_res8").fetchone()[0] == 1365
        # Verify M1-M5 views remain completely intact
        assert con.execute("SELECT COUNT(*) FROM kolkata_wards").fetchone()[0] == 141
        assert con.execute("SELECT COUNT(*) FROM kolkata_aq_clean").fetchone()[0] == 4464
        assert con.execute("SELECT COUNT(*) FROM kolkata_flood_susceptibility_wards").fetchone()[0] == 141
    finally:
        con.close()
