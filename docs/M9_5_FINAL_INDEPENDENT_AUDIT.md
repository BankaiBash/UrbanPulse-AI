# Module 9.5 — Final Independent Audit of Urban What-if Scenario Analysis

**Audit Date**: 2026-12-30  
**Baseline Commit**: `10bef7c`  
**Audit Verdict**: **`PASS — COMPLETE WITH DOCUMENTED SCIENTIFIC LIMITATIONS`**

---

## 1. Scientific Correctness Review

- **Supported-only surface**: Verified both catalog (`GET /api/v1/scenarios/catalog`) and UI (`ScenarioSimulator.tsx`) expose strictly the `3` audited domains (`nyc_transit`, `kolkata_air_quality`, `la_traffic`) and `0` blocked controls (no Kolkata transit demand, no flood probability, no accident hotspots, no Kolkata AQ rainfall, no LA traffic weather).
- **Coupled feature consistency**: Verified `precipitation`/`rain` phase coupling (`0 <= rain <= precipitation`; `T <= 0°C -> rain=0`), `wind_u`/`wind_v` direction-preserving vector recomputation on M4, M4 rolling mean/std (`ddof=0`, inclusive of `t`), M7 sustained demand lag/rolling recomputation (`ddof=1`, `skipna=False`), and M3 speed diffs, rolling stats, and congestion/zero-speed flags (`0 < v < 25 mph`).
- **Zero leakage & non-mutation**: Empirical bounds (`artifacts/reports/simulation/empirical_bounds.json`) computed strictly from training splits (`2,337,002` NYC train rows, `521` Kolkata AQ train rows `<= train_end_utc`, `4,964,274` LA train rows). Deep-copy isolation verified via `pd.testing.assert_frame_equal` before/after transforms. Trailing history queries use strictly `<= origin_ts`.
- **Non-causality & geography labels**: Every response carries `estimation_type="MODEL_BASED_SENSITIVITY_ESTIMATE"`, city label, provenance class (`BENCHMARK_CITY` / `MODEL_PREDICTED`), and explicit limitations. Dashboard renders persistent amber non-causality and geography disclosures.
- **Safe percentage deltas**: Verified `compute_safe_pct_change` returns `(None, "PERCENTAGE_UNDEFINED_NEAR_ZERO...")` when `|baseline| < threshold` (`1.0` M7, `0.5` M4/M3).

---

## 2. Independent Numerical & Parity Audit

| Domain & Test Case | Direct Engine | FastAPI API | Live Browser UI | `|API - Engine|` |
| --- | ---: | ---: | ---: | ---: |
| NYC `611 h=6`, `precip +2` + XAI | `3031.240 → 2966.730` (`-2.13%`) | `3031.240 → 2966.730` (`-2.13%`) | `3031.24 → 2966.73` (`-2.13%`) | `0.000000` |
| Kolkata AQ `pm25 h=1`, `wind +3` | `58.038 → 54.888` (`-5.43%`) | `58.038 → 54.888` (`-5.43%`) | `58.04 → 54.89` (`-5.43%`) | `0.000000` |
| LA Traffic `716328 h=30`, `spd -15` | `61.568 → 50.292` (`-18.31%`) | `61.568 → 50.292` (`-18.31%`) | `61.57 → 50.29` (`-18.31%`) | `0.000000` |

Baseline parity vs existing M7/M4/M3 production services (`9/9` model-horizon pairs): **`0.0000`** difference across `nyc_transit` (`1, 3, 6, 12, 24h`), `kolkata_air_quality` (`pm25 1h`), and `la_traffic` (`15, 30, 60m`). M8 local XAI reconstruction error `< 1e-4` on both HGB (`1h`) and RF (`24h`).

---

## 3. Model & Artifact Integrity Audit

- **M7 Transit (`artifacts/models/transit/model_registry.json`)**: **`15/15` SHA-256 MATCH**
- **M4 Kolkata CAMS AQ (`artifacts/models/air_quality/kolkata_air_quality_cams/m4_5_advanced/model_registry.json`)**: **`72/72` SHA-256 + `.sha256` sidecar MATCH**
- **M3 LA METR-LA Advanced (`artifacts/models/traffic/metr_la/m3_5_advanced/`)**: **`6/6` `.sha256` sidecar MATCH**
- **Total verified model artifacts**: **`93/93` MATCH** (`0` tampering, `0` retraining, `0` altered model/dataset files).

---

## 4. Full Regression Results

- **Ruff (`src backend tests`)**: `All checks passed!`
- **MyPy (`src backend`)**: `Success: no issues found in 131 source files`
- **Pytest (full suite)**: **`245 passed, 15 warnings in 308.93s (0:05:08)`**
  - Warnings breakdown: `1` upstream `StarletteDeprecationWarning`, `9` scikit-learn `UserWarning` (`HistGradientBoostingRegressor` feature names), `5` `Pandas4Warning` (`Series.dt.dayofweek` in frozen M7.3 `src/urbanpulse/transit/features.py:95`).
- **`pip check`**: `No broken requirements found.`
- **Frontend `tsc --noEmit`**: `0` errors.
- **Frontend `vitest run`**: **`8/8` files, `27/27` tests passed in `7.74s`**.
- **Frontend `vite build`**: Succeeded in `12.51s` (`ScenarioSimulator` lazy chunk `30.44 kB | gzip: 7.64 kB`).
- **Route decorators**: **`92`** across `12` FastAPI routers.

---

## 5. Live Browser QA & Performance Measurements

- **Live QA (`1440×900`, `768×1024`, `390×844`)**: `0` console errors, `0` HTTP 4xx/5xx failures, `0 px` horizontal overflow across all 3 viewports, verified NYC/Kolkata/LA runs, XAI shifts, shared-baseline compare, reset, stale-result clearing, blocked panel, and regression check of `Overview` and `Transit Forecasting`.
- **Measured Performance**:
  - Cold NYC `h=6` HGB + XAI: **`1135.5 ms`** (warm: **`984.7 ms`**)
  - Cold NYC `h=24` RF + XAI: **`1859.6 ms`**
  - Warm NYC `h=6` shared-baseline compare (`3` variants, no XAI): **`699.2 ms`**
  - Python heap (`tracemalloc`): `1.3 MB` current, `64.8 MB` peak (excluding C-level buffers).
