# M1.3.2 — OpenStreetMap Roads and Waterways

## Source & License
- **Source**: OpenStreetMap via **Overpass API** (mirrors: `overpass-api.de`, `lz4.overpass-api.de`, `overpass.kumi.systems`)
- **License**: **ODbL** (*© OpenStreetMap contributors*) — attribution required; share-alike on derivative public databases.

## Requested Classes
- **Roads (`highway`)**: `motorway`, `trunk`, `primary`, `secondary`, `tertiary`, `residential`, `unclassified`, `service`
- **Waterways (`waterway`)**: `river`, `canal`, `stream`, `drain`, `ditch`, `tidal_channel`

## Pilot Strategy & Limitations
- Overpass queries use a polite bounding box (`--pilot-bbox south,west,north,east`, e.g., Central Kolkata `22.52,88.33,22.59,88.40`) rather than downloading the entire India extract.
- For full-city offline ingestion, prefer Geofabrik's `eastern-zone-latest.osm.pbf` extract.
- **Important Caveat**: Missing OSM tags/features (especially underground drains or smaller lanes) do **not** mean those physical features do not exist.
