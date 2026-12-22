# UrbanPulse AI — Design System Specification

## 1. Design Philosophy

UrbanPulse AI is designed as a **precision urban intelligence command centre** inspired by modern municipal operations rooms, geospatial CAD tools, and quantitative trading terminals—not a generic marketing SaaS dashboard.

### Non-Negotiable Aesthetic Rules
- **Map-First Visual Hierarchy**: On geospatial views, the interactive map occupies the primary focal area (60–75% of the main viewport); analytical panels remain compact, docked, and secondary.
- **Flat, Disciplined Surfaces**: Separate hierarchy through tonal shifts and crisp `1px` borders rather than heavy drop shadows, glassmorphism, or excessive gradients.
- **Meaningful Color Only**: Deep navy and charcoal form a quiet canvas. Electric blue and cyan indicate active data, selection, and forecast signals. Warm amber and red are **strictly reserved** for elevated risk, threshold exceedances, data-quality warnings, and errors.
- **No Decorative Noise**:
  - No neon glows or pulsing decorative halos.
  - No generic AI robot/brain illustrations or sparkles.
  - No oversized hero banners or wasted vertical padding.
  - No fake placeholder KPIs or invented sparklines.

---

## 2. Color Palette & Design Tokens

All surfaces are built for sustained viewing in low-glare analyst environments and verified for high legibility (**target WCAG AA ≥ 4.5:1** for body text and ≥ 3:1 for large text/UI borders).

### 2.1 Core Surface & Neutral Tokens

| Token | Hex | Usage |
| --- | --- | --- |
| `--bg-canvas` | `#090E17` | App shell outer background (deep obsidian navy) |
| `--bg-surface` | `#0F1724` | Primary cards, sidebars, docked inspector panels |
| `--bg-elevated` | `#162032` | Popovers, dropdowns, active row hover, modal bodies |
| `--bg-inset` | `#0B111C` | Map container frame, code/SQL blocks, input wells |
| `--border-subtle` | `#1E2B3E` | Hairline `1px` dividers, card outlines, table rows |
| `--border-strong` | `#2E415B` | Focused inputs, active panel edges, splitter handles |
| `--text-primary` | `#E6EDF5` | Primary headings, KPI values, active nav labels |
| `--text-secondary` | `#94A3B8` | Labels, metadata, axis ticks, helper text |
| `--text-muted` | `#64748B` | Disabled text, subtle timestamps, inactive icons |

### 2.2 Accent & Action Tokens

| Token | Hex | Usage |
| --- | --- | --- |
| `--accent-primary` | `#3B82F6` | Active primary controls, selected nav indicator, primary action buttons |
| `--accent-primary-hover` | `#60A5FA` | Hover state for interactive primary controls |
| `--accent-cyan` | `#22D3EE` | Active geospatial selection, forecast series stroke, playback head |
| `--accent-cyan-subtle` | `rgba(34, 211, 238, 0.12)` | Soft highlight for selected table row or active layer chip |

### 2.3 Semantic & Risk Indicator Tokens

Reserved strictly for domain meaning—never decorative:

| Token | Hex | Meaning / Usage |
| --- | --- | --- |
| `--status-safe` | `#10B981` | Pipeline healthy, validation passed, low risk / good AQI |
| `--status-moderate` | `#EAB308` | Moderate level, minor missingness warning |
| `--status-amber` | `#F59E0B` | Elevated risk, peak congestion, stale data, extrapolation warning |
| `--status-critical` | `#EF4444` | Critical risk, severe exceedance, pipeline failure, API error |
| `--status-info` | `#38BDF8` | Informational notices, contextual annotations |

### 2.4 Epistemic Provenance Badge Tokens

Every dataset, chart header, and map layer displays a compact monospace badge:

| Badge | Text Hex | Background | Border |
| --- | --- | --- | --- |
| `REAL_OBSERVED` | `#34D399` | `rgba(16, 185, 129, 0.12)` | `#059669` |
| `HISTORICAL` | `#93C5FD` | `rgba(59, 130, 246, 0.12)` | `#2563EB` |
| `MODEL_PREDICTED` | `#22D3EE` | `rgba(34, 211, 238, 0.12)` | `#0891B2` |
| `SIMULATED` | `#FBBF24` | `rgba(245, 158, 11, 0.14)` | `#D97706` |
| `BENCHMARK_CITY` | `#F87171` | `rgba(239, 68, 68, 0.12)` | `#DC2626` |

