"""CLI entry point for Module 7.2: Transit Data Engineering & Acquisition."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.transit.warehouse import run_m7_transit_data_engineering  # noqa: E402


def main() -> int:
    report = run_m7_transit_data_engineering(root=ROOT)
    nyc = report["nyc_benchmark_ridership"]["quality"]
    wx = report["nyc_weather"]["alignment"]
    kol = report["kolkata_infrastructure"]["metadata"]
    print("[OK] M7.2 Transit Data Engineering complete")
    print(f"     NYC MTA Ridership  : {nyc['accepted_rows']} rows | {nyc['station_count']} stations | {nyc['min_utc']} -> {nyc['max_utc']}")
    print(f"     NYC Weather Match  : {wx['matched_weather_rows']} / {wx['total_rows']} ({wx['coverage_pct']}%)")
    print(f"     Kolkata Infra      : {kol['clipped_ward_transit_nodes']} stops across {kol['wards_covered']} wards (0 ridership)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
