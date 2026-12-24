# Module 6 — Road Accident Hotspot Detection: Data Audit & Feasibility Assessment

**Audit Date:** `2026-12-24`  
**Audit Mode:** Read-Only (no existing application code, datasets, or M1–M5 / M4.9 artifacts modified; nothing downloaded)  
**Target City:** Kolkata, West Bengal, India (`EPSG:4326` / `EPSG:32645`, `186.573 km²`)

---

## 1. Conceptual Distinction: Historical Accident Hotspots vs. Relative Road-Risk Estimation

1. **Historical Accident Hotspot Detection (`Option A` target)**: Identifies statistically significant spatial and spatiotemporal concentrations of **actual recorded crashes** (e.g., Kernel Density Estimation, Getis-Ord $G_i^*$, DBSCAN/HDBSCAN, or supervised spatial/temporal risk models evaluated with precision@k / hit-rate against held-out crashes). It requires **geocoded, timestamped historical accident records** and, ideally, road-network/traffic exposure denominators.
2. **Relative Road-Risk / Infrastructure Exposure Analysis (`Option B` fallback)**: Estimates *structural road-environment exposure* from road geometry, functional class, intersection density, speed limits, lighting, and weather conditions when crash labels are absent. It **does not** prove that accidents occurred at a location and **must never** be labeled as observed accident hotspots or calibrated crash probabilities.
3. **Epistemic Rules**:
   - Never fabricate accident records, coordinates, or synthetic crash labels.
   - Never treat traffic congestion (or `METR-LA` Los Angeles highway speeds) as evidence that an accident occurred.
   - Never claim predictive accuracy (ROC-AUC, PR-AUC, hit-rate, precision@k) without genuine held-out accident labels.
   - Distinguish Kolkata (`city_id = kolkata`) strictly from any alternative benchmark city (`BENCHMARK_CITY`).

---

## 2. Dataset Availability Audit (Verified Against Disk & DuckDB Warehouse)

| # | Domain | Actual Path / DuckDB Table | Source & License | Geographic & Temporal Coverage | CRS & Spatial Resolution | Missingness & Data Quality | Suitability for Hotspot Detection |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **1** | **Historical Road Accident Records** | None (`0` files, `0` tables) | — | `0%` (`UNAVAILABLE`) | — | `100%` missing | **None** — zero crash records exist locally. |
| **2** | **Accident Coordinates / Locations** | None (`0` files, `0` tables) | — | `0%` (`UNAVAILABLE`) | — | `100%` missing | **None** — no point coordinates or street-segment crash locations. |
| **3** | **Accident Timestamps & Dates** | None (`0` files, `0` tables) | — | `0%` (`UNAVAILABLE`) | — | `100%` missing | **None** — no diurnal, weekday/weekend, or seasonal crash timing. |
| **4** | **Accident Severity & Casualties** | None (`0` files, `0` tables) | — | `0%` (`UNAVAILABLE`) | — | `100%` missing | **None** — no fatal/injury/property-damage severity labels. |
| **5** | **Road Network Geometry & Classes** | DuckDB: `kolkata_roads` (`0` rows); `kolkata_h3_res7.road_length_km`, `kolkata_h3_res8.road_length_km` | OpenStreetMap via Overpass API (`ODbL`, © OpenStreetMap contributors) | `0` rows (`UNAVAILABLE` — Overpass API timed out in M1.3) | `EPSG:4326` (intended vector linework) | `100%` `NULL` (`195/195` Res7 cells, `1,365/1,365` Res8 cells; `road_data_available = False`) | **Blocked** until OSM roads are ingested from an offline/bulk source (e.g., Geofabrik). |
| **6** | **Traffic Volume or Congestion** | **Kolkata:** None (`0` rows)<br>**Benchmark (M3):** `data/processed/traffic/metr_la/metr_la_observations.parquet`, `metr_la_sensors.parquet`; DuckDB: `metr_la_observations`, `metr_la_sensors` | Caltrans PeMS / DCRNN via Zenodo 5146275 (`CC BY 4.0`) | **Los Angeles County highways, USA** (`207` sensors, `7,091,820` rows, `2012-03-01T08:00:00Z` to `2012-06-28T06:55:00Z`, 5-min intervals) | `EPSG:4326` highway loop detectors (`mph`) | `0` missing rows (`573,020` zero-speed rows preserved) | **Not applicable to Kolkata** (`BENCHMARK_CITY = los_angeles`). Speed/congestion is **not** an accident label. |
| **7** | **Weather & Rainfall Conditions** | `data/processed/kolkata/kolkata_weather_hourly.parquet` (`kolkata_weather_hourly`)<br>`data/processed/weather/kolkata_weather_observations.parquet` (`weather_observations`) | Open-Meteo Historical Weather API / ECMWF ERA5 (`CC BY 4.0`) | Kolkata (`22.5726°N, 88.3639°E` / `22.601°N, 88.318°E`): full-year 2024 (`8,784` h, `2024-01-01` to `2024-12-31`) + Jan 1–30, 2025 (`5,760` long rows / `720` h × `8` params) | `EPSG:4326`, single ~`25 km` ERA5 grid cell, hourly (`Asia/Kolkata`) | `0` nulls in `precipitation`, `rain`, `wind_speed_10m`, `weather_code`, `cloud_cover` | **Contextual covariate only** — zero spatial variation across 141 wards; useless for hotspots without accident timestamps. |
| **8** | **Lighting, Intersections & Road Infrastructure** | None (`0` files, `0` tables) | — | `0%` (`UNAVAILABLE`) | — | `100%` missing | **None** — no street lighting (`lit`), traffic signals, speed limits, or intersection topology ingested. |
| **9** | **Kolkata Ward & H3 Boundaries** | `data/processed/geospatial/wards/kolkata_wards.parquet` (`kolkata_wards`)<br>`data/curated/geospatial/kolkata_h3_res{7,8}.parquet` (`kolkata_h3_res7`, `kolkata_h3_res8`) | DataMeet Municipal Spatial Data (community open repo) + H3 v4 | `141` legacy KMC wards (`186.573 km²`); `195` H3 Res7 (`340` ward intersections); `1,365` H3 Res8 (`815` ward intersections) | `EPSG:4326` / `EPSG:32645` | `0` missing geometries (`1` ward repaired via `make_valid`); H3 road/waterway columns `100%` `NULL` | **Ready as spatial aggregation grid** once accident or road-network layers exist. |

