# Module 9.2 — Urban What-if Scenario Simulation Engine

**Date**: 2026-12-30  
**Baseline Commit**: `10bef7c`  
**Status**: **`COMPLETE`** (Core engine, empirical bounds, tests, and documentation; no API or frontend integration yet — reserved for M9.3 and M9.4.)  
**Disclaimer**: All scenario outputs are **model-based sensitivity estimates** computed from historical correlations, **not** proven causal effects or real-world counterfactual guarantees.

---

## 1. Architecture Overview

The M9.2 simulation engine is implemented as a self-contained, read-only library package under `src/urbanpulse/simulation/` with **zero new dependencies**, **zero imports from `backend/app/`**, and **no model retraining**:

| Module | Responsibility |
| --- | --- |
| [models.py](../src/urbanpulse/simulation/models.py) | Pydantic v2 schemas (`ScenarioRequest`, `ScenarioResult`, `ScenarioCatalog`, `ChangedFeatureItem`, `ScenarioWarning`, `ScenarioXAIComparison`, `ScenarioProvenance`) and structured exception hierarchy (`ScenarioValidationError`, `BlockedScenarioError`, `ScenarioEntityNotFoundError`, `ScenarioArtifactUnavailableError`, `ModelIntegrityError`). |
| [bounds.py](../src/urbanpulse/simulation/bounds.py) | Mtime-keyed cached loader for precomputed train-only quantiles (`artifacts/reports/simulation/empirical_bounds.json`). |
| [catalog.py](../src/urbanpulse/simulation/catalog.py) | Declarative registry of `3` supported domains, editable variables, physical bounds, empirical training quantiles, dependencies, limitations, and `8` explicitly blocked scenarios. |
| [validators.py](../src/urbanpulse/simulation/validators.py) | Allowlist gating, blocked-domain/feature rejection, scalar physical constraint checks, empirical OOD tiering (`IN_DISTRIBUTION`, `TAIL_DISTRIBUTION`, `OUT_OF_DISTRIBUTION`), and joint physical coherence checks. |
| [transforms.py](../src/urbanpulse/simulation/transforms.py) | Pure, non-mutating coupled feature recomputations for NYC Transit (M7), Kolkata Air Quality (M4), and LA Traffic (M3). |
| [engine.py](../src/urbanpulse/simulation/engine.py) | Thread-safe, SHA-256-verified model loaders/caches, safe percentage-change calculation, dual inference (`x_baseline` vs `x_scenario`), optional M8 local tree-path XAI attribution deltas, and multi-horizon NYC transit helper. |
| [build_m9_empirical_bounds.py](../scripts/build_m9_empirical_bounds.py) | Reproducible generator script producing `artifacts/reports/simulation/empirical_bounds.json` strictly from training splits. |

```mermaid
flowchart TD
    R["ScenarioRequest"] --> V["validate_scenario_request()<br/>(Catalog allowlist, blocked checks)"]
    V --> O["Read-Only Origin & Causal History Lookup<br/>(DuckDB / Parquet; DST & NULL-weather gates)"]
    O --> T["transforms.py (Pure Copy)<br/>(Coupled feature recomputation + OOD/Coherence)"]
    T --> M["Verified Cached Model Loaders<br/>(SHA-256 checked before joblib.load)"]
    M --> D["Dual Inference + Safe % Delta<br/>(baseline vs scenario, clipping flags)"]
    M --> X["Optional M8 Local XAI Delta<br/>(HGB / RF tree-path decomposition, M7 only)"]
    D --> Out["ScenarioResult<br/>(Provenance, Changed Features, Warnings, Limitations)"]
    X --> Out
```

---

## 2. Supported Scenario Matrix & Blocked Scenarios

### Supported Domains

| Domain | City / Provenance | Support Tier | Horizons | Models | Editable Variables | XAI Shifts |
| --- | --- | --- | --- | --- | --- | --- |
| `nyc_transit` | New York City (`BENCHMARK_CITY`) | `PRIMARY` | `1, 3, 6, 12, 24` hours | `hist_gradient_boosting`, `random_forest`, `ridge` | `temperature_2m`, `precipitation`, `rain`, `wind_speed_10m`, `relative_humidity_2m`, `cloud_cover`, `ridership`, `transfers`, `is_us_federal_holiday` | **Yes** (HGB/RF via M8) |
| `kolkata_air_quality` | Kolkata, WB, IN (`MODEL_PREDICTED`, CAMS `~45 km`) | `LIMITED` | `1, 3, 6, 12` hours | `ridge`, `random_forest`, `hist_gradient_boosting` | `temperature_2m`, `relative_humidity_2m`, `wind_speed_10m`, `target_at_t` (`pm25, pm10, no2, so2, co, o3`) | No |
| `la_traffic` | Los Angeles County (`BENCHMARK_CITY`, METR-LA 2012) | `LIMITED` | `15, 30, 60` minutes | `random_forest`, `hist_gradient_boosting`, `linear_regression` | `speed_at_t_mph` | No |

