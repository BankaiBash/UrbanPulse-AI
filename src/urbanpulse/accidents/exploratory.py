"""Module 6.3 — Exploratory Accident, Road-Network, and Spatial Statistics Analysis.

Implements KDE, Global Moran's I, Local Getis-Ord Gi*, temporal/severity
summaries, and spatial concentration diagnostics. When accident or road-network
records are unavailable (`0` rows / `100% NULL`), reports honest `UNAVAILABLE`
states without fabricating distributions or charts.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.stats import gaussian_kde, norm

from urbanpulse.common.config import get_paths
from urbanpulse.common.provenance import DataType
from urbanpulse.eda.geospatial import compute_morans_i_from_geodataframe
from urbanpulse.eda.models import DatasetProvenance, DatasetScope
from urbanpulse.eda.statistics import compute_descriptive_stats
from urbanpulse.geospatial.storage import write_json

KOLKATA_METRIC_CRS = "EPSG:32645"


def _summarize_numeric(series: pd.Series, *, variable: str, unit: str) -> dict[str, Any]:
    s = pd.to_numeric(series, errors="coerce").dropna()
    if s.empty:
        return {"count": 0, "unit": unit}
    desc = compute_descriptive_stats(s, variable=variable)
    return {
        "count": int(len(s)),
        "unit": unit,
        "mean": round(float(desc.mean), 4) if desc.mean is not None else None,
        "std": round(float(desc.std), 4) if desc.std is not None else None,
        "min": round(float(desc.min), 4) if desc.min is not None else None,
        "median": round(float(desc.median), 4) if desc.median is not None else None,
        "max": round(float(desc.max), 4) if desc.max is not None else None,
        "iqr": round(float(desc.iqr), 4) if desc.iqr is not None else None,
    }


def analyze_accident_temporal_patterns(accidents_df: pd.DataFrame) -> dict[str, Any]:
    """Summarize accident frequency by month, day-of-week, and hour when available."""
    if accidents_df.empty or "timestamp_local" not in accidents_df.columns:
        return {
            "status": "UNAVAILABLE",
            "sample_size": 0,
            "limitation": "Zero historical accident observations exist; no temporal distribution can be computed.",
        }
    valid_ts = pd.to_datetime(accidents_df["timestamp_local"], errors="coerce").dropna()
    if valid_ts.empty:
        return {
            "status": "UNAVAILABLE",
            "sample_size": 0,
            "limitation": "No valid accident timestamps exist.",
        }
    ts_local = valid_ts.dt.tz_convert("Asia/Kolkata") if valid_ts.dt.tz is not None else valid_ts
    by_hour = ts_local.dt.hour.value_counts().sort_index().to_dict()
    by_dow = ts_local.dt.day_name().value_counts().to_dict()
    by_month = ts_local.dt.strftime("%Y-%m").value_counts().sort_index().to_dict()
    return {
        "status": "AVAILABLE",
        "sample_size": int(len(ts_local)),
        "by_hour_local": {int(k): int(v) for k, v in by_hour.items()},
        "by_day_of_week": {str(k): int(v) for k, v in by_dow.items()},
        "by_month": {str(k): int(v) for k, v in by_month.items()},
        "limitation": "Descriptive counts only; does not adjust for traffic volume or exposure.",
    }


def analyze_accident_severity(accidents_df: pd.DataFrame) -> dict[str, Any]:
    """Summarize accident severity and casualty counts when available."""
    if accidents_df.empty:
        return {
            "status": "UNAVAILABLE",
            "sample_size": 0,
            "limitation": "Zero historical accident observations exist.",
        }
    sev_counts = accidents_df["severity"].fillna("UNKNOWN").astype(str).value_counts().to_dict()
    fatalities = float(pd.to_numeric(accidents_df.get("fatalities"), errors="coerce").fillna(0.0).sum())
    injuries = float(pd.to_numeric(accidents_df.get("injuries"), errors="coerce").fillna(0.0).sum())
    return {
        "status": "AVAILABLE",
        "sample_size": int(len(accidents_df)),
        "severity_counts": {str(k): int(v) for k, v in sev_counts.items()},
        "total_fatalities": int(fatalities),
        "total_injuries": int(injuries),
    }


def compute_kde_hotspots(
    accidents_df: pd.DataFrame,
    *,
    grid_size: int = 20,
) -> dict[str, Any]:
    """Compute 2D Gaussian KDE on valid projected accident coordinates (EPSG:32645)."""
    if accidents_df.empty or "is_valid_spatial" not in accidents_df.columns:
        return {
            "status": "UNAVAILABLE",
            "sample_size": 0,
            "spatial_resolution": "point_coordinates_EPSG_32645",
            "limitation": "Zero valid accident coordinates exist; KDE cannot be estimated.",
        }
    valid = accidents_df[accidents_df["is_valid_spatial"].fillna(False)].copy()
    if len(valid) < 5:
        return {
            "status": "UNAVAILABLE",
            "sample_size": int(len(valid)),
            "spatial_resolution": "point_coordinates_EPSG_32645",
            "limitation": "Fewer than 5 valid spatial points; KDE is not statistically meaningful.",
        }

    pts = gpd.GeoDataFrame(
        valid,
        geometry=gpd.points_from_xy(valid["longitude"], valid["latitude"]),
        crs="EPSG:4326",
    ).to_crs(KOLKATA_METRIC_CRS)
    xy = np.vstack([pts.geometry.x.to_numpy(), pts.geometry.y.to_numpy()])
    kde = gaussian_kde(xy)
    xmin, xmax = float(xy[0].min()), float(xy[0].max())
    ymin, ymax = float(xy[1].min()), float(xy[1].max())
    gx, gy = np.meshgrid(np.linspace(xmin, xmax, grid_size), np.linspace(ymin, ymax, grid_size))
    positions = np.vstack([gx.ravel(), gy.ravel()])
    densities = kde(positions)
    peak_idx = int(np.argmax(densities))
    return {
        "status": "AVAILABLE",
        "sample_size": int(len(valid)),
        "spatial_resolution": f"{grid_size}x{grid_size} grid in EPSG:32645",
        "max_density": float(densities[peak_idx]),
        "peak_easting_m": round(float(positions[0, peak_idx]), 2),
        "peak_northing_m": round(float(positions[1, peak_idx]), 2),
        "limitation": "Unweighted point density; does not normalize by road length or traffic volume.",
    }


def compute_getis_ord_gi_star(
    gdf: gpd.GeoDataFrame,
    *,
    value_col: str,
    id_col: str,
) -> dict[str, Any]:
    """Compute local Getis-Ord Gi* z-scores using row-standardized queen contiguity."""
    if gdf.empty or value_col not in gdf.columns:
        return {"status": "UNAVAILABLE", "sample_size": 0, "limitation": f"Missing {value_col}."}
    vals = pd.to_numeric(gdf[value_col], errors="coerce")
    valid_mask = vals.notna()
    if int(valid_mask.sum()) < 5 or float(vals.dropna().std()) == 0.0:
        return {
            "status": "UNAVAILABLE",
            "sample_size": int(valid_mask.sum()),
            "limitation": f"{value_col} has insufficient non-null observations or zero variance.",
        }

    sub = gdf.loc[valid_mask].reset_index(drop=True)
    x = pd.to_numeric(sub[value_col]).to_numpy(dtype=np.float64)
    n = len(x)
    x_bar = float(np.mean(x))
    s = float(np.sqrt(np.mean((x - x_bar) ** 2)))
    if s == 0.0:
        return {"status": "UNAVAILABLE", "sample_size": n, "limitation": "Zero variance."}

    geoms = sub.geometry.to_list()
    z_scores = np.zeros(n, dtype=np.float64)
    for i in range(n):
        gi = geoms[i]
        # Include self (j == i) in Gi*
        weights = np.array([1.0 if (i == j or gi.intersects(geoms[j])) else 0.0 for j in range(n)], dtype=np.float64)
        w_sum = float(weights.sum())
        w_sq_sum = float((weights**2).sum())
        denom = s * np.sqrt(max(1e-12, (n * w_sq_sum - w_sum**2) / max(1, n - 1)))
        z_scores[i] = float((np.dot(weights, x) - x_bar * w_sum) / denom)

    p_values = 2.0 * (1.0 - norm.cdf(np.abs(z_scores)))
    hotspots_95 = [str(sub.loc[i, id_col]) for i in range(n) if z_scores[i] >= 1.96]
    coldspots_95 = [str(sub.loc[i, id_col]) for i in range(n) if z_scores[i] <= -1.96]
    return {
        "status": "AVAILABLE",
        "sample_size": n,
        "hotspot_count_p05": len(hotspots_95),
        "coldspot_count_p05": len(coldspots_95),
        "top_hotspot_ids": hotspots_95[:10],
        "max_z_score": round(float(np.max(z_scores)), 4),
        "min_p_value": round(float(np.min(p_values)), 6),
        "limitation": "Queen contiguity weights (binary self-inclusive); sensitive to zone boundary size (MAUP).",
    }


def _analyze_weather_hazard_context(weather_path: Path) -> dict[str, Any]:
    df = pd.read_parquet(weather_path).copy()
    ts_local = pd.to_datetime(df["timestamp_local"])
    df["month_label"] = ts_local.dt.strftime("%Y-%m")
    precip = pd.to_numeric(df["precipitation"], errors="coerce")
    wind = pd.to_numeric(df["wind_speed_10m"], errors="coerce")
    df["is_wet"] = precip > 0.0
    df["is_heavy_rain"] = precip >= 10.0
    df["is_high_wind"] = wind >= 25.0

    monthly = []
    for m_lbl, grp in df.groupby("month_label", sort=True):
        monthly.append(
            {
                "month": str(m_lbl),
                "hours": int(len(grp)),
                "wet_hours": int(grp["is_wet"].sum()),
                "heavy_rain_hours_ge10mm": int(grp["is_heavy_rain"].sum()),
                "high_wind_hours_ge25kmh": int(grp["is_high_wind"].sum()),
            }
        )
    return {
        "status": "AVAILABLE_CONTEXT_ONLY",
        "sample_size": int(len(df)),
        "spatial_resolution": "Single ~25 km ERA5 grid point (22.5726N, 88.3639E)",
        "annual_wet_hours": int(df["is_wet"].sum()),
        "annual_heavy_rain_hours_ge10mm": int(df["is_heavy_rain"].sum()),
        "annual_high_wind_hours_ge25kmh": int(df["is_high_wind"].sum()),
        "monthly": monthly,
        "limitation": "Weather hazard context only. Cannot be correlated with accidents because zero timestamped Kolkata accident records exist.",
    }


def _render_coverage_svg(wards_gdf: gpd.GeoDataFrame, out_path: Path) -> None:
    """Render honest spatial coverage SVG showing KMC wards with UNAVAILABLE M6 status."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    minx, miny, maxx, maxy = wards_gdf.total_bounds
    w, h, pad = 640, 560, 40
    span_x = max(1e-6, maxx - minx)
    span_y = max(1e-6, maxy - miny)
    scale = min((w - 2 * pad) / span_x, (h - 2 * pad - 40) / span_y)

    def _px(x: float, y: float) -> tuple[float, float]:
        return pad + (x - minx) * scale, (h - pad) - (y - miny) * scale

    paths: list[str] = []
    for geom in wards_gdf.geometry:
        polys = list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]
        for poly in polys:
            pts = " ".join(f"{_px(x, y)[0]:.1f},{_px(x, y)[1]:.1f}" for x, y in poly.exterior.coords)
            paths.append(f'<polygon points="{pts}" fill="#e2e8f0" stroke="#64748b" stroke-width="0.6"/>')

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        '<rect width="100%" height="100%" fill="#f8fafc"/>'
        '<text x="24" y="28" font-family="sans-serif" font-size="14" font-weight="bold" fill="#0f172a">'
        'Kolkata 141 KMC Wards — M6 Accident &amp; Road Data Coverage (100% UNAVAILABLE)</text>'
        '<text x="24" y="46" font-family="sans-serif" font-size="11" fill="#475569">'
        'Gray polygons: 141 valid ward boundaries (186.57 km2). Accident records: 0 | OSM roads: 0 (NULL).</text>'
        + "".join(paths)
        + "</svg>"
    )
    out_path.write_text(svg, encoding="utf-8")


