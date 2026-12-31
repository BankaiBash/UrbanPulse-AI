"""Deterministic built-in knowledge catalog entries reproducible from a fresh clone."""

from __future__ import annotations

from dataclasses import dataclass

from urbanpulse.assistant.knowledge_schemas import DocType, SourceType


@dataclass(frozen=True)
class CatalogEntry:
    """In-code canonical knowledge entry anchored to verified M10.1/M10.2 truth."""

    source_path: str
    title: str
    module: str
    city_scope: str
    doc_type: DocType
    source_type: SourceType
    content: str


_SUPPORTED_CAPABILITIES_MD = """# UrbanPulse AI — Supported Analytical Capabilities & Refusal Taxonomy

## Supported Capabilities
- **Kolkata Historical Weather EDA (M1–M2)**: Hourly ERA5 reanalysis statistics (`kolkata_weather_hourly`, 2024 full-year IST, `8,784` rows) and Jan 2025 pilot (`v_weather_observations`, `5,760` rows). Provenance: `MODEL_PREDICTED`.
- **Kolkata Air Quality Observations & Validation (M4.9)**: OpenAQ v3 ground-truth measurements (`v_air_quality_observations`, `52,303` rows, `17` stations, `164` sensors) and OpenAQ-vs-CAMS matched validation (`kolkata_m4_9_ground_truth_matched`, `51,606` pairs, `13` stations × `6` pollutants).
- **Kolkata Static Transit Topology (M7 Track B)**: `733` GTFS/OSM stops across `141` KMC wards (`kolkata_transit_stops`, `kolkata_transit_ward_summary`). Zero observed ridership.
- **NYC MTA Transit Demand Forecasting & Explainability (M7 Track A & M8)**: Hourly ridership (`nyc_mta_hourly_ridership`, `3,679,805` rows, `386`-station cohort), `1h–24h` demand forecasts, and exact/approximate local & global XAI attributions. Strictly NYC benchmark.
- **Platform Documentation & Operational Metadata**: Searchable index over project docs, module reports, API contracts, city configs, and registered pipeline/dataset status.

## Limited Capabilities (Mandatory Caveats)
- **Kolkata CAMS Air Quality Forecasting (M4)**: `72` models across `6` pollutants (`PM2.5, PM10, NO2, SO2, CO, O3`) × `1h, 3h, 6h, 12h`. Coarse `~45 km` CAMS reanalysis (Jan 2025); `21/24` advanced ML tasks underperformed simple baselines.
- **Kolkata Flood Susceptibility Index (M5)**: Static `RULE_BASED_INDEX` over `141` wards, `195` H3-r7 cells, and `1,365` H3-r8 cells. `is_flood_probability=False`; no historical flood labels, drainage, waterways, or land cover.
- **Kolkata Structural Road Exposure (M6)**: `CASE_B_RELATIVE_ROAD_RISK` derived from `33,881` OSM road segments (`4,125.424 km`). Zero geocoded crash records (`CASE_A` blocked).
- **What-If Scenario Simulation (M9)**: Bounded weather sensitivity estimates (`MODEL_BASED_SENSITIVITY_ESTIMATE`) for NYC MTA (primary) and Kolkata AQ (secondary). Non-causal and constrained to empirical training quantiles.
- **Los Angeles METR-LA Traffic Backtests (M3)**: `207` highway loop sensors, `7,091,820` 5-min speed records (Mar–Jun 2012, mph), `15/30/60 min` historical backtests. Zero weather inputs; strictly non-Kolkata.

## Blocked & Unsupported Refusal Codes
- `NO_KOLKATA_RIDERSHIP`: Kolkata transit ridership prediction or XAI (static topology only).
- `BLOCKED_ACCIDENT_HOTSPOTS`: Kolkata crash counts, casualties, severity, or accident hotspots (`0` records).
- `BLOCKED_FLOOD_PROBABILITY`: Flood probability, inundation depth, or date-specific flood forecasts.
- `NO_LIVE_REALTIME_DATA`: Live/real-time "right now" feeds beyond historical archives.
- `UNSUPPORTED_CITY_DOMAIN`: Kolkata traffic speed forecasts, NYC/LA flood or road-exposure queries, or unknown cities.
- `PEMS_BAY_UNAVAILABLE`: PEMS-BAY traffic benchmark dataset is unavailable.
- `CAUSAL_CLAIM_UNSUPPORTED`: Causal policy claims from M8 feature attributions or M9 sensitivity estimates.
- `OUT_OF_PLATFORM_SCOPE`: General trivia, arbitrary SQL execution, shell commands, or environment inspection.
"""

