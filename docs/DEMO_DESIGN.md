# UrbanPulse AI — Interactive Demonstrations Design

This document defines the 10 core interactive demonstrations that make UrbanPulse AI technically compelling during live walkthroughs and interviews.

> **Strict Integrity Rule**: Every demonstration below must be powered by real ingested datasets, verified warehouse queries, or registered trained ML model outputs via backend API endpoints. **Zero hardcoded predictions or fabricated metrics** are permitted.

---

## 1. Animated Time-Based Geographical Heatmaps
- **Purpose**: Visualize evolving spatial intensity over time (e.g., Kolkata PM2.5 seasonal swings, NYC accident density shifts, or California highway congestion waves).
- **Primary Pages**: Command Centre, Air Quality Intelligence, Traffic Intelligence, Accident Hotspots.
- **Connected Data Source**: Pre-aggregated spatio-temporal Parquet/PostGIS slices indexed by timestamp and spatial unit (`station_id`, `grid_id`, `ward_id`, or sensor node).
- **Provenance Badges**: `HISTORICAL` / `REAL_OBSERVED` for observed frames; `MODEL_PREDICTED` for forecast frames.
- **Controls & Interaction**: Play/pause toggle, speed selector (`1×`, `2×`, `4×`), opacity slider, metric switcher. Color ramp remains **fixed globally across the entire playback window** so visual intensity comparisons stay mathematically honest.
- **Empty / Error Behavior**: Frames with missing sensors display an explicit gap indicator instead of interpolating silently to zero.

---

## 2. Historical Playback with Time Slider
- **Purpose**: Allow step-by-step scrubbing through real historical episodes (e.g., Kolkata post-monsoon pollution spike or peak monsoon rainfall event).
- **Primary Pages**: Command Centre, Air Quality Intelligence, Traffic Intelligence, Transport Demand.
- **Connected Data Source**: Time-indexed API endpoint returning windowed GeoJSON/compact JSON frames for the selected date range.
- **Controls & Interaction**:
  - Bottom-docked `64px` scrub bar with draggable handle, tick marks for notable events (e.g., seasonal highs/monsoon peak computed from actual data quantiles), and `Space` / Left / Right keyboard controls.
  - Scrubbing updates **both** the map layer and the vertical hairline cursor on all linked Plotly time-series charts.
- **Edge Case**: If playback is paused on a timestamp with missing observations, show `No reading at <timestamp>` on the affected station card.

---

## 3. Interactive Geographical Layer Switching
- **Purpose**: Let urban planners stack and compare complementary spatial layers (e.g., KMC wards + Copernicus elevation + OSM waterways + flood susceptibility).
- **Primary Pages**: Command Centre, Flood Intelligence, Accident Hotspots, Exploratory Analytics.
- **Connected Data Source**: Spatial catalog metadata API exposing available layers, CRS notes, resolution, date snapshot, and `data_type` per city.
- **Controls & Interaction**: Compact floating layer drawer with visibility checkboxes, opacity sliders, drag/toggle priority order, and legend auto-sync. Each layer row displays a mini provenance dot/badge and source credit (e.g., `OSM ODbL`, `ESA Copernicus GLO-30`).
- **Edge Case**: Incompatible layers (e.g., raster vs. benchmark-city vector) are automatically filtered by active `city_id`.

---

## 4. Model Prediction vs. Actual Value Comparison
- **Purpose**: Demonstrate forecast accuracy and failure modes transparently—not just headline averages.
- **Primary Pages**: Traffic Intelligence, Air Quality Intelligence, Transport Demand, Model Laboratory.
- **Connected Data Source**: Out-of-sample test/validation prediction table persisted by each module's training pipeline (`y_true`, `y_pred`, `y_baseline`, optional `q10`/`q90` uncertainty band, `timestamp`, `entity_id`).
- **Provenance Badges**: `HISTORICAL` (actuals) paired visually with `MODEL_PREDICTED` (forecasts).
- **Controls & Interaction**:
  - Station/sensor/corridor selector, horizon switcher (`+6h`, `+24h`, `+48h`, etc.), toggle baseline curve, toggle residual/error view.
  - Interactive zoom and synchronized hover showing `Actual`, `Predicted`, `Baseline`, `Absolute Error`, and `Forecast Horizon`.
- **Edge Case**: If an entity lacks enough out-of-sample observations, report the exact sample count (`n`) rather than plotting misleading curves.

---

