# UrbanPulse AI — Final Project-Wide Independent Technical Audit (M1–M11)

**Audit Date:** `2026-12-31`  
**Repository:** `BankaiBash/UrbanPulse-AI` (branch `main`, base commit `807141b`)  
**Audit Scope:** All 11 modules (`M1`–`M11`), `169` Python source files, `51` TypeScript/TSX files, `61` live DuckDB warehouse objects, `108` `.joblib` model binaries (`111` registry entries), `121+` Markdown docs, CI/CD workflows, and Docker/Nginx deployment artifacts.

---

## 1. Executive Assessment — Is UrbanPulse AI Recruiter-Ready & Technically Defensible?

**Verdict: `YES — TECHNICALLY DEFENSIBLE AS A PORTFOLIO & ARCHITECTURAL DEMONSTRATION (WITH DOCUMENTED PRODUCTION GAPS)`**

UrbanPulse AI stands out from typical ML portfolio projects because it refuses to fabricate data, labels, live feeds, or causal claims:
- Every dataset, metric, and UI chart is backed by real local DuckDB views (`61` objects, `>10.8M` rows across verified public sources) and real serialized models (`108` `.joblib` files, `111/111` SHA-256 verified).
- Where Kolkata ground truth does not exist (road accident coordinates, observed flood inundation polygons, hourly transit ridership, OSM waterways), the platform **preserves literal `NULL`s and blocks unsupported modelling** rather than inventing synthetic labels.
- Independent verification executed during this audit passed **`346/346` backend tests**, **`33/33` frontend Vitest tests**, **`36/36` M10 assistant evaluation cases (`12/12` thresholds)**, **`0` Ruff errors**, **`0` MyPy errors across `169` files**, **`0` TypeScript errors**, **`vite build` (`2213` modules)**, and **`0` repository hygiene / secret / personal-path violations**.

At the same time, this audit explicitly avoids unsupported marketing claims: UrbanPulse AI is **not** a live-deployed production SaaS, **not** a real-time streaming system, **not** a causal AI engine, and **not** a citywide sensor network for Kolkata.

---

## 2. Independent 25-Point Technical Audit