### 2.5 Colorblind-Safe Sequential & Diverging Scales

- **Sequential Risk Ramp** (Flood, Accident Density, Congestion): `#132A46` → `#1E5C8A` → `#22B8CF` → `#F59E0B` → `#DC2626` (perceptually ordered luminance).
- **Diverging Attribution Ramp** (SHAP Feature Impact, Scenario Delta): `#3B82F6` (negative/reducing risk) → `#334155` (neutral zero) → `#EF4444` (positive/increasing risk).
- **AQI Thresholds**: Mapped strictly to official CPCB NAQI categories when displaying Kolkata AQI, paired with text labels and icons so color is never the sole indicator.

---

## 3. Typography

- **UI Sans-Serif**: `Inter` (fallback: `system-ui, -apple-system, Segoe UI, sans-serif`) for crisp legibility at compact operational sizes.
- **Data Monospace**: `JetBrains Mono` (fallback: `ui-monospace, SFMono-Regular, Consolas, monospace`) with `font-variant-numeric: tabular-nums` for KPI values, timestamps, coordinates, metrics, residuals, and provenance badges.

### Type Scale (Restrained & Compact)

| Role | Size / Line-Height | Weight | Tracking | Notes |
| --- | --- | --- | --- | --- |
| Page Title | `18px / 24px` | 600 | `-0.01em` | Single-line top bar title; never oversized |
| Section Header | `13px / 18px` | 600 | `+0.04em` | Uppercase optional for docked panel headers |
| Card Title | `14px / 20px` | 600 | `0` | Concise noun phrase |
| Body / Table Cell | `13px / 18px` | 400 | `0` | High-density readable copy |
| Compact Label / Meta | `11px / 14px` | 500 | `+0.02em` | Axis labels, timestamps, filter tags |
| KPI Figure | `22px / 28px` | 600 | `-0.02em` | `JetBrains Mono` + `tabular-nums` |
| Provenance Badge | `10px / 12px` | 600 | `+0.06em` | Uppercase monospace pill |

---

## 4. Layout System & Spacing

- **Base Grid Unit**: `4px` (`4, 8, 12, 16, 20, 24, 32`).
- **Corner Radius**: Tight, technical radii—`4px` for inputs/badges/buttons, `6px` for panels/cards, `8px` for modals.
- **Desktop Shell (≥ 1280px)**:
  - **Left Navigation Rail**: `220px` expanded / `56px` collapsed (icon + tooltip).
  - **Top Context Bar**: `48px` fixed height (page title, city switcher, active date/time range, global provenance indicator, report export action).
  - **Main Workspace**: Full-bleed fluid viewport (`100vh - 48px`) with docked resizable right inspector drawer (`340px`–`420px`) on map-first views, and a compact bottom timeline/playback bar (`64px`) when active.
  - **Analytical Pages**: 12-column CSS grid with `12px` or `16px` gutters.
- **Tablet (768px–1279px)**: Collapsed icon rail (`56px`), inspector converts to slide-over drawer.
- **Mobile (< 768px)**:
  - Hamburger drawer navigation.
  - Single-column stacked layout.
  - Map views allocate `55vh` minimum height with a collapsible **bottom sheet** for KPIs, layer controls, and zone inspection.
  - Horizontal scroll containers for wide comparison tables with sticky first column.

---

## 5. Chart Design Rules (Plotly)

1. **Transparent / Surface-Matched Canvas**: Background matches `--bg-surface` (`#0F1724`); no white boxes.
2. **Gridlines**: Subtle horizontal dashed gridlines only (`#1E2B3E`, opacity `0.7`). Remove vertical gridlines unless highlighting time boundaries or forecast cutoffs.
3. **Actual vs. Predicted Convention** (consistent app-wide):
   - **Historical / Actual**: Solid line `#E6EDF5` (1.75px) or hollow circle markers.
   - **Model Predicted**: Crisp dashed or solid `#22D3EE` (2px) starting at a labeled vertical **Forecast Origin** line.
   - **Uncertainty / Residual Band**: Soft cyan fill (`rgba(34, 211, 238, 0.14)`) with zero heavy outline.
   - **Simple Baseline**: Muted slate dotted line `#64748B` (1.25px).
4. **No Chart Anti-Patterns**: No 3D charts, no dual-axis spaghetti unless units are explicitly justified and color-matched, no decorative pie charts where horizontal bar charts communicate precision better.
5. **Tooltips**: Dark elevated popover (`#162032`, `1px solid #2E415B`), monospace tabular values, always displaying timestamp/zone, unit, and `data_type`.

