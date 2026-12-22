# Module 1 — Urban Data Engineering

This document describes the reproducible data ingestion, validation, quality scoring, transformation, and serving architecture implemented for **Module 1** of **UrbanPulse AI**.

> **Environment Note**: Python 3.12 was requested; this workstation currently has Python **3.13.6** and **3.14.7** installed. Module 1 uses **Python 3.13.6** in `.venv` for broad wheel compatibility, while `pyproject.toml` targets `requires-python = ">=3.12"`.

---

## 1. Registered Datasets (Kolkata, India)

| Dataset ID | Source | Provenance Badge | Access |
| --- | --- | --- | --- |
| `kolkata_weather_hourly` | Open-Meteo Historical Weather API (`ERA5`/`ERA5-Land`) | `HISTORICAL` | Free, no API key (CC BY 4.0) |
| `kolkata_air_quality_cams` | Open-Meteo Air Quality API (`Copernicus CAMS` ~45 km global model) | `MODEL_PREDICTED` | Free, no API key (CC BY 4.0) |
| `kolkata_air_quality_openaq` | OpenAQ API v3 / CPCB CCR CSV or JSON export | `REAL_OBSERVED` | Live API requires `OPENAQ_API_KEY` env var; local CSV/JSON upload supported |

---

## 2. Pipeline Architecture & Stages

Every run executes 10 discrete, logged steps via `src/urbanpulse/data_engineering/pipeline.py`:

1. **`acquire_raw`** — Saves immutable raw JSON/CSV to `data/raw/kolkata/<dataset_id>/` alongside a SHA-256 `manifest.json` (never modified by cleaning).
2. **`load_raw`** — Parses raw CSV/JSON (including Open-Meteo columnar `hourly` JSON) into a DataFrame.
3. **`normalize_schema`** — Converts headers to deterministic `snake_case` and records rename mappings.
4. **`validate_schema`** — Checks presence of required columns and captures dtypes.
5. **`standardize_timestamps`** — Parses timestamps to **UTC** (`timestamp`) and adds local city time (`timestamp_local` in `Asia/Kolkata`); counts unparseable timestamps and detects hourly gaps.
6. **`validate_coordinates`** — Validates global bounds (`[-90, 90]`, `[-180, 180]`) and Kolkata bounding box (`22.40–22.72°N`, `88.20–88.50°E`).
7. **`detect_duplicates`** — Counts both exact full-row duplicates and business-key duplicates.
8. **`transform_and_flag`** — Documented, deterministic operations:
   - Deduplicates business-key duplicates (`keep="first"`; raw file stays untouched).
   - Sorts chronologically by UTC timestamp.
   - Attaches `city_id`, `dataset_id`, and `data_type` provenance columns.
   - **Flags** physical-bound violations (`is_range_violation_<col>`) and Tukey IQR statistical outliers (`is_outlier_<col>`, `1.5×IQR`) plus `has_quality_flag` — **never silently deletes or overwrites suspicious values**.
9. **`compute_quality_score`** — Computes the transparent 0–100 Data Quality Score.
10. **`persist_outputs`** — Writes processed **Parquet** (`data/processed/kolkata/<dataset_id>.parquet`), refreshes **DuckDB** view (`data/warehouses/urbanpulse.duckdb`), and saves `quality_report.json` + preview slices under `artifacts/reports/pipelines/<dataset_id>/`.

---

## 3. Documented Data Quality Score (0–100)

```text
Score = 0.30 × Completeness
      + 0.20 × Uniqueness
      + 0.25 × SchemaAndTimestampValidity
      + 0.15 × Plausibility
      + 0.10 × SpatialValidity
```

- **Completeness (30%)**: `100 - overall_missing_cell_pct`
- **Uniqueness (20%)**: `100 - key_duplicate_row_pct`
- **Schema & Timestamps (25%)**: `0.5 × required_columns_present_pct + 0.5 × valid_timestamp_pct`
- **Plausibility (15%)**: `100 - (5 × physical_range_violation_pct) - min(15, 0.5 × iqr_outlier_pct)` (gentle capped IQR penalty so genuine monsoon/winter extremes are not unfairly destroyed)
- **Spatial Validity (10%)**: Percentage of rows with valid coordinates inside the configured Kolkata bounding box. If a dataset has no coordinate columns, the 10% weight is redistributed proportionally across the remaining 4 components.

Grades: **A** (`≥ 90` Production-Ready), **B** (`75–89.9` Usable with Review), **C** (`60–74.9` Needs Remediation), **D** (`< 60` Poor Quality).

---

## 4. Reproducible Windows PowerShell Setup

```powershell
# 1. Create virtual environment (Python 3.12+ / 3.13 used on this machine)
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Optional: copy .env.example to .env if you want live OpenAQ v3 ingestion
Copy-Item .env.example .env

# 4. Install frontend dependencies
cd frontend
npm install
cd ..
```

---

## 5. Running the Pipeline (CLI)

```powershell
# Fetch real hourly Kolkata weather (Open-Meteo ERA5, no API key)
.\.venv\Scripts\python.exe scripts\run_pipeline.py --dataset kolkata_weather_hourly --fetch --start-date 2024-01-01 --end-date 2024-12-31

# Fetch real hourly Kolkata air quality estimates (Open-Meteo CAMS, no API key)
.\.venv\Scripts\python.exe scripts\run_pipeline.py --dataset kolkata_air_quality_cams --fetch --start-date 2025-01-01 --end-date 2025-01-31

# Optional: ingest a local CPCB/OpenAQ CSV or JSON export
.\.venv\Scripts\python.exe scripts\run_pipeline.py --dataset kolkata_air_quality_openaq --input path\to\cpcb_export.csv
```

---

## 6. Starting the Backend & Data Pipeline Monitor UI

Open **two** PowerShell terminals in the repository root:

**Terminal 1 — FastAPI Backend** (`http://127.0.0.1:8000`)
```powershell
$env:PYTHONPATH = "src;backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — React Frontend** (`http://localhost:5173`)
```powershell
cd frontend
npm run dev
```

---

## 7. Remaining Limitations

1. **OpenAQ v3 Live Key**: Live ground-truth station fetching requires registering a free `OPENAQ_API_KEY` in `.env` (or manually uploading CPCB CCR CSV/JSON exports).
2. **Coarse Spatial Grid on Weather/CAMS**: Open-Meteo ERA5 and CAMS represent single-point grid cells centered on Central Kolkata (~9–45 km resolution), not neighborhood micro-climate sensors.
3. **Synchronous Pipeline Execution**: Runs execute synchronously per request (fast for monthly/annual tabular data). Larger geospatial rasters in Module 5 may warrant background job queues.
4. **Python Version**: Developed and tested on Python `3.13.6` (machine did not have `3.12` pre-installed); compatible with `>=3.12`.
