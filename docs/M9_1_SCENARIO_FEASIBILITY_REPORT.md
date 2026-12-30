# Module 9.1 — Urban What-if Scenario Analysis Feasibility & Architecture Audit

**Audit Date**: 2026-12-30  
**Baseline Commit**: `10bef7c` (`10bef7c6e2f6cba20a1e2f5ba2d2ffc46ee6f36a`)  
**Scope**: READ-ONLY feasibility and architecture audit for Module 9 (Urban What-if Scenario Analysis). No M1–M8 source files, datasets, models, environment files, or dependencies were modified.  
**Final Decision**: **`READY WITH LIMITATIONS`**

---

## 1. Existing Infrastructure Assessment

Inspected all completed modules (M3–M8), feature manifests, model registries, DuckDB warehouse catalog, FastAPI routers/services, and React dashboard architecture:

- **DuckDB Warehouse (`data/warehouses/urbanpulse.duckdb`)**: `61` registered objects (`8` base tables + `53` views), read-only queryable via DuckDB without mutating source Parquets.
- **Backend API**: `11` FastAPI routers registered in [main.py](../backend/app/main.py) (`88` route decorators), using Pydantic v2 schemas, SHA-256 artifact verification, and thread-safe / `lru_cache` model caching.
- **Frontend**: `12` lazy-loaded dashboard pages in [App.tsx](../frontend/src/App.tsx) (React 18, TypeScript strict, Vite, Tailwind CSS, Recharts, Leaflet, Lucide).
- **Simulation Package Scaffold**: `src/urbanpulse/simulation/` currently contains only `.gitkeep` — clean greenfield location for M9.2.

### Module-by-Module Reusability for What-if Scenarios (No Retraining)

| Module | Domain & City | Data Provenance | Persisted Models / Index | Input Features | Horizons | M9 Reusability |
| --- | --- | --- | --- | --- | --- | --- |
| **M7** | Transit Demand (`New York City`) | `BENCHMARK_CITY` (NY Open Data MTA + Open-Meteo ERA5) | `15` `.joblib` (`71.06 MB`, max `15.65 MB`) in `artifacts/models/transit/model_registry.json`; selected: HGB (`1h–12h`), RF Pipeline (`24h`) | `38` causal (`ALL_MODEL_FEATURES`) incl. `7` ERA5 weather features, ridership/transfer lags, calendar/holiday | `1h, 3h, 6h, 12h, 24h` | **PRIMARY — FEASIBLE WITH LIMITATIONS** (beats all baselines on val & test; `test RMSE 124.09–191.63`, `test R² 0.9470–0.9780`). Strictly NYC — never Kolkata. |
| **M8** | Transit XAI (`New York City`) | Derived from M7.4 verified models | Pure-NumPy Saabas tree-path decomposition + `artifacts/reports/transit/m8_2_global_xai.json` | Exact `38`-feature vector parity enforced | `1h, 3h, 6h, 12h, 24h` | **DIRECTLY REUSABLE** for M7 baseline vs scenario attribution deltas (`< 1e-4` reconstruction tolerance; zero new dependencies). |
| **M4** | Air Quality (`Kolkata`) | `MODEL_PREDICTED` (`kolkata_air_quality_cams`, Copernicus CAMS `~45 km` grid + Jan 2025 weather) | `72` `.joblib` (`6.72 MB`, max `0.23 MB`) across `6` pollutants × `4` horizons × `3` model families (`ridge`, `random_forest`, `hist_gradient_boosting`) | `35` causal incl. `weather_available_at_t`, `T`, `RH`, `P_surf`, `cloud`, `precip`, `wind_speed`, `wind_u`, `wind_v`, lags & rolling stats | `1h, 3h, 6h, 12h` (`24h` excluded) | **SECONDARY — LIMITED PROTOTYPE** (beats best baseline on only `3/24` tasks: `o3` `1h, 3h, 12h`; `21/24` underperform; last `24 h` has `NULL` weather; `precip` is `96.24%` zero). |
| **M3** | Traffic Speed (`Los Angeles`) | `BENCHMARK_CITY` (METR-LA 2012 highway sensors) | `6` advanced `.joblib` (`22.08 MB`, max `7.03 MB`) + `3` linear `.joblib` (`0.01 MB`); selected: `random_forest` (`15m–60m`) | `33` (`ADVANCED_MODEL_FEATURES`: `sensor_index` + `32` `DEFAULT_LINEAR_FEATURES`, **0 weather features**) | `15m, 30m, 60m` | **SECONDARY — TRAFFIC STATE ONLY** (no meteorological inputs; supports speed/congestion shocks with coupled recomputation). Strictly Los Angeles — never Kolkata. |
| **M5** | Flood Susceptibility (`Kolkata`) | Static Copernicus GLO-30 DSM + metadata | `RULE_BASED_INDEX` ([susceptibility.py](../src/urbanpulse/flood/susceptibility.py)), `4` static terrain factors | `inv_elevation` (`0.25`), `twi_norm` (`0.30`), `inv_slope` (`0.20`), `sink_norm` (`0.25`) | Static (`141` wards, `195` H3-7, `1,365` H3-8) | **BLOCKED** for meteorological what-if (`era5_2024_*` metadata does not enter the index; `is_flood_probability = False`; no flood labels, drainage, or land cover). |
| **M6** | Road Exposure (`Kolkata`) | Static Geofabrik OSM road network | `CASE_B_RELATIVE_ROAD_RISK` ([modelling.py](../src/urbanpulse/accidents/modelling.py)), `3` static structural factors | `road_density_km_per_km2` (`0.35`), `arterial_share` (`0.35`), `intersection_density_per_km2` (`0.30`) | Static (`141` wards, `1,365` H3-8) | **BLOCKED** (`CASE_A_HOTSPOT_DETECTION` blocked due to `0` crash records; no weather or traffic inputs in index formula). |

