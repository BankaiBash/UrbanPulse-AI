"""Integration tests for Module 5.2 Flood Geospatial Data Engineering."""

from __future__ import annotations

from pathlib import Path

import duckdb
import geopandas as gpd

from urbanpulse.flood.data_engineering import run_m5_data_engineering


def test_m5_2_flood_data_engineering_end_to_end() -> None:
    root = Path(__file__).resolve().parents[2]
    manifest = run_m5_data_engineering(root=root)

    assert manifest["outputs"]["wards"]["row_count"] == 141
    assert manifest["outputs"]["h3_res7"]["row_count"] == 195
    assert manifest["outputs"]["h3_res8"]["row_count"] == 1365
    assert len(manifest["essential_data_blockers"]) == 4

    wards_pq = root / manifest["outputs"]["wards"]["parquet"]
    wards_gdf = gpd.read_parquet(wards_pq)
    assert wards_gdf["twi_mean"].notna().all()
    assert wards_gdf["sink_depth_mean_m"].notna().all()
    assert wards_gdf["waterway_length_km"].isna().all()
    assert wards_gdf["built_up_fraction"].isna().all()
    assert wards_gdf["observed_flood_label"].isna().all()

    con = duckdb.connect(str(root / "data" / "warehouses" / "urbanpulse.duckdb"), read_only=True)
    try:
        assert con.execute("SELECT COUNT(*) FROM kolkata_flood_features_wards").fetchone()[0] == 141
        assert con.execute("SELECT COUNT(*) FROM kolkata_flood_features_h3_res7").fetchone()[0] == 195
        assert con.execute("SELECT COUNT(*) FROM kolkata_flood_features_h3_res8").fetchone()[0] == 1365
        # Verify existing M1-M4 views remain intact
        assert con.execute("SELECT COUNT(*) FROM kolkata_wards").fetchone()[0] == 141
        assert con.execute("SELECT COUNT(*) FROM kolkata_aq_clean").fetchone()[0] == 4464
    finally:
        con.close()
