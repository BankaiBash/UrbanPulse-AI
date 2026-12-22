# UrbanPulse AI — M2.3 Implementation Report
## Univariate, Bivariate & Multivariate Exploratory Analysis

**Stage:** Module 2 — M2.3  
**Scope:** Statistical analysis modules (`univariate.py`, `bivariate.py`, `multivariate.py`), typed Pydantic v2 result models, deterministic unit tests, and real DuckDB warehouse integration tests.  
**Boundary:** Backend analytical library only — no FastAPI endpoints, no frontend changes, no Module 1 modifications, and no ML model training.

---

## 1. Architecture & Files Created / Modified

| File | Action | Responsibility |
|---|---|---|
| `src/urbanpulse/eda/univariate.py` | Created | Univariate analysis built on M2.2 (`compute_iqr_outliers`, `analyze_univariate_series`, `analyze_univariate`), automatic circular statistics attachment for `wind_direction_10m`, zero-inflation/constant/suppression diagnostics |
| `src/urbanpulse/eda/bivariate.py` | Created | Pairwise Pearson & Spearman correlation, Fisher-z 95% CIs, OLS reference line, deterministic scatterplot downsampling with full-sample disclosure, non-causal & temporal autocorrelation caveats (`analyze_bivariate_frame`, `load_wide_frame_for_scope`, `analyze_bivariate`) |
| `src/urbanpulse/eda/multivariate.py` | Created | Pairwise Pearson/Spearman correlation matrices with per-pair sample counts, complete-case OLS VIF with intercept and perfect-collinearity protection, standardized complete-case deterministic PCA via `scikit-learn` |
| `src/urbanpulse/eda/models.py` | Modified | Added Pydantic v2 models: `IqrOutlierBounds`, `UnivariateAnalysisResult`, `ScatterPayload`, `BivariateAnalysisResult`, `CorrelationMatrixResult`, `VifItem`, `VifResult`, `PcaResult` |
| `src/urbanpulse/eda/__init__.py` | Modified | Exported all M2.3 models and analytical functions in `__all__` |
| `tests/unit/test_m2_3_eda_analysis.py` | Created | 9 deterministic synthetic-data unit tests covering univariate, bivariate, correlation matrix, VIF, and PCA edge cases |
| `tests/integration/test_m2_3_warehouse_eda.py` | Created | 3 real DuckDB warehouse integration tests across `pilot_jan_2025`, `full_year_2024`, and `cams_jan_2025` |

All M2.3 functions strictly reuse M2.2 (`data_loader.py`, `statistics.py`, `validation.py`, `models.py`) and read from the single existing DuckDB warehouse (`data/warehouses/urbanpulse.duckdb`) in read-only mode.

---

## 2. Mathematical Methods & Statistical Assumptions

### 2.1 Univariate Analysis (`univariate.py`)
- **Descriptive, Histogram, KDE, Circular Stats:** Delegated directly to M2.2 (`compute_descriptive_stats`, `compute_histogram`, `compute_kde`, `compute_circular_stats`).
- **Tukey IQR Outlier Fences:** Requires $n \ge 4$ finite values. Computes $Q_1, Q_3$ via linear interpolation (`np.percentile`), $\text{IQR} = Q_3 - Q_1$, lower fence $Q_1 - 1.5 \cdot \text{IQR}$, and upper fence $Q_3 + 1.5 \cdot \text{IQR}$. Values outside fences are counted and reported as potential physical/meteorological extremes, **never** automatically labeled errors or deleted.
- **Circular Variable Protection:** When `variable == "wind_direction_10m"`, `CircularStats` is automatically computed and attached alongside a `CIRCULAR_VARIABLE` diagnostic warning against interpreting linear arithmetic mean over $0^\circ \equiv 360^\circ$.

### 2.2 Bivariate Analysis (`bivariate.py`)
- **Pairwise Missing-Value Handling:** Rows where either `x` or `y` is missing/non-finite are dropped pairwise; exact `sample_size` and `dropped_missing_pairs` are reported alongside a `PAIRWISE_MISSING_DROPPED` diagnostic when drops occur.
- **Pearson $r$ & Spearman $\rho$:** Computed via `scipy.stats.pearsonr` and `scipy.stats.spearmanr` when $n \ge 3$ and neither variable is constant (`is_constant_series`).
- **Fisher-z 95% Confidence Interval (Pearson $r$):** For $n \ge 4$ and $|r| < 1 - 10^{-12}$, computed as:
  $$z = \operatorname{atanh}(r), \quad \text{SE} = \frac{1}{\sqrt{n - 3}}, \quad \text{CI}_{95} = \left[\tanh(z - 1.959964 \cdot \text{SE}),\; \tanh(z + 1.959964 \cdot \text{SE})\right]$$
  For exact $|r| = 1$, returns `[1.0, 1.0]` or `[-1.0, -1.0]` safely without overflow.
