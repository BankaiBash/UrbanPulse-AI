# UrbanPulse AI — M2.6 Implementation Report
## Anomaly Detection and Data Quality Intelligence

**Stage:** Module 2 — M2.6  
**Scope:** Multi-method statistical anomaly detection (`src/urbanpulse/eda/anomalies.py`), cross-warehouse data quality intelligence (`src/urbanpulse/eda/quality_intel.py`), typed Pydantic v2 models (`src/urbanpulse/eda/models.py`), deterministic unit tests, and real DuckDB warehouse integration tests.  
**Boundary:** Backend analytical library only — no FastAPI endpoints, no frontend changes, no Module 1 modifications, and zero new dependencies.

---

## 1. Architecture & Files Created / Modified

| File | Action | Responsibility |
|---|---|---|
| `src/urbanpulse/eda/anomalies.py` | Created | Tukey IQR, Standard Z-score, and Robust Modified Z-score (MAD) anomaly detection with configurable thresholds, ≥2-method consensus flagging, `"Statistical Anomaly (Inspect)"` labeling, temporal anomaly grouping, and explainable non-causal diagnostics |
| `src/urbanpulse/eda/quality_intel.py` | Created | Column-level completeness, duplicate row/timestamp detection, constant & near-constant column detection, defensible physical range checks, freshness age computation, and unified cross-warehouse quality intelligence integrating M2.2–M2.5 and `dataset_registry` / `data_quality_results` |
| `src/urbanpulse/eda/models.py` | Modified | Added 7 typed Pydantic v2 models (`AnomalyMethodSummary`, `AnomalyRecord`, `AnomalyTemporalBucket`, `AnomalyDetectionResult`, `VariableQualityProfile`, `DatasetQualityIntelligence`, `WarehouseQualityIntelligenceReport`) |
| `src/urbanpulse/eda/__init__.py` | Modified | Exported all M2.6 constants, models, and functions in `__all__` |
| `tests/unit/test_m2_6_anomaly_quality.py` | Created | Deterministic synthetic-data unit tests covering all 3 anomaly methods, consensus logic, zero-IQR/zero-MAD/constant/small-sample/skewed handling, duplicates, cadence gaps, range violations, and unavailable dataset NULL preservation |
| `tests/integration/test_m2_6_warehouse_quality.py` | Created | Real Kolkata DuckDB integration tests independently cross-checking IQR/Z-score counts and verifying all 11 datasets in `build_warehouse_quality_intelligence()` |

---

## 2. Anomaly Detection Methods, Thresholds & Consensus Logic

Every flagged observation carries the label **`"Statistical Anomaly (Inspect)"`** (never `"Error"` or `"Corrupted"`), and raw values are never deleted or modified.

| Method | Default Threshold | Minimum Valid $n$ | Degeneracy / Suppression Guard |
|---|---|---:|---|
| **Tukey IQR (`tukey_iqr`)** | $k = 1.5 \times \text{IQR}$ (`< Q1 − 1.5·IQR` or `> Q3 + 1.5·IQR`) | 4 | Suppressed when series is constant or $\text{IQR} \le 10^{-12}$ (prevents zero-inflated distributions like dry-season precipitation from collapsing fences to `[0, 0]`) |
| **Standard Z-Score (`z_score`)** | $|z| = \left|\frac{x - \bar{x}}{s}\right| > 3.0$ (`ddof=1`) | 5 | Suppressed when sample std $\le 10^{-12}$; emits `SKEWED_ZSCORE_CAVEAT` when $|\text{skewness}| > 1.0$ |
| **Modified Z-Score (`modified_z_mad`)** | $|M| = \left|\frac{0.67449 \cdot (x - \text{median})}{\text{MAD}}\right| > 3.5$ | 5 | Suppressed when $\text{MAD} \le 10^{-12}$ ($\ge 50\%$ values equal the median) |