### Key Infrastructure Details Confirmed

1. **M7 NYC MTA Primary Cohort**: `386` stations (`42` lower-coverage stations excluded), `8,759` UTC hours (`2,337,002` train rows, `502,110` val rows, `502,262` test rows). The collapsed fall-back hour `2026-11-01T05:00:00Z` (`DST_FALLBACK_UPSTREAM_COLLAPSED`) is preserved as an explicit gap without interpolation. Kolkata transit remains static GTFS topology only (`733` stops across `141` wards, `forecasting_supported = False`).
2. **M8 Global XAI Weather Share**: From `artifacts/reports/transit/m8_2_global_xai.json`, all weather features *collectively* account for `< 1.0%` of global validation RMSE importance at every horizon:
   - `1h` (HGB): `relative_humidity_2m` `0.0033` (`+4.27`), `weather_code` `0.0002` (`+0.29`), `temperature_2m` `0.0002` (`+0.22`), `wind_speed_10m` `0.0001` (`+0.15`), `precipitation`/`rain`/`cloud_cover` `0.0000` (sum ≈ `0.38%`).
   - `3h` (HGB): `temperature_2m` `0.0034` (`+1.67`), `relative_humidity_2m` `0.0024` (`+1.17`), `wind_speed_10m` `0.0004` (`+0.18`) (sum ≈ `0.62%`).
   - `6h` (HGB): `relative_humidity_2m` `0.0033` (`+1.23`), `cloud_cover` `0.0018` (`+0.68`), `temperature_2m` `0.0015` (`+0.57`), `wind_speed_10m` `0.0014` (`+0.51`), `rain` `0.0003` (`+0.10`) (sum ≈ `0.83%`).
   - `12h` (HGB): `temperature_2m` `0.0017` (`+1.05`), `cloud_cover` `0.0005` (`+0.28`), `wind_speed_10m` `0.0002` (`+0.10`), `rain` `0.0001` (`+0.04`) (sum ≈ `0.25%`).
   - `24h` (RF): `weather_code` `0.0001` (`+0.12`), `cloud_cover` `0.0001` (`+0.11`) (sum ≈ `0.02%`).
   - Autoregressive/station/calendar features (`ridership`, `station_train_mean_ridership`, `seasonal_anchor_168h`, `hour_*`) dominate model behavior.
3. **M4 Active vs Legacy Bundles**: The active M4.6 API serves `kolkata_air_quality_cams` (`72` models, `744` aligned rows: `521` train / `111` val / `112` test, `720` weather-matched rows covering `2025-01-01..2025-01-30 IST`, `24` unmatched `NULL`-weather rows on `2025-01-31`). A separate legacy `12`-model `air_quality_observations` pilot bundle (`pm25` only, `h=1,3,6,12`) also exists on disk under `artifacts/models/air_quality/air_quality_observations/` and is not served by the active M4.6 API. M4.9 OpenAQ ground-truth validation confirmed systematic spatial grid bias between CAMS `~45 km` estimates and CPCB/WBPCB stations.
4. **M3 Feature Structure**: `4,964,274` train rows (`1,063,773` val, `1,063,773` test) across `207` LA sensors, `33` features in `ADVANCED_MODEL_FEATURES` ([advanced_models.py](../src/urbanpulse/traffic/advanced_models.py)). Zero-speed observations account for `7.09%` of train rows and are an ambiguous METR-LA dropout/gridlock sentinel.
5. **Retraining Decision**: **No retraining is required or recommended for M9.** Existing SHA-256-verified models already support read-only sensitivity simulation; retraining cannot create missing Kolkata ridership, flood labels, crash records, or METR-LA weather feeds.

---

## 2. Supported Scenario Matrix

All numerical ranges below are verified directly from the actual training/aligned Parquet datasets (`nyc_mta_features_train.parquet`, `kolkata_aq_weather_aligned.parquet`, `features_train.parquet` for METR-LA).

