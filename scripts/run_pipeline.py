"""CLI entry point for reproducible UrbanPulse AI Module 1 pipelines."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.data_engineering.pipeline import run_pipeline
from urbanpulse.data_engineering.schemas import DATASET_REGISTRY


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run UrbanPulse AI Module 1 Urban Data Engineering pipeline."
    )
    parser.add_argument(
        "--dataset",
        required=True,
        choices=sorted(DATASET_REGISTRY),
        help="Registered dataset ID to process.",
    )
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch fresh data from the verified live API before processing.",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Path to a local CSV or JSON file to ingest into raw storage.",
    )
    parser.add_argument("--start-date", default=None, help="Start date (YYYY-MM-DD).")
    parser.add_argument("--end-date", default=None, help="End date (YYYY-MM-DD).")
    args = parser.parse_args()

    report = run_pipeline(
        args.dataset,
        input_file=args.input,
        fetch_live=args.fetch,
        start_date=args.start_date,
        end_date=args.end_date,
        root=ROOT,
    )
    qs = report["quality_score"]
    cmp_ = report["comparison"]
    print(
        f"\n[OK] {args.dataset}: {cmp_['before']['row_count']:,} raw -> "
        f"{cmp_['after']['row_count']:,} clean rows | "
        f"Quality Score: {qs['overall_score']}/100 (Grade {qs['grade']} - {qs['label']})"
    )
    print(f"     Parquet : {report['run_metadata']['processed_parquet']}")
    print(f"     DuckDB  : {report['run_metadata']['duckdb_path']} (view: {report['run_metadata']['duckdb_view']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
