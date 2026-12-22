# M1.3.4 — H3 Spatial Indexing & Multi-Layer Aggregation

## Strategy
- **Library**: `h3` Python v4 (`polygon_to_cells`, `cell_to_boundary`, `latlng_to_cell`)
- **Resolutions**: **7** (macro city zones) and **8** (neighborhood/corridor analysis)
- **Coordinate Handling**: Cell boundaries stored in `EPSG:4326`; areas and intersected road/waterway lengths computed in **`EPSG:32645` (UTM Zone 45N)**.

## Multi-Ward Intersection Rule
An H3 hexagon **does not always belong to exactly one ward**. UrbanPulse AI computes a **many-to-many spatial overlay** (`gpd.overlay(..., how="intersection")`) and persists:
- `kolkata_h3_res{7,8}_ward_intersections.parquet` (`h3_index`, `ward_id`, `intersection_area_km2`, `cell_overlap_pct`)
- Summary columns on each cell (`ward_count`, `intersecting_wards`)

## Aggregated Attributes per Cell
- `cell_area_km2`
- `ward_count` & `intersecting_wards`
- `road_length_km` (clipped intersection length in `EPSG:32645`)
- `waterway_length_km` (clipped intersection length in `EPSG:32645`)
- `reference_point_count` & `reference_points` (configured Kolkata monitoring points mapped via `latlng_to_cell`)
