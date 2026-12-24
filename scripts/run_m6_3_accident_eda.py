"""CLI entry point for Module 6.3: Exploratory Accident & Road-Network Analysis."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.accidents.exploratory import run_m6_exploratory_analysis  # noqa: E402


def main() -> int:
    report = run_m6_exploratory_analysis(root=ROOT)
    print("[OK] M6.3 Exploratory Accident & Road-Network Analysis complete")
    print("     Accidents available :", report["accident_observations_available"])
    print("     Roads available     :", report["road_network_available"])
    print("     Ward area Moran's I :", report["spatial_grid_readiness"]["ward_area_morans_i"])
    print("     2024 wet hours      :", report["weather_hazard_context_2024"]["annual_wet_hours"])
    print("     Figures             :", list(report["figures"].values()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
