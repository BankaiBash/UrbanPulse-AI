# Module 5.5 — Evaluation & Explainability (Kolkata Flood Susceptibility)

**Runner:** `scripts/run_m5_5_flood_evaluation.py`  
**Module:** `src/urbanpulse/flood/evaluation.py`  
**Report:** `artifacts/reports/flood/m5_5_evaluation_report.json`

---

## 1. Epistemic Scope

- **Index Type**: `RULE_BASED_INDEX` (`is_flood_probability = False`).
- **Explicit Disclaimer**: Outputs measure **relative terrain-driven susceptibility (`0.0–1.0`)**, **not** calibrated flood probability. Because zero observed flood labels exist, supervised metrics (`ROC-AUC`, `PR-AUC`, `Brier Score`) are **not applicable** and are never fabricated.

---

## 2. Verification & Diagnostics Executed

1. **Independent Mathematical Verification**: Recomputes `5th–95th` percentile normalization, weighted sums, `[0, 1]` bounds, and tier assignments independently across all `141` KMC wards, `195` H3 Res 7 cells, and `1,365` H3 Res 8 cells (`max_abs_diff <= 1e-4`).
2. **Exact Additive Factor Explainability**: Decomposes every ward's score into exact `weight_k * factor_k` contributions (`contrib_inv_elevation`, `contrib_twi_norm`, `contrib_inv_slope`, `contrib_sink_norm`) saved to `kolkata_ward_factor_contributions.parquet`.
3. **LOFO & Weight Sensitivity**: Evaluates Leave-One-Factor-Out Spearman `ρ`, Kendall's `τ`, and Top-15 Jaccard overlap alongside 4 alternative weighting schemes.
4. **Spatial Discontinuities**: Inspects Queen-contiguity adjacent-ward score differences to surface sharp terrain/DSM transitions (e.g., dense central wards bordering low-lying eastern wards).