_DATASET_COVERAGE_MD = """# UrbanPulse AI — Dataset Coverage, Freshness & Warehouse Schema Notes

## Canonical Analytical Views (Read-Only)
- `kolkata_weather_hourly`: Kolkata ERA5 reanalysis, `8,784` rows, timestamp column `timestamp`, UTC `2023-12-31T18:30Z` to `2024-12-31T17:30Z`.
- `v_weather_observations`: Kolkata Jan 2025 ERA5 pilot, `5,760` rows (`720h × 8` variables), timestamp column `observed_at_utc`, UTC `2024-12-31T18:30Z` to `2025-01-30T17:30Z`.
- `kolkata_air_quality_cams`: Kolkata CAMS reanalysis (`~45 km`), `744` rows, timestamp column `timestamp`, UTC `2024-12-31T18:30Z` to `2025-01-31T17:30Z`.
- `kolkata_aq_clean`: Long-format Kolkata CAMS (`744h × 6` pollutants), `4,464` rows, timestamp column `timestamp_utc`.
- `v_air_quality_observations`: Kolkata OpenAQ v3 ground truth, `52,303` rows, timestamp column `observed_at_utc`, UTC `2024-12-31T23:30Z` to `2025-03-31T23:30Z`.
- `kolkata_m4_9_ground_truth_matched`: OpenAQ-vs-CAMS matched pairs, `51,606` rows (`13` stations × `6` pollutants), timestamp column `timestamp_utc`, UTC `2024-12-31T23:30Z` to `2025-03-31T17:30Z`.
- `kolkata_wards` / `kolkata_h3_res7` / `kolkata_h3_res8`: Static boundaries (`141` wards, `195` H3-r7, `1,365` H3-r8).
- `kolkata_roads`: Static Geofabrik Eastern Zone OSM extract (`33,881` segments, `4,125.424 km`).
- `kolkata_flood_susceptibility_{wards,h3_res7,h3_res8}`: Static M5 terrain susceptibility index (`RULE_BASED_INDEX`).
- `kolkata_accident_modelling_{wards,h3_res8}`: Static M6 structural road exposure (`CASE_B_RELATIVE_ROAD_RISK`).
- `kolkata_transit_stops` / `kolkata_transit_ward_summary`: Static GTFS/OSM topology (`733` stops, `141` wards).
- `metr_la_observations`: LA METR-LA 2012 highway speeds (mph), `7,091,820` rows, `207` sensors, timestamp column `timestamp_utc`, UTC `2012-03-01T08:00Z` to `2012-06-28T06:55Z`.
- `nyc_mta_hourly_ridership`: NYC MTA station-complex hourly ridership, `3,679,805` rows, timestamp column `timestamp_utc`, UTC `2025-12-01T05:00Z` to `2026-12-01T04:00Z`.
- `nyc_weather_hourly`: NYC ERA5 reanalysis, `8,759` rows; missing `2026-11-01T05:00Z` due to upstream fall-back collapse (`DST_FALLBACK_UPSTREAM_COLLAPSED`).

## Empty & Denylisted Trap Views (Never Query as Populated Data)
- `air_quality_observations` (`0` rows): Legacy empty view; use `v_air_quality_observations`.
- `air_quality_stations` (`0` rows): Legacy empty view; use `v_air_quality_stations`.
- `kolkata_accident_observations` (`0` rows): M6 `CASE_A` blocked; crash counts remain `NULL`.
- `kolkata_waterways` (`0` rows): Drainage/canal layer unavailable.

## Structured Data Access Principle
Bulk observations and time-series records are NOT indexed as plain text in the knowledge store. They remain accessible exclusively through typed analytical service interfaces backed by DuckDB and verified model artifacts.
"""

