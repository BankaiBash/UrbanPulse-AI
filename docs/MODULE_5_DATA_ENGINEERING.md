# Module 5.2 — Flood Geospatial Data Engineering

**Implementation:** `src/urbanpulse/flood/` (`terrain.py`, `data_engineering.py`)  
**CLI Runner:** `scripts/run_m5_2_flood_data_engineering.py`  
**CRS & Resolution:** `EPSG:4326` (~`28.55 m × 30.71 m` Copernicus GLO-30 grid), aligned to `141` KMC wards, `195` H3 Res 7 cells, and `1,365` H3 Res 8 cells.

---

## 1. Derived Hydrological Terrain Rasters (`data/processed/geospatial/flood/`)

Computed from existing `kolkata_copernicus_glo30_clipped.tif` and `kolkata_slope_degrees.tif` without modifying raw inputs:

| Raster | Method | Physical Meaning |
| --- | --- | --- |
| `kolkata_tpi_9x9_m.tif` | `elev - uniform_filter(elev, 9)` | Topographic Position Index (`< 0` = local depression/basin) |
| `kolkata_sink_depth_m.tif` | `grey_closing(elev, 9×9) - elev` | Morphological local depression depth (`>= 0` m) |
| `kolkata_curvature.tif` | Scaled `laplace(elev)` | Surface concavity (`< 0` = water-collecting concave basin) |
| `kolkata_twi_proxy.tif` | Descending-elevation D8 flow accumulation + `ln(a / tan(max(slope, 0.1°)))` | Topographic Wetness Index proxy |

---

## 2. Curated Spatial Feature Tables & DuckDB Views

Saved under `data/curated/flood/` and registered as new DuckDB views without modifying M1–M4 views:
- `kolkata_flood_features_wards` (`141` KMC wards)
- `kolkata_flood_features_h3_res7` (`195` H3 Res 7 cells)
- `kolkata_flood_features_h3_res8` (`1,365` H3 Res 8 cells)

Each table includes zonal terrain statistics (`elevation_*`, `slope_mean_deg`, `tpi_*`, `sink_depth_*`, `curvature_mean`, `twi_*`), 2024 ERA5 city-wide rainfall context (`2,083.4 mm` annual, `max 25.4 mm/h`), and explicit `NULL` columns for missing layers.

---

## 3. Essential Data Blockers & Limitations

- **Unavailable Layers Preserved as `NULL`**: `waterway_length_km`, `road_length_km`, `built_up_fraction`, `water_fraction`, `wetland_fraction`, and `observed_flood_label` are strictly `NULL` (never coerced to `0.0` or fabricated).
- **DSM Surface Bias**: Copernicus GLO-30 is a Digital Surface Model (DSM) including building rooftops and vegetation, not a bare-earth DTM.
- **Uniform Rainfall Context**: 2024 ERA5 is a single ~25 km centroid grid cell (`CITY_CENTROID_ERA5_25KM_UNIFORM`).
