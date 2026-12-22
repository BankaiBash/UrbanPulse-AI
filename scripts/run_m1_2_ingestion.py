"""CLI runner for UrbanPulse AI M1.2 Weather & Air Quality ingestion."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.ingestion.open_meteo import (  # noqa: E402
    discover_weather_availability,
    ingest_weather,
)
from urbanpulse.ingestion.openaq import (  # noqa: E402
    discover_stations_and_sensors,
    ingest_air_quality,
)
from urbanpulse.ingestion.runner import run_all_ingestion  # noqa: E402
from urbanpulse.ingestion.storage import load_ingestion_runs  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="UrbanPulse AI M1.2 Ingestion CLI")
    parser.add_argument(
        "command",
        choices=[
            "discover-weather",
            "ingest-weather",
            "discover-stations",
            "discover-sensors",
            "ingest-air-quality",
            "run-all",
            "summary",
        ],
    )
    parser.add_argument("--city", default="kolkata")
    parser.add_argument("--start-date", default=None)
    parser.add_argument("--end-date", default=None)
    args = parser.parse_args()

    if args.command == "discover-weather":
        print(json.dumps(discover_weather_availability(args.city, root=ROOT), indent=2))
        return 0
    if args.command == "ingest-weather":
        rec = ingest_weather(
            args.city, start_date=args.start_date, end_date=args.end_date, root=ROOT
        )
        print(rec.model_dump_json(indent=2))
        return 0 if rec.status != "failed" else 1
    if args.command in {"discover-stations", "discover-sensors"}:
        rec, stations, sensors = discover_stations_and_sensors(args.city, root=ROOT)
        payload = {
            "run": rec.model_dump(),
            "stations": [s.model_dump() for s in stations],
            "sensors": [sn.model_dump() for sn in sensors] if args.command == "discover-sensors" else [],
        }
        print(json.dumps(payload, indent=2))
        return 0 if rec.status != "failed" else 1
    if args.command == "ingest-air-quality":
        rec = ingest_air_quality(
            args.city, start_date=args.start_date, end_date=args.end_date, root=ROOT
        )
        print(rec.model_dump_json(indent=2))
        return 0 if rec.status != "failed" else 1
    if args.command == "run-all":
        results = run_all_ingestion(
            args.city, start_date=args.start_date, end_date=args.end_date, root=ROOT
        )
        print(json.dumps({k: v.model_dump() for k, v in results.items()}, indent=2))
        return 0
    if args.command == "summary":
        print(json.dumps(load_ingestion_runs(root=ROOT, limit=20), indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
