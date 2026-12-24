"""Integration tests for Module 5.4 Relative Flood Susceptibility Index."""

from __future__ import annotations

from pathlib import Path

import duckdb

from urbanpulse.flood.susceptibility import run_m5_susceptibility_modelling


def test_m5_4_susceptibility_modelling_end_to_end() -> None:
    root = Path(__file__).resolve().parents[2]
    summary = run_m5_susceptibility_modelling(root=root)

    assert summary["selected_approach"] == "RULE_BASED_INDEX"
    assert summary["is_flood_probability"] is False
    assert summary["levels"]["wards"]["row_count"] == 141
    assert summary["levels"]["h3_res7"]["row_count"] == 195
    assert summary["levels"]["h3_res8"]["row_count"] == 1365
    assert len(summary["top_10_susceptible_wards"]) == 10

    for row in summary["sensitivity_analysis"]["wards"]:
        assert row["spearman_rho_vs_baseline"] > 0.80

    con = duckdb.connect(str(root / "data" / "warehouses" / "urbanpulse.duckdb"), read_only=True)
    try:
        assert con.execute("SELECT COUNT(*) FROM kolkata_flood_susceptibility_wards").fetchone()[0] == 141
        assert con.execute("SELECT COUNT(*) FROM kolkata_flood_susceptibility_h3_res7").fetchone()[0] == 195
        assert con.execute("SELECT COUNT(*) FROM kolkata_flood_susceptibility_h3_res8").fetchone()[0] == 1365
    finally:
        con.close()
