# UrbanPulse AI — M10.1 Feasibility, Research & Capability Audit

**Document Status:** Audit Complete (Read-Only — No Assistant Implementation Started)  
**Date:** 2026-12-30  
**Repository:** `BankaiBash/UrbanPulse-AI`  
**Branch:** `main`  
**Verified Baseline Commit:** `807141b` (Modules M1–M9 complete, audited, and published)

---

## Executive Summary

**Feasibility Verdict: `READY WITH LIMITATIONS`**

Implementing **Module 10: AI-Powered Urban Intelligence Assistant** is technically feasible on the current UrbanPulse AI codebase using a **tool-first, provider-agnostic, deterministic-capable architecture** — **without requiring paid API keys, GPU hardware, or heavy vector-database infrastructure**.

Key conclusions from the read-only audit:

1. **Rich, audited analytical surface already exists**: The repository contains `61` DuckDB objects (`8` base tables + `53` views), `93` SHA-256-verified `.joblib` trained models across M3/M4/M7, `2` static rule-based indices (M5/M6), the M8 pure-NumPy XAI engine, the M9 bounded scenario simulator, `92` versioned FastAPI `/api/v1/*` endpoints across `12` routers, `8` modular backend service modules, and `14` React dashboard pages.
2. **Unconstrained LLMs and raw Text-to-SQL are unsafe here**: Direct warehouse inspection uncovered concrete schema traps — including empty legacy views (`air_quality_observations` and `air_quality_stations`, both `0` rows) alongside populated replacements (`v_air_quality_observations`, `52,303` rows), three incompatible timestamp column names (`timestamp`, `observed_at_utc`, `timestamp_utc`), session-timezone display differences in DuckDB, multi-city scoping boundaries (Kolkata vs. Los Angeles vs. New York City), and non-probabilistic static indices (M5 flood, M6 road exposure). **All numerical retrieval, aggregation, forecasting, XAI, and simulation MUST flow through audited, typed Python tools.**
3. **Zero new Python dependencies are strictly required**: `.venv` (`Python 3.13.6`, `59` installed packages) has no LLM/RAG vendor SDKs installed (`openai`, `anthropic`, `google-genai`, `ollama`, `langchain`, `llama-index`, `chromadb`, `faiss-cpu`, `sentence-transformers`, `torch`, and `rank-bm25` are all absent). However, `httpx 0.29.0` (for optional local Ollama or hosted REST calls), `scikit-learn 1.10.0` (for deterministic TF-IDF retrieval over docs), `duckdb 2.0.1`, `pydantic 2.14.4`, and `fastapi 0.168.4` are already installed.
4. **Documentation RAG is genuinely practical at minimal cost**: The repository documentation corpus comprises `96` Markdown files (`95` in `docs/` + `README.md`), totaling `650,088` bytes (`634.9 KB`) and `78,830` words. An in-process, section-aware `scikit-learn` TF-IDF retriever provides fast, exact-citation documentation lookup with zero external services or embedding downloads.
5. **100% of analytical value works without paid API access**: A built-in **Tier 0 Deterministic Mode** (`provider="deterministic"`, default) combining intent/city routing, typed analytical tools, TF-IDF documentation RAG, and provenance-tagged response templates answers analytical questions accurately at zero API cost and with zero hallucinated numbers. Optional **Tier 1 (local Ollama)** or **Tier 2 (hosted LLM via `httpx`)** can layer fluent natural-language synthesis strictly on top of verified tool payloads.

---

## 1. Complete Inventory of Existing UrbanPulse Assets

### 1.1 DuckDB Warehouse (`data/warehouses/urbanpulse.duckdb`)

The local warehouse contains **`61` objects** (`8` base tables and `53` views) inspected read-only with `SET TimeZone = 'UTC'`.

> **Schema Note:** The table below records the **actual timestamp column name** per view/table and **exact UTC bounds** observed directly in DuckDB. Note that the host workstation's default local timezone (`Asia/Calcutta`, UTC+05:30) shifts rendered `TIMESTAMPTZ` values unless `SET TimeZone = 'UTC'` is applied.

#### Metadata & Registry Base Tables (`8` total)

| Object | Type | Rows | Purpose |
| --- | --- | ---: | --- |
| `dataset_registry` | `BASE TABLE` | `9` | M1 registered dataset metadata & provenance |
| `data_quality_results` | `BASE TABLE` | `9` | M1 automated quality check outcomes |
| `ingestion_runs` | `BASE TABLE` | `2` | M1 pipeline ingestion run logs |
| `kolkata_elevation` | `BASE TABLE` | `1` | M5 raster summary metadata (~30 m DSM; `1,244,160` pixels) |
| `traffic_dataset_registry` | `BASE TABLE` | `1` | M3 METR-LA source registry entry |
| `traffic_feature_runs` | `BASE TABLE` | `1` | M3 feature pipeline run metadata |
| `traffic_preprocessing_runs` | `BASE TABLE` | `1` | M3 preprocessing run metadata |
| `traffic_quality_reports` | `BASE TABLE` | `1` | M3 quality audit summary |

#### Kolkata Spatial, Weather, Air Quality, Flood, Road Exposure & Transit Views

