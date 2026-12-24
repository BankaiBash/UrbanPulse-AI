"""Module 6.2 — Accident & Road-Network Data Engineering Orchestrator."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import geopandas as gpd
import pandas as pd

from urbanpulse.accidents.ingestion import ingest_accident_records
from urbanpulse.accidents.spatial_mapping import (
    align_weather_context,
    compute_road_network_metrics,
    map_accidents_to_wards_and_h3,
)
from urbanpulse.common.config import get_paths
from urbanpulse.geospatial.storage import (
    register_duckdb_geo_view,
    save_geodata,
    sha256_file,
    write_json,
)


def _validate_polygon_layer(gdf: gpd.GeoDataFrame, name: str) -> dict[str, Any]:
    if gdf.crs is None or gdf.crs.to_string() != "EPSG:4326":
        raise ValueError(f"{name} must be in EPSG:4326 (got {gdf.crs}).")
    return {
        "layer": name,
        "feature_count": int(len(gdf)),
        "crs": gdf.crs.to_string(),
        "invalid_geometries": int((~gdf.geometry.is_valid).sum()),
        "empty_geometries": int(gdf.geometry.is_empty.sum()),
    }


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


def _summarize_accidents_by_zone(
    accidents_df: pd.DataFrame,
    zone_ids: pd.Series,
    zone_col: str,
) -> pd.DataFrame:
    """Aggregate accident counts per zone, strictly preserving NULL when no dataset exists."""
    base = pd.DataFrame({zone_col: zone_ids.astype(str)})
    if accidents_df.empty:
        base["accident_data_available"] = False
        base["accident_count"] = pd.Series([None] * len(base), dtype="float64")
        base["fatal_accident_count"] = pd.Series([None] * len(base), dtype="float64")
        base["total_casualties"] = pd.Series([None] * len(base), dtype="float64")
        return base

    valid = accidents_df[accidents_df[zone_col].notna()].copy()
    valid[zone_col] = valid[zone_col].astype(str)
    valid["_is_fatal"] = valid["severity"].astype(str) == "FATAL"
    valid["_casualties"] = valid["fatalities"].fillna(0.0) + valid["injuries"].fillna(0.0)
    agg = (
        valid.groupby(zone_col, as_index=False)
        .agg(
            accident_count=("accident_id", "count"),
            fatal_accident_count=("_is_fatal", "sum"),
            total_casualties=("_casualties", "sum"),
        )
    )
    merged = base.merge(agg, on=zone_col, how="left")
    merged["accident_data_available"] = True
    merged["accident_count"] = merged["accident_count"].fillna(0.0).astype("float64")
    merged["fatal_accident_count"] = merged["fatal_accident_count"].fillna(0.0).astype("float64")
    merged["total_casualties"] = merged["total_casualties"].fillna(0.0).astype("float64")
    return merged


def _compute_weather_risk_context(weather_path: Path) -> dict[str, Any]:
    if not weather_path.exists():
        raise FileNotFoundError(f"2024 ERA5 weather parquet not found: {weather_path}")
    df = pd.read_parquet(weather_path)
    precip = pd.to_numeric(df["precipitation"], errors="coerce")
    wind = pd.to_numeric(df["wind_speed_10m"], errors="coerce")
    return {
        "era5_2024_hours": int(len(df)),
        "era5_2024_wet_hours_gt0mm": int((precip > 0.0).sum()),
        "era5_2024_heavy_rain_hours_ge10mm": int((precip >= 10.0).sum()),
        "era5_2024_high_wind_hours_ge25kmh": int((wind >= 25.0).sum()),
        "weather_spatial_note": "CITY_CENTROID_ERA5_25KM_UNIFORM",
    }


def run_m6_data_engineering(
    *,
    root: Path | None = None,
    accidents_source: Path | None = None,
    roads_source: Path | None = None,
    accidents_source_name: str = "UNAVAILABLE",
    accidents_license: str = "UNAVAILABLE",
) -> dict[str, Any]:
    """Execute Module 6.2 accident and road-network data engineering pipeline."""
    paths = get_paths(root)
    curated_dir = paths.data_curated / "accidents"
    curated_dir.mkdir(parents=True, exist_ok=True)
    report_path = paths.root / "artifacts" / "reports" / "accidents" / "m6_2_data_engineering_report.json"

    wards_path = paths.data_processed / "geospatial" / "wards" / "kolkata_wards.parquet"
    h3_res7_path = paths.data_curated / "geospatial" / "kolkata_h3_res7.parquet"
    h3_res8_path = paths.data_curated / "geospatial" / "kolkata_h3_res8.parquet"
    weather_path = paths.data_processed / "kolkata" / "kolkata_weather_hourly.parquet"
    default_roads_path = paths.data_processed / "geospatial" / "roads" / "kolkata_roads.parquet"

    wards_gdf = gpd.read_parquet(wards_path)
    h3_res7_gdf = gpd.read_parquet(h3_res7_path)
    h3_res8_gdf = gpd.read_parquet(h3_res8_path)

    geom_checks = [
        _validate_polygon_layer(wards_gdf, "kolkata_wards"),
        _validate_polygon_layer(h3_res7_gdf, "kolkata_h3_res7"),
        _validate_polygon_layer(h3_res8_gdf, "kolkata_h3_res8"),
    ]

    effective_roads_path = roads_source if roads_source is not None else (default_roads_path if default_roads_path.exists() else None)
    roads_gdf = gpd.read_parquet(effective_roads_path) if effective_roads_path is not None else None
    roads_available = roads_gdf is not None and not roads_gdf.empty

    accidents_df, acc_quality = ingest_accident_records(
        accidents_source,
        city_id="kolkata",
        source_name=accidents_source_name,
        license_name=accidents_license,
    )
    accidents_df = map_accidents_to_wards_and_h3(accidents_df, wards_gdf)
    weather_df = pd.read_parquet(weather_path)
    accidents_df, weather_align_stats = align_weather_context(accidents_df, weather_df)
    weather_ctx = _compute_weather_risk_context(weather_path)

    # Persist observations table (0 rows if UNAVAILABLE, preserving honest state)
    obs_pq = curated_dir / "kolkata_accident_observations.parquet"
    accidents_df.to_parquet(obs_pq, index=False)
    _register_parquet_view("kolkata_accident_observations", obs_pq, root=root)

    # Build ward, H3-res7, and H3-res8 spatial summary layers
    layer_specs = [
        ("wards", wards_gdf[["ward_id", "WARD", "area_km2", "geometry"]].copy(), "ward_id", "area_km2", "kolkata_accident_ward_summary"),
        ("h3_res7", h3_res7_gdf[["h3_index", "cell_area_km2", "ward_count", "intersecting_wards", "geometry"]].copy(), "h3_index", "cell_area_km2", "kolkata_accident_h3_res7"),
        ("h3_res8", h3_res8_gdf[["h3_index", "cell_area_km2", "ward_count", "intersecting_wards", "geometry"]].copy(), "h3_index", "cell_area_km2", "kolkata_accident_h3_res8"),
    ]

    outputs: dict[str, Any] = {
        "observations": {
            "row_count": int(len(accidents_df)),
            "parquet": str(obs_pq.relative_to(paths.root)),
            "sha256": sha256_file(obs_pq),
            "duckdb_view": "kolkata_accident_observations",
        }
    }

    for key, base_gdf, id_col, area_col, view_name in layer_specs:
        road_metrics = compute_road_network_metrics(
            base_gdf, id_col=id_col, area_col=area_col, roads_gdf=roads_gdf
        )
        zone_acc_col = "ward_id" if key == "wards" else key
        acc_summary = _summarize_accidents_by_zone(
            accidents_df.rename(columns={zone_acc_col: id_col}) if zone_acc_col != id_col else accidents_df,
            base_gdf[id_col],
            id_col,
        )
        merged = base_gdf.copy()
        merged[id_col] = merged[id_col].astype(str)
        merged = merged.merge(road_metrics, on=id_col, how="left").merge(acc_summary, on=id_col, how="left")
        merged["era5_2024_wet_hours_gt0mm"] = weather_ctx["era5_2024_wet_hours_gt0mm"]
        merged["era5_2024_heavy_rain_hours_ge10mm"] = weather_ctx["era5_2024_heavy_rain_hours_ge10mm"]
        merged["weather_spatial_note"] = weather_ctx["weather_spatial_note"]
        merged["generated_at_utc"] = datetime.now(UTC).isoformat()

        pq_path = curated_dir / f"{view_name}.parquet"
        geo_path = curated_dir / f"{view_name}.geojson"
        save_geodata(merged, parquet_path=pq_path, geojson_path=geo_path)
        duckdb_meta = register_duckdb_geo_view(view_name, pq_path, root=root)
        outputs[key] = {
            "row_count": int(len(merged)),
            "parquet": str(pq_path.relative_to(paths.root)),
            "geojson": str(geo_path.relative_to(paths.root)),
            "sha256": sha256_file(pq_path),
            "duckdb_view": duckdb_meta["view_name"],
        }

    missing_inputs = []
    if acc_quality["availability_status"] != "AVAILABLE":
        missing_inputs.append(
            {
                "input": "historical_road_accidents",
                "status": "UNAVAILABLE",
                "reason": "Zero geocoded/timestamped Kolkata accident records exist locally; official MoRTH/NCRB data lacks coordinates.",
            }
        )
    if not roads_available:
        missing_inputs.append(
            {
                "input": "kolkata_roads",
                "status": "UNAVAILABLE",
                "reason": "OSM road network has 0 rows (Overpass API timed out in M1.3). All road_length_km and intersection_count columns remain NULL.",
            }
        )
    missing_inputs.append(
        {
            "input": "lighting_and_signal_infrastructure",
            "status": "UNAVAILABLE",
            "reason": "No street-lighting, traffic-signal, or speed-limit layer is ingested.",
        }
    )
    missing_inputs.append(
        {
            "input": "kolkata_traffic_volume",
            "status": "UNAVAILABLE",
            "reason": "No Kolkata traffic volume or speed dataset exists. M3 METR-LA (Los Angeles highways, 2012) is strictly excluded as an out-of-city benchmark.",
        }
    )

    manifest = {
        "stage": "M6_2_Accident_and_Road_Network_Data_Engineering",
        "city_id": "kolkata",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "geometry_validation": geom_checks,
        "accident_quality_report": acc_quality,
        "roads_available": roads_available,
        "weather_context": weather_ctx,
        "weather_alignment": weather_align_stats,
        "excluded_datasets": {
            "metr_la": "Excluded from Kolkata M6 spatial/temporal joins (city_id=los_angeles, 2012 highway speed benchmark; speed is not an accident label)."
        },
        "missing_inputs": missing_inputs,
        "outputs": outputs,
    }

    write_json(curated_dir / "manifest.json", manifest)
    write_json(report_path, manifest)
    return manifest