- **Consensus Logic:** An observation is flagged `is_consensus = True` iff at least `min_consensus_methods = 2` applicable methods flag it. When fewer than 2 methods are applicable (e.g., heavily zero-inflated `precipitation` or constant/all-NULL columns), `consensus_possible = False` and diagnostic `CONSENSUS_NOT_APPLICABLE` is emitted transparently.
- **Temporal Grouping:** When timestamps exist, flagged observations are bucketed in `Asia/Kolkata` local time by `YYYY-MM` (spans `> 62` days) or `YYYY-MM-DD` (shorter spans).

---

## 3. Data Quality Intelligence Definitions & Reuse

- **Cross-Module Reuse:**
  - M2.2 `compute_missingness()` & `compute_descriptive_stats()` for completeness and distribution shape.
  - M2.4 `audit_temporal_quality_from_frame()` for timestamp monotonicity, duplicate timestamps, invalid timestamps, and missing hourly intervals.
  - M2.5 `audit_spatial_dataset()` / `validate_geodataframe()` for CRS, geometry validity, duplicates, and H3–ward intersection consistency.
  - M1.4 `dataset_registry` and `data_quality_results` for provenance, freshness timestamps, and authoritative registry scores.
- **Degeneracy & Physical Range Checks:**
  - **Constant column:** 1 unique non-null value.
  - **Near-constant column:** `> 1` unique non-null value with dominant value share $\ge 95.0\%$ of valid values.
  - **100%-NULL unavailable column:** All entries missing (`valid_count == 0`); never confused with `0.0`.
  - **Physical ranges (`PHYSICAL_RANGE_RULES`):** Checked strictly on finite non-null values (e.g., RH `[0, 100]%`, precipitation `>= 0 mm`, wind direction `[0, 360]°`, slope `[0, 90]°`, area `> 0 km²`).
- **Strict Honesty Policy:** `UNAVAILABLE` and `PENDING_CREDENTIALS` datasets always retain `registry_quality_score = None` and `overall_completeness_pct = None`; `PARTIALLY_AVAILABLE` H3 datasets retain `registry_quality_score = None`.

---

## 4. Actual Kolkata Warehouse Findings

### 4.1 Statistical Anomaly Detection Highlights (Real Physical Events Preserved!)

| Scope | Provenance | Variable | Valid $n$ | IQR / Z / MAD Flagged | Consensus ($\ge 2$) | Top Flagged Observation (`"Statistical Anomaly (Inspect)"`) |
|---|---|---|---:|---|---:|---|
| `pilot_jan_2025` | `HISTORICAL` | `temperature_2m` | 720 | 0 / 0 / 0 | 0 (0.00%) | None |
| `pilot_jan_2025` | `HISTORICAL` | `wind_speed_10m` | 720 | 32 / 3 / 3 | 3 (0.42%) | `17.2 km/h` at `2025-01-30T09:00+05:30` (3 methods) |
| `pilot_jan_2025` | `HISTORICAL` | `precipitation` | 720 | suppr / 4 / suppr | N/A | Zero-inflated (`IQR=0`, `MAD=0`); `consensus_possible=False` |
| `full_year_2024` | `HISTORICAL` | `temperature_2m` | 8,784 | 223 / 5 / 20 | 21 (0.24%) | **`43.9 °C` at `2024-04-30T13:00+05:30`** (April 2024 heatwave peak, 3 methods) |
| `full_year_2024` | `HISTORICAL` | `surface_pressure` | 8,784 | 12 / 18 / 1 | 12 (0.14%) | **`978.1 hPa` at `2024-05-27T06:00+05:30`** (Cyclone Remal pressure drop, 3 methods) |
| `full_year_2024` | `HISTORICAL` | `wind_speed_10m` | 8,784 | 255 / 89 / 163 | 163 (1.86%) | **`44.0 km/h` at `2024-05-27T12:00+05:30`** (Cyclone Remal winds, 3 methods) |
| `full_year_2024` | `HISTORICAL` | `precipitation` | 8,784 | suppr / 175 / suppr | N/A | `25.4 mm/h` at `2024-05-06T16:00+05:30` (`consensus_possible=False` due to zero-inflation) |
| `cams_jan_2025` | `MODEL_PREDICTED` | `pm2_5` | 744 | 16 / 13 / 3 | 13 (1.75%) | **`363.2 µg/m³` at `2025-01-25T04:00+05:30`** (nocturnal inversion spike, 3 methods) |
| `cams_jan_2025` | `MODEL_PREDICTED` | `nitrogen_dioxide` | 744 | 2 / 2 / 0 | 2 (0.27%) | `101.5 µg/m³` at `2025-01-22T23:00+05:30` (IQR + Z-score) |
| `wards` | `REAL_OBSERVED` | `area_km2` | 141 | 6 / 4 / 5 | 5 (3.55%) | **Ward 108** (`11.943 km²`, East Kolkata Wetlands) |
| `wards` | `REAL_OBSERVED` | `elevation_mean_m` | 141 | 3 / 2 / 1 | 2 (1.42%) | **Ward 42** (`17.339 m` DSM, Burrabazar core) |
| `wards` | `REAL_OBSERVED` | `slope_mean_deg` | 141 | 3 / 1 / 2 | 2 (1.42%) | **Ward 45** (`6.217°` DSM surface gradient) |
| `h3_res8` | `REAL_OBSERVED` | `elevation_mean_m` | 1,365 | 2 / 2 / 1 | 2 (0.15%) | Cell `883cf2c641fffff` (`15.558 m` DSM) |
| `h3_res8` | `REAL_OBSERVED` | `road_length_km` | 0 | suppr / suppr / suppr | 0 | All `1,365` cells `NULL` (OSM unavailable; cleanly suppressed) |

