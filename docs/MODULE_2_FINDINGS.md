# Module 2 — Verified Exploratory Data Intelligence Findings (Kolkata)

**City Scope**: Kolkata, West Bengal, India (`EPSG:4326` / `EPSG:32645`, timezone `Asia/Kolkata`)  
**Warehouse**: `data/warehouses/urbanpulse.duckdb` (read-only analytical inspection)  
**Epistemic Standard**: Every figure below is computed directly from verified datasets in the DuckDB warehouse and independently cross-checked against standalone NumPy, Pandas, SciPy, GeoPandas, and Rasterio calculations. Zero values are fabricated or interpolated.

---

## 1. Verified Dataset Inventory & Scope Boundaries

Module 2 strictly separates dataset scopes and never merges distinct time windows or provenance classes:

| Scope ID | Warehouse View | Provenance Class | Temporal / Spatial Coverage | Records | Availability |
| --- | --- | --- | --- | ---: | --- |
| `pilot_jan_2025` | `weather_observations` | `HISTORICAL` | `2025-01-01` to `2025-01-30` IST (30 days, incomplete month `720/744` h) | `5,760` long (`720` timestamps × 8 vars) | `AVAILABLE` |
| `full_year_2024` | `kolkata_weather_hourly` | `HISTORICAL` | `2024-01-01` to `2024-12-31` IST (leap year, 366 days, `12/12` months) | `8,784` hourly rows × 10 vars | `AVAILABLE` |
| `cams_jan_2025` | `kolkata_air_quality_cams` | `MODEL_PREDICTED` | `2025-01-01` to `2025-01-31` IST (31 days, ~45 km global CAMS model) | `744` hourly rows × 9 vars | `AVAILABLE` |
| `wards` | `kolkata_wards` | `REAL_OBSERVED` | 141 legacy KMC polygons (`186.573 km²`), 100% Copernicus GLO-30 DSM | `141` polygons | `AVAILABLE` |
| `h3_res7` | `kolkata_h3_res7` | `REAL_OBSERVED` | H3 Resolution 7 grid (`340` ward intersections), 100% DEM, `NULL` OSM | `195` cells | `PARTIALLY_AVAILABLE` |
| `h3_res8` | `kolkata_h3_res8` | `REAL_OBSERVED` | H3 Resolution 8 grid (`815` ward intersections), 100% DEM, `NULL` OSM | `1,365` cells | `PARTIALLY_AVAILABLE` |
| `air_quality_*` | `air_quality_observations` / `stations` | `REAL_OBSERVED` | OpenAQ API v3 (ground-truth monitors) | `0` | `PENDING_CREDENTIALS` |
| `kolkata_roads` / `waterways` | `kolkata_roads` / `kolkata_waterways` | `REAL_OBSERVED` | OpenStreetMap (ODbL) | `0` | `UNAVAILABLE` |

---

## 2. Univariate & Circular Distribution Findings

- **Dry Winter Pilot (`pilot_jan_2025`, `n = 720` hours, `0` missing)**:
  - `temperature_2m`: mean `19.16 °C`, std `3.86 °C`, skewness `+0.368`, excess kurtosis `-0.881` (mildly right-skewed, platykurtic diurnal bimodal envelope).
  - `precipitation` and `rain`: heavily zero-inflated during dry January winter; KDE is automatically suppressed where distributions are degenerate or near-constant.
  - `wind_direction_10m` (circular statistics, never linear arithmetic mean): circular mean **`351.14°`** (northerly/north-northwesterly winter Gangetic flow) with resultant vector length `R = 0.566` (moderate directional concentration).
- **Full-Year Meteorological Regime (`full_year_2024`, `n = 8,784` hours, `0` missing)**:
  - Captures Kolkata's complete annual thermodynamic range from `10.2 °C` winter lows to `43.9 °C` pre-monsoon heatwave peaks, with `0` duplicate timestamps and `0` missing hourly intervals across all 366 leap-year days.

---

## 3. Bivariate & Multivariate Structure (Correlation, VIF, PCA)

