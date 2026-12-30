"""Integration tests for Module 6.4 Accident Modelling (Case C for Kolkata)."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import geopandas as gpd

from urbanpulse.accidents.modelling import run_m6_modelling


def test_m6_4_modelling_selects_case_c_and_preserves_nulls() -> None:
    root = Path(__file__).resolve().parents[2]
    meta = run_m6_modelling(root=root)

    assert meta["selected_case"] == "CASE_B_RELATIVE_ROAD_RISK"
    assert meta["accidents_available"] is False
    assert meta["roads_available"] is True
    assert meta["supervised_ml_feasible"] is False
    assert len(meta["required_data_to_unlock"]) == 2

    wards_gdf = gpd.read_parquet(root / meta["outputs"]["wards"]["parquet"])
    assert len(wards_gdf) == 141
    assert (wards_gdf["modelling_case"] == "CASE_B_RELATIVE_ROAD_RISK").all()
    assert (wards_gdf["output_type"] == "RELATIVE_ROAD_EXPOSURE_NOT_ACCIDENT_HOTSPOT").all()
    assert wards_gdf["hotspot_z_score"].isna().all()
    assert wards_gdf["relative_road_risk_index"].notna().all()

    meta_path = root / "artifacts" / "reports" / "accidents" / "m6_4_modelling_metadata.json"
    assert meta_path.exists()
    loaded = json.loads(meta_path.read_text(encoding="utf-8"))
    assert loaded["selected_case"] == "CASE_B_RELATIVE_ROAD_RISK"

    con = duckdb.connect(str(root / "data" / "warehouses" / "urbanpulse.duckdb"), read_only=True)
    try:
        assert con.execute("SELECT COUNT(*) FROM kolkata_accident_modelling_wards").fetchone()[0] == 141
        assert con.execute("SELECT COUNT(*) FROM kolkata_accident_modelling_h3_res8").fetchone()[0] == 1365
    finally:
        con.close()
