# M1.3.1 — Kolkata Municipal Corporation (KMC) Ward Boundaries

## Source & License
- **Source**: DataMeet Municipal Spatial Data (`kolkata.geojson`)
- **Verified URL**: `https://raw.githubusercontent.com/datameet/Municipal_Spatial_Data/master/Kolkata/kolkata.geojson`
- **License**: Community DataMeet open repository (verify repository `Readme.md` before commercial redistribution)
- **Raw Size**: `2,802,148 bytes` (~2.8 MB)

## Verified Coverage & Quality Findings
- **Features Retrieved**: `141` (`MultiPolygon: 140`, `Polygon: 1`)
- **Distinct Wards**: `141` (`original_ward_id_column: "WARD"`)
- **Total Area (`EPSG:32645`)**: `186.573 km²`
- **Invalid Geometries Before Repair**: `1` (repaired transparently via `shapely.make_valid`; `0` invalid after repair)
- **Missing / Duplicate Identifiers**: `0` missing, `0` duplicates
- **Caveat**: Legacy KMC wards 1–141; newer administrative boundary expansions (e.g., wards 142–144 in Joka) are not reflected in this snapshot.

## Outputs
- `data/processed/geospatial/wards/kolkata_wards.parquet`
- `data/processed/geospatial/wards/kolkata_wards.geojson`
- `data/processed/geospatial/wards/kolkata_wards_manifest.json`
- `artifacts/reports/geospatial/kolkata_wards_quality_report.json`
- DuckDB view: `v_kolkata_wards`
