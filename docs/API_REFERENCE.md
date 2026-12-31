# UrbanPulse AI — API Reference (`v0.1.0`)

Interactive OpenAPI documentation: `http://127.0.0.1:8000/docs` *(automatically disabled in `URBANPULSE_ENV=production` unless `URBANPULSE_ENABLE_DOCS=true`)*

Total registered route decorators: **97** across 13 routers (no duplicates).

## System & Configuration
- `GET /api/v1/health` — Liveness probe returning service name, version, environment, default city, `duckdb_ok`.
- `GET /api/v1/ready` — Readiness probe validating DuckDB connectivity, optional model suites (`traffic`, `air_quality`, `transit`), optional curated datasets, LLM readiness, and non-sensitive production config warnings (`200 ready` / `200 degraded` / `503 not_ready`).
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
- `GET /api/v1/geospatial/roads/summary` *(200 with Geofabrik Kolkata roads: 33,881 segments / 4,125.424 km)*
- `GET /api/v1/geospatial/waterways/summary` *(404 until OSM waterways ingested)*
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
- `POST /api/v1/datasets/{dataset_id}/run` *(requires `X-Admin-API-Key` when `URBANPULSE_ADMIN_API_KEY` is configured; fails closed `403` in production if unset)*
- `POST /api/v1/datasets/{dataset_id}/upload` *(requires `X-Admin-API-Key` in production / when configured; 25 MB cap)*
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

## Module 4 Air Quality Forecasting (`/api/v1/aq-forecast`, 10 endpoints)
- `GET /api/v1/aq-forecast/overview` — Kolkata air-quality forecasting overview and coverage.
- `GET /api/v1/aq-forecast/pollutants` — Supported pollutants (`pm25`, `pm10`, `no2`, `so2`, `co`, `o3`) and horizons (`1h, 3h, 6h, 12h`).
- `GET /api/v1/aq-forecast/stations` — Available CAMS grid / station metadata.
- `GET /api/v1/aq-forecast/observations?pollutant=&station_id=&start_date=&end_date=&offset=&limit=` — Historical observations.
- `POST /api/v1/aq-forecast/forecast` — Backtest forecast with validation-calibrated 80% conformal interval.
- `GET /api/v1/aq-forecast/actual-vs-predicted?pollutant=&horizon_hours=&offset=&limit=` — Held-out test actual-vs-predicted series.
- `GET /api/v1/aq-forecast/evaluation` — Model comparison and evaluation metrics.
- `GET /api/v1/aq-forecast/explainability?pollutant=&horizon_hours=` — Top feature importances for AQ models.
- `GET /api/v1/aq-forecast/metadata` — Data provenance and model metadata.
- `GET /api/v1/aq-forecast/ground-truth?station_id=&pollutant=&limit=` — M4.9 OpenAQ v3 (`REAL_OBSERVED`) vs CAMS (`MODEL_PREDICTED`) validation (`13` active stations, `6` pollutants, `73` evaluated pairs).

## Module 5 Flood Susceptibility (`/api/v1/flood`, Read-Only Precomputed Index)
- `GET /api/v1/flood/overview` — Kolkata flood susceptibility overview, `RULE_BASED_INDEX` provenance (`is_flood_probability=false`), coverage, and unavailable-factor disclosures.
- `GET /api/v1/flood/wards?tier=&ward_id=&offset=0&limit=150` — Paginated ward-level susceptibility GeoJSON `FeatureCollection` preserving `NULL` unavailable fields.
- `GET /api/v1/flood/h3?resolution=7|8&tier=&offset=0&limit=500` — Paginated H3 Res 7/8 susceptibility GeoJSON `FeatureCollection`.
- `GET /api/v1/flood/features?level=wards|h3_res7|h3_res8&offset=0&limit=100` — Paginated terrain, rainfall, and `NULL` missing-layer feature values.
- `GET /api/v1/flood/distribution` — Category tier counts and summary stats across wards and H3 grids.
- `GET /api/v1/flood/contributions?ward_id=&offset=0&limit=50` — Exact additive factor contributions per ward and global mean shares.
- `GET /api/v1/flood/methodology` — Weights, normalization, tier thresholds, sensitivity analysis, LOFO stability, spatial discontinuities, and limitations.

