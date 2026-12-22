# Module 2 — Exploratory Data Intelligence (EDI)
## Stage 2.1: Architecture, Analytical Strategy & Implementation Plan

> **Document Status**: Stage 2.1 Planning & Architecture Specification. No M2.2–M2.9 implementation code or new dependencies have been added yet.

---

## 1. Current Architecture Assessment

Module 1 (`M1.1`–`M1.7`) established a verified, reproducible foundation that Module 2 will extend **in place** without modifying existing ingestion pipelines, duplicating data, or creating a second database:

- **Single Analytical Warehouse**: `data/warehouses/urbanpulse.duckdb` accessed via read-only connections (`backend/app/db/duckdb_client.py`, `read_only=True`) with parameterized queries (`?`).
- **Existing Core Packages (`src/urbanpulse/`)**:
  - `common/`: `CityConfig` (`configs/cities/kolkata.yaml`), structured JSON logger with `run_id` & secret redaction, `DataType` provenance enum (`REAL_OBSERVED`, `HISTORICAL`, `MODEL_PREDICTED`, `SIMULATED`, `BENCHMARK_CITY`).
  - `ingestion/`, `geospatial/`, `warehouse/`: Verified Open-Meteo ERA5 weather, DataMeet KMC wards, Copernicus DEM GLO-30 + slope rasters, H3 Res 7/8 grids with honest `NULL` OSM semantics, `dataset_registry`, `data_quality_results`, `ingestion_runs`, and leak-free feature prep utilities (`src/urbanpulse/warehouse/features.py`).
  - `src/urbanpulse/eda/` directory already exists (currently empty `.gitkeep`), ready for Module 2 analytical engines.
- **Backend (`backend/app/`)**: FastAPI (`34` unique routes across 5 routers), Pydantic v2 schemas, `X-Request-ID` middleware, sanitized global exception handler, `57` passing Pytest tests, `0` Ruff errors, `0` MyPy errors.
- **Frontend (`frontend/`)**: React 18 + TypeScript 5 (strict) + Vite 5 (route-level `React.lazy` + `manualChunks`) + Tailwind CSS 3 + Leaflet (OpenStreetMap tiles) + Recharts + Vitest (`9` passing tests). Existing 6 pages remain untouched; Module 2 adds an `Exploratory Intelligence` section cleanly into the existing navigation rail.

---

## 2. Verified Dataset & Variable Inventory

Queried directly from `data/warehouses/urbanpulse.duckdb`:

