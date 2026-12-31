# UrbanPulse AI — Final Data & Model Inventory (Independently Verified)

All counts below were queried directly against `data/warehouses/urbanpulse.duckdb`, `artifacts/models/`, and `scripts/mlops_registry.py verify --all` on `2026-12-31`.

---

## 1. Storage Footprint Summary

| Directory | Measured Size | Git Policy | Purpose |
| --- | ---: | --- | --- |
| `data/warehouses/` | `3.26 MB` | Gitignored | `urbanpulse.duckdb` metadata tables & 53 analytical views |
| `data/curated/` | `710.50 MB` | Gitignored | Clean Parquet/GeoParquet analytical datasets & feature matrices |
| `artifacts/models/` | `101.76 MB` | Gitignored | `108` serialized `.joblib` models + `.sha256` sidecars + registries |
| `artifacts/reports/` | `3.32 MB` | Gitignored | Reproducible JSON evaluation, EDA, XAI, and validation manifests |
| **Total Persistent State** | **~818.84 MB** | **Mounted `:ro` in prod** | Fits on a `2 GB`–`5 GB` persistent volume |

---

## 2. Live DuckDB Warehouse Inventory (`61` Objects: `8` Base Tables, `53` Views)

### Core Datasets & Verified Row Counts

| Domain / Module | DuckDB View / Table | Rows | Provenance / Scope | Key Limitations |
| --- | --- | ---: | --- | --- |
| **Kolkata Weather (M1–M2)** | `kolkata_weather_hourly` | `8,784` | `HISTORICAL` (Open-Meteo ERA5, 2024 leap year) | ~25 km gridded centroid, not ward-level |
| **Kolkata Weather Pilot (M1.2)** | `v_weather_observations` | `5,760` | `HISTORICAL` (Jan 1–30, 2025, 8 variables) | 30-day pilot window |
| **Kolkata AQ CAMS (M1/M4)** | `kolkata_air_quality_cams` | `744` | `MODEL_PREDICTED` (ECMWF CAMS, Jan 2025) | ~45 km model grid; 1-month window |
| **Kolkata AQ OpenAQ (M4.9)** | `v_air_quality_observations` | `52,303` | `REAL_OBSERVED` (OpenAQ v3, 17 stations / 164 sensors) | 13 active stations in Mar 2025; station 8172 in Jan 2025 |
| **M4.9 Ground-Truth Pairs** | `kolkata_m4_9_ground_truth_matched` | `51,606` | Paired OpenAQ vs CAMS (6 pollutants in µg/m³) | Captures ~45 km grid-vs-point spatial bias |
| **Kolkata Geospatial (M1.3/M5)** | `kolkata_wards` / `kolkata_h3_res7` / `kolkata_h3_res8` | `141` / `195` / `1,365` | `REAL_OBSERVED` (DataMeet wards, Copernicus GLO-30 DEM, H3 v4) | Legacy 141-ward map; DSM surface height; `kolkata_waterways` = `0` |
| **Kolkata Roads (M6)** | `kolkata_roads` | `33,881` | `REAL_OBSERVED` (Geofabrik Eastern Zone OSM, `4,125.4 km`, ODbL) | `kolkata_accident_observations` = **`0` rows** (`CASE_A BLOCKED`) |
| **Kolkata Transit (M7)** | `kolkata_transit_stops` | `733` | `REAL_OBSERVED` (WBTC GTFS static stops across 141 wards) | Static topology only; **0 ridership records** |
| **Traffic Benchmark (M3)** | `metr_la_observations` (`metr_la_sensors`) | `7,091,820` (`207`) | `BENCHMARK_CITY` (Los Angeles METR-LA 2012, Zenodo 5146275) | LA highway benchmark, not Kolkata |
| **Transit Benchmark (M7–M8)** | `nyc_mta_hourly_ridership` (`nyc_weather_hourly`) | `3,679,805` (`8,759`) | `BENCHMARK_CITY` (NYC MTA 386-station cohort + ERA5) | `2026-11-01T05:00Z` collapsed upstream (`DST_FALLBACK_UPSTREAM_COLLAPSED`) |
| **Metadata Tables (M1)** | `dataset_registry`, `data_quality_results`, `ingestion_runs`, `kolkata_elevation`, `traffic_*` | `8` base tables | Warehouse lineage & quality audit metadata | Legacy `air_quality_observations` (`0` rows) superseded by `v_air_quality_observations` |

---

## 3. Model & Analytical Index Inventory (`108` `.joblib` Models · `111/111` Registry Checksums `OK`)

| Module | Domain & City | Models / Method | Horizons | Integrity & Validation Status | Honest Limitations |
| --- | --- | --- | --- | --- | --- |
| **M3** | Traffic Speed (`METR-LA`, LA) | Persistence, Historical Avg, Ridge, RandomForest, HistGradientBoosting | `15m`, `30m`, `60m` | Chronological 70/15/15 split; SHA-256 sidecars verified in M11.3 registry | Historical 2012 LA backtest only |
| **M4** | Air Quality (`Kolkata CAMS`) | Persistence, Historical Avg, Seasonal Naive, Ridge, RF, HistGB (`6` pollutants) | `1h`, `3h`, `6h`, `12h` | Chronological split; M4.9 validated against 13 OpenAQ stations | Advanced ML underperformed baselines on 21/24 tasks (small 744h archive); `24h` disabled |
| **M5** | Flood Susceptibility (`Kolkata`) | Transparent `RULE_BASED_INDEX` (elevation, slope, TWI) | Spatial (no time) | Sensitivity & stability audited (`M5.5`) | **Not a flood probability**; no historical inundation labels or waterways |
| **M6** | Road Exposure (`Kolkata`) | `CASE_B_RELATIVE_ROAD_RISK` (OSM road hierarchy & density) | Spatial (no time) | Audited (`M6.5`, `M6.8`) | **Structural exposure only, not accident hotspots** (`0` accident records) |
| **M7–M8** | Transit Demand (`NYC MTA`) | HistGradientBoosting (`1h`–`12h`), RandomForest (`24h`) + Saabas XAI & Validation Permutation Importance | `1h`, `3h`, `6h`, `12h`, `24h` | Chronological split; SHA-256 verified; `M7.4`, `M7.5`, `M8.4`, `M8.6` audited (`FROZEN`) | NYC benchmark only; pooled $R^2$ (`0.947–0.978`) reflects cross-station scale; Saabas is non-causal |
| **M9** | What-If Scenarios | Non-causal sensitivity wrapper over M3, M4, M7 + M8 XAI & train-only OOD bounds | Domain-specific | `M9.5` audited | `MODEL_BASED_SENSITIVITY_ESTIMATE` only; never causal inference |
| **M10** | Urban Intelligence Assistant | Lexical TF-IDF/BM25 RAG + Deterministic Router + 14 Read-Only Tools | Interactive Q&A | `36/36` benchmark cases passed (`0.0` deterministic hallucination) | Offline deterministic default; external Tier 2 LLMs un-evaluated live |
