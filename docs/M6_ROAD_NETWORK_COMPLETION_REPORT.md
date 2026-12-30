# M6 Completion Report — Real Kolkata Road Network Acquisition & `CASE_B_RELATIVE_ROAD_RISK`

**Completion Date:** `2026-12-24`  
**Selected Modelling Case:** **`CASE_B_RELATIVE_ROAD_RISK`** *(Structural Road Exposure — NOT Observed Accident Hotspot Detection)*  
**`CASE_A_HOTSPOT_DETECTION` Status:** **`BLOCKED`** *(0 geocoded Kolkata accident records)*

---

## 1. Real Kolkata Road-Network Acquisition (`src/urbanpulse/accidents/road_network.py`)

- **Source & Attribution**: Geofabrik Eastern Zone India (`https://download.geofabrik.de/asia/india/eastern-zone-latest.osm.pbf`), `ODbL` (`© OpenStreetMap contributors`).
- **Resumable, Checksum-Verified Download**:
  - Downloaded `248,644,872` bytes (~`237.1 MiB`) using HTTP `Range` resumable streaming to `data/raw/geospatial/osm/eastern-zone-latest.osm.pbf`.
  - Upstream MD5 verified (`md5_verified = True`).
- **Streaming Extraction & 141-Ward Clipping**:
  - Stream-filtered `lines` layer via GDAL/`pyogrio` OSM driver to Kolkata bbox (`88.20, 22.40, 88.50, 22.72`): `96,549` raw bbox segments (`0` duplicates removed).
  - Clipped strictly to the dissolved `141` KMC municipal wards (`186.573 km²`, `EPSG:4326` / `EPSG:32645`), yielding **`33,881` road segments (`4,125.424 km`)** registered as DuckDB view `kolkata_roads` (`kolkata_roads.parquet`).
  - **Highway Class Breakdown**: `residential` (`22,627`), `service` (`7,001`), `living_street` (`1,197`), `secondary` (`951`), `primary` (`910`), `tertiary` (`880`), `trunk` (`102`), `unclassified` (`78`), `secondary_link` (`31`), `primary_link` (`29`), `tertiary_link` (`27`), `motorway` (`21`), `motorway_link` (`17`), `trunk_link` (`10`).
  - **Attribute Completeness (Missing Preserved Strictly as `NULL`)**: `name` (`11.95%`), `access` (`10.62%`), `oneway` (`7.23%`), `maxspeed` (`4.70%`), `surface` (`4.13%`), `lanes` (`1.55%`), `bridge` (`1.05%`), `lit` (`0.29%`), `tunnel` (`0.08%`).

---

## 2. `CASE_B_RELATIVE_ROAD_RISK` Structural Exposure Assessment

- **Re-Executed Pipelines**: `M6.2` (`141` wards, `195` H3 Res 7, `1,365` H3 Res 8), `M6.3` EDA, `M6.4` Modelling (`CASE_B_RELATIVE_ROAD_RISK`), and `M6.5` Evaluation (`null_semantics_verified = True`).
- **Methodology**: Weighted min-max normalized index (`0.35 * road_density_km_per_km2 + 0.35 * arterial_share + 0.30 * intersection_density_per_km2`), output type strictly tagged **`RELATIVE_ROAD_EXPOSURE_NOT_ACCIDENT_HOTSPOT`**.
- **Strict Non-Fabrication**: `kolkata_accident_observations` remains **`0` rows**, `hotspot_z_score` remains **`100% NULL`** across all `141` wards and `1,365` H3 Res 8 cells, and `supervised_model_evaluation` remains `NOT_APPLICABLE_NO_LABELS`.

---

## 3. Verification Summary

- **Backend**: `ruff check` (`All checks passed!`), `mypy` (`0` issues across `108` source files), `pip check` (`No broken requirements found.`), full `pytest -q` (`191 passed`).
- **Frontend**: `vitest run` (`6` files, `23` passed), `tsc --noEmit` (`0` errors), `vite build` (exit `0`), and live browser QA (`1440×900` & `390×844`).
