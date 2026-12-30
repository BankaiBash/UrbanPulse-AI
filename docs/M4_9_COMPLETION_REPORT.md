# M4.9 Completion Report — Multi-Station OpenAQ Ground-Truth Validation

**Completion Date:** `2026-12-24`  
**Final M4.9 Classification:** **`COMPLETE`** *(13 active 2025 stations evaluated across all 6 canonical pollutants = 73 evaluated station-pollutant pairs; 4 retired 2016–2022 stations explicitly documented as inactive prior to 2025)*

---

## 1. Ingestion Hardening (`src/urbanpulse/ingestion/`)

- **`openaq.py`**:
  - Removed `max_stations=10` truncation (`max_stations: int | None = None`), enabling ingestion across all `17` discovered Kolkata/Howrah locations.
  - Increased `page_limit` from `100` to OpenAQ v3 maximum `1000` and `max_pages_per_sensor` to `50`.
  - Added `_sensor_overlaps_window()` pre-filtering to skip sensors whose `datetime_first_utc` / `datetime_last_utc` do not intersect the target window.
  - Added incremental/resumable per-sensor checkpointing (`resume=True`) while preserving all existing January 2025 records (`observation_id` deduplication).
- **`http_client.py`**:
  - Added `Retry-After` / `x-ratelimit-reset` backoff handling on HTTP `429` / `5xx` and adaptive throttling when `x-ratelimit-remaining <= 2` (without logging API keys or headers).

---

## 2. Verified Ingested Data & Strict Provenance Separation

| Dataset | Provenance | Coverage | Volume & Quality |
| --- | --- | --- | --- |
| **OpenAQ v3 Stations** (`kolkata_air_quality_observations.parquet`) | `REAL_OBSERVED` | `13` active stations (`12` CPCB/WBPCB stations Mar 1–31, 2025 + `8172` US Diplomatic Post Jan 1 – Mar 4, 2025) | **`52,303` rows** (`744` Jan 2025 + `51,559` Mar 2025 net new; `52,007 VALID`, `296 WARNING`, **`0` rejected**), all in `µg/m³` |
| **Open-Meteo CAMS** (`kolkata_air_quality_cams.parquet` + `kolkata_air_quality_cams_mar_2025.parquet`) | `MODEL_PREDICTED` | Jan 1–31, 2025 (`744` h) + Mar 1–31, 2025 (`744` h) at `22.599998°N, 88.399994°E` (~`45 km` grid) | `1,488` hourly grid timestamps across `6` pollutants (`pm25, pm10, no2, so2, co, o3`) |
| **Matched Validation Series** (`kolkata_m4_9_matched_timeseries.parquet` / DuckDB `kolkata_m4_9_ground_truth_matched`) | Strictly tagged `openaq_provenance=REAL_OBSERVED` vs `cams_provenance=MODEL_PREDICTED` | `51,606` matched hourly station-pollutant pairs | `73` evaluated `(station_id, parameter)` pairs |

---

## 3. Key Multi-Station Validation Findings

- **All `6/6` Canonical Pollutants Evaluated**: `co`, `no2`, `o3`, `pm10`, `pm25`, `so2`.
- **All `13/13` Active 2025 Stations Evaluated**: `0` active stations missing (`4` retired stations `716`, `910`, `2460`, `6310` stopped reporting in `2016–2022`).
- **Temporal Coverage**: `11` of `12` CPCB/WBPCB stations achieved `~88%–99%` coverage across March 2025; Fort William (`6981`) stopped reporting after `2025-03-19` (`~60%` coverage).
- **Selected CAMS vs. Station Discrepancies**:
  - `pm25` (March 2025): Moderate correlation (`r = 0.50–0.56` at Victoria `10633` & Ghusuri `10844`) with smaller bias (`-3.76` to `+2.72 µg/m³`) than January 2025 US Diplomatic Post (`8172`, `n = 675`, `Bias = -40.34 µg/m³`, `r = 0.6833` — preserved in `jan_2025_baseline`).
  - `o3` (Victoria `10633`): High temporal correlation (`r = 0.8172`) paired with a systematic positive CAMS overprediction (`Bias = +80.26 µg/m³`).
  - `no2` & `so2`: Weak correlation (`r = -0.12` to `+0.10`), demonstrating that ~`45 km` CAMS cannot resolve street/industrial plumes.

---

## 4. API, Dashboard & Verification

- **FastAPI Endpoint**: Added `GET /api/v1/aq-forecast/ground-truth` (`station_id`, `pollutant`, `limit`) serving all `73` comparison rows and matched OpenAQ vs. CAMS hourly time series.
- **React Dashboard**: Updated `AirQualityForecasting.tsx` with the **M4.9 Ground-Truth Validation** section (classification badge, interactive station selector, OpenAQ vs. CAMS line chart, station metrics table, and provenance footer).
- **Checks**:
  - `ruff check src backend tests`: Passed
  - `mypy src backend`: `0` issues across `107` source files
  - `pip check`: `No broken requirements found.`
  - `vitest run`: `6` test files, `23` tests passed
  - `tsc --noEmit` & `vite build`: Passed
