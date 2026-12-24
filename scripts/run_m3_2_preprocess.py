"""CLI entry point for UrbanPulse AI Module 3.2 Traffic Data Preprocessing."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.traffic import TrafficPreprocessingConfig, preprocess_traffic_dataset  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="UrbanPulse AI Module 3.2 Traffic Preprocessing CLI")
    parser.add_argument("--dataset", default="metr_la", choices=["metr_la", "pems_bay"])
    parser.add_argument(
        "--strategy",
        default="past_ffill",
        choices=["preserve_null", "past_ffill", "train_sensor_median", "past_rolling_mean"],
    )
    parser.add_argument(
        "--treat-zero-as-missing",
        action="store_true",
        help="Treat 0.0 mph readings as missing (only when justified by dataset docs, e.g. DCRNN METR-LA).",
    )
    args = parser.parse_args()

    cfg = TrafficPreprocessingConfig(
        dataset_id=args.dataset,
        missing_value_strategy=args.strategy,
        treat_zero_as_missing=args.treat_zero_as_missing,
    )
    res = preprocess_traffic_dataset(cfg, root=ROOT)
    print(res.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
