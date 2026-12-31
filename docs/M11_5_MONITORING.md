# M11.5 — Data Quality and Model Performance Monitoring

**Status:** COMPLETE  
**Scope:** Reusable data-quality monitoring, model-performance monitoring with strict missing-ground-truth semantics, `ModelRegistry` integration, historical SQLite + JSON persistence, and batch monitoring over verified UrbanPulse datasets.

---

## 1. Architecture & Core Separation

The monitoring framework lives under `src/urbanpulse/mlops/` with CLI entry point `scripts/mlops_monitor.py`:

| File | Responsibility |
| --- | --- |
| `src/urbanpulse/mlops/monitoring_schemas.py` | Typed Pydantic models (`DataQualityConfig`, `ModelPerformanceConfig`, `MonitoringAlert`, `DataQualityReport`, `ModelPerformanceReport`, `BatchMonitoringSummary`, `AlertCategory`, `AlertSeverity`). |
| `src/urbanpulse/mlops/monitoring.py` | Pure evaluators (`evaluate_data_quality`, `evaluate_model_performance`), historical `MonitoringStore` (SQLite index + immutable JSON snapshots), and `run_batch_monitoring()` over real UrbanPulse datasets with `ModelRegistry` cross-checks. |
| `scripts/mlops_monitor.py` | CLI supporting `run-batch` and `history` commands. |
| `tests/test_m11_5_monitoring.py` | Controlled failure-injection tests, missing-ground-truth separation tests, and real-dataset batch monitoring tests. |

### Non-Negotiable Epistemic Guarantees

1. **Strict Separation of Failure Categories (`AlertCategory`):**
   - `data_quality` — Schema drift (missing/extra columns), missingness rate breaches, duplicate key records, out-of-bounds physical values, unexpected temporal gaps, mean z-score distribution shifts, and dataset staleness.
   - `model_performance` — Regression error threshold breaches (`MAE`/`RMSE`), degradation against a reference benchmark (`rmse_degradation_vs_reference_pct`), or failure to beat a supplied baseline when ground truth is genuinely present.
   - `ground_truth_unavailable` — Informational status (`GROUND_TRUTH_UNAVAILABLE`) emitted when paired ground-truth observations are absent or below `min_ground_truth_samples`. **Missing ground truth is never treated as model degradation.**
2. **No Fabricated Live Telemetry:**
   - UrbanPulse operates on archived historical datasets; the monitoring runner evaluates real local Parquet archives and explicitly records `freshness_age_days` and `GROUND_TRUTH_UNAVAILABLE` rather than synthesizing live observations.
