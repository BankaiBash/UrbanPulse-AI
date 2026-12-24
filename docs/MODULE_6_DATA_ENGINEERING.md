# Module 6.2 — Accident and Road-Network Data Engineering

**Module:** `src/urbanpulse/accidents/`  
**CLI Entry Point:** `scripts/run_m6_2_accident_data_engineering.py`  
**Audit Reference:** [MODULE_6_DATA_AUDIT.md](MODULE_6_DATA_AUDIT.md)

---

## 1. Design Principles & Epistemic Safeguards

- **Zero Fabricated Accident Records**: Because no geocoded, timestamped Kolkata accident dataset exists locally or in official open portals (MoRTH/NCRB provides annual city-level totals only), `kolkata_accident_observations` is persisted with **`0` rows** (`availability_status = "UNAVAILABLE"`).
- **Strict `NULL` Semantics for Missing Inputs**: Missing road-network metrics (`kolkata_roads` has `0` rows due to Overpass API timeout in M1.3) and missing accident counts remain strictly `NULL` (`None`/`NaN`), never converted to `0.0`.
- **Benchmark Exclusion**: Module 3 `metr_la` (`city_id = los_angeles`, 2012 California highway speed) is explicitly excluded from Kolkata joins because it is out-of-city and highway speed/congestion is not an accident label.
- **Preservation of Existing Modules**: M1–M5 tables, views, and datasets remain untouched.

---

## 2. Implemented Pipeline Components

1. **`src/urbanpulse/accidents/ingestion.py`**:
   - Canonical typed schema (`ACCIDENT_SCHEMA_COLUMNS`) supporting CSV/Parquet ingestion when genuine records are supplied.
   - `standardize_accident_timestamps`: converts timestamps to `UTC` and `Asia/Kolkata`, explicitly flagging `is_missing_timestamp` and `is_invalid_timestamp`.
   - `validate_accident_coordinates`: enforces `EPSG:4326`, detects `(0.0, 0.0)` sentinels (`is_missing_coord`), and flags out-of-bounds points (`is_out_of_bounds`) against Kolkata bounds (`88.20–88.50°E`, `22.40–22.72°N`).
   - `deduplicate_accident_records`: deterministic deduplication by `accident_id` (first occurrence) and `(timestamp_utc, round(latitude, 5), round(longitude, 5), severity)`.
2. **`src/urbanpulse/accidents/spatial_mapping.py`**:
   - `map_accidents_to_wards_and_h3`: spatial join (`EPSG:4326`) to KMC `ward_id` and H3 Res 7 / Res 8 cell assignment (`h3.latlng_to_cell`).
   - `compute_road_network_metrics`: projects to `EPSG:32645` (UTM 45N) to compute `road_length_km`, `road_density_km_per_km2`, `arterial_road_length_km`, `intersection_count` (degree $\ge 3$ endpoints), and `intersection_density_per_km2` when `kolkata_roads` is populated; preserves `NULL` when empty.
   - `align_weather_context`: left-joins hourly `kolkata_weather_hourly` (ERA5 2024) on `Asia/Kolkata` hour floor only for valid timestamps.
3. **`src/urbanpulse/accidents/data_engineering.py`**:
   - Orchestrates `run_m6_data_engineering()`, writes curated GeoParquet/GeoJSON + SHA-256 manifest (`data/curated/accidents/manifest.json`) and quality report (`artifacts/reports/accidents/m6_2_data_engineering_report.json`), and registers four dedicated DuckDB views:
     - `kolkata_accident_observations` (`0` rows — `UNAVAILABLE`)
     - `kolkata_accident_ward_summary` (`141` rows — KMC wards)
     - `kolkata_accident_h3_res7` (`195` rows — H3 Res 7)
     - `kolkata_accident_h3_res8` (`1,365` rows — H3 Res 8)

---

## 3. Reproducible Execution

```powershell
.\.venv\Scripts\python.exe scripts\run_m6_2_accident_data_engineering.py
```

---

## 4. Missing Inputs Clearly Identified

1. `historical_road_accidents` (`UNAVAILABLE` — zero geocoded Kolkata crash records)
2. `kolkata_roads` (`UNAVAILABLE` — `0` rows; requires Geofabrik `eastern-zone-latest.osm.pbf`)
3. `lighting_and_signal_infrastructure` (`UNAVAILABLE` — no street-light or signal layer ingested)
4. `kolkata_traffic_volume` (`UNAVAILABLE` — no Kolkata traffic volume/speed dataset; `metr_la` excluded)
