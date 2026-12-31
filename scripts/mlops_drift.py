"""CLI for M11.6 Data Drift, Covariate Shift, and Concept Drift Detection."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.mlops.drift import DriftStore, run_real_project_drift_suite  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="UrbanPulse AI M11.6 Drift Detection CLI")
    parser.add_argument("--drift-dir", type=Path, default=None)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("run-suite", help="Run real-data drift comparisons (stable + shifted + ground-truth).")
    p_hist = sub.add_parser("history", help="List historical drift reports.")
    p_hist.add_argument("--limit", type=int, default=20)

    args = parser.parse_args()
    if args.command == "run-suite":
        reports = run_real_project_drift_suite(root=ROOT, drift_dir=args.drift_dir)
        summary = [
            {
                "report_id": r.report_id,
                "dataset_id": r.dataset_id,
                "reference_window": r.reference_window,
                "current_window": r.current_window,
                "drifted_features": f"{r.drifted_feature_count}/{r.total_features_evaluated}",
                "distribution_shift_detected": r.distribution_shift_detected,
                "model_degradation_proven": r.model_degradation_proven,
                "concept_status": r.concept_drift.status,
                "feature_severities": {f.feature: f.severity.value for f in r.feature_drifts},
            }
            for r in reports
        ]
        print(json.dumps({"count": len(summary), "reports": summary}, indent=2))
        return 0

    if args.command == "history":
        store = DriftStore(args.drift_dir, repo_root=ROOT)
        print(json.dumps(store.list_history(limit=args.limit), indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
