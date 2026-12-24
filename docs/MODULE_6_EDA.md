# Module 6.3 — Exploratory Accident and Road-Network Analysis

**Module:** `src/urbanpulse/accidents/exploratory.py`  
**CLI Entry Point:** `scripts/run_m6_3_accident_eda.py`  
**JSON Report:** `artifacts/reports/accidents/m6_3_eda_report.json`

---

## 1. Epistemic Summary & Missing-Data Boundaries

Because `kolkata_accident_observations` contains **`0` rows** (`UNAVAILABLE`) and `kolkata_roads` contains **`0` rows** (`UNAVAILABLE`), **no fake accident distributions, severity breakdowns, KDE heatmaps, or accident frequency charts are generated**. All accident-dependent analytical outputs honestly report `status = "UNAVAILABLE"` with `sample_size = 0`.

---

## 2. Analytical Investigations & Results

| Analysis Item | Status | Sample Size & Resolution | Limitations |
| --- | --- | --- | --- |
| **1–5. Temporal, Severity, Geographic, Ward & H3 Accident Distributions** | `UNAVAILABLE` | `n = 0` | Zero geocoded/timestamped Kolkata accident records exist locally. |
| **6–7. Road Classification & Intersection Patterns** | `UNAVAILABLE` | `n = 0` (`141` wards, `195` Res7, `1,365` Res8 all `NULL`) | `kolkata_roads` has `0` rows (Overpass API timeout in M1.3). |
| **Spatial Statistics (KDE, Accident Moran's I, Getis-Ord $G_i^*$)** | `UNAVAILABLE` (implemented & unit-tested; uncomputable on `0` Kolkata points) | `n = 0` for Kolkata (`n = 5` / `n = 9` verified in unit tests) | Engine is ready in `exploratory.py`; Kolkata execution awaits genuine crash/road data. |
| **Spatial Aggregation Frame Readiness (`kolkata_accident_ward_summary`)** | `AVAILABLE` | `141` KMC wards (`186.573 km²`), `195` H3 Res7, `1,365` H3 Res8 | Ward-area Moran's I (`0.2887`, `z = 6.3982`, `p = 0.005`, `CLUSTERED`) reflects municipal boundary size clustering (larger outer wards vs. smaller central wards), **not** accident clustering. |
| **8–9. 2024 Weather Hazard Context (`kolkata_weather_hourly`)** | `AVAILABLE_CONTEXT_ONLY` | `n = 8,784` hourly rows (single ~`25 km` ERA5 grid point) | `1,836` wet hours (`> 0 mm/h`), `32` heavy-rain hours (`≥ 10 mm/h`). Cannot be correlated with accidents without crash timestamps. |
| **10. Traffic Congestion Relationship** | `UNAVAILABLE` | `n = 0` | No Kolkata traffic data exists; M3 `metr_la` (Los Angeles, 2012) is excluded. |

---

## 3. Honest Visualizations Generated

1. `artifacts/reports/accidents/figures/kolkata_m6_data_coverage_map.svg` — Spatial coverage map of the 141 KMC wards explicitly depicting `100% UNAVAILABLE` (`NULL`) status for accident observations and OSM roads.
2. `artifacts/reports/accidents/figures/kolkata_2024_weather_hazard_context.svg` — Monthly 2024 ERA5 wet hours (`n = 8,784` h), explicitly labeled *"Environmental Context Only — No Accident Labels"*.

---

## 4. Reproducible Execution

```powershell
.\.venv\Scripts\python.exe scripts\run_m6_3_accident_eda.py
```