| Scenario Category | Domain & City | Actual Model Feature(s) | Models & Horizons | Empirical Range (`min` / `p5–p95` / `max`, unit) | Required Coupled / Derived Recomputations | OOD / Inconsistency Risks | Scientific Meaningfulness | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Temperature Δ** | M7 NYC Transit | `temperature_2m` | HGB (`1–12h`), RF (`24h`) | `-18.40` / `-8.80..29.30` / `40.50` °C (`p1=-13.90`, `p99=33.60`) | If crossing `0 °C` with `precipitation > 0`, check `rain` vs snow consistency | Extreme values extrapolate to flat boundary leaves in trees; low global importance (`< 0.35%`) | Moderate (model sensitivity only; weak signal) | **FEASIBLE** |
| **Temperature Δ** | M4 Kolkata AQ | `temperature_2m` | Ridge/RF/HGB (`1–12h`, `6` pollutants) | `12.30` / `13.60..26.00` / `28.90` °C (Jan 2025 winter; `3.23%` NaN) | Require `weather_available_at_t == 1`; reject `2025-01-31` origins | Winter-only training distribution; Ridge extrapolates linearly outside `12–29 °C` | Low (CAMS proxy, `21/24` tasks lose to baseline) | **LIMITED** |
| **Temperature Δ** | M3 / M5 / M6 | *Absent* | — | — | — | Feature does not exist in model/index | None | **BLOCKED** |
| **Rainfall / Precip Δ** | M7 NYC Transit | `precipitation`, `rain` | HGB (`1–12h`), RF (`24h`) | `0.00` / `0.00..0.90` / `15.00` mm/h (`84.49%` zero; `p99=2.90`); `rain`: `86.90%` zero, `p95=0.70`, `p99=2.70` | Enforce `0 <= rain <= precipitation`; couple `rain = precipitation` when `T > 2 °C`, `rain = 0` when `T <= 0 °C`; warn if `weather_code` mismatches | Sparse wet hours (`< 16%` non-zero); heavy rain `> 3 mm/h` is tail/OOD | Moderate with coupling warning (associative only) | **FEASIBLE (COUPLED)** |
| **Rainfall / Precip Δ** | M4 Kolkata AQ | `precipitation` | — | `0.00` / `0.00..0.00` / `0.10` mm/h (`96.24%` zero; `p99=0.00`) | — | Any realistic rain shock (`1–10 mm/h`) is `10×–100×` OOD | None | **BLOCKED** |
| **Rainfall / Precip Δ** | M3 / M5 / M6 | *Absent from model/index* | — | — | — | M5 `era5_2024_*` is uniform metadata only | None | **BLOCKED** |
| **Wind Speed Δ** | M7 NYC Transit | `wind_speed_10m` | HGB (`1–12h`), RF (`24h`) | `0.00` / `2.60..19.20` / `33.10` km/h (`med=9.40`, `p99=24.20`) | Clamp `>= 0.0` km/h | Minor global importance (`<= 0.14%`) | Low–Moderate (sensitivity only) | **FEASIBLE** |
| **Wind Speed Δ** | M4 Kolkata AQ | `wind_speed_10m`, `wind_u`, `wind_v` | Ridge/RF/HGB (`1–12h`, `6` pollutants) | `0.40` / `2.10..12.30` / `17.20` km/h (`med=7.50`, `p99=15.36`) | **MUST** recompute `wind_u = -wspd * sin(wdir)` and `wind_v = -wspd * cos(wdir)` from original `wind_direction_10m` (`wind_v` is top-3 for `pm25`/`pm10`/`so2`/`co` at `6–12h`) | Require `weather_available_at_t == 1`; winter-only wind distribution | Low–Moderate (physically aligned feature coupling, prototype skill) | **LIMITED** |
| **Wind Speed Δ** | M3 / M5 / M6 | *Absent* | — | — | — | Feature does not exist | None | **BLOCKED** |
| **Humidity Δ** | M7 NYC Transit | `relative_humidity_2m` | HGB (`1–12h`), RF (`24h`) | `14.0` / `32.0..95.0` / `100.0` % (`med=67.0`, `p99=99.0`) | Hard clamp `[0.0, 100.0]` % | High RH with clear sky / extreme dryness outside `14–100%` | Low–Moderate (top weather feature at `1h` and `6h`: `0.33%`) | **FEASIBLE** |
| **Humidity Δ** | M4 Kolkata AQ | `relative_humidity_2m` | Ridge/RF/HGB (`1–12h`, `6` pollutants) | `34.0` / `47.0..96.0` / `100.0` % (`med=83.0`, `p99=98.0`) | Hard clamp `[0.0, 100.0]` %; require `weather_available_at_t == 1` | Dry-air shocks `< 34%` are OOD for Jan 2025 Kolkata | Low (`21/24` tasks lose to baseline) | **LIMITED** |
| **Humidity Δ** | M3 / M5 / M6 | *Absent* | — | — | — | Feature does not exist | None | **BLOCKED** |
| **Transit Demand Inputs** | M7 NYC Transit | `ridership`, `transfers`, optional lags + `is_us_federal_holiday` | HGB (`1–12h`), RF (`24h`) | `ridership`: `1` / `6..1,447` / `25,023` pax/hr (`p99=3,554`); `transfers`: `0` / `0..81` / `3,445` /hr | M7 `ridership_roll_*` uses lags strictly `< t`: origin-only shock leaves rolling stats intact; **sustained** multi-hour shock must update `ridership_lag_{1,2,3,6,12,24}h` and recompute `ridership_roll_{mean,std}_{3h,past_anchors}` | Use **percentage scaling** relative to station baseline to avoid putting small stations (`med ~ 50`) into Manhattan-hub space (`> 3,500`) | High for short horizons (`1h–3h`), moderate for `6h–24h` | **FEASIBLE** |
| **Transit Demand Inputs** | Kolkata Transit | *No ridership data* | — | `733` GTFS static stops only | — | Zero historical passenger demand rows | None | **BLOCKED** |
| **Traffic Conditions** | M3 LA METR-LA | `speed_at_t_mph` and/or trailing 12-step window | RF (selected), HGB, LR (`15m, 30m, 60m`) | `0.00` / `0.00..68.88` / `70.00` mph (`med=62.56`, `7.09%` zero sentinel) | **MUST** recompute `speed_diff_{1,3,6,12}`, `speed_roll_{mean,std,min,max}_{3,6,12}`, `is_congested_at_t` (`0 < v < 25`), `is_zero_speed_at_t`, `congestion_rate_roll_12`, `zero_speed_rate_roll_12` from actual trailing history | Avoid setting `0.0 mph` (ambiguous dropout/gridlock sentinel); clamp `[0, 70] mph` | High (strong autoregressive response for sustained shocks) | **FEASIBLE (COUPLED)** |
| **Traffic Conditions** | Kolkata Traffic | *No traffic telemetry* | — | — | — | Zero traffic speed observations for Kolkata | None | **BLOCKED** |
| **Air Quality Inputs** | M4 Kolkata AQ | `target_at_t` & optional trailing pollutant window (`pm25, pm10, no2, so2, co, o3`) | Ridge/RF/HGB (`1–12h`) | `pm25`: `40.0–363.2`; `pm10`: `41.9–366.9`; `no2`: `0.0–101.5`; `so2`: `7.5–86.0`; `co`: `320–2,541`; `o3`: `0.0–280.0` µg/m³ | **MUST** recompute `roll_mean_{3,6,12,24}h` & `roll_std_{3,6,12,24}h` from actual trailing history because M4 rolling windows **include `t`** | Clamp `>= 0.0 µg/m³`; warn outside pollutant train min–max | Low–Moderate (highest response at `h=1h` Ridge; weak at `6–12h`) | **LIMITED** |
| **Combined Environmental** | M7 NYC Transit (e.g., Storm: T + Precip/Rain + Wind + RH + Cloud) | Multiple ERA5 weather columns | HGB (`1–12h`), RF (`24h`) | Same per-feature bounds as above | Enforce `rain`/`precip`/temperature coupling + joint physical coherence checks (`precip > 1 mm` with `cloud_cover < 20%` or `RH < 40%` → warning) | Sparse multivariate tail states increase tree-extrapolation artifacts | Low–Moderate (illustrative sensitivity test; non-causal) | **FEASIBLE (WITH WARNINGS)** |
| **Combined Environmental** | M4 Kolkata AQ (e.g., Warm Windy Dispersion: T + Wind + RH, *no rain*) | `temperature_2m`, `wind_speed_10m` (`u`/`v`), `relative_humidity_2m` | Ridge/RF/HGB (`1–12h`) | Same winter bounds as above | Recompute `wind_u`/`wind_v`; require `weather_available_at_t == 1`; exclude `precipitation` | Winter-only joint distribution + `21/24` baseline underperformance | Low (prototype sensitivity only) | **LIMITED** |
| **Combined Cross-Domain** | Rain → Traffic → AQ → Transit | *Disjoint cities & years* | — | LA `2012`, Kolkata `Jan 2025`, NYC `2025–2026` | — | Physically and statistically invalid to link across cities/eras | None | **BLOCKED** |

