"""CLI entry point for Module 4.5: Advanced ML Air Quality Forecasting."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.air_quality.advanced_models import run_m4_advanced_models  # noqa: E402


def main() -> int:
    report = run_m4_advanced_models(root=ROOT)
    print(f"[OK] M4.5 Advanced AQ Models complete ({report['dataset_id']} · {report['data_type']})")
    print(f"     Selections evaluated : {len(report['selections'])} (pollutant × horizon)")
    print(f"     Underperformance     : {len(report['underperformance_findings'])} cases vs best baseline")
    for sel in report["selections"]:
        if sel["pollutant"] in ("pm25", "o3"):
            tm = sel["test_metrics"]
            print(
                f"     {sel['pollutant']:4s} {sel['horizon_hours']:>2}h | sel={sel['selected_model']:22s} | "
                f"test RMSE={tm['rmse']} (base {sel['best_baseline_name']}={sel['best_baseline_test_rmse']}, "
                f"improv={sel['rmse_improvement_vs_best_baseline_pct']}%) | "
                f"q80_cov={sel['test_conformal_80_coverage_pct']}%"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