3. **DST-Aware Temporal Gap Semantics:**
   - `DataQualityConfig.known_gap_timestamps_utc` accepts documented upstream gaps (such as NYC MTA's `2026-11-01T05:00:00+00:00` `DST_FALLBACK_UPSTREAM_COLLAPSED` hour from M7.2.1) so verified upstream limitations do not trigger false temporal-gap alarms.
4. **Model Registry Integration:**
   - When a `ModelRegistry` instance is supplied to `evaluate_model_performance`, the report cross-checks `registry_status` (e.g., `experimental`, `validated`, `production`) and `registry_artifact_ok` (SHA-256 artifact integrity verification).

---

## 2. Model-Specific Monitoring Configurations

Each monitored dataset and model carries an explicit, typed configuration:

- **Kolkata Air Quality (`kolkata_air_quality_cams`):**
  - Expected core columns: `timestamp_utc`, `station_id`, `pm25`, `pm10`, `no2`, `so2`, `co`, `o3`.
  - Physical bounds: `pm25 ∈ [0, 1000]`, `pm10 ∈ [0, 2000]`, `o3 ∈ [0, 500]` µg/m³.
  - Expected cadence: `60 min`; `max_temporal_gap_hours = 2.0`; `max_missing_rate = 0.05`; `max_duplicate_rate = 0.0`.
- **NYC MTA Transit Test Split (`nyc_mta_features_test`):**
  - Expected core columns: `station_complex_id`, `timestamp_utc`, `ridership`, `temperature_2m`.
  - Physical bounds: `ridership ∈ [0, 100000]`, `temperature_2m ∈ [-40, 50]` °C.
  - Known documented gap: `2026-11-01T05:00:00+00:00` (`DST_FALLBACK_UPSTREAM_COLLAPSED`).
- **M4.9 Ground-Truth Performance (`kolkata_air_quality_cams:pm25:1h:ridge`):**
  - Evaluated against real paired OpenAQ v3 (`REAL_OBSERVED`) vs CAMS (`MODEL_PREDICTED`) records in `data/curated/air_quality/kolkata_m4_9_matched_timeseries.parquet` (`2025-03` multi-station cohort).
  - Thresholds: `max_rmse = 80.0 µg/m³`, `reference_rmse = 55.0 µg/m³`, `max_rmse_degradation_vs_reference_pct = 25.0%`, `min_ground_truth_samples = 50`.
- **M7 NYC MTA Live Performance (`nyc_mta:1h:hist_gradient_boosting`):**
  - No live post-archive ridership feed is connected; honestly emits `status = "GROUND_TRUTH_UNAVAILABLE"` (`n_samples = 0`) while still verifying `registry_artifact_ok = true`.

---

## 3. Verified Live Batch Monitoring Results

Executed via:

```powershell
.\.venv\Scripts\python.exe scripts\mlops_monitor.py run-batch
```

### Data Quality Reports (Batch `batch_de291d4c9b`)

| Dataset | Rows | Status | Duplicates | Invalid Values | Temporal Gaps | Latest Timestamp (UTC) | Freshness Age (days) | Notes |
| --- | ---: | --- | ---: | ---: | ---: | --- | ---: | --- |
| `kolkata_air_quality_cams` | `744` | `PASS` | `0` (`0.0%`) | `0` | `0` | `2025-01-31T17:30:00Z` | `698.58` | `1` info alert (`SCHEMA_EXTRA_COLUMNS` for 19 aligned weather/provenance columns); zero missing/invalid values. |
| `nyc_mta_features_test` | `502,262` | `PASS` | `0` (`0.0%`) | `0` | `0` | `2026-12-01T04:00:00Z` | `30.15` | `0` alerts; documented `2026-11-01T05:00:00Z` DST gap respected. |

### Model Performance Reports (Batch `batch_de291d4c9b`)

| Model Key | Version | Ground Truth | Samples | MAE | RMSE | R² | Bias | Status | Registry Status | Artifact OK |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| `kolkata_air_quality_cams:pm25:1h:ridge` | `m4_5_aq_v1` | `True` (OpenAQ v3 Mar 2025) | `8,490` | `18.7317` | `25.6289` | `-0.6318` | `+6.1526` | `PASS` | `experimental` | `True` |
| `nyc_mta:1h:hist_gradient_boosting` | `m7_4_v1` | `False` | `0` | `—` | `—` | `—` | `—` | `GROUND_TRUTH_UNAVAILABLE` | `experimental` | `True` |

- **Batch Summary Counts:** `data_quality_failed_count = 0`, `model_degraded_count = 0`, `ground_truth_unavailable_count = 1`, `total_alerts = 2` (both `info`).
- **Persistence:** Snapshots and index rows are saved locally under `artifacts/monitoring/` (excluded from Git via repository hygiene gates).

---

## 4. Local Commands & Verification

```powershell
# Run batch monitoring over local verified datasets
.\.venv\Scripts\python.exe scripts\mlops_monitor.py run-batch

# Inspect historical monitoring runs
.\.venv\Scripts\python.exe scripts\mlops_monitor.py history --limit 20

# Run M11.5 unit & real-data tests
.\.venv\Scripts\pytest.exe tests/test_m11_5_monitoring.py -v
```

**Test Results:** `3/3` passed in `tests/test_m11_5_monitoring.py`:
- `test_data_quality_healthy_vs_known_failures` — Verifies healthy dataset passes and injected failures trigger `HIGH_MISSINGNESS`, `DUPLICATE_RECORDS`, `INVALID_VALUES`, `TEMPORAL_GAP_EXCEEDED`, `UNEXPECTED_DISTRIBUTION_MEAN`, `STALE_DATASET`, and `SCHEMA_EXTRA_COLUMNS` exclusively under `AlertCategory.DATA_QUALITY`.
- `test_model_performance_separates_missing_ground_truth_and_degradation` — Verifies missing ground truth yields `GROUND_TRUTH_UNAVAILABLE`, healthy predictions pass, and degraded predictions trigger `MAX_RMSE_EXCEEDED`, `RMSE_DEGRADATION`, and `UNDERPERFORMS_BASELINE` exclusively under `AlertCategory.MODEL_PERFORMANCE`.
- `test_historical_persistence_and_real_batch_monitoring` — Verifies real dataset batch monitoring, DST-aware zero false-gap behavior, and SQLite/JSON history retrieval.

---

## 5. Known Limitations

- Monitoring runs in batch mode over local archived datasets; continuous streaming telemetry requires an external ingestion scheduler and live ground-truth feeds.
- For Kolkata Air Quality, `kolkata_m4_9_matched_timeseries.parquet` evaluates CAMS model-predicted PM2.5 against OpenAQ v3 station observations (representing ~45 km gridded-vs-point spatial mismatch documented in M4.9).
- Freshness checks are intentionally relaxed (`max_staleness_days=None`) for historical benchmark archives so archival studies do not emit spurious staleness failures.