## Accident Intelligence (Module 6.6 — `CASE_B_RELATIVE_ROAD_RISK` / `CASE_A` `BLOCKED`)
- `GET /api/v1/accidents/overview` — Accident intelligence overview (`CASE_B_RELATIVE_ROAD_RISK`, `0` accident observations, `33,881` OSM road segments, `141` wards, `1,365` H3 Res 8 cells).
- `GET /api/v1/accidents/coverage` — Geographic coverage percentages, ward area, and CRS metadata (`EPSG:4326` / `EPSG:32645`).
- `GET /api/v1/accidents/records` — Paginated historical accident observations (`0` rows / `UNAVAILABLE` for Kolkata; never fabricated).
- `GET /api/v1/accidents/wards` — Paginated ward-level road-exposure & accident GeoJSON (`141` KMC wards, optional `ward_id` filter; accident scores `NULL`).
- `GET /api/v1/accidents/h3` — Paginated H3-level road-exposure & accident GeoJSON (`resolution=7` or `8`).
- `GET /api/v1/accidents/hotspots` — Hotspot detection & statistical significance status (`UNAVAILABLE_INSUFFICIENT_DATA` for Kolkata).
- `GET /api/v1/accidents/road-network` — Geofabrik OSM road-network summary & attribute completeness (`kolkata_roads = 33,881` segments, `4,125.424 km`).
- `GET /api/v1/accidents/temporal` — Temporal accident pattern status (`UNAVAILABLE` when `0` timestamps exist).
- `GET /api/v1/accidents/relationships` — 2024 ERA5 weather-hazard context (`8,784` h) and traffic exclusion (`metr_la` excluded).
- `GET /api/v1/accidents/methodology` — Methodology (`CASE_B_RELATIVE_ROAD_RISK`), `RELATIVE_ROAD_EXPOSURE_NOT_ACCIDENT_HOTSPOT`, provenance, and hotspot vs. road-risk distinction.

## Module 7 & Module 8 Transit Forecasting & Explainable AI (`/api/v1/transit`, 10 endpoints)
- `GET /api/v1/transit/cities` — Lists NYC MTA (`demand_forecasting_benchmark`) and Kolkata GTFS (`static_infrastructure_only`, `kolkata_forecasting_supported = false`).
- `GET /api/v1/transit/stations?borough=&search=&offset=&limit=` — Primary-cohort NYC MTA stations (`386` complexes) with coverage and historical mean ridership.
- `GET /api/v1/transit/observations?station_complex_id=&start_date=&end_date=&limit=` — Station-level hourly ridership & weather (`passengers/hour`), preserving missing values as `null`.
- `POST /api/v1/transit/forecast` — Station-level forecast across `1h, 3h, 6h, 12h, 24h` from SHA-256-verified models (rejects DST-collapsed `2026-11-01T05:00:00Z` with `400`).
- `GET /api/v1/transit/models` — M7.4 validation/test performance (`MAE`, `RMSE`, `R²`), station summaries, and `15`-model SHA-256 registry.
- `GET /api/v1/transit/kolkata-infrastructure` — Kolkata static GTFS stops (`733`) and ward summaries (`141` wards); `forecasting_supported = false`.
- `GET /api/v1/transit/limitations` — DST gap, Kolkata-separation, and statistical limitations.
- `POST /api/v1/transit/explain` — Local Saabas tree-path feature attributions for a station forecast (`38` features, unrounded `contribution` values, precision-aware formatting, non-causal).
- `GET /api/v1/transit/global-importance` — Cached validation-split permutation importance across all `5` horizons (`n = 5,000`, `3` repeats).
- `GET /api/v1/transit/explain-metadata` — Supported XAI horizons, model-specific methods, `kolkata_explanations_supported = false`, and non-causal disclaimer.

