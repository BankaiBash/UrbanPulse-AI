"""CLI entry point for Module 6.4: Road Accident Hotspot Detection & Modelling."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.accidents.modelling import run_m6_modelling  # noqa: E402


def main() -> int:
    meta = run_m6_modelling(root=ROOT)
    print("[OK] M6.4 Accident Modelling complete")
    print("     Selected case :", meta["selected_case"])
    print("     Supervised ML :", meta["supervised_ml_feasible"])
    for key, info in meta["outputs"].items():
        print(f"     {key:10s}    -> {info['row_count']:>4} rows | view={info['duckdb_view']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
