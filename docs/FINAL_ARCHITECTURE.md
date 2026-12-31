# UrbanPulse AI — Final System Architecture (Modules 1–11)

This document provides a concise architectural overview of the complete UrbanPulse AI platform for technical reviewers and recruiters.

---

## 1. End-to-End Platform Architecture

```mermaid
flowchart TB
    subgraph SRC["1. Verified Public Data Sources"]
        S_ERA5["Open-Meteo ERA5<br/>Kolkata Weather (2024 + Jan 2025)<br/>NYC Weather (8,759 UTC h)"]
        S_AQ["ECMWF CAMS + OpenAQ v3<br/>Kolkata AQ (52,303 obs · 13 active stations)"]
        S_GEO["Copernicus GLO-30 DEM · DataMeet 141 Wards<br/>Geofabrik OSM Roads (33,881 segments)"]
        S_BENCH["Benchmark Cities (Explicitly Segregated)<br/>METR-LA Traffic (7.09M rows) · NYC MTA Transit (3.68M rows)<br/>Kolkata GTFS Static (733 stops, 0 ridership)"]
    end

    subgraph ENG["2. Modular Python Core (src/urbanpulse/)"]
        M1["M1–M2: Ingestion, Geospatial, H3 v4, DuckDB & EDI"]
        M36["M3–M6: Traffic · Kolkata AQ · Flood Index · Road Exposure"]
        M79["M7–M9: Transit Forecasting · Saabas XAI · What-If Scenarios"]
        M10["M10: Grounded AI Assistant<br/>TF-IDF/BM25 RAG · Deterministic Router · 14 Read-Only Tools"]
        M11["M11: MLOps Core<br/>Experiment Tracker · SHA-256 Registry · 8-Stage Pipelines<br/>DQ/MP Monitoring · Statistical+Practical Drift Engine"]
    end

    subgraph STORE["3. Local Analytical Warehouse & Artifacts (~820 MB)"]
        DB["DuckDB Warehouse (urbanpulse.duckdb · 61 objects)<br/>Read-Only API Queries · NULL-Preserving Views"]
        ART["Immutable Parquet + 108 .joblib Models (111/111 SHA-256)"]
    end

    subgraph API["4. Hardened FastAPI Backend (backend/app/)"]
        SEC["Security & Observability Middleware<br/>X-Request-ID · JSON Secret-Redacting Logs · Rate/Size Limits<br/>X-Admin-API-Key (Fail-Closed Prod) · /docs Disabled in Prod"]
        RT["13 Routers · 97 Route-Method Pairs<br/>/api/v1/health (Liveness) · /api/v1/ready (Readiness)"]
    end

    subgraph UI["5. React 18 + TypeScript 5 Command Centre (14 Pages)"]
        FE["Vite 5 · Tailwind CSS · Recharts · Leaflet<br/>Overview · EDI · Geospatial · Weather · AQ · Traffic<br/>AQ Forecast · Flood · Accidents · Transit+XAI · Scenarios · Assistant"]
    end

    subgraph OPS["6. CI/CD & Container Deployment (M11.7–M11.8)"]
        CI["GitHub Actions (ci.yml + manual release-validation.yml)"]
        DK["Dockerfile.backend + Dockerfile.frontend (Nginx) + docker-compose.prod.yml"]
    end

    SRC --> ENG --> STORE
    STORE -->|"Read-Only SQL & Verified Load"| API
    API -->|"JSON / GeoJSON"| UI
    OPS -.->|"Quality Gates & Packaging"| API
    OPS -.->|"Quality Gates & Packaging"| UI
```

---

## 2. Core Architectural Design Principles

1. **Epistemic Provenance First:** Every observation, forecast, and assistant answer carries explicit provenance (`REAL_OBSERVED`, `HISTORICAL`, `MODEL_PREDICTED`, `RULE_BASED_INDEX`, `MODEL_BASED_SENSITIVITY_ESTIMATE`, `BENCHMARK_CITY`).
2. **Honest `NULL` Semantics:** Unavailable datasets (Kolkata accident coordinates, observed flood extents, OSM waterways, Kolkata transit ridership, and NYC's collapsed DST hour `2026-11-01T05:00Z`) are preserved as explicit `NULL`s or `GROUND_TRUTH_UNAVAILABLE` — never filled with zeros or synthetic labels.
3. **CPU-First, Zero-Cost Reproducibility:** Runs end-to-end on standard CPU hardware (Windows 11 or Linux) without GPU or mandatory paid API keys (`URBANPULSE_LLM_PROVIDER=deterministic` by default).
4. **Separation of Concerns:**
   - `src/urbanpulse/` — Pure analytical, geospatial, ML, XAI, simulation, assistant, and MLOps packages.
   - `backend/app/` — Thin FastAPI routers, Pydantic schemas, read-only DuckDB access, security middleware, and cached service wrappers.
   - `frontend/src/` — Typed React 18 SPA consuming versioned `/api/v1/*` contracts.
5. **Production-Safe Packaging:** Containers mount persistent `data/` and `artifacts/` read-only (`:ro`), run as non-root (`urbanpulse`), disable interactive OpenAPI docs in production, and verify model SHA-256 checksums before `joblib.load()`.
