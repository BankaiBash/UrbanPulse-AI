# Module 8.5 — XAI Contribution Display Precision Fix

**Status**: COMPLETE  
**Triggered By**: Minor rounding edge case identified in [`docs/M8_4_INDEPENDENT_AUDIT.md`](M8_4_INDEPENDENT_AUDIT.md).

---

## 1. Root Cause & Fix

Previously, `explain_local_prediction()` in [`src/urbanpulse/transit/explainability.py`](../src/urbanpulse/transit/explainability.py) rounded `contribution` to `2` decimal places while classifying `direction` using a `1e-6` threshold, causing values in `(-0.005, -1e-6)` or `(1e-6, 0.005)` to display as `0.00` while retaining a `"negative"` or `"positive"` label.

### Changes Implemented
1. **Unrounded API Values**: `explain_local_prediction()` now preserves the exact unrounded `float(contribs[idx])` in each contribution's `contribution` field, ensuring additive sums and downstream calculations use unrounded values.
2. **Precision-Aware Formatting & Consistent Direction**: Added `format_contribution_display()` in [`explainability.py`](../src/urbanpulse/transit/explainability.py) and `formatContribution()` in [`TransitIntelligence.tsx`](../frontend/src/pages/TransitIntelligence.tsx):
   - `|c| <= 1e-12`: `0.00 pax/hr` (`direction: "neutral"`)
   - `1e-12 < |c| < 5e-5`: `~0.0000 pax/hr (negligible)` (`direction: "neutral"`)
   - `5e-5 <= |c| < 0.01`: `±0.XXXX pax/hr` (`4` decimal places, matching `"positive"` / `"negative"`)
   - `|c| >= 0.01`: `±X.XX pax/hr` (`2` decimal places, matching `"positive"` / `"negative"`)
3. **Preserved Unchanged**: Model predictions, baselines, attribution math, global importance, non-causal disclaimer, and M7.4 artifacts remain completely untouched.

---

## 2. Verification

- Added regression tests in [`tests/unit/test_m8_2_xai_engine.py`](../tests/unit/test_m8_2_xai_engine.py) (`test_precision_aware_contribution_formatting`) and [`frontend/src/test/transit.test.tsx`](../frontend/src/test/transit.test.tsx) covering ordinary, small positive (`+0.0025`), small negative (`-0.0012`), negligible (`-0.00001`), and exact zero (`0.0`) contributions.
- All backend (`pytest`, `ruff`, `mypy`, `pip check`) and frontend (`vitest`, `tsc --noEmit`, `vite build`) checks passed.