### Explicitly Blocked Scenarios (`BlockedScenarioError`)

1. **`kolkata_transit_demand`**: `0` ridership rows (GTFS static stop/ward topology only).
2. **`kolkata_flood_rainfall`**: M5 is a static 4-factor DSM terrain index (`RULE_BASED_INDEX`, `is_flood_probability = False`).
3. **`kolkata_accident_hotspots`**: M6 `CASE_A` blocked (`0` crash records); `CASE_B` is static OSM structural exposure.
4. **`la_traffic_weather`**: M3 METR-LA models contain `0` weather features.
5. **`kolkata_aq_rainfall`**: Jan 2025 Kolkata training precipitation is `100.0%` zero (`min = 0.00, max = 0.00 mm/h`).
6. **`kolkata_aq_24h_and_null_weather`**: `24h` horizon excluded (`< 60` days); `2025-01-31` (`weather_available_at_t = 0`) rejected for weather edits.
7. **`cross_domain_cascades`**: Disjoint cities and eras (LA `2012`, Kolkata `Jan 2025`, NYC `2025–2026`).
8. **`static_identity_manipulation`**: `latitude`, `longitude`, `borough_code`, `station_train_mean_ridership`, `sensor_index` locked.

---

## 3. Mathematical Definitions & Validation Rules

### Perturbation Operations & Safe Percentage Change

- `delta`: `x_new = x_base + value`
- `pct_delta`: `x_new = x_base * (1 + value / 100)`
- `set`: `x_new = value`
- **Safe % change**: computed strictly as `100 * (pred_scenario - pred_baseline) / pred_baseline` only when `|pred_baseline| >= threshold` (`1.0 pax/hr` for M7, `0.5 µg/m³` for M4, `0.5 mph` for M3). Otherwise `percentage_difference = None` with `PERCENTAGE_UNDEFINED_NEAR_ZERO`.

### Coupled Feature Equations

1. **NYC MTA Transit (`nyc_transit`)**:
   - **Precipitation–Rain phase coupling**: enforces `0 <= rain <= precipitation`. When `precipitation` alone is edited: `rain = precipitation` if `T > 2°C`, `rain = 0.0` if `T <= 0°C` (with `PRECIPITATION_PHASE_SNOW`), and `rain = min(rain_base, precipitation)` for `0°C < T <= 2°C` (with `PRECIPITATION_PHASE_MIXED`). When `rain` alone exceeds `precipitation`, total `precipitation` is raised to `rain`.
   - **Sustained demand window (`mode="sustained_window"`)**: scales `ridership_lag_{1,2,3,6,12,24}h` proportionally to `new_ridership / base_ridership` (clamped `>= 0`, preserving `NaN`s) and recomputes `ridership_roll_{mean,std}_3h` (`ddof=1`, `skipna=False`) and `ridership_roll_{mean,std}_past_anchors` (`ddof=1`, `skipna=False`). Scales `transfers_lag_{1,24}h` when `transfers` is edited.
2. **Kolkata Air Quality (`kolkata_air_quality`)**:
   - **Wind vector coupling**: preserves baseline `wind_direction_10m` (`θ`, degrees):
     - `wind_u = -wind_speed_10m_new * sin(radians(θ))`
     - `wind_v = -wind_speed_10m_new * cos(radians(θ))`
   - **Pollutant rolling stats**: recomputes `roll_mean_{w}h` and `roll_std_{w}h` (`ddof=0`, `min_periods=1`) for `w ∈ {3, 6, 12, 24}` inclusive of `t` from strictly causal trailing observations (`<= origin_ts`). In `sustained_window` mode, also updates the trailing `24h` window and `lag_{1,2,3,6,12,24}h`.
