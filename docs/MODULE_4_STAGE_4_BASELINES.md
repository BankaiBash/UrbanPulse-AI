# Module 4, Stage 4 — Baseline Air Quality Forecasting

**Dataset**: `data/curated/air_quality/kolkata_aq_weather_aligned.parquet` (`kolkata_air_quality_cams`, `MODEL_PREDICTED`, 744h Jan 2025)  
**Evaluation Split**: Strictly chronological **`val`** (`111` rows), keeping **`test`** (`112` rows) untouched until final evaluation.

---

## 1. Baseline Definitions & Limitations

1. **Persistence (`persistence`)**:
   - **Definition**: $\hat{y}_{t+h} = y_t$ (`target_at_t`).
   - **Strengths**: Very strong at `+1h` because hourly AQ concentrations have high lag-1 autocorrelation (`acf1 = 0.94–0.97`).
   - **Limitations**: Cannot anticipate diurnal boundary-layer transitions (e.g., morning breakup or evening inversion onset) at `+3h`, `+6h`, or `+12h`.

2. **Historical Average (`historical_average`)**:
   - **Definition**: Per-station arithmetic mean fitted **exclusively on `train`**.
   - **Strengths**: Unbiased long-run level benchmark.
   - **Limitations**: Constant prediction ignores both autocorrelation and diurnal/meteorological cycles.

3. **Diurnal 24h Seasonal Naive (`diurnal_seasonal_naive_24h`)**:
   - **Definition**: Uses the concentration at the same IST hour 24 hours earlier: $\hat{y}_{t+h} = y_{t + h - 24h}$ (which is `24 - h` hours before `t`, strictly $\le t$ for $1 \le h < 24$), falling back to the train-only `(station_id, target_hour_ist)` mean during the initial `24 - h` warm-up steps of the split.
   - **Strengths**: Captures strong 24h diurnal cycles (`o3` `acf24 = 0.946`, `no2` `acf24 = 0.740`, `pm25` `acf24 = 0.720`) without future leakage.
   - **Limitations**: Ignores day-to-day synoptic shifts (wind speed, stagnation episodes). Annual/multi-season naive baselines (`t - 365d`) are **unsupported** on the 31-day dataset.

---

## 2. Metrics & Zero-Safe Percentage Error

- **MAE**, **RMSE**, and **$R^2$** (guarded when `Var(y_true) <= 1e-12`).
- **sMAPE (`%`)**: $200 \cdot \text{mean}\!\left(\frac{|y - \hat{y}|}{|y| + |\hat{y}|}\right)$ masked where $|y| + |\hat{y}| > 10^{-6}$, avoiding division-by-zero blow-ups when `no2` or `o3` equals `0.0 µg/m³`.
