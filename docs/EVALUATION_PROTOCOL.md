# UrbanPulse AI — Testing & Evaluation Protocol

Every dataset, pipeline, machine learning model, and API endpoint in UrbanPulse AI must pass objective quality standards before being surfaced in the command centre.

---

## 1. Epistemic Provenance Standard

Every dataset, model output, and API response must explicitly declare its `data_type`:

| Badge | Definition | Example |
| --- | --- | --- |
| `REAL_OBSERVED` | Direct measurements or official records from a verified external source | Sensor AQI reading, official road geometry, DEM raster |
| `HISTORICAL` | Archived real-world observations used for EDA, training, or backtesting | Past seasonal rainfall or historical incident logs |
| `MODEL_PREDICTED` | Out-of-sample forecasts or spatial estimates from a trained, registered model | Next-24h traffic forecast, flood susceptibility score |
| `SIMULATED` | Outputs produced by user-driven counterfactual perturbations or stress tests | Scenario under +25% rainfall assumption |

Mixing these types unlabeled in a chart, table, or metric is treated as a defect.

---

## 2. Data Quality Standards (Module 1+)

Every dataset entering `data/processed/` or `data/geospatial/` must be validated on:

1. **Schema Conformance**: Required columns present with exact expected dtypes and units.
2. **Temporal Integrity**: Parseable timestamps, explicit timezone handling, monotonic/expected cadence checks, duplicate timestamp detection.
3. **Spatial Integrity**: Valid CRS recorded (`EPSG:4326` for storage), geometry validity check (`is_valid`), bounding-box check against the active city config (`configs/cities/<city_id>.yaml`).
4. **Completeness & Missingness**: Null fractions computed per column and logged; silent zero-filling is forbidden.
5. **Physical/Domain Plausibility**: Range checks based on physical limits (e.g., negative pollutant concentrations or impossible coordinates rejected/flagged).
6. **Reproducibility**: Raw source manifest records origin, retrieval date, license notes, and file hash where applicable.

---

## 3. Validation Split Strategy (Zero Leakage)

Standard random K-fold splits are **forbidden** for temporal and spatial prediction tasks.

| Problem Type | Required Validation Strategy | What It Prevents |
| --- | --- | --- |
| **Time-Series Forecasting** (M3, M4, M7) | Rolling-origin / expanding-window chronological splits with gap buffer ≥ forecast horizon where needed | Future-to-past leakage & inflated lag accuracy |
| **Spatial Risk Mapping** (M5, M6) | Spatial block / ward-grouped cross-validation | Memorizing adjacent pixels/points due to spatial autocorrelation |
| **Spatio-Temporal Modeling** | Combined temporal holdout + spatial group check where data volume permits | Optimistic estimates on unseen times *and* unseen areas |

**Feature Hygiene Rules**:
- All scalers, encoders, imputers, and target statistics must be fit **only on the training fold**.
- Lag and rolling features must strictly use information available at forecast origin time `t`.

---

## 4. Mandatory Baselines & Domain Metrics

No ML model is accepted solely because it trains successfully. Every model must be compared against at least one transparent baseline on identical evaluation splits.

| Module | Required Baselines | Primary Metrics | Diagnostic Breakdowns |
| --- | --- | --- | --- |
| **M3: Traffic** | Persistence (`t-1`) and/or same-hour-last-week seasonal naive | MAE, RMSE, MAPE (when denominators > 0), or Macro-F1 / Balanced Accuracy for congestion classes | Peak vs. off-peak, weekday vs. weekend, corridor tier |
| **M4: Air Quality** | Persistence & 24h seasonal naive | MAE, RMSE, R², Macro-F1 for NAQI category exceedance | Season (winter vs. monsoon), station-level error |
| **M5: Flood Susceptibility** | Elevation-only or logistic regression baseline | ROC-AUC, PR-AUC, Brier Score, Log Loss | Calibration curve, spatial block variance, top-decile recall |
| **M6: Accident Hotspots** | Historical density baseline (past-window KDE) | Hit Rate@k%, Prediction Accuracy Index (PAI), PR-AUC (for risk scoring) | Time-of-day band, spatial stability across periods |
| **M7: Transit Demand** | Same-hour-last-week seasonal naive | MAE, RMSE, WAPE (weighted APE) | Peak vs. off-peak, route/station tier, holiday vs. regular day |

Metrics must be reported from actual out-of-sample evaluation runs—never manually edited or approximated.

---

## 5. Explainability & Simulation Checks (M8–M9)

- **SHAP Consistency (M8)**: Verify additive reconstruction (base value + sum of SHAP values ≈ model prediction within numerical tolerance).
- **Spurious Feature Audit (M8)**: Flag unexpected dominant features (e.g., raw IDs, timestamps, or leakage proxies).
- **Scenario Plausibility (M9)**: Perturbations outside the training feature support (e.g., beyond 1st–99th percentile or configured physical bounds) must trigger an explicit extrapolation warning in the API response and UI.

---

## 6. Software & Testing Standards

Testing is executed with `pytest` across three layers:

1. **Unit Tests (`tests/unit/`)**: Pure functions (feature transforms, metric helpers, CRS utilities, config parsing, scenario guardrails).
2. **Data Quality Tests (`tests/data_quality/`)**: Schema, CRS, missingness, duplicate, and range checks on materialized datasets.
3. **Integration Tests (`tests/integration/`)**: End-to-end smoke checks covering pipeline step handoffs, model artifact loading, and FastAPI response contracts (including provenance fields).

### Minimum Pull/Merge Readiness Gate (Per Module)
- All relevant `pytest` suites pass locally on Python 3.12 (Windows 11).
- No hardcoded secrets, absolute user-specific paths, or invented sample outputs masquerading as real data.
- Module documentation updated with actual data sources, validation splits, and verified evaluation metrics.
