"""CLI entry point for Module 6.5: Hotspot Evaluation & Explainability."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.accidents.evaluation import run_m6_evaluation  # noqa: E402


def main() -> int:
    report = run_m6_evaluation(root=ROOT)
    print("[OK] M6.5 Hotspot Evaluation & Explainability complete")
    print("     Modelling case    :", report["modelling_case"])
    print("     NULL semantics OK :", report["independent_warehouse_checks"]["null_semantics_verified"])
    print("     Supervised eval   :", report["supervised_model_evaluation"]["status"])
    print("     Diagnostic figure :", report["diagnostic_figure"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