---

## 6. Map Layer Design (MapLibre GL JS / Leaflet)

- **Preferred Primary Engine**: **MapLibre GL JS** (recommended for vector tiles, smooth time-animated heatmaps, crisp dark styling, and large point/polygon performance on WebGL; fallback option: Leaflet for simpler GeoJSON layers).
- **Basemap Style**: Minimal dark vector basemap (`#0B1220` water, `#111A2B` land, `#1F2D42` major roads, muted labels) so analytical overlays pop without visual clutter.
- **Canonical Layer Stacking Order** (bottom to top):
  1. Dark basemap (water, land, road context)
  2. Static raster context (e.g., Copernicus DEM elevation / terrain hillshade)
  3. Filled polygon choropleths (KMC wards / spatial grid risk tiers, `fill-opacity: 0.45–0.65`)
  4. Animated / temporal heatmap layer (density or interpolated intensity)
  5. Linear network overlays (road corridors, waterways/canals)
  6. Point markers (monitoring stations, sensors, accident incidents — crisp circle with `1px` dark stroke)
  7. Active selection highlight (`2px` `#22D3EE` outline, no glow spam)
- **Map Chrome Controls**: Top-left compact floating layer stack panel; top-right minimal zoom/reset/fullscreen controls; bottom-left compact scale bar & CRS note (`Display: EPSG:4326 | Metric Calc: EPSG:32645` for Kolkata); bottom-right compact color-ramp legend with explicit units and provenance badge.

---

## 7. Interaction Patterns

- **Bi-directional Cross-Filtering**: Clicking a ward, station, or hotspot on the map updates the docked inspector panel and highlights the corresponding row/series in Plotly charts (and vice versa).
- **Time-Playback Sync**: Scrubbing or playing the timeline bar updates both the map layer and the vertical cursor marker on linked time-series charts simultaneously.
- **Persistent Context**: Selected `city_id`, active time window, and visible layer toggles stay synchronized via URL query parameters for shareable interview demos.
- **Subtle Micro-Interactions**: `120–180ms` ease-out transitions on drawer toggles, row hovers, and button states. Respect `@media (prefers-reduced-motion: reduce)` by disabling animated transitions and auto-playback motion.
- **Keyboard Accessibility**: Arrow keys nudge time-slider step; `Space` toggles playback; `Esc` closes drawers/modals; visible `2px solid #3B82F6` focus rings on all interactive elements.

---

## 8. Loading, Empty & Error States

### 8.1 Loading States
- **Structural Skeletons**: Match exact dimensions of KPI strips, chart containers, and table rows using quiet shimmer (`#162032` → `#1E2B3E`). No full-screen spinners blocking navigation.
- **Progressive Map Loading**: Basemap and controls remain interactive while GeoJSON/Parquet-backed layer payloads stream; show a small corner status chip (`Loading layer…`).

### 8.2 Empty States
- **Honest Operational Messaging**: Never fill empty charts with fake sample numbers. Show a clean `#0F1724` panel with a concise icon, factual title (e.g., *"No Kolkata traffic feed configured"* or *"No observations for selected date range"*), reason, and one actionable link (e.g., *"Reset date filter"* or *"Switch to Benchmark City"*).

### 8.3 Error States
- **Actionable Inline Alerts**: Thin left-border (`3px solid #EF4444`) banners explaining *what failed*, *which endpoint/dataset was affected*, and a `Retry` action.
- **Graceful Degradation**: If one domain API fails (e.g., Flood layer timeout), other healthy Command Centre panels continue rendering normally.
- **Out-of-Bounds Simulation Warning**: Amber inline banner (`#F59E0B`) whenever a *what-if* slider pushes an input outside the training distribution's observed range.

---

## 9. Accessibility Standards

- **Contrast**: Minimum 4.5:1 for all text and labels against `#090E17`/`#0F1724`/`#162032`.
- **Non-Color Encoding**: Every risk tier, provenance badge, and status indicator pairs color with clear text labels and/or distinct iconography/line-dash patterns.
- **Semantic HTML & ARIA**: Landmark regions (`<nav>`, `<main>`, `<aside>`), accessible names for icon-only buttons, `aria-live="polite"` for playback timestamp and async filter updates, proper `<table>` headers for screen readers.
- **Minimum Touch Targets**: `40×40px` minimum interactive hit area on mobile viewports.
