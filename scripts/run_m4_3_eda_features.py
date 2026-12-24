"""CLI entry point for Module 4.3: Kolkata Air Quality EDA & Feature Engineering."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.air_quality.data_engineering import CANONICAL_POLLUTANTS  # noqa: E402
from urbanpulse.air_quality.features import run_m4_eda_and_features  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Run M4.3 Air Quality EDA and Feature Engineering.")
    parser.add_argument(
        "--pollutant",
        default="pm25",
        choices=list(CANONICAL_POLLUTANTS),
        help="Target pollutant to engineer features and split targets for.",
    )
    args = parser.parse_args()

    manifest = run_m4_eda_and_features(root=ROOT, target_pollutant=args.pollutant)
    counts = manifest["split_row_counts"]
    print(f"[OK] M4.3 EDA & Feature Engineering complete for {args.pollutant} ({manifest['source_data_type']})")
    print(f"     Supported horizons   : {manifest['supported_horizons_hours']}")
    print(f"     Unsupported horizons : {manifest['unsupported_horizons_hours']} ({manifest['horizon_policy_note']})")
    print(f"     Feature count        : {len(manifest['feature_columns'])} raw + {len(manifest['scaled_feature_columns'])} scaled")
    print(f"     Splits (train/val/test): {counts['train']} / {counts['val']} / {counts['test']}")
    print(f"     EDA report           : {manifest['eda_report_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
