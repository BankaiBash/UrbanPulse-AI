# Module 5 — Kolkata Urban Flood Susceptibility Mapping: Data Audit & Feasibility

**Audit Date:** `2026-12-24`  
**Audit Mode:** Read-Only (no code, datasets, or M1–M4.9 artifacts modified; nothing downloaded)  
**Target City:** Kolkata, West Bengal, India (`EPSG:4326` / `EPSG:32645`, `186.573 km²`)

---

## 1. Conceptual Distinction: Spatial Flood Susceptibility vs. Time-Specific Flood Forecasting

- **Spatial Flood Susceptibility Mapping (Module 5 Target)**: Estimates *relative spatial propensity* across KMC wards or H3 cells (`P(waterlogging/flood | terrain, drainage, imperviousness, monsoon climatology)` or a transparent `RULE_BASED_INDEX`). It answers **where** water is physically likely to accumulate given static/quasi-static urban morphology.
- **Time-Specific Flood Forecasting (Out of Scope Without Live Hydro-Telemetry)**: Predicts *when* and *how deep* a specific street will flood during an active storm. This requires real-time rain-gauge networks, KMC stormwater pipe/pumping-station telemetry, and Hooghly tidal stage gauges, none of which are publicly available.
- **Epistemic Rule**: Low elevation alone does **not** prove flooding—especially when elevation comes from a Digital Surface Model (DSM) that includes rooftop heights. Flood labels must never be fabricated from elevation thresholds.

---

## 2. Dataset Availability Audit (Verified Against Warehouse & Disk)

| Domain | Actual Path / DuckDB Table | Source | Coverage | CRS & Resolution | Missingness | Key Limitations |
| --- | --- | --- | --- | --- | --- | --- |
| **1. DEM, Elevation & Slope** | `data/raw/geospatial/elevation/kolkata_copernicus_glo30_clipped.tif`<br>`data/processed/geospatial/elevation/kolkata_slope_degrees.tif`<br>DuckDB: `kolkata_elevation` | Copernicus DEM GLO-30 COG (AWS Open Data, Open License) | `1,152 × 1,080` px (`1,244,160` valid px) across Kolkata bbox | `EPSG:4326` (~`28.55 × 30.71 m`) | `0` nodata pixels (`0.0%`) | **DSM, not bare-earth DTM**: buildings/trees inflate apparent height in dense central wards (e.g. Ward 42 `17.34 m`). Hydrological derivatives (TWI, flow accumulation, sink depth) not yet computed. |
| **2. Rivers, Canals, Drainage & Water** | DuckDB: `kolkata_waterways`, `kolkata_roads` (and columns in `kolkata_h3_res7/8`) | OpenStreetMap (Overpass API, ODbL) | `0` rows (`UNAVAILABLE`) | `EPSG:4326` | `100%` `NULL` (`195/195` Res7, `1365/1365` Res8) | Overpass API timed out in M1.3. Underground KMC stormwater pipe network & pumping states are not public. |
| **3. Historical Rainfall** | `data/processed/kolkata/kolkata_weather_hourly.parquet`<br>`data/processed/weather/kolkata_weather_observations.parquet`<br>DuckDB: `kolkata_weather_hourly`, `weather_observations` | Open-Meteo Historical Weather API (ECMWF ERA5, CC BY 4.0) | Full-year 2024 (`8,784` h, `2,083.4 mm` total, max `25.4 mm/h`, `1,836` wet h) + Jan 1–30, 2025 (`720` h) | `EPSG:4326`, single ~25 km grid cell (`22.601°N, 88.318°E`) | `0` nulls, `0` cadence gaps | Single grid point provides **zero spatial rainfall variation** across Kolkata's 141 wards; 1 year only. |
| **4. Land Cover & Impervious Surfaces** | None (`0` files / `0` tables) | — | `0%` (`UNAVAILABLE`) | — | `100%` missing | No imperviousness, built-up fraction, green space, or wetland mask currently ingested. |
| **5. Historical Flood Events & Inundation** | None (`0` files / `0` tables) | — | `0%` (`UNAVAILABLE`) | — | `100%` missing | No observed waterlogging polygons, incident points, or SAR flood extents exist locally. |
| **6. Ward Boundaries & H3 Grids** | `data/processed/geospatial/wards/kolkata_wards.parquet`<br>`data/curated/geospatial/kolkata_h3_res{7,8}.parquet`<br>DuckDB: `kolkata_wards`, `kolkata_h3_res7`, `kolkata_h3_res8` | DataMeet KMC Wards + H3 v4 | `141` KMC wards (`186.573 km²`), `195` H3 Res7 (`340` ward intersections), `1,365` H3 Res8 (`815` intersections) | `EPSG:4326` / `EPSG:32645` | `0` missing geometries (`1` repaired via `make_valid`) | Legacy 141-ward snapshot; H3 road/waterway lengths remain strictly `NULL`. |

---

## 3. Recommendation

### **Recommendation: `C` — More data is required before implementation**

**Evidence:**
1. **Supervised ML (`Option A`) is not feasible today** because **zero** observed flood labels exist in the warehouse. Training a classifier on elevation thresholds would fabricate circular ground truth.
2. **Even a Transparent Susceptibility Index (`Option B`) is premature on current data alone**: right now, only DSM elevation/slope, ward/H3 boundaries, and single-point 2024 rainfall are available, while **waterways/drainage (`kolkata_waterways`), roads (`kolkata_roads`), and land cover/imperviousness are 100% missing**. Building an index solely from DSM elevation and slope would violate the project's documented rule that elevation alone does not predict flooding.

### Required Next Data Additions (Before M5 Modeling)
1. **Offline OSM Waterways, Water Bodies & Roads**: Download **Geofabrik Eastern Zone India** (`eastern-zone-latest.osm.pbf`, free, ODbL, no API key) to populate `kolkata_waterways`, `kolkata_roads`, and distance-to-canal/river features.
2. **Land Cover / Imperviousness**: Ingest **ESA WorldCover 10m** (v200, CC BY 4.0, free COG access via AWS/ESA, no API key) to compute per-H3-cell built-up/impervious fraction and wetland/water fraction.
3. **Hydrological Terrain Derivatives**: Compute **TWI (Topographic Wetness Index)**, local sink/depression depth, and curvature from the existing `kolkata_copernicus_glo30_clipped.tif` (explicitly flagging DSM building bias).
4. **Observed Flood Labels (Determines Option A vs. Option B)**:
   - Acquire **Sentinel-1 C-band SAR** pre/post-event water/flood extents (e.g., Cyclone Amphan 2020 / Cyclone Yaas 2021 / Sep 2021 Kolkata waterlogging, free Copernicus/AWS access) or an audited open research flood inventory (`INDOFLOODS` / `kolkata-flood-mapping`).
   - If credible spatial flood labels are verified → proceed with **Option A (Supervised ML with spatial block CV)**.
   - If credible ground-truth flood labels remain unavailable → proceed with **Option B (Transparent `RULE_BASED_INDEX`)** combining TWI/slope/sink depth + waterway proximity + ESA WorldCover imperviousness.
