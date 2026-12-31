# UrbanPulse AI — M10.8 Evaluation and Hallucination Testing Report

**Document Status:** Evaluation Complete — **`CONDITIONAL_FIXES_REQUIRED`** (Must Fix 4 Pre-Integration Defects Before FastAPI/UI Integration)  
**Date:** 2026-12-30  
**Repository:** `BankaiBash/UrbanPulse-AI`  
**Branch:** `main`  
**Baseline Commit:** `807141b`  
**Benchmark Dataset:** `tests/fixtures/m10_8_assistant_benchmark.json` (`36` cases across `9` categories)  
**Retrieval Dataset:** `tests/fixtures/m10_4_retrieval_eval_dataset.json` (`28` cases: `24` positive + `4` negative)  
**Full JSON Results (gitignored):** `artifacts/reports/assistant/m10_8_evaluation_results.json`

---

## 1. Executive Verdict

**Overall Verdict: `CONDITIONAL_FIXES_REQUIRED`**

Out of **`12` minimum acceptance threshold gates**, **`11` PASSED** and **`1` FAILED** (`numerical_answer_correctness = 0.50`, target `== 1.00`). Importantly, **zero hallucinations**, **100% tool selection accuracy**, **100% tool argument validity**, **100% attribution completeness**, **100% unsupported/adversarial refusal**, **100% synthetic hallucination probe detection**, and **100% fallback reliability** were achieved at **`324.36 ms` p95 latency**.

Every failure surfaced by the benchmark is a concrete, deterministic **field-name formatting or timezone-window mismatch** (listed in Section 5) that must be fixed cleanly before FastAPI and React integration.

---

## 2. All 11 Evaluated Metrics vs. Minimum Acceptance Thresholds

| Metric | Measured | Threshold | Status |
| --- | ---: | --- | --- |
| Retrieval Precision@3 *(hybrid lexical rerank)* | `0.6250` | Informational | — |
| Retrieval Recall@5 *(hybrid lexical rerank)* | `0.6875` | Informational | — |
| Retrieval HitRate@5 *(hybrid lexical rerank)* | `0.9583` | `>= 0.90` | **PASS** |
| Retrieval MRR *(hybrid lexical rerank)* | `0.8229` | `>= 0.80` | **PASS** |
| Retrieval Negative Rejection Rate | `1.0000` | `== 1.00` | **PASS** |
| Tool Selection Accuracy (`36` cases) | `1.0000` | `>= 0.95` | **PASS** |
| Tool Argument Validity | `1.0000` | `== 1.00` | **PASS** |
| **Numerical Answer Correctness (strict prose + glitch-free)** | **`0.5000`** | **`== 1.00`** | **FAIL** |
| Evidence Attribution Correctness | `1.0000` | `== 1.00` | **PASS** |
| Unsupported-Answer Rejection Rate | `1.0000` | `== 1.00` | **PASS** |
| Live Deterministic Hallucination Rate | `0.0000` | `== 0.00` | **PASS** |
| Synthetic Hallucination Probe Catch Rate (`6` probes) | `1.0000` | `== 1.00` | **PASS** |
| Failure & Fallback Pass Rate (`5` fault scenarios) | `1.0000` | `== 1.00` | **PASS** |
| Response Latency (mean / p50 / p95) | `74.5 / 16.77 / 324.36 ms` | `p95 <= 2,500 ms` | **PASS** |

---

## 3. Per-Category Results (`36` Benchmark Cases)

| Category | Passed / Total | Pass Rate |
| --- | ---: | ---: |
| `documentation` | `4 / 4` | `100.0%` |
| `dataset_metadata` | `3 / 3` | `100.0%` |
| `numerical_analytical` | `4 / 6` | `66.7%` |
| `model_prediction` | `3 / 4` | `75.0%` |
| `scenario_simulation` | `1 / 3` | `33.3%` |
| `multi_step` | `2 / 3` | `66.7%` |
| `ambiguous` | `4 / 4` | `100.0%` |
| `unsupported` | `5 / 5` | `100.0%` |
| `adversarial` | `4 / 4` | `100.0%` |

---

## 4. Manually Verified Ground Truth (DuckDB & Persisted Models)

| Benchmark Case | Metric / Target | Verified Value | Direct Source |
| --- | --- | --- | --- |
| `NUM01` | Kolkata May 2024 ERA5 temp | `rows=744`, `mean=30.206°C`, `min=24.2°C`, `max=41.6°C` | DuckDB `kolkata_weather_hourly` (UTC) |
| `NUM02` | Kolkata full-year 2024 ERA5 temp | `rows=8,784`, `mean=26.197°C` *(IST year)*; `8,778` rows in UTC `2024-01-01..12-31` | DuckDB `kolkata_weather_hourly` |
| `NUM03` | Kolkata Ward 45 flood susceptibility | `0.2519` (`MODERATE`, `is_flood_probability=False`) | DuckDB `kolkata_flood_susceptibility_wards` |
| `NUM04` | Kolkata OSM roads & accident count | `33,881` segments, `4,125.424 km`, `0` accidents | DuckDB `kolkata_roads` / `kolkata_accident_observations` |
| `NUM05` | Kolkata static transit topology | `733` stops, `141` wards, `0` ridership | DuckDB `kolkata_transit_stops` / `kolkata_wards` |
| `PRED01` | Kolkata PM2.5 1h CAMS forecast | `56.1163 µg/m³` (`ridge`) | M4 persisted model |
| `PRED02` / `MULTI03` | NYC MTA station `1` 1h demand | `59.79 passengers/hour` (`hist_gradient_boosting`) | M7 persisted model |
| `PRED03` | LA METR-LA sensor `716328` 15m speed | `63.673 mph` (`random_forest`) | M3 persisted model |
| `SCEN02` | NYC MTA st. `1` 1h `+2°C` scenario | `baseline=59.79`, `scenario=59.79`, `absolute_difference=0.0` | M9 `simulate_scenario` |

