# UrbanPulse AI — M2.4 Implementation Report
## Temporal Exploratory Intelligence

**Stage:** Module 2 — M2.4  
**Scope:** Reusable temporal exploratory analysis module (`src/urbanpulse/eda/temporal.py`), typed Pydantic v2 temporal models (`src/urbanpulse/eda/models.py`), deterministic unit tests, and real DuckDB warehouse integration tests.  
**Boundary:** Backend analytical library only — no FastAPI endpoints, no frontend changes, no Module 1 modifications, and no ML model training.

---

## 1. Files Created and Modified

| File | Action | Responsibility |
|---|---|---|
| `src/urbanpulse/eda/temporal.py` | Created | Timestamp/cadence audit, 24-hour diurnal profiles, daily & leap-year-aware monthly aggregations, IMD Kolkata seasonal comparisons with single-month pilot suppression, gap-aware hourly ACF (lags 1–48), and weekday vs. weekend hypothesis testing with effect sizes |
| `src/urbanpulse/eda/models.py` | Modified | Added typed Pydantic v2 temporal models (`TemporalQualityReport`, `HourlyProfileBin`, `DiurnalProfileResult`, `DailyAggregateRow`, `DailyAggregationResult`, `MonthlyAggregateRow`, `MonthlyAggregationResult`, `SeasonSummaryRow`, `SeasonalComparisonResult`, `AcfLagPoint`, `AcfResult`, `WeekdayWeekendGroupStats`, `WeekdayWeekendResult`) |
| `src/urbanpulse/eda/__init__.py` | Modified | Exported all M2.4 temporal functions and models in `__all__` |
| `tests/unit/test_m2_4_temporal_eda.py` | Created | 8 deterministic synthetic-data unit tests covering diurnal, daily, monthly/leap-year, Kolkata seasons + Jan 2025 suppression, gap-aware ACF, duplicate/out-of-order/invalid timestamps, weekday/weekend Welch & Mann–Whitney + effect sizes, and empty/constant/static-scope guards |
| `tests/integration/test_m2_4_warehouse_temporal.py` | Created | 3 real DuckDB warehouse integration tests cross-checking against independent Pandas and SciPy calculations across `pilot_jan_2025`, `full_year_2024`, and `cams_jan_2025` |

---

## 2. Temporal Analytical Functions & Methodology

### 2.1 Timestamp Integrity & Cadence Audit (`audit_temporal_quality` / `audit_temporal_quality_from_frame`)
- Explicitly normalizes all timestamps into `Asia/Kolkata` (`+05:30`), converting timezone-aware inputs or explicitly localizing naive inputs with a `NAIVE_TIMESTAMPS_LOCALIZED` warning.
- Validates monotonic chronological ordering prior to sorting (`OUT_OF_ORDER_TIMESTAMPS`), counts unparseable timestamps (`INVALID_TIMESTAMPS_DROPPED`), and counts duplicate timestamps (`DUPLICATE_TIMESTAMPS_DETECTED`).
- Builds an expected 1-hour cadence grid (`pd.date_range(start, end, freq="1h", tz=timezone)`) purely to detect and sample missing hourly intervals (`missing_hourly_intervals`, `hourly_coverage_pct`, `missing_interval_samples`) — **never** interpolating or fabricating missing observations.
- Rejects static spatial scopes (`wards`, `h3_res7`, `h3_res8`) with `UnsupportedScopeError`.

### 2.2 Hourly & Diurnal Profiles (`compute_diurnal_profile` / `compute_diurnal_profile_from_frame`)
- Aggregates finite values by local hour `0..23` (`mean`, `median`, `min`, `max`, sample `std` with `ddof=1`, `p10`, `p90`, `valid_count`, `expected_days`, `missing_count`).
- Identifies `peak_hour`, `peak_mean`, `trough_hour`, `trough_mean`, and `diurnal_amplitude = peak_mean - trough_mean`.
- Tracks `incomplete_days_count` (calendar days with `< 24` valid hourly observations) and emits `INCOMPLETE_DAYS_IN_DIURNAL` when incomplete days exist.

### 2.3 Daily & Leap-Year-Aware Monthly Aggregations (`compute_daily_aggregation`, `compute_monthly_aggregation`)
- **Daily:** Iterates every local calendar day from start to end (`pd.date_range(..., freq="D")`) so fully missing days remain visible as `valid_count = 0`, `missing_hours = 24`, `is_complete = False`, and `mean = None` rather than vanishing silently.
- **Monthly:** Computes exact expected monthly hours via `calendar.monthrange(year, month)[1] * 24`, properly distinguishing leap-year February (`29` days = `696` hours, `is_leap_february = True`) from non-leap February (`28` days = `672` hours). Computes month-over-month (`mom_mean_change`) and cross-month standard deviation (`month_to_month_mean_std`), flagging incomplete calendar months via `INCOMPLETE_MONTHS_DETECTED`.

