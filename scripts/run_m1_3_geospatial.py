"""CLI runner for UrbanPulse AI M1.3 Geospatial Data Engineering pipeline."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.geospatial.elevation import ingest_elevation_dem  # noqa: E402
from urbanpulse.geospatial.h3_index import build_h3_spatial_index  # noqa: E402
from urbanpulse.geospatial.osm import ingest_osm_roads_and_waterways  # noqa: E402
from urbanpulse.geospatial.wards import ingest_ward_boundaries  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="UrbanPulse AI M1.3 Geospatial Pipeline")
    parser.add_argument(
        "stage",
        choices=["wards", "osm", "elevation", "h3", "all"],
    )
    parser.add_argument("--city", default="kolkata")
    parser.add_argument(
        "--pilot-bbox",
        default=None,
        help="Optional south,west,north,east pilot bbox for polite Overpass API queries.",
    )
    args = parser.parse_args()

    pilot_bbox: tuple[float, float, float, float] | None = None
    if args.pilot_bbox:
        parts = [float(x.strip()) for x in args.pilot_bbox.split(",")]
        if len(parts) != 4:
            raise ValueError("--pilot-bbox must have 4 comma-separated floats: south,west,north,east")
        pilot_bbox = (parts[0], parts[1], parts[2], parts[3])

    out: dict[str, object] = {}
    if args.stage in {"wards", "all"}:
        out["wards"] = ingest_ward_boundaries(args.city, root=ROOT)
    if args.stage in {"osm", "all"}:
        out["osm"] = ingest_osm_roads_and_waterways(args.city, pilot_bbox=pilot_bbox, root=ROOT)
    if args.stage in {"elevation", "all"}:
        out["elevation"] = ingest_elevation_dem(args.city, root=ROOT)
    if args.stage in {"h3", "all"}:
        out["h3"] = build_h3_spatial_index(args.city, root=ROOT)

    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
