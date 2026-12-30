# Module 7.3 — Independent Technical Audit Report (READ-ONLY)

**Audit Date:** `2026-12-24`  
**Audit Mode:** Read-Only Independent Verification (zero files, datasets, views, or tests modified)  
**Target Output:** `docs/M7_3_INDEPENDENT_AUDIT.md`

---

## Summary Verdict Table

| Audit Area | Status | Key Finding |
| --- | --- | --- |
| **1. Temporal Split Integrity** | **`PASS`** | Global chronological `70 / 15 / 15` splits; `0` station-time overlaps; cross-split targets masked (`<= tr_max` / `<= va_max`). |
| **2. Feature Leakage** | **`PASS`** | All lags (`1..168h`), rolling stats (`t-1..t-w`), calendar/holidays, and ERA5 weather (`origin t`) are strictly causal (`<= t`). |
| **3. DST & Missing Observations** | **`PASS`** | `2026-11-01T05:00:00Z` absent (`0` rows); `lag_1h` at `06:00Z` (`0` non-null) and `target_1h` at `04:00Z` (`0` non-null) remain `NaN`. |
| **4. Baseline Evaluation** | **`WARNING`** | `h=24` Persistence (`314.20`) < `h=1` (`329.72`) is genuine diurnal periodicity, **but** `seasonal_naive_lag24h`/`168h` used `t - 24h`/`t - 168h` rather than target-aligned `t + h - 24h`/`t + h - 168h`. |
| **5. Dataset & Cohort Integrity** | **`PASS`** | `386` primary (`>=95%`) + `42` lower-coverage stations verified; `0` duplicates; `0` fabricated zeros; Kolkata isolated (`0` ridership). |
| **6. Reproducibility & Tests** | **`PASS`** | `run_m7_3_transit_eda_features.py` reproduced exact counts; unit tests directly prove DST gap `NaN` preservation and split isolation. |

---

## Detailed Evidence & Calculations

### 1. Temporal Split Integrity (`PASS`)
- Independently verified across `nyc_mta_features_{train,val,test}.parquet`:
  - **Train**: `2,337,002` rows (`2025-12-01T05:00:00Z` → `2026-08-13T15:00:00Z`).
  - **Val**: `502,110` rows (`2026-08-13T16:00:00Z` → `2026-10-07T09:00:00Z`).
  - **Test**: `502,262` rows (`2026-10-07T10:00:00Z` → `2026-12-01T04:00:00Z`).
- Global split (not per-station): `overlap(train, val) = 0`, `overlap(val, test) = 0`.
- Cross-split target masking verified: `max(origin + 24h) <= train_max` (`True`) and `<= val_max` (`True`).

### 2. Feature Leakage (`PASS`)
- Exact UTC joins (`timestamp_utc + k hours` for lags; `timestamp_utc - h hours` for targets) prevent future leakage.
- Rolling means/stds (`ridership_roll_mean_3h`, `ridership_roll_std_3h`, `ridership_roll_mean_past_anchors`, `ridership_roll_std_past_anchors`) are computed strictly over `[lag_1h..lag_24h]` (`<= t - 1h`), never using `ridership(t)` or future values.
- US Federal Holidays (`US_FEDERAL_HOLIDAYS_2025_2026`) use the deterministic 2025–2026 OPM calendar; weather covariates (`temperature_2m`, `precipitation`, `wind_speed_10m`) are ERA5 reanalysis at origin `t` (never future `t + h`).

### 3. DST & Missing Observations (`PASS`)
- `2026-11-01T05:00:00Z` (`DST_FALLBACK_UPSTREAM_COLLAPSED`) has **`0` rows** across all splits.
- At `2026-11-01T06:00:00Z`, `ridership_lag_1h` has **`0` non-null rows** (`100% NaN`); at `2026-11-01T04:00:00Z`, `target_1h` has **`0` non-null rows** (`100% NaN`). Zero interpolation or zero-filling occurred.

### 4. Baseline Evaluation (`WARNING`)
- Independently verified on `nyc_mta_features_val` (`h=1`: `n = 493,781`, `persistence_t RMSE = 329.72`; `h=24`: `n = 484,055`, `persistence_t RMSE = 314.20`, `seasonal_naive_lag24h RMSE = 475.50`).
- **Why `h=24` Persistence (`314.20`) < `h=1` Persistence (`329.72`)**: At `h=24`, `ridership(t)` predicts `ridership(t + 24h)` — the **exact same hour of day** 24 hours later — whereas at `h=1`, `ridership(t)` predicts 1 hour later across steep rush-hour ramps.
- **Corrective Action for M7.4**: In `evaluate_validation_baselines()`, `seasonal_naive_lag24h` used `ridership(t - 24h)` (which is `48h` before `t + 24h`!) and `seasonal_naive_lag168h` used `ridership(t - 168h)` (`192h` before `t + 24h`). In **M7.4**, define Seasonal Naive relative to target `t + h`: `ridership(t + h - 24h)` (24h seasonal naive) and `ridership(t + h - 168h)` (weekly seasonal naive).

### 5. Dataset & Cohort Integrity (`PASS`)
- `0` duplicate `(station_complex_id, timestamp_utc)` pairs across all `3,341,374` split rows (`386` primary stations); `42` lower-coverage stations retained in `m7_3_eda_report.json`; `0` explicit zeros; ERA5 documented as ~`25 km` grid; Kolkata (`733` stops, `0` ridership) strictly separate.

### 6. Reproducibility & Tests (`PASS`)
- `test_m7_3_transit_features.py` and `test_m7_3_transit_warehouse.py` meaningfully verify DST `NaN` preservation, cross-station isolation, cross-split target masking, and DuckDB view row counts (`199 passed`).

---

## Final Decision: **`APPROVED WITH DOCUMENTED LIMITATIONS`**

M7.3 has **zero data leakage, zero split overlap, and verified DST `NaN` integrity**. Proceed to **M7.4 (Transit Baseline & ML Forecasting)**, updating the Seasonal Naive baseline definition in M7.4 to target-aligned `ridership(t + h - 24h)` and `ridership(t + h - 168h)`.