### Empirical Sensitivity Probe Findings (Read-Only Verification)

Read-only probes executed directly on the persisted SHA-256-verified models confirmed three critical behaviors that M9.2 must handle explicitly:

1. **M7 NYC Transit (`station=611`, `2026-11-30T04:00:00Z`, base `ridership=2740.0`, `T=9.8 °C`, `precip=0.0 mm`, `RH=78%`, `wind=10.8 km/h`)**:
   - `h=1h` (HGB, base `1770.54`): `temp+5°C = 0.00`, `precip+5mm = +25.11`, `rh+15% = -39.69`, `wind+10km/h = -1.54`, `ridership+20% = +156.30`.
   - `h=3h` (HGB, base `416.99`): `temp+5°C = +0.61`, `precip+5mm = -23.94`, `rh+15% = -6.60`, `wind+10km/h = -3.78`, `ridership+20% = +24.10`.
   - `h=6h` (HGB, base `1863.33`): `temp+5°C = +8.96`, `precip+5mm = -16.25`, `rh+15% = -28.79`, `wind+10km/h = -13.49`, `ridership+20% = 0.00`.
   - `h=12h` (HGB, base `4741.79`): `temp+5°C = +40.14`, `precip+5mm = -38.39`, `rh+15% = -24.20`, `wind+10km/h = +39.53`, `ridership+20% = 0.00`.
   - `h=24h` (RF, base `3015.73`): `temp+5°C = 0.00`, `precip+5mm = 0.00`, `rh+15% = +14.67`, `wind+10km/h = +5.21`, `ridership+20% = +68.46`.
   - **Implication**: Tree-based models produce exact `0.00` flat-leaf responses and non-monotonic sign reversals across horizons (e.g., `precip+5mm` is `+25.11` at `1h` and `-23.94` at `3h`). The UI must disclose these as statistical tree-split artifacts, not physical laws.
2. **M4 Kolkata AQ (`NULL` Weather Trap vs Valid Weather Origin)**:
   - Default latest test row (`2025-01-31T11:30:00Z`, `weather_available_at_t == 0`): **every weather perturbation returned `0.00`** across `pm25` `1h, 3h, 6h, 12h` (Ridge & RF).
   - Valid weather row (`2025-01-30T17:30:00Z`, `T=22.5 °C`, `RH=91%`, `W=13.1 km/h`, `P=0.00`):
     - `pm25 h=1h` (Ridge, base `58.04`): `T+4°C = -5.43`, `RH-15% = -0.13`, `W+4km/h = -4.20`, `pm25_t+20% = +8.68`.
     - `pm25 h=6h` (RF, base `178.59`): `T+4°C = +0.07`, `RH-15% = +0.34`, `W+4km/h = 0.00`, `pm25_t+20% = 0.00`.
     - `pm25 h=12h` (HGB, base `95.73`): `T+4°C = -1.55`, `RH-15% = +5.95`, `W+4km/h = 0.00`, `pm25_t+20% = 0.00`.
     - `o3 h=1h` (HGB, base `71.20`): `T+4°C = 0.00`, `RH-15% = 0.00`, `W+4km/h = 0.00`, `o3_t+20% = +4.33`.
     - `o3 h=3h` (HGB, base `64.58`): `T+4°C = 0.00`, `RH-15% = -0.28`, `W+4km/h = 0.00`, `o3_t+20% = 0.00`.
     - `o3 h=12h` (RF, base `130.95`): `T+4°C = 0.00`, `RH-15% = -0.26`, `W+4km/h = +0.17`, `o3_t+20% = -0.12`.
   - **Implication**: M9.2 must reject or warn against `weather_available_at_t == 0` origins (defaulting M4 scenarios to the latest valid weather-matched test origin, `<= 2025-01-30`).
