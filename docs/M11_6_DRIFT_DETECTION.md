# M11.6 — Data Drift and Model Drift Detection

**Status:** COMPLETE  
**Scope:** Statistically defensible feature distribution drift, covariate shift, prediction distribution shift, temporal drift, and ground-truth-gated concept drift detection with practical effect-size controls and historical persistence.

---

## 1. Statistical Methods & Scientific Safeguards

The drift subsystem lives in `src/urbanpulse/mlops/drift_schemas.py` and `src/urbanpulse/mlops/drift.py`, with CLI `scripts/mlops_drift.py`.

### Statistical vs Practical Method Comparison

| Method | Category | Strengths | Weaknesses / Pitfalls | Adoption Decision |
| --- | --- | --- | --- | --- |
| **Population Stability Index (`PSI`)** | Practical (binned divergence) | Scale-invariant, widely calibrated industry thresholds (`0.10` / `0.25`), insensitive to sample-size inflation. | Sensitive to bin edges and sparse tails (mitigated via quantile bins + $\epsilon$-smoothing). | **Adopted** (primary numerical effect size) |
| **Normalized 1D Wasserstein ($W_1 / \sigma_{\text{ref}}$)** | Practical (earth-mover distance) | Captures magnitude of shift in standard-deviation units; handles non-overlapping support cleanly without $\infty$ divergence. | Requires non-zero reference dispersion (handled with safe fallback when $\sigma_{\text{ref}} = 0$). | **Adopted** (complementary numerical effect size) |
| **2-Sample Kolmogorov-Smirnov (`KS`)** | Statistical (non-parametric) | Distribution-free, detects shape/location/scale changes without binning. | Over-sensitive at large $N$ ($p \to 0$ for trivial shifts) and assumes i.i.d. observations. | **Adopted with practical effect-size gate** |
| **Total Variation Distance (`TVD`) + Chi-Square** | Practical + Statistical (categorical) | `TVD` gives bounded $[0, 1]$ probability-mass shift; Chi-square tests independence; explicit `unseen_categories` list catches schema/category novelty. | Chi-square can be noisy with rare categories (mitigated by `min_samples` and `TVD` thresholds). | **Adopted** (primary categorical pair) |
| **KL / JS Divergence, MMD, Adversarial Classifier** | Alternative divergence / ML | Captures multivariate or nonlinear interactions. | KL diverges on zero-support bins; MMD/classifier-two-sample tests add hyperparameter sensitivity, compute overhead, and harder interpretability without justified gain here. | **Deferred** (unnecessary complexity for current tabular monitoring) |
| **Residual KS + Relative RMSE Delta** | Ground-truth concept drift | Directly tests whether the error distribution and practical accuracy degraded when paired labels exist. | Unavailable without ground truth (explicitly gated to `GROUND_TRUTH_UNAVAILABLE`). | **Adopted** (ground-truth-only concept drift) |

### Method Selection

| Drift Type | Feature Type | Primary Metrics | Practical Effect-Size & Sample-Size Safeguards |
| --- | --- | --- | --- |
| **Feature / Covariate Shift** | Numerical | Population Stability Index (`PSI`, 10 quantile bins), 2-sample Kolmogorov-Smirnov (`KS` statistic + p-value), Normalized 1D Wasserstein distance ($W_1 / \sigma_{\text{ref}}$) | Small samples (`n < 30`) return `INSUFFICIENT_DATA`. Large-N false-certainty guard: even if $p < \alpha$ (`0.01`), a feature is classified **`STABLE`** unless practical effect size meets thresholds (`PSI >= 0.10`, `W_norm >= 0.15`, or `KS >= 0.10`). |
| **Feature / Covariate Shift** | Categorical | Total Variation Distance (`TVD`), Pearson Chi-Square p-value, `unseen_categories` list | Small samples (`n < 30`) return `INSUFFICIENT_DATA`. Unseen categories or `TVD >= 0.10` / `0.20` gate moderate vs significant shift. |
| **Missingness Shift** | Both | `missing_rate_delta = cur_missing_rate - ref_missing_rate` | Computed before NaN removal so missing-value surges are always visible. |
| **Prediction Drift** | Numerical | `PSI`, `KS`, `W_norm`, `mean_shift` | Explicitly annotated: prediction distribution shift alone **does not** prove model degradation without ground truth. |
| **Temporal Drift** | Numerical | Windowed `PSI`, `KS`, and `mean_value` across configurable time buckets (e.g., monthly `ME`) | Tracks progressive seasonal or structural shifts over time. |
| **Concept Drift** | Paired `(y_true, y_pred)` | Reference vs current `RMSE`, `rmse_change_pct`, `bias`, and 2-sample KS on absolute residuals `|y_true - y_pred|` | **Strictly requires paired ground truth** (`n >= 30` in both windows). Missing ground truth returns `GROUND_TRUTH_UNAVAILABLE`. `CONCEPT_DRIFT_DETECTED` requires **both** practical RMSE degradation (`>= 15%`) **and** statistically significant residual distribution shift ($p < 0.01$). |

