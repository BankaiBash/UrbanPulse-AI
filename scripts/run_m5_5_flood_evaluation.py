"""CLI entry point for Module 5.5: Independent Flood Index Evaluation."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.flood.evaluation import run_m5_evaluation  # noqa: E402


def main() -> int:
    report = run_m5_evaluation(root=ROOT)
    print("[OK] M5.5 Flood Index Evaluation complete")
    for lvl, v in report["independent_score_verification"].items():
        print(
            f"     {lvl:8s} -> exact={v['exact_match_within_1e4']} "
            f"(max_diff={v['max_abs_diff_vs_stored']}, in_[0,1]={v['all_scores_in_0_1']})"
        )
    print("     Factor shares:", report["ward_factor_contribution_shares"])
    print("     Discontinuity:", report["spatial_discontinuities_wards"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
