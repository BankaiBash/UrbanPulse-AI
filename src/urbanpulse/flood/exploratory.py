"""Module 5.3 — Exploratory Spatial Analysis for Kolkata Urban Flood Susceptibility.

Analyzes terrain distributions (elevation, slope, TPI, sink depth, D8 TWI),
low-lying & depression hotspots, 2024 ERA5 rainfall seasonality, MAUP ward vs.
H3 differences, Global Moran's I spatial autocorrelation, and strict NULL
missingness patterns — tracing every figure to its verified source dataset.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
from scipy import stats

from urbanpulse.common.config import get_paths
from urbanpulse.common.provenance import DataType
from urbanpulse.eda.geospatial import compute_morans_i_from_geodataframe
from urbanpulse.eda.models import DatasetProvenance, DatasetScope
from urbanpulse.eda.statistics import compute_descriptive_stats
from urbanpulse.geospatial.storage import write_json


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
        "skewness": round(float(desc.skewness), 4) if desc.skewness is not None else None,
    }


def analyze_rainfall_seasonality(weather_path: Path) -> dict[str, Any]:
    """Analyze 2024 ERA5 hourly rainfall by month and Kolkata IMD season."""
    df = pd.read_parquet(weather_path)
    ts_local = pd.to_datetime(df["timestamp_local"])
    df = df.copy()
    df["month"] = ts_local.dt.month
    df["month_label"] = ts_local.dt.strftime("%Y-%m")

    def _season(m: int) -> str:
        if m in (12, 1, 2):
            return "Winter (Dec-Feb)"
        if m in (3, 4, 5):
            return "Pre-Monsoon (Mar-May)"
        if m in (6, 7, 8, 9):
            return "Monsoon (Jun-Sep)"
        return "Post-Monsoon (Oct-Nov)"

    df["imd_season"] = df["month"].map(_season)
    precip = pd.to_numeric(df["precipitation"], errors="coerce")
    df["precip_mm"] = precip

    monthly = []
    for m_lbl, grp in df.groupby("month_label", sort=True):
        p = grp["precip_mm"]
        monthly.append(
            {
                "month": str(m_lbl),
                "hours": int(len(grp)),
                "total_precip_mm": round(float(p.sum()), 2),
                "max_hourly_mm": round(float(p.max()), 2),
                "wet_hours": int((p > 0.0).sum()),
                "heavy_hours_ge10mm": int((p >= 10.0).sum()),
            }
        )

    seasonal = []
    for s_lbl, grp in df.groupby("imd_season", sort=False):
        p = grp["precip_mm"]
        seasonal.append(
            {
                "season": str(s_lbl),
                "hours": int(len(grp)),
                "total_precip_mm": round(float(p.sum()), 2),
                "share_of_annual_pct": round(float(p.sum() / max(1e-9, precip.sum())) * 100.0, 2),
                "max_hourly_mm": round(float(p.max()), 2),
                "heavy_hours_ge10mm": int((p >= 10.0).sum()),
            }
        )

    return {
        "source_dataset": "kolkata_weather_hourly (Open-Meteo ERA5 2024, HISTORICAL)",
        "spatial_caveat": "Single ~25 km grid cell centered on Kolkata; zero spatial gradient across wards.",
        "annual_total_mm": round(float(precip.sum()), 2),
        "max_hourly_mm": round(float(precip.max()), 2),
        "wet_hours": int((precip > 0.0).sum()),
        "heavy_hours_ge10mm": int((precip >= 10.0).sum()),
        "monthly": monthly,
        "imd_seasonal": seasonal,
    }


def _render_ward_choropleth_svg(
    wards_gdf: gpd.GeoDataFrame,
    value_col: str,
    title: str,
    unit: str,
    out_path: Path,
    *,
    palette: tuple[str, ...] = ("#EFF6FF", "#BFDBFE", "#60A5FA", "#2563EB", "#1E3A8A"),
) -> str:
    """Render a zero-dependency SVG choropleth map for the 141 KMC wards."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    minx, miny, maxx, maxy = wards_gdf.total_bounds
    w, h, pad = 640.0, 680.0, 36.0
    dx = max(1e-9, maxx - minx)
    dy = max(1e-9, maxy - miny)
    scale = min((w - 2 * pad) / dx, (h - 90.0) / dy)

    vals = pd.to_numeric(wards_gdf[value_col], errors="coerce").dropna()
    vmin = float(vals.min()) if not vals.empty else 0.0
    vmax = float(vals.max()) if not vals.empty else 1.0
    vspan = max(1e-9, vmax - vmin)

    def _proj(lon: float, lat: float) -> tuple[float, float]:
        x = pad + (lon - minx) * scale
        y = 54.0 + (maxy - lat) * scale
        return x, y

    def _poly_path(geom: Any) -> str:
        parts = list(geom.geoms) if geom.geom_type == "MultiPolygon" else [geom]
        cmds: list[str] = []
        for poly in parts:
            coords = list(poly.exterior.coords)
            if not coords:
                continue
            pts = [_proj(float(x), float(y)) for x, y in coords]
            cmds.append(
                "M " + " L ".join(f"{px:.1f},{py:.1f}" for px, py in pts) + " Z"
            )
        return " ".join(cmds)

    paths_svg: list[str] = []
    for _, row in wards_gdf.iterrows():
        v = row[value_col]
        if pd.isna(v):
            fill = "#E2E8F0"
        else:
            idx = min(len(palette) - 1, max(0, int(((float(v) - vmin) / vspan) * len(palette))))
            fill = palette[idx]
        d = _poly_path(row.geometry)
        paths_svg.append(
            f'<path d="{d}" fill="{fill}" stroke="#FFFFFF" stroke-width="0.6">'
            f'<title>Ward {row["ward_id"]}: {v} {unit}</title></path>'
        )

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {int(w)} {int(h)}" '
        f'style="background:#F8FAFC;font-family:sans-serif">\n'
        f'<text x="20" y="28" font-size="15" font-weight="600" fill="#0F172A">{title}</text>\n'
        f'<text x="20" y="45" font-size="11" fill="#475569">Source: Copernicus GLO-30 DSM + DataMeet 141 KMC Wards | Range: {vmin:.2f} to {vmax:.2f} {unit}</text>\n'
        + "\n".join(paths_svg)
        + "\n</svg>\n"
    )
    out_path.write_text(svg, encoding="utf-8")
    return str(out_path)


