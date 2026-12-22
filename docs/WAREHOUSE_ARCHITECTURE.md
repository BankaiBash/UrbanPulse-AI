# M1.4 — Analytical Warehouse Architecture

## Single Analytical Database
All unified tables and views reside in the existing DuckDB database:
`data/warehouses/urbanpulse.duckdb`

## Entities Registered
- **Views over Parquet**: `weather_observations`, `air_quality_observations` (typed empty schema until `OPENAQ_API_KEY` set), `air_quality_stations`, `kolkata_wards`, `kolkata_roads` (typed empty schema until OSM ingested), `kolkata_waterways`, `kolkata_h3_res7`, `kolkata_h3_res8`.
- **Materialized Metadata Tables**: `kolkata_elevation`, `dataset_registry`, `ingestion_runs`, `data_quality_results`.

## Missing-Data Policy
Unavailable datasets are **never** filled with `0.0` or synthetic rows. H3 cells store `NULL` for `road_length_km` and `waterway_length_km` alongside explicit `road_data_available = false` and `waterway_data_available = false` flags.