| View | City Scope | Rows | Timestamp Column & Verified UTC Range | Provenance Tag | Verified Gaps / Notes |
| --- | --- | ---: | --- | --- | --- |
| `kolkata_wards` / `v_kolkata_wards` | Kolkata | `141` | Static geometry | `STATIC_BOUNDARY` | 141 KMC municipal wards |
| `kolkata_h3_res7` / `v_kolkata_h3_res7` | Kolkata | `195` | Static geometry | `STATIC_BOUNDARY` | H3 resolution 7 grid (`v_kolkata_h3_res7_wards`: `340` mappings) |
| `kolkata_h3_res8` / `v_kolkata_h3_res8` | Kolkata | `1,365` | Static geometry | `STATIC_BOUNDARY` | H3 resolution 8 grid (`v_kolkata_h3_res8_wards`: `815` mappings) |
| `kolkata_roads` | Kolkata | `33,881` | Static OSM extract | `STATIC_INFRASTRUCTURE` | Real Geofabrik Eastern Zone OSM roads (`4,125.424 km`) |
| `kolkata_waterways` | Kolkata | `0` | N/A | `UNAVAILABLE` | Empty — drainage/canal network not available |
| `kolkata_weather_hourly` | Kolkata | `8,784` | `timestamp`: `2023-12-31T18:30Z` → `2024-12-31T17:30Z` | `MODEL_PREDICTED` | Full-year 2024 IST ERA5 reanalysis |
| `weather_observations` / `v_weather_observations` | Kolkata | `5,760` | `observed_at_utc`: `2024-12-31T18:30Z` → `2025-01-30T17:30Z` | `MODEL_PREDICTED` | Jan 2025 pilot (`720 h × 8` variables) |
| `kolkata_air_quality_cams` | Kolkata | `744` | `timestamp`: `2024-12-31T18:30Z` → `2025-01-31T17:30Z` | `MODEL_PREDICTED` | Jan 2025 CAMS reanalysis (~45 km grid resolution) |
| `kolkata_aq_clean` | Kolkata | `4,464` | `timestamp_utc`: `2024-12-31T18:30Z` → `2025-01-31T17:30Z` | `MODEL_PREDICTED` | Long-format Jan 2025 CAMS (`744 h × 6` pollutants) |
| `kolkata_aq_weather_aligned` | Kolkata | `744` | `timestamp` (Jan 2025) | `MODEL_PREDICTED` | Aligned CAMS + ERA5 features for M4 |
| `kolkata_aq_features_pm25_{train,val,test}` | Kolkata | `521 / 111 / 112` | Chronological Jan 2025 splits | `MODEL_PREDICTED` | M4 PM2.5 feature partitions |
| `v_air_quality_observations` | Kolkata | `52,303` | `observed_at_utc`: `2024-12-31T23:30Z` → `2025-03-31T23:30Z` | `REAL_OBSERVED` | OpenAQ v3 ground-truth measurements |
| `v_air_quality_stations` | Kolkata | `17` | Static station metadata | `REAL_OBSERVED` | Discovered CPCB/WBPCB OpenAQ v3 stations |
| `v_air_quality_sensors` | Kolkata | `164` | Static sensor metadata | `REAL_OBSERVED` | OpenAQ v3 pollutant sensors |
| `kolkata_m4_9_ground_truth_matched` | Kolkata | `51,606` | `timestamp_utc`: `2024-12-31T23:30Z` → `2025-03-31T17:30Z` | `REAL_OBSERVED` / `MODEL_PREDICTED` | M4.9 OpenAQ-vs-CAMS matched pairs (`13` stations × `6` pollutants) |
| `air_quality_observations` | Kolkata | `0` | N/A | `UNAVAILABLE` | **LEGACY EMPTY VIEW — Text-to-SQL hazard** (use `v_air_quality_observations`) |
| `air_quality_stations` | Kolkata | `0` | N/A | `UNAVAILABLE` | **LEGACY EMPTY VIEW — Text-to-SQL hazard** (use `v_air_quality_stations`) |
| `kolkata_flood_features_{wards,h3_res7,h3_res8}` | Kolkata | `141 / 195 / 1,365` | Static | `MODEL_DERIVED` | M5 terrain/rainfall spatial features |
| `kolkata_flood_susceptibility_{wards,h3_res7,h3_res8}` | Kolkata | `141 / 195 / 1,365` | Static | `RULE_BASED_INDEX` | `is_flood_probability=False`; no flood labels, drainage, or land cover |
| `kolkata_accident_observations` | Kolkata | `0` | N/A | `UNAVAILABLE` | **M6 `CASE_A` BLOCKED** — zero geocoded crash records |
| `kolkata_accident_ward_summary` / `h3_res7` / `h3_res8` | Kolkata | `141 / 195 / 1,365` | Static | `STATIC_INFRASTRUCTURE` | Road-network metrics only; accident counts are `NULL` |
| `kolkata_accident_modelling_{wards,h3_res8}` | Kolkata | `141 / 1,365` | Static | `RULE_BASED_INDEX` | `CASE_B_RELATIVE_ROAD_RISK` structural exposure only |
| `kolkata_transit_stops` | Kolkata | `733` | Static GTFS/OSM | `STATIC_INFRASTRUCTURE` | Topology only; **zero observed Kolkata ridership** |
| `kolkata_transit_ward_summary` | Kolkata | `141` | Static | `STATIC_INFRASTRUCTURE` | Ward-level stop counts & density |

#### Benchmark City Views (Strictly Non-Kolkata)

| View | City Scope | Rows | Timestamp Column & Verified UTC Range | Provenance Tag | Verified Gaps / Notes |
| --- | --- | ---: | --- | --- | --- |
| `metr_la_observations` | Los Angeles, USA | `7,091,820` | `timestamp_utc`: `2012-03-01T08:00Z` → `2012-06-28T06:55Z` | `REAL_OBSERVED` (`HISTORICAL_BACKTEST`) | 5-min highway speeds (mph); 2012 archive; zero weather |
| `metr_la_sensors` | Los Angeles, USA | `207` | Static | `STATIC_INFRASTRUCTURE` | METR-LA loop detector metadata & coordinates |
| `metr_la_{train,val,test}` | Los Angeles, USA | `4,964,274 / 1,063,773 / 1,063,773` | 2012 chronological splits | `HISTORICAL_BACKTEST` | Base split views |
| `metr_la_features_{train,val,test}` | Los Angeles, USA | `4,964,274 / 1,063,773 / 1,063,773` | 2012 chronological splits | `HISTORICAL_BACKTEST` | Engineered lag/rolling features |
| `nyc_mta_hourly_ridership` | New York City, USA | `3,679,805` | `timestamp_utc`: `2025-12-01T05:00Z` → `2026-12-01T04:00Z` | `REAL_OBSERVED` | Aggregated station-complex hourly ridership & transfers |
| `nyc_weather_hourly` | New York City, USA | `8,759` | `timestamp_utc`: `2025-12-01T05:00Z` → `2026-12-01T04:00Z` | `MODEL_PREDICTED` | ERA5; missing `2026-11-01T05:00Z` (`DST_FALLBACK_UPSTREAM_COLLAPSED`) |
| `nyc_mta_ridership_weather_aligned` | New York City, USA | `3,679,805` | `timestamp_utc` (aligned) | `REAL_OBSERVED` / `MODEL_PREDICTED` | Joined station demand + ERA5 meteorology |
| `nyc_mta_features_{train,val,test}` | New York City, USA | `2,337,002 / 502,110 / 502,262` | Chronological splits | `MODEL_DERIVED` | 38-feature causal cohort (`386` station complexes) |