3. **M3 LA METR-LA (`sensor=716328`, `2012-06-10T10:45:00Z`, `speed_t=68.33 mph`, `roll12=68.33 mph`, RF)**:
   - Sustained `-20 mph` window shock: `15m = 45.79 (-11.48)`, `30m = 51.10 (-13.55)`, `60m = 47.70 (-16.80)`.
   - Sudden single-step `-20 mph` drop at `t` only: `15m = 56.70 (-0.57)`, `30m = 64.08 (-0.57)`, `60m = 62.81 (-1.69)`.
   - **Implication**: Exposing both *sudden impulse* (`t` only) and *sustained regime shift* (trailing window) gives users honest, physically coherent traffic sensitivity tests.

---

## 3. Unsupported Scenarios and Reasons

UrbanPulse AI will **explicitly reject** (`400 Bad Request` or catalog status `BLOCKED`) the following requests rather than producing fabricated or misleading outputs:

| Blocked Scenario | Exact Reason |
| --- | --- |
| **Kolkata transit demand what-if** | `0` historical ridership rows exist; Kolkata GTFS contains static stop/ward topology only (`forecasting_supported = False`). |
| **Kolkata flood / waterlogging rainfall what-if** | M5 is a static 4-factor DSM terrain index (`RULE_BASED_INDEX`, `is_flood_probability = False`). No hydrological runoff model, drainage network, imperviousness layer, or observed flood labels exist. |
| **Kolkata accident hotspot / weather-crash what-if** | M6 `CASE_A_HOTSPOT_DETECTION` is blocked (`0` geocoded crash records). `CASE_B_RELATIVE_ROAD_RISK` is a static OSM structural road-exposure index with no weather or crash inputs. |
| **Weather scenarios on M3 METR-LA traffic** | The trained METR-LA models contain `0` weather features (`33` speed/lag/rolling/calendar/sensor features only). |
| **Rainfall scenarios on M4 Kolkata air quality** | Jan 2025 Kolkata `precipitation` is `96.24%` zero (`p99 = 0.00 mm`, `max = 0.10 mm`). Any non-trivial rain scenario is severely out-of-distribution. |
| **M4 `24h` horizon & `2025-01-31` weather scenarios** | `24h` was excluded due to `< 60`-day span; `2025-01-31` (`24 h`) has `NULL` weather (`weather_available_at_t == 0`), causing silent zero-sensitivity. |
| **Cross-domain coupled cascades** | LA (`2012`), Kolkata (`Jan 2025`), and NYC (`2025–2026`) are disjoint cities, time periods, and measurement regimes. No causal link exists across them. |
| **Static identity / metadata edits** | Perturbing `latitude`, `longitude`, `borough_code`, `station_train_mean_ridership`, or `sensor_index` creates nonsensical hybrid entities and is disallowed. |

---

## 4. Scientific Limitations & Integrity Guardrails

1. **Model-Based Sensitivity Estimates, Not Causal Effects**: Every API response, metadata object, and dashboard banner must describe scenario outputs as *"model-based sensitivity estimates from historical correlations"* — never as proven causal predictions or real-world counterfactual guarantees.
2. **Tree-Split Artifacts vs Linear Extrapolation**: HGB and RF yield piecewise-constant step responses (`0.00` flat leaves and occasional non-monotonic jumps across horizons). Ridge yields smooth linear responses that can extrapolate unsafely outside training support.
3. **Autoregressive Dominance**: In M7 NYC Transit, recent ridership, station mean, seasonal anchors, and hour encodings dominate predictions; weather features collectively contribute `< 1.0%` of global RMSE importance.
4. **Domain-Specific Epistemic Caveats**:
   - **M7**: NYC benchmark only; `DST_FALLBACK_UPSTREAM_COLLAPSED` gap at `2026-11-01T05:00:00Z` must be rejected as an origin.
   - **M4**: `MODEL_PREDICTED` Copernicus CAMS `~45 km` grid (not ground telemetry); 31-day January 2025 winter-only coverage; `21/24` models underperformed simple baselines; M4.9 OpenAQ ground-truth bias documented.
   - **M3**: Los Angeles `2012` highway benchmark only; `0.0 mph` is an ambiguous dropout/gridlock sentinel.
   - **M5/M6**: Static rule-based indices only (`is_flood_probability = False`; structural road exposure != accident hotspots).
5. **Safe Percentage-Change Guard**: Compute `percentage_difference = ((scenario - baseline) / baseline) * 100.0` **only** when `abs(baseline_prediction) >= threshold` (`1.0 pax/hr` for M7, `0.5 mph` for M3, `0.5 µg/m³` for M4); otherwise return `percentage_difference = null` with a `PERCENTAGE_UNDEFINED_NEAR_ZERO` note.
6. **Zero Leakage & Read-Only Integrity**: Scenario execution runs strictly in-memory on validated origin rows from test/val splits, never modifies DuckDB or Parquet files, never crosses chronological split boundaries, and always enforces SHA-256 checksum verification before loading `.joblib` artifacts.

---

## 5. Proposed Scenario Engine Architecture

All core logic lives under `src/urbanpulse/simulation/` with zero new third-party dependencies:

- `models.py` — Pydantic v2 domain models (`ScenarioRequest`, `ScenarioResult`, `ChangedFeature`, `ScenarioWarning`, `PlausibilityTier`, `ScenarioProvenance`, `ScenarioXAIComparison`).
- `bounds.py` — Empirical training-distribution quantile bounds loader (`min`, `p1`, `p5`, `p50`, `p95`, `p99`, `max`, `zero_pct`) backed by a precomputed read-only JSON artifact (`artifacts/reports/simulation/empirical_bounds.json`) to avoid scanning multi-million-row Parquets on API requests.
- `catalog.py` — Declarative registry of supported domains, editable features, units, coupling rules, presets, and explicitly blocked scenarios.
- `validators.py` — Hard bounds validation, origin/DST/NULL-weather guards, OOD tier classification (`IN_DISTRIBUTION` within `p5–p95`, `TAIL_DISTRIBUTION` within `min–max` outside `p5–p95`, `OUT_OF_DISTRIBUTION` outside training `min–max`), and physical coherence checks (`PHYSICAL_COHERENCE_WARNING`).
- `transforms.py` — Pure, deterministic coupled feature recomputations for each domain (never mutating input DataFrames).
- `engine.py` — Orchestrator reusing existing SHA-256-verified model loaders (`transit_service.load_verified_model`, `load_trusted_aq_model`, `load_trusted_traffic_model`) and M8 `explain_local_prediction`.

