"""Module 7.3 — Exploratory Data Analysis for NYC MTA Benchmark Ridership & Kolkata Transit Infra."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from scipy import stats

from urbanpulse.common.config import get_paths
from urbanpulse.geospatial.storage import write_json
from urbanpulse.transit.data_loader import (
    load_kolkata_transit_stops,
    load_kolkata_transit_ward_summary,
    load_nyc_ridership_aligned,
)


def _render_diurnal_svg(diurnal: list[dict[str, Any]], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h, pad_l, pad_b, pad_t = 700, 320, 55, 45, 50
    max_y = max([max(d["weekday_mean"], d["weekend_mean"]) for d in diurnal] + [1.0])
    step_x = (w - pad_l - 30) / max(1, len(diurnal) - 1)

    def _poly(key: str, color: str) -> str:
        pts = []
        for idx, d in enumerate(diurnal):
            x = pad_l + idx * step_x
            y = h - pad_b - (d[key] / max_y) * (h - pad_b - pad_t)
            pts.append(f"{x:.1f},{y:.1f}")
        return f'<polyline fill="none" stroke="{color}" stroke-width="2.2" points="{" ".join(pts)}"/>'

    x_labels = "".join(
        f'<text x="{pad_l + idx * step_x:.1f}" y="{h - pad_b + 15}" font-family="sans-serif" font-size="9" text-anchor="middle" fill="#334155">{d["hour_local"]:02d}</text>'
        for idx, d in enumerate(diurnal)
        if d["hour_local"] % 2 == 0
    )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        '<rect width="100%" height="100%" fill="#f8fafc"/>'
        '<text x="20" y="24" font-family="sans-serif" font-size="13" font-weight="bold" fill="#0f172a">'
        'NYC MTA Mean Hourly Ridership by Local Hour (Weekday vs. Weekend · BENCHMARK_CITY)</text>'
        '<text x="20" y="40" font-family="sans-serif" font-size="10" fill="#475569">'
        'Blue: Weekday | Orange: Weekend (2025-12-01 to 2026-11-30, 428 complexes, n=3,679,805 rows)</text>'
        + _poly("weekday_mean", "#2563eb")
        + _poly("weekend_mean", "#f97316")
        + x_labels
        + "</svg>"
    )
    out_path.write_text(svg, encoding="utf-8")


def _render_borough_svg(boroughs: list[dict[str, Any]], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h, pad_l, pad_b, pad_t = 640, 300, 110, 45, 50
    max_val = max([b["mean_ridership"] for b in boroughs] + [1.0])
    bar_h = (h - pad_b - pad_t) / max(1, len(boroughs))
    bars = []
    for idx, b in enumerate(boroughs):
        bw = (b["mean_ridership"] / max_val) * (w - pad_l - 60)
        y = pad_t + idx * bar_h + 6
        bars.append(f'<text x="{pad_l - 8}" y="{y + 16}" font-family="sans-serif" font-size="11" text-anchor="end" fill="#0f172a">{b["borough"]}</text>')
        bars.append(f'<rect x="{pad_l}" y="{y}" width="{bw:.1f}" height="{max(12.0, bar_h - 12):.1f}" fill="#0f766e" rx="3"/>')
        bars.append(f'<text x="{pad_l + bw + 6:.1f}" y="{y + 16}" font-family="sans-serif" font-size="10" fill="#334155">{b["mean_ridership"]:.1f}</text>')
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        '<rect width="100%" height="100%" fill="#f8fafc"/>'
        '<text x="20" y="24" font-family="sans-serif" font-size="13" font-weight="bold" fill="#0f172a">'
        'NYC MTA Mean Hourly Ridership per Station-Hour by Borough (BENCHMARK_CITY)</text>'
        + "".join(bars)
        + "</svg>"
    )
    out_path.write_text(svg, encoding="utf-8")


def run_m7_eda(*, root: Path | None = None) -> dict[str, Any]:
    """Execute Module 7.3 exploratory data analysis on NYC MTA & Kolkata infrastructure."""
    paths = get_paths(root)
    reports_dir = paths.root / "artifacts" / "reports" / "transit"
    figs_dir = reports_dir / "figures"

    df = load_nyc_ridership_aligned(root=root)
    ts_loc = pd.to_datetime(df["timestamp_local"]).dt.tz_convert("America/New_York")
    df["hour_local"] = ts_loc.dt.hour
    df["dow"] = ts_loc.dt.dayofweek
    df["is_weekend"] = df["dow"] >= 5
    df["month_label"] = ts_loc.dt.strftime("%Y-%m")

    # Station coverage cohorts (8,759 expected timeline hours)
    expected_hours = int(df["timestamp_utc"].nunique())
    stn_stats = (
        df.groupby(["station_complex_id", "station_complex", "borough"], as_index=False)
        .agg(
            obs_hours=("ridership", "count"),
            mean_ridership=("ridership", "mean"),
            median_ridership=("ridership", "median"),
            max_ridership=("ridership", "max"),
            mean_transfers=("transfers", "mean"),
        )
    )
    stn_stats["coverage_pct"] = (100.0 * stn_stats["obs_hours"] / max(1, expected_hours)).round(2)
    primary_stations = stn_stats[stn_stats["coverage_pct"] >= 95.0].copy()
    lower_cov_stations = stn_stats[stn_stats["coverage_pct"] < 95.0].sort_values("coverage_pct").copy()

    # Borough breakdown
    borough_df = (
        df.groupby("borough", as_index=False)
        .agg(
            station_count=("station_complex_id", "nunique"),
            row_count=("ridership", "count"),
            total_ridership=("ridership", "sum"),
            mean_ridership=("ridership", "mean"),
            total_transfers=("transfers", "sum"),
        )
        .sort_values("mean_ridership", ascending=False)
    )
    borough_summary = [
        {
            "borough": str(r.borough),
            "station_count": int(r.station_count),
            "row_count": int(r.row_count),
            "total_ridership": int(r.total_ridership),
            "mean_ridership": round(float(r.mean_ridership), 2),
            "transfer_ratio_pct": round(100.0 * float(r.total_transfers) / max(1.0, float(r.total_ridership)), 2),
        }
        for r in borough_df.itertuples(index=False)
    ]

    # Diurnal weekday vs weekend
    wk = df[~df["is_weekend"]].groupby("hour_local")["ridership"].mean()
    we = df[df["is_weekend"]].groupby("hour_local")["ridership"].mean()
    diurnal = [
        {
            "hour_local": int(h),
            "weekday_mean": round(float(wk.get(h, 0.0)), 2),
            "weekend_mean": round(float(we.get(h, 0.0)), 2),
        }
        for h in range(24)
    ]

    # Monthly seasonality
    mon_df = (
        df.groupby("month_label", as_index=False)
        .agg(row_count=("ridership", "count"), mean_ridership=("ridership", "mean"), total_ridership=("ridership", "sum"))
        .sort_values("month_label")
    )
    monthly = [
        {
            "month": str(r.month_label),
            "row_count": int(r.row_count),
            "mean_ridership": round(float(r.mean_ridership), 2),
            "total_ridership": int(r.total_ridership),
        }
        for r in mon_df.itertuples(index=False)
    ]

    # Outlier diagnostics (Tukey IQR)
    q1 = float(df["ridership"].quantile(0.25))
    q3 = float(df["ridership"].quantile(0.75))
    iqr = q3 - q1
    upper_fence = q3 + 1.5 * iqr
    outlier_cnt = int((df["ridership"] > upper_fence).sum())

    # City-wide hourly weather correlation (aggregated to city-hour to avoid pseudo-replication across 428 stations)
    city_hourly = (
        df.groupby("timestamp_utc", as_index=False)
        .agg(
            city_ridership=("ridership", "sum"),
            temperature_2m=("temperature_2m", "first"),
            precipitation=("precipitation", "first"),
            wind_speed_10m=("wind_speed_10m", "first"),
        )
        .dropna()
    )
    weather_corrs: dict[str, Any] = {}
    for wcol in ("temperature_2m", "precipitation", "wind_speed_10m"):
        r_val, _ = stats.pearsonr(city_hourly[wcol], city_hourly["city_ridership"])
        rho_val, _ = stats.spearmanr(city_hourly[wcol], city_hourly["city_ridership"])
        weather_corrs[wcol] = {
            "n_hours": int(len(city_hourly)),
            "pearson_r": round(float(r_val), 4),
            "spearman_rho": round(float(rho_val), 4),
        }

    # Kolkata infrastructure summary (strictly separated)
    kol_stops = load_kolkata_transit_stops(root=root)
    kol_wards = load_kolkata_transit_ward_summary(root=root)

    diurnal_svg = figs_dir / "nyc_mta_diurnal_weekday_weekend.svg"
    borough_svg = figs_dir / "nyc_mta_borough_monthly_ridership.svg"
    _render_diurnal_svg(diurnal, diurnal_svg)
    _render_borough_svg(borough_summary, borough_svg)

    report = {
        "stage": "M7_3_Transit_EDA",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "benchmark_city": "new_york_city",
        "timeline_hours": expected_hours,
        "dst_limitation": "DST_FALLBACK_UPSTREAM_COLLAPSED: 2026-11-01T05:00:00Z absent upstream; 8,759-hour UTC timeline preserved without fabrication.",
        "total_rows": int(len(df)),
        "station_cohorts": {
            "total_stations": int(len(stn_stats)),
            "primary_cohort_ge95pct": int(len(primary_stations)),
            "lower_coverage_lt95pct": int(len(lower_cov_stations)),
            "lowest_coverage_stations": [
                {
                    "station_complex_id": str(r.station_complex_id),
                    "station_complex": str(r.station_complex),
                    "borough": str(r.borough),
                    "obs_hours": int(r.obs_hours),
                    "coverage_pct": float(r.coverage_pct),
                }
                for r in lower_cov_stations.head(10).itertuples(index=False)
            ],
        },
        "overall_ridership_stats": {
            "mean": round(float(df["ridership"].mean()), 2),
            "median": round(float(df["ridership"].median()), 2),
            "std": round(float(df["ridership"].std()), 2),
            "q1": round(q1, 2),
            "q3": round(q3, 2),
            "tukey_upper_fence": round(upper_fence, 2),
            "tukey_high_outlier_rows": outlier_cnt,
            "max": float(df["ridership"].max()),
            "explicit_zero_rows": int((df["ridership"] == 0).sum()),
        },
        "borough_summary": borough_summary,
        "diurnal_profile": diurnal,
        "monthly_seasonality": monthly,
        "weather_relationships_city_hourly": {
            "spatial_note": "Single ECMWF ERA5 ~25 km grid point (40.7381N, -74.0425W), not station-specific weather. Correlations are non-causal.",
            "correlations": weather_corrs,
        },
        "kolkata_infrastructure_summary": {
            "city": "kolkata",
            "source_type": "INFRASTRUCTURE",
            "total_stops": int(len(kol_stops)),
            "wards_with_stops": int((kol_wards["total_transit_stops"] > 0).sum()),
            "ridership_records": 0,
        },
        "figures": {
            "diurnal_svg": str(diurnal_svg.relative_to(paths.root)),
            "borough_svg": str(borough_svg.relative_to(paths.root)),
        },
    }
    write_json(reports_dir / "m7_3_eda_report.json", report)
    return report
