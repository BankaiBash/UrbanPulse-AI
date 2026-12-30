# UrbanPulse AI — Independent Final Project Audit (M1–M6)

**Audit Date:** `2026-12-24`  
**Audit Mode:** Read-Only Independent Verification (no code, datasets, `.env`, or Git history modified)

---

## 1. VERIFIED COMPLETE

- **Modules 1–5 (`M1`–`M5`)**:
  - Preserved intact; `git diff --stat` confirms zero unintended changes to M1–M5 core logic or datasets (only `tests/integration/test_m1_5_api_reliability.py` was updated to reflect `GET /api/v1/geospatial/roads/summary` returning HTTP `200` now that `kolkata_roads` is populated).
- **Module 4.9 (`COMPLETE` — Multi-Station OpenAQ Ground-Truth Validation)**:
  - **OpenAQ Parquet (`kolkata_air_quality_observations.parquet`)**: **`52,303` `REAL_OBSERVED` rows** (`2024-12-31T23:30:00Z` to `2025-03-31T23:30:00Z`), **`13` active stations** (`12` CPCB/WBPCB + `8172` US Diplomatic Post), **all `6` pollutants (`co, no2, o3, pm10, pm25, so2`)** in **`µg/m³`**.
  - **Matched Validation (`kolkata_m4_9_ground_truth_matched` / `kolkata_m4_9_matched_timeseries.parquet`)**: **`51,606` matched hourly pairs**, **`73` evaluated `(station_id, parameter)` pairs**, strict provenance separation (`openaq_provenance = REAL_OBSERVED`, `cams_provenance = MODEL_PREDICTED`), ~`45 km` CAMS grid documented, `jan_2025_baseline` (`station 8172`, `n = 675`) preserved.
  - **API & Frontend**: `GET /api/v1/aq-forecast/ground-truth` + `AirQualityForecasting.tsx` M4.9 Ground-Truth Validation section verified live.
- **Module 6 Road Network & `CASE_B_RELATIVE_ROAD_RISK` (`COMPLETE` for Road Exposure)**:
  - **Raw Geofabrik PBF (`eastern-zone-latest.osm.pbf`)**: **`248,644,872` bytes**, MD5 `f0fb3092a804049e4ca5b41c79e83118` (`md5_verified = True`), `ODbL`.
  - **Extracted Roads (`kolkata_roads.parquet` / DuckDB `kolkata_roads`)**: **`33,881` road segments**, **`4,125.424 km`**, clipped to `141` KMC wards (`186.573 km²`), `1,365` H3 Res 8 cells.
  - **Modelling & Evaluation**: `modelling_case = CASE_B_RELATIVE_ROAD_RISK`, `output_type = RELATIVE_ROAD_EXPOSURE_NOT_ACCIDENT_HOTSPOT`, `relative_road_risk_index` populated across `141/141` wards, while `kolkata_accident_observations = 0` rows and `hotspot_z_score = 141/141 NULL`.
- **Verification Snapshot**:
  - `pytest -q`: **`191 passed`**, `1` upstream `StarletteDeprecationWarning`
  - `ruff check src backend tests`: `All checks passed!`
  - `mypy src backend`: `Success: no issues found in 108 source files`
  - `pip check`: `No broken requirements found.`
  - `vitest run`: `6` files, **`23 passed`**
  - `tsc --noEmit` & `vite build`: Passed (exit `0`)
  - **Live Browser QA (`1440×900` & `390×844`)**: `0` console errors, `0` HTTP `>= 400` errors, `0` mobile horizontal overflow.

---

## 2. PARTIALLY COMPLETE / BLOCKED

- **Module 6 `CASE_A_HOTSPOT_DETECTION` (`BLOCKED` for Kolkata)**:
  - `kolkata_accident_observations` has **`0` rows** (`UNAVAILABLE`), `hotspot_z_score` is **`100% NULL`**, and `supervised_model_evaluation` is `NOT_APPLICABLE_NO_LABELS`.
  - Unlocking `CASE_A` for Kolkata requires a formal academic/RTI request to **Kolkata Police-Traffic (Lalbazar)** for geocoded crash coordinates, or explicitly ingesting an out-of-city `BENCHMARK_CITY` dataset (NYC / UK STATS19).

---

## 3. ISSUES FOUND

1. **Non-blocking**: `4` retired OpenAQ stations (`716, 910, 2460, 6310`) have no 2025 data because they stopped reporting between `2016` and `2022`.
2. **Non-blocking**: CARTO basemap tiles in Leaflet show an upstream `API KEY` watermark on background tiles (all KMC ward & H3 overlays render cleanly).
3. **Uncommitted local work**: `M4.9` recovery and `M6` road-network acquisition changes (`26` modified, `6` new files + this audit report) are currently uncommitted in the working tree as requested (`do not commit, push or deploy`).

---

## 4. EXACT NEXT STEP FOR M7

- **M1–M6 Roadmap Decision**: Modules 1–5 and M4.9 are **COMPLETE**, and Module 6 is **COMPLETE for `CASE_B_RELATIVE_ROAD_RISK`** with **`CASE_A_HOTSPOT_DETECTION` honestly documented as `BLOCKED`** (ready to commit/push M4.9 + M6 road-network updates whenever desired).
- **Next Step (Module 7 — Public Transport Demand Forecasting)**: Begin with **M7 Prompt 1: Read-Only Data Audit & Feasibility Assessment** to verify whether Kolkata Metro/WBTC open ridership or GTFS feeds exist vs. selecting an explicitly labeled `BENCHMARK_CITY` dataset (e.g., **NYC MTA Subway Hourly Ridership**).
