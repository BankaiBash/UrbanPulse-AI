# M4.9 — Ground-Truth Validation Report (OpenAQ v3 vs. Copernicus CAMS)

**Status:** **`PARTIAL`**  
**Execution Date:** `2026-12-23`  
**Provenance Enforced:** OpenAQ v3 = `REAL_OBSERVED` · Copernicus CAMS = `MODEL_PREDICTED`  
**Artifact Output:** `artifacts/reports/air_quality/m4_9_ground_truth_validation.json`

---

## 1. Ingested OpenAQ v3 Inventory & Warehouse Verification

| Artifact / View | Count | Details |
| --- | ---: | --- |
| `kolkata_air_quality_stations.parquet` (`v_air_quality_stations`) | `17` stations | Kolkata & Howrah bounding box (`22.40–22.72°N`, `88.20–88.50°E`) |
| `kolkata_air_quality_sensors.parquet` | `164` sensors | `pm25` (`17`), `pm10` (`15`), `no2` (`15`), `so2` (`15`), `co` (`15`), `o3` (`15`), plus `no`, `nox`, and meteorology |
| `kolkata_air_quality_observations.parquet` (`v_air_quality_observations`) | `744` rows | `680` `VALID` + `64` `WARNING` (`missing_value`, `8.60%` missing), `0` `INVALID` |
| `kolkata_air_quality_observations_valid.parquet` | `744` rows | `0` duplicates, `0` negative values, `0` cadence gaps |
| **Temporal Coverage (OpenAQ)** | `744` hours | `2024-12-31T23:30:00Z` → `2025-01-31T22:30:00Z` (`2025-01-01 05:00` → `2025-02-01 04:00 IST`) |
| **Observed Station & Pollutant** | `1` station, `1` pollutant | `station_id = 8172` (`US Diplomatic Post: Kolkata`, `22.56263°N, 88.36304°E`), `pm25` (`µg/m³`) |

---

## 2. CAMS (`MODEL_PREDICTED`) vs. Ground Station (`REAL_OBSERVED`) Validation

Evaluated strictly on exact hourly UTC timestamp matches within the `<= 50.0 km` spatial threshold and `>= 24` minimum sample requirement (`evaluate_cams_against_stations()`):

| Station ID | Station Name | Pollutant | Unit | Distance to CAMS Grid | Matched Hours | MAE | RMSE | Bias (`CAMS - Station`) | Pearson `r` | Spearman `ρ` |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `8172` | `US Diplomatic Post: Kolkata` | `pm25` | `µg/m³` | `5.627 km` | **`675`** | **`50.3490`** | **`65.3464`** | **`-40.3393`** | **`0.6833`** | **`0.7721`** |

- **Scientific Interpretation**:
  - **Spatial & Sample Validity**: `5.627 km <= 50.0 km` and `675 >= 24` matched hours (`64` hours were `missing_value` in OpenAQ; `5` hours on `2025-02-01 00:00–04:00 IST` fell outside CAMS's `2025-01-31 23:00 IST` window).
  - **Strong Temporal Tracking, Large Negative Bias**: CAMS (`~45 km` global model) tracks the winter diurnal/synoptic PM2.5 ordering well (`ρ = 0.7721`, `r = 0.6833`), **but systematically underestimates ground-level Central Kolkata winter PM2.5 by `-40.34 µg/m³`** (station median `165.5`, max `434.0 µg/m³` vs. CAMS median `123.9`, max `363.2 µg/m³`). This confirms why `MODEL_PREDICTED` CAMS values must never be presented as equivalent to `REAL_OBSERVED` ground telemetry.

---

## 3. Stations & Pollutants With Insufficient / Zero Overlap

Why final status is **`PARTIAL`** (not `COMPLETE`):
- **Unobserved Pollutants (`5 / 6`)**: `pm10`, `no2`, `so2`, `co`, `o3` (`0` ingested hourly records in `kolkata_air_quality_observations.parquet`).
- **Discovered Stations With `0` Ingested Observations (`16 / 17`)**:
  - Legacy/ended before 2025: `716`, `910`, `2460`, `6310`
  - Active CPCB/WBPCB stations with `0` hourly rows retrieved in the Jan 2025 run: `5614` (Padmapukur), `6946` (Belur Math), `6950` (Jadavpur), `6981` (Fort William), `10633` (Victoria), `10844` (Ghusuri), `10851` (Bidhannagar), `10904` (Rabindra Sarobar), `10918` (Ballygunge), `3409320` (Rabindra Bharati), `3409524` (Botanical Garden), `3409530` (Dasnagar).

---

## 4. Quality & Regression Verification

Verified after final edits with zero M1–M4 model retraining or raw data deletion:
- `.\.venv\Scripts\ruff.exe check src backend tests` → `All checks passed!`
- `.\.venv\Scripts\mypy.exe src backend` → `Success: no issues found in 88 source files`
- `.\.venv\Scripts\python.exe -m pip check` → `No broken requirements found.`
- `.\.venv\Scripts\python.exe -m pytest -q` → **`156 passed`** (including unit tests in `test_m4_9_ground_truth_validation.py` and warehouse integration test in `test_m4_9_ground_truth_warehouse.py`)