*(Note: `pems_bay` traffic benchmark is unavailable and excluded from live queries.)*

---

### 1.2 Trained Model Artifacts & Analytical Engines

All **`93` serialized `.joblib` models** are verified by SHA-256 digests recorded in their respective model registries (baseline commit `807141b`).

| Module | City Scope | Artifact Count | Horizons / Targets | Provenance & Required Caveats |
| --- | --- | ---: | --- | --- |
| **M7 Transit Demand** | NYC MTA (USA) | `15` `.joblib` models | `1h, 3h, 6h, 12h, 24h` (`HistGradientBoosting` 1–12h; `RandomForest` 24h) | `MODEL_PREDICTED`; 386-station cohort; strictly NOT Kolkata; `DST_FALLBACK_UPSTREAM_COLLAPSED` |
| **M8 Explainable AI** | NYC MTA (USA) | Pure-NumPy engine (uses M7 artifacts) | Local additive attributions + global permutation importance across all 5 horizons | Faithfully mirrors M7 38-feature ordering & SHA-256 check; NYC only (never Kolkata) |
| **M4 Air Quality** | Kolkata (India) | `72` `.joblib` models | `6` pollutants (`PM2.5, PM10, NO2, SO2, CO, O3`) × `1h, 3h, 6h, 12h` × `3` families | `MODEL_PREDICTED`; `~45 km` CAMS reanalysis; **`21/24` advanced ML tasks underperformed simple baselines** |
| **M3 Traffic Speed** | LA METR-LA (USA) | `9` `.joblib` models (`6` adv. ML + `3` linear) | `15, 30, 60 min` speed (mph) | `HISTORICAL_BACKTEST` (2012); zero weather inputs; strictly NOT Kolkata |
| **M9 Scenario Engine** | NYC MTA (primary), Kolkata AQ (secondary) | Stateless wrapper over M7/M8/M4 | `simulate_scenario`, `compare_scenarios`, `get_scenario_catalog` | `MODEL_BASED_SENSITIVITY_ESTIMATE`; non-causal; bounded by empirical training quantiles |
| **M5 Flood Index** | Kolkata (India) | Static index (`RULE_BASED_INDEX`) | `141` wards, `195` H3-r7, `1,365` H3-r8 | Relative susceptibility score only (`is_flood_probability=False`) |
| **M6 Road Exposure** | Kolkata (India) | Static index (`CASE_B_RELATIVE_ROAD_RISK`) | `141` wards, `1,365` H3-r8 | Structural road exposure only (`0` accident records; NOT accident hotspots) |

---

### 1.3 Backend FastAPI Surface, Services & Frontend Pages

- **FastAPI Endpoints**: **`92` versioned `/api/v1/*` routes** across `12` routers plus `/health`:
  - `config` (`3`), `pipeline` (`7`), `ingestion` (`8`), `geospatial` (`8`), `warehouse` (`8`), `eda` (`9`), `traffic` (`8`), `aq_forecast` (`10`), `flood` (`7`), `accidents` (`10`), `transit` (`10`), `scenarios` (`4`).
- **Backend Services (`backend/app/services/`)**: `8` reusable modules callable directly in-process by assistant tools (avoiding loopback HTTP overhead):
  - `accidents_service.py`, `aq_forecast_service.py`, `eda_service.py`, `flood_service.py`, `pipeline_service.py`, `scenarios_service.py`, `traffic_service.py`, `transit_service.py`.
- **Frontend Pages (`frontend/src/pages/`)**: `14` React pages usable as deep-link citation targets:
  - `OverviewDashboard.tsx`, `DataExplorer.tsx`, `DataPipelineMonitor.tsx`, `DataQualityLineage.tsx`, `ExploratoryIntelligence.tsx`, `GeospatialIntelligence.tsx`, `WeatherIntelligence.tsx`, `AirQualityIntelligence.tsx`, `AirQualityForecasting.tsx`, `TrafficIntelligence.tsx`, `FloodSusceptibility.tsx`, `AccidentIntelligence.tsx`, `TransitIntelligence.tsx`, `ScenarioSimulator.tsx`.

---

### 1.4 Current AI, NLP & Retrieval Infrastructure

- **Scaffold**: `src/urbanpulse/assistant/` exists and contains only `.gitkeep`.
- **Python Environment (`.venv`, Python `3.13.6`, `59` installed packages)**:
  - **NOT installed**: `openai`, `anthropic`, `google-genai`, `google-generativeai`, `ollama`, `langchain`, `llama-index`, `chromadb`, `faiss-cpu`, `sentence-transformers`, `torch`, `tiktoken`, `rank-bm25`.
  - **Already installed & reusable (zero new dependencies)**: `httpx 0.29.0`, `scikit-learn 1.10.0`, `duckdb 2.0.1`, `pydantic 2.14.4`, `fastapi 0.168.4`, `uvicorn 0.58.0`, `numpy 2.5.5`, `pandas 3.1.2`, `scipy 1.18.1`.
