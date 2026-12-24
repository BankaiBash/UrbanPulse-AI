# Module 5 — Urban Flood Susceptibility Mapping: Final Verification & Audit Report

**Status:** **`COMPLETE`** *(Implemented and verified as a transparent terrain-driven `RULE_BASED_INDEX` across Kolkata's 141 KMC wards and H3 Res 7/8 grids; supervised flood classification remains unimplemented because zero observed flood labels exist locally.)*  
**Audit Date:** `2026-12-24`  
**City Scope:** Kolkata, West Bengal, India (`EPSG:4326` / `EPSG:32645`, `186.573 km²`)

---

## 1. Implementation & Sources Summary

- **Sources Used**:
  - `data/raw/geospatial/elevation/kolkata_copernicus_glo30_clipped.tif` & `kolkata_slope_degrees.tif` (`Copernicus DEM GLO-30` DSM, `1,244,160` valid px, `0` nodata)
  - `kolkata_wards` (`141` DataMeet KMC polygons), `kolkata_h3_res7` (`195` cells), `kolkata_h3_res8` (`1,365` cells)
  - `kolkata_weather_hourly` (`8,784` hourly 2024 Open-Meteo ERA5 rows, `2,083.4 mm` annual rainfall, single ~25 km centroid grid)
- **Derived Hydrological Rasters (`src/urbanpulse/flood/terrain.py`)**:
  - `kolkata_tpi_9x9_m.tif` (Topographic Position Index)
  - `kolkata_sink_depth_m.tif` (Morphological depression depth, `mean = 2.111 m`, `max = 23.128 m`)
  - `kolkata_curvature.tif` (Scaled Laplacian curvature)
  - `kolkata_twi_proxy.tif` (D8 Topographic Wetness Index, `mean = 7.6499`, `max = 13.943`)
- **DuckDB Views Registered**: `kolkata_flood_features_{wards,h3_res7,h3_res8}` and `kolkata_flood_susceptibility_{wards,h3_res7,h3_res8}` (without altering M1–M4 views).

---

## 2. Methodology & Independent Evaluation

- **Approach (`src/urbanpulse/flood/susceptibility.py`)**: Transparent 4-factor `RULE_BASED_INDEX` (`inv_elevation: 0.25`, `twi_norm: 0.30`, `inv_slope: 0.20`, `sink_norm: 0.25`) using `5th–95th` percentile robust scaling, explicitly labeled `is_flood_probability = False`.
- **Independent Verification (`src/urbanpulse/flood/evaluation.py`)**:
  - `max_abs_diff_vs_stored = 0.0` across all `141` wards (`mean = 0.4843`), `195` H3 Res 7 cells (`mean = 0.4629`), and `1,365` H3 Res 8 cells (`mean = 0.4640`); `100%` of scores in `[0, 1]` and exact tier match.
  - **Global Ward Factor Shares**: `TWI` `28.02%`, `InvElev` `26.11%`, `InvSlope` `24.55%`, `SinkDepth` `21.32%`.
  - **Weight Sensitivity (141 Wards)**: Spearman `ρ = 0.9994` (`equal_weights`), `0.9901` (`twi_drainage_heavy`), `0.9888` (`elevation_heavy`), `0.8768` (`depression_heavy`).
  - **Spatial Clustering (Moran's I, 141 Wards)**: `elevation_mean_m` `I = 0.7387`, `twi_mean` `I = 0.5861`, `sink_depth_mean_m` `I = 0.5910` (all `p = 0.005`, `CLUSTERED`).

---

## 3. API, Frontend & Automated Quality Gates

- **FastAPI (`/api/v1/flood/*`)**: `7` typed read-only endpoints (`/overview`, `/wards`, `/h3`, `/features`, `/distribution`, `/contributions`, `/methodology`) preserving `NULL` semantics and zero local path exposure.
- **React Dashboard**: [FloodSusceptibility.tsx](file:///c:/Users/ABHIKHYA/OneDrive/Documents/UrbanPulse-AI/frontend/src/pages/FloodSusceptibility.tsx) with epistemic disclaimer banner, Ward/H3 Res 7/H3 Res 8 switcher, tier filter, Leaflet choropleth map, Selected Unit Inspector, Recharts tier/factor charts, and methodology footer.
- **Verification Snapshot**:
  - Backend: `ruff` clean (`All checks passed!`), `mypy` clean (`97` source files), `pip check` clean, `pytest -q` **`170 passed`** (1 upstream `StarletteDeprecationWarning`).
  - Frontend: `tsc --noEmit` clean, `vitest run` **`21 passed (21)`** across `5` files, `vite build` succeeded (`FloodSusceptibility` lazy chunk `15.07 kB`).
  - Live Browser QA (`1440×900` & `390×844`): Verified `141` ward polygons, `195` H3 Res 7 cells, `VERY_HIGH` tier filtering (`6` units), mobile `0` horizontal overflow (`384.8px <= 390px`), M1/M3/M4 regression checks, `0` console errors, `0` page errors, `0` HTTP `>= 400` responses.
  - Repository Hygiene: `.env` confirmed ignored by `.gitignore`; zero secrets or personal machine paths in staged/module source files.

---

## 4. Limitations & Future Work

1. **Missing Layers (`100% NULL`)**: `kolkata_waterways` (preventing HAND calculation), `kolkata_roads`, `ESA WorldCover` imperviousness, and `observed_flood_label` remain unavailable.
2. **DSM Surface Bias**: Copernicus GLO-30 is a Digital Surface Model including rooftop heights rather than a bare-earth DTM.
3. **Not a Calibrated Probability**: Scores represent relative terrain-driven susceptibility (`0–1`), not calibrated flood probability or real-time street inundation forecasts.
4. **Future Extension**: Ingest Geofabrik `eastern-zone-latest.osm.pbf`, ESA WorldCover 10m, and Sentinel-1 SAR flood extents to enable supervised spatial-block-CV modeling.
