"""Integration tests for Module 7.2 Transit Warehouse & Dual-Track Separation."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb

from urbanpulse.transit.data_loader import (
    load_kolkata_transit_stops,
    load_kolkata_transit_ward_summary,
    load_nyc_ridership_aligned,
)


def test_m7_2_curated_datasets_and_duckdb_views() -> None:
    root = Path(__file__).resolve().parents[2]
    report_path = root / "artifacts" / "reports" / "transit" / "m7_2_data_quality.json"
    assert report_path.exists()
    rep = json.loads(report_path.read_text(encoding="utf-8"))

    nyc_df = load_nyc_ridership_aligned(root=root)
    assert not nyc_df.empty
    assert (nyc_df["city"] == "new_york_city").all()
    assert (nyc_df["source_type"] == "REAL_OBSERVED").all()
    assert rep["nyc_weather"]["alignment"]["coverage_pct"] >= 95.0

    kol_stops = load_kolkata_transit_stops(root=root)
    assert not kol_stops.empty
    assert (kol_stops["city"] == "kolkata").all()
    assert (kol_stops["source_type"] == "INFRASTRUCTURE").all()
    assert "ridership" not in kol_stops.columns

    kol_wards = load_kolkata_transit_ward_summary(root=root)
    assert len(kol_wards) == 141
    assert (~kol_wards["ridership_data_available"]).all()

    con = duckdb.connect(str(root / "data" / "warehouses" / "urbanpulse.duckdb"), read_only=True)
    try:
        assert con.execute("SELECT COUNT(*) FROM nyc_mta_hourly_ridership").fetchone()[0] == len(nyc_df)
        assert con.execute("SELECT COUNT(*) FROM nyc_weather_hourly").fetchone()[0] > 8000
        assert con.execute("SELECT COUNT(*) FROM nyc_mta_ridership_weather_aligned").fetchone()[0] == len(nyc_df)
        assert con.execute("SELECT COUNT(*) FROM kolkata_transit_stops").fetchone()[0] == len(kol_stops)
        assert con.execute("SELECT COUNT(*) FROM kolkata_transit_ward_summary").fetchone()[0] == 141
        # Verify M1-M6 tables/views remain intact
        assert con.execute("SELECT COUNT(*) FROM kolkata_wards").fetchone()[0] == 141
        assert con.execute("SELECT COUNT(*) FROM kolkata_roads").fetchone()[0] == 33881
        assert con.execute("SELECT COUNT(*) FROM kolkata_m4_9_ground_truth_matched").fetchone()[0] == 51606
    finally:
        con.close()