- **Seasonal Shift in Temperature–Humidity Coupling**:
  - In dry January (`pilot_jan_2025`, `n = 720`), `temperature_2m` and `relative_humidity_2m` show a strong negative association: Pearson **`r = -0.8386`** (Fisher-z 95% CI `[-0.8591, -0.8156]`), Spearman **`ρ = -0.8015`**.
  - Across full-year 2024 (`n = 8,784`), the correlation weakens substantially to **`r = -0.4047`** (`ρ = -0.3746`) because the June–September monsoon couples persistently warm air with high moisture (`85.0%` mean RH), offsetting the dry-season diurnal inverse relationship.
  - *Caveat*: Hourly weather series are strongly autocorrelated (non-i.i.d.), so nominal parametric p-values overstate effective degrees of freedom; correlations are descriptive, not causal.
- **Severe Multicollinearity Discovered via VIF & PCA**:
  - **Exact Linear Collinearity (`precipitation == rain`)**: In both ERA5 scopes, Kolkata has zero snowfall, making `precipitation` and `rain` algebraically identical (`PERFECT_COLLINEARITY`, `vif = NULL`, final PCA component variance = `0.0%`). Downstream ML models must drop one of the two variables.
  - **2024 Thermal Cluster**: `apparent_temperature` (`VIF = 444.63`), `temperature_2m` (`VIF = 307.49`), and `dewpoint_2m` (`VIF = 77.48`) exhibit severe multicollinearity; linear/GLM models require regularization or variable pruning.
  - **CAMS January 2025 Aerosol Cluster (`MODEL_PREDICTED`, `n = 744`)**: `pm10` (`VIF = 23,050.21`) and `pm2_5` (`VIF = 22,781.82`, `r = +0.9997`) are nearly collinear in the global ~45 km atmospheric model. Standardized PCA concentrates **`56.89%`** of variance in PC1 and **`20.86%`** in PC2 (`77.75%` cumulative in 2 components).

---

## 4. Temporal Intelligence Findings

- **Diurnal Cycles (`Asia/Kolkata`)**:
  - `pilot_jan_2025` `temperature_2m`: `11.01 °C` mean diurnal amplitude (peak `14:00` IST, trough `04:00` IST).
  - `full_year_2024` `temperature_2m`: `7.60 °C` mean diurnal amplitude (peak `13:00` IST, trough `05:00` IST); `relative_humidity_2m` is strictly anti-phase (`91.14%` mean at `05:00` IST vs. `59.99%` at `13:00` IST).
  - `cams_jan_2025` `pm2_5` (`MODEL_PREDICTED`): pronounced nocturnal boundary-layer inversion cycle, peaking at **`178.43 µg/m³`** at `00:00` IST vs. **`76.69 µg/m³`** at `15:00` IST.
- **IMD Kolkata Meteorological Seasons (`full_year_2024` only; strictly suppressed on January-only scopes)**:
  - **Winter (Dec–Feb)**: coolest (`20.06 °C` mean, `10.2 °C` min).
  - **Pre-Monsoon (Mar–May)**: hottest (`29.05 °C` mean, `43.9 °C` max).
  - **Monsoon (Jun–Sep)**: wettest and most humid (`0.486 mm/h` mean precipitation, `85.00%` mean RH).
  - **Post-Monsoon (Oct–Nov)**: transitional cooling and drying.
  - Non-parametric Kruskal–Wallis confirms strong seasonal heterogeneity: **`H = 4,065.59`** (`temperature_2m`) and **`H = 1,533.42`** (`precipitation`).
- **Temporal Autocorrelation (Gap-Aware ACF, lags 1–48 h)**:
  - `full_year_2024` `temperature_2m`: lag-1h **`+0.9789`**, lag-24h **`+0.9564`**.
  - `pilot_jan_2025` `temperature_2m`: lag-1h **`+0.9283`**, lag-24h **`+0.9302`**.
  - `cams_jan_2025` `pm2_5`: lag-1h **`+0.9645`**, lag-24h **`+0.7202`**.
  - `precipitation`: fast-decaying episodic autocorrelation (lag-1h `+0.4575`), indicating sharply different forecasting dynamics from smooth thermal/aerosol series.
  - *ML Implication*: Random train/test splits would cause severe temporal leakage; Module 3/4 forecasting must use strict chronological expanding/rolling validation.