| Warehouse Entity | Type | Provenance | Actual Rows / Units | Temporal Coverage | Available Analytical Variables |
| --- | --- | --- | --- | --- | --- |
| `weather_observations` | View (long) | `HISTORICAL` | `5,760` (`720` hrs × 8 vars) | `2025-01-01` → `2025-01-30` (30-day pilot, IST) | `temperature_2m` (°C), `relative_humidity_2m` (%), `precipitation` (mm), `rain` (mm), `wind_speed_10m` (km/h), `wind_direction_10m` (°), `surface_pressure` (hPa), `cloud_cover` (%) |
| `kolkata_weather_hourly` | View (wide) | `HISTORICAL` | `8,784` hourly rows (full year) | `2024-01-01` → `2024-12-31` (leap year 2024, IST) | Above 8 vars + `dewpoint_2m`, `apparent_temperature`, `shortwave_radiation`, `wind_gusts_10m`, `weather_code` |
| `kolkata_air_quality_cams` | View (wide) | `MODEL_PREDICTED` *(~45 km CAMS model, NOT ground sensors)* | `744` hourly rows | `2025-01-01` → `2025-01-31` (IST) | `pm2_5`, `pm10`, `nitrogen_dioxide`, `sulphur_dioxide`, `carbon_monoxide`, `ozone`, `dust`, `european_aqi`, `us_aqi` |
| `kolkata_wards` | View (GeoParquet) | `REAL_OBSERVED` | `141` polygons (`186.573 km²`) | Static legacy KMC wards | `ward_id`, `area_km2`, `was_geometry_repaired`, `bbox_*`, `geometry` (`EPSG:4326` / `EPSG:32645`) |
| `kolkata_elevation` + GeoTIFFs | Table + Rasters | `REAL_OBSERVED` | `1,244,160` valid px (~28.55m × 30.71m) | Static DSM | `kolkata_copernicus_glo30_clipped.tif` (m), `kolkata_slope_degrees.tif` (°) |
| `kolkata_h3_res7` / `res8` | Views (GeoParquet) | `REAL_OBSERVED` (`PARTIALLY_AVAILABLE`) | `195` / `1,365` cells | Static | `cell_area_km2`, `ward_count`, `intersecting_wards`, `elevation_{mean,min,max}_m`, `slope_mean_deg`, `road_length_km` (**NULL**), `waterway_length_km` (**NULL**) |
| `v_kolkata_h3_res{7,8}_wards` | Views (Parquet) | `REAL_OBSERVED` | `340` / `815` intersections | Static | `h3_index`, `ward_id`, `intersection_area_km2`, `cell_overlap_pct` |
| `air_quality_observations` / `stations` | Views (empty) | `REAL_OBSERVED` (`PENDING_CREDENTIALS`) | `0` | None | Unavailable until `OPENAQ_API_KEY` is configured |
| `kolkata_roads` / `waterways` | Views (empty) | `REAL_OBSERVED` (`UNAVAILABLE`) | `0` | None | Unavailable (Overpass timeout in M1.3) |

> **Explicit Separation Rule**: Every Module 2 analysis involving weather **must** accept a `dataset_scope` selector distinguishing:
> - `pilot_jan_2025` (`weather_observations`, 30-day January 2025 winter pilot — **no seasonal claims allowed**), vs.
> - `full_year_2024` (`kolkata_weather_hourly`, 366-day 2024 archive — **legitimate seasonal comparisons** across Winter / Summer / Monsoon / Post-Monsoon).
>
> Likewise, `kolkata_air_quality_cams` is **never** presented as ground-truth OpenAQ observations; ground-truth air quality analyses display an explicit `PENDING_CREDENTIALS` state until `OPENAQ_API_KEY` is configured.

---

## 3. Analytical Capabilities, Methods & Limitations

### A. Univariate Analysis
- **Analytical Question**: What are the central tendencies, spread, shape, tail behavior, and missingness profiles of Kolkata's meteorological variables and spatial elevation/slope distributions?
- **Source Datasets**: `weather_observations` (`pilot_jan_2025`), `kolkata_weather_hourly` (`full_year_2024`), `kolkata_h3_res7`, `kolkata_h3_res8`, `kolkata_wards`.
- **Statistical Methods**: Mean, median, sample std/variance (`ddof=1`), IQR, min/max, percentiles (`p01`, `p05`, `p25`, `p50`, `p75`, `p95`, `p99`), bias-corrected skewness & excess kurtosis (`scipy.stats.skew`, `scipy.stats.kurtosis`), Freedman–Diaconis / fixed-bin histograms + Gaussian KDE curve (when variance > 0), missing count/rate, and circular mean/resultant length for `wind_direction_10m` (since 0° ≡ 360°!).
- **Expected Output**: Per-variable distribution summary JSON, histogram bin arrays, KDE points, and plain-language automated diagnostic interpretation (e.g., *"Precipitation in Jan 2025 is heavily zero-inflated (99%+ zero hours); mean and kurtosis are non-informative without conditional wet-hour analysis"*).
- **Limitations**: `precipitation` and `rain` in dry January 2025 have near-zero variance (max `0.1 mm`); KDE and skewness are suppressed or flagged when >95% of values are identical. Circular wind direction cannot use linear arithmetic mean.

