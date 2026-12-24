"""CLI entry point for UrbanPulse AI Module 3.5 Advanced Traffic Forecasting Models."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.traffic import AdvancedModelTrainingConfig, run_advanced_training  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="UrbanPulse AI Module 3.5 Advanced Models CLI")
    parser.add_argument("--dataset", default="metr_la", choices=["metr_la", "pems_bay"])
    parser.add_argument("--max-sensors", type=int, default=None)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    cfg = AdvancedModelTrainingConfig(
        dataset_id=args.dataset,
        max_sensors=args.max_sensors,
        random_seed=args.seed,
    )
    report = run_advanced_training(cfg, root=ROOT)
    print(report.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
