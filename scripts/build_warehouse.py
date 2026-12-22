"""CLI entry point to initialize/refresh the M1.4 DuckDB analytical warehouse."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.warehouse.builder import build_warehouse  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Build UrbanPulse AI M1.4 DuckDB Warehouse")
    parser.add_argument("--city", default="kolkata")
    args = parser.parse_args()
    summary = build_warehouse(args.city, root=ROOT)
    print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