### B. Bivariate Analysis
- **Analytical Question**: How strongly and in what direction do pairs of meteorological variables co-vary (e.g., diurnal temperature vs. relative humidity, pressure vs. rainfall/wind, cloud cover vs. temperature range), and how does ward area relate to elevation/slope variability?
- **Source Datasets**: `weather_observations` (`pilot_jan_2025`), `kolkata_weather_hourly` (`full_year_2024`), `kolkata_h3_res7` / `res8`.
- **Statistical Methods**: Pearson `r` (linear) **paired with** Spearman `ρ` (monotonic/rank-robust for skewed variables like precipitation/wind), two-sided `p`-values, Fisher-z 95% confidence intervals (with effective sample size caveat for autocorrelated hourly series!), and deterministic downsampled scatter payloads (e.g., capped at 1,000 points for UI responsiveness while computing stats on full `n`).
- **Expected Output**: Pairwise stats (`n`, Pearson `r`, Spearman `ρ`, `p`-values, OLS slope/intercept for visual reference only), scatter series, and non-causal interpretation notes.
- **Limitations**: Hourly weather observations exhibit strong **temporal autocorrelation** (`lag-1 r > 0.9` for temperature/pressure), which inflates standard `p`-values; all bivariate outputs explicitly report *"p-values assume i.i.d. observations; hourly series are autocorrelated — treat as exploratory strength indicators, not causal proof."*

### C. Multivariate Analysis
- **Analytical Question**: Which clusters of meteorological variables drive dominant variance modes in Kolkata's atmospheric regime, and is there multicollinearity across candidate ML predictors?
- **Source Datasets**: `weather_observations` (`n=720` timestamps × `7` linear numeric vars, excluding circular `wind_direction_10m` or converting to `wind_u`/`wind_v`), `kolkata_weather_hourly` (`n=8,784` × `11` vars), `kolkata_h3_res8` (`n=1,365` cells across `cell_area_km2`, `ward_count`, `elevation_mean_m`, `elevation_range_m`, `slope_mean_deg`).
- **Statistical Methods**: Full Pearson & Spearman correlation matrices + Variance Inflation Factor (VIF) for multicollinearity screening; **Standardized PCA** (`StandardScaler` → `sklearn.decomposition.PCA`) on complete-case rows (with exact dropped-row count reported; zero silent imputation). Only executed when `n_samples >= 50` and `n_features >= 3` with non-zero variance.
- **Expected Output**: Correlation heatmap matrix, VIF table, PCA explained variance ratio (scree data), component loadings matrix, and 2D PC1/PC2 score sample colored by time-of-day or season.
- **Limitations**: Linear PCA captures orthogonal linear variance only; zero-variance variables in Jan 2025 (e.g., near-constant `precipitation`) are automatically excluded from standardized PCA and explicitly listed in `excluded_features`.

### D. Temporal Analysis & Trend Discovery
- **Analytical Question**: What are Kolkata's diurnal (24-hour) cycles, day-to-day trajectories, weekday vs. weekend differences, and (for the 2024 full-year dataset only) seasonal regimes (Winter, Pre-Monsoon Summer, Monsoon, Post-Monsoon)?
- **Source Datasets**: `weather_observations` (`pilot_jan_2025`, 30 days) and `kolkata_weather_hourly` (`full_year_2024`, 366 days) — strictly labeled and never silently merged!
- **Statistical Methods**:
  - Diurnal profiles (`hour_of_day` 0–23 in `Asia/Kolkata`: mean, median, p10–p90 band).
  - Daily & monthly aggregates (mean, min, max, total precipitation sum).
  - Lag autocorrelation function (ACF lags 1–48h) to quantify persistence and motivate Module 3/4 lag features.
  - Weekday vs. weekend comparison using **Welch's t-test** and non-parametric **Mann–Whitney U test** (reporting effect size + sample sizes — noting weather is physically unaffected by calendars, making this a clean sanity check for spurious calendar effects!).
  - **Seasonal breakdown (restricted strictly to `full_year_2024`)**: IMD-aligned Indian seasons — Winter (Dec–Feb), Pre-Monsoon/Summer (Mar–May), Monsoon (Jun–Sep), Post-Monsoon (Oct–Nov) — plus Kruskal–Wallis H-test across seasons. Automatically disabled with an explicit message when viewing `pilot_jan_2025`.
