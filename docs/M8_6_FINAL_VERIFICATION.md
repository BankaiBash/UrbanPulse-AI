# Module 8.6 — Final XAI Regression Verification and Freeze (`docs/M8_6_FINAL_VERIFICATION.md`)

**Verification Date**: 2026-12-24  
**Scope**: Read-only final regression verification of Module 8 (M8.1–M8.5 Explainable AI engine, API, dashboard, and contribution display precision fix) prior to freeze. No source code, tests, datasets, or models were modified.  
**Final Decision**: **`FROZEN`**

---

## 1. Scope

- Reviewed [`docs/M8_4_INDEPENDENT_AUDIT.md`](M8_4_INDEPENDENT_AUDIT.md), [`docs/M8_5_XAI_DISPLAY_PRECISION.md`](M8_5_XAI_DISPLAY_PRECISION.md), `format_contribution_display`, `_human_driver_text`, and `explain_local_prediction` in [`src/urbanpulse/transit/explainability.py`](../src/urbanpulse/transit/explainability.py), and `formatContribution` plus the contribution bar/table rendering in [`frontend/src/pages/TransitIntelligence.tsx`](../frontend/src/pages/TransitIntelligence.tsx).
- Verified the precision fix mathematically and via live `TestClient(app)` calls using a scratch script (`audit_m8_6.py`) outside the repository.
- Ran the complete backend and frontend verification suite, artifact integrity checks, and Git/secret checks.

---

## 2. M8.5 Correction Verification

### 2.1 Unit Cases (`format_contribution_display`) — `7/7` Passed

| Input | Returned Text | Returned Direction | Expected |
| --- | --- | --- | --- |
| `0.0` | `0.00 pax/hr` | `neutral` | Match |
| `1e-5` | `~0.0000 pax/hr (negligible)` | `neutral` | Match |
| `-1e-5` | `~0.0000 pax/hr (negligible)` | `neutral` | Match |
| `0.0025` | `+0.0025 pax/hr` | `positive` | Match |
| `-0.0012` | `-0.0012 pax/hr` | `negative` | Match |
| `620.5` | `+620.50 pax/hr` | `positive` | Match |
| `-45.0` | `-45.00 pax/hr` | `negative` | Match |

Frontend `formatContribution` in [`TransitIntelligence.tsx`](../frontend/src/pages/TransitIntelligence.tsx) implements the same thresholds (`<= 1e-12`, `< 5e-5 || direction === 'neutral'`, `< 0.01`, `>= 0.01`), and both `<Cell>` fill and table text color key off `direction` (`positive` → blue, `negative` → rose, `neutral` → slate).

### 2.2 Live Service Cases (`/api/v1/transit/forecast` vs `/api/v1/transit/explain`)

Tested `5` stations (`Manhattan`: `10`, `Brooklyn`: `100`, `Queens`: `1`, `Bronx`: `210`, `Staten Island`: `501`) × `5` horizons (`1h, 3h, 6h, 12h, 24h`) at origin `2026-11-15T14:00:00Z`:

- **Valid comparisons (`200` on both endpoints)**: `20`
- **Skipped missing-origin pairs (`400` on both endpoints)**: `5` (Brooklyn station `100` across `1h–24h`)
- **Total contributions checked**: `760` (`20 × 38`, exact `ALL_MODEL_FEATURES` set on every response)
- **Contributions with `> 2` decimals (unrounded check)**: **`625 / 760`**
- **Exact numerical zero contributions (`|c| <= 1e-12`)**: `135 / 760`
- **Small non-zero (`5e-5 <= |c| < 0.01`) / negligible (`1e-12 < |c| < 5e-5`) in this sample**: `0` observed on these 20 rows (covered explicitly by unit and frontend regression tests)
- **Direction mismatches**: **`0`**
- **Formatted-text-in-`explanation` mismatches**: **`0`**
- **Max `|forecast.predicted_ridership - explain.clipped_prediction|`**: **`0.0`** (with matching `selected_model` and `artifact_sha256` on all `20` pairs)
- **Max `|base_value + sum(contributions) - raw_prediction|`** (response `base_value` and `raw_prediction` rounded to 2 dp; contributions unrounded): **`0.005588`** (within `<= 0.011`)
- **Max API `reconstruction_error`**: **`2.842e-12`** (`< 1e-4`)

### 2.3 Direct Engine Unrounded Reconstruction (`sid=10`, origin `2026-11-15T14:00:00Z`)

Recomputed `unrounded_bias` directly via `_decompose_hgb` (`1h–12h`) and `_decompose_rf_pipeline` (`24h`) and compared `estimator.predict(x)[0]` against `unrounded_bias + sum(c["contribution"])`:

| Horizon | Model | `estimator.predict(x)` | `unrounded_bias + sum(c)` | `|diff|` |
| --- | --- | ---: | ---: | ---: |
| `1h` | `hist_gradient_boosting` | `828.440724` | `828.440724` | `1.251e-12` |
| `3h` | `hist_gradient_boosting` | `866.884352` | `866.884352` | `2.274e-13` |
| `6h` | `hist_gradient_boosting` | `1264.122026` | `1264.122026` | `2.501e-12` |
| `12h` | `hist_gradient_boosting` | `1114.567623` | `1114.567623` | `0.000e+00` |
| `24h` | `random_forest` | `1057.744866` | `1057.744866` | `4.547e-13` |

**Maximum unrounded engine difference**: **`2.501e-12`** (`< 1e-6`).

---

## 3. Full Test & Static Verification Results

| Check | Command | Exact Result |
| --- | --- | --- |
| Ruff | `.venv\Scripts\ruff.exe check src backend tests` | `All checks passed!` (exit `0`) |
| MyPy | `.venv\Scripts\mypy.exe src backend` | `Success: no issues found in 121 source files` (exit `0`) |
| Dependency check | `.venv\Scripts\python.exe -m pip check` | `No broken requirements found.` (exit `0`) |
| Pytest (full) | `.venv\Scripts\pytest.exe -q` | `214 passed, 11 warnings in 105.66s (0:01:45)` (exit `0`) |
| Vitest (full, outside sandbox) | `.\node_modules\.bin\vitest.cmd run` | `Test Files 7 passed (7)`, `Tests 24 passed (24)`, `Duration 4.91s` (exit `0`) |
| TypeScript & Vite build | `npx tsc --noEmit` then `npm run build` | `0` errors; `2211 modules transformed`, `✓ built in 8.84s` (exit `0`) |

Pytest warnings (`11` total, non-failing): `1` `StarletteDeprecationWarning` (`httpx` vs `httpx2`), `5` scikit-learn `UserWarning` (`X does not have valid feature names, but HistGradientBoostingRegressor was fitted with feature names`), and `5` `Pandas4Warning` (`Series.dt.dayofweek` deprecated in `src/urbanpulse/transit/features.py:95`).

---

## 4. Regression Results (M1–M8)

All `214` backend tests across M1–M8 (including `test_api.py`, `test_m1_*` through `test_m7_*`, `test_m8_2_xai_engine.py` [3 tests], `test_m8_2_xai_service.py` [2 tests], `test_m8_3_xai_api.py` [2 tests], `test_pipeline.py`, and `test_validators.py`) and all `24` frontend tests across `7` test files (`app`, `eda`, `traffic`, `aqForecast`, `flood`, `accidents`, `transit`) passed with zero failures or skipped tests.

---

## 5. Artifact Integrity

- **Trained Models (`15/15` verified against `model_registry.json`)**:
  - `m7_4_ridge_h1.joblib`: `ffcbbfc113f0e3fe649976f36649461bea9508192dedebabf860c1d2ab6a0224` (`24-12-2026 19:18:54`)
  - `m7_4_random_forest_h1.joblib`: `156501d8c2d8c47794dc48eb0fef4ceeaea0dc393c11fa6fba4fdd68e17561b1` (`24-12-2026 19:19:58`)
  - `m7_4_hist_gradient_boosting_h1.joblib`: `76625c095cef197145bbf90864d4bc598f877cfeddf4f93875597f8c2fbad089` (`24-12-2026 19:20:18`)
  - `m7_4_ridge_h3.joblib`: `383d7ab3ad07ce698f738b0800eb02d23cba65840a926ed998483ad198f71a3a` (`24-12-2026 19:20:48`)
  - `m7_4_random_forest_h3.joblib`: `895eb9f284b07d68cc8c662f2199ce4173d55c87089624e79a54aa2273e179cf` (`24-12-2026 19:21:52`)
  - `m7_4_hist_gradient_boosting_h3.joblib`: `9bd8e33ced21c6f9b1019bb9c109b970255e07ad5d60108cabdc53e82f9caa2a` (`24-12-2026 19:22:10`)
  - `m7_4_ridge_h6.joblib`: `7eaf4cdfb138b942d7348bdfd8c297abb006c20b00623fbaa9b2c1ed7a033d7d` (`24-12-2026 19:22:41`)
  - `m7_4_random_forest_h6.joblib`: `cd41ed295bdfc736bfee90ad4440c160e21861014ef43a48649d95ab35c2cf1e` (`24-12-2026 19:23:45`)
  - `m7_4_hist_gradient_boosting_h6.joblib`: `206526813f0b20e22a27916f23615868dfe73ed39dd638224ae10247c4657d08` (`24-12-2026 19:24:03`)
  - `m7_4_ridge_h12.joblib`: `9a4122bf0694ada8ef4837624cd5a8da6928c28ec0b91b34fc8299a1d5bdf18e` (`24-12-2026 19:24:32`)
  - `m7_4_random_forest_h12.joblib`: `e335eab95efd078fe2836a69d1ea40753da087a3361e687c8a23f23e93ea294e` (`24-12-2026 19:25:37`)
  - `m7_4_hist_gradient_boosting_h12.joblib`: `d966af6cd1c1871e5919cf81cadbf6d0f52fecd066f0ad6f74bd42a113177ff1` (`24-12-2026 19:25:55`)
  - `m7_4_ridge_h24.joblib`: `fc130a3e4efa07555ba6625df0098730b63f9caf1b69c4b9653b9336ac208533` (`24-12-2026 19:26:24`)
  - `m7_4_random_forest_h24.joblib`: `78ad1db59127e15b4fce7d513f5e2e4b55497d753d75b601887ca1cd99c98d02` (`24-12-2026 19:27:26`)
  - `m7_4_hist_gradient_boosting_h24.joblib`: `0045c3c35f2e7b85efd4ea795621f7fbf4a10b0a55de23589fc01323c84c689c` (`24-12-2026 19:27:44`)