| # | Audit Area | Status | Independently Verified Evidence | Identified Weaknesses / Caveats |
| --- | --- | :---: | --- | --- |
| 1 | **Architecture & Modularity** | `COMPLETE` | Clean `src/urbanpulse/*` (domain/ML/MLOps) vs `backend/app/*` (FastAPI/schemas/services) vs `frontend/src/*` (React/TS) separation. | Some service files (`transit_service.py`, `aq_forecast_service.py`) are large; minor duplication between legacy `air_quality_observations` and `v_air_quality_observations` views. |
| 2 | **Data Sourcing & Provenance** | `COMPLETE` | Every dataset carries explicit provenance (`REAL_OBSERVED`, `HISTORICAL`, `MODEL_PREDICTED`, `BENCHMARK_CITY`) and upstream license attribution. | Gridded ERA5 (~25 km) and CAMS (~45 km) are centroid-level, not ward-level sensors; METR-LA (LA 2012) and MTA (NYC) are benchmark cities, not Kolkata. |
| 3 | **Data Quality** | `COMPLETE` | Non-destructive quality flags (`VALID`/`WARNING`/`INVALID`), `NULL` preservation, DST collapsed-hour documentation (`2026-11-01T05:00Z`), M11.5 automated DQ checks. | Kolkata `kolkata_air_quality_cams` covers Jan 2025 only (744h); OpenAQ multi-station validation covers Mar 2025 + Jan 2025 station 8172. |
| 4 | **Dataset Documentation** | `COMPLETE` | Complete data audit, engineering, EDA, and inventory docs across M1–M11. | Large doc count (`121+` files) can overwhelm reviewers; resolved by adding `FINAL_*` executive docs. |
| 5 | **Feature Engineering** | `COMPLETE` | Gap-aware causal lags, rolling stats, calendar/cyclic encodings, train-only encoders (M3: 35 features; M4: lag/weather features; M7: 38 causal features). | `src/urbanpulse/transit/features.py:95` uses deprecated `Series.dt.dayofweek` (`Pandas4Warning`). |
| 6 | **Model Selection & Baselines** | `COMPLETE` | Ridge, Random Forest, HistGradientBoosting compared against persistence, historical-average, and target-aligned seasonal-naive baselines. | In M4 (Jan 2025 744h CAMS), advanced ML models underperformed simple baselines on 21/24 tasks — honestly reported rather than hidden. |
| 7 | **Validation & Leakage Prevention** | `COMPLETE` | Strictly chronological 70/15/15 splits, train-only scalers/encoders, target masking across split boundaries, independent M7.3/M7.4 leakage audits. | No multi-year cross-seasonal out-of-time evaluation for Kolkata AQ due to 1-month CAMS archive window. |
| 8 | **Prediction Accuracy & Limitations** | `COMPLETE` | All metrics backed by JSON evaluation reports; NYC MTA pooled $R^2$ (`0.947–0.978`) and Manhattan-weighted RMSE explicitly caveated; M5 is `RULE_BASED_INDEX`, M6 is `CASE_B_RELATIVE_ROAD_RISK`. | No live post-archive ground truth for NYC MTA or METR-LA. |
| 9 | **Geospatial Correctness** | `COMPLETE` | `EPSG:4326` storage / `EPSG:32645` metric CRS for Kolkata; 141 KMC wards, 195 H3 Res 7, 1,365 H3 Res 8, Copernicus GLO-30 DEM, 33,881 Geofabrik OSM road segments. | Legacy 141-ward boundary (KMC now has 144); DSM reflects canopy/rooftop height; OSM waterways unavailable (`0` rows). |
| 10 | **API Design** | `COMPLETE` | 97 route-method pairs across 13 routers, Pydantic v2 schemas, `X-Request-ID`, read-only DuckDB, `/api/v1/health` + `/api/v1/ready`. | `docs/API_REFERENCE.md` should be kept synced with new `/api/v1/ready` endpoint. |
| 11 | **Frontend Functionality & Usability** | `COMPLETE` | 14 lazy-loaded pages, `33/33` Vitest passed, `0` TS errors, `vite build` clean, desktop & mobile QA verified across M2–M10. | Client-state navigation (not URL-path React Router): deep-linking `/assistant` directly renders Overview until clicked in sidebar; `recharts-vendor` chunk is `651 kB` uncompressed (`189.6 kB` gzipped); ESLint not installed. |
| 12 | **AI Assistant Evidence Grounding** | `COMPLETE` | Live M10.8 run: `36/36` cases passed, `1.0` numerical correctness, `1.0` evidence attribution, `0.0` deterministic hallucination rate, `1.0` unsupported refusal rate. | External Tier 2 LLM adapters are `SKIPPED_EXTERNAL_LLM_UNAVAILABLE` (un-evaluated live without API keys). |
| 13 | **RAG & Retrieval Evaluation** | `COMPLETE` | Lexical TF-IDF/BM25 retrieval evaluated live: `Hit@5 = 0.9583`, `MRR = 0.8229`, `P@3 = 0.625`, `R@5 = 0.6875`, negative rejection `1.0`. | Dense semantic embeddings are intentionally omitted to stay CPU-first/zero-cost (`lexical_only`). |
| 14 | **Tool Execution Security** | `COMPLETE` | Allowlisted 14 read-only tools, deterministic routing outside LLM, prompt-injection & SQL-injection guards (`27/27` M10.11 security tests passed). | Regex-based prompt-injection filters are defense-in-depth, not bypass-proof; Python thread timeouts cannot forcibly kill blocked native C/DuckDB calls. |
| 15 | **Experiment Tracking** | `COMPLETE` | SQLite + immutable JSON store (`src/urbanpulse/mlops/tracker.py`), seeds, dataset hashes, env metadata, `6/6` tests passed. | Local single-node store (no remote tracking server). |
| 16 | **Model Registry** | `COMPLETE` | Immutable versions, `111/111 OK` SHA-256 verification, lifecycle promotion/rollback (`experimental`/`validated`/`production`), `4/4` tests passed. | All 111 synced models remain `experimental` until explicit operator validation/promotion. |
| 17 | **Reproducible Pipelines** | `COMPLETE` | 8-stage DAG engine (`pipeline.py`, `pipelines.py`), isolated output dirs (`production_artifacts_untouched=true`), `4/4` tests passed. | Representative pipelines cover M4 & M7; M3/M5/M6 use standalone CLI scripts. |
| 18 | **Drift & Performance Monitoring** | `COMPLETE` | M11.5 batch DQ/MP monitoring (`3/3` tests) + M11.6 drift engine (`4/4` tests, PSI/KS/Wasserstein/TVD + practical effect-size guard + ground-truth-gated concept drift). | Batch-only over archived files; no continuous streaming scheduler or webhook alerting. |
| 19 | **CI/CD** | `PARTIAL` | `.github/workflows/ci.yml` + `release-validation.yml` validated locally (`3/3` tests, `165` CI pytest, Ruff, MyPy, Vitest, build). | Actual GitHub-hosted `ubuntu-latest` runner execution pending push to GitHub. |
| 20 | **Production Deployment** | `PARTIAL` | Multi-stage `Dockerfile.{backend,frontend}`, `deploy/nginx.conf`, `docker-compose.prod.yml`, `.dockerignore`, `.env.production.example`, `/api/v1/ready` (`4/4` tests). | **Not live-deployed** (no authorized cloud account/credentials configured); Docker build not run live. |
| 21 | **Security** | `PARTIAL` | Fail-closed `X-Admin-API-Key` on `/run` & `/upload`, value-level log redaction, global rate limit (`429`) & payload cap (`413`), `safe_load_verified_joblib`, `4/4` tests. | Online CVE scanning (`pip-audit`/`npm audit`) requires internet; single-process in-memory rate limiter; no multi-user RBAC or external pen-test. |
| 22 | **Performance** | `COMPLETE` | M10.8 `p50 = 56.18 ms`, `p95 = 888.17 ms`; `/api/v1/ready = 121 ms`; bounded LRU caches for EDA/XAI/models. | Cold-start loading of 5× `16.4 MB` RandomForest/HGB transit models adds first-request latency; `recharts-vendor` JS bundle is `189.6 kB` gzipped. |
| 23 | **Fresh-Clone Reproducibility** | `COMPLETE` | Zero tracked binaries/secrets; `requirements.txt` & `frontend/package-lock.json` locked; CI tests pass without local warehouse; full rebuild commands documented. | Full rebuild requires downloading ~237 MiB OSM PBF, ~73 MB METR-LA, NYC MTA Socrata, and optional `OPENAQ_API_KEY`. |
| 24 | **Documentation** | `COMPLETE` | Comprehensive module docs + 4 new `FINAL_*` executive docs + updated `README.md`. | `docs/API_REFERENCE.md` should add the M11.8 `GET /api/v1/ready` route in the next maintenance pass. |
| 25 | **GitHub Repository Hygiene** | `COMPLETE` | `scripts/ci_hygiene_check.py`: `PASS` (`437` tracked files, `0` secrets, `0` personal paths, `0` forbidden binaries); `.gitignore` updated for M11 runtime dirs. | Uncommitted M10–M11 changes awaiting explicit user approval to commit/push. |

