# Module 6.5 — Hotspot Evaluation and Explainability

**Module:** `src/urbanpulse/accidents/evaluation.py`  
**CLI Entry Point:** `scripts/run_m6_5_accident_evaluation.py`  
**Evaluation Report:** `artifacts/reports/accidents/m6_5_evaluation_report.json`  
**Diagnostic Visualization:** `artifacts/reports/accidents/figures/kolkata_m6_5_evaluation_diagnostics.svg`

---

## 1. Independent Evaluation Summary (Kolkata `CASE_C_INSUFFICIENT_DATA`)

1. **Warehouse Integrity & `NULL` Semantics Verified**:
   - `kolkata_accident_observations`: `0` rows (`UNAVAILABLE`).
   - `kolkata_accident_modelling_wards`: `141` rows, `hotspot_z_score` = `100% NULL` (`141/141`), `relative_road_risk_index` = `100% NULL` (`141/141`).
   - `kolkata_accident_modelling_h3_res8`: `1,365` rows, `hotspot_z_score` = `100% NULL` (`1,365/1,365`).
2. **Historical Hotspot Evaluation (`CASE A`)**: `UNAVAILABLE` (`0` crash observations).
3. **Relative Road-Risk Sensitivity (`CASE B`)**: `UNAVAILABLE` (`0` OSM road rows).
4. **Supervised Model Evaluation**: `NOT_APPLICABLE_NO_LABELS` — zero valid accident labels exist, so precision, recall, F1, ROC-AUC, and PR-AUC cannot be computed or fabricated.

---

## 2. Implemented Evaluation & Explainability Methods (Verified via Unit Tests)

- **Multiple-Testing Correction (`apply_benjamini_hochberg_fdr`)**: Controls False Discovery Rate ($\alpha = 0.05$) across zone-level Getis-Ord $G_i^*$ $p$-values.
- **Aggregation Conservation (`evaluate_hotspot_outputs`)**: Verifies total point count equals summed zone counts.
- **Weight Sensitivity (`evaluate_road_risk_sensitivity`)**: Computes Spearman rank correlation ($\rho$) across alternative factor weights (`equal_weights`, `intersection_heavy`) and enforces non-probability disclaimers.

---

## 3. Reproducible Execution

```powershell
.\.venv\Scripts\python.exe scripts\run_m6_5_accident_evaluation.py
```