## 5. Model Performance Benchmarking
- **Purpose**: Prove quantitatively that promoted ML models outperform simple baselines and compare candidate architectures objectively.
- **Primary Pages**: Model Laboratory, Model Monitoring.
- **Connected Data Source**: Experiment tracking registry / evaluation JSON manifests (`artifacts/models/<domain>/<run_id>/metrics.json` or MLflow tracking API).
- **Controls & Interaction**:
  - Sortable dark comparison table (`Model`, `Validation Split`, `MAE`, `RMSE`, `R² / PR-AUC / WAPE`, `vs. Baseline Δ`, `Status`).
  - Horizontal grouped bar chart comparing candidate models against the baseline across overall and **stratified slices** (e.g., Winter vs. Monsoon for AQI; Peak vs. Off-Peak for Traffic/Transit).
- **Highlight Rule**: Any model that fails to beat the baseline is visibly marked `DIAGNOSTIC ONLY — NOT PROMOTED`.

---

## 6. SHAP Feature Explanations
- **Purpose**: Provide transparent global and local model-faithful explanations for *why* a zone/timestamp received a given prediction.
- **Primary Pages**: Model Laboratory, Air Quality Intelligence, Flood Intelligence, Traffic Intelligence, Transport Demand.
- **Connected Data Source**: Precomputed or on-demand `TreeSHAP` / `LinearSHAP` payloads served from FastAPI for the active registered model version.
- **Controls & Interaction**:
  - **Global View**: Ranked horizontal bar chart of mean `|SHAP|` value + interactive beeswarm/dependence toggle.
  - **Local View**: Click any zone/station/timestamp to render a diverging waterfall chart (`Base Value` → top positive/negative feature pushes → `Final Prediction`) with additive verification badge (`Σ SHAP + base = pred`).
- **Sanity Flag**: Displays the exact feature value and unit alongside each bar to catch spurious relationships during inspection.

---

## 7. What-If Scenario Controls
- **Purpose**: Let planners test counterfactual changes through trained models without pretending scenarios are real forecasts.
- **Primary Pages**: Scenario Simulator (plus contextual launch buttons on domain pages).
- **Connected Data Source**: Live FastAPI inference endpoint calling the registered model pipeline with bounded perturbations.
- **Provenance Badge**: Prominent **`SIMULATED`** amber badge on every chart, map layer, and summary card.
- **Controls & Interaction**:
  - Domain-relevant sliders (e.g., wind speed, humidity, rainfall intensity, traffic demand multiplier, emission reduction %) anchored to the active baseline observation.
  - **Side-by-side or delta view** showing `Baseline Prediction`, `Simulated Prediction`, and `Net Delta (% / units)`.
  - **Extrapolation Guardrail**: Automatically triggers an amber warning banner whenever a slider moves outside the training set's 1st–99th percentile support.
  - Reset-to-observed button and named scenario comparison slots.

---

## 8. Data Cleaning Pipeline Visualization
- **Purpose**: Show engineering rigor—how messy raw urban feeds become validated Parquet/DuckDB analytical tables.
- **Primary Pages**: Data Pipeline Monitor.
- **Connected Data Source**: Pipeline run manifests & automated data-quality reports emitted by Module 1 scripts (`raw` → `interim` → `processed`).
- **Controls & Interaction**:
  - Clean horizontal DAG/stage flow diagram showing record counts, dropped duplicates, quarantined outliers, missingness delta (`before` vs. `after`), schema checks, and CRS verification.
  - Click any pipeline stage to inspect exact validation rule outcomes (`PASS` / `WARN` / `FAIL`) and column-level null-rate bars.
  - **No fake green dots**: Status reflects real last-run report metadata.

---

## 9. Dynamic Statistical Insights
- **Purpose**: Surface concise, reproducible analytical findings directly computed from the currently filtered dataset slice.
- **Primary Pages**: Exploratory Analytics, Command Centre, AI Intelligence Assistant.
- **Connected Data Source**: Backend summary endpoint computing descriptive statistics, quantiles, seasonal ratios, trend slopes, and missingness over DuckDB/Parquet queries.
- **Rules**: Every insight card must cite the **exact filter scope, sample size (`n`), time window, and calculation formula** (e.g., *"Median PM2.5 in Winter (Nov–Feb, n=…) is X.X× higher than Monsoon (Jun–Sep, n=…)"*). No LLM-invented adjectives or unverified numbers.

---

## 10. Downloadable Analytical Reports
- **Purpose**: Give analysts and interview reviewers tangible, reproducible exports from live views.
- **Primary Pages**: Top context bar (`Export`), Model Laboratory, Data Pipeline Monitor, Exploratory Analytics, Scenario Simulator.
- **Supported Formats**:
  - **CSV / Parquet** for filtered tabular slices and prediction comparisons.
  - **GeoJSON** for active map layers (stored in `EPSG:4326` with metadata properties).
  - **JSON Manifest / Markdown Summary Report** containing active filters, data provenance, model version, evaluation metrics, key statistics, and timestamp of generation.
- **Integrity Rule**: Every exported file embeds or accompanies a provenance header stating `city_id`, `data_type`, `source_dataset`, and `generated_at`.
