# Module 7.3 — Transit Exploratory Data Analysis & Leakage-Safe Feature Engineering

**Modules:** `src/urbanpulse/transit/exploratory.py`, `src/urbanpulse/transit/features.py`  
**CLI Entry Point:** `scripts/run_m7_3_transit_eda_features.py`  
**EDA Report:** `artifacts/reports/transit/m7_3_eda_report.json`  
**Feature Manifest:** `data/curated/transit/feature_manifest.json`

---

## 1. Exploratory Data Analysis (`n = 3,679,805` rows, `428` complexes, `8,759` UTC hours)

- **Station Coverage Cohorts**:
  - **Primary Modelling Cohort (`>= 95%` hourly coverage)**: **`386 / 428` stations (`90.2%`)**.
  - **Lower-Coverage Cohort (`< 95%` hourly coverage)**: **`42 / 428` stations (`9.8%`)**, reported separately (`10` lowest range from `83.31%` at `Beach 105 St (A,S)` to `90.20%` at `Greenpoint Av (G)`, including `RI Tramway` `TRAM1`/`TRAM2`).
- **Ridership Distribution & Outliers**:
  - `mean = 357.31`, `median = 136.0`, `std = 759.56`, `q1 = 38.0`, `q3 = 371.0`, `max = 25,023.0` passengers/hour.
  - Tukey upper fence (`870.5`): `345,325` high-volume station-hour rows (preserved as genuine rush-hour hub peaks, not removed).
  - Explicit zero rows: `0` (`0.0%`); missing station hours represent sparse zero-tap hours or outages and are **never** filled with `0.0`.
- **Borough & Temporal Patterns (`America/New_York`)**:
  - **Manhattan**: `123` stations, `699.29` mean hourly ridership (`2.76%` transfer ratio); **Queens**: `79` stations, `281.91` mean (`14.05%` transfer ratio); **Brooklyn**: `156` stations, `218.01` mean (`5.83%` transfer ratio).
  - **Seasonality**: Fall peaks in `2026-10` (`391.02` mean) vs. summer/winter lows in `2026-08` (`333.65`) and `2026-01`–`2026-02`.
- **City-Wide Weather Relationships (`n = 8,759` city-hours, non-causal)**:
  - Single ECMWF ERA5 ~`25 km` grid point (`40.7381°N, -74.0425°W`, not station-specific weather): `temperature_2m` (`r = +0.1552`, `ρ = +0.1873`), `wind_speed_10m` (`r = +0.0797`, `ρ = +0.1090`), `precipitation` (`r = -0.0422`, `ρ = -0.0143`).
- **Kolkata Separation**: `kolkata_transit_stops` (`733` stops across `100` wards, `0` ridership records) remains strictly isolated from NYC benchmark demand.
- **Visualizations**: `artifacts/reports/transit/figures/nyc_mta_diurnal_weekday_weekend.svg` and `nyc_mta_borough_monthly_ridership.svg`.

---

## 2. Leakage-Safe Feature Engineering (`386` Primary-Cohort Stations)

- **DST & Gap Policy (`DST_FALLBACK_UPSTREAM_COLLAPSED`)**: Exact UTC timestamp joins per `station_complex_id` preserve the `8,759`-hour UTC timeline without reconstructing `2026-11-01T05:00:00Z`. Any lag or target crossing `2026-11-01T05:00:00Z` or a missing station hour remains strictly `NaN`.
- **Causal Features (`<= t`)**:
  - Ridership lags (`1h, 2h, 3h, 6h, 12h, 24h, 168h`) and transfer lags (`1h, 24h, 168h`). *(Note: `168h` lags are `NaN` during the first 7 days of the series and across `2026-11-08T05:00Z` due to the upstream DST gap.)*
  - Past-only rolling statistics (`ridership_roll_mean_3h`, `ridership_roll_std_3h`, `ridership_roll_mean_past_anchors`, `ridership_roll_std_past_anchors`) computed strictly from `t-1..t-w`.
  - `America/New_York` calendar (`hour_local`, `day_of_week`, `is_weekend`, `month_local`, `sin`/`cos` encodings, verified OPM 2025–2026 US Federal Holidays) + aligned ERA5 weather.
- **Chronological `70 / 15 / 15` Splits (Cross-Split Targets Masked)**:
  - **Train (`nyc_mta_features_train`)**: `2,337,002` rows (`2025-12-01T05:00Z` → `2026-08-13T15:00Z`)
  - **Validation (`nyc_mta_features_val`)**: `502,110` rows (`2026-08-13T16:00Z` → `2026-10-07T09:00Z`)
  - **Test (`nyc_mta_features_test`, untouched)**: `502,262` rows (`2026-10-07T10:00Z` → `2026-12-01T04:00Z`)

---

## 3. Non-Learned Validation Baselines (on `val` split only)

> **Correction Note (M7.4 Pre-Modelling Audit Resolution)**: The original M7.3 table evaluated `ridership_lag_24h` (`y(t - 24h)`) and `ridership_lag_168h` (`y(t - 168h)`) directly at origin `t`. Corrected below to use exact UTC target-aligned seasonal-naive lookups `y(t + h - S)` with `train` tail history on identical eligible `val` rows per horizon. At `h = 24`, `y(t + 24 - 24) = y(t)` matches Persistence identically.

| Horizon | Eligible `val` Rows | Persistence `y(t)` MAE / RMSE | Seasonal Naive 24h `y(t + h - 24h)` MAE / RMSE | Seasonal Naive 168h `y(t + h - 168h)` MAE / RMSE |
| --- | --- | --- | --- | --- |
| **1h** | `493,819` | `119.22` / `329.70` | `95.40` / `312.69` | `52.64` / `198.86` |
| **3h** | `492,271` | `271.09` / `664.06` | `95.57` / `313.14` | `52.69` / `199.11` |
| **6h** | `490,555` | `383.50` / `854.91` | `95.41` / `313.04` | `52.57` / `198.78` |
| **12h** | `488,202` | `480.63` / `991.21` | `95.79` / `313.39` | `52.65` / `199.16` |
| **24h** | `486,387` | `95.94` / `313.57` | `95.94` / `313.57` | `52.95` / `199.69` |