3. **LA METR-LA Traffic (`la_traffic`)**:
   - Updates `speed_at_t_mph` (`origin_only`) or trailing `12` steps (`sustained_window`, `60 min` window, updating `speed_lag_{1,2,3,6,12}`), then recomputes `speed_diff_{1,3,6,12}`, `speed_roll_{mean,std,min,max}_{3,6,12}` (`ddof=0`), `is_congested_at_t` (`0 < v < 25 mph`), `is_zero_speed_at_t` (`v == 0 mph`), `congestion_rate_roll_12`, and `zero_speed_rate_roll_12`.

### Empirical Training Ranges (Strictly Train Splits Only)

Generated into `artifacts/reports/simulation/empirical_bounds.json` (zero val/test leakage):

- **NYC Transit** (`nyc_mta_features_train.parquet`, `2,337,002` rows):
  - `temperature_2m`: `min=-18.40`, `p5=-8.80`, `p50=10.30`, `p95=29.30`, `max=40.50` °C
  - `relative_humidity_2m`: `min=14.00`, `p5=32.00`, `p50=67.00`, `p95=95.00`, `max=100.00` %
  - `precipitation`: `min=0.00`, `p5=0.00`, `p50=0.00`, `p95=0.90`, `max=15.00` mm/h (`84.49%` zero)
  - `rain`: `min=0.00`, `p5=0.00`, `p50=0.00`, `p95=0.70`, `max=15.00` mm/h (`86.90%` zero)
  - `wind_speed_10m`: `min=0.00`, `p5=2.60`, `p50=9.40`, `p95=19.20`, `max=33.10` km/h
  - `cloud_cover`: `min=0.00`, `p5=0.00`, `p50=73.00`, `p95=100.00`, `max=100.00` %
  - `ridership`: `min=1.00`, `p5=6.00`, `p50=150.00`, `p95=1447.00`, `max=25023.00` pax/hr
  - `transfers`: `min=0.00`, `p5=0.00`, `p50=4.00`, `p95=81.00`, `max=3445.00` /hr
- **Kolkata Air Quality** (`kolkata_aq_weather_aligned.parquet` filtered `<= train_end_utc`, `521` rows):
  - `temperature_2m`: `min=12.30`, `p5=13.50`, `p50=17.60`, `p95=25.70`, `max=28.00` °C
  - `relative_humidity_2m`: `min=37.00`, `p5=47.00`, `p50=83.00`, `p95=95.00`, `max=98.00` %
  - `wind_speed_10m`: `min=0.40`, `p5=2.10`, `p50=7.90`, `p95=12.10`, `max=15.70` km/h
  - `precipitation`: `min=0.00`, `max=0.00` mm/h (`100.00%` zero — blocked)
  - Pollutants (`µg/m³`): `pm25` `46.40–339.00`, `pm10` `48.10–342.70`, `no2` `0.00–94.20`, `so2` `13.70–86.00`, `co` `392.00–2541.00`, `o3` `0.00–276.00`
- **LA METR-LA Traffic** (`features_train.parquet`, `4,964,274` rows):
  - `speed_at_t_mph`: `min=0.00`, `p5=0.00`, `p50=62.56`, `p95=68.88`, `max=70.00` mph (`7.09%` zero-speed sentinel)
  - `speed_at_t_mph_nonzero`: `min=0.33`, `p5=26.25`, `p50=63.22`, `p95=68.89`, `max=70.00` mph

---

## 4. Baseline Parity & Sensitivity Results

### Exact Baseline Parity vs Existing Production Services

| Domain & Horizon | Service Prediction | Engine Baseline | `|diff|` |
| --- | ---: | ---: | ---: |
| NYC Transit `611`, `h=1h` | `2949.65` | `2949.65` | `0.0000` |
| NYC Transit `611`, `h=3h` | `3068.76` | `3068.76` | `0.0000` |
| NYC Transit `611`, `h=6h` | `3031.24` | `3031.24` | `0.0000` |
| NYC Transit `611`, `h=12h` | `2970.07` | `2970.07` | `0.0000` |
| NYC Transit `611`, `h=24h` | `3015.73` | `3015.73` | `0.0000` |
| Kolkata AQ `pm25`, `h=1h` | `123.7554` | `123.7554` | `0.000000` |
| LA Traffic `716328`, `h=15m` | `63.673` | `63.673` | `0.0000` |
| LA Traffic `716328`, `h=30m` | `61.568` | `61.568` | `0.0000` |
| LA Traffic `716328`, `h=60m` | `62.106` | `62.106` | `0.0000` |

### Sample Sensitivity Outputs & Warm End-to-End Latency