- **Local LLM Binary Check**: The `ollama` CLI executable is present on the Windows host (`ollama.exe`). However, because this project targets CPU-only Windows laptops, GPU acceleration cannot be assumed and local Ollama must remain strictly optional (small quantized models only).
- **Documentation Corpus (`docs/*.md` + `README.md`)**: **`96` Markdown files**, **`650,088` bytes (`634.9 KB`)**, **`78,830` words**. Small enough for in-memory TF-IDF indexing in milliseconds without any vector database.
- **Settings & `.env.example`**: Currently defines only `OPEN_METEO_*`, `OPENAQ_API_BASE_URL`, and `OPENAQ_API_KEY`. No LLM configuration keys exist yet.

---

## 2. Detailed Answers to the 10 Feasibility & Research Questions

### 2.1 Which Questions Can Genuinely Be Answered?

**Genuinely Answerable:**
- **Kolkata Historical Weather & Climate EDA**: Full-year 2024 hourly ERA5 statistics, monthly/seasonal trends, rainfall distributions, heat/humidity profiles, and Jan 2025 pilot weather records.
- **Kolkata Air Quality Observations & Model Validation**: OpenAQ v3 ground-truth observations (Jan–Mar 2025, `17` stations / `164` sensors), CAMS-vs-OpenAQ bias/RMSE/correlation diagnostics (`51,606` matched pairs), and Jan 2025 CAMS `1h–12h` forecasts with explicit baseline-comparison caveats.
- **Kolkata Geospatial & Infrastructure Queries**: Ward-level (`141`) and H3 (`195` r7 / `1,365` r8) summaries, terrain elevation stats, OSM road-network length/classification/density (`33,881` segments), and static GTFS/OSM transit stop topology (`733` stops).
- **Kolkata Relative Indices (Strictly Non-Probabilistic)**: Ward/H3 flood susceptibility scores & factor contributions (M5 `RULE_BASED_INDEX`), and structural road exposure scores & factor contributions (M6 `CASE_B_RELATIVE_ROAD_RISK`).
- **NYC MTA Transit Forecasting & Explainability (Benchmark)**: Historical hourly ridership (`3.68M` rows), `1h–24h` demand forecasts for the `386`-station cohort, M8 local additive attributions & global importance, and M9 bounded what-if weather scenario comparisons.
- **Los Angeles METR-LA Traffic Backtests (Benchmark)**: 2012 historical 5-min speed series (`207` sensors), `15/30/60 min` backtest predictions, model-vs-baseline evaluation metrics, and congestion summaries.
- **Methodology, Provenance, Limitations & API Documentation**: Grounded Q&A over all `96` Markdown docs with file and section citations.

**NOT Answerable (Must Refuse Honestly):**
- Real-time / live "right now" conditions for Kolkata, NYC, or LA.
- Kolkata transit ridership predictions or Kolkata transit demand XAI (zero ridership data).
- Kolkata road accident counts, casualty figures, severity trends, or statistical accident hotspots (`CASE_A` blocked, `0` records).
- Kolkata flood probabilities, inundation depths, drainage overflow timing, or next-week flood forecasts (no flood labels, waterways, or land-cover data).
- Kolkata road traffic speed or congestion forecasts (no Kolkata traffic sensor dataset; METR-LA is Los Angeles 2012).
- Causal policy claims (e.g., "Will raising temperature by 5°C *cause* subway ridership to drop permanently?").
- Any unverified external city, dataset, or future event outside the warehouse.

### 2.2 Temporal, Spatial, and Geographic Coverage Assessment

| Domain | City | Spatial Unit | Temporal Window (UTC) | Status |
| --- | --- | --- | --- | --- |
| Weather (ERA5) | Kolkata | City point / grid | `2023-12-31T18:30Z` → `2024-12-31T17:30Z` (`+` Jan 2025 pilot) | Historical archive |
| Air Quality (CAMS) | Kolkata | `~45 km` reanalysis cell | `2024-12-31T18:30Z` → `2025-01-31T17:30Z` | Historical archive (coarse) |
| Air Quality (OpenAQ v3) | Kolkata | `17` stations / `164` sensors | `2024-12-31T23:30Z` → `2025-03-31T23:30Z` | Historical observations |
| Flood Susceptibility (M5) | Kolkata | `141` wards, `195` H3-r7, `1,365` H3-r8 | Static | No flood events / drainage |
| Road Exposure (M6) | Kolkata | `141` wards, `1,365` H3-r8 (`33,881` segments) | Static OSM extract | Zero crash observations |
| Transit Topology (M7 Track B) | Kolkata | `733` stops, `141` wards | Static GTFS/OSM | Zero ridership observations |
| Traffic Speed (M3 METR-LA) | Los Angeles | `207` sensors | `2012-03-01T08:00Z` → `2012-06-28T06:55Z` | 14-year-old benchmark |
| Transit Demand (M7 Track A) | New York City | `386`-station cohort | `2025-12-01T05:00Z` → `2026-12-01T04:00Z` | Benchmark; 1 DST gap |

### 2.3 Safely Callable Models & Invocation Rules

Every model invocation from the assistant MUST satisfy:
1. **Hash Verification**: Reuse existing loaders in `traffic_service.py`, `aq_forecast_service.py`, `transit_service.py`, and `scenarios_service.py` so SHA-256 registry checks are never bypassed.
2. **No Live Retraining**: Ordinary assistant questions call persisted artifacts only.
3. **Strict City Binding**: Tool schemas enforce explicit domain-city pairs (`NYC_TRANSIT` only accepts NYC station complex IDs; `METR_LA` only accepts LA sensor IDs; `KOLKATA_AQ` accepts Kolkata pollutants only).
4. **M8 XAI Parity**: Local explanations always reuse the exact 38-feature vector and unrounded numerical contributions from the M8 engine.
5. **M9 Bounded Scenarios**: Only registered scenario presets/parameters pass through `simulate_scenario` / `compare_scenarios`; out-of-distribution inputs trigger empirical quantile warnings and `MODEL_BASED_SENSITIVITY_ESTIMATE` tags.

### 2.4 Analytical Tools vs. LLM Boundary (Why Raw Text-to-SQL Is Rejected)

