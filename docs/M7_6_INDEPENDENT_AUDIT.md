# Module 7.6 — Independent Live QA Audit (`docs/M7_6_INDEPENDENT_AUDIT.md`)

**Audit Date**: 2026-12-24  
**Scope**: Independent, read-only audit of M7.6 Live Transit Dashboard QA and Integration Hardening.  
**Final Decision**: **`APPROVED WITH DOCUMENTED LIMITATIONS`**

---

## 1. Scope & Files Inspected

- Documentation: [`docs/M7_6_TRANSIT_LIVE_QA.md`](M7_6_TRANSIT_LIVE_QA.md), [`docs/M7_5_TRANSIT_API_DASHBOARD.md`](M7_5_TRANSIT_API_DASHBOARD.md), [`docs/M7_5_INDEPENDENT_AUDIT.md`](M7_5_INDEPENDENT_AUDIT.md)
- Frontend code & tests: [`frontend/src/pages/TransitIntelligence.tsx`](../frontend/src/pages/TransitIntelligence.tsx), [`frontend/src/test/transit.test.tsx`](../frontend/src/test/transit.test.tsx)
- Artifacts & Git state: `git status --short`, `git diff --stat`, `artifacts/models/transit/model_registry.json`, `artifacts/reports/transit/m7_4_evaluation_report.json`, `data/curated/transit/feature_manifest.json`
- Browser screenshot evidence: `final_step_28.png` (pre-fix `390×844` mobile) and `final_step_38.png` (post-fix `390×844` mobile)

---

## 2. Independently Verified Findings

| Audit Check | Status | Verification Details |
| --- | --- | --- |
| Mobile Recharts Resize Fix | **PASS** | Inspected `final_step_28.png` (pre-fix: Observed Ridership line overflowed below the X-axis over the legend) vs `final_step_38.png` (post-fix: Observed Ridership, ML Forecast, and Actual (Held-Out) render cleanly inside the plot grid above the legend). Confirmed `isAnimationActive={false}`, `minWidth={0} debounce={50}`, `margin={{ top: 8, right: 16, left: 0, bottom: 4 }}`, and `min-w-0 overflow-hidden` in `TransitIntelligence.tsx`. |
| Desktop Table Clipping Fix | **PASS** | Confirmed `grid-cols-1 gap-6` in `TransitIntelligence.tsx` (line 364), eliminating side-by-side table compression at desktop widths. |
| Horizon Button & Regression Test | **PASS** | Confirmed `{`${h}h`}` and `px-2.5 py-2 whitespace-nowrap` in `TransitIntelligence.tsx` (lines 250–256) and the `screen.getByRole('button', { name: '24h' })` click/API assertion in `transit.test.tsx` (lines 142–149). |
| No Unintended Regressions / Retraining | **PASS** | `model_registry.json` and `m7_4_evaluation_report.json` timestamps (`2026-12-24 19:27:46`) and `feature_manifest.json` (`19:17:19`) are unchanged since M7.3/M7.4. No `.env` changes, no commits, no pushes, and no M8 work. |
| Frontend Tests & Build | **PASS** | Re-ran `.\node_modules\.bin\vitest.cmd run` (exit `0`, `7/7` test files, `24/24` tests in `3.80s`) and `tsc --noEmit` + `vite build`. |

---

## 3. Browser Evidence Available vs. Evidence Gaps

- **Directly Verified Visual Evidence**:
  - Two mobile (`390×844`) PNG screenshots (`final_step_28.png` and `final_step_38.png`) directly prove the Recharts mobile resize overflow defect and its post-fix resolution, as well as clean mobile card/header layout and `Forecast Values & Timestamps` horizontal scroll behavior.
- **Reported by Browser QA Subagent (Not Captured as Separate PNGs)**:
  - Desktop (`1440×900`) and Tablet (`768×1024`) viewport checks, `0` console error / `200 OK` network logs, `14 St-Union Sq` 5-horizon switching values, and the Kolkata GTFS tab (`733` stops, `141` wards, `UNSUPPORTED` badge) are documented in the browser subagent transcript (`e65879f4-876f-4533-94c2-18fe52580242`) and `docs/M7_6_TRANSIT_LIVE_QA.md`, without separate saved desktop/tablet/Kolkata PNG files.

---

## 4. Remaining Limitations

1. **Vitest Windows Sandbox `EPERM`**: Running `npm test` inside the restricted Windows sandbox still encounters `EPERM` on `<USER_HOME>\package.json` during Vitest's parent-directory ESM scope lookup; running Vitest outside the sandbox (`BypassSandbox: true`) exits `0` (`24/24` tests).
2. **NYC Benchmark Scope**: All transit demand forecasts remain strictly NYC MTA benchmark predictions (`386`-station cohort), separate from Kolkata's static GTFS infrastructure.

---

## 5. Final Audit Decision

**`APPROVED WITH DOCUMENTED LIMITATIONS`** — M7.6 hardening fixes are verified in code, tests, and mobile visual evidence, with no regressions to M1–M7.5.
