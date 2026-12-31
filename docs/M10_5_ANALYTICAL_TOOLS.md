# UrbanPulse AI — M10.5 Structured Urban Analytics Tool Layer

**Document Status:** Complete & Independently Tested (Tool Layer Only — No LLM Orchestration, FastAPI Routes, or React UI Implemented Yet)  
**Date:** 2026-12-30  
**Repository:** `BankaiBash/UrbanPulse-AI`  
**Branch:** `main`  
**Baseline Commit:** `807141b`  
**Upstream Specs:** `docs/M10_1_FEASIBILITY_REPORT.md`, `docs/M10_2_SYSTEM_SPECIFICATION.md`, `docs/M10_2_ARCHITECTURE.md`

---

## 1. Architecture & Security Boundary

M10.5 implements a **controlled, typed, read-only analytical tool layer** under `src/urbanpulse/assistant/` allowing downstream assistant orchestration to query real UrbanPulse M1–M9 data and verified models **without unrestricted SQL or autonomous database access**.

Core guarantees:
1. **Strict Input Contracts:** Every tool exposes a strict Pydantic v2 input model (`extra="forbid"`, whitespace stripping, ISO `YYYY-MM-DD` date validation, date-order checks, safe entity-ID regex, and explicit `Literal` allowlists).
2. **Parameterized Read-Only DuckDB Queries (`warehouse_queries.py`):** Always opens DuckDB with `read_only=True`, enforces `SET TimeZone = 'UTC'`, validates views against `APPROVED_WAREHOUSE_VIEWS`, blocks `DENYLISTED_WAREHOUSE_VIEWS`, and binds all filter values via `?` placeholders (zero user-interpolated SQL identifiers).
3. **Reuse of Existing M1–M9 Services:** Wraps all 8 `backend/app/services/*` modules directly in-process, preserving SHA-256 model integrity checks and existing domain validation without duplicating business logic.
4. **No Silent Substitution:** Requests for unsupported or unavailable datasets (`city="kolkata"` transit demand forecast, `dataset_id="pems_bay"`) return explicit `UNSUPPORTED` or `UNAVAILABLE` statuses — never NYC or METR-LA substitutes.
5. **Execution Guardrails (`ToolExecutor`):** Enforces `timeout_seconds` (default `10.0 s`), `max_calls_per_turn` (default `3`), compact payload truncation (`<= 25` list items), and full exception isolation (sanitizing local OS paths from error messages).
6. **Zero Raw SQL Exposure:** No `execute_sql` or arbitrary code-execution tool exists in `AnalyticalToolRegistry`.

---

## 2. Files Created / Updated

| Path | Role |
| --- | --- |
| `src/urbanpulse/assistant/tool_schemas.py` | `ToolStatus`, `ToolExecutionConfig`, `ToolSpec`, `ToolCallRequest`, `ToolResult`, and `14` strict Pydantic v2 input models |
| `src/urbanpulse/assistant/warehouse_queries.py` | `APPROVED_WAREHOUSE_VIEWS`, `DENYLISTED_WAREHOUSE_VIEWS`, `validate_approved_view()`, `query_dataset_freshness_summary()`, and parameterized `query_time_series_summary()` |
| `src/urbanpulse/assistant/tools.py` | `AnalyticalToolRegistry`, `ToolExecutor` (timeout, batch cap, crash isolation), and `build_default_tool_registry()` registering all `14` read-only tools |
| `src/urbanpulse/assistant/__init__.py` | Exported M10.5 public symbols alongside M10.3 and M10.4 |
| `tests/test_m10_5_analytical_tools.py` | `5` independent unit & live integration tests covering all `14` tools, SQL-injection guards, anti-substitution, timeouts, crash isolation, batch caps, and missing DB handling |
| `docs/M10_5_ANALYTICAL_TOOLS.md` | This reference document |

---

## 3. Supported Tool Reference (`14` Read-Only Tools)