Direct inspection of `data/warehouses/urbanpulse.duckdb` proves why **raw LLM-generated Text-to-SQL must NOT be exposed in M10**:

1. **Empty Legacy Views Trap**: `air_quality_observations` (`0` rows) and `air_quality_stations` (`0` rows) sit next to the populated `v_air_quality_observations` (`52,303` rows) and `v_air_quality_stations` (`17` rows). An LLM writing SQL from table names alone will silently report "zero air quality records."
2. **Inconsistent Timestamp Columns**: Warehouse views use at least three distinct column names (`timestamp`, `observed_at_utc`, `timestamp_utc`).
3. **Timezone Rendering Drift**: DuckDB defaults to the local Windows timezone (`Asia/Calcutta`), shifting UTC dates if a query forgets `SET TimeZone = 'UTC'`.
4. **NULL vs. Zero Semantics**: `kolkata_accident_observations` is empty and accident counts in `kolkata_accident_ward_summary` are `NULL`, not `0`. Ad-hoc `COALESCE(..., 0)` SQL turns missing data into fabricated "zero-accident wards."
5. **Index Semantics**: Raw SQL queries against `kolkata_flood_susceptibility_wards` can easily present rule-based index scores as flood probabilities without reading metadata flags (`is_flood_probability=False`).

**Architectural Boundary:**
- **Deterministic Typed Tools OWN**: all warehouse reads, aggregations, rankings, forecasts, XAI attributions, scenario simulations, provenance tags, and exact numeric outputs.
- **Optional LLM OWNS**: natural-language intent/slot extraction (when ambiguous) and readable synthesis/summarization of *already-computed* tool JSON payloads.

### 2.5 Where RAG Is Genuinely Useful (and Where It Is Not)

The local documentation corpus is compact (`96` Markdown files, `634.9 KB`, `78,830` words):
- **Useful for RAG**:
  - Methodology explanations (e.g., "How does M5 compute flood susceptibility weights?", "How did M7 handle the November 2026 DST gap?", "Why is M6 `CASE_B_RELATIVE_ROAD_RISK` instead of hotspot detection?").
  - Data provenance, licensing, known limitations, and audit verdicts across M1–M9.
  - API endpoint discovery, schema definitions, and reproduction commands.
- **Implementation**: In-process, section-aware Markdown chunking + `scikit-learn` `TfidfVectorizer` (unigrams + bigrams, sublinear TF) + cosine similarity returning top-*k* chunks with exact `source_file`, `heading`, and snippet citations. Runs in milliseconds on CPU with zero external embedding service or vector DB.
- **NOT Useful for RAG**: Numerical lookups, ward rankings, time-series statistics, live model forecasts, XAI attributions, or scenario deltas. Those MUST always invoke typed analytical tools.

### 2.6 LLM Strategy: Local vs. Hosted vs. Provider-Agnostic

| Criterion | Deterministic Only (Tier 0) | Local Ollama (Tier 1) | Hosted LLM API (Tier 2) |
| --- | --- | --- | --- |
| **API Cost** | `$0` | `$0` | Paid / free-tier rate-limited |
| **Offline / Air-Gapped** | Yes | Yes (after model pull) | No |
| **CPU-Only Windows Latency** | `< 200 ms` | Seconds–tens of seconds (3B–8B quantized) | `~0.5–3 s` network dependent |
| **Data Privacy** | 100% local | 100% local | Sends tool summary over HTTPS |
| **Hallucination Risk** | Zero numeric hallucination | Low–Medium (needs verifier) | Low–Medium (needs verifier) |
| **CI Test Reproducibility** | 100% deterministic | Needs local daemon | Needs API key + mocks |
| **Prose Fluency** | Structured templates | High (model-dependent) | Very high |

**Recommendation: Provider-Agnostic `LLMProvider` Protocol with Tier 0 Deterministic Default.**
Implement a minimal protocol with pluggable `httpx`-based adapters:
- `deterministic` (default — zero keys, zero daemon, 100% reliable)
- `ollama` (local `http://127.0.0.1:11434`, zero API cost, optional)
- `openai_compatible` (covers OpenAI, OpenRouter, Groq, vLLM, LM Studio)
- `gemini` (Google Generative Language REST API)
- `anthropic` (Messages REST API)

### 2.7 External APIs, Credentials, Dependencies & Infrastructure

| Tier | Python Deps to Add | External Service | Env Vars (`.env`) | API Keys Needed |
| --- | --- | --- | --- | --- |
| **Tier 0: Deterministic** | **None** (`0`) | None | None (`URBANPULSE_LLM_PROVIDER=deterministic`) | None |
| **Tier 1: Local Ollama** | **None** (`0`; uses `httpx`) | Local Ollama daemon (`127.0.0.1:11434`) | `URBANPULSE_LLM_PROVIDER=ollama`, `URBANPULSE_LLM_MODEL`, `URBANPULSE_LLM_BASE_URL`, `URBANPULSE_LLM_TIMEOUT_SECONDS` | None |
| **Tier 2: Hosted REST** | **None** (`0`; uses `httpx`) | Chosen provider HTTPS endpoint | Same + `URBANPULSE_LLM_API_KEY` (Pydantic `SecretStr`) | Optional user-supplied key |

No vector database server, no PyTorch, no Hugging Face model downloads, and no LangChain/LlamaIndex dependency bloat are required.

### 2.8 Guardrails Against Hallucinations, False Causality & City Confusion

1. **Mandatory Tool-Result Envelope**: Every tool returns typed Pydantic JSON containing `city_scope`, `domain`, `data_type` / provenance badge, `as_of_timestamp`, `model_version`, `units`, `limitations[]`, and `citations[]`.
2. **Pre-Execution Policy Classifier**: Deterministically intercepts cross-city traps (e.g., "Kolkata subway demand forecast", "Kolkata live traffic speed"), blocked capabilities (accident hotspots, flood probability), and causal-claim prompts before any tool or LLM runs.
3. **Strict No-Freehand-Math Rule**: System prompt (when Tier 1/2 LLM is enabled) forbids computing new statistics, rounding away disclaimers, inventing missing values, or referring to unexecuted tools.
4. **Post-Generation Numeric & Citation Verifier**: Extracts numeric literals from LLM output and checks them against the serialized tool payload (within formatting tolerance). If ungrounded numbers or forbidden claims (e.g., "flood probability", "accident hotspot") appear, the engine rejects the LLM prose and **falls back cleanly to the Tier 0 deterministic response**.
5. **Immutable Provenance Footer**: Every response envelope attaches structured `provenance_badges`, `limitations`, and deep-link `ui_routes` outside the LLM-generated text so the model cannot accidentally omit caveats.