| Scenario | Baseline | Scenario | Δ (Abs / %) | Plausibility Tier | Changed Features | Warm Latency |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| M7 Storm (`h=6h`, HGB + XAI) | `3031.24` | `2931.41` | `-99.83` (`-3.29%`) | `TAIL_DISTRIBUTION` | `4` | `1075.9 ms` |
| M7 Demand `+20%` sustained (`h=1h`, HGB + XAI) | `2949.65` | `2924.84` | `-24.81` (`-0.84%`) | `TAIL_DISTRIBUTION` | `11` | `1207.8 ms` |
| M4 Warm Windy `pm25` (`h=1h`, Ridge) | `58.04` | `48.41` | `-9.63` (`-16.59%`) | `OUT_OF_DISTRIBUTION` | `4` | `816.4 ms` |
| M4 `o3 +20%` sustained (`h=1h`, HGB) | `71.20` | `77.42` | `+6.22` (`+8.74%`) | `IN_DISTRIBUTION` | `14` | `790.2 ms` |
| M3 Sustained `-20 mph` (`h=60m`, RF) | `62.11` | `48.79` | `-13.31` (`-21.44%`) | `IN_DISTRIBUTION` | `15` | `648.4 ms` |
| M3 Sudden `-20 mph` (`h=60m`, RF) | `62.11` | `55.82` | `-6.29` (`-10.12%`) | `IN_DISTRIBUTION` | `14` | `611.8 ms` |

- **Note on M7 Demand `+20%`**: High-volume station `611` sits in the upper tail of the training distribution, producing a slight non-monotonic tree-split dip (`-0.84%`) — an instructive example of why tree-based what-if estimates must be framed as associative sensitivity checks rather than causal laws.
- **Note on M7 Multi-Horizon Helper**: Running all `5` horizons with XAI took `5726.1 ms` warm because each horizon re-queries DuckDB Parquet independently. In M9.3 API integration, sharing a single origin/history query across horizons will reduce multi-horizon latency significantly.
- **Memory (`tracemalloc`)**: `13.2 MB` current Python heap, `74.3 MB` peak across all three domains loaded in the same process.

---

## 5. Verification Results

- **Ruff (`src backend tests`)**: `All checks passed!`
- **MyPy (`src backend`)**: `Success: no issues found in 128 source files`
- **Pytest (full suite, incl. [test_m9_simulation.py](../tests/test_m9_simulation.py))**: **`240 passed, 13 warnings in 289.20s (0:04:49)`** (`26` new M9.2 tests + `214` existing M1–M8 tests, `0` failures)
- **`pip check`**: `No broken requirements found.`

---

## 6. Usage Example

```python
from urbanpulse.simulation import (
    PerturbationSpec,
    ScenarioRequest,
    simulate_scenario,
)

result = simulate_scenario(
    ScenarioRequest(
        domain="nyc_transit",
        entity_id="611",
        horizon=6,
        include_xai=True,
        perturbations=[
            PerturbationSpec(feature="temperature_2m", op="delta", value=-4.0),
            PerturbationSpec(feature="precipitation", op="delta", value=2.0),
            PerturbationSpec(feature="wind_speed_10m", op="delta", value=8.0),
        ],
    )
)
print(result.baseline_prediction, result.scenario_prediction, result.percentage_difference)
print(result.plausibility_tier, len(result.changed_features))
```

---

## 7. Known Limitations

1. All outputs are associative model-based sensitivity estimates, never proven causal impacts.
2. Tree-based models (HGB/RF) exhibit flat boundary leaves and occasional non-monotonic responses; Ridge can extrapolate linearly outside training support.
3. M7 weather features collectively account for `< 1.0%` of global validation RMSE importance.
4. M4 uses Copernicus CAMS `MODEL_PREDICTED` (`~45 km` grid, Jan 2025 winter-only) and underperformed baselines on `21/24` tasks.
5. M3 METR-LA has zero weather features; `0.0 mph` is an ambiguous dropout/gridlock sentinel.
6. Multi-horizon transit helper re-queries Parquet per horizon (optimization candidate for M9.3).
7. On a fresh or partial clone without curated training datasets, `scripts/build_m9_empirical_bounds.py` records missing domains as `status: "UNAVAILABLE"` instead of crashing or inventing bounds. `get_scenario_catalog()` gracefully sets `empirical_bounds_available = false`, keeps `empirical_range = None`, enforces hard physical bounds, and `assess_distribution_and_coherence()` emits `EMPIRICAL_BOUNDS_UNAVAILABLE` warnings until bounds are regenerated.
