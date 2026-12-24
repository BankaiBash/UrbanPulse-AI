"""CLI entry point for Module 6.2: Accident & Road-Network Data Engineering."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.accidents.data_engineering import run_m6_data_engineering  # noqa: E402


def main() -> int:
    manifest = run_m6_data_engineering(root=ROOT)
    print("[OK] M6.2 Accident & Road-Network Data Engineering complete")
    for key, info in manifest["outputs"].items():
        print(f"     {key:12s} -> {info['row_count']:>4} rows | view={info['duckdb_view']}")
    print(f"     Accident status : {manifest['accident_quality_report']['availability_status']}")
    print(f"     Roads available : {manifest['roads_available']}")
    print(f"     Missing inputs  : {len(manifest['missing_inputs'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