### Execution Flow

```mermaid
flowchart TD
    A["Scenario Request<br/>(domain, entity, origin, horizon, perturbations)"] --> B["Catalog & Domain Gate<br/>(reject blocked domains / invalid features)"]
    B --> C["Read-Only Origin & Trailing History Lookup<br/>(DuckDB / Parquet; reject DST gap & NULL weather)"]
    C --> D["Hard Validation, Empirical OOD Tiering &<br/>Joint Physical Coherence Checks"]
    D --> E["Coupled Feature Recomputation<br/>(transforms.py: x_baseline & x_scenario)"]
    E --> F["Dual Inference via SHA-256-Verified Cached Models<br/>(pred_baseline, pred_scenario)"]
    F --> G["Delta Engine<br/>(abs diff, safe % diff, clip flags, warnings)"]
    E --> H["Optional M8 XAI Delta (M7 Transit only)<br/>(explain_local_prediction on base & scenario)"]
    G --> I["Structured ScenarioResult<br/>(provenance, changed features, limitations)"]
    H --> I
```

### Exact Coupled Feature Equations (`transforms.py`)

1. **M7 NYC Transit**:
   - Precipitation/rain coupling: enforce `0 <= rain <= precipitation`; when `T > 2.0 °C` and user perturbs `precipitation` without `rain`, set `rain = precipitation`; when `T <= 0.0 °C`, set `rain = 0.0` (snow regime) and emit a phase note.
   - Sustained ridership window (optional mode; default is origin-only `ridership` + optional `transfers` scale): update `ridership` and `ridership_lag_{1,2,3,6,12,24}h` from scaled trailing history, then recompute:
     - `ridership_roll_mean_3h = mean(lag_1h, lag_2h, lag_3h)` (`skipna=False`)
     - `ridership_roll_std_3h = std(lag_1h, lag_2h, lag_3h, ddof=1)` (`skipna=False`)
     - `ridership_roll_mean_past_anchors = mean(lag_1h, lag_2h, lag_3h, lag_6h, lag_12h, lag_24h)` (`skipna=False`)
     - `ridership_roll_std_past_anchors = std(lag_1h, lag_2h, lag_3h, lag_6h, lag_12h, lag_24h, ddof=1)` (`skipna=False`)
2. **M4 Kolkata Air Quality**:
   - Wind vector coupling (preserving original `wind_direction_10m` in radians):
     - `wind_u = -wind_speed_10m_new * sin(deg2rad(wdir_deg))`
     - `wind_v = -wind_speed_10m_new * cos(deg2rad(wdir_deg))`
   - Pollutant concentration shock (`target_at_t`, optional sustained trailing window): recompute `roll_mean_{w}h` and `roll_std_{w}h` (`ddof=0`, `min_periods=1`) for `w ∈ {3, 6, 12, 24}` including `t`.
3. **M3 LA METR-LA Traffic**:
   - Apply impulse (`t` only) or sustained window shock clamped to `[0.0, 70.0] mph` over the actual trailing `24`-step sensor history, then recompute:
     - `speed_diff_{dl} = speed_at_t - speed_lag_{dl}` for `dl ∈ {1, 3, 6, 12}`
     - `speed_roll_{mean,std,min,max}_{w}` (`ddof=0`, `min_periods=1`) for `w ∈ {3, 6, 12}`
     - `is_congested_at_t = 1 if (0.0 < speed_at_t < 25.0) else 0`
     - `is_zero_speed_at_t = 1 if (speed_at_t == 0.0) else 0`
     - `congestion_rate_roll_12`, `zero_speed_rate_roll_12` over trailing 12 steps.

---

## 6. Proposed API and Dashboard Architecture

### Backend REST API (`backend/app/api/scenarios.py`, prefix `/api/v1/scenarios`)

| Method & Path | Purpose | Request / Query | Response Model |
| --- | --- | --- | --- |
| `GET /api/v1/scenarios/catalog` | Supported domains, editable parameters, empirical bounds, presets, and explicitly blocked scenarios | None | `ScenarioCatalogResponse` |
| `POST /api/v1/scenarios/simulate` | Run single baseline vs scenario sensitivity estimate (multi-horizon + optional M8 XAI delta for M7) | `ScenarioSimulateRequest` | `ScenarioSimulateResponse` |
| `POST /api/v1/scenarios/compare` | Compare up to `4` named scenario variants against `1` shared baseline | `ScenarioCompareRequest` | `ScenarioCompareResponse` |
| `GET /api/v1/scenarios/limitations` | Machine-readable scientific caveats, non-causality notice, and blocked-scenario justifications | None | `ScenarioLimitationsResponse` |

**Example `ScenarioSimulateRequest`**:
```json
{
  "domain": "nyc_transit",
  "entity_id": "611",
  "origin_timestamp_utc": "2026-11-30T04:00:00+00:00",
  "horizon_hours": 6,
  "mode": "sustained_window",
  "include_xai": true,
  "perturbations": [
    { "feature": "precipitation", "op": "delta", "value": 2.0 },
    { "feature": "temperature_2m", "op": "delta", "value": -4.0 },
    { "feature": "wind_speed_10m", "op": "delta", "value": 8.0 }
  ]
}
```

