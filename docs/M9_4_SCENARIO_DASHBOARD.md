# Module 9.4 — Interactive Scenario Simulator Dashboard

**Date**: 2026-12-30  
**Page**: [ScenarioSimulator.tsx](../frontend/src/pages/ScenarioSimulator.tsx) (lazy-loaded in [App.tsx](../frontend/src/App.tsx) as `Scenario Simulator`)  
**Types & Client**: [scenarios.ts](../frontend/src/types/scenarios.ts), [client.ts](../frontend/src/api/client.ts)  
**Tests**: [scenarios.test.tsx](../frontend/src/test/scenarios.test.tsx)

---

## 1. Dashboard Capabilities

- **Domain Selector Tabs**: `NYC MTA Transit` (Primary · `BENCHMARK_CITY`), `Kolkata Air Quality` (Limited · `MODEL_PREDICTED`, CAMS `~45 km`), and `LA Traffic (METR-LA)` (Limited · `BENCHMARK_CITY`, 2012 speed-only). Switching domains immediately clears stale results and resets controls.
- **Persistent Geography & Non-Causality Banner**: Explicitly displays the active city, provenance tag, support tier, and *"model-based sensitivity estimates ... not proven causal effects"* disclaimer.
- **Baseline Configuration**: Real entity selectors loaded from `/api/v1/transit/stations` and `/api/v1/traffic/sensors` (plus `cams_grid_kolkata` + pollutant selector for Kolkata AQ), horizon selector driven by catalog `supported_horizons`, `origin_only` vs `sustained_window` shock mode, optional UTC origin timestamp, and M8 XAI toggle (enabled only when `xai_supported === true`). Automatically fetches verified baseline conditions on configuration changes.
- **Dynamic Catalog Controls**: Generated strictly from `GET /api/v1/scenarios/catalog` with units, baseline values, physical bounds, train-only `p5–p95` and `min–max` bounds, allowed ops (`Δ`, `% Δ`, `Set`), binary holiday dropdown, coupled-output annotations, client-side physical-bound validation, and **Reset Scenario**. No unsupported controls are rendered (zero rainfall on Kolkata AQ; zero weather on LA Traffic).
- **Simulation Results**: 4 KPI cards (Baseline, Scenario, Absolute Change, Safe % Change / `N/A`), plausibility tier badge (`IN_DISTRIBUTION`, `TAIL_DISTRIBUTION`, `OUT_OF_DISTRIBUTION`), Recharts **Baseline vs Scenario** chart, **M8 Local Attribution Shifts (Non-Causal)** diverging bar chart (NYC Transit only), **Distribution & Plausibility Warnings**, **Changed Feature Breakdown** (`User` vs `Derived`), and **Model Provenance & Scientific Limitations**.
- **Shared-Baseline Comparison**: Save up to `4` named scenario variants and execute `POST /api/v1/scenarios/compare` against one shared baseline and model version, rendered as both a Recharts bar chart and structured table.
- **Blocked Scenarios Transparency Panel**: Lists all `8` unavailable/blocked scenarios with exact scientific reasons (including Kolkata Transit Demand, Kolkata Flood Rainfall, Kolkata Accident Hotspots, M4 Rainfall, and Cross-Domain Cascades).

---

## 2. Verification Summary

- **TypeScript (`tsc --noEmit`)**: `0` errors.
- **Vitest (`npm run test`)**: `8/8` test files, **`27/27` tests passed in `7.74s`** (incl. `3/3` in `scenarios.test.tsx`).
- **Production Build (`vite build`)**: Built cleanly in `12.51s` (lazy chunk `ScenarioSimulator` `30.44 kB | gzip: 7.64 kB`).
- **Live Browser QA (`http://127.0.0.1:5173/`)**:
  - **Console errors**: `0`
  - **HTTP 4xx/5xx failures**: `0`
  - **Responsive overflow check**: Desktop (`1440×900`, `1434.4 px <= 1440 px`), Tablet (`768×1024`, `762.4 px <= 768 px`), Mobile (`390×844`, `384.8 px <= 390 px`) — `0` overflowing elements, `0 px` horizontal wheel shift across all 3 viewports.
  - **Verified Live Runs**:
    - NYC Transit (`611`, `+6 h`, `precipitation Δ +2`): `3031.24 → 2966.73` (`-64.51`, `-2.13%`, `TAIL_DISTRIBUTION`), both charts rendered, `rain` derived `+2.00`.
    - Shared-baseline Compare (`Rain 2mm` vs `Wind +8`): `2966.73 (-2.13%)` vs `2999.12 (-1.06%)`.
    - Kolkata AQ (`pm25`, `+1 h`, `wind_speed_10m Δ +3`): `58.04 → 54.89` (`-3.15`, `-5.43%`, `OUT_OF_DISTRIBUTION`), `wind_u` and `wind_v` derived, no rainfall control present.
    - LA Traffic (`716328`, `+30 min`, `speed_at_t_mph Δ -15`): `61.57 → 50.29 mph` (`-11.28`, `-18.31%`, `IN_DISTRIBUTION`), `14` features changed (`1` User + `13` Derived), zero weather controls present.
    - Existing `Overview` and `Transit Forecasting` pages verified loading cleanly.
