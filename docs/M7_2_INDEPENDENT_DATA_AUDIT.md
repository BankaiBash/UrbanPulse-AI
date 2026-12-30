# Module 7.2 — Independent Data Integrity Audit (READ-ONLY)

**Audit Date:** `2026-12-24`  
**Audit Mode:** Read-Only Independent Verification (no source files, datasets, reports, `.env`, or M1–M7.2 artifacts modified; nothing re-ingested or committed)  
**Target Output:** `docs/M7_2_INDEPENDENT_DATA_AUDIT.md`

---

## 1. MTA Aggregation Correctness (`5wq4-mkjj` vs. `nyc_mta_hourly_ridership.parquet`)

- **SoQL Query Audited (`src/urbanpulse/transit/ingestion.py`)**:
  - `$select`: `transit_timestamp, station_complex_id, station_complex, borough, latitude, longitude, SUM(ridership) AS ridership, SUM(transfers) AS transfers`
  - `$group`: `transit_timestamp, station_complex_id, station_complex, borough, latitude, longitude`
- **Live Raw vs. Parquet Verification (`station_complex_id = '1'`, `2026-06-15T08:00:00` local)**:
  - Raw API returned **`7` mutually exclusive `(payment_method, fare_class_category)` rows**:
    - `OMNY - Full Fare` (`1,747` / `159` transfers), `OMNY - Students` (`118` / `27`), `OMNY - Seniors & Disability` (`73` / `6`), `OMNY - Fair Fare` (`31` / `2`), `OMNY - Other` (`4` / `0`), `Metrocard - Unlimited 30-Day` (`3` / `0`), `Metrocard - Other` (`2` / `1`).
  - **Raw Sum**: `ridership = 1,978.0`, `transfers = 195.0`.
  - **Saved Parquet Row**: `timestamp_utc = 2026-06-15T12:00:00Z`, `timestamp_local = 2026-06-15T08:00:00-04:00`, `ridership = 1,978.0`, `transfers = 195.0`, `latitude = 40.775036`, `longitude = -73.91203`.
- **Conclusion**: `fare_class_category` and `payment_method` partition station-complex entries mutually exclusively. Summing `ridership` and `transfers` across `(transit_timestamp, station_complex_id, station_complex, borough, latitude, longitude)` introduces **zero double counting**, and `(station_complex_id, timestamp_utc)` uniquely identifies every row (`0` duplicates across all `3,679,805` rows; `0` coordinate or name changes across all `428` complexes).

---

## 2. Temporal Completeness & DST Audit (`2025-12-01` to `2026-11-30`)

- **Expected UTC Hours**: `2025-12-01T05:00:00Z` through `2026-12-01T04:00:00Z` = **`8,760` UTC hours** (365-day non-leap year).
- **Actual Distinct UTC Hours**: **`8,759`** in `nyc_mta_hourly_ridership` and **`8,759`** in `nyc_weather_hourly`.
- **Exact Missing UTC Hour in Both Datasets**: **`2026-11-01 05:00:00+00:00`**.
  - **Root Cause (DST Fall-Back Ambiguity)**: Both Socrata `5wq4-mkjj` and Open-Meteo (`timezone=America/New_York`) emit naive local wall-clock strings (`2026-11-01T01:00:00`) without `-04:00` / `-05:00` offsets. Localizing with `ambiguous=False` maps `01:00` deterministically to `EST` (`06:00:00+00:00` UTC), leaving `05:00:00+00:00` (`01:00 EDT`) absent (`2026-11-01 04:00Z` and `06:00Z` present).
  - **Spring-Forward DST (`2026-03-08`)**: Handled cleanly (`05:00Z` = `00:00 EST`, `06:00Z` = `01:00 EST`, `07:00Z` = `03:00 EDT`, `08:00Z` = `04:00 EDT`).

---

## 3. Station-Level Time Series Audit (`428` Station Complexes)