**Example `ScenarioSimulateResponse` (abbreviated structure)**:
```json
{
  "domain": "nyc_transit",
  "city_label": "New York City (Benchmark)",
  "data_type": "BENCHMARK_CITY",
  "unit": "passengers/hour",
  "estimation_type": "MODEL_BASED_SENSITIVITY_ESTIMATE",
  "plausibility_tier": "TAIL_DISTRIBUTION",
  "baseline_prediction": 1863.33,
  "scenario_prediction": 1842.10,
  "absolute_difference": -21.23,
  "percentage_difference": -1.14,
  "clipping_applied": false,
  "multi_horizon": [],
  "changed_features": [
    { "feature": "precipitation", "baseline_value": 0.0, "scenario_value": 2.0, "origin": "user_perturbed", "unit": "mm/h" },
    { "feature": "rain", "baseline_value": 0.0, "scenario_value": 2.0, "origin": "derived_recomputed", "unit": "mm/h" }
  ],
  "warnings": [],
  "xai_comparison": { "method": "tree_path_saabas_hist_gradient_boosting", "top_contribution_shifts": [] },
  "provenance": { "model_name": "hist_gradient_boosting", "artifact_sha256": "...", "origin_timestamp_utc": "..." },
  "limitations": ["Model-based sensitivity estimate, not a proven causal effect."]
}
```

**HTTP Status Mapping** (consistent with [transit.py](../backend/app/api/transit.py)): `200 OK`, `400 Bad Request` (blocked domain, unsupported feature/horizon, DST gap, `NULL` weather origin, malformed range), `404 Not Found` (unknown station/sensor), `422 Unprocessable Entity` (Pydantic schema violation), `500 Internal Server Error` (SHA-256 mismatch or reconstruction failure), `503 Service Unavailable` (missing warehouse Parquet or model artifact).

### Frontend Dashboard (`frontend/src/pages/ScenarioSimulator.tsx`)

Follows the existing navy/slate UrbanPulse AI design system and lazy-loading pattern in [App.tsx](../frontend/src/App.tsx) without altering any of the `12` existing pages:

1. **Domain Selector & Provenance Header**: Tabs for `NYC MTA Transit` (Primary), `Kolkata Air Quality [Prototype]` (Limited), and `Los Angeles Traffic` (State-only), each displaying city/data-type badges (`BENCHMARK_CITY` / `MODEL_PREDICTED`), plus a collapsible **Unavailable / Blocked Scenarios** disclosure panel explaining why Kolkata Transit, Flood, and Accident what-ifs are unavailable.
2. **Entity, Origin & Preset Controls**: Station/sensor/pollutant selector, valid origin picker (auto-filtering `NULL`-weather rows on M4), horizon selector, impulse vs sustained mode toggle (M7/M3), preset pills (e.g., *Heavy Rain & Wind*, *Warm Windy Dispersion*, *Peak Congestion Drop*), parameter sliders/inputs annotated with `p5–p95` normal and `min–max` tail bands, and **Reset to Baseline**.
3. **KPI Comparison Cards**: Baseline Prediction, Scenario Prediction, Absolute Delta, Safe % Delta (renders `N/A — near-zero baseline` when `null`), and Plausibility Tier badge (`IN_DISTRIBUTION`, `TAIL_DISTRIBUTION`, `OUT_OF_DISTRIBUTION`).
4. **Interactive Visualizations (Recharts)**:
   - Multi-horizon **Baseline vs Scenario** grouped bar/line chart.
   - **M8 XAI Attribution Shift** diverging bar chart (M7 Transit only) comparing top signed tree-path shifts between baseline and scenario.
5. **Audit & Transparency Tables**:
   - **Changed Features Breakdown** distinguishing `user_perturbed` vs `derived_recomputed` features.
   - **Warnings & Limitations Banner** (non-causality, tree flat-leaf behavior, M4 `21/24` baseline underperformance, CAMS `~45 km` grid, NYC-only / LA-only benchmark separation).
6. **States & Responsiveness**: Full loading, empty, OOD warning, validation error, and `503` unavailable states; verified for desktop (`1440×900`) and mobile (`390×844`) with zero horizontal overflow.

---

## 7. Required Files and Test Strategy

### New Files to Create (M9.2–M9.5)

- **Core engine (`src/urbanpulse/simulation/`)**: `__init__.py`, `models.py`, `bounds.py`, `catalog.py`, `validators.py`, `transforms.py`, `engine.py`.
- **Precomputed bounds script & artifact**: `scripts/build_m9_empirical_bounds.py`, `artifacts/reports/simulation/empirical_bounds.json` (gitignored artifact).
- **Backend API (`backend/app/`)**: `schemas/scenarios.py`, `services/scenarios_service.py`, `api/scenarios.py`.
- **Frontend (`frontend/src/`)**: `types/scenarios.ts`, `pages/ScenarioSimulator.tsx`.
- **Tests**: `tests/test_m9_simulation.py`, `tests/test_m9_scenarios_api.py`, `frontend/src/test/scenarios.test.tsx`.
- **Documentation**: `docs/M9_2_SCENARIO_ENGINE.md`, `docs/M9_3_SCENARIO_API.md`, `docs/M9_4_SCENARIO_DASHBOARD.md`, `docs/M9_5_FINAL_VERIFICATION.md`.

### Minimal Wiring Edits (3 Existing Files Only)

- [main.py](../backend/app/main.py) — register `scenarios_router`.
- [App.tsx](../frontend/src/App.tsx) — lazy-import and add `Scenario Simulator` to `NAV_ITEMS`.
- [client.ts](../frontend/src/api/client.ts) — add typed `/api/v1/scenarios/*` client methods.

### Test Strategy

