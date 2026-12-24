# Module 5.3 — Exploratory Spatial Analysis (Kolkata Flood Susceptibility)

**Runner:** `scripts/run_m5_3_flood_eda.py`  
**Module:** `src/urbanpulse/flood/exploratory.py`  
**Report Artifact:** `artifacts/reports/flood/m5_3_eda_report.json`  
**SVG Figures:** `artifacts/reports/flood/figures/` (`kolkata_ward_twi_choropleth.svg`, `kolkata_ward_sink_depth_choropleth.svg`, `kolkata_2024_monthly_rainfall.svg`)

---

## 1. Source Traceability & Hydrological Computability

- **Terrain & Spatial Units**: Derived from `data/curated/flood/kolkata_flood_features_{wards,h3_res7,h3_res8}.parquet` (Copernicus GLO-30 DSM + DataMeet 141 KMC Wards + H3 v4).
- **Rainfall**: Derived from `data/processed/kolkata/kolkata_weather_hourly.parquet` (Open-Meteo ERA5 2024, `8,784` hourly rows).
- **HAND vs. D8 TWI**:
  - **D8 TWI Proxy (`twi_mean`, `twi_max`)**: Computed from the Copernicus DEM (with explicit DSM building-height caveat).
  - **Height Above Nearest Drainage (HAND)**: **Not computed (`hand_computed = false`)** because `kolkata_waterways` is `UNAVAILABLE` (`100% NULL`). Computing HAND without a verified drainage network would produce fabricated results.

---

## 2. Key Exploratory Findings & Missing-Data Audit

- **Missing-Data Semantics**: `waterway_length_km`, `road_length_km`, `built_up_fraction`, `water_fraction`, `wetland_fraction`, and `observed_flood_label` are **`100% NULL`** across all `141` wards, `195` H3 Res 7 cells, and `1,365` H3 Res 8 cells — strictly distinguished from `0.0`.
- **Spatial Clustering (Global Moran's I, Queen Contiguity)**: Terrain elevation, D8 TWI, and sink depth are evaluated for spatial clustering across the 141 KMC wards; adjacent wards are strongly spatially autocorrelated, confirming that any future ML validation must use **spatial block CV** rather than random splits.
- **Rainfall Seasonality (2024 ERA5)**: Captures Kolkata's sharp monsoon concentration (Jun–Sep vs. dry Winter Dec–Feb) on a single ~25 km centroid cell (`CITY_CENTROID_ERA5_25KM_UNIFORM`).
- **Causal Discipline**: All spatial correlations (`area_km2` vs `elevation_mean_m`, `slope_mean_deg` vs `twi_mean`, etc.) are descriptive only and do not imply observed flooding without ground-truth inundation labels.
