"""CLI entry point for Module 5.3: Flood Exploratory Spatial Analysis."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.flood.exploratory import run_m5_exploratory_analysis  # noqa: E402


def main() -> int:
    report = run_m5_exploratory_analysis(root=ROOT)
    print("[OK] M5.3 Flood Exploratory Spatial Analysis complete")
    print("     Moran's I (wards):", report["morans_i_wards"])
    print("     HAND computed   :", report["hydrological_computability"]["hand_computed"])
    print("     Rainfall 2024   :", report["rainfall_seasonality_2024"]["annual_total_mm"], "mm")
    print("     Figures         :", list(report["figures"].values()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
