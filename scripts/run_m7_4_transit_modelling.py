"""Run Module 7.4 — Transit Demand Forecasting Models (NYC MTA Benchmark)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.transit.modelling import run_m7_4_modelling  # noqa: E402


def main() -> None:
    report = run_m7_4_modelling(root=ROOT)
    print(json.dumps(report["selected_models"], indent=2))


if __name__ == "__main__":
    main()