- **Deterministic Scatterplot Downsampling:** When $n > \text{max\_scatter\_points}$, indices are selected deterministically using `np.unique(np.linspace(0, n - 1, num=cap, dtype=int))`. Correlation statistics are **always** computed on the full valid sample; `ScatterPayload` explicitly discloses `total_valid_pairs`, `displayed_pairs`, `downsampled`, and `sampling_method`.
- **Statistical Diagnostics & Caveats:**
  - `TEMPORAL_AUTOCORRELATION_CAVEAT`: Emitted for all time-series scopes (`pilot_jan_2025`, `full_year_2024`, `cams_jan_2025`), explicitly noting hourly data are non-i.i.d. so p-values and Fisher-z CIs are exploratory indicators only.
  - `LINEAR_MONOTONIC_DIVERGENCE`: Emitted when $|r - \rho| \ge 0.20$.
  - `NEGLIGIBLE_PRACTICAL_EFFECT`: Emitted when $p < 0.05$ yet $|r| < 0.15$.
  - Non-causal interpretation string explicitly states that association does not establish causation or guarantee predictive power.

### 2.3 Multivariate Analysis (`multivariate.py`)
- **Feature Selection & Exclusions:** Non-feature metadata columns (`latitude`, `longitude`, `weather_code`, boolean outlier flags `is_outlier_*`, etc.) are skipped when `variables=None`. Circular variables (`wind_direction_10m`), all-null columns (`all_missing_null`), and zero-variance columns (`zero_variance_constant` / `zero_variance_after_complete_case`) are explicitly excluded and recorded in `excluded_variables`.
- **Correlation Matrices:** Pairwise Pearson or Spearman matrices with exact per-pair sample counts (`sample_counts[i][j]`). Pairs with $n_{ij} < 3$ or constant values on the overlapping subset return `None` (`null` in JSON) rather than `NaN`.
- **Variance Inflation Factor (VIF):**
  - Uses strict **complete-case** observations (no silent imputation) and reports `sample_size_used` and `rows_dropped_missing`.
  - Requires $p \ge 2$ non-constant predictors and $n \ge p + 2$ complete observations.
  - Regresses each predictor $X_j$ on all other predictors **with an explicit intercept column** (`np.column_stack([np.ones(n), others])`) via `np.linalg.lstsq`, computing $\text{VIF}_j = \frac{1}{1 - R_j^2}$.
  - When $1 - R_j^2 \le 10^{-12}$, flags `severity = "PERFECT_COLLINEARITY"` with `vif = None` (JSON-safe, never `inf`). Classifies finite VIFs as `LOW` ($< 5$), `MODERATE` ($5 \le \text{VIF} < 10$), or `HIGH` ($\ge 10$).
- **Principal Component Analysis (PCA):**
  - Uses strict **complete-case** observations (never silently imputes missing rows) and requires $p \ge 2$ and $n \ge \max(\text{min\_samples}, p + 1)$.
  - Standardizes all included predictors to zero mean and unit variance via `sklearn.preprocessing.StandardScaler` before fitting `sklearn.decomposition.PCA(svd_solver="full", random_state=42)` so incompatible physical units (`°C`, `hPa`, `km/h`, `µg/m³`) never distort components.
  - Applies canonical sign stabilization (largest absolute loading per PC is positive) for strictly deterministic loadings and scores.
  - Deterministically downsamples returned score payloads (`PC1`–`PC3`) when $n > \text{max\_scores}$, disclosing `scores_total`, `scores_displayed`, and `scores_downsampled`.

---

## 3. Verified Real Warehouse Results (Kolkata DuckDB)

All three temporal scopes were verified independently without mixing scopes, preserving `HISTORICAL` provenance for ERA5 datasets and `MODEL_PREDICTED` provenance for CAMS.

### 3.1 Univariate Highlights

| Scope | Provenance | Variable | Valid $n$ | Mean | Median | Std | Min / Max | IQR Flagged |
|---|---|---|---:|---:|---:|---:|---|---:|
| `pilot_jan_2025` | `HISTORICAL` | `temperature_2m` (°C) | 720 | 19.16 | 18.20 | 3.86 | 12.3 / 28.9 | 0 (0.00%) |
| `pilot_jan_2025` | `HISTORICAL` | `wind_direction_10m` (°) | 720 | circular attached | — | — | 1.0 / 360.0 | circular mode |
| `full_year_2024` | `HISTORICAL` | `temperature_2m` (°C) | 8,784 | 26.20 | 26.90 | 5.31 | 10.2 / 43.9 | 223 (2.54%)* |
| `cams_jan_2025` | `MODEL_PREDICTED` | `pm2_5` (µg/m³) | 744 | 137.03 | 123.90 | 64.04 | 40.0 / 363.2 | 16 (2.15%)* |

*\*IQR-flagged values represent real seasonal/winter extremes (Kolkata winter lows `< 13.75 °C`, pre-monsoon heatwaves `> 38.95 °C`, winter PM2.5 episodes `> 314.46 µg/m³`), not corrupted records.*

### 3.2 Bivariate Highlights

