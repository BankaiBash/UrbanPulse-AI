"""CLI entry point for UrbanPulse AI Module 3.3 Traffic Feature Engineering."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.traffic import TrafficFeatureConfig, generate_traffic_features  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="UrbanPulse AI Module 3.3 Traffic Feature Engineering CLI")
    parser.add_argument("--dataset", default="metr_la", choices=["metr_la", "pems_bay"])
    args = parser.parse_args()

    cfg = TrafficFeatureConfig(dataset_id=args.dataset)
    res = generate_traffic_features(cfg, root=ROOT)
    print(res.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