### Default Thresholds (`DriftConfig`)

- `min_samples = 30`, `ks_alpha = 0.01`
- Numerical: `psi_moderate = 0.10`, `psi_significant = 0.25`; `wasserstein_moderate = 0.15`, `wasserstein_significant = 0.35`; `ks_practical_min = 0.10`
- Categorical: `tvd_moderate = 0.10`, `tvd_significant = 0.20`
- Concept drift: `concept_rmse_degradation_pct = 15.0`

---

## 2. Verified Real-Project Drift Suite Results

Executed via:

```powershell
.\.venv\Scripts\python.exe scripts\mlops_drift.py run-suite
```

### Summary Across 4 Real UrbanPulse Comparisons

| Report ID | Dataset | Reference Window | Current Window | Drifted Features | Distribution Shift | Concept Status | Model Degradation Proven |
| --- | --- | --- | --- | :---: | :---: | --- | :---: |
| `dr_6fb0dce836` | `kolkata_weather_hourly` | `2024-01-01..2024-01-15` (Winter, `n=360`) | `2024-01-16..2024-01-31` (Winter, `n=384`) | `3/3` | `True` | `GROUND_TRUTH_UNAVAILABLE` | `False` |
| `dr_d0ebd9c2d0` | `kolkata_weather_hourly` | `2024-01..2024-02` (Winter, `n=1,440`) | `2024-07..2024-08` (Monsoon, `n=1,488`) | `4/4` | `True` | `GROUND_TRUTH_UNAVAILABLE` | `False` |
| `dr_f0438c95c3` | `kolkata_m4_9_pm25_cams_vs_openaq` | `2025-01` (Station 8172, `n=674`) | `2025-03` (13 Active Stations, `n=8,490`) | `2/2` | `True` | `STABLE` | `False` |
| `dr_723727e729` | `nyc_mta_hourly_ridership` | Train (`2025-12..2026-08`, `n=25,000`) | Test (`2026-10..2026-12`, `n=25,000`) | `1/3` | `True` | `GROUND_TRUTH_UNAVAILABLE` | `False` |

### Key Scientific Findings from Real Data

1. **Large-N False-Certainty Guard Demonstrated on Real NYC MTA Ridership (`dr_723727e729`):**
   - `ridership` (`n = 25,000` per window) yields `KS = 0.01804` with `p = 0.000578 < 0.01`. A naive p-value test would raise a false drift alarm.
   - Because `PSI = 0.003326` and `W_norm = 0.035597`, the practical effect-size gate classifies `ridership` as **`stable`**.
   - Categorical `borough` is also **`stable`** (`TVD = 0.00688`, `chi2_pvalue = 0.4307`, `unseen_categories = []`).
   - Meanwhile, `temperature_2m` legitimately flags **`significant_shift`** (`PSI = 4.6744`, `KS = 0.3316`, `W_norm = 0.5534`) due to seasonal cooling from Dec–Aug training into Oct–Dec testing.
