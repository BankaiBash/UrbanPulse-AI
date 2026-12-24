# M4.9 Final Checkpoint — Kolkata Air Quality Forecasting & Ground-Truth Audit

**Checkpoint Date:** `2026-12-23`  
**M4.9 Ground-Truth Validation Status:** **`PARTIAL`**  
**Safe to Proceed to Module 5:** **Yes** — M1–M4 datasets, models, warehouse views, APIs, and frontend are intact and verified.

---

## 1. Scientific Findings Summary

- **Ground-Truth Coverage (`OpenAQ v3`, `REAL_OBSERVED`)**:
  - `17` Kolkata/Howrah stations discovered (`164` sensors), `744` hourly `pm25` (`µg/m³`) observations ingested for `2024-12-31T23:30:00Z` → `2025-01-31T22:30:00Z` (`680` `VALID`, `64` `WARNING` `missing_value`, `0` `INVALID`) at `station_id = 8172` (`US Diplomatic Post: Kolkata`, `22.56263°N, 88.36304°E`).
- **CAMS (`MODEL_PREDICTED`) vs. Ground Station `8172` (`REAL_OBSERVED`)**:
  - Distance: `5.627 km` (`<= 50.0 km` threshold) · Matched hours: **`675`** (`>= 24` minimum).
  - **MAE**: `50.3490 µg/m³` · **RMSE**: `65.3464 µg/m³` · **Bias (`CAMS - Station`)**: **`-40.3393 µg/m³`** · **Pearson `r`**: `0.6833` · **Spearman `ρ`**: `0.7721`.
  - CAMS captures temporal ordering (`ρ = 0.7721`) well, but systematically underestimates Central Kolkata winter ground PM2.5 by ~`40.3 µg/m³`.
- **M4 Forecasting Baseline vs. ML Summary (`kolkata_air_quality_cams`, `MODEL_PREDICTED`, 24 tasks)**:
  - ML beat baselines in **`3 / 24`** tasks (`o3` `1h`: `+10.67%`, `o3` `3h`: `+25.41%`, `o3` `12h`: `+5.47%`) and underperformed baselines in **`21 / 24`** tasks on the short 31-day winter window (`521` train / `111` val / `112` test rows).

---

## 2. Limitations

1. Only `1` of `17` discovered OpenAQ stations (`8172`) and `1` of `6` canonical pollutants (`pm25`) returned hourly observations in the Jan 2025 capture; `pm10`, `no2`, `so2`, `co`, `o3`, and `16` other stations had `0` observations (`PARTIAL` status).
2. M4 forecasting models remain trained on the 31-day `MODEL_PREDICTED` CAMS dataset (`1h`, `3h`, `6h`, `12h` supported; `24h` excluded until `>= 60` days of ground-truth history are ingested).
3. `kolkata_roads` and `kolkata_waterways` (OSM) remain `UNAVAILABLE` (`NULL`).

---

## 3. Verification & Security State

- **OpenAQ Storage**: `744` processed and `744` valid curated rows preserved in `kolkata_air_quality_observations.parquet` and `kolkata_air_quality_observations_valid.parquet`.
- **M4.9 Artifacts**: `artifacts/reports/air_quality/m4_9_ground_truth_validation.json` and `docs/M4_9_GROUND_TRUTH_VALIDATION_REPORT.md` present.
- **Warehouse & Models**: `40` DuckDB tables/views, `72` M4 `.joblib` models + `.sha256` sidecars, and M1–M3 artifacts intact.
- **Secret Hygiene**: `.env` is ignored by `.gitignore` (`git check-ignore -v .env` confirmed) with zero API keys exposed in tracked files.
- **Quality Gates**:
  - `pytest -q`: **`156 passed`** (1 upstream `StarletteDeprecationWarning`)
  - `ruff check src backend tests`: **All checks passed!**
  - `mypy src backend`: **Success (`88` source files)**
  - `pip check`: **No broken requirements found.**