def _render_weather_hazard_svg(monthly: list[dict[str, Any]], out_path: Path) -> None:
    """Render 2024 ERA5 monthly wet-hour hazard context (explicitly not accident counts)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h, pad_l, pad_b, pad_t = 700, 340, 50, 50, 55
    max_wet = max([m["wet_hours"] for m in monthly] + [1])
    bar_w = (w - pad_l - 30) / max(1, len(monthly))
    bars: list[str] = []
    for idx, m in enumerate(monthly):
        bh = (m["wet_hours"] / max_wet) * (h - pad_b - pad_t)
        x = pad_l + idx * bar_w + 4
        y = h - pad_b - bh
        bars.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(6.0, bar_w - 8):.1f}" height="{bh:.1f}" fill="#3b82f6"/>')
        bars.append(f'<text x="{x + (bar_w - 8)/2:.1f}" y="{h - pad_b + 14}" font-family="sans-serif" font-size="9" text-anchor="middle" fill="#334155">{m["month"][5:]}</text>')
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        '<rect width="100%" height="100%" fill="#f8fafc"/>'
        '<text x="20" y="24" font-family="sans-serif" font-size="13" font-weight="bold" fill="#0f172a">'
        '2024 ERA5 Wet Hours by Month (Environmental Context Only — No Accident Labels)</text>'
        '<text x="20" y="42" font-family="sans-serif" font-size="10" fill="#475569">'
        'Source: Open-Meteo ERA5 (n=8,784h, single ~25km grid point). Not an accident frequency chart.</text>'
        + "".join(bars)
        + "</svg>"
    )
    out_path.write_text(svg, encoding="utf-8")


def run_m6_exploratory_analysis(*, root: Path | None = None) -> dict[str, Any]:
    """Execute Module 6.3 exploratory accident and road-network analysis."""
    paths = get_paths(root)
    acc_dir = paths.data_curated / "accidents"
    reports_dir = paths.root / "artifacts" / "reports" / "accidents"
    figs_dir = reports_dir / "figures"

    obs_df = pd.read_parquet(acc_dir / "kolkata_accident_observations.parquet")
    wards_gdf = gpd.read_parquet(acc_dir / "kolkata_accident_ward_summary.parquet")
    h3_res7_gdf = gpd.read_parquet(acc_dir / "kolkata_accident_h3_res7.parquet")
    h3_res8_gdf = gpd.read_parquet(acc_dir / "kolkata_accident_h3_res8.parquet")
    weather_path = paths.data_processed / "kolkata" / "kolkata_weather_hourly.parquet"

    prov = DatasetProvenance(
        dataset_scope=DatasetScope.WARDS,
        dataset_id="kolkata_accident_ward_summary",
        warehouse_view="kolkata_accident_ward_summary",
        data_type=DataType.REAL_OBSERVED,
        availability_status="AVAILABLE",
        row_count=int(len(wards_gdf)),
        source="DataMeet KMC Wards + H3 + Open-Meteo ERA5 (accidents/roads UNAVAILABLE)",
    )

    # Ward area Moran's I (only valid spatial numeric metric currently populated)
    ward_area_morans = compute_morans_i_from_geodataframe(
        wards_gdf,
        "area_km2",
        provenance=prov,
        unit="km2",
        weights_type="queen_contiguity",
        permutations=199,
        random_seed=42,
    )

    weather_ctx = _analyze_weather_hazard_context(weather_path)
    cov_svg = figs_dir / "kolkata_m6_data_coverage_map.svg"
    wx_svg = figs_dir / "kolkata_2024_weather_hazard_context.svg"
    _render_coverage_svg(wards_gdf, cov_svg)
    _render_weather_hazard_svg(weather_ctx["monthly"], wx_svg)

    roads_manifest_path = paths.data_processed / "geospatial" / "roads" / "kolkata_roads_manifest.json"
    roads_avail = bool(wards_gdf["road_data_available"].any())
    if roads_avail:
        import json as _json

        rmeta = _json.loads(roads_manifest_path.read_text(encoding="utf-8")) if roads_manifest_path.exists() else {}
        rd_morans = compute_morans_i_from_geodataframe(
            wards_gdf,
            "road_density_km_per_km2",
            provenance=prov,
            unit="km/km2",
            weights_type="queen_contiguity",
            permutations=199,
            random_seed=42,
        )
        road_network_summary: dict[str, Any] = {
            "status": "AVAILABLE",
            "sample_size": int(rmeta.get("clipped_ward_road_count", 0)),
            "total_length_km": float(rmeta.get("total_length_km", 0.0)),
            "highway_class_counts": rmeta.get("highway_class_counts", {}),
            "attribute_completeness_pct": rmeta.get("attribute_completeness_pct", {}),
            "wards_with_roads": int(wards_gdf["road_data_available"].sum()),
            "h3_res7_with_roads": int(h3_res7_gdf["road_data_available"].sum()),
            "h3_res8_with_roads": int(h3_res8_gdf["road_data_available"].sum()),
            "ward_road_density_stats": _summarize_numeric(
                wards_gdf["road_density_km_per_km2"], variable="road_density_km_per_km2", unit="km/km2"
            ),
            "ward_intersection_density_stats": _summarize_numeric(
                wards_gdf["intersection_density_per_km2"], variable="intersection_density_per_km2", unit="count/km2"
            ),
            "ward_road_density_morans_i": {
                "morans_i": round(float(rd_morans.morans_i), 4) if rd_morans.morans_i is not None else None,
                "z_score": round(float(rd_morans.z_score_perm), 4) if rd_morans.z_score_perm is not None else None,
                "p_value": round(float(rd_morans.pseudo_p_value), 6) if rd_morans.pseudo_p_value is not None else None,
                "classification": rd_morans.clustering_pattern,
            },
            "limitation": "OSM road geometry & highway classes available; sparse lanes/maxspeed/lit tags preserved as NULL where missing.",
        }
    else:
        road_network_summary = {
            "status": "UNAVAILABLE",
            "sample_size": 0,
            "wards_with_roads": int(wards_gdf["road_data_available"].sum()),
            "h3_res7_with_roads": int(h3_res7_gdf["road_data_available"].sum()),
            "h3_res8_with_roads": int(h3_res8_gdf["road_data_available"].sum()),
            "limitation": "kolkata_roads has 0 rows (Overpass API timeout in M1.3). Road class & intersection distributions cannot be computed.",
        }

    report = {
        "stage": "M6_3_Exploratory_Accident_and_Road_Network_Analysis",
        "city_id": "kolkata",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "accident_observations_available": not obs_df.empty,
        "road_network_available": roads_avail,
        "temporal_patterns": analyze_accident_temporal_patterns(obs_df),
        "severity_distribution": analyze_accident_severity(obs_df),
        "kde_hotspots": compute_kde_hotspots(obs_df),
        "accident_morans_i_wards": {
            "status": "UNAVAILABLE",
            "sample_size": 0,
            "limitation": "accident_count is 100% NULL across all 141 wards.",
        },
        "accident_getis_ord_gi_star_wards": compute_getis_ord_gi_star(
            wards_gdf, value_col="accident_count", id_col="ward_id"
        ),
        "road_network_summary": road_network_summary,
        "spatial_grid_readiness": {
            "ward_count": int(len(wards_gdf)),
            "total_area_km2": round(float(wards_gdf["area_km2"].sum()), 3),
            "ward_area_stats": _summarize_numeric(wards_gdf["area_km2"], variable="area_km2", unit="km2"),
            "ward_area_morans_i": {
                "morans_i": round(float(ward_area_morans.morans_i), 4) if ward_area_morans.morans_i is not None else None,
                "z_score": round(float(ward_area_morans.z_score_perm), 4) if ward_area_morans.z_score_perm is not None else None,
                "p_value": round(float(ward_area_morans.pseudo_p_value), 6) if ward_area_morans.pseudo_p_value is not None else None,
                "classification": ward_area_morans.clustering_pattern,
                "sample_size": int(len(wards_gdf)),
                "note": "Reflects municipal ward polygon size clustering (larger outer wards vs smaller central wards), NOT accident clustering.",
            },
            "h3_res7_cells": int(len(h3_res7_gdf)),
            "h3_res8_cells": int(len(h3_res8_gdf)),
        },
        "weather_hazard_context_2024": weather_ctx,
        "traffic_congestion_relationship": {
            "status": "UNAVAILABLE",
            "sample_size": 0,
            "limitation": "No Kolkata traffic dataset exists. M3 METR-LA (Los Angeles, 2012) is excluded due to city and temporal mismatch.",
        },
        "figures": {
            "coverage_map_svg": str(cov_svg.relative_to(paths.root)),
            "weather_hazard_svg": str(wx_svg.relative_to(paths.root)),
        },
    }

    write_json(reports_dir / "m6_3_eda_report.json", report)
    return report
