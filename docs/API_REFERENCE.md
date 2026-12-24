# UrbanPulse AI — API Reference (`v0.1.0`)

Interactive OpenAPI documentation: `http://127.0.0.1:8000/docs`

Total registered routes: **51** (no duplicates).

## System & Configuration
- `GET /api/v1/health` — Returns service name, version, environment, default city, `duckdb_ok`.
- `GET /api/v1/config/cities` — Registered city configs (`kolkata`) and planned benchmark cities.
- `GET /api/v1/config/datasets` — Public dataset metadata and boolean `api_key_configured` (never exposes secrets).

## Ingestion & Observations
- `GET /api/v1/weather/summary`
- `GET /api/v1/weather/observations?parameter=&start_date=&end_date=&offset=&limit=`
- `GET /api/v1/air-quality/summary`
- `GET /api/v1/air-quality/observations?station_id=&pollutant=&start_date=&end_date=&offset=&limit=`
- `GET /api/v1/air-quality/stations`
- `GET /api/v1/air-quality/sensors?station_id=`
- `GET /api/v1/ingestion/runs?limit=`
- `GET /api/v1/ingestion/quality`

## Geospatial
- `GET /api/v1/geospatial/summary`
- `GET /api/v1/geospatial/wards?offset=&limit=` *(GeoJSON FeatureCollection)*
- `GET /api/v1/geospatial/wards/{ward_id}` *(GeoJSON FeatureCollection)*
- `GET /api/v1/geospatial/roads/summary` *(404 until OSM ingested)*
- `GET /api/v1/geospatial/waterways/summary` *(404 until OSM ingested)*
- `GET /api/v1/geospatial/elevation/summary`
- `GET /api/v1/geospatial/h3?resolution=7|8&ward_id=&offset=&limit=` *(GeoJSON FeatureCollection)*
- `GET /api/v1/geospatial/quality`

## Analytical Warehouse
- `GET /api/v1/warehouse/summary`
- `GET /api/v1/warehouse/datasets?availability_status=`
- `GET /api/v1/warehouse/quality`
- `GET /api/v1/warehouse/coverage`
- `GET /api/v1/warehouse/weather/aggregates?granularity=daily|monthly&parameter=&limit=`
- `GET /api/v1/warehouse/air-quality/aggregates?station_id=&pollutant=&limit=`
- `GET /api/v1/warehouse/spatial/aggregates?resolution=7|8&limit=`
- `GET /api/v1/warehouse/lineage`

## Module 1 Pipeline Monitor
- `GET /api/v1/datasets`
- `GET /api/v1/datasets/{dataset_id}/report`
- `GET /api/v1/datasets/{dataset_id}/preview?stage=raw|processed&offset=&limit=`
- `GET /api/v1/datasets/{dataset_id}/coordinates`
- `POST /api/v1/datasets/{dataset_id}/run`
- `POST /api/v1/datasets/{dataset_id}/upload`
- `GET /api/v1/datasets/{dataset_id}/report/download?format=json|csv`

## Module 2 Exploratory Data Intelligence (`/api/v1/eda`, Read-Only & Cached)
- `GET /api/v1/eda/overview?weather_scope=pilot_jan_2025|full_year_2024|cams_jan_2025` — Scope catalog, provenance, unavailable domain disclosures, headline summary, and cache stats.
- `GET /api/v1/eda/univariate?scope=&variable=&bins=20&kde_points=100&start_date=&end_date=` — Descriptive stats, Freedman–Diaconis histogram, KDE, Tukey IQR bounds, and circular wind statistics.
- `GET /api/v1/eda/bivariate?scope=&x_var=&y_var=&max_points=500&start_date=&end_date=` — Pearson r (with Fisher-z 95% CI), Spearman rho, OLS visual line, and deterministically downsampled scatter payload.
- `GET /api/v1/eda/multivariate?scope=&method=pearson|spearman&variables=&include_vif=true&include_pca=true&max_scores=300` — Pairwise correlation matrix, complete-case OLS VIF with intercept, and standardized deterministic PCA.
- `GET /api/v1/eda/temporal?scope=&variable=&granularity=daily|monthly|both&max_lag=48&start_date=&end_date=&daily_offset=0&daily_limit=90` — Timestamp integrity, 24h diurnal cycle (`Asia/Kolkata`), paginated daily & leap-year monthly aggregations, conditional IMD Kolkata seasons (suppressed on Jan 2025 pilots), gap-aware ACF, and weekday/weekend tests.
- `GET /api/v1/eda/geospatial?level=wards|h3_res7|h3_res8&metric=elevation_mean_m&include_morans_i=true&include_resolution_comparison=false&permutations=199&offset=0&limit=50` — Spatial validation, ward Copernicus GLO-30 terrain stats (paginated) or H3 summaries, Global Moran's I permutation test, and spatial correlations with NULL OSM preservation.
- `GET /api/v1/eda/anomalies?scope=&variable=&method=all|consensus|tukey_iqr|z_score|modified_z_mad&iqr_multiplier=1.5&z_threshold=3.0&mad_threshold=3.5&min_consensus_methods=2&start_date=&end_date=&offset=0&limit=50` — Multi-method consensus statistical anomaly detection labeled `"Statistical Anomaly (Inspect)"`.
- `GET /api/v1/eda/hypothesis-tests?weather_scope=full_year_2024|pilot_jan_2025|cams_jan_2025` — Structured exploratory hypothesis test cards (Welch's t, Mann–Whitney U, Kruskal–Wallis, Moran's I) with effect sizes and non-i.i.d. caveats.
- `GET /api/v1/eda/quality-intelligence` — Cross-warehouse data quality report across all 11 datasets preserving NULL scores for unavailable and partially available datasets.