### 2.4 Kolkata Meteorological Seasonal Comparisons (`classify_kolkata_season`, `compute_seasonal_comparison`)
- Uses IMD-aligned Kolkata meteorological seasons:
  - **Winter:** December, January, February (`[12, 1, 2]`)
  - **Pre-monsoon:** March, April, May (`[3, 4, 5]`)
  - **Monsoon:** June, July, August, September (`[6, 7, 8, 9]`)
  - **Post-monsoon:** October, November (`[10, 11]`)
- **Strict Pilot Suppression:** Hard-blocks seasonal claims for `pilot_jan_2025` and `cams_jan_2025` (as well as any dataset spanning `< 60` days or `< 2` seasons), returning `supported = False`, `seasons = []`, and `SEASONAL_ANALYSIS_SUPPRESSED`.
- For multi-season datasets (`full_year_2024`), reports seasonal `mean`, `median`, `std`, `min`, `max`, 95% t-based confidence intervals, `valid_count`, `expected_hours`, `missing_hours`, `missing_pct`, and Kruskal–Wallis $H$-test (`scipy.stats.kruskal`), paired with `TEMPORAL_AUTOCORRELATION_CAVEAT` and `SINGLE_YEAR_SEASONAL_SCOPE`.

### 2.5 Gap-Aware Autocorrelation (`compute_acf` / `compute_acf_from_frame`)
- Computes lags `1..max_lag` (default `48`) after reindexing deduplicated observations onto an exact 1-hour grid with **`NaN` preserved at missing hours** (zero interpolation).
- For every lag $k$, pairs `(grid[:-k], grid[k:])` and keeps only finite pairs separated by **exact** $k$ hours, ensuring observations bridged by missing hours are never treated as consecutive lag-1 pairs.
- Uses exact pairwise Pearson correlation on the lag-$k$ aligned pairs (identically matching `pd.Series.autocorr(lag=k)` on a 1-hour reindexed grid) and reports white-noise 95% approximate bounds $\pm 1.96 / \sqrt{n_k}$.
- Explicitly handles constant series (`CONSTANT_SERIES_FOR_ACF`) and insufficient samples (`INSUFFICIENT_SAMPLES_FOR_ACF`), and states that autocorrelation measures temporal persistence/dependence, **not** causation.

### 2.6 Weekday vs. Weekend Comparison (`compute_weekday_weekend` / `compute_weekday_weekend_from_frame`)
- Splits observations in `Asia/Kolkata` local time into `weekday` (Mon–Fri, `day_of_week < 5`) and `weekend` (Sat–Sun, `day_of_week >= 5`).
- Computes per-group `valid_count`, `missing_count`, `mean`, `median`, `std`, 95% t-CI, plus:
  - **Welch's two-sample t-test** (`scipy.stats.ttest_ind(..., equal_var=False)`) and Welch–Satterthwaite 95% CI for `weekend - weekday`.
  - **Mann–Whitney U test** (`scipy.stats.mannwhitneyu(..., alternative="two-sided")`).
  - **Cohen's $d$:** $(\bar{x}_{\text{we}} - \bar{x}_{\text{wd}}) / \sqrt{(s_{\text{we}}^2 + s_{\text{wd}}^2) / 2}$.
  - **Rank-biserial $r$:** $\frac{2U}{n_{\text{we}} n_{\text{wd}}} - 1 \in [-1, 1]$.
- Always emits `TEMPORAL_AUTOCORRELATION_CAVEAT` and `STATISTICAL_VS_PRACTICAL_SIGNIFICANCE`.

---

## 3. Verified Real Warehouse Findings (Kolkata DuckDB)

### 3.1 Temporal Quality & Completeness Audit

| Scope | Provenance | Span (`Asia/Kolkata`) | Valid Rows | Internal Gaps | Duplicates / Invalid | Calendar Completeness |
|---|---|---|---:|---:|---:|---|
| `pilot_jan_2025` | `HISTORICAL` | `2025-01-01 00:00` → `2025-01-30 23:00` | 720 | 0 (`100.0%`) | 0 / 0 | `30/30` complete days; **`0/1` complete month** (`720/744` hrs — Jan 31 outside pilot window) |
| `full_year_2024` | `HISTORICAL` | `2024-01-01 00:00` → `2024-12-31 23:00` | 8,784 | 0 (`100.0%`) | 0 / 0 | `366/366` complete days; `12/12` complete months (leap Feb 2024 = `29` days / `696` hrs) |
| `cams_jan_2025` | `MODEL_PREDICTED` | `2025-01-01 00:00` → `2025-01-31 23:00` | 744 | 0 (`100.0%`) | 0 / 0 | `31/31` complete days; `1/1` complete month (`744/744` hrs) |

### 3.2 Diurnal Cycle Highlights

| Scope | Variable | Peak Hour (IST) | Peak Mean | Trough Hour (IST) | Trough Mean | Amplitude |
|---|---|---:|---:|---:|---:|---:|
| `pilot_jan_2025` | `temperature_2m` (°C) | 14:00 | 25.65 | 04:00 | 14.64 | 11.01 °C |
| `full_year_2024` | `temperature_2m` (°C) | 13:00 | 30.34 | 05:00 | 22.75 | 7.60 °C |
| `full_year_2024` | `relative_humidity_2m` (%) | 05:00 | 91.14 | 13:00 | 59.99 | 31.15 % |
| `cams_jan_2025` *(MODEL_PREDICTED)* | `pm2_5` (µg/m³) | 00:00 | 178.43 | 15:00 | 76.69 | 101.74 µg/m³ |