_CITY_ISOLATION_MD = """# UrbanPulse AI — City Isolation & Epistemic Governance Rules

## Strict Geographic Separation
- **Kolkata, India (`kolkata`)**: Primary city for weather EDA, CAMS/OpenAQ air quality, flood susceptibility index (M5), structural road exposure (M6), and static transit stop topology (M7 Track B).
- **New York City, USA (`nyc`)**: Benchmark city ONLY for M7 Track A transit ridership demand forecasting, M8 explainable AI, and primary M9 weather scenario simulation. Never present NYC findings as Kolkata transit demand.
- **Los Angeles, USA (`la`)**: Benchmark city ONLY for M3 METR-LA 2012 highway traffic speed backtests. Never present LA speeds as Kolkata traffic conditions.

## Mandatory Epistemic Rules
- Preserve `NULL` as missing/unavailable; never coerce missing observations or absent accident counts to `0`.
- Always apply `SET TimeZone = 'UTC'` when interpreting DuckDB timestamps to avoid local-timezone shift.
- M5 flood susceptibility scores are relative terrain rankings (`is_flood_probability=False`), never calibrated flood probabilities.
- M6 road exposure scores represent structural road exposure (`CASE_B_RELATIVE_ROAD_RISK`), never observed accident hotspots.
- M4 advanced ML air quality models underperformed simple baselines on `21/24` evaluation tasks and rely on coarse `~45 km` CAMS reanalysis.
- M7/M8 preserve the upstream-collapsed NYC DST fall-back hour (`2026-11-01T05:00:00Z`, `DST_FALLBACK_UPSTREAM_COLLAPSED`).
- M9 scenario outputs are `MODEL_BASED_SENSITIVITY_ESTIMATE`, strictly non-causal, and bounded by empirical training quantiles.
"""

_MODEL_INVENTORY_MD = """# UrbanPulse AI — Model Inventory & Analytical API Surfaces

## Registered Trained Models (SHA-256 Verified)
- **M7 NYC MTA Transit Demand (`15` `.joblib` models)**: `1h, 3h, 6h, 12h, 24h` horizons across `ridge`, `random_forest`, and `hist_gradient_boosting` on the `386`-station cohort (`38` causal features).
- **M8 Explainable AI**: Pure-NumPy local additive attribution and global permutation importance sharing the exact M7 feature ordering and SHA-256 verification.
- **M4 Kolkata Air Quality (`72` `.joblib` models)**: `6` pollutants (`PM2.5, PM10, NO2, SO2, CO, O3`) × `4` horizons (`1h, 3h, 6h, 12h`) × `3` model families on CAMS reanalysis.
- **M3 LA METR-LA Traffic (`9` `.joblib` models)**: `6` advanced ML + `3` linear models across `15, 30, 60 min` horizons (2012 historical backtest; zero weather features).
- **M9 What-If Scenario Engine**: Stateless wrapper over M7/M8/M4 exposing `get_catalog`, `run_simulation`, and `run_comparison`.

## Backend Service & API Families (`92` Versioned Routes)
- `config` (`3`), `pipeline` (`7`), `ingestion` (`8`), `geospatial` (`8`), `warehouse` (`8`), `eda` (`9`), `traffic` (`8`), `aq_forecast` (`10`), `flood` (`7`), `accidents` (`10`), `transit` (`10`), and `scenarios` (`4`), plus `/health`.
- Corresponding in-process service modules live under `backend/app/services/`.
"""


def build_builtin_catalog_entries() -> list[CatalogEntry]:
    """Return deterministic, fresh-clone-reproducible platform catalog knowledge entries."""
    return [
        CatalogEntry(
            source_path="catalog/city_isolation_and_epistemic_rules.md",
            title="City Isolation and Epistemic Governance Rules",
            module="platform",
            city_scope="platform",
            doc_type=DocType.CAPABILITY_CATALOG,
            source_type=SourceType.CAPABILITY_CATALOG,
            content=_CITY_ISOLATION_MD,
        ),
        CatalogEntry(
            source_path="catalog/dataset_coverage_and_freshness.md",
            title="Dataset Coverage, Freshness and Warehouse Schema Notes",
            module="platform",
            city_scope="platform",
            doc_type=DocType.CAPABILITY_CATALOG,
            source_type=SourceType.CAPABILITY_CATALOG,
            content=_DATASET_COVERAGE_MD,
        ),
        CatalogEntry(
            source_path="catalog/model_inventory_and_interfaces.md",
            title="Model Inventory and Analytical API Surfaces",
            module="platform",
            city_scope="platform",
            doc_type=DocType.CAPABILITY_CATALOG,
            source_type=SourceType.CAPABILITY_CATALOG,
            content=_MODEL_INVENTORY_MD,
        ),
        CatalogEntry(
            source_path="catalog/supported_capabilities.md",
            title="Supported Analytical Capabilities and Refusal Taxonomy",
            module="platform",
            city_scope="platform",
            doc_type=DocType.CAPABILITY_CATALOG,
            source_type=SourceType.CAPABILITY_CATALOG,
            content=_SUPPORTED_CAPABILITIES_MD,
        ),
    ]