def _render_monthly_rainfall_svg(monthly: list[dict[str, Any]], out_path: Path) -> str:
    """Render a zero-dependency SVG bar chart of 2024 monthly ERA5 rainfall."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 720, 340
    left, right, top, bottom = 55, 20, 45, 55
    plot_w = w - left - right
    plot_h = h - top - bottom
    max_mm = max((float(m["total_precip_mm"]) for m in monthly), default=1.0)
    bar_w = plot_w / max(1, len(monthly))

    bars: list[str] = []
    for i, m in enumerate(monthly):
        val = float(m["total_precip_mm"])
        bh = (val / max(1.0, max_mm)) * plot_h
        x = left + i * bar_w + 6
        y = top + plot_h - bh
        bw = max(8.0, bar_w - 12)
        bars.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="#0284C7" rx="2" />'
        )
        bars.append(
            f'<text x="{x + bw / 2:.1f}" y="{h - 32}" font-size="10" text-anchor="middle" fill="#334155">{m["month"][5:]}</text>'
        )
        bars.append(
            f'<text x="{x + bw / 2:.1f}" y="{y - 4:.1f}" font-size="9" text-anchor="middle" fill="#0F172A">{val:.0f}</text>'
        )

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        f'style="background:#FFFFFF;font-family:sans-serif">\n'
        f'<text x="20" y="24" font-size="14" font-weight="600" fill="#0F172A">Kolkata 2024 Monthly Rainfall (ERA5 ~25km Grid)</text>\n'
        f'<line x1="{left}" y1="{top + plot_h}" x2="{w - right}" y2="{top + plot_h}" stroke="#94A3B8" />\n'
        + "\n".join(bars)
        + "\n</svg>\n"
    )
    out_path.write_text(svg, encoding="utf-8")
    return str(out_path)


def run_m5_exploratory_analysis(root: Path | None = None) -> dict[str, Any]:
    """Run Module 5.3 reproducible exploratory spatial analysis."""
    paths = get_paths(root)
    curated_flood = paths.data_curated / "flood"
    wards_gdf = gpd.read_parquet(curated_flood / "kolkata_flood_features_wards.parquet")
    h3_7_gdf = gpd.read_parquet(curated_flood / "kolkata_flood_features_h3_res7.parquet")
    h3_8_gdf = gpd.read_parquet(curated_flood / "kolkata_flood_features_h3_res8.parquet")
    weather_path = paths.data_processed / "kolkata" / "kolkata_weather_hourly.parquet"

    # 1. Terrain distributions across scales (MAUP comparison)
    terrain_metrics = [
        ("elevation_mean_m", "m"),
        ("slope_mean_deg", "deg"),
        ("tpi_mean_m", "m"),
        ("sink_depth_mean_m", "m"),
        ("twi_mean", "index"),
        ("curvature_mean", "1/m"),
    ]
    distributions = {
        level_name: {
            col: _summarize_numeric(gdf[col], variable=col, unit=unit)
            for col, unit in terrain_metrics
            if col in gdf.columns
        }
        for level_name, gdf in (
            ("wards", wards_gdf),
            ("h3_res7", h3_7_gdf),
            ("h3_res8", h3_8_gdf),
        )
    }

    # 2. Low-lying & depression ward highlights
    lowest_elev_wards = (
        wards_gdf[["ward_id", "area_km2", "elevation_mean_m", "sink_depth_mean_m", "twi_mean"]]
        .sort_values("elevation_mean_m", ascending=True)
        .head(10)
        .to_dict(orient="records")
    )
    highest_twi_wards = (
        wards_gdf[["ward_id", "area_km2", "elevation_mean_m", "sink_depth_mean_m", "twi_mean"]]
        .sort_values("twi_mean", ascending=False)
        .head(10)
        .to_dict(orient="records")
    )
    highest_sink_wards = (
        wards_gdf[["ward_id", "area_km2", "elevation_mean_m", "sink_depth_mean_m", "twi_mean"]]
        .sort_values("sink_depth_mean_m", ascending=False)
        .head(10)
        .to_dict(orient="records")
    )

    # 3. Ward-level spatial correlations (area vs DSM elevation, sink depth, TWI)
    corr_pairs = [
        ("area_km2", "elevation_mean_m"),
        ("elevation_mean_m", "slope_mean_deg"),
        ("elevation_mean_m", "twi_mean"),
        ("slope_mean_deg", "twi_mean"),
        ("sink_depth_mean_m", "twi_mean"),
    ]
    spatial_correlations: list[dict[str, Any]] = []
    for x_col, y_col in corr_pairs:
        pair = wards_gdf[[x_col, y_col]].dropna()
        r_val, _ = stats.pearsonr(pair[x_col], pair[y_col])
        rho_val, _ = stats.spearmanr(pair[x_col], pair[y_col])
        spatial_correlations.append(
            {
                "x": x_col,
                "y": y_col,
                "n": int(len(pair)),
                "pearson_r": round(float(r_val), 4),
                "spearman_rho": round(float(rho_val), 4),
            }
        )

    # 4. Global Moran's I spatial autocorrelation (reusing M2.5 engine)
    prov_wards = DatasetProvenance(
        dataset_scope=DatasetScope.WARDS,
        dataset_id="kolkata_flood_features_wards",
        warehouse_view="kolkata_flood_features_wards",
        data_type=DataType.REAL_OBSERVED,
        availability_status="AVAILABLE",
        row_count=int(len(wards_gdf)),
        source="DataMeet KMC Wards + Copernicus GLO-30 DSM",
    )
    morans_results = {}
    for var, unit in (("elevation_mean_m", "m"), ("twi_mean", "index"), ("sink_depth_mean_m", "m")):
        m_res = compute_morans_i_from_geodataframe(
            wards_gdf,
            var,
            provenance=prov_wards,
            unit=unit,
            weights_type="queen_contiguity",
            permutations=199,
            random_seed=42,
        )
        morans_results[var] = {
            "morans_i": round(float(m_res.morans_i), 4) if m_res.morans_i is not None else None,
            "z_score": round(float(m_res.z_score_perm), 4) if m_res.z_score_perm is not None else None,
            "p_value": round(float(m_res.pseudo_p_value), 4) if m_res.pseudo_p_value is not None else None,
            "classification": m_res.clustering_pattern,
        }

    # 5. Rainfall seasonality
    rainfall = analyze_rainfall_seasonality(weather_path)

    # 6. Missing-data & hydrological computability audit
    missing_audit = {
        col: {
            "wards_null_count": int(wards_gdf[col].isna().sum()),
            "h3_res7_null_count": int(h3_7_gdf[col].isna().sum()),
            "h3_res8_null_count": int(h3_8_gdf[col].isna().sum()),
            "status": "UNAVAILABLE_NULL",
        }
        for col in (
            "waterway_length_km",
            "road_length_km",
            "built_up_fraction",
            "water_fraction",
            "wetland_fraction",
            "observed_flood_label",
        )
    }

    # 7. Render standalone SVG figures
    fig_dir = paths.root / "artifacts" / "reports" / "flood" / "figures"
    figures = {
        "ward_twi_choropleth_svg": _render_ward_choropleth_svg(
            wards_gdf,
            "twi_mean",
            "Kolkata KMC Wards — Mean D8 TWI Proxy",
            "TWI",
            fig_dir / "kolkata_ward_twi_choropleth.svg",
        ),
        "ward_sink_depth_choropleth_svg": _render_ward_choropleth_svg(
            wards_gdf,
            "sink_depth_mean_m",
            "Kolkata KMC Wards — Mean Morphological Sink Depth",
            "m",
            fig_dir / "kolkata_ward_sink_depth_choropleth.svg",
            palette=("#FFFBEB", "#FDE68A", "#F59E0B", "#D97706", "#92400E"),
        ),
        "monthly_rainfall_2024_svg": _render_monthly_rainfall_svg(
            rainfall["monthly"],
            fig_dir / "kolkata_2024_monthly_rainfall.svg",
        ),
    }

    report = {
        "stage": "M5.3_flood_exploratory_spatial_analysis",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "city_id": "kolkata",
        "source_datasets": {
            "wards": "data/curated/flood/kolkata_flood_features_wards.parquet",
            "h3_res7": "data/curated/flood/kolkata_flood_features_h3_res7.parquet",
            "h3_res8": "data/curated/flood/kolkata_flood_features_h3_res8.parquet",
            "rainfall": "data/processed/kolkata/kolkata_weather_hourly.parquet",
        },
        "maup_distributions": distributions,
        "lowest_elevation_wards": lowest_elev_wards,
        "highest_twi_wards": highest_twi_wards,
        "highest_sink_depth_wards": highest_sink_wards,
        "spatial_correlations_wards": spatial_correlations,
        "morans_i_wards": morans_results,
        "rainfall_seasonality_2024": rainfall,
        "missing_data_audit": missing_audit,
        "hydrological_computability": {
            "d8_twi_computed": True,
            "hand_computed": False,
            "hand_reason": "Height Above Nearest Drainage (HAND) cannot be validly calculated because kolkata_waterways is UNAVAILABLE (100% NULL).",
        },
        "figures": figures,
    }
    write_json(paths.root / "artifacts" / "reports" / "flood" / "m5_3_eda_report.json", report)
    return report
