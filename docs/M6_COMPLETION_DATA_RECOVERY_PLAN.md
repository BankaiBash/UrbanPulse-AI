# M6 Completion Data Recovery Plan — Kolkata Road Accident Intelligence & OSM Road Network

**Audit Date:** `2026-12-24`  
**Audit Mode:** Read-Only Source Investigation (zero code, `.env`, or dataset modifications)

---

## 1. Source-by-Source Investigation & Classification

### A. Kolkata Historical Road Accident Records

| Source & URL | Organization & License | Data Actually Available | Coverage & Granularity | Access Classification | Resolves M6 Blocker? |
| --- | --- | --- | --- | --- | --- |
| **Kolkata Police Traffic Statistics Dept. (incl. NIUA 2014–2016 Road-Safety Study)**<br>`https://kolkatapolice.gov.in` / `https://niua.in` | Kolkata Police-Traffic, Lalbazar (SPIO) / NIUA | Secondary GPS accident locations (minor, grievous, fatal) were shared strictly with researchers (NIUA / JP Research / RASSI); **raw GPS coordinates are NOT publicly downloadable**. | Kolkata Municipal Corporation area (`2014–2016` in NIUA study; ongoing internal police logs) | **`REQUIRES_FORMAL_REQUEST`** *(Formal academic data request or RTI application to SPIO, Kolkata Police HQ, 18 Lalbazar St, Kolkata - 700001)* | **YES if granted**, **NO without user action/approval** |
| **NCRB ADSI (`https://ncrb.gov.in`) & MoRTH / `data.gov.in`** | NCRB (MHA) / MoRTH (`GODL`) | Annual city/state aggregate tables (total fatal/injured, cause & vehicle-type breakdowns). **Zero latitude/longitude coordinates, zero timestamps, zero street IDs.** | Million-plus city aggregates (Kolkata), annual | **`AVAILABLE`** (NCRB PDFs/tables) / **`REQUIRES_API_ACCESS`** (`data.gov.in` free key) | **NO** — aggregate counts cannot support spatial hotspot detection |
| **MoRTH e-DAR (Electronic Detailed Accident Report)**<br>`https://morth.gov.in` | MoRTH, Govt. of India | Digitized police crash reports | India police jurisdictions | **`RESTRICTED`** (government/police access only) | **NO** (not publicly accessible) |
| **Synthetic / Community Kaggle "Kolkata Accident" CSVs** | Unverified third-party | Frequently contain synthetic or redistributed coordinates | Unverified | **`UNAVAILABLE`** *(Rejected per project epistemic rules)* | **NO** |
| **NYC Motor Vehicle Collisions / UK STATS19**<br>`https://data.cityofnewyork.us` / `https://www.data.gov.uk` | NYPD (`Open`) / UK DfT (`OGL v3.0`) | Genuine geocoded, timestamped crash points with severity & road context | **NYC / Great Britain (NOT Kolkata)** | **`AVAILABLE`** (no key required) | **Benchmark City only** (`BENCHMARK_CITY`), never Kolkata |

### B. Kolkata Road Network (`kolkata_roads`)

| Source & URL | Organization & License | Data Actually Available | Access & Extraction Method | Access Classification | Resolves M6 Road Blocker? |
| --- | --- | --- | --- | --- | --- |
| **Geofabrik Eastern Zone India**<br>`https://download.geofabrik.de/asia/india/eastern-zone-latest.osm.pbf` | OpenStreetMap Contributors / Geofabrik (`ODbL`) | **Verified HTTP 200 (`248,644,872` bytes / ~`237.1 MiB`)**. Full vector road geometries, `highway` class, `name`, `lanes`, `maxspeed`, `oneway`, `surface`, `lit`, `traffic_signals`, plus waterways (`M5` bonus). *(Note: `.shp.zip` returned HTTP 404.)* | Download `eastern-zone-latest.osm.pbf` (avoiding full `1.5+ GB` India PBF), stream-filter to Kolkata bbox (`88.20, 22.40, 88.50, 22.72`) via `pyogrio`/GDAL OSM driver or `osmium`, and clip to `kolkata_wards.parquet` (`141` wards, `186.573 km²`). | **`AVAILABLE`** (free, no key, automated) | **YES** — completely resolves `kolkata_roads = 0` and unlocks **M6 CASE B (Relative Road-Risk Exposure Index)** |

---

## 2. Staged Recovery Plan for M6

1. **Stage B1 — Automated Kolkata OSM Road & Intersection Ingestion (`AVAILABLE` — No User Action Required)**:
   - Stream-extract Kolkata's road network (`motorway` through `residential` + intersections, `lanes`, `maxspeed`, `oneway`, `lit`) from Geofabrik `eastern-zone-latest.osm.pbf` clipped to the `141` KMC wards (`186.573 km²`), populating `kolkata_roads` (and optionally `kolkata_waterways` for M5).
2. **Stage B2 — Unlock M6 CASE B (Kolkata Relative Road-Risk Exposure Index)**:
   - Re-run `scripts/run_m6_2_accident_data_engineering.py` through `run_m6_5_accident_evaluation.py` with populated `kolkata_roads`.
   - Transitions M6 from `CASE_C_INSUFFICIENT_DATA` to **`CASE_B_RELATIVE_ROAD_RISK`** (explicitly labeled `RELATIVE_ROAD_EXPOSURE_NOT_ACCIDENT_HOTSPOT` — structural road-exposure index, **not** observed accident hotspots).
3. **Stage B3 — Path to Full `CASE_A_HOTSPOT_DETECTION` (Requires User Action)**:
   - **Option 1 (Kolkata Real Data)**: User submits a formal data request / RTI to **SPIO, Kolkata Police HQ (Lalbazar)** for geocoded 2024–2026 traffic accident coordinates.
   - **Option 2 (Benchmark City Hotspot Demo, parallel to M3 `METR-LA`)**: Ingest **NYC Motor Vehicle Collisions** or **UK STATS19** under an explicit `BENCHMARK_CITY` badge to demonstrate genuine KDE, Getis-Ord $G_i^*$, and DBSCAN hotspot detection without misrepresenting it as Kolkata.