| Scope | Provenance | X vs Y | $n$ | Pearson $r$ | 95% Fisher-z CI | Spearman $\rho$ | Caveat |
|---|---|---|---:|---:|---|---:|---|
| `pilot_jan_2025` | `HISTORICAL` | `temperature_2m` vs `relative_humidity_2m` | 720 | -0.8386 | `[-0.8591, -0.8156]` | -0.8015 | Temporal autocorrelation |
| `full_year_2024` | `HISTORICAL` | `temperature_2m` vs `relative_humidity_2m` | 8,784 | -0.4047 | `[-0.4220, -0.3871]` | -0.3746 | Temporal autocorrelation |
| `cams_jan_2025` | `MODEL_PREDICTED` | `pm2_5` vs `pm10` | 744 | +0.9997 | `[+0.9997, +0.9997]` | +0.9995 | Temporal autocorrelation |
| `cams_jan_2025` | `MODEL_PREDICTED` | `pm2_5` vs `ozone` | 744 | -0.5857 | `[-0.6310, -0.5364]` | -0.6964 | Temporal autocorrelation |

*Note how `temperature_2m` vs `relative_humidity_2m` weakens from $r = -0.8386$ in dry winter January 2025 to $r = -0.4047$ over full-year 2024 because monsoon months combine warm temperatures with high humidity — confirming why `pilot_jan_2025` and `full_year_2024` must never be silently merged.*

### 3.3 VIF & Multicollinearity Findings

| Scope | $n$ Used | Rows Dropped | Excluded Variables | High / Perfect Collinearity Findings |
|---|---:|---:|---|---|
| `pilot_jan_2025` | 720 | 0 | `wind_direction_10m` (`circular_angular_variable`) | `precipitation`, `rain`: **`PERFECT_COLLINEARITY`** (`vif=None`, because snow=0 in Kolkata ERA5 so `precipitation == rain`). All other 5 features `LOW` (`1.05`–`4.29`). |
| `full_year_2024` | 8,784 | 0 | `wind_direction_10m` (`circular_angular_variable`) | `precipitation`, `rain`: **`PERFECT_COLLINEARITY`** (`vif=None`). Thermal cluster `HIGH`: `apparent_temperature` (`444.63`), `temperature_2m` (`307.49`), `dewpoint_2m` (`77.48`), `relative_humidity_2m` (`27.76`). Wind cluster `HIGH`: `wind_speed_10m` (`11.37`), `wind_gusts_10m` (`10.29`). `shortwave_radiation` `MODERATE` (`5.01`); `surface_pressure` (`4.30`) & `cloud_cover` (`1.41`) `LOW`. |
| `cams_jan_2025` | 744 | 0 | None | Aerosol cluster `HIGH`: `pm10` (`23,050.21`), `pm2_5` (`22,781.82`), `dust` (`17.65`). `nitrogen_dioxide` (`9.96`), `ozone` (`7.98`), `sulphur_dioxide` (`5.83`) `MODERATE`; `european_aqi` (`4.52`), `us_aqi` (`2.80`), `carbon_monoxide` (`2.73`) `LOW`. |

### 3.4 PCA Findings

| Scope | $n$ Used | Rows Dropped | Included $p$ | Excluded Variables | Top PC Explained Variance | Cumulative Variance | Rank / Tail Behavior |
|---|---:|---:|---:|---|---|---|---|
| `pilot_jan_2025` | 720 | 0 | 7 | `wind_direction_10m` | PC1: 31.18%, PC2: 26.68%, PC3: 16.24% | 5 PCs = 98.15%, 6 PCs = 100.00% | PC7 = 0.00% (`precipitation == rain`) |
| `full_year_2024` | 8,784 | 0 | 11 | `wind_direction_10m` | PC1: 39.96%, PC2: 21.79%, PC3: 15.75%, PC4: 10.75% | 4 PCs = 88.25%, 10 PCs = 100.00% | PC11 = 0.00% (`precipitation == rain`) |
| `cams_jan_2025` | 744 | 0 | 9 | None | PC1: 56.89%, PC2: 20.86%, PC3: 7.76%, PC4: 6.69% | 2 PCs = 77.75%, 4 PCs = 92.20% | PC9 = 0.0002% (`pm2_5` ≈ `pm10`) |

---

## 4. Known Limitations

1. **Temporal Autocorrelation:** Standard Pearson/Spearman p-values and Fisher-z confidence intervals assume independent observations; hourly meteorological and CAMS time series violate i.i.d. assumptions (explicitly flagged by `TEMPORAL_AUTOCORRELATION_CAVEAT`). Formal time-series decomposition, ACF/PACF, and lag diagnostics are scheduled for **M2.4**.
2. **Spatial Resolution:** ERA5 (~25 km) and CAMS (~45 km) represent single regional grid cells over Central Kolkata and cannot resolve ward-level microclimates.
3. **Ground-Truth AQ & OSM Absence:** OpenAQ v3 ground-truth observations remain `PENDING_CREDENTIALS`, and OSM roads/waterways remain `UNAVAILABLE`; CAMS outputs are strictly tagged `MODEL_PREDICTED`.
4. **Linear Collinearity & Rank Deficiency:** Because `precipitation` and `rain` are identical in snow-free Kolkata, downstream linear models (Modules 3–4) must drop one redundant column prior to regression; VIF and PCA diagnostics now surface this automatically.
