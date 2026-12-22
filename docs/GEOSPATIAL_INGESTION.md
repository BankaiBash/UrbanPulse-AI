# M1.3 — Geospatial Data Engineering Overview

## Purpose
Establishes reproducible, provenance-tracked geospatial datasets for **Kolkata, West Bengal, India**, stored as **GeoParquet** and **GeoJSON** with DuckDB catalog views (and automatic GeoPandas/Shapely fallback when DuckDB `spatial` is not installed).

## Coordinate Reference System (CRS) Strategy
- **Storage & Web Interchange**: `EPSG:4326` (WGS 84 lat/lon)
- **Metric Computation (area, length, intersections)**: `EPSG:32645` (WGS 84 / UTM Zone 45N — configured in `configs/cities/kolkata.yaml`)

## Directory Layout
- Raw: `data/raw/geospatial/{wards,osm,elevation}/`
- Processed: `data/processed/geospatial/{wards,roads,waterways,elevation}/`
- Curated: `data/curated/geospatial/`
- Quality Reports: `artifacts/reports/geospatial/`

## DuckDB Spatial Note
`register_duckdb_geo_view()` attempts `LOAD spatial;`. When the DuckDB `spatial` extension is not installed locally, views are still registered directly over GeoParquet using standard DuckDB reads, and spatial computations run safely via **GeoPandas + Shapely**.
