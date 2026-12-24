# Module 6.4 — Road Accident Hotspot Detection and Modelling

**Module:** `src/urbanpulse/accidents/modelling.py`  
**CLI Entry Point:** `scripts/run_m6_4_accident_modelling.py`  
**Metadata Artifact:** `artifacts/reports/accidents/m6_4_modelling_metadata.json`

---

## 1. Selected Methodology: **CASE C — Insufficient Data (`CASE_C_INSUFFICIENT_DATA`)**

Based on [MODULE_6_DATA_AUDIT.md](MODULE_6_DATA_AUDIT.md), [MODULE_6_DATA_ENGINEERING.md](MODULE_6_DATA_ENGINEERING.md), and [MODULE_6_EDA.md](MODULE_6_EDA.md):

- **Accident observations (`kolkata_accident_observations`)**: `0` rows (`UNAVAILABLE`).
- **Road network (`kolkata_roads`)**: `0` rows (`UNAVAILABLE`).
- **Traffic volume / lighting / intersections**: `0` rows (`UNAVAILABLE`).

Therefore, **neither CASE A (historical hotspot detection) nor CASE B (relative road-risk exposure index) can be executed on Kolkata today without fabricating inputs**. `run_m6_modelling()` deterministically selects **`CASE_C_INSUFFICIENT_DATA`**, preserves `NULL` for `hotspot_z_score` and `relative_road_risk_index` across all `141` KMC wards (`kolkata_accident_modelling_wards`) and `1,365` H3 Res 8 cells (`kolkata_accident_modelling_h3_res8`), and reports `supervised_ml_feasible = False`.

---

## 2. Implemented Modelling Infrastructure (Ready Upon Data Ingestion)

1. **CASE A (`detect_historical_hotspots`)** — *Historical Accident Hotspot Detection*:
   - Combines H3/ward aggregation, **Getis-Ord $G_i^*$** statistical significance ($z \ge 1.96$, $p < 0.05$) vs. raw observed count ranking (`raw_count_rank`), and **DBSCAN** spatial clustering in `EPSG:32645` meters.
   - Output type: `OBSERVED_ACCIDENT_HOTSPOT`.
2. **CASE B (`compute_relative_road_risk_index`)** — *Relative Road-Risk Exposure Index*:
   - Weighted min-max normalized index (`0.35 * road_density + 0.35 * arterial_share + 0.30 * intersection_density`).
   - Output type: `RELATIVE_ROAD_EXPOSURE_NOT_ACCIDENT_HOTSPOT` (explicitly never labeled as historical accident hotspots or crash probability).
3. **CASE C (`CASE_C_INSUFFICIENT_DATA`)** — *Current Kolkata Execution*:
   - Registers `kolkata_accident_modelling_wards` (`141` rows) and `kolkata_accident_modelling_h3_res8` (`1,365` rows) in DuckDB with `NULL` scores and explicit missing-data blockers.

---

## 3. Required Data to Unlock Modelling

- **To unlock CASE A**: Ingest genuine geocoded, timestamped crash records (or an explicitly labeled `BENCHMARK_CITY` such as NYC Motor Vehicle Collisions or UK STATS19).
- **To unlock CASE B (Kolkata)**: Ingest Geofabrik Eastern Zone OSM roads (`eastern-zone-latest.osm.pbf`) to populate `kolkata_roads`, road classifications, and topological intersections.

---

## 4. Reproducible Execution

```powershell
.\.venv\Scripts\python.exe scripts\run_m6_4_accident_modelling.py
```