*(Additional non-accident Kolkata layers verified on disk/warehouse: Copernicus DEM GLO-30 `kolkata_elevation` [`1,244,160` px, DSM], M4 `kolkata_air_quality_cams` [`744` h] & OpenAQ [`744` obs / `17` stations], and M5 `kolkata_flood_features_*` / `kolkata_flood_susceptibility_*`. None contain road-accident or road-network data.)*

---

## 3. Official & Public External Data Source Assessment

Per `docs/DATASET_RESEARCH.md` (§8) and `docs/DATASET_FEASIBILITY.md`:

1. **Kolkata Official Accident Data — MoRTH / NCRB (`data.gov.in`)**:
   - **Coverage & Resolution**: India million-plus city annual aggregates (including Kolkata), published under Indian Government Open Data License (GODL; free `data.gov.in` API key for API access).
   - **Limitation**: City/district-level annual totals only (severity counts, broad cause/junction/weather breakdowns). **No latitude/longitude coordinates, no event timestamps, no road segments.** Cannot support spatial hotspot clustering or street-level risk modelling.
2. **Kolkata Police / WB Police**:
   - No public, machine-readable, geocoded crash-point dataset or API is available.
3. **Community / Kaggle "Kolkata Accident" Datasets**:
   - Explicitly rejected as unverified/synthetic. Synthetic or redistributed coordinates must **never** be presented as `REAL_OBSERVED`.
4. **Kolkata Road Network & Infrastructure — OpenStreetMap (Geofabrik Eastern Zone India)**:
   - `eastern-zone-latest.osm.pbf` (`ODbL`, free, no API key). Provides vector road geometries, `highway` classifications, `lanes`, `maxspeed`, `oneway`, `surface`, `traffic_signals`, `lit`, and topological intersections (subject to OSM tag completeness in Kolkata).
5. **Alternative City Benchmarks with Genuine Geocoded Crash Records** (for Option A if benchmark-city modeling is chosen):
   - **NYC Motor Vehicle Collisions – Crashes** (`https://data.cityofnewyork.us/`, NYPD via Socrata, open municipal data, no API key required): Exact `latitude`/`longitude`, minute-level crash date/time, street names, injuries/killed by road user, contributing factors, vehicle types. **Not Kolkata** (`BENCHMARK_CITY`).
   - **UK STATS19 Road Safety Data** (`https://www.data.gov.uk/`, UK DfT, `OGL v3.0`, no API key required): Exact coordinates (OSGR/lat-lon), timestamps, severity, road class, speed limit, light/weather/road-surface conditions. **Not Kolkata** (`BENCHMARK_CITY`).

---

## 4. Feasibility Assessment & Recommendation

### Evaluating Options A, B, and C

- **Option A — Historical Accident Hotspot Detection Using Actual Accident Records**:
  - **For Kolkata: NOT FEASIBLE.** Zero geocoded or timestamped Kolkata crash records exist in the warehouse, and official MoRTH/NCRB open data is aggregated at the annual city level without coordinates. Spatial clustering (KDE, Getis-Ord $G_i^*$, DBSCAN) and supervised crash-risk modelling cannot be performed on Kolkata without fabricating labels.
  - **For an Alternative Benchmark City (NYC or London): FEASIBLE only after ingesting benchmark crash data**, explicitly labeled `BENCHMARK_CITY` (analogous to Module 3 `METR-LA`).
- **Option B — Relative Road-Risk Analysis Using Available Road & Environmental Features**:
  - **NOT FEASIBLE on current warehouse data.** `kolkata_roads` has `0` rows (`100% NULL` across all H3 cells), and lighting/intersection/speed-limit attributes are `100%` missing. Without road geometry, there is no network on which to compute road-risk proxies.
- **Option C — More Data Collection Before Implementation**:
  - **REQUIRED.**

### **Final Recommendation: `C` — More data collection is required before implementation**

**Concrete Next Step (Decision Gate Before M6 Stage 2):**
1. **If Module 6 targets genuine Historical Accident Hotspot Detection (`Option A`)**: Ingest an audited, geocoded public crash dataset for an explicitly labeled **Alternative Benchmark City** — e.g., **NYC Motor Vehicle Collisions** (`data.cityofnewyork.us`) or **UK STATS19** (`data.gov.uk`, Greater London subset) — optionally joined with that city's OSM road network for exposure normalization, while keeping Kolkata clearly separated (at most macro MoRTH/NCRB annual context).
2. **If Module 6 targets Kolkata specifically (`Option B` structural road-risk proxy, NOT accident hotspot detection)**: First ingest **Kolkata OSM road networks & infrastructure** from **Geofabrik `eastern-zone-latest.osm.pbf`** to populate `kolkata_roads`, intersection density, road hierarchy, and available infrastructure tags (`lanes`, `maxspeed`, `lit`, `traffic_signals`), and strictly label any resulting score as a **structural road-exposure index** (`RELATIVE_ROAD_RISK_INDEX`), never as observed accident hotspots or crash probability.