---

## 3. Prioritized Remediation Plan (Post-Portfolio Next Steps)

| Priority | Severity | Issue & Evidence | Recommended Fix |
| :---: | :---: | --- | --- |
| **P1** | Medium | **No live CI run or online CVE scan yet** (`ci.yml` validated locally; `pip-audit`/`npm audit` offline). | Push M10–M11 to GitHub, verify `ci.yml` green on `ubuntu-latest`, and enable GitHub Dependabot + `pip-audit` job. |
| **P1** | Medium | **Legacy duplicate empty views in DuckDB** (`air_quality_observations` = `0` rows vs `v_air_quality_observations` = `52,303` rows). | Unify or alias legacy `air_quality_observations` / `air_quality_stations` views in `scripts/build_warehouse.py` after checking M1–M2 tests. |
| **P1** | Medium | **Client-state SPA navigation** (`frontend/src/App.tsx` does not sync URL paths on direct browser load). | Migrate sidebar navigation to React Router (`BrowserRouter`) so deep links like `/assistant` and `/scenarios` work on cold page load. |
| **P2** | Low | **Pandas 4 deprecation warning** (`src/urbanpulse/transit/features.py:95` `Series.dt.dayofweek` + `HistGradientBoostingRegressor` feature-name UserWarning). | Replace `.dt.dayofweek` with `.dt.day_of_week` and pass DataFrame columns consistently during XAI/inference. |
| **P2** | Low | **Frontend ESLint not configured** (`frontend/package.json` runs `tsc --noEmit` only). | Add minimal `eslint` + `typescript-eslint` config and wire `npm run lint` into `ci.yml`. |
| **P2** | Low | **Single-worker in-memory rate limiter & no live cloud deploy** (`backend/app/core/security.py`). | Deploy `docker-compose.prod.yml` to an authorized VPS/PaaS with TLS termination and edge rate limiting (Caddy/Nginx/Cloudflare). |