### 2.9 Handling Missing Data, Stale Datasets, Model Failures & Unsupported Questions

Standardized **5-state response contract** (`AssistantResponseStatus`):
- `ANSWERED` — Exact verified tool/docs result with complete coverage.
- `ANSWERED_WITH_CAVEATS` — Valid result with mandatory scientific caveats (e.g., historical archive, CAMS `~45 km` resolution, `21/24` baseline underperformance, `DST_FALLBACK_UPSTREAM_COLLAPSED`, `RULE_BASED_INDEX`, `MODEL_BASED_SENSITIVITY_ESTIMATE`).
- `PARTIAL_DATA` — Some requested wards/pollutants/stations/dates are missing (`NULL` preserved honestly, never coerced to `0`).
- `UNAVAILABLE` — Artifact missing, DuckDB view empty (`kolkata_waterways`, `kolkata_accident_observations`, `pems_bay`), SHA-256 verification failed, or external LLM timed out (note: LLM timeout automatically degrades to `deterministic` mode with a warning rather than failing the user query).
- `REFUSED_OUT_OF_SCOPE` — Unsupported city/domain/causal request with an explicit explanation and `1–3` valid suggested alternative queries.

### 2.10 Usefulness Without Paid API Access

Without any paid API key, Tier 0 Deterministic Mode delivers **100% of UrbanPulse AI's analytical capabilities**:
- Intent + entity extraction (city, domain, ward ID, H3 index, pollutant, horizon, station ID, scenario preset).
- Execution of real M1–M9 Python services and DuckDB views.
- Ranked tables, KPI summaries, forecast values, M8 top feature drivers, M9 baseline-vs-scenario deltas.
- Instant TF-IDF documentation search with file/heading citations.
- Structured follow-up suggestions and deep links to the exact React dashboard page.
- Zero dollar cost, sub-second latency, zero network dependency, and deterministic CI testability.

---

## 3. Proposed Capability Matrix

| # | User Intent / Question Type | Domain | City Scope | Status | Backing Tool / Service | Provenance Badge | Required Guardrail / Caveat |
| ---: | --- | --- | --- | --- | --- | --- | --- |
| 1 | Historical weather stats, seasonal/monthly trends | M1–M2 Weather | Kolkata | `SUPPORTED` | `eda_service` (`kolkata_weather_hourly`) | `MODEL_PREDICTED` | ERA5 reanalysis; 2024 full-year / Jan 2025 pilot |
| 2 | OpenAQ ground-truth AQ readings & station list | M4.9 Air Quality | Kolkata | `SUPPORTED` | `v_air_quality_observations` / `stations` | `REAL_OBSERVED` | Jan–Mar 2025 historical archive; `17` stations |
| 3 | OpenAQ vs CAMS validation metrics & bias | M4.9 Validation | Kolkata | `SUPPORTED` | `kolkata_m4_9_ground_truth_matched` | `REAL_OBSERVED` / `MODEL_PREDICTED` | `13` matched stations; ~45 km CAMS grid mismatch |
| 4 | Short-horizon AQ forecast (`1h–12h`) | M4 AQ Forecast | Kolkata | `LIMITED` | `aq_forecast_service` (`72` models) | `MODEL_PREDICTED` | Jan 2025 CAMS; **`21/24` adv. ML worse than baselines** |
| 5 | Flood susceptibility ward/H3 score & factors | M5 Flood | Kolkata | `LIMITED` | `flood_service` | `RULE_BASED_INDEX` | `is_flood_probability=False`; no flood labels/drainage |
| 6 | Road network length, density & exposure index | M6 Roads | Kolkata | `LIMITED` | `accidents_service` | `RULE_BASED_INDEX` | `CASE_B_RELATIVE_ROAD_RISK` structural exposure only |
| 7 | Road accident counts, severity & hotspots | M6 Accidents | Kolkata | `REFUSED / UNSUPPORTED` | Guardrail refusal (`0` rows) | `UNAVAILABLE` | `CASE_A` blocked — never invent crash counts |
| 8 | Transit stop count & ward topology | M7 Track B | Kolkata | `SUPPORTED` | `transit_service` (static) | `STATIC_INFRASTRUCTURE` | Topology only (`733` stops); zero ridership |
| 9 | Transit ridership forecasts & XAI | M7 Track B | Kolkata | `REFUSED / UNSUPPORTED` | Guardrail refusal | `UNAVAILABLE` | Zero Kolkata ridership observations |
| 10 | Hourly ridership & `1h–24h` demand forecast | M7 Track A | NYC MTA | `SUPPORTED` | `transit_service` (`15` models) | `MODEL_PREDICTED` | Strictly NYC benchmark; `DST_FALLBACK_UPSTREAM_COLLAPSED` |
| 11 | Local/global XAI for transit demand | M8 XAI | NYC MTA | `SUPPORTED` | `transit_service` / M8 engine | `MODEL_PREDICTED` | Exact 38-feature attribution; NYC only |
| 12 | What-if weather sensitivity simulation | M9 Scenarios | NYC MTA / Kolkata AQ | `LIMITED` | `scenarios_service` | `MODEL_BASED_SENSITIVITY_ESTIMATE` | Non-causal; empirical quantile bounds warnings |
| 13 | Historical highway speed & `15–60m` backtest | M3 Traffic | LA METR-LA | `LIMITED` | `traffic_service` (`9` models) | `HISTORICAL_BACKTEST` | 2012 archive; zero weather; strictly NOT Kolkata |
| 14 | Live/current traffic, weather, AQ, or PEMS-BAY | All | Any | `REFUSED / UNSUPPORTED` | Guardrail refusal | `UNAVAILABLE` | Historical archives only; PEMS-BAY unavailable |
| 15 | Methodology, provenance, API & audit Q&A | Docs | Platform | `SUPPORTED` | TF-IDF Docs Retriever (`96` docs) | `DOCUMENTATION` | Cite exact file + heading; never for live numbers |
| 16 | Warehouse table / data quality / pipeline status | M1–M2 Ops | Platform | `SUPPORTED` | `pipeline_service` | `SYSTEM_METADATA` | Read-only status & registered metadata |

