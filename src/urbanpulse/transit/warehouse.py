"""Module 7.2 — Curated Parquet Storage, DuckDB Registration & Quality Reporting."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import geopandas as gpd
import pandas as pd

from urbanpulse.common.config import get_paths
from urbanpulse.geospatial.storage import (
    register_duckdb_geo_view,
    save_geodata,
    sha256_file,
    write_json,
)
from urbanpulse.transit.ingestion import (
    ingest_kolkata_transit_infrastructure,
    ingest_nyc_mta_ridership,
    ingest_nyc_weather,
)
from urbanpulse.transit.validation import (
    align_nyc_ridership_and_weather,
    validate_and_normalize_nyc_ridership,
    validate_and_normalize_nyc_weather,
)


def _register_parquet_view(view_name: str, parquet_path: Path, *, root: Path | None = None) -> None:
    db_path = get_paths(root).warehouse_db
    db_path.parent.mkdir(parents=True, exist_ok=True)
    escaped = str(parquet_path.resolve()).replace("'", "''")
    safe_view = "".join(c if c.isalnum() or c == "_" else "_" for c in view_name)
    con = duckdb.connect(str(db_path))
    try:
        con.execute(f"CREATE OR REPLACE VIEW {safe_view} AS SELECT * FROM read_parquet('{escaped}')")
    finally:
        con.close()


def run_m7_transit_data_engineering(
    *,
    start_date: str = "2025-12-01",
    end_date: str = "2026-11-30",
    resume: bool = True,
    root: Path | None = None,
) -> dict[str, Any]:
    """Execute Module 7.2 dual-track transit data engineering pipeline."""
    paths = get_paths(root)
    curated_dir = paths.data_curated / "transit"
    curated_dir.mkdir(parents=True, exist_ok=True)
    report_path = paths.root / "artifacts" / "reports" / "transit" / "m7_2_data_quality.json"

    # 1. NYC MTA Ridership (BENCHMARK_CITY / REAL_OBSERVED)
    raw_mta, mta_ing_meta = ingest_nyc_mta_ridership(
        start_date=start_date, end_date=end_date, resume=resume, root=root
    )
    nyc_ridership, nyc_quality = validate_and_normalize_nyc_ridership(raw_mta)
    nyc_pq = curated_dir / "nyc_mta_hourly_ridership.parquet"
    nyc_ridership.to_parquet(nyc_pq, index=False)
    _register_parquet_view("nyc_mta_hourly_ridership", nyc_pq, root=root)

    # 2. NYC ERA5 Weather (REAL_OBSERVED / ECMWF ERA5 reanalysis ~25km)
    weather_payload, weather_raw_path = ingest_nyc_weather(
        start_date=start_date, end_date=end_date, root=root
    )
    nyc_weather, weather_quality = validate_and_normalize_nyc_weather(weather_payload)
    wx_pq = curated_dir / "nyc_weather_hourly.parquet"
    nyc_weather.to_parquet(wx_pq, index=False)
    _register_parquet_view("nyc_weather_hourly", wx_pq, root=root)

    # 3. Aligned NYC Ridership + Weather
    aligned_nyc, align_quality = align_nyc_ridership_and_weather(nyc_ridership, nyc_weather)
    aligned_pq = curated_dir / "nyc_mta_ridership_weather_aligned.parquet"
    aligned_nyc.to_parquet(aligned_pq, index=False)
    _register_parquet_view("nyc_mta_ridership_weather_aligned", aligned_pq, root=root)

    # 4. Kolkata Transit Infrastructure (INFRASTRUCTURE — zero ridership)
    kol_stops, kol_meta = ingest_kolkata_transit_infrastructure(root=root)
    kol_stops_pq = curated_dir / "kolkata_transit_stops.parquet"
    kol_stops_geo = curated_dir / "kolkata_transit_stops.geojson"
    save_geodata(kol_stops, parquet_path=kol_stops_pq, geojson_path=kol_stops_geo)
    register_duckdb_geo_view("kolkata_transit_stops", kol_stops_pq, root=root)

    # Ward-level transit stop counts (strictly INFRASTRUCTURE, zero demand)
    wards_gdf = gpd.read_parquet(paths.data_processed / "geospatial" / "wards" / "kolkata_wards.parquet")
    wards_base = wards_gdf[["ward_id", "WARD", "area_km2", "geometry"]].copy()
    wards_base["ward_id"] = wards_base["ward_id"].astype(str)

    stop_agg = (
        kol_stops.assign(
            is_bus=(kol_stops["stop_type"] == "bus_stop").astype(int),
            is_subway=(kol_stops["stop_type"] == "subway_node").astype(int),
        )
        .groupby("ward_id", as_index=False)
        .agg(
            total_transit_stops=("osm_id", "count"),
            bus_stop_count=("is_bus", "sum"),
            subway_node_count=("is_subway", "sum"),
        )
    )
    ward_summary = wards_base.merge(stop_agg, on="ward_id", how="left")
    for col in ("total_transit_stops", "bus_stop_count", "subway_node_count"):
        ward_summary[col] = ward_summary[col].fillna(0).astype("int64")
    ward_summary["stops_per_km2"] = (
        ward_summary["total_transit_stops"] / ward_summary["area_km2"].replace(0, pd.NA)
    ).round(3)
    ward_summary["city"] = "kolkata"
    ward_summary["source_type"] = "INFRASTRUCTURE"
    ward_summary["ridership_data_available"] = False

    kol_ward_pq = curated_dir / "kolkata_transit_ward_summary.parquet"
    kol_ward_geo = curated_dir / "kolkata_transit_ward_summary.geojson"
    save_geodata(ward_summary, parquet_path=kol_ward_pq, geojson_path=kol_ward_geo)
    register_duckdb_geo_view("kolkata_transit_ward_summary", kol_ward_pq, root=root)

    report = {
        "stage": "M7_2_Transit_Data_Engineering",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "nyc_benchmark_ridership": {
            "city": "new_york_city",
            "source_type": "REAL_OBSERVED",
            "benchmark_label": "BENCHMARK_CITY",
            "dataset_id": "5wq4-mkjj",
            "ingestion": mta_ing_meta,
            "quality": nyc_quality,
            "parquet": str(nyc_pq.relative_to(paths.root)),
            "sha256": sha256_file(nyc_pq),
            "duckdb_view": "nyc_mta_hourly_ridership",
        },
        "nyc_weather": {
            "city": "new_york_city",
            "source_type": "REAL_OBSERVED",
            "underlying_product": "ECMWF ERA5 reanalysis (~25 km grid)",
            "raw_file": str(weather_raw_path.relative_to(paths.root)),
            "quality": weather_quality,
            "alignment": align_quality,
            "parquet": str(wx_pq.relative_to(paths.root)),
            "sha256": sha256_file(wx_pq),
            "duckdb_view": "nyc_weather_hourly",
            "aligned_view": "nyc_mta_ridership_weather_aligned",
        },
        "kolkata_infrastructure": {
            "city": "kolkata",
            "source_type": "INFRASTRUCTURE",
            "ridership_records": 0,
            "metadata": kol_meta,
            "stops_parquet": str(kol_stops_pq.relative_to(paths.root)),
            "stops_sha256": sha256_file(kol_stops_pq),
            "ward_summary_parquet": str(kol_ward_pq.relative_to(paths.root)),
            "duckdb_views": ["kolkata_transit_stops", "kolkata_transit_ward_summary"],
        },
        "limitations": [
            "NYC MTA 5wq4-mkjj is an out-of-city benchmark (new_york_city) and must never be presented as Kolkata demand.",
            "NYC MTA data is aggregated over fare_class_category & payment_method to station-complex hourly entries/transfers.",
            "Kolkata has 0 passenger ridership records and 0 GTFS schedules; kolkata_transit_* contains OSM stop infrastructure only.",
        ],
    }

    write_json(curated_dir / "manifest.json", report)
    write_json(report_path, report)
    return report
