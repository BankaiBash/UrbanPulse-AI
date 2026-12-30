# UrbanPulse AI — GitHub Upload Audit & Preparation (M1–M8)

**Audit Date:** `2026-12-30`  
**Audit Mode:** Read-only preparation (no staging, commits, pushes, resets, deletions, or source edits performed)  
**Target Repository:** [https://github.com/BankaiBash/UrbanPulse-AI](https://github.com/BankaiBash/UrbanPulse-AI)  
**Branch:** `main`  
**Readiness Verdict:** **`CONDITIONALLY READY — REQUIRES PRE-UPLOAD SANITIZATION & README UPDATE`**

---

## 1. Current Local and Remote Git State

Verified via `git fetch origin` (exit `0`), `git rev-parse`, `git status -sb`, `git log --oneline --decorate -15`, `git remote -v`, and `git diff --stat`:

- **Remote (`origin`):** `https://github.com/BankaiBash/UrbanPulse-AI.git` (fetch & push)
- **Local `HEAD`:** `bb050fd8202fad7919815e753faa8dd8581b1039` (`Add Module 6: Road Accident Intelligence (Partial - Data Limited)`)
- **Remote `origin/main`:** `bb050fd8202fad7919815e753faa8dd8581b1039` (identical to local `HEAD`)
- **Branch Tracking:** `## main...origin/main`
  - Locally committed but unpushed commits: **`0`**
  - Remote-only commits not present locally: **`0`**
  - Merge / divergence status: **`None` (exact match)**
  - Deleted tracked files: **`0`**
  - Staged files: **`0`**
- **Existing Remote Commit History (Preserved Intact):**
  - `bb050fd` (`HEAD -> main`, `origin/main`, `origin/HEAD`) — `Add Module 6: Road Accident Intelligence (Partial - Data Limited)`
  - `ff5afc1` — `Add Module 5: Urban Flood Susceptibility Mapping`
  - `3bc4f2e` — `Add Modules 3 and 4: Traffic & Kolkata Air Quality Forecasting (M4.9 Partial)`
  - `8a6e1eb` — `Initial release: UrbanPulse AI Modules 1 and 2`
- **Tracked Repository Files:** `358` files (`artifacts/` and `data/` track only their `.gitkeep` placeholders).
- **Pending Working-Tree Changes:** **`84` candidate files total**
  - **`28` modified tracked files** (`844 insertions(+), 113 deletions(-)`)
  - **`56` untracked files** (`src/urbanpulse/transit/` expands to `10` files)
- **Line-Ending Note:** Git emits `LF will be replaced by CRLF` warnings on the `28` modified tracked files (benign Windows `core.autocrlf` notice; no content corruption).

---

## 2. Classification of All Outstanding Files (`84` Unique Files)

> Shared integration files spanning multiple modules are noted inline (`frontend/src/api/client.ts` spans M4.9, M7.5, and M8.3; the `transit` API/UI files span M7.5–M8.5).

### Category 1 — M4.9 Air Quality Ground Truth (`13` files: `11` modified, `2` untracked)

- **Modified:**
  - `src/urbanpulse/ingestion/http_client.py`
  - `src/urbanpulse/ingestion/openaq.py`
  - `src/urbanpulse/air_quality/ground_truth_validation.py`
  - `backend/app/api/aq_forecast.py`
  - `backend/app/schemas/aq_forecast.py`
  - `backend/app/services/aq_forecast_service.py`
  - `frontend/src/types/aqForecast.ts`
  - `frontend/src/pages/AirQualityForecasting.tsx`
  - `frontend/src/api/client.ts` *(shared with M7.5 & M8.3)*
  - `tests/integration/test_m4_6_aq_forecast_api.py`
  - `tests/integration/test_m4_9_ground_truth_warehouse.py`
- **Untracked:**
  - `docs/M4_9_COMPLETION_DATA_RECOVERY_PLAN.md`
  - `docs/M4_9_COMPLETION_REPORT.md`

### Category 2 — M6 Road Network Intelligence (`19` files: `15` modified, `4` untracked)

- **Modified:**
  - `src/urbanpulse/accidents/evaluation.py`
  - `src/urbanpulse/accidents/exploratory.py`
  - `src/urbanpulse/accidents/modelling.py`
  - `src/urbanpulse/accidents/spatial_mapping.py`
  - `backend/app/schemas/accidents.py`
  - `backend/app/services/accidents_service.py`
  - `frontend/src/types/accidents.ts`
  - `frontend/src/pages/AccidentIntelligence.tsx`
  - `frontend/src/test/accidents.test.tsx`
  - `tests/integration/test_m1_5_api_reliability.py` *(updated `/api/v1/geospatial/roads/summary` expectation from `404` → `200`)*
  - `tests/integration/test_m6_2_accident_warehouse.py`
  - `tests/integration/test_m6_3_accident_eda_warehouse.py`
  - `tests/integration/test_m6_4_accident_modelling_warehouse.py`
  - `tests/integration/test_m6_5_accident_evaluation_warehouse.py`
  - `tests/integration/test_m6_6_accidents_api.py`
- **Untracked:**
  - `src/urbanpulse/accidents/road_network.py`
  - `scripts/run_m6_2_acquire_kolkata_roads.py`
  - `docs/M6_COMPLETION_DATA_RECOVERY_PLAN.md`
  - `docs/M6_ROAD_NETWORK_COMPLETION_REPORT.md`

### Category 3 — M7 Transit Data Engineering & EDA (`20` untracked files)

- **Source (`src/urbanpulse/transit/`):** `__init__.py`, `data_loader.py`, `ingestion.py`, `models.py`, `validation.py`, `warehouse.py`, `exploratory.py`, `features.py`
- **Scripts:** `scripts/run_m7_2_transit_data_engineering.py`, `scripts/run_m7_3_transit_eda_features.py`
- **Tests:** `tests/unit/test_m7_2_transit_engineering.py`, `tests/unit/test_m7_3_transit_features.py`, `tests/integration/test_m7_2_transit_warehouse.py`, `tests/integration/test_m7_3_transit_warehouse.py`
- **Docs:** `docs/M7_DATA_FEASIBILITY_REPORT.md`, `docs/M7_2_TRANSIT_DATA_ENGINEERING.md`, `docs/M7_2_INDEPENDENT_DATA_AUDIT.md`, `docs/M7_2_DST_RESOLUTION.md`, `docs/M7_3_TRANSIT_EDA_FEATURE_ENGINEERING.md`, `docs/M7_3_INDEPENDENT_AUDIT.md`

### Category 4 — M7 Transit Forecasting Models (`6` untracked files)

- `src/urbanpulse/transit/modelling.py`
- `scripts/run_m7_4_transit_modelling.py`
- `tests/unit/test_m7_4_transit_modelling.py`
- `tests/integration/test_m7_4_transit_modelling_warehouse.py`
- `docs/M7_4_TRANSIT_DEMAND_FORECASTING.md`
- `docs/M7_4_INDEPENDENT_AUDIT.md`

### Category 5 — M7 Transit API & Dashboard (`13` files: `3` modified, `10` untracked)

- **Modified:** `backend/app/main.py`, `frontend/src/App.tsx`, `frontend/src/api/client.ts` *(shared with M4.9 & M8.3)*
- **Untracked:**
  - `backend/app/api/transit.py` *(shared with M8.3)*
  - `backend/app/schemas/transit.py` *(shared with M8.2/M8.3)*
  - `backend/app/services/transit_service.py` *(shared with M8.2/M8.3)*
  - `frontend/src/types/transit.ts` *(shared with M8.3)*
  - `frontend/src/pages/TransitIntelligence.tsx` *(shared with M7.6/M8.3/M8.5)*
  - `frontend/src/test/transit.test.tsx` *(shared with M7.6/M8.3/M8.5)*
  - `tests/unit/test_m7_5_transit_api_service.py`
  - `tests/integration/test_m7_5_transit_api.py`
  - `docs/M7_5_TRANSIT_API_DASHBOARD.md`
  - `docs/M7_5_INDEPENDENT_AUDIT.md`

### Category 6 — M7.6 Live Browser QA (`2` untracked docs)

- `docs/M7_6_TRANSIT_LIVE_QA.md`
- `docs/M7_6_INDEPENDENT_AUDIT.md`
- *(Hardening edits from M7.6 are already integrated inside `frontend/src/pages/TransitIntelligence.tsx` and `frontend/src/test/transit.test.tsx`.)*

### Category 7 — M8 Explainable AI (`11` untracked files)

- `src/urbanpulse/transit/explainability.py`
- `scripts/run_m8_2_transit_xai.py`
- `tests/unit/test_m8_2_xai_engine.py`
- `tests/integration/test_m8_2_xai_service.py`
- `tests/integration/test_m8_3_xai_api.py`
- `docs/M8_1_XAI_FEASIBILITY_REPORT.md`
- `docs/M8_2_XAI_ENGINE.md`
- `docs/M8_3_XAI_API_DASHBOARD.md`
- `docs/M8_4_INDEPENDENT_AUDIT.md`
- `docs/M8_5_XAI_DISPLAY_PRECISION.md`
- `docs/M8_6_FINAL_VERIFICATION.md`
- *(API/UI integrations are included in the shared Category 5 files listed above.)*

### Category 8 — Documentation & Project-Wide Audit (`1` untracked file + this report)

- `docs/FINAL_M1_M6_AUDIT.md`
- `docs/GITHUB_UPLOAD_AUDIT_M1_M8.md` *(created by this audit)*
- *(Recommended pre-upload updates: `README.md` and `docs/API_REFERENCE.md`; see Section 6.)*

---

## 3. Files Safe to Upload

- **All `28` modified tracked source/test files** — largest file is `frontend/src/pages/AirQualityForecasting.tsx` at `39,293` bytes (`~38.4 KiB`). Zero large binaries, zero secrets.
- **All `56` untracked source, script, test, and documentation files** — **after** sanitizing the `50` hardcoded local Windows paths in `12` M7/M8 documentation files (detailed in Section 5).
- **Artifact Policy Consistency:** Across all four existing commits (`8a6e1eb`, `3bc4f2e`, `ff5afc1`, `bb050fd`), **zero** files under `artifacts/` or `data/` (other than `.gitkeep`) are tracked. Analytical summaries and metrics are published in `docs/*.md`, while datasets, warehouses, models, and JSON reports are reproduced locally via `scripts/run_*.py`.

---

## 4. Files That Must Remain Excluded (Verified via `git check-ignore -v`)

| Path / Pattern | `.gitignore` Rule | Reason |
| --- | --- | --- |
| `.env`, `frontend/.env` | `.gitignore:38:.env` | Local environment config & secrets (`OPENAQ_API_KEY`). |
| `.venv/` | `.gitignore:24:.venv/` | Local Python virtual environment. |
| `frontend/node_modules/` | `.gitignore:93:frontend/node_modules/` | Node package dependencies (`npm ci` from lockfile). |
| `frontend/dist/` | `.gitignore:94:frontend/dist/` | Generated Vite production build output. |
| `data/raw/geospatial/osm/eastern-zone-latest.osm.pbf` | `.gitignore:45:data/raw/*` | Raw Geofabrik OSM PBF (`~237.1 MiB`) — exceeds GitHub's `100 MiB` file limit. |
| `data/warehouses/urbanpulse.duckdb` | `.gitignore:63:*.duckdb` | Local DuckDB warehouse binary. |
| `data/raw/*`, `data/processed/*`, `data/curated/*` (`*.parquet`, `*.tif`, `*.geojson`) | `.gitignore:45–75` | Large datasets including `nyc_mta_features_train.parquet` (`~111 MB`), `metr_la` Parquets/CSV, OpenAQ raw JSONs, Copernicus DEM & flood rasters. |
| `artifacts/models/*` (`*.joblib`) | `.gitignore:80:artifacts/models/*` | Serialized ML models (e.g., `m7_4_random_forest_h1.joblib` `~16.4 MB` × 5, plus M3/M4 models). |
| `artifacts/reports/*` | `.gitignore:82:artifacts/reports/*` | Generated local JSON manifests & reports (`m8_2_global_xai.json`, `m7_4_evaluation_report.json`, etc.), excluded per established M1–M6 repository convention and reproducible via `scripts/`. |
| `__pycache__/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `logs/` | `.gitignore` | Runtime caches and temporary logs. |

---

## 5. Security & Repository Hygiene Findings

### Passed Checks
- **Secrets & Credentials:** **PASS** — Regex scan across all `84` candidate files found **`0` real secrets**, API keys, tokens, or private keys. The single match in `src/urbanpulse/ingestion/openaq.py:45` is an instructional placeholder string (`"3) Add OPENAQ_API_KEY=your_key to your local .env file (never commit .env)."`).
- **`.env` Exclusion:** **PASS** — Both `.env` and `frontend/.env` match `.gitignore:38:.env` and do not appear in `git status`.
- **Large Files, Caches & Temp Scripts:** **PASS** — Largest upload candidate is `39,293` bytes (`AirQualityForecasting.tsx`). No temporary audit scripts exist inside the repository, no duplicate files were found, and no `.venv`, `node_modules`, DuckDB, Parquet, or `.joblib` files are unignored.

### Action Required Before Upload
- **Hardcoded Local Windows Paths & Username (`50` occurrences in `12` untracked M7/M8 docs + `2` legacy tracked docs):**
  - Untracked M7/M8 docs contain `file:///C:/Users/<user>/OneDrive/Documents/UrbanPulse-AI/...` links and `C:\Users\<user>\package.json` references that expose a local Windows username and produce broken links on GitHub (especially links pointing to gitignored `artifacts/` and `data/` files):
    - `docs/M7_4_INDEPENDENT_AUDIT.md` (`5`)
    - `docs/M7_4_TRANSIT_DEMAND_FORECASTING.md` (`5`)
    - `docs/M7_5_INDEPENDENT_AUDIT.md` (`9`)
    - `docs/M7_5_TRANSIT_API_DASHBOARD.md` (`3`)
    - `docs/M7_6_INDEPENDENT_AUDIT.md` (`4`)
    - `docs/M7_6_TRANSIT_LIVE_QA.md` (`2`)
    - `docs/M8_1_XAI_FEASIBILITY_REPORT.md` (`1`)
    - `docs/M8_2_XAI_ENGINE.md` (`5`)
    - `docs/M8_3_XAI_API_DASHBOARD.md` (`4`)
    - `docs/M8_4_INDEPENDENT_AUDIT.md` (`4`)
    - `docs/M8_5_XAI_DISPLAY_PRECISION.md` (`4`)
    - `docs/M8_6_FINAL_VERIFICATION.md` (`4`)
  - Legacy already-tracked docs also contain `1` occurrence each:
    - `docs/MODULE_4_STAGE_9_GROUND_TRUTH_AUDIT.md` (`1`)
    - `docs/MODULE_5_FINAL_REPORT.md` (`1`)
  - **Recommended Remediation:** Convert `file:///` links targeting tracked files to repository-relative links (`../src/...`, `../backend/...`, `../frontend/...`, `../tests/...`, or sibling `M*.md`), convert links targeting gitignored `artifacts/` or `data/` files into inline code spans (`` `artifacts/...` ``), and replace `C:\Users\<user>\package.json` with `<USER_HOME>\package.json`.

### Minor Non-Blocking Note
- `frontend/src/App.tsx:214` (previously `208`) still displays the header badge `KOLKATA · M2.8`. Optional cosmetic update; does not block publication.

---

## 6. Recommended `README.md` & `docs/API_REFERENCE.md` Updates

Both `README.md` and `docs/API_REFERENCE.md` are behind the verified M8 implementation:

### `README.md` Updates Recommended
1. **Status Badge & Overview:** Update from "Modules 1–5 | M6 Partial / 77 routes / 11 pages" to Modules `1–8` (`M4.9 COMPLETE`, `M6 CASE_B_RELATIVE_ROAD_RISK` with `CASE_A BLOCKED`, `M7 NYC MTA Benchmark + Kolkata Static GTFS`, `M8 XAI FROZEN`), **`88` FastAPI route decorators** (`10` `accidents`, `10` `aq_forecast`, `3` `config`, `9` `eda`, `7` `flood`, `8` `geospatial`, `8` `ingestion`, `7` `pipeline`, `8` `traffic`, `10` `transit`, `8` `warehouse`), and **`12` React dashboard pages**.
2. **System Architecture Diagram & Repository Structure:** Add `src/urbanpulse/transit/` (M7 & M8), `backend/app/api/transit.py`, `TransitIntelligence.tsx`, `OpenAQ` (`COMPLETE`), `Geofabrik OSM Roads` (`33,881` segments / `4,125.424 km`), `NYC MTA` (`386`-station cohort), and `Kolkata GTFS` (`733` stops); move M4–M8 out of the dashed `FUTURE DEVELOPMENT` block (leaving M9–M11 planned).
3. **Completed Module Summaries:**
   - **M4.9:** Update from `PARTIAL` (`station 8172`) to `COMPLETE` (`52,303` OpenAQ rows, `13` active stations, `6/6` pollutants in `µg/m³`, `51,606` matched pairs, `73` evaluated `(station_id, parameter)` pairs, `GET /api/v1/aq-forecast/ground-truth`).
   - **M6:** Update from `CASE_C_INSUFFICIENT_DATA` / `0` roads to `CASE_B_RELATIVE_ROAD_RISK` (`33,881` road segments, `4,125.424 km`, `RELATIVE_ROAD_EXPOSURE_NOT_ACCIDENT_HOTSPOT`), explicitly noting `kolkata_accident_observations = 0` rows and `CASE_A_HOTSPOT_DETECTION = BLOCKED`.
   - **M7 (New Section):** Document dual-track scope — `NYC MTA` hourly ridership benchmark (`386`-station `>=95%` coverage cohort, `1h/3h/6h/12h/24h` horizons, `HistGradientBoosting` for `1h–12h` and `RandomForest` for `24h`, `DST_FALLBACK_UPSTREAM_COLLAPSED` limitation) kept strictly separate from `Kolkata GTFS` static infrastructure (`733` stops across `141` wards, `forecasting_supported: false`).
   - **M8 (New Section):** Document `FROZEN` Explainable AI engine — pure-NumPy Saabas tree-path local attributions (unrounded API values + M8.5 precision-aware formatting) and validation-only permutation importance, with explicit non-causal disclosure and NYC-only scope.
4. **Dataset Reproduction Commands:** Add `scripts/run_m6_2_acquire_kolkata_roads.py`, `scripts/run_m7_2_transit_data_engineering.py`, `scripts/run_m7_3_transit_eda_features.py`, `scripts/run_m7_4_transit_modelling.py`, and `scripts/run_m8_2_transit_xai.py`.
5. **Testing & Verification Snapshot:** Update from M6.8 (`190` pytest / `23` Vitest / `107` MyPy files) to M8.6 (`214 passed` pytest, `0` Ruff, `0` MyPy across `121` files, `pip check` clean, `24 passed` across `7` Vitest files, `0` `tsc` errors, `vite build` succeeded; note Vitest Windows sandbox `EPERM` env behavior).
6. **Honest Limitations & Roadmap:** Remove stale statements ("OpenAQ `PENDING_CREDENTIALS`", "OSM roads `UNAVAILABLE`", "No Predictive Models Yet"); add M7 DST/NYC-vs-Kolkata/pooled-`R²`/Manhattan-RMSE caveats and M8 Saabas/non-causal/pre-clipping caveats; update roadmap to `M9–M11` planned.
7. **Documentation Index:** Add `M4_9_COMPLETION_*.md`, `M6_ROAD_NETWORK_COMPLETION_REPORT.md`, `FINAL_M1_M6_AUDIT.md`, and the M7/M8 reports.

### `docs/API_REFERENCE.md` Updates Recommended
- Currently reports `51` total routes and omits Module 4 `/api/v1/aq-forecast/*` (`10` routes including `/ground-truth`), the updated M6 `CASE_B` road-network status, the updated `/api/v1/geospatial/roads/summary` (`200`), and Module 7/8 `/api/v1/transit/*` (`10` routes). Update total route count to **`88`**.

---

## 7. Proposed Commit Sequence (`5` Logical Commits)

1. **`Complete M4.9: Multi-station OpenAQ ground-truth validation (13 stations, 6 pollutants)`**
   - M4.9 backend, frontend, test, and doc files (hunk-staging only `getAqGroundTruth` / `AQGroundTruthValidationResponse` in `frontend/src/api/client.ts`).
2. **`Complete M6 road network acquisition (Geofabrik OSM) and CASE_B relative road exposure`**
   - `src/urbanpulse/accidents/road_network.py`, `scripts/run_m6_2_acquire_kolkata_roads.py`, modified M6 modules/API/UI/tests, `tests/integration/test_m1_5_api_reliability.py`, `docs/M6_COMPLETION_DATA_RECOVERY_PLAN.md`, `docs/M6_ROAD_NETWORK_COMPLETION_REPORT.md`, and `docs/FINAL_M1_M6_AUDIT.md`.
3. **`Add Module 7 (M7.1-M7.4): NYC MTA transit benchmark pipeline, EDA, features, and models`**
   - `src/urbanpulse/transit/` (all modules except `explainability.py`), `scripts/run_m7_{2,3,4}_*.py`, M7.2–M7.4 unit/integration tests, and sanitized M7.1–M7.4 docs.
4. **`Add Module 7.5-7.6 & Module 8: Transit API, dashboard, and frozen XAI engine`** *(optionally split into 4a: `explainability.py`, `run_m8_2_transit_xai.py`, `test_m8_2_xai_engine.py`, `docs/M8_1`–`M8_2`; and 4b: shared `transit` API/UI files, `main.py`, `App.tsx`, `client.ts` transit hunks, remaining M7.5–M8.6 tests & docs)*
   - Keeping `backend/app/*/transit.py` and `TransitIntelligence.tsx` together in one API+UI commit avoids fragile partial-file hunk splits while keeping every commit green and independently testable.
5. **`Update README, API reference, and sanitize doc links for M1-M8 release`**
   - Updated `README.md`, updated `docs/API_REFERENCE.md`, sanitized relative links in any remaining docs (plus optional 2 legacy M4/M5 docs), and `docs/GITHUB_UPLOAD_AUDIT_M1_M8.md`.

---

## 8. Upload Readiness Verdict

**`CONDITIONALLY READY — REQUIRES PRE-UPLOAD SANITIZATION & README UPDATE`**

- Remote and local `main` are identically synced at `bb050fd` (`0` divergence).
- Zero secrets, zero large binaries, and full M8.6 verification passed (`214` pytest, `24` Vitest, Ruff, MyPy, `pip check`, `tsc`, `vite build`).
- **Before staging and pushing, request approval to:**
  1. Replace the `50` hardcoded local Windows `file:///` / `<USER_HOME>` paths in the `12` untracked M7/M8 docs (and optionally the `2` legacy M4/M5 docs).
  2. Update `README.md` and `docs/API_REFERENCE.md` to reflect completed M4.9, M6 `CASE_B`, M7, and frozen M8.
  3. Execute the proposed logical commit sequence and push to `origin/main`.
