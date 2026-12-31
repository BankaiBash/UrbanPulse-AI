# UrbanPulse AI — M10.3 Data and Knowledge Preparation Report

**Document Status:** Complete & Verified (Knowledge Preparation Layer Only — No Retrieval Engine, LLM, API, or UI Implemented Yet)  
**Date:** 2026-12-30  
**Repository:** `BankaiBash/UrbanPulse-AI`  
**Branch:** `main`  
**Baseline Commit:** `807141b`  
**Upstream Specs:** `docs/M10_1_FEASIBILITY_REPORT.md`, `docs/M10_2_SYSTEM_SPECIFICATION.md`, `docs/M10_2_ARCHITECTURE.md`

---

## 1. Objective & Scope

M10.3 implements a **controlled, deterministic, incremental, and secret-safe knowledge preparation pipeline** for the UrbanPulse AI Urban Intelligence Assistant (`src/urbanpulse/assistant/`).

- **Storage choice:** Local Parquet + JSON manifest inside the already-`.gitignore`-excluded `data/cache/assistant/` directory (`knowledge_documents.parquet`, `knowledge_chunks.parquet`, `knowledge_manifest.json`), matching existing M1–M9 project conventions. **Zero extra infrastructure** (no vector database server, no Docker container, no new Python dependencies).
- **Bulk structured data excluded:** Warehouse datasets (DuckDB / Parquet time series, road geometries, H3 grids, sensor observations) are intentionally NOT flattened into plain text. They remain accessible solely through typed analytical service interfaces.

---

## 2. Files Created

| Path | Role |
| --- | --- |
| `src/urbanpulse/assistant/__init__.py` | Public exports for the M10.3 knowledge preparation package |
| `src/urbanpulse/assistant/knowledge_schemas.py` | Pydantic v2 enums & models (`SourceType`, `DocType`, `IngestionStatus`, `KnowledgePrepConfig`, `KnowledgeDocument`, `KnowledgeChunk`, `KnowledgeManifest`, `KnowledgePrepReport`) |
| `src/urbanpulse/assistant/knowledge_catalog.py` | Fresh-clone-reproducible built-in platform catalog (`4` canonical Markdown entries covering capabilities, coverage/freshness, city isolation/epistemic rules, and model/API inventory) |
| `src/urbanpulse/assistant/knowledge_prep.py` | Controlled ingestion pipeline: allowlist/denylist, secret scanner, deterministic normalizer, heading-aware Markdown chunker, YAML/JSON metadata extractors, deduplication, incremental reconciliation, SHA-256 corpus fingerprinting, Parquet/JSON persistence, and `load_knowledge_store()` |
| `scripts/run_m10_3_knowledge_prep.py` | Reproducible CLI runner supporting `--fresh-clone-only`, `--full-rebuild`, `--output-dir`, and `--report-path` |
| `tests/test_m10_3_knowledge_prep.py` | `6` automated unit & integration tests covering real-repo ingestion, determinism, incremental lifecycle, deduplication, malformed/empty handling, security guards, chunker invariants, and path hygiene |
| `docs/M10_3_KNOWLEDGE_PREPARATION.md` | This report |

*(Generated local runtime artifacts under `data/cache/assistant/` and `artifacts/reports/assistant/` remain gitignored.)*

---

## 3. Controlled Sources & Exclusions

### 3.1 Allowlisted Sources

| Source Category | Path Pattern | Fresh-Clone Reproducible | Extraction Mode |
| --- | --- | --- | --- |
| `CAPABILITY_CATALOG` | `catalog/*.md` (in-code `knowledge_catalog.py`) | Yes | Direct canonical Markdown |
| `MARKDOWN_DOC` | `README.md`, `docs/*.md` | Yes | Normalized Markdown, heading-aware chunking |
| `CITY_CONFIG` | `configs/cities/*.yaml` | Yes | Safe `yaml.safe_load` → structured Markdown summary |
| `MODEL_METADATA` | `artifacts/models/**/*{model_registry,experiment_metadata,_config}.json` | No (gitignored local artifact) | Strict JSON object → bounded Markdown summary (`<= 25` list items, `<= 512 KB`) |
| `EVALUATION_REPORT` | `artifacts/models/**/*{evaluation,summary}.json`, `artifacts/reports/**/*.json` *(excluding `artifacts/reports/assistant/`)* | No (gitignored local artifact) | Strict JSON object → bounded Markdown summary (`<= 25` list items, `<= 512 KB`) |

