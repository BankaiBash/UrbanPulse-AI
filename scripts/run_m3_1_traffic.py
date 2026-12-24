"""CLI entry point for UrbanPulse AI Module 3.1 Traffic Dataset Engineering."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.common.config import get_paths  # noqa: E402
from urbanpulse.traffic import (  # noqa: E402
    ingest_traffic_dataset,
    list_traffic_datasets,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="UrbanPulse AI Module 3.1 Traffic Dataset CLI")
    parser.add_argument(
        "command",
        choices=["registry", "ingest", "status"],
        help="Action to perform.",
    )
    parser.add_argument(
        "--dataset",
        default="metr_la",
        choices=["metr_la", "pems_bay"],
        help="Registered traffic benchmark dataset ID.",
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="Download raw dataset files from verified public URLs before ingesting.",
    )
    parser.add_argument(
        "--force-download",
        action="store_true",
        help="Re-download raw files even if already cached locally.",
    )
    args = parser.parse_args()

    if args.command == "registry":
        print(json.dumps([s.model_dump() for s in list_traffic_datasets()], indent=2))
        return 0

    if args.command == "ingest":
        res = ingest_traffic_dataset(
            args.dataset,
            download=args.download or args.force_download,
            force_download=args.force_download,
            root=ROOT,
        )
        print(res.model_dump_json(indent=2))
        return 0

    if args.command == "status":
        db_path = get_paths(ROOT).warehouse_db
        if not db_path.exists():
            print(json.dumps({"duckdb_exists": False, "traffic_datasets": []}))
            return 0
        with duckdb.connect(str(db_path), read_only=True) as con:
            tables = {
                r[0]
                for r in con.execute(
                    "SELECT table_name FROM information_schema.tables"
                ).fetchall()
            }
            if "traffic_dataset_registry" not in tables:
                print(json.dumps({"duckdb_exists": True, "traffic_datasets": []}))
                return 0
            rows = con.execute("SELECT * FROM traffic_dataset_registry").df().to_dict(orient="records")
            print(json.dumps({"duckdb_exists": True, "traffic_datasets": rows}, indent=2, default=str))
            return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