- **Weekday vs. Weekend Sanity Check**:
  - `full_year_2024` `temperature_2m`: weekend vs. weekday difference `-0.099 °C` (Welch `t = -0.772`, `p = 0.440`, Cohen's `d = -0.018`, rank-biserial `r = +0.0007`) — confirms zero artificial calendar effect in meteorological reanalysis.
  - `cams_jan_2025` `pm2_5` / `no2`: any small nominal p-values correspond to negligible standardized effect sizes (`|d| < 0.17`) under strong hourly autocorrelation and do not support causal weekday emission claims.

---

## 5. Geospatial Exploratory Intelligence Findings

- **Ward Terrain Morphology (`141` KMC Wards, `186.573 km²`, 100% Copernicus GLO-30 Coverage)**:
  - **Lowest-Elevation Wards**: Ward `108` (`3.04 m` mean DSM, `11.94 km²`, bordering East Kolkata Wetlands), Ward `109` (`4.08 m`), and eastern wetland-adjacent Wards `57`, `107`, `58`.
  - **Highest Apparent DSM Wards**: dense historic core wards along the Hooghly natural levee — Ward `42` (`17.34 m`, Burrabazar) and Ward `23` (`16.37 m`).
  - **DSM Urban Canopy Bias Warning**: Ward area correlates negatively with mean elevation (Spearman `ρ = -0.7241`). Because Copernicus GLO-30 is a **Digital Surface Model (DSM)** rather than a bare-earth DTM, compact, densely built central wards include rooftop heights in their surface elevation signal. Module 5 flood susceptibility must explicitly account for DSM building bias.
- **Strong Positive Spatial Autocorrelation (Global Moran's I, 999 permutations, deterministic `seed = 42`)**:
  - KMC Wards (Queen contiguity, `n = 141`): Elevation **`I = +0.7387`** (`z = 14.12`, `p = 0.001`); Slope **`I = +0.6068`**.
  - H3 Resolution 7 (ring-1 neighbors, `n = 195`): Elevation **`I = +0.7362`**.
  - H3 Resolution 8 (ring-1 neighbors, `n = 1,365`): Elevation **`I = +0.7468`** (`z = 46.20`, `p = 0.001`).
  - *ML Implication*: Adjacent spatial units are strongly correlated; spatial ML models (Module 5) must use **spatial block cross-validation** rather than random cell splits.
- **Honest Missingness**: H3 Res 7 (`195` cells) and H3 Res 8 (`1,365` cells) preserve **100% `NULL`** values for `road_length_km` and `waterway_length_km` until OSM extracts are ingested.

---

## 6. Consensus Statistical Anomalies & Extreme Events

Using a conservative three-method consensus protocol (Tukey IQR `1.5×`, Z-score `|z| > 3.0`, Modified Z-score via MAD `|Mz| > 3.5`; requiring `≥ 2` methods), every flagged point is labeled **`"Statistical Anomaly (Inspect)"`** rather than automatically discarded as noise. The consensus detector independently recovers real, documented 2024–2025 Kolkata meteorological extremes:

| Event Context | Scope & Variable | Provenance | Consensus Count | Extreme Timestamp (IST) | Observed Value |
| --- | --- | --- | ---: | --- | ---: |
| **Pre-Monsoon Heatwave** | `full_year_2024` · `temperature_2m` | `HISTORICAL` | `21` (of `223` any-method) | `2024-04-30T13:00:00+05:30` | **`43.9 °C`** |
| **Cyclone Remal Pressure Drop** | `full_year_2024` · `surface_pressure` | `HISTORICAL` | `12` (of `18` any-method) | `2024-05-27T06:00:00+05:30` | **`978.1 hPa`** |
| **Cyclone Remal Gale Peak** | `full_year_2024` · `wind_speed_10m` | `HISTORICAL` | `163` (of `255` any-method) | `2024-05-27T12:00:00+05:30` | **`44.0 km/h`** |
| **Winter Boundary-Layer Inversion Spike** | `cams_jan_2025` · `pm2_5` | `MODEL_PREDICTED` | `13` (of `16` any-method) | `2025-01-25T04:00:00+05:30` | **`363.2 µg/m³`** |

These findings confirm why automated outlier deletion would destroy high-consequence hazard signals needed for future urban risk modeling.