2. **Distribution Shift Separated from Model Degradation on Real M4.9 OpenAQ vs CAMS (`dr_f0438c95c3`):**
   - Both `cams_value` (`PSI = 5.4775`) and `openaq_value` (`PSI = 8.3301`) shift significantly from winter haze (Jan 2025, `cams_mean = 132.88 µg/m³`) to spring (Mar 2025, `cams_mean = 52.84 µg/m³`, `mean_shift = -80.03 µg/m³`).
   - Because real ground truth is available, concept drift evaluates actual error: `ref_rmse = 65.3909 µg/m³` → `cur_rmse = 25.6289 µg/m³` (`rmse_change_pct = -60.81%`, error **improved**).
   - Result: `distribution_shift_detected = True`, `concept_status = STABLE`, `model_degradation_proven = False`.
3. **Seasonal Shift & Temporal Drift Series on Kolkata Weather (`dr_d0ebd9c2d0`):**
   - Winter (`2024-01..02`) vs Monsoon (`2024-07..08`) shows massive shifts across all 4 variables: `temperature_2m` (`PSI = 10.7505`, `KS = 0.8393`), `relative_humidity_2m` (`PSI = 2.6585`), `surface_pressure` (`PSI = 12.5522`, `KS = 1.0000`), and `precipitation` (`PSI = 1.1680`).
   - Monthly temporal drift series tracks `2024-07-31` (`mean = 28.77°C`, `PSI = 11.0899`) and `2024-08-31` (`mean = 27.65°C`, `PSI = 10.5739`).
4. **Intra-Winter Synoptic Weather Variation (`dr_6fb0dce836`):**
   - Comparing `2024-01-01..15` vs `2024-01-16..31` detects `moderate_shift` in `temperature_2m` (`PSI = 0.1617`) and `relative_humidity_2m` (`PSI = 0.1054`), and `significant_shift` in `surface_pressure` (`PSI = 0.2366`, `W_norm = 0.5160`), illustrating why autocorrelated hourly meteorology exhibits genuine multi-week synoptic drift.

---

## 3. Local Commands & Verification

```powershell
# Run real-data drift suite and persist history under artifacts/drift/
.\.venv\Scripts\python.exe scripts\mlops_drift.py run-suite

# Inspect drift history
.\.venv\Scripts\python.exe scripts\mlops_drift.py history --limit 20

# Run synthetic + real-data drift tests
.\.venv\Scripts\pytest.exe tests/test_m11_6_drift.py -v
```

**Test Results:** `4/4` passed in `tests/test_m11_6_drift.py`:
- `test_synthetic_stable_vs_shifted_numerical_and_categorical` — Confirms stable numerical/categorical distributions stay `STABLE`, shifted distributions trigger `SIGNIFICANT_SHIFT` + `unseen_categories`, and `distribution_shift_detected = True` never sets `model_degradation_proven = True` without ground truth.
- `test_small_sample_and_large_n_practical_effect_guards` — Confirms `n < 30` yields `INSUFFICIENT_DATA` and tiny mean shift (`0.02` at `n = 15,000`) stays `STABLE` despite tiny KS p-value.
- `test_concept_drift_requires_ground_truth_and_detects_real_degradation` — Confirms missing ground truth yields `GROUND_TRUTH_UNAVAILABLE`, stable errors yield `STABLE`, and injected bias/noise degradation yields `CONCEPT_DRIFT_DETECTED` (`model_degradation_proven = True`).
- `test_real_project_drift_suite_and_history_persistence` — Verifies the 4 real-project reports and SQLite/JSON persistence.

---

## 4. Known Limitations

- Hourly environmental and transit series are temporally autocorrelated; KS p-values assume i.i.d. samples and must always be interpreted alongside the practical effect-size gates (`PSI`, `Wasserstein`, `TVD`).
- Concept drift cannot be evaluated for NYC MTA or Kolkata weather windows where paired live ground truth is absent; the system reports `GROUND_TRUTH_UNAVAILABLE` rather than inferring degradation.
- Drift history under `artifacts/drift/` is local runtime state and must not be committed to Git.