- **Metadata & Report Files**:
  - `artifacts/models/transit/model_registry.json`: `7d966a3691ec53eb2d7231b4a34ec073ef5900ef0282becac14260f301dd79fe` (`24-12-2026 19:27:46`, `4356` bytes — unchanged)
  - `artifacts/reports/transit/m7_4_evaluation_report.json`: `ab2560984f4a468a7e1fc857947b91a97568a94f90b01c3e8d82b43739568e02` (`24-12-2026 19:27:46`, `35768` bytes — unchanged)
  - `data/curated/transit/feature_manifest.json`: `0a97f4e7b8d4d6d6b9201e9bd153f02c7867233b0fef206756e028cb4c8cbbfa` (`24-12-2026 19:17:19`, `4790` bytes — unchanged)
  - `artifacts/reports/transit/m8_2_global_xai.json`: `41a87e3b807f9647536f29ec5687a9b2bf6ee68813a4b1bb0dcbcde57689e8f8` (`24-12-2026 20:11:39`, `53607` bytes — not regenerated in M8.5)

---

## 6. Git & Secret Hygiene

- **Branch & HEAD**: `## main...origin/main` (not ahead/behind remote); latest commit remains `bb050fd Add Module 6: Road Accident Intelligence (Partial - Data Limited)`. No new commits, pushes, or deployments.
- **Working tree**: `28` tracked modified files (`844 insertions(+), 113 deletions(-)`) and untracked M4.9/M6/M7/M8 files, matching prior stages with no unexpected M1–M7 artifact modifications.
- **`.env` exclusion**: `git check-ignore -v .env` returned `.gitignore:38:.env	.env`; `.env` does not appear in `git status --short`.
- **Secret scan**: `Select-String` over `16` M8 source, doc, script, and test files returned **`SECRET_SCAN: 0 matches across 16 files`**.

---

## 7. Remaining Limitations

1. **Saabas path-dependent attribution**: Local explanations use tree-path Saabas decomposition, not coalition-averaged Shapley values (`TreeSHAP`).
2. **Associative, non-causal**: Attributions describe model split behavior, not causal effects of weather, calendar, or historical ridership.
3. **Pre-clipping reconciliation**: Additive reconstruction reconciles to `raw_prediction` prior to `0.0` non-negativity clipping.
4. **NYC-only scope**: Applies strictly to the `386`-station NYC MTA benchmark cohort; Kolkata has static GTFS topology only and ridership explanations are unsupported.
5. **Rounded summary scalars in API**: `base_value` and `raw_prediction` remain rounded to `2` dp in the API response while `contribution` values are unrounded, so client-side reconstruction from the JSON response is exact to roughly `0.01` (observed max `0.005588`), whereas engine-level unrounded reconstruction is exact to `2.501e-12`.
6. **Vitest sandbox `EPERM`**: Running Vitest inside the restricted Windows sandbox hits an environment `EPERM` on `<USER_HOME>\package.json`; running Vitest outside the sandbox exits `0` (`7/7` files, `24/24` tests).
7. **Bundle chunk warning**: Vite emits its standard `> 500 kB` chunk warning for `recharts-vendor` (`651.43 kB`, gzip `189.59 kB`).
8. **Honesty note on M8.5 report wording**: [`docs/M8_5_XAI_DISPLAY_PRECISION.md`](M8_5_XAI_DISPLAY_PRECISION.md) states *"all backend (pytest…) checks passed"*, whereas M8.5 only ran the focused M8 tests (`7 passed`). The full `214`-test `pytest -q` suite was executed and passed here in M8.6.

---

## 8. Final Decision

**`FROZEN`** — Module 8 (Explainable AI, M8.1–M8.6) passes all mathematical, consistency, regression, integrity, and hygiene checks with only the documented limitations above.