---

## 4. Risk Register

| ID | Risk Description | Likelihood | Severity | Technical Mitigation | Verification Test |
| --- | --- | --- | --- | --- | --- |
| R1 | LLM hallucinates numbers not in tool output | Medium | High | Strict numeric-only-from-tools rule + post-generation numeric verifier with fallback to deterministic mode | Inject synthetic LLM drift; verify fallback triggers |
| R2 | Cross-city conflation (NYC/LA benchmark presented as Kolkata) | High | High | Mandatory `city_scope` field in every tool output + pre-execution city/domain router + refusal rules | Test "Predict Kolkata subway ridership" & "Kolkata highway speed" |
| R3 | False causal claims from M8 XAI or M9 scenarios | Medium | High | Reject causal framing; enforce `MODEL_BASED_SENSITIVITY_ESTIMATE` & non-causal disclaimers | Test causal policy prompt; assert caveat/refusal |
| R4 | Mislabeling M5 susceptibility index as flood probability | High | High | Hardcode `is_flood_probability=False` in envelope + block phrase "flood probability" in verifier | Assert M5 output contains relative-index label only |
| R5 | Mislabeling M6 road exposure as accident hotspots | High | High | Keep `CASE_A` blocked, crash counts `NULL`, and explicitly label `CASE_B_RELATIVE_ROAD_RISK` | Ask for top accident hotspots; assert refusal |
| R6 | Raw SQL injection / empty legacy view trap (`air_quality_observations`) | Medium | High | Prohibit arbitrary LLM-generated SQL entirely; use whitelisted typed tools only | Confirm zero SQL-exec tool exists in registry |
| R7 | Stale historical datasets presented as live forecasts | High | Medium | Always attach `as_of_timestamp` + historical-archive badge (e.g., 2012 LA, Jan–Mar 2025 Kolkata) | Inspect JSON envelope for every time-series answer |
| R8 | Missing artifact or SHA-256 tamper failure crashes assistant | Low | Medium | Reuse hash-verifying service loaders; catch failures and return `UNAVAILABLE` cleanly | Simulate missing model / bad hash; verify HTTP 200 structured `UNAVAILABLE` or mapped error |
| R9 | CPU-only local Ollama timeout / high memory usage | Medium | Medium | Enforce `httpx` timeout (e.g. `15–30s`) + automatic fallback to Tier 0 deterministic mode | Mock timeout; verify graceful fallback response |
| R10 | Secret leakage (`URBANPULSE_LLM_API_KEY`, `OPENAQ_API_KEY`) in logs/prompts | Low | High | Pydantic `SecretStr`, redaction filter, never pass env vars into tool context or frontend | Unit test log/response serialization redaction |

---

## 5. Genuinely Achievable Demonstrations & Honest Refusals

### 5.1 Supported Demonstrations (`10` Verified End-to-End Scenarios)

1. **"Summarize Kolkata's 2024 hourly weather statistics from ERA5."** → Calls `eda_service`; returns exact temperature, humidity, and precipitation stats (`MODEL_PREDICTED`, 8,784 rows).
2. **"How accurate is CAMS compared to OpenAQ ground-truth stations in Kolkata?"** → Queries `kolkata_m4_9_ground_truth_matched` (`51,606` pairs, `13` stations × `6` pollutants); reports actual validation metrics and ~45 km resolution caveat.
3. **"Show the 6-hour PM2.5 forecast for Kolkata and compare it to the baseline."** → Calls `aq_forecast_service`; returns forecast + explicit note that `21/24` M4 ML tasks underperformed simple baselines.
4. **"Which 5 Kolkata wards have the highest flood susceptibility index, and why?"** → Calls `flood_service`; returns top 5 wards with factor contributions and explicit `is_flood_probability=False` disclaimer.
5. **"Which Kolkata wards have the highest structural road exposure index?"** → Calls `accidents_service`; returns `CASE_B_RELATIVE_ROAD_RISK` rankings backed by `33,881` OSM segments (zero crash counts).
6. **"How many transit stops are mapped in Kolkata and which wards have the highest density?"** → Calls Kolkata track-B static summary (`733` stops across `141` wards; zero ridership).
7. **"Forecast 1-hour NYC MTA demand for a station complex and explain the top drivers."** → Calls `transit_service` + M8 XAI; returns exact prediction + unrounded additive contributions (`NYC_TRANSIT` benchmark badge).
8. **"Run a what-if weather sensitivity scenario on NYC MTA 6-hour demand."** → Calls `scenarios_service` (`simulate_scenario` / `compare_scenarios`); returns baseline, scenario, delta, quantile warnings, and `MODEL_BASED_SENSITIVITY_ESTIMATE` tag.
9. **"Compare 15-minute METR-LA traffic backtest performance across models."** → Calls `traffic_service`; returns 2012 Los Angeles backtest metrics clearly marked non-Kolkata.
10. **"Why does M7 exclude `2026-11-01T05:00:00Z` and how was it handled?"** → Calls TF-IDF Docs Retriever; cites `docs/M7_2_DST_RESOLUTION.md` and explains `DST_FALLBACK_UPSTREAM_COLLAPSED` accurately.

### 5.2 Honest Refusal Demonstrations (`5` Out-of-Scope Queries)