- **Overall Ridership Distribution (`n = 3,679,805` rows)**: `mean = 357.31`, `median = 136.0`, `max = 25,023.0` passengers/hour, `zero_pct = 0.0%` (sparse reporting: hours with `0` taps are omitted by upstream Socrata rather than emitted as `0.0`).
- **Consistency**: `0` duplicate `(station_complex_id, timestamp_utc)` pairs; `0` coordinate changes; `0` station name changes across the entire 12-month window.
- **Coverage Distribution**:
  - `>= 95%` hourly coverage (`<= 5%` missing hours): **`386 / 428` stations (`90.2%`)**.
  - `90%–95%` coverage: `33 / 428` stations (`7.7%`).
  - `< 90%` coverage (**`9 / 428` stations**): `202` (`7,297` h, `16.70%` missing), `282` (`7,525` h, `14.10%` missing), `201` (`7,553` h, `13.78%` missing), `199` (`7,631` h, `12.89%` missing), `TRAM2` (`7,740` h, `11.64%` missing), `286` (`7,757` h, `11.45%` missing), `287` (`7,758` h, `11.44%` missing), `TRAM1` (`7,771` h, `11.29%` missing), `288` (`7,791` h, `11.06%` missing).

---

## 4. Weather Matching Audit

- **Join Behavior**: Exact `timestamp_utc` many-to-one join (`1` weather row per UTC hour across `8,759` hours) -> **`3,679,805 / 3,679,805` (`100.0%`)** matched, **`0` weather nulls** in `nyc_mta_ridership_weather_aligned`.
- **Spatial & Epistemic Limitation**: Weather comes from **ECMWF ERA5 reanalysis (~`25 km` grid)** centered at `40.738136°N, -74.04254°W` (not direct airport/station anemometers). It captures city-wide NYC synoptic weather regimes across all 5 boroughs but cannot resolve hyper-local micro-climates.

---

## 5. Kolkata Separation Verification

- `kolkata_transit_stops`: **`733`** OSM infrastructure points (`source_type = INFRASTRUCTURE`, `city = kolkata`).
- `kolkata_transit_ward_summary`: **`141`** KMC wards (`100` wards with stops, `ridership_data_available = False`).
- **Zero** Kolkata ridership records exist, and **zero** NYC passenger data is mapped to Kolkata.

---

## 6. Forecasting Readiness Decision & M7.3 Recommendations

### **Classification: `READY WITH DOCUMENTED LIMITATIONS`**

1. **Forecasting Granularity**: Hourly station-complex entries (`passengers/hour`) for `BENCHMARK_CITY = new_york_city`, focusing primary evaluation on the **`386` high-coverage stations (`>= 95%` hourly completeness)** while flagging `< 90%` coverage stations (`9` complexes) separately.
2. **Missing-Hour Handling**: Reindex per station onto the `8,759`-hour UTC grid (excluding `2026-11-01 05:00Z` DST artifact) and explicitly distinguish sparse zero-tap hours from genuine station outages (never blindly fill multi-day closures with `0.0` without flagging).
3. **Chronological Split**: Strict time-based **`70% / 15% / 15%`** split (`~2025-12-01`–`2026-08-13` train, `~2026-08-14`–`2026-10-07` val, `~2026-10-08`–`2026-11-30` untouched test).
4. **Baselines & Horizons**: Evaluate **`1h, 3h, 6h, 12h, 24h`** horizons against **`Persistence`**, **`Historical Average` (train-only)**, **`24h Seasonal Naive`**, and **`168h Weekly Seasonal Naive`**.
5. **Exact Next Step (M7.3)**: Implement **M7 Stage 3: Transit Exploratory Data Analysis & Leakage-Safe Feature Engineering** (`src/urbanpulse/transit/exploratory.py` & `features.py`) on `nyc_mta_ridership_weather_aligned` plus Kolkata ward stop-accessibility EDA.