1. **Identity & Parity**: Zero perturbation (`delta = 0`) reproduces exact existing M7, M4, and M3 baseline predictions (`|diff| < 1e-6`).
2. **Coupled Transform Accuracy**: Verify `wind_u`/`wind_v` vector conservation, `0 <= rain <= precipitation` and temperature-phase rules, M4 rolling stats (incl. `t`), M7 rolling stats (lags `< t`), and M3 congestion/diff/rolling recomputation.
3. **Validation & Safety**: Reject blocked domains, invalid features, DST gap, `2025-01-31` `NULL`-weather M4 origins, `24h` M4 horizon, and static metadata edits with clean `400`/`404` responses; verify `percentage_difference is None` near zero; verify SHA-256 mismatch raises `500`.
4. **M8 XAI Delta Reconciliation**: Verify baseline & scenario additive reconstruction (`< 1e-4`) and feature order parity across all 5 M7 horizons.
5. **Read-Only Guarantee**: Assert M7/M4/M3 model artifact SHA-256 digests and DuckDB/Parquet files remain unchanged.
6. **Frontend & Full Regression**: Vitest component tests, `tsc --noEmit`, `vite build`, full `pytest`, Ruff, MyPy, `pip check`, and live browser QA (`1440×900` & `390×844`).

---

## 8. Implementation Roadmap

| Stage | Objective | Key Deliverables & Exit Gate |
| --- | --- | --- |
| **M9.1** | Feasibility & Architecture Audit *(this report)* | `docs/M9_1_SCENARIO_FEASIBILITY_REPORT.md` approved by user. |
| **M9.2** | Scenario Simulation Engine | `src/urbanpulse/simulation/*`, `scripts/build_m9_empirical_bounds.py`, `artifacts/reports/simulation/empirical_bounds.json`, `tests/test_m9_simulation.py`, `docs/M9_2_SCENARIO_ENGINE.md`. Exit: unit/identity/coupling/XAI/hash-invariance tests pass; Ruff & MyPy clean. |
| **M9.3** | FastAPI Backend Integration | `backend/app/schemas/scenarios.py`, `services/scenarios_service.py`, `api/scenarios.py`, `main.py` wiring, `tests/test_m9_scenarios_api.py`, `docs/M9_3_SCENARIO_API.md`. Exit: all 4 endpoints + error paths verified; M1–M8 API regressions pass. |
| **M9.4** | React Dashboard Integration | `frontend/src/types/scenarios.ts`, `client.ts` methods, `pages/ScenarioSimulator.tsx`, `App.tsx` nav wiring, `scenarios.test.tsx`, `docs/M9_4_SCENARIO_DASHBOARD.md`. Exit: Vitest, `tsc --noEmit`, and `vite build` pass. |
| **M9.5** | Independent Audit, Browser QA & Freeze | Live desktop (`1440×900`) & mobile (`390×844`) browser QA, independent numerical check, full backend/frontend verification suite, `docs/M9_5_FINAL_VERIFICATION.md`. Exit: zero console/API errors, all hashes unchanged, M9 frozen. |

---

## 9. Estimated Computational Requirements

Measured directly on the current Windows CPU-only environment (no GPU, zero new dependencies, zero retraining):

- **Model Artifact Disk Footprint**: `99.87 MB` total across all `3` active domains — M7 Transit `71.06 MB` (`15` files, max `15.65 MB`), M3 Traffic `22.09 MB` (`9` files, max `7.03 MB`), M4 Air Quality `6.72 MB` (`72` files, max `0.23 MB`).
- **Measured Cold Model Load Latency**:
  - M7 HGB (`1h–12h`): `72.4–80.1 ms` each; M7 RF (`24h`): `768.0 ms`.
  - M4 Ridge: `14.6–18.1 ms`; M4 RF: `60.6 ms`.
  - M3 RF: `370.8–405.9 ms`; M3 HGB: `71.0 ms`.
- **Measured Warm Per-Request Inference + XAI Latency**:
  - M7 single horizon: `19.4–65.3 ms` predict + `27.5–63.8 ms` M8 XAI (`~50–130 ms` warm; first-call cold HGB `~188.8 ms` predict + `141.7 ms` XAI). All `5` horizons combined: `~150–250 ms` warm.
  - M4 single horizon: `3.3–60.3 ms`.
  - M3 single horizon: `19.1–62.7 ms`.
- **Estimated Memory Overhead**: `< 350 MB` additional RAM when caching the active selected models in process memory. Empirical bounds JSON (`empirical_bounds.json`) will be `< 20 KB`.

---

## 10. Final Feasibility Decision

UrbanPulse AI already possesses SHA-256-verified trained models, strictly causal feature pipelines, an exact additive pure-NumPy XAI engine (M8), and mature FastAPI/React patterns sufficient to build an honest, fast, CPU-only **What-if Scenario Sensitivity Simulator** without retraining or installing new packages.

However, scope must remain strictly bounded by real data availability:
- **Primary domain**: M7 NYC MTA Transit Demand (`1h–24h`, ERA5 weather + ridership/transfers + M8 XAI attribution shifts).
- **Secondary limited domains**: M4 Kolkata Air Quality (`1h–12h`, `weather_available_at_t == 1` only, no rainfall, CAMS prototype caveats prominently disclosed) and M3 LA METR-LA Traffic (`15m–60m`, speed/congestion state shocks only, no weather).
- **Explicitly blocked**: Kolkata transit demand, Kolkata flood/waterlogging rainfall scenarios, Kolkata accident/crash scenarios, M4 rainfall/`24h`/`2025-01-31` weather, and cross-domain cascades.

**Final Decision**: **`READY WITH LIMITATIONS`**

*(Read-only audit complete. Stopping here and waiting for user approval before starting M9.2.)*
