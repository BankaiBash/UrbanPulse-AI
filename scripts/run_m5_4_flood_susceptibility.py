"""CLI entry point for Module 5.4: Relative Flood Susceptibility Index."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.flood.susceptibility import run_m5_susceptibility_modelling  # noqa: E402


def main() -> int:
    summary = run_m5_susceptibility_modelling(root=ROOT)
    print(f"[OK] M5.4 Flood Susceptibility Index complete ({summary['selected_approach']})")
    for lvl, info in summary["levels"].items():
        print(
            f"     {lvl:8s} -> {info['row_count']:>4} units | mean={info['score_mean']} | "
            f"tiers={info['tier_counts']} | view={info['duckdb_view']}"
        )
    print("     Sensitivity (wards):", summary["sensitivity_analysis"]["wards"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
