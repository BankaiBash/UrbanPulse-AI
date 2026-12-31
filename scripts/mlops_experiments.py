"""CLI for M11.2 Reproducible Training and Experiment Tracking.

Examples (Windows PowerShell):
    .\\.venv\\Scripts\\python.exe scripts\\mlops_experiments.py import-representative
    .\\.venv\\Scripts\\python.exe scripts\\mlops_experiments.py list --module M4
    .\\.venv\\Scripts\\python.exe scripts\\mlops_experiments.py compare --task-key nyc_mta:1h --split test --metric rmse
    .\\.venv\\Scripts\\python.exe scripts\\mlops_experiments.py verify <run_id>
    .\\.venv\\Scripts\\python.exe scripts\\mlops_experiments.py run-m4-smoke --output-dir artifacts/experiments/smoke_m4
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.mlops.adapters import import_representative_experiments  # noqa: E402
from urbanpulse.mlops.tracker import ExperimentTracker  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="UrbanPulse AI M11.2 Experiment Tracking CLI")
    parser.add_argument(
        "--experiments-dir",
        type=Path,
        default=None,
        help="Optional override for experiment ledger directory (default: artifacts/experiments).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser(
        "import-representative",
        help="Idempotently import representative M3, M4, and M7 persisted runs (zero retraining).",
    )

    p_list = sub.add_parser("list", help="List tracked experiments.")
    p_list.add_argument("--module", default=None)
    p_list.add_argument("--domain", default=None)
    p_list.add_argument("--task-key", default=None)
    p_list.add_argument("--model-name", default=None)
    p_list.add_argument("--limit", type=int, default=50)

    p_show = sub.add_parser("show", help="Show full JSON record for one run.")
    p_show.add_argument("run_id")

    p_cmp = sub.add_parser("compare", help="Compare experiments by run IDs or task key.")
    p_cmp.add_argument("--run-ids", nargs="+", default=None)
    p_cmp.add_argument("--task-key", default=None)
    p_cmp.add_argument("--split", choices=["train", "val", "test"], default="val")
    p_cmp.add_argument("--metric", default="rmse")
    p_cmp.add_argument("--higher-is-better", action="store_true")

    p_ver = sub.add_parser("verify", help="Verify SHA-256 tamper-evidence for a tracked run.")
    p_ver.add_argument("run_id")

    p_smoke = sub.add_parser(
        "run-m4-smoke",
        help="Run a fast reproducible M4 pm25 training + live tracking run into an isolated directory.",
    )
    p_smoke.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Isolated directory for model artifacts (never overwrites live artifacts/models/).",
    )

    args = parser.parse_args()
    tracker = ExperimentTracker(args.experiments_dir, repo_root=ROOT)

    if args.command == "import-representative":
        result = import_representative_experiments(tracker, root=ROOT)
        print(json.dumps({k: len(v) for k, v in result.items()} | {"run_ids": result}, indent=2))
        return 0

    if args.command == "list":
        runs = tracker.list_runs(
            module=args.module,
            domain=args.domain,
            task_key=args.task_key,
            model_name=args.model_name,
            limit=args.limit,
        )
        rows = [
            {
                "run_id": r.run_id,
                "module": r.module,
                "task_key": r.task_key,
                "model_name": r.model_name,
                "status": r.status.value,
                "val_rmse": r.val_metrics.get("rmse"),
                "test_rmse": r.test_metrics.get("rmse"),
                "seed": r.random_seed,
            }
            for r in runs
        ]
        print(json.dumps({"count": len(rows), "runs": rows}, indent=2))
        return 0

    if args.command == "show":
        rec = tracker.get_run(args.run_id)
        if rec is None:
            print(json.dumps({"error": f"Run not found: {args.run_id}"}), file=sys.stderr)
            return 1
        print(rec.model_dump_json(indent=2))
        return 0

    if args.command == "compare":
        report = tracker.compare_runs(
            run_ids=args.run_ids,
            task_key=args.task_key,
            primary_metric=args.metric,
            eval_split=args.split,
            lower_is_better=not args.higher_is_better,
        )
        print(report.model_dump_json(indent=2))
        return 0

    if args.command == "verify":
        verdict = tracker.verify_run_integrity(args.run_id)
        print(json.dumps(verdict, indent=2))
        return 0 if verdict["integrity_ok"] else 1

    if args.command == "run-m4-smoke":
        from urbanpulse.air_quality.advanced_models import run_m4_advanced_models

        run_m4_advanced_models(
            root=ROOT,
            output_dir=args.output_dir,
            pollutants=("pm25",),
            track_experiment=True,
            tracker_dir=args.experiments_dir,
        )
        print(json.dumps({"status": "ok", "output_dir": str(args.output_dir), "pollutants": ["pm25"]}, indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