### 3.2 Denylisted / Rejected Content

- `.env`, `.env.*` (except `.env.example`), `*.pem`, `*.key`, `*.secret`
- `.git/`, `.venv/`, `node_modules/`, `data/`, `logs/`, `tmp/`, `temp/`, `mlruns/`, `mlartifacts/`
- Binary/data extensions: `*.parquet`, `*.geoparquet`, `*.duckdb`, `*.sqlite`, `*.db`, `*.csv`, `*.tif`, `*.tiff`, `*.pbf`, `*.gpkg`, `*.shp`, `*.joblib`, `*.pkl`, `*.onnx`, `*.log`
- Absolute paths and `..` path traversal escaping the repository root
- Secret-pattern scanner rejecting private key blocks, `sk-...`, `ghp_...`, `AKIA...`, and non-placeholder env secret assignments (`OPENAQ_API_KEY`, `URBANPULSE_LLM_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`) while allowing documented placeholders
- Non-object JSON arrays (e.g., raw dataset preview dumps) and oversized JSON files (`> 512 KB`)

---

## 4. Preprocessing, Deduplication & Incremental Semantics

1. **Deterministic Normalization (`normalize_text`)**: Strips BOM, normalizes CRLF/CR → LF, applies Unicode NFC, removes ASCII control characters (except `\t` and `\n`), strips trailing line whitespace, and collapses `>= 3` blank lines to `2`.
2. **Section-Aware Markdown Chunking (`chunk_markdown`)**: Tracks `#`–`####` heading breadcrumbs, keeps fenced code blocks (` ``` ` / `~~~`) intact, targets `700` chars (`max 1,200` chars for prose), and splits oversized prose deterministically on paragraph/line/word boundaries.
3. **Metadata & Traceability**: Every document and chunk stores repo-relative POSIX `source_path`, `doc_id`, `chunk_id` (`{source_path}::c{index:03d}`), `source_type`, `doc_type`, `module`, `city_scope`, `version`, `content_sha256`, `chunk_sha256`, `revision`, and `fresh_clone_reproducible`.
4. **Exact Content Deduplication**: Identical normalized text across distinct paths keeps the lexicographically first path and marks later copies `DUPLICATE_SKIPPED` with `duplicate_of` pointing to the canonical path.
5. **Incremental Reconciliation**: When `incremental=True` and `chunker_version` matches, `UNCHANGED` docs reuse prior chunks directly, `UPDATED` docs increment `revision` and re-chunk, and deleted sources are marked `REMOVED` with their chunks purged.
6. **Corpus Fingerprint**: Deterministic `corpus_sha256` computed over sorted `(chunk_id, chunk_sha256)` pairs.

---

## 5. Verified Real-Repository Ingestion Results

Executed against the live UrbanPulse AI repository on `2026-12-30`:

| Run Mode | Candidates | Indexed Docs | Total Chunks | Status Counts | `corpus_sha256` |
| --- | ---: | ---: | ---: | --- | --- |
| **Full Local Rebuild** (`--full-rebuild`) | `154` | `150` | `1,712` | `INDEXED: 150`, `MALFORMED_SKIPPED: 4` | `d672971d42c61db4be08468426e609bbe2f0303746fd0ec719d5f5ab19501250` |
| **Incremental Re-Run** (default) | `154` | `150` | `1,712` | `UNCHANGED: 150`, `MALFORMED_SKIPPED: 4` | `d672971d42c61db4be08468426e609bbe2f0303746fd0ec719d5f5ab19501250` |
| **Fresh-Clone-Only** (`--fresh-clone-only --full-rebuild`) | `105` | `105` | `1,343` | `INDEXED: 105` | `9b352e860b8ff99ba1109f3c8d572c1bf9ca83ed64d28d540a5ab132834b859a` |

### Breakdown of Full Local Indexed Sources (`150` docs)
- `CAPABILITY_CATALOG`: `4`
- `CITY_CONFIG`: `2` (`configs/cities/kolkata.yaml`, `configs/cities/los_angeles.yaml`)
- `MARKDOWN_DOC`: `99` (`README.md` + `98` `docs/*.md` files on disk)
- `MODEL_METADATA`: `6`
- `EVALUATION_REPORT`: `39`

### Persisted Store Sizes (`data/cache/assistant/`, gitignored)
- `knowledge_chunks.parquet`: `703,872` bytes (~`687 KB`)
- `knowledge_documents.parquet`: `33,335` bytes (~`32.6 KB`)
- `knowledge_manifest.json`: `103,123` bytes (~`100.7 KB`)

### Correctly Skipped Non-Object JSON Previews (`4` `MALFORMED_SKIPPED`)
- `artifacts/reports/pipelines/kolkata_air_quality_cams/processed_preview.json` (`parse_error:ValueError`)
- `artifacts/reports/pipelines/kolkata_air_quality_cams/raw_preview.json` (`parse_error:ValueError`)
- `artifacts/reports/pipelines/kolkata_weather_hourly/processed_preview.json` (`parse_error:ValueError`)
- `artifacts/reports/pipelines/kolkata_weather_hourly/raw_preview.json` (`parse_error:ValueError`)

These four files are raw JSON-array dataset previews rather than metadata/evaluation objects; skipping them enforces the policy against indexing raw dataset rows as plain text.

### Verified Representative Metadata Samples
- `README.md` — `doc_type=readme`, `module=platform`, `city_scope=kolkata`, `chunks=92`, `fresh_clone_reproducible=True`
- `configs/cities/kolkata.yaml` — `doc_type=city_config`, `module=platform`, `city_scope=kolkata`, `chunks=4`, `fresh_clone_reproducible=True`
- `docs/M7_2_DST_RESOLUTION.md` — `doc_type=guide`, `module=M7`, `city_scope=platform`, `chunks=5`, `fresh_clone_reproducible=True`
- `docs/M10_2_ARCHITECTURE.md` — `doc_type=architecture`, `module=M10`, `city_scope=platform`, `chunks=26`, `fresh_clone_reproducible=True`
- `artifacts/models/transit/model_registry.json` — `doc_type=model_registry`, `module=M7`, `city_scope=platform`, `chunks=5`, `fresh_clone_reproducible=False`

*(All verified invariants passed: `no_secrets_ingested=true`, `no_raw_datasets_ingested=true`, `repo_relative_paths_only=true`, `SECRET_REJECTED=0`.)*

---

## 6. Reproducible Windows PowerShell Commands

```powershell
# Fresh-clone reproducible core knowledge store (no local artifacts/ needed)
.\.venv\Scripts\python.exe scripts/run_m10_3_knowledge_prep.py --fresh-clone-only --full-rebuild

# Full local build including gitignored model registries & evaluation JSON reports
.\.venv\Scripts\python.exe scripts/run_m10_3_knowledge_prep.py --full-rebuild

# Incremental update after adding/editing/removing docs
.\.venv\Scripts\python.exe scripts/run_m10_3_knowledge_prep.py
```

---

## 7. Known Limitations

1. **Retrieval & Assistant Query Engine Not Yet Implemented:** M10.3 prepares and stores normalized chunks and provenance manifests only; TF-IDF indexing, NLU, intent/policy routing, tool execution, LLM providers, and evidence validation belong to subsequent M10 stages.
2. **Heuristic Metadata Tagging:** `city_scope` and `module` inference for Markdown documents uses path and header/sample heuristics (e.g., `docs/M7_2_DST_RESOLUTION.md` tags `module=M7`, `city_scope=platform` when both NYC and ERA5 terms or general rules appear). Downstream retrieval must treat `city_scope` as an advisory filter alongside hard policy gates in `intent.py`.
3. **Local Artifact Availability:** On a fresh Git clone, the `45` gitignored JSON artifacts under `artifacts/` are absent; running `--fresh-clone-only` cleanly reproduces the `105`-document core store (`1,343` chunks).
4. **JSON Truncation:** Lists inside metadata/evaluation JSON summaries are capped at `max_json_list_items=25` to keep chunks compact and prevent dumping large numeric arrays into text.
5. **Regex-Based Secret Screening:** The content scanner catches common private-key/API-token patterns and non-placeholder env assignments; it is a defense-in-depth safeguard, not a substitute for keeping `.env` and credentials out of `docs/`.

---

## 8. Verification Summary

- `pytest tests/test_m10_3_knowledge_prep.py -v`: `6 passed in 7.64s`
- `ruff check src backend tests scripts/run_m10_3_knowledge_prep.py`: `All checks passed!`
- `mypy src backend`: `Success: no issues found in 135 source files`
- `python -m pip check`: `No broken requirements found.`
- Full `pytest -q`: `253 passed, 15 warnings in 154.73s (0:02:34)` (all `247` M1–M9 tests + `6` new M10.3 tests; warnings are pre-existing upstream Starlette/sklearn/pandas warnings).
