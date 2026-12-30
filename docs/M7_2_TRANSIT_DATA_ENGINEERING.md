# Module 7.2 — Transit Data Engineering & Real Dataset Acquisition

**Module:** `src/urbanpulse/transit/` (`models.py`, `ingestion.py`, `validation.py`, `warehouse.py`, `data_loader.py`)  
**CLI Entry Point:** `scripts/run_m7_2_transit_data_engineering.py`  
**Quality Report:** `artifacts/reports/transit/m7_2_data_quality.json`  
**Architecture Reference:** [M7 Data Feasibility Report](M7_DATA_FEASIBILITY_REPORT.md)

---

## 1. Datasets Acquired & Provenance

| Track | Dataset & Source | City & Provenance | Coverage & Volume |
| --- | --- | --- | --- |
| **Benchmark Demand** | **NYC MTA Subway Hourly Ridership: Beginning 2025** (`5wq4-mkjj`, `https://data.ny.gov/resource/5wq4-mkjj.json`) | `city = new_york_city`, `source_type = REAL_OBSERVED` (`BENCHMARK_CITY`) | **`3,679,805`** accepted hourly station-complex rows across **`428`** stations and **`5`** boroughs (`2025-12-01T05:00:00Z` to `2026-12-01T04:00:00Z`, 12 complete months) |
| **Benchmark Weather** | **Open-Meteo Historical Weather API** (`ECMWF ERA5` reanalysis, ~`25 km` grid at `40.7381°N, -74.0425°W`, `CC BY 4.0`) | `city = new_york_city`, `source_type = REAL_OBSERVED` *(reanalysis product)* | **`8,759`** hourly rows (`0` nulls across all 7 variables), **`100.0%`** matched (`3,679,805 / 3,679,805` rows) with zero interpolation |
| **Kolkata Infrastructure** | **Geofabrik Eastern Zone India OSM PBF** (`eastern-zone-latest.osm.pbf`, MD5 `f0fb3092a804049e4ca5b41c79e83118`, `ODbL`) | `city = kolkata`, `source_type = INFRASTRUCTURE` | **`733`** transit stops clipped to `100` of `141` KMC wards (`295` subway nodes, `281` bus stops, `157` public-transport nodes; `35` H3 Res 7, `127` H3 Res 8 cells); **`0` ridership records** |

---

## 2. Data Quality, Validation & DuckDB Warehouse Views

- **NYC MTA Quality**: `3,679,975` SoQL-aggregated raw rows -> **`170` negative ridership/transfer rows rejected**, `0` invalid timestamps, `0` invalid coordinates, `0` duplicates removed, `0` missing ridership rows -> **`3,679,805` accepted rows** (`passengers/hour`).
- **Timezone & DST Handling**: `America/New_York` wall-clock timestamps converted to `UTC` (preserving `timestamp_local` and `timestamp_utc`), explaining `8,759` hourly ERA5 rows across the `2025-12-01`–`2026-11-30` year (`2026-03-08` spring-forward DST).
- **DuckDB Views Registered** (M1–M6 views preserved intact):
  - `nyc_mta_hourly_ridership` (`3,679,805` rows)
  - `nyc_weather_hourly` (`8,759` rows)
  - `nyc_mta_ridership_weather_aligned` (`3,679,805` rows)
  - `kolkata_transit_stops` (`733` rows)
  - `kolkata_transit_ward_summary` (`141` rows, `ridership_data_available = False`)

---

## 3. Reproducible Execution

```powershell
.\.venv\Scripts\python.exe scripts\run_m7_2_transit_data_engineering.py
```
