"""CLI entry point for Module 5.2: Kolkata Flood Geospatial Data Engineering."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.flood.data_engineering import run_m5_data_engineering  # noqa: E402


def main() -> int:
    manifest = run_m5_data_engineering(root=ROOT)
    print("[OK] M5.2 Flood Geospatial Data Engineering complete")
    for key, info in manifest["outputs"].items():
        print(f"     {key:8s} -> {info['row_count']:>4} rows | view={info['duckdb_view']}")
    print(f"     Terrain stats : {manifest['terrain_rasters']['stats']}")
    print(f"     Blockers      : {len(manifest['essential_data_blockers'])} preserved as NULL")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