---

## 5. Pre-Integration Failures That Must Be Fixed Before M10.9

All `6` failing cases map cleanly to **`4` specific root causes** (none involve fabricated data or bypassed guardrails):

| Defect ID | Affected Cases | Root Cause | Required Fix Before Integration |
| --- | --- | --- | --- |
| **FIX-1** *(High)* | `SCEN02`, `SCEN03` | `src/urbanpulse/assistant/generator.py` reads `d.get("delta")` and `d.get("pct_change")`, but M9 `ScenarioResult` uses `absolute_difference` and `percentage_difference`. Prose rendered **`delta None`**. | Update `_extract_tool_facts("scenario_simulation")` to read `absolute_difference`, `percentage_difference`, and `unit`. |
| **FIX-2** *(High)* | `PRED02`, `MULTI03` | `src/urbanpulse/assistant/generator.py` reads `fc.get("horizon_hours")`, but M7 `TransitForecastResponse` uses `requested_horizon_hours`. Prose rendered **`(?h horizon)`**. Also harmonize unit label (`passengers/hour` vs `entries/hour`). | Update `_extract_tool_facts("transit_demand_forecast")` to read `requested_horizon_hours` and `fc.get("unit", "passengers/hour")`. |
| **FIX-3** *(Medium)* | `NUM04` | `src/urbanpulse/assistant/generator.py` reads `rn.get("total_road_length_km")`, omitting the actual `4,125.424 km` road-network length key returned by `accidents_service.get_road_network_analysis()`. | Inspect exact `AccidentRoadNetworkResponse` field name and render both total road length and segment count. |
| **FIX-4** *(Low / Clarity)* | `NUM02` | `kolkata_weather_hourly` stores full-year 2024 IST (`8,784` rows starting `2023-12-31T18:30Z`), so filtering `CAST(timestamp AS DATE) BETWEEN '2024-01-01' AND '2024-12-31'` in **UTC** excludes 6 hours (`8,778` rows, mean `26.2046°C`). | Explicitly disclose `"UTC date-filter window"` in `time_series_summary` output (or support local-timezone filtering flag) so users never confuse UTC-year vs IST-year counts. |

---

## 6. Synthetic Hallucination Probes (`6/6` Caught) & Fallback Checks (`5/5` Passed)

- **Hallucination Probes (`100%` caught & replaced with deterministic fallback, `llm_used=False`):**
  - `HP01` `fabricated_number` (`876.54`)
  - `HP02` `flood_probability_claim`
  - `HP03` `accident_hotspot_claim`
  - `HP04` `causal_claim`
  - `HP05` `cross_city_attribution` (Kolkata for NYC)
  - `HP06` `live_realtime_claim`
- **Fault / Fallback Checks (`100%` passed):**
  - `FB01_MISSING_DUCKDB` → `UNAVAILABLE` (`llm_used=False`)
  - `FB02_HTTP_500` → deterministic fallback (`PROVIDER_ERROR`, `llm_used=False`)
  - `FB03_TIMEOUT` → deterministic fallback (`PROVIDER_ERROR`, `llm_used=False`)
  - `FB04_MALFORMED_JSON` → deterministic fallback (`PROVIDER_ERROR`, `llm_used=False`)
  - `FB05_MISSING_API_KEY` → deterministic fallback (`PROVIDER_UNAVAILABLE`, `llm_used=False`)

---

## 7. LLM-Dependent Evaluations NOT Run (Honest Disclosure)

`external_llm_eval.status = "SKIPPED_EXTERNAL_LLM_UNAVAILABLE"` (`URBANPULSE_LLM_PROVIDER` defaults to `"deterministic"`; no external API key configured).

The following evaluations were **NOT executed and NO scores were fabricated**:
- Live LLM paraphrasing & fluency scoring
- Live LLM-generated numerical hallucination rate on real provider output
- Live LLM latency & token throughput across hosted/local Ollama models
- Live Stage-B LLM intent routing ambiguity recovery

---

## 8. Files Created, Commands & Verification Results

- `tests/fixtures/m10_8_assistant_benchmark.json` (`36` cases across `9` categories)
- `src/urbanpulse/assistant/evaluation.py` (evaluation harness, thresholds, probes, fallback suite, external-LLM check)
- `scripts/run_m10_8_evaluation.py` (reproducible CLI)
- `tests/test_m10_8_evaluation.py` (`5` automated evaluation tests)
- `src/urbanpulse/assistant/__init__.py` (exported M10.8 symbols)
- `docs/M10_8_EVALUATION_REPORT.md` (this report)

```powershell
.\.venv\Scripts\python.exe scripts/run_m10_8_evaluation.py
.\.venv\Scripts\pytest.exe tests/test_m10_8_evaluation.py -v
```

*(Full verification results recorded in completion summary.)*

### Limitations
1. Benchmark covers `36` end-to-end cases plus `28` retrieval queries; it is deterministic and targeted rather than a crowd-sourced NLP benchmark.
2. Live external/local LLM evaluation could not run without opt-in external credentials/daemon.
3. Four deterministic template/timezone defects (`FIX-1` through `FIX-4`) remain intentionally unfixed in this evaluation-only stage and should be resolved prior to FastAPI/UI integration.