## Module 3 Traffic Forecasting (`/api/v1/traffic`, Read-Only DuckDB & Trusted Models)
- `GET /api/v1/traffic/overview?dataset_id=metr_la` — Traffic benchmark overview, `BENCHMARK_CITY` provenance (`los_angeles`), sensor/observation counts, and availability status.
- `GET /api/v1/traffic/sensors?dataset_id=metr_la&offset=0&limit=50` — Paginated highway loop-detector sensor inventory and coordinates.
- `GET /api/v1/traffic/observations?dataset_id=metr_la&sensor_id=&start_date=&end_date=&offset=0&limit=100` — Paginated historical speed observations (`mph`) for a validated sensor.
- `POST /api/v1/traffic/forecast` — `15`, `30`, or `60`-min speed forecast from checksum-verified local models, explicitly tagged `HISTORICAL_BACKTEST`.
- `GET /api/v1/traffic/models?dataset_id=metr_la` — Availability and `.sha256` integrity status for baseline and advanced models.
- `GET /api/v1/traffic/evaluation?dataset_id=metr_la` — Module 3.6 held-out test evaluation summary, regime slices, and residual statistics.
- `GET /api/v1/traffic/comparison?dataset_id=metr_la&horizon_minutes=` — Cross-model test comparison vs. Persistence & Historical Average with underperformance findings.
- `GET /api/v1/traffic/actual-vs-predicted?dataset_id=metr_la&sensor_id=&horizon_minutes=15&offset=0&limit=100` — Paginated actual-vs-predicted test series for representative sensors.

## Module 5 Flood Susceptibility (`/api/v1/flood`, Read-Only Precomputed Index)
- `GET /api/v1/flood/overview` — Kolkata flood susceptibility overview, `RULE_BASED_INDEX` provenance (`is_flood_probability=false`), coverage, and unavailable-factor disclosures.
- `GET /api/v1/flood/wards?tier=&ward_id=&offset=0&limit=150` — Paginated ward-level susceptibility GeoJSON `FeatureCollection` preserving `NULL` unavailable fields.
- `GET /api/v1/flood/h3?resolution=7|8&tier=&offset=0&limit=500` — Paginated H3 Res 7/8 susceptibility GeoJSON `FeatureCollection`.
- `GET /api/v1/flood/features?level=wards|h3_res7|h3_res8&offset=0&limit=100` — Paginated terrain, rainfall, and `NULL` missing-layer feature values.
- `GET /api/v1/flood/distribution` — Category tier counts and summary stats across wards and H3 grids.
- `GET /api/v1/flood/contributions?ward_id=&offset=0&limit=50` — Exact additive factor contributions per ward and global mean shares.
- `GET /api/v1/flood/methodology` — Weights, normalization, tier thresholds, sensitivity analysis, LOFO stability, spatial discontinuities, and limitations.

## Accident Intelligence (Module 6.6)
- `GET /api/v1/accidents/overview` — Accident intelligence overview (`CASE_C_INSUFFICIENT_DATA`, `0` observations, `141` wards, `1,365` H3 Res 8 cells, missing inputs).
- `GET /api/v1/accidents/coverage` — Geographic coverage percentages, ward area, and CRS metadata (`EPSG:4326` / `EPSG:32645`).
- `GET /api/v1/accidents/records` — Paginated historical accident observations (`0` rows / `UNAVAILABLE` for Kolkata; never fabricated).
- `GET /api/v1/accidents/wards` — Paginated ward-level accident & road-network GeoJSON (`141` KMC wards, optional `ward_id` filter; `NULL` preserved).
- `GET /api/v1/accidents/h3` — Paginated H3-level accident & road-network GeoJSON (`resolution=7` or `8`).
- `GET /api/v1/accidents/hotspots` — Hotspot detection & statistical significance status (`UNAVAILABLE_INSUFFICIENT_DATA` for Kolkata).
- `GET /api/v1/accidents/road-network` — Road-network availability & missingness (`kolkata_roads = 0` rows).
- `GET /api/v1/accidents/temporal` — Temporal accident pattern status (`UNAVAILABLE` when `0` timestamps exist).
- `GET /api/v1/accidents/relationships` — 2024 ERA5 weather-hazard context (`8,784` h) and traffic exclusion (`metr_la` excluded).
- `GET /api/v1/accidents/methodology` — Methodology (`CASE_C_INSUFFICIENT_DATA`), data provenance, required inputs, and hotspot vs. road-risk distinction.
