# UrbanPulse AI — M2.8 Implementation Report
## Exploratory Data Intelligence Frontend Dashboard

**Stage:** Module 2 — M2.8  
**Scope:** Lazy-loaded `Exploratory Intelligence` page with 5 interactive analytical sections wired directly to the live M2.7 `/api/v1/eda/*` endpoints, preserving the existing 6 M1.6 dashboard pages, dark-navy rail / light-neutral canvas design system, and code-splitting architecture.  
**Dependencies Added:** None (reuses existing React 18, TypeScript 5, Tailwind CSS 3, Recharts 3, Leaflet 1.9, Lucide React, and Vitest 2).

---

## 1. Files Created and Modified

| File | Action | Responsibility |
|---|---|---|
| `frontend/src/types/eda.ts` | Created | Strict TypeScript interfaces matching all M2.7 FastAPI Pydantic schemas (zero `any` usage) |
| `frontend/src/hooks/useAsyncResource.ts` | Created | Reusable race-condition-safe async hook with `AbortController` request cancellation |
| `frontend/src/utils/edaTransforms.ts` | Created | Pure chart transformations (histogram bins, KDE curve, PCA scree, ACF series, correlation/terrain color scales, honest `NULL` formatting) |
| `frontend/src/api/client.ts` | Modified | Extended `urbanPulseApi` with all 9 typed `/api/v1/eda/*` methods accepting `AbortSignal` |
| `frontend/src/components/StatusBadge.tsx` | Modified | Added provenance (`HISTORICAL`, `REAL_OBSERVED`, `MODEL_PREDICTED`), clustering (`CLUSTERED`, `DISPERSED`), and VIF severity badge styles |
| `frontend/src/components/eda/EdaShared.tsx` | Created | Shared `ProvenanceBar`, `DiagnosticsList`, `LoadingPanel`, `ErrorPanel`, `EmptyPanel`, and allowlisted scope/variable options |
| `frontend/src/components/eda/DistributionsTab.tsx` | Created | Tab 1 — Scope/variable/date controls, descriptive stats & percentiles, circular wind summary, Recharts histogram & conditional KDE, IQR bounds |
| `frontend/src/components/eda/RelationshipsTab.tsx` | Created | Tab 2 — Bivariate scatter plot, Pearson + Fisher-z 95% CI, Spearman ρ, correlation matrix heatmap (`pearson`/`spearman`), VIF table, standardized PCA scree chart |
| `frontend/src/components/eda/TemporalTab.tsx` | Created | Tab 3 — 24h diurnal profile, daily/monthly trajectory, conditional 2024 IMD seasonal comparison (honestly suppressed on Jan 2025 pilots), gap-aware 48-lag ACF chart, weekday vs. weekend stats & effect sizes |
| `frontend/src/components/eda/SpatialEdaTab.tsx` | Created | Tab 4 — Interactive Leaflet choropleth over real KMC ward & H3 Res 7/8 geometries, Global Moran's I card (honestly suppressed on NULL OSM `road_length_km`), H3 Res 7 vs 8 MAUP comparison, paginated ward terrain table, spatial relationships |
| `frontend/src/components/eda/AnomaliesQualityTab.tsx` | Created | Tab 5 — Configurable IQR/Z-score/MAD anomaly detector with consensus filter and `"Statistical Anomaly (Inspect)"` table, temporal anomaly chart, 11-dataset cross-warehouse quality table preserving `NULL` scores, and exploratory hypothesis test cards |
| `frontend/src/pages/ExploratoryIntelligence.tsx` | Created | Accessible tabbed container (`role="tablist"`) lazy-loading all 5 EDI tabs |
| `frontend/src/App.tsx` | Modified | Added lazy-loaded `Exploratory Intelligence` nav entry without altering any of the 6 existing M1.6 pages |
| `frontend/src/test/eda.test.tsx` | Created | 7 Vitest test suites verifying transforms, API client, tabs, loading/error/empty states, provenance labels, seasonal suppression, spatial NULL suppression, and anomaly filtering |

---

## 2. Analytical Integrity & UX Highlights

- **Zero Fabricated Data:** Every chart, table, KPI, and choropleth polygon renders directly from `/api/v1/eda/*` and `/api/v1/geospatial/*`.
- **Honest Suppression & NULL Semantics:**
  - Single-month scopes (`pilot_jan_2025`, `cams_jan_2025`) render an explicit `Seasonal Analysis Suppressed` banner instead of misleading seasonal charts.
  - Unavailable OSM `road_length_km` / `waterway_length_km` render `NULL` and cleanly suppress Moran's I and anomaly counts.
  - `air_quality_observations`, `kolkata_roads`, `kolkata_waterways`, and `kolkata_h3_res{7,8}` render literal `NULL` for unavailable/partial quality scores.
  - All statistical anomalies use the non-error label `"Statistical Anomaly (Inspect)"` with non-causal diagnostic explanations.
- **Route & Chunk Splitting:** `ExploratoryIntelligence` and each of its 5 subtabs are lazy-loaded via `React.lazy`, preserving the lean initial bundle while isolating Leaflet and Recharts into their dedicated vendor chunks.

---

## 3. Limitations

1. **Upstream Data Availability:** Ground-truth OpenAQ v3 stations remain `PENDING_CREDENTIALS` and OSM road/waterway geometries remain `UNAVAILABLE`; CAMS air quality is explicitly badged `MODEL_PREDICTED`.
2. **Spatial Resolution:** ERA5 (~25 km) and CAMS (~45 km) represent regional Central Kolkata grid cells rather than ward-level weather; Copernicus GLO-30 is explicitly disclosed as a Digital Surface Model (DSM).
3. **Interactive Filter Scope:** Custom multivariate variable-subset picking and CSV/report export for EDI tabs are deferred to M2.9 / later enhancements if desired.