### 3.3 Seasonal Comparison Results (`full_year_2024`, Leap Year 2024)

| Season | Months | Hours ($n$) | Temp Mean / Median (°C) | RH Mean (%) | Precip Mean / Max (mm/h) |
|---|---|---:|---:|---:|---:|
| **Winter** | Dec, Jan, Feb | 2,184 | 20.06 / 19.70 | 74.64 | 0.035 / 7.6 |
| **Pre-monsoon** | Mar, Apr, May | 2,208 | 29.05 / 28.80 | 71.34 | 0.145 / 25.4 |
| **Monsoon** | Jun, Jul, Aug, Sep | 2,928 | 28.84 / 28.50 | 85.00 | 0.486 / 23.6 |
| **Post-monsoon** | Oct, Nov | 1,464 | 25.76 / 25.70 | 78.89 | 0.180 / 8.6 |

- **Kruskal–Wallis $H$:** Temperature $H = 4065.59$, RH $H = 799.07$, Precipitation $H = 1533.42$ (exploratory indicators subject to temporal autocorrelation).
- **Suppressed Scopes:** `pilot_jan_2025` and `cams_jan_2025` both return `supported = False` with `SEASONAL_ANALYSIS_SUPPRESSED`.

### 3.4 Autocorrelation Highlights (Lags 1–48)

| Scope | Variable | Lag 1h | Lag 6h | Lag 12h | Lag 24h | Lag 48h | Strongest Lag |
|---|---|---:|---:|---:|---:|---:|---|
| `pilot_jan_2025` | `temperature_2m` | +0.9283 | +0.1014 | -0.5505 | +0.9302 | +0.8617 | 24h (+0.9302) |
| `full_year_2024` | `temperature_2m` | +0.9789 | +0.6577 | +0.4275 | +0.9564 | +0.9317 | 1h (+0.9789) |
| `full_year_2024` | `precipitation` | +0.4575 | +0.1362 | +0.1364 | +0.1249 | +0.0850 | 1h (+0.4575) |
| `cams_jan_2025` *(MODEL_PREDICTED)* | `pm2_5` | +0.9645 | +0.3955 | +0.0033 | +0.7202 | +0.4790 | 1h (+0.9645) |

### 3.5 Weekday vs. Weekend Results

| Scope | Variable | Weekday $n$ / Mean | Weekend $n$ / Mean | Diff (WE−WD) | Welch $t$ ($p$) | MW-U $p$ | Cohen's $d$ | Rank-Biserial $r$ |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `pilot_jan_2025` | `temperature_2m` (°C) | 528 / 19.22 | 192 / 19.01 | -0.208 | -0.656 (0.513) | 0.545 | -0.054 | -0.030 |
| `full_year_2024` | `temperature_2m` (°C) | 6,288 / 26.23 | 2,496 / 26.13 | -0.099 | -0.772 (0.440) | 0.961 | -0.018 | +0.001 |
| `cams_jan_2025` *(MODEL_PREDICTED)* | `pm2_5` (µg/m³) | 552 / 134.59 | 192 / 144.06 | +9.479 | +1.801 (0.073) | 0.019 | +0.150 | +0.114 |
| `cams_jan_2025` *(MODEL_PREDICTED)* | `nitrogen_dioxide` (µg/m³) | 552 / 29.87 | 192 / 33.62 | +3.744 | +2.021 (0.044) | 0.015 | +0.166 | +0.118 |

*Note: Although CAMS January 2025 `pm2_5` and `nitrogen_dioxide` show small Mann–Whitney / Welch p-values, the standardized effect sizes are negligible ($|d| < 0.20$), only 4 calendar weekends exist in January 2025, and strong hourly autocorrelation (`lag-1 = 0.964`) inflates nominal i.i.d. significance.*

---

## 4. Known Limitations

1. **Autocorrelated Hourly Observations:** Standard t-intervals, Welch's t-test, Mann–Whitney U, and Kruskal–Wallis p-values assume independent samples; all outputs carry `TEMPORAL_AUTOCORRELATION_CAVEAT`.
2. **Single-Year Seasonal Scope:** `full_year_2024` represents leap year 2024 only and cannot establish multi-year climatological normals or climate trends.
3. **Regional Model Grid Resolution:** ERA5 (~25 km) and CAMS (`MODEL_PREDICTED`, ~45 km) represent regional Central Kolkata grid cells rather than street-level or ward-level sensors; ground-truth OpenAQ v3 data remains `PENDING_CREDENTIALS`.
4. **White-Noise ACF Bounds:** Per-lag confidence bounds $\pm 1.96 / \sqrt{n_k}$ test the white-noise null hypothesis rather than Bartlett's moving-average variance formula.