### 4.2 Unified Cross-Warehouse Data Quality Intelligence (`11` Datasets Audited)

- **Availability Breakdown:** `5` `AVAILABLE` (`weather_observations`, `kolkata_weather_hourly`, `kolkata_air_quality_cams`, `kolkata_wards`, `kolkata_elevation`), `2` `PARTIALLY_AVAILABLE` (`kolkata_h3_res7`, `kolkata_h3_res8`), `2` `PENDING_CREDENTIALS` (`air_quality_observations`, `air_quality_stations`), `2` `UNAVAILABLE` (`kolkata_roads`, `kolkata_waterways`).
- **Physical Range Violations:** `0` across every available dataset in the warehouse.
- **Duplicate Rows:** `0` across every available dataset.
- **Near-Constant Signals:** `precipitation` and `rain` flagged near-constant in dry January 2025 (`pilot_jan_2025`); `was_geometry_repaired` flagged near-constant (`1/141` repaired) in `kolkata_wards`.
- **Unavailable / Partial Score Honesty:** `air_quality_observations`, `air_quality_stations`, `kolkata_roads`, `kolkata_waterways`, `kolkata_h3_res7`, and `kolkata_h3_res8` all retain `registry_quality_score = NULL`.

---

## 5. Limitations & Caveats

1. **Statistical Flag ≠ Error or Causation:** Consensus anomalies in Kolkata weather directly correspond to genuine extreme events (Cyclone Remal on May 27, 2024; April 30, 2024 heatwave) and real municipal/DSM extremes (Ward 108 wetland area, Ward 42 dense urban DSM).
2. **Zero-Inflated Variables:** Univariate IQR and MAD fences are mathematically degenerate when $\ge 50\%$–$75\%$ of hours are zero (e.g., hourly rainfall); conditional wet-hour analysis is required for precipitation extremes.
3. **Univariate Scope:** M2.6 detects marginal per-variable anomalies; joint multivariate anomalies (e.g., unexpected temperature-humidity combinations) are outside univariate fence methods.
4. **Upstream Data Gaps:** Ground-truth OpenAQ v3 stations remain `PENDING_CREDENTIALS`, and OSM road/waterway networks remain `UNAVAILABLE`.