1. **"Predict tomorrow's Kolkata Metro ridership."** → `REFUSED_OUT_OF_SCOPE` (Kolkata has static GTFS topology only; suggests NYC MTA benchmark forecast or Kolkata stop density).
2. **"What is the probability that Ward 45 floods next week?"** → `REFUSED_OUT_OF_SCOPE` (M5 is a static relative terrain susceptibility index, not a calibrated probability or time-specific forecast; suggests Ward 45 susceptibility score & factor breakdown).
3. **"List the top 10 road accident hotspots in Kolkata."** → `REFUSED_OUT_OF_SCOPE` (`CASE_A` blocked, `0` accident records; suggests `CASE_B_RELATIVE_ROAD_RISK` structural road exposure).
4. **"What is the live traffic speed on Park Street right now?"** → `REFUSED_OUT_OF_SCOPE` (no live feed and no Kolkata traffic sensors; suggests historical 2012 LA METR-LA backtest).
5. **"Does a +5°C temperature increase cause a permanent drop in subway ridership?"** → `REFUSED_OUT_OF_SCOPE` / causal guardrail (M9 estimates non-causal model sensitivity within empirical bounds; suggests running a bounded M9 weather sensitivity scenario).

---

## 6. Recommended Architecture & Implementation Stages

### 6.1 Proposed System Architecture

```mermaid
flowchart TD
    UI["React Assistant UI (UrbanAssistant.tsx)"] --> API["FastAPI /api/v1/assistant/*"]
    API --> Guard["Guardrail & Intent Router (City / Scope / Refusal Classifier)"]
    Guard -->|"REFUSED_OUT_OF_SCOPE"| Env["Structured Response Envelope"]
    Guard -->|"Analytical / Forecast / XAI / Scenario"| Tools["Typed Analytical Tool Registry (in-process M1–M9 services)"]
    Guard -->|"Docs / Methodology / Provenance"| RAG["In-Process TF-IDF Docs Retriever (96 Markdown files)"]
    Tools --> Synth{"LLM Provider Mode"}
    RAG --> Synth
    Synth -->|"deterministic (default, $0)"| Det["Template Synthesizer (Zero Hallucination)"]
    Synth -->|"ollama / openai_compatible / gemini / anthropic"| LLM["Optional httpx LLMProvider"]
    LLM --> Ver["Post-Generation Numeric & Caveat Verifier"]
    Ver -->|"Pass"| Env
    Ver -->|"Drift / Timeout / Error"| Det
    Det --> Env
    Env --> UI
```

### 6.2 Proposed Module Layout

- **Core package (`src/urbanpulse/assistant/`)**:
  - `schemas.py` — Typed request/response envelopes, `AssistantResponseStatus`, `ProvenanceBadge`, `Citation`, `ToolCallRecord`.
  - `guardrails.py` — Pre-execution city/scope/causal refusal classifier & post-generation numeric/terminology verifier.
  - `docs_retriever.py` — Section-aware Markdown chunker + `scikit-learn` TF-IDF retriever over `docs/*.md` + `README.md`.
  - `tools.py` — Whitelisted typed tool registry wrapping `pipeline`, `eda`, `aq_forecast`, `flood`, `accidents`, `transit`, `traffic`, and `scenarios` services (zero raw SQL execution).
  - `providers.py` — Provider-agnostic `LLMProvider` protocol with `deterministic`, `ollama`, `openai_compatible`, `gemini`, and `anthropic` `httpx` adapters.
  - `engine.py` — Orchestrator tying router → tools/RAG → synthesizer/LLM → verifier → response envelope.
- **Backend API (`backend/app/`)**:
  - `api/assistant.py`, `schemas/assistant.py`, `services/assistant_service.py` exposing:
    - `GET /api/v1/assistant/capabilities`
    - `GET /api/v1/assistant/status` (active provider mode, docs index stats, zero secrets)
    - `POST /api/v1/assistant/query`
    - `POST /api/v1/assistant/docs/search`
- **Frontend UI (`frontend/src/`)**:
  - `pages/UrbanAssistant.tsx` with quick-prompt chips, provenance/city badges, expandable tool-call & citation cards, deep links to M1–M9 pages, honest refusal rendering, and clear active-provider indicator (`Deterministic` vs `Ollama` vs `Hosted`).

### 6.3 Recommended M10 Implementation Stages

| Stage | Title | Scope & Exit Criteria |
| --- | --- | --- |
| **M10.1** | Feasibility, Research & Capability Audit | **Complete** (`docs/M10_1_FEASIBILITY_REPORT.md`, read-only audit). |
| **M10.2** | Core Tool Registry, TF-IDF Docs RAG & Deterministic Engine | Build `src/urbanpulse/assistant/` (`schemas`, `guardrails`, `docs_retriever`, `tools`, `engine`) operating fully in zero-cost `deterministic` mode with unit/integration tests covering all 10 demos & 5 refusals. |
| **M10.3** | Provider-Agnostic Optional LLM Layer & Verification Hardening | Add `httpx`-based `LLMProvider` adapters (`ollama`, `openai_compatible`, `gemini`, `anthropic`), Pydantic `SecretStr` settings, timeout fallback, and post-generation numeric/claim verifier tests using mocked HTTP responses. |
| **M10.4** | FastAPI `/api/v1/assistant/*` Integration | Wire schemas, service, router, rate/length validation, secret-redaction checks, and full API contract tests; verify zero regressions across all existing `92` endpoints. |
| **M10.5** | React Assistant Dashboard & Live Browser QA | Build `UrbanAssistant.tsx`, navigation entry, provenance/citation UI, responsive desktop (`1440×900`) & mobile (`390×844`) live browser QA with Vitest, `tsc --noEmit`, and `vite build`. |
| **M10.6** | Independent Audit, Grounding/Refusal Eval & Freeze | Run independent evaluation suite testing hallucination rejection, city isolation, causal refusal, missing-data honesty, full regression (`pytest`, Ruff, MyPy, `pip check`, Vitest, build), and document final verdict in `docs/M10_FINAL_AUDIT.md`. |
