# Module 4, Stage 3 — Air Quality Exploratory Analysis & Feature Engineering

**Input Dataset**: `data/curated/air_quality/kolkata_aq_weather_aligned.parquet` (from Stage 2)  
**Provenance**: `kolkata_air_quality_cams` (`MODEL_PREDICTED`, 744h, Jan 2025) + `weather_observations` (`HISTORICAL`, 720h overlap Jan 1–30, 2025; Jan 31 weather = `NULL`). `OpenAQ v3` remains `PENDING_CREDENTIALS` (`0` rows).

---

## 1. Supported Horizons & Data Limitations

- **Actual Temporal Coverage**: `30.96` days (`744` hourly rows, `2025-01-01` to `2025-01-31 IST`).
- **Supported Horizons (`determine_supported_horizons`)**: **`1h`, `3h`, `6h`, `12h`**.
- **Explicitly Excluded Horizon**: **`24h`** is excluded because a `70/15/15` chronological split leaves only `~112` hours (~4.6 days) in the held-out test set—too few independent 24-hour cycles for reliable `24h` evaluation. `24h` will be enabled automatically once `>= 60` days of ground-truth station data (`OpenAQ v3` / `CPCB CCR`) are ingested.
- **Seasonal Limitation**: Because January 2025 is winter-only, multi-season comparisons are suppressed (`seasonal_comparison_supported = false`).

---

## 2. Feature Definitions (Strictly Causal `<= t`)

All `35` base predictors are computed per `station_id` using only information available at forecast-generation timestamp `t`:

| Group | Features | Definition & Leakage Guard |
| --- | --- | --- |
| **Current State (1)** | `target_at_t` | Observed/modeled pollutant concentration at timestamp `t` (`µg/m³`). |
| **Pollutant Lags (6)** | `lag_{1,2,3,6,12,24}h` | `groupby("station_id").shift(k)` for `k in {1,2,3,6,12,24}` (`<= t`). |
| **Rolling Stats (8)** | `roll_mean_{3,6,12,24}h`, `roll_std_{3,6,12,24}h` | Trailing window `<= t` (`min_periods=1`, `ddof=0`) per `station_id`. |
| **Diurnal & Calendar (11)** | `hour_of_day`, `day_of_week`, `is_weekend`, `hour_sin`, `hour_cos`, `dow_sin`, `dow_cos`, `month`, `day_of_year_sin`, `day_of_year_cos`, `imd_season_code` | Derived strictly from `timestamp_local` (`Asia/Kolkata`). |
| **Meteorology at `t` (9)** | `weather_available_at_t`, `temperature_2m`, `relative_humidity_2m`, `surface_pressure`, `cloud_cover`, `precipitation`, `wind_speed_10m`, `wind_u`, `wind_v` | ERA5 values strictly at `t` (never `t+h`). Duplicate `rain` dropped (`rain == precipitation`). Wind vector `(u, v)` computed from speed & direction. |

---

## 3. Target Construction & Train-Only Transformations

- **Chronological Split**: Global timestamp cutoffs (`70%` train / `15%` val / `15%` test) with zero random shuffling.
- **Split-Isolated Targets**: `target_{1,3,6,12}h = groupby("station_id")["target_at_t"].shift(-h)` is computed **independently inside each split** (`train`, `val`, `test`), ensuring the tail timestamps of `train` never peek into `val` and the tail of `val` never peeks into `test`.
- **Train-Only Scaling & Imputation**: `SimpleImputer(strategy="median")` and `StandardScaler` are fitted **exclusively on `train`** and applied to `val` and `test` (`*_scaled` columns).
