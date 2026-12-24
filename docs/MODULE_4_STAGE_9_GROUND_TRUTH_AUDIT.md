# Module 4.9 — Ground-Truth Data Integration & Robustness Audit

**Audit Date:** 2026-12-23  
**Ground-Truth Validation Status:** **`BLOCKED` (`PENDING_CREDENTIALS`)** — `.env` is absent and `OPENAQ_API_KEY` is unconfigured (`0` OpenAQ observations stored locally).

---

## 1. Epistemic Distinction: Model-Predicted vs. Observed Station Data

| Property | Copernicus CAMS (`kolkata_air_quality_cams`) | OpenAQ v3 / CPCB CCR (`air_quality_observations`) |
| --- | --- | --- |
| **Provenance (`data_type`)** | `MODEL_PREDICTED` | `REAL_OBSERVED` |
| **Measurement Mechanism** | Global atmospheric NWP assimilation/forecast | Reference-grade ground CAAQMS monitors (CPCB/WBPCB) |
| **Spatial Resolution** | ~45 km single grid cell (`22.600°N, 88.400°E`) | Point coordinates per station (e.g., Jadavpur, Ballygunge, Bidhannagar, Fort William, Rabindra Bharati) |
| **Current Warehouse State** | `744` hourly rows (Jan 2025, winter-only) | `0` rows (`PENDING_CREDENTIALS`) |
| **Legitimate Use** | Short-window surrogate prototype / exogenous baseline | Genuine Kolkata station forecasting & CAMS bias validation |

> **Strict Rule**: CAMS grid estimates and ground-station observations must **never** be pooled or treated as equivalent measurements.

---

## 2. OpenAQ v3 API Audit & Local Setup Guide

Inspected [src/urbanpulse/ingestion/openaq.py](file:///c:/Users/ABHIKHYA/OneDrive/Documents/UrbanPulse-AI/src/urbanpulse/ingestion/openaq.py) and current OpenAQ API v3 docs:
- **Endpoints Used**:
  - Discovery: `GET https://api.openaq.org/v3/locations?bbox=88.20,22.40,88.50,22.72&limit=100`
  - Hourly History: `GET https://api.openaq.org/v3/sensors/{sensor_id}/measurements/hourly?datetime_from=...&datetime_to=...&limit=100&page=1`
- **Authentication**: Requires `X-API-Key` header (`OPENAQ_API_KEY` in local `.env`).
- **Pagination Note for Multi-Month Ingestion**: `openaq.py` defaults to `max_pages_per_sensor = 10` (`1,000` hourly rows ≈ 41 days per call). For multi-season / 12-month history, ingest in 30-day windows (deterministic `observation_id` deduplication merges idempotently) or increase `max_pages_per_sensor`.
- **Legacy Station IDs**: OpenAQ v3 aggregates CPCB/WBPCB feeds and may list inactive/legacy IDs alongside active nodes (e.g., Rabindra Bharati University / Victoria Memorial); verify `datetimeLast` during discovery.

### Exact Windows PowerShell Setup Steps

```powershell
# 1. Create a free account at https://explore.openaq.org and generate an API key in Account Settings
# 2. Create local .env from .env.example (never commit .env to Git)
Copy-Item .env.example .env
# Edit .env and set: OPENAQ_API_KEY=your_actual_key

# 3. Discover real Kolkata CPCB/WBPCB stations and sensors
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py discover-stations --city kolkata

# 4. Ingest overlapping Jan 2025 window first (for CAMS ground-truth validation)
.\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py ingest-air-quality --city kolkata --start-date 2025-01-01 --end-date 2025-01-31

# 5. Run the M4.9 ground-truth validation pipeline (CAMS vs. real stations)
.\.venv\Scripts\python.exe -c "import json, sys; sys.path.insert(0,'src'); from urbanpulse.air_quality.ground_truth_validation import run_ground_truth_validation; print(json.dumps(run_ground_truth_validation(), indent=2))"
```

---

## 3. Legitimate Sources for Longer Multi-Season Historical Coverage

1. **OpenAQ API v3** (`OPENAQ_API_KEY` required): Multi-year hourly measurements for Kolkata CPCB/WBPCB stations (Jadavpur, Bidhannagar, Ballygunge, Fort William, Rabindra Bharati University).
2. **CPCB CCR Portal** (`https://app.cpcbccr.com/ccr/#/login`, free account): Official hourly/daily CAAQM CSV/XLSX exports for West Bengal → Kolkata stations.
3. **Open-Meteo ERA5 Historical Weather** (`no API key`, CC BY 4.0): Gap-free hourly meteorology from 1940–present to match any multi-year station timeline.
4. **Open-Meteo CAMS Archive** (`no API key`, CC BY 4.0): Multi-year `MODEL_PREDICTED` NWP series (~2022–present) usable **only** as an exogenous feature/baseline alongside real station targets.
