"""CLI entry point for Module 4.2: Kolkata Air Quality Data Engineering."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.air_quality.data_engineering import run_m4_data_engineering  # noqa: E402


def main() -> int:
    result = run_m4_data_engineering(root=ROOT)
    print(f"[OK] M4.2 Air Quality Data Engineering complete (OpenAQ status: {result.openaq_status})")
    print(f"     Clean long rows    : {result.clean_long_rows:,}")
    print(f"     Aligned wide rows  : {result.aligned_wide_rows:,}")
    print(f"     Matched weather h  : {result.matched_weather_rows:,}")
    print(f"     Pollutant exports  : {', '.join(sorted(result.pollutant_parquet_paths))}")
    print(f"     DuckDB views       : {', '.join(result.duckdb_views_registered)}")
    print(f"     Manifest           : {result.manifest_path}")
    print(f"     Quality report     : {result.quality_report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
