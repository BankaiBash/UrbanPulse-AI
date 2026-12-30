# Module 7.6 — Live Transit Dashboard QA and Integration Hardening

**Status**: COMPLETE  
**Live Endpoints Tested**: FastAPI (`http://127.0.0.1:8000`) + Vite React Frontend (`http://127.0.0.1:5173`)  
**Browser Viewports Tested**: Desktop (`1440 × 900`), Tablet (`768 × 1024`), Mobile (`390 × 844`)

---

## 1. Live Endpoint & Data Verification

All `/api/v1/transit/*` endpoints succeeded with HTTP `200 OK` through the live frontend (`0` browser console errors):
- `GET /api/v1/transit/cities`
- `GET /api/v1/transit/stations?limit=500` (`386` primary-cohort NYC stations)
- `GET /api/v1/transit/models`
- `GET /api/v1/transit/limitations`
- `GET /api/v1/transit/kolkata-infrastructure` (`733` GTFS stops across `141` Kolkata wards; `forecasting_supported: false`)
- `POST /api/v1/transit/forecast` (tested across initial station `149 St-Grand Concourse (2,4,5)`, borough-filtered `Manhattan` → `1 Av (L)`, and `14 St-Union Sq (4,5,6,L,N,Q,R,W)` across all `5` horizons `1h, 3h, 6h, 12h, 24h`)

### Sample Live Observations & Forecast Checks
- **`149 St-Grand Concourse (2,4,5)` (`603`, Bronx)**: Coverage `99.98% (8,757 hrs)`, Mean `290.18 pax/hr`, `1h` `hist_gradient_boosting` forecast `83.83 pax/hr` (Held-out Actual `128 pax/hr`, `Seasonal Naive 168h` `96`, SHA-256 `76625c095cef…`).
- **`14 St-Union Sq (4,5,6,L,N,Q,R,W)` (Manhattan)**: Coverage `100.00% (8,759 hrs)`, Mean `2,846.14 pax/hr`:
  - `1h` (`hist_gradient_boosting`): `1,436.60 pax/hr` (Test RMSE `124.09`, R² `0.9780`)
  - `3h` (`hist_gradient_boosting`): `1,395.83 pax/hr` (Test RMSE `162.23`, R² `0.9624`)
  - `6h` (`hist_gradient_boosting`): `1,409.94 pax/hr` (Test RMSE `167.96`, R² `0.9597`)
  - `12h` (`hist_gradient_boosting`): `1,386.58 pax/hr` (Test RMSE `183.60`, R² `0.9514`)
  - `24h` (`random_forest`): `1,404.01 pax/hr` (Test RMSE `191.63`, R² `0.9470`)
- **Kolkata GTFS Tab**: Switched top badge to `STATIC ONLY`, displayed `UNSUPPORTED` badge, `733` GTFS stops, `141` wards, `WBTC / Kolkata GTFS Static Feed (M7.2)`, and `0` ridership forecasts or charts.
- **Limitations Banner**: Verified `DST_FALLBACK_UPSTREAM_COLLAPSED` (`2026-11-01T05:00:00Z` explicit gap) and Kolkata-separation disclosures rendered visibly.

---

## 2. Defects Found & Fixed During Live QA

1. **Mobile (`390 × 844`) Recharts SVG Curve Overflow on Resize**:
   - *Defect*: Resizing from `1440 × 900` to `390 × 844` left `.recharts-line-curve` paths with stale wider coordinates (`575.09px` width), causing curves to drop over the legend and clip right.
   - *Fix* ([`TransitIntelligence.tsx`](../frontend/src/pages/TransitIntelligence.tsx)): Added `isAnimationActive={false}` to all `<Line>` series, `minWidth={0} debounce={50}` on `<ResponsiveContainer>`, `margin={{ top: 8, right: 16, left: 0, bottom: 4 }}` on `<ComposedChart>`, and `min-w-0 overflow-hidden` on the chart wrapper.
   - *Re-verification*: At `390 × 844`, all line curves rendered strictly inside the plot grid (`x: 96.8..331.8`, `y: 285.6..459.6`) above the legend (`y: 489.6`).
2. **Desktop (`1440 × 900`) Side-by-Side Table Clipping**:
   - *Defect*: Placing `Forecast Values & Timestamps` and `Model Performance Summary` in a `lg:grid-cols-2` row caused horizontal scrollbars/clipping on `Model` and `Test R²` columns at `1440 × 900`.
   - *Fix*: Stacked the two table cards in `grid-cols-1 gap-6`; re-verification confirmed `tableFitsInWrapper: true` (`1108.8px` table inside `1150.4px` wrapper) with zero horizontal clipping.
3. **Horizon Button Wrapping & Accessible Names**:
   - *Defect*: `24h` wrapped to a second row on desktop and JSX `{h}h` produced split text nodes (`"1 h"`).
   - *Fix*: Used `px-2.5 py-2 whitespace-nowrap` and `{`${h}h`}`, verified all 5 buttons sit on one row (`y = 300px`) with exact accessible names `"1h"`, `"3h"`, `"6h"`, `"12h"`, `"24h"`, and added a regression assertion in [`transit.test.tsx`](../frontend/src/test/transit.test.tsx).

---

## 3. Responsive Viewport Summary

| Viewport | Page Horizontal Overflow | Navigation | Charts & Tables |
| --- | --- | --- | --- |
| **Desktop (`1440 × 900`)** | `0px` | Persistent sidebar | Single-row `1h–24h` buttons, unclipped full-width tables & chart |
| **Tablet (`768 × 1024`)** | `0px` | Mobile drawer opens/closes | Clean 1-column stack, chart & tables readable |
| **Mobile (`390 × 844`)** | `0px` | Mobile drawer opens/closes | Curves strictly inside `235 × 174px` plot grid; tables scroll cleanly inside `overflow-x-auto` cards |

---

## 4. Final Verification Suite

- `ruff check src backend tests`: **All checks passed**
- `mypy src backend`: **0 issues across 120 source files**
- `pip check`: **No broken requirements**
- `pytest -q`: **207 passed**
- `vitest run` (`.\node_modules\.bin\vitest.cmd run`): **7 test files passed (`24/24` tests)**
- `tsc --noEmit` & `vite build`: **0 TypeScript errors**, production bundle built cleanly
- Both QA dev servers stopped cleanly after verification.
