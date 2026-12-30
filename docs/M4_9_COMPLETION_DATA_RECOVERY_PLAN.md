# M4.9 Completion Data Recovery Plan — Kolkata Air Quality Ground-Truth Validation

**Audit Date:** `2026-12-24`  
**Audit Mode:** Read-Only Source & API Investigation (zero code, `.env`, or dataset modifications)  
**API Reference:** OpenAQ v3 (`https://docs.openaq.org/api`)

---

## 1. Root-Cause Diagnosis: Why M4.9 Only Produced 744 Rows (`station_id = 8172`, `pm25`)

Our inspection of `src/urbanpulse/ingestion/openaq.py`, `kolkata_air_quality_stations.parquet` (`17` locations), `kolkata_air_quality_sensors.parquet` (`164` sensors), and live read-only probes against `https://api.openaq.org/v3` established **two distinct causes**:

### A. Upstream Sensor Availability in January 2025
- Of the `17` discovered stations:
  - `4` legacy stations stopped reporting between `2016` and `2022` (`716`, `910`, `2460`, `6310`).
  - `1` station (`8172`, `US Diplomatic Post: Kolkata`, `StateAir Kolkata`) reported `pm25` through `2025-03-04` and **did** have `744` hourly `pm25` records in January 2025 (`680 VALID`, `64 WARNING`).
  - `9` active CPCB/WBPCB stations (`5614`, `6946`, `6950`, `6981`, `10633`, `10844`, `10851`, `10904`, `10918`) list parent `datetime_first_utc` in `2018–2020`, **but their active v3 sensor IDs (`12234xxx–12235xxx`) have `0` hourly/raw records in January 2025** (verified live on Jadavpur `12235887` and Victoria `12235680`: `found: 0` on `/measurements/hourly`, `/hours`, and `/measurements` for `2025-01-01..2025-01-31`).
  - `3` newer WBPCB stations (`3409320`, `3409524`, `3409530`) started on `2025-02-18` / `2025-02-19`.

### B. Ingestion Pipeline Limitations in `src/urbanpulse/ingestion/openaq.py`
1. `max_stations: int = 10` truncated `17` discovered stations to the first `10`, **excluding `7` active CPCB/WBPCB stations** (`10844`, `10851`, `10904`, `10918`, `3409320`, `3409524`, `3409530`).
2. `page_limit: int = 100` and `max_pages_per_sensor: int = 10` (vs. OpenAQ v3 max `limit=1000`), capping a sensor at `1,000` rows per run.
3. No `datetime_first_utc` / `datetime_last_utc` sensor pre-filtering (queries retired `2016–2022` stations unnecessarily).
4. No `x-ratelimit-remaining` / `x-ratelimit-reset` header inspection for adaptive throttling.

---

## 2. Live-Verified Multi-Pollutant Availability Beyond January 2025

| Source | Classification | Coverage & Pollutants | Can Resolve M4.9 Blocker? |
| --- | --- | --- | --- |
| **OpenAQ v3 — 12 Active CPCB/WBPCB Stations** (`https://api.openaq.org/v3`, `CC BY 4.0`) | `AVAILABLE` *(API key already configured locally)* | `72` target sensors across `12` stations (`5614, 6946, 6950, 6981, 10633, 10844, 10851, 10904, 10918, 3409320, 3409524, 3409530`) covering **`pm25, pm10, no2, so2, co, o3`** from **late Feb 2025 – Dec 2026**. Verified live: Jadavpur `12235887` (`168` h in Mar 1–7, 2025; `484` h in Dec 1–23, 2026) and Victoria `12235680` (`167` h; `482` h). | **YES** — unlocks multi-station, 6-pollutant `REAL_OBSERVED` ground-truth validation. |
| **Open-Meteo CAMS Air Quality API** (`https://air-quality-api.open-meteo.com/v1/air-quality`, `CC BY 4.0`, no key) | `AVAILABLE` | Hourly `MODEL_PREDICTED` CAMS (`pm2_5, pm10, nitrogen_dioxide, sulphur_dioxide, carbon_monoxide, ozone`) for matching **March 2025** / **December 2026** windows. | **YES** — provides paired `MODEL_PREDICTED` series for the exact active OpenAQ window. |
| **CPCB CCR / `data.gov.in` Direct Portal** (`https://airquality.cpcb.gov.in/`, `GODL`) | `REQUIRES_API_ACCESS` / `RESTRICTED` | Interactive portal; bulk historical API requires `data.gov.in` key or manual export. | **Not needed** since OpenAQ v3 already mirrors all 12 CPCB/WBPCB stations cleanly. |

---

## 3. Resumable Incremental Ingestion Design & Staged Recovery Plan

1. **Stage A1 — Harden `openaq.py` Ingestion**:
   - Remove the `max_stations=10` truncation (process all active stations overlapping `[start_date, end_date]`).
   - Use OpenAQ v3 `limit=1000` pagination, chunk multi-month ranges into 30–90 day windows (per OpenAQ v3 docs recommendation to avoid `408` timeouts), and inspect `x-ratelimit-remaining` / `x-ratelimit-reset` headers.
   - Maintain checkpointed per-sensor state (`last_ingested_utc`) with idempotent `observation_id` deduplication.
2. **Stage A2 — Ingest Active Window (`2025-03-01` to `2025-03-31` and/or `2026-11-01` to `2026-12-23`)**:
   - Pull all `12` CPCB/WBPCB stations × `6` pollutants (`pm25, pm10, no2, so2, co, o3`) as `REAL_OBSERVED`.
   - Pull matching Open-Meteo CAMS hourly predictions as `MODEL_PREDICTED` (strictly separated provenance).
3. **Stage A3 — Re-Run M4.9 Multi-Station, Multi-Pollutant Validation**:
   - Compute per-station and per-pollutant `MAE`, `RMSE`, `Bias`, `Pearson r`, `Spearman ρ`, and spatial representativeness diagnostics across Kolkata/Howrah, upgrading M4.9 from `PARTIAL` (`1` station, `1` pollutant) to **`COMPLETE`**.