- **Expected Output**: Diurnal curve JSON, daily/monthly trend series, ACF bars, weekday/weekend test summary, and conditional seasonal table.
- **Limitations**: Single-year (2024) data cannot establish multi-year climate trends; 30-day pilot cannot establish seasonality. Reanalysis ERA5 smooths street-level micro-climate peaks.

### E. Geospatial Exploratory Analysis
- **Analytical Question**: How do elevation and terrain slope vary across Kolkata's 141 KMC wards and 1,365 H3 Res 8 cells, which wards exhibit the lowest surface elevation or highest terrain roughness, and how complete is spatial data coverage?
- **Source Datasets**: `kolkata_wards` (`141`), `kolkata_copernicus_glo30_clipped.tif`, `kolkata_slope_degrees.tif`, `kolkata_h3_res7` (`195`), `kolkata_h3_res8` (`1,365`), `v_kolkata_h3_res{7,8}_wards`.
- **Statistical Methods**:
  - Exact ward-level raster zonal statistics (`rasterio.mask`) over all 141 KMC polygons (`elev_mean_m`, `elev_median_m`, `elev_min_m`, `elev_max_m`, `elev_std_m`, `slope_mean_deg`, `pixel_count`) persisted once into a curated Parquet/DuckDB view (`kolkata_ward_terrain_stats`) so API queries stay sub-50ms.
  - Global spatial autocorrelation diagnostic (**Moran's I** using Queen contiguity / H3 k-ring neighbors computed purely with NumPy/SciPy/H3 — no extra heavy PySAL dependency required!) to quantify whether elevation/slope cluster spatially (directly informing Module 5 spatial block CV!).
  - Multi-ward H3 overlap statistics (`ward_count` distribution, coverage completeness matrix showing elevation = 100%, wards = 100% of KMC legacy area, OSM roads/waterways = 0% `UNAVAILABLE`).
- **Expected Output**: Ward ranking table (lowest/highest mean elevation & slope), interactive choropleth GeoJSON (`kolkata_wards` enriched with terrain stats), H3 Res 7/8 spatial distribution histograms, and Moran's I spatial clustering card.
- **Limitations**: **No ward-level weather measurements exist** (ERA5 is single-point ~25 km grid; never interpolated into fake ward weather!). Copernicus GLO-30 is a **DSM** (buildings & canopy bias apparent ground elevation in dense central wards). Legacy 141 KMC wards exclude newer Joka wards 142–144.

### F. Outlier & Anomaly Exploration
- **Analytical Question**: Which specific timestamps and spatial units exhibit statistically anomalous meteorological or terrain values, and how do IQR, Z-score, and Modified Z-score (MAD) methods compare?
- **Source Datasets**: `weather_observations` (`pilot_jan_2025`), `kolkata_weather_hourly` (`full_year_2024`), `kolkata_h3_res7`/`res8`, `kolkata_ward_terrain_stats`.
- **Statistical Methods**:
  - **Tukey IQR** (`Q1 − 1.5·IQR`, `Q3 + 1.5·IQR`)
  - **Standard Z-score** (`|z| > 3.0`, flagged with normality caveat when `|skewness| > 1.0`)
  - **Robust Modified Z-score (MAD)** (`0.6745 × (x − median) / MAD`, `|M| > 3.5` — resistant to skewed heavy tails)
  - Consensus anomaly list (records flagged by ≥2 methods) with exact timestamp/ward/H3 ID, value, unit, and context.
- **Expected Output**: Per-variable anomaly count comparison table (`IQR` vs `Z-score` vs `MAD`), top anomalous timestamps/cells table, and annotated time-series overlay markers.
- **Limitations**: Statistical outliers in Kolkata weather (e.g., cyclone winds, heavy monsoon downpours, winter cold snaps) or DEM (high-rise towers / bridges / Hooghly river edge) are often **genuine physical phenomena**, not data errors — UI labels them `"Statistical Anomaly (Inspect)"`, never `"Corrupted Data"`.

### G. Data Quality Intelligence
- **Analytical Question**: Across every registered dataset and column, where are the missing values, duplicates, quality flags, temporal gaps, spatial coverage gaps, and provenance boundaries?
- **Source Datasets**: `dataset_registry`, `data_quality_results`, `ingestion_runs`, plus live column-level missingness/flag scans from Parquet/DuckDB views.
- **Statistical Methods**: Variable-level null rate, `data_quality_status` breakdown (`VALID`/`WARNING`/`INVALID`), hourly cadence gap scan, dataset freshness (age since last retrieval), and unified availability matrix (`AVAILABLE` / `PARTIALLY_AVAILABLE` / `PENDING_CREDENTIALS` / `UNAVAILABLE`).
- **Expected Output**: Unified quality intelligence matrix linking directly to provenance & caveats; `NULL` scores remain literal `NULL`.
- **Limitations**: Does not retroactively verify upstream provider calibration (e.g., ERA5 assimilation error or DataMeet digitization accuracy).

### H. Statistical Analysis & Hypothesis Testing
- **Analytical Question**: Are observed group differences (e.g., diurnal peak vs. trough temperature, seasonal rainfall/temperature differences in 2024, weekday vs. weekend sanity check, inner-city vs. peripheral ward DSM elevation) statistically distinguishable from chance?
- **Source Datasets**: `weather_observations`, `kolkata_weather_hourly`, `kolkata_ward_terrain_stats`, `kolkata_h3_res8`.
- **Statistical Methods**:
  - 95% confidence intervals (t-interval for near-normal groups; bootstrap CI option for skewed data).
  - Parametric & non-parametric tests (`scipy.stats`: Welch's t-test, Mann–Whitney U, Kruskal–Wallis H-test, Shapiro–Wilk / D'Agostino normality check for assumption transparency).
  - Explicit effect sizes (Cohen's `d` / rank-biserial `r` / median difference in physical units).
- **Expected Output**: Structured hypothesis-test cards reporting `test_name`, `null_hypothesis`, `sample_sizes`, `statistic`, `p_value`, `effect_size`, `assumptions_checked`, and `plain_language_caveat`.
- **Limitations**: Large hourly `n` makes trivial physical differences yield tiny `p`-values; effect sizes in physical units (°C, %, m) are always prioritized alongside `p`-values, and correlation is never presented as causation.

---

## 4. Proposed Backend Architecture

Extend existing `src/urbanpulse/eda/` and `backend/app/` cleanly without altering M1.1–M1.7 modules:

```text
src/urbanpulse/eda/
├── __init__.py
├── data_loader.py       # Read-only DuckDB loaders with explicit dataset_scope & provenance tags
├── univariate.py        # Summary stats, percentiles, skewness/kurtosis, histograms, KDE, circular wind
├── bivariate.py         # Pearson/Spearman, Fisher-z CIs, downsampled scatter payloads
├── multivariate.py      # Correlation matrices, VIF, standardized PCA with complete-case reporting
├── temporal.py          # Diurnal, daily, monthly, ACF lags, weekday/weekend & 2024 seasonal tests
├── geospatial.py        # Ward terrain zonal stats builder, H3 summaries, H3 Moran's I clustering
├── anomalies.py         # IQR, Z-score, Robust MAD anomaly engine & consensus flagging
├── statistics.py        # Hypothesis test runner (Welch t, Mann-Whitney U, Kruskal-Wallis, CIs)
└── quality_intel.py     # Cross-dataset variable missingness, gap & provenance summary

backend/app/
├── schemas/eda.py       # Typed Pydantic v2 contracts for all EDI responses (preserving NULLs)
├── services/eda_service.py  # Thin orchestration + safe in-memory LRU caching on static reads
└── api/eda.py           # Mounted under /api/v1/eda in backend/app/main.py
```

**Caching & Performance**:
- All DuckDB queries run strictly `read_only=True` with parameterized `?` SQL.
- Ward terrain zonal stats (`141` polygons × Copernicus GLO-30 + slope GeoTIFFs) are precomputed once by a reproducible CLI script (`scripts/build_eda_artifacts.py`) into `data/curated/geospatial/kolkata_ward_terrain_stats.parquet` and registered as DuckDB view `kolkata_ward_terrain_stats`, keeping API latency < 100 ms.

---

## 5. Proposed API Endpoints & Response Schemas

All endpoints live under `/api/v1/eda`, return typed Pydantic v2 models, include a `provenance` block (`dataset_id`, `data_type`, `source`, `temporal_coverage`, `sample_size`, `caveats`), and preserve `null` for unavailable metrics:

| Endpoint | Query Parameters | Purpose |
| --- | --- | --- |
| `GET /api/v1/eda/overview` | `weather_scope=pilot_jan_2025\|full_year_2024` | Available analytical scopes, sample sizes, key automated insights, unavailable-domain notices |
| `GET /api/v1/eda/univariate` | `dataset=weather_pilot\|weather_2024\|h3_res7\|h3_res8\|wards_terrain`, `variable`, `bins=20` | Distribution metrics, quartiles/percentiles, skewness/kurtosis, histogram bins, KDE, missingness |
| `GET /api/v1/eda/bivariate` | `dataset`, `x_var`, `y_var`, `max_points=800` | Pearson `r`, Spearman `ρ`, `p`-values, CIs, OLS reference line, scatter points, autocorrelation caveat |
| `GET /api/v1/eda/multivariate` | `dataset`, `method=pearson\|spearman`, `include_pca=true` | Correlation heatmap matrix, VIF table, PCA scree/loadings/scores, excluded zero-variance list |
| `GET /api/v1/eda/temporal` | `weather_scope=pilot_jan_2025\|full_year_2024`, `variable`, `max_lag=48` | Diurnal 24h profile, daily/monthly trend, ACF lags, weekday vs. weekend test, conditional 2024 seasons |
| `GET /api/v1/eda/geospatial` | `level=wards\|h3_res7\|h3_res8`, `metric=elevation_mean_m\|slope_mean_deg\|area_km2` | Ranked ward/H3 terrain stats, distribution bins, Moran's I spatial autocorrelation, GeoJSON link, DSM caveats |
| `GET /api/v1/eda/anomalies` | `dataset`, `variable`, `limit=50` | IQR / Z-score / Robust MAD counts, consensus anomaly rows, annotated timeline markers |
| `GET /api/v1/eda/hypothesis-tests` | `weather_scope=pilot_jan_2025\|full_year_2024` | Predefined valid statistical tests (diurnal, weekday/weekend, 2024 seasonal, elevation spatial tiers) with effect sizes & assumptions |
| `GET /api/v1/eda/quality-intelligence` | — | Cross-dataset variable missingness, availability matrix, temporal/spatial coverage, honest `NULL` status |

---

## 6. Proposed Frontend Architecture

Reuse the existing light-canvas + dark-navy-rail React 18 / TypeScript / Tailwind / Recharts / Leaflet shell without modifying any existing M1.6 pages:

- Add **1 new top-level navigation item** in `frontend/src/App.tsx`: **`Exploratory Intelligence`** (lazy-loaded via `React.lazy`, keeping initial bundle ~15 KB!).
- Inside `frontend/src/pages/ExploratoryIntelligence.tsx`, provide a clean **tabbed analytical workbench** (all sub-panels modular under `frontend/src/components/eda/`):
  1. **Distributions (Univariate)**: Variable selector, dataset scope badge (`Jan 2025 Pilot` vs. `2024 Full Year` vs. `H3/Wards`), Recharts Histogram + summary stat strip (mean/median/IQR/skew/kurtosis/missing), automated plain-language interpretation card.
  2. **Relationships (Bivariate & Multivariate)**: Recharts Scatter plot (`x` vs. `y`) with Pearson/Spearman/CI badges + autocorrelation caveat; interactive SVG/CSS Correlation Matrix Heatmap; PCA Scree Bar Chart + Loadings Table.
  3. **Temporal Intelligence**: Diurnal 24h ribbon chart (`p10–p90` + mean/median), ACF lag bar chart, weekday vs. weekend hypothesis card, and conditional **Seasonal Comparison** panel (enabled on `2024 Full Year`, honestly disabled with explanation on `Jan 2025 Pilot`).
  4. **Spatial EDI**: Leaflet choropleth switching between **141 KMC Wards (Elevation / Slope)** and **H3 Res 7 / 8**, Moran's I spatial clustering badge, lowest/highest elevation ward leaderboard, and explicit DSM + no-ward-weather disclosure banner.
  5. **Anomalies & Quality**: IQR vs. Z-score vs. Robust MAD comparison chart, inspectable anomalous records table, and cross-dataset quality/availability summary (honest `NULL`s and OpenAQ/OSM notices).
- Add typed methods to `frontend/src/api/client.ts` and interfaces in `frontend/src/types/eda.ts`.

---

## 7. Required Dependencies & Justification

Keep additions strictly minimal and Windows/Python 3.12+ CPU-friendly:

| Package | Target | Justification |
| --- | --- | --- |
| `scipy>=1.13.0,<2.0.0` | Backend (`requirements.txt` & `pyproject.toml`) | Exact statistical functions: `skew`, `kurtosis`, `pearsonr`, `spearmanr`, `ttest_ind`, `mannwhitneyu`, `kruskal`, `gaussian_kde`, `norm`/`t` CIs. |
| `scikit-learn>=1.5.0,<2.0.0` | Backend (`requirements.txt` & `pyproject.toml`) | Standardized `PCA` and `StandardScaler` for M2.3 multivariate analysis (also directly reused in Modules 3–7). |
| *(Deferred)* `statsmodels` | Not added in M2 unless needed | VIF and ACF (1–48 lags) are <15 lines of exact NumPy/SciPy linear algebra — avoiding ~40 MB extra install weight unless formal ARIMA diagnostics are needed in M3/M4. |
| *(No new frontend packages)* | Frontend | Recharts (`BarChart`, `ComposedChart`, `ScatterChart`, `LineChart`), Leaflet, Lucide, and Tailwind already cover every M2 visualization cleanly! |

---

## 8. Detailed Implementation Stages (M2.1–M2.9)

| Stage | Scope | Concrete Deliverables & Exit Verification |
| --- | --- | --- |
| **M2.1** *(Current)* | Architecture, analytical strategy & plan | `docs/MODULE_2_EXPLORATORY_DATA_INTELLIGENCE_PLAN.md` approved by user |
| **M2.2** | EDA engine core & statistical foundations | Install `scipy` & `scikit-learn`; implement `data_loader.py`, `statistics.py`, provenance wrapper; unit tests (`pytest`, `ruff`, `mypy`) |
| **M2.3** | Univariate, bivariate & multivariate analysis | Implement `univariate.py`, `bivariate.py`, `multivariate.py` (circular wind, Pearson/Spearman, VIF, PCA); deterministic unit tests + real Kolkata snapshot checks |
| **M2.4** | Temporal analysis & trend discovery | Implement `temporal.py` (diurnal, ACF, weekday/weekend, conditional 2024 seasons vs. Jan 2025 guard); unit tests |
| **M2.5** | Geospatial exploratory intelligence | Build `scripts/build_eda_artifacts.py` (`kolkata_ward_terrain_stats` over 141 wards × Copernicus GLO-30/slope), implement `geospatial.py` (ward rankings, H3 Moran's I, coverage gaps); unit tests |
| **M2.6** | Outlier, anomaly & data-quality intelligence | Implement `anomalies.py` (IQR, Z-score, Robust MAD) & `quality_intel.py`; unit tests verifying `NULL` preservation & no silent deletion |
| **M2.7** | Backend API integration | Add `backend/app/schemas/eda.py`, `eda_service.py`, `api/eda.py` (`/api/v1/eda/*`), register in `main.py`; integration tests + OpenAPI check |
| **M2.8** | Frontend Exploratory Intelligence dashboard | Add lazy-loaded `ExploratoryIntelligence` page + 5 analytical tabs in `frontend/`, expand Vitest + verify code-split Vite build |
| **M2.9** | End-to-end validation, live QA & documentation | Live browser QA across all 5 EDI tabs + mobile viewport, `docs/MODULE_2_FINDINGS.md` summarizing real verified Kolkata insights, full `ruff`/`mypy`/`pytest`/`typecheck`/`vitest`/`build` sweep |

> **Recommended Adjustment Note**: Kept the exact 9-stage sequence (`M2.1`–`M2.9`) because it cleanly isolates statistical correctness (`M2.2`–`M2.6`) before API exposure (`M2.7`) and UI wiring (`M2.8`), matching the proven cadence of Module 1.

---

## 9. Testing & Validation Strategy

1. **Mathematical Accuracy Tests (`tests/unit/test_m2_*.py`)**: Verify skewness, kurtosis, circular wind mean, Pearson/Spearman, PCA explained variance (`sum ≈ 1.0`), ACF lag-0 = `1.0`, IQR/Z-score/MAD flags, and Moran's I on small deterministic synthetic arrays with analytically known answers.
2. **Data Integrity & Honesty Guards**:
   - Test that seasonal analysis is **refused/flagged unavailable** on `pilot_jan_2025` (30-day window).
   - Test that unavailable datasets (`air_quality_observations`, `kolkata_roads`, `kolkata_waterways`) return `NULL` / `UNAVAILABLE` / `PENDING_CREDENTIALS` — never `0.0` or fabricated correlations.
   - Test zero-variance columns (e.g., all-zero precipitation) do not cause `NaN` crashes in JSON serialization or PCA.
3. **API Integration Tests (`tests/integration/test_m2_eda_api.py`)**: Verify every `/api/v1/eda/*` endpoint against real `urbanpulse.duckdb`, test invalid `variable`/`dataset`/`weather_scope` (`400`/`422`), confirm read-only DB access and zero internal path leaks.
4. **Frontend Vitest & Live Browser QA**: Test every EDI tab's loading, error, empty/unavailable, and data-render states in Vitest, followed by live browser inspection against the running FastAPI + Vite servers.

---

## 10. Expected Module 2 Deliverables & Documentation

- Code: `src/urbanpulse/eda/*.py`, `scripts/build_eda_artifacts.py`, `backend/app/{api,schemas,services}/eda*.py`, `frontend/src/pages/ExploratoryIntelligence.tsx`, `frontend/src/components/eda/*.tsx`.
- Curated Artifact: `data/curated/geospatial/kolkata_ward_terrain_stats.parquet` + DuckDB view `kolkata_ward_terrain_stats`.
- Documentation:
  - `docs/MODULE_2_EXPLORATORY_DATA_INTELLIGENCE_PLAN.md` *(this document)*
  - `docs/MODULE_2_STATISTICAL_METHODS.md`
  - `docs/MODULE_2_FINDINGS.md` *(real verified Kolkata findings with sample sizes & caveats)*
  - `docs/API_REFERENCE.md` updated with `/api/v1/eda/*` contracts