| # | Tool Name | Domain | City Scope | Backing Source / Service | Units | Provenance Badges | Key Limitations / Freshness |
| ---: | --- | --- | --- | --- | --- | --- | --- |
| 1 | `dataset_availability` | `metadata` | `all`, `kolkata`, `nyc`, `la` | `warehouse_queries.query_dataset_freshness_summary` | counts | `SYSTEM_METADATA` | Exact row counts & UTC bounds; no live feeds |
| 2 | `time_series_summary` | `time_series` | `kolkata`, `nyc`, `la` | `warehouse_queries.query_time_series_summary` | `°C`, `µg/m³`, `mph`, `entries/hour`, etc. | `REAL_OBSERVED`, `MODEL_PREDICTED`, `HISTORICAL_BACKTEST` | Parameterized stats; `NULL`s preserved honestly |
| 3 | `weather_eda_summary` | `weather_eda` | `kolkata` | `eda_service.get_univariate_analysis` | per variable | `MODEL_PREDICTED` | ERA5 reanalysis (`full_year_2024` / `pilot_jan_2025`) |
| 4 | `air_quality_analytics` | `air_quality` | `kolkata` | `aq_forecast_service` (overview, OpenAQ GT validation, evaluation) | `µg/m³` | `MODEL_PREDICTED`, `REAL_OBSERVED` | CAMS `~45 km` (Jan 2025); OpenAQ (Jan–Mar 2025); `21/24` adv. ML worse than baselines |
| 5 | `air_quality_forecast` | `air_quality_forecast` | `kolkata` | `aq_forecast_service.generate_forecast` | `µg/m³` | `MODEL_PREDICTED` | Persisted M4 CAMS `1h–12h` models; not live |
| 6 | `traffic_analytics` | `traffic` | `la` | `traffic_service` (overview + comparison) | `mph` | `HISTORICAL_BACKTEST` | LA METR-LA 2012 only (`pems_bay` → `UNAVAILABLE`) |
| 7 | `traffic_forecast` | `traffic_forecast` | `la` | `traffic_service.run_traffic_forecast` | `mph` | `HISTORICAL_BACKTEST`, `MODEL_PREDICTED` | LA 2012 `15/30/60 min` backtest only |
| 8 | `transit_analytics` | `transit` | `nyc`, `kolkata` | `transit_service` (`get_stations` / `get_kolkata_infrastructure`) | `entries/hour` (NYC) / `stops` (Kolkata) | `REAL_OBSERVED` (NYC) / `STATIC_INFRASTRUCTURE` (Kolkata) | Kolkata static GTFS/OSM only (`733` stops); NYC DST gap |
| 9 | `transit_demand_forecast` | `transit_forecast` | `nyc` | `transit_service.generate_forecast` (+ optional `explain_forecast`) | `entries/hour` | `MODEL_PREDICTED` | NYC `1h–24h` + M8 XAI (`city="kolkata"` → `UNSUPPORTED`) |
| 10 | `model_evaluation_summary` | `evaluation` | `kolkata`, `nyc`, `la` | `traffic_service` / `aq_forecast_service` / `transit_service` | domain units | `MODEL_PREDICTED`, `HISTORICAL_BACKTEST` | Frozen validation/test metrics |
| 11 | `flood_susceptibility` | `flood` | `kolkata` | `flood_service` (overview, wards, contributions) | `0–1 relative index` | `RULE_BASED_INDEX` | **`is_flood_probability=False`**; no flood labels/drainage |
| 12 | `road_exposure_analytics` | `road_exposure` | `kolkata` | `accidents_service` (overview, road network, wards) | `km` | `RULE_BASED_INDEX`, `STATIC_INFRASTRUCTURE` | **`CASE_B_RELATIVE_ROAD_RISK`**; `0` accident records |
| 13 | `scenario_catalog` | `scenarios` | `nyc`, `kolkata`, `la` | `scenarios_service.get_catalog` | metadata | `SYSTEM_METADATA` | Supported variables, empirical bounds, blocked scenarios |
| 14 | `scenario_simulation` | `scenarios` | `nyc`, `kolkata`, `la` | `scenarios_service.run_simulation` | domain units | `MODEL_BASED_SENSITIVITY_ESTIMATE` | Bounded non-causal counterfactual sensitivity estimate |

---

## 4. Explicitly Denylisted / Unsupported Operations

- **Empty legacy / blocked DuckDB views:** `air_quality_observations`, `air_quality_stations`, `kolkata_accident_observations`, `kolkata_waterways` (raise `DisallowedViewError`).
- **Unrestricted SQL or shell execution:** No SQL-execution tool is registered (`UNKNOWN_TOOL` / `ToolStatus.UNSUPPORTED`).
- **Cross-city silent substitution:**
  - `transit_demand_forecast(city="kolkata", ...)` → `ToolStatus.UNSUPPORTED` (`NO_KOLKATA_RIDERSHIP`).
  - `traffic_analytics(dataset_id="pems_bay")` / `traffic_forecast(dataset_id="pems_bay")` → `ToolStatus.UNAVAILABLE` (`PEMS_BAY_UNAVAILABLE`).
- **Flood probabilities & accident hotspots:** Explicitly flagged `is_flood_probability=False` and `case_a_accident_hotspots_available=False` (`accident_record_count=0`).

---

## 5. Error & Execution-Status Semantics

| `ToolStatus` | Trigger |
| --- | --- |
| `OK` | Validated call completed within timeout |
| `PARTIAL_DATA` | Partial results available (reserved for multi-slice orchestration) |
| `UNAVAILABLE` | Missing DuckDB file, missing dataset/artifact, `pems_bay`, or zero matching rows |
| `UNSUPPORTED` | Unknown tool (`execute_sql`), denylisted view, or `city="kolkata"` ridership forecast |
| `VALIDATION_ERROR` | Extra/invalid fields, bad dates, SQL-injection chars, unsupported metric, or `max_calls_per_turn` exceeded |
| `TIMEOUT` | Handler exceeded `ToolExecutionConfig.timeout_seconds` |
| `ERROR` | Unexpected exception caught and sanitized (zero path/traceback leakage) |

---

## 6. Verification Results & Limitations

- `pytest tests/test_m10_5_analytical_tools.py -v`: **`5 passed, 1 warning in 5.19s`** (all 14 live tools verified against the real warehouse and persisted models; pre-existing sklearn feature-name warning in M8 HGB).
- `ruff check src backend tests scripts/run_m10_3_knowledge_prep.py scripts/run_m10_4_retrieval_eval.py`: **`All checks passed!`**
- `mypy src backend`: **`Success: no issues found in 141 source files`** (after explicit `cities: list[str]` annotation in `tools.py`).
- `python -m pip check`: **`No broken requirements found.`**

### Known Limitations
1. Thread-based timeouts in Python (`ThreadPoolExecutor.future.result(timeout=...)`) return `ToolStatus.TIMEOUT` immediately to callers, though a blocking C-extension call inside a timed-out worker thread finishes asynchronously in the background.
2. Tool payload lists are recursively truncated to `max_items=25` for compact assistant consumption; full paginated datasets remain accessible via the existing FastAPI REST endpoints.
3. No NLU/intent router, LLM orchestration, FastAPI `/api/v1/assistant/*` endpoints, or React assistant UI are implemented yet (next M10 stages).