## Module 9 Urban What-if Scenario Analysis (`/api/v1/scenarios`, 4 endpoints)
- `GET /api/v1/scenarios/catalog?pollutant=pm25` — Supported domains (`nyc_transit`, `kolkata_air_quality`, `la_traffic`), editable variables, physical & train-only empirical ranges, and `8` explicitly blocked scenarios.
- `POST /api/v1/scenarios/simulate` — Read-only baseline-vs-scenario model sensitivity estimate (`MODEL_BASED_SENSITIVITY_ESTIMATE`), returning changed features (`user_perturbed` vs `derived_recomputed`), plausibility/OOD warnings, provenance, baseline conditions, and optional M8 XAI attribution shifts (`nyc_transit` only).
- `POST /api/v1/scenarios/compare` — Compares `1–4` named scenario variants against one shared baseline, origin timestamp, and verified model artifact.
- `GET /api/v1/scenarios/limitations` — Non-causality disclaimer, domain-level caveats, and blocked-scenario justifications.

## Module 10 AI Urban Intelligence Assistant (`/api/v1/assistant`, 4 endpoints)
- `GET /api/v1/assistant/status` — Non-sensitive runtime status (provider mode, `external_llm_enabled`, docs chunk count, registered read-only tool count, concurrency/timeout limits; zero secrets or local OS paths).
- `GET /api/v1/assistant/capabilities` — Machine-readable catalog of the `14` read-only analytical tools, city/tier support matrix (`SUPPORTED`, `LIMITED`, `BLOCKED`), refusal codes, and `raw_sql_allowed = false`.
- `POST /api/v1/assistant/query` — Bounded (`query <= 1,000 chars`, `history <= 6 turns / 8,000 chars`), provenance-preserving grounded assistant query returning `status`, `intent`, `action`, `answer`, `epistemic_labels`, `provenance_badges`, `units`, `time_periods`, `citations`, `conflicts`, `limitations`, `tool_traces`, `context_state`, `provider_meta`, and `validation`.
- `POST /api/v1/assistant/docs/search` — Metadata-filterable (`module`, `doc_type`, `city_scope`, `fresh_clone_only`) passage retrieval over the indexed UrbanPulse documentation corpus (`lexical_only` default, `top_k` `1–10`).

### Module 10 Security & Reliability Contracts (M10.11 Hardening)
- **Validation & request bounds (`422`)**: Rejects `query > 1,000` chars, `history > 6` turns, combined history `> 8,000` chars, and unknown extra fields (`extra="forbid"`).
- **Per-client sliding-window rate limit (`429`)**: `error_code = "ASSISTANT_RATE_LIMITED"` with `Retry-After` header (default `60` requests/min via `URBANPULSE_ASSISTANT_RATE_LIMIT_PER_MINUTE`; single-process in-memory limiter).
- **Concurrency cap (`429`)**: `error_code = "ASSISTANT_BUSY"` when `URBANPULSE_ASSISTANT_MAX_CONCURRENT_REQUESTS` (default `8`) is saturated.
- **Execution timeout (`504`)**: `error_code = "ASSISTANT_TIMEOUT"` when `URBANPULSE_ASSISTANT_REQUEST_TIMEOUT_SECONDS` (default `25.0s`) expires.
- **Subsystem unavailable (`503`)**: `error_code = "ASSISTANT_UNAVAILABLE"` when documentation retrieval is unavailable on `/docs/search`.
- **Prompt-injection & untrusted-data defenses**: Raw `query` and all client-supplied `history` turns are scanned deterministically before routing (`REFUSED_OUT_OF_SCOPE` / `UNAUTHORIZED_OPERATION`, zero tool calls). Retrieved passages are sanitized (`sanitize_untrusted_text`), secret/path-redacted (`redact_sensitive_text`), and wrapped in `<UNTRUSTED_EVIDENCE_DATA>` delimiters for optional LLM synthesis.
- **Response size cap & metadata-only logging**: Final answers are capped at `URBANPULSE_ASSISTANT_MAX_RESPONSE_CHARS` (default `8,000` chars). Structured logs emit operational metadata only (`request_id`, `trace_id`, `intent`, `status`, `provider_id`, `llm_used`, `fallback_used`, `tools_invoked`, `duration_ms`, truncated SHA-256 `client_hash`) — never raw queries, history, secrets, or raw client IPs.
