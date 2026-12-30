"""CLI entry point for downloading Geofabrik PBF and extracting Kolkata OSM roads."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.accidents.road_network import download_geofabrik_pbf, extract_kolkata_osm_roads  # noqa: E402


def main() -> int:
    dl = download_geofabrik_pbf(root=ROOT)
    print(f"[OK] PBF ready ({dl['bytes']} bytes, md5_verified={dl['md5_verified']})")
    manifest = extract_kolkata_osm_roads(Path(dl["pbf_path"]), root=ROOT)
    print(
        f"[OK] Extracted {manifest['clipped_ward_road_count']} Kolkata road segments "
        f"({manifest['total_length_km']} km) -> kolkata_roads"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
