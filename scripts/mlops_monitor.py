"""CLI for M11.5 Data Quality and Model Performance Monitoring."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.mlops.monitoring import MonitoringStore, run_batch_monitoring  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="UrbanPulse AI M11.5 Monitoring CLI")
    parser.add_argument("--monitoring-dir", type=Path, default=None)
    parser.add_argument("--registry-dir", type=Path, default=None)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("run-batch", help="Run batch data-quality and model-performance monitoring.")
    p_hist = sub.add_parser("history", help="List historical monitoring records.")
    p_hist.add_argument("--type", choices=["data_quality", "model_performance", "batch"], default=None)
    p_hist.add_argument("--limit", type=int, default=20)

    args = parser.parse_args()
    if args.command == "run-batch":
        report = run_batch_monitoring(
            root=ROOT,
            monitoring_dir=args.monitoring_dir,
            registry_dir=args.registry_dir,
        )
        print(report.model_dump_json(indent=2))
        return 0

    if args.command == "history":
        store = MonitoringStore(args.monitoring_dir, repo_root=ROOT)
        print(json.dumps(store.list_history(record_type=args.type, limit=args.limit), indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
