"""CLI entry point for UrbanPulse AI Module 3.6 Held-Out Test Set Evaluation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.traffic import EvaluationConfig, run_test_evaluation  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="UrbanPulse AI Module 3.6 Test Evaluation CLI")
    parser.add_argument("--dataset", default="metr_la", choices=["metr_la", "pems_bay"])
    parser.add_argument("--max-sensors", type=int, default=None)
    parser.add_argument("--mape-epsilon", type=float, default=5.0)
    args = parser.parse_args()

    cfg = EvaluationConfig(
        dataset_id=args.dataset,
        max_sensors=args.max_sensors,
        mape_epsilon_mph=args.mape_epsilon,
    )
    summary = run_test_evaluation(cfg, root=ROOT)
    print(summary.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
