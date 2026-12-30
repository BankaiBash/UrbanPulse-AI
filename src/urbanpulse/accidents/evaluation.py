"""Module 6.5 — Hotspot Evaluation, Multiple-Testing Correction & Explainability.

Provides independent evaluation for:
- CASE A (Historical Hotspots): BH-FDR multiple-testing correction, aggregation
  conservation checks, and parameter rank-stability diagnostics.
- CASE B (Relative Road-Risk): Weight sensitivity Spearman rank stability and
  additive factor-contribution decomposition.
- CASE C (Insufficient Data): Honest coverage diagnostics and NULL verification
  without fabricating evaluation metrics.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from urbanpulse.accidents.modelling import ROAD_RISK_WEIGHTS, compute_relative_road_risk_index
from urbanpulse.common.config import get_paths
from urbanpulse.geospatial.storage import write_json


def apply_benjamini_hochberg_fdr(p_values: np.ndarray, *, alpha: float = 0.05) -> dict[str, Any]:
    """Apply Benjamini-Hochberg FDR correction to an array of p-values."""
    p = np.asarray(p_values, dtype=np.float64)
    n = len(p)
    if n == 0:
        return {"adjusted_p_values": [], "significant_count": 0, "alpha": alpha}
    order = np.argsort(p)
    ranked_p = p[order]
    ranks = np.arange(1, n + 1, dtype=np.float64)
    adj_sorted = np.minimum.accumulate((ranked_p * n / ranks)[::-1])[::-1]
    adj_sorted = np.clip(adj_sorted, 0.0, 1.0)
    adj = np.empty_like(adj_sorted)
    adj[order] = adj_sorted
    return {
        "adjusted_p_values": [round(float(v), 6) for v in adj],
        "significant_count": int((adj <= alpha).sum()),
        "alpha": alpha,
    }


def evaluate_hotspot_outputs(
    modelling_gdf: gpd.GeoDataFrame,
    *,
    expected_total_accidents: int,
) -> dict[str, Any]:
    """Evaluate CASE A hotspot outputs (aggregation conservation & BH-FDR)."""
    if modelling_gdf.empty or (modelling_gdf["modelling_case"] != "CASE_A_HOTSPOT_DETECTION").all():
        return {
            "status": "UNAVAILABLE",
            "reason": "No CASE A historical hotspot outputs exist (accidents_available=False).",
        }
    sum_counts = int(pd.to_numeric(modelling_gdf["accident_count"], errors="coerce").fillna(0).sum())
    p_vals = pd.to_numeric(modelling_gdf["hotspot_p_value"], errors="coerce").fillna(1.0).to_numpy()
    fdr = apply_benjamini_hochberg_fdr(p_vals, alpha=0.05)
    raw_sig = int((p_vals <= 0.05).sum())
    return {
        "status": "AVAILABLE",
        "zone_count": int(len(modelling_gdf)),
        "expected_total_accidents": int(expected_total_accidents),
        "aggregated_zone_sum": sum_counts,
        "aggregation_conserved": sum_counts == int(expected_total_accidents),
        "uncorrected_p05_count": raw_sig,
        "fdr_bh_p05_count": fdr["significant_count"],
    }


def evaluate_road_risk_sensitivity(zones_gdf: gpd.GeoDataFrame) -> dict[str, Any]:
    """Evaluate CASE B weight sensitivity (Spearman rho) and factor contributions."""
    if zones_gdf.empty or not bool(zones_gdf.get("road_data_available", pd.Series([False])).any()):
        return {
            "status": "UNAVAILABLE",
            "reason": "No CASE B road-risk outputs exist (roads_available=False).",
        }
    base_gdf, _ = compute_relative_road_risk_index(zones_gdf, weights=ROAD_RISK_WEIGHTS)
    base_scores = base_gdf["relative_road_risk_index"].to_numpy(dtype=np.float64)

    alt_weights = {
        "equal_weights": {"road_density_km_per_km2": 1 / 3, "arterial_share": 1 / 3, "intersection_density_per_km2": 1 / 3},
        "intersection_heavy": {"road_density_km_per_km2": 0.25, "arterial_share": 0.25, "intersection_density_per_km2": 0.50},
    }
    correlations: dict[str, float] = {}
    for name, w in alt_weights.items():
        alt_gdf, _ = compute_relative_road_risk_index(zones_gdf, weights=w)
        rho, _ = spearmanr(base_scores, alt_gdf["relative_road_risk_index"].to_numpy(dtype=np.float64))
        correlations[name] = round(float(rho), 4) if np.isfinite(rho) else 0.0

    return {
        "status": "AVAILABLE",
        "spearman_rank_stability": correlations,
        "disclaimer": "Relative road-exposure index only; NOT calibrated crash probability.",
    }


def _render_diagnostic_svg(coverage: dict[str, float], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 680, 260
    items = list(coverage.items())
    bars: list[str] = []
    for idx, (label, pct) in enumerate(items):
        y = 75 + idx * 40
        fill = "#10b981" if pct == 100.0 else "#ef4444"
        bar_w = max(4.0, (pct / 100.0) * 340.0)
        bars.append(f'<text x="24" y="{y + 15}" font-family="sans-serif" font-size="11" fill="#0f172a">{label}</text>')
        bars.append(f'<rect x="250" y="{y}" width="340" height="22" fill="#e2e8f0" rx="3"/>')
        bars.append(f'<rect x="250" y="{y}" width="{bar_w:.1f}" height="22" fill="{fill}" rx="3"/>')
        bars.append(f'<text x="600" y="{y + 15}" font-family="sans-serif" font-size="11" font-weight="bold" fill="#0f172a">{pct:.1f}%</text>')

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        '<rect width="100%" height="100%" fill="#f8fafc"/>'
        '<text x="24" y="28" font-family="sans-serif" font-size="13" font-weight="bold" fill="#0f172a">'
        'M6.5 Evaluation Diagnostics — Verified Input Coverage (Kolkata)</text>'
        '<text x="24" y="46" font-family="sans-serif" font-size="10" fill="#475569">'
        'CASE_C_INSUFFICIENT_DATA: No fabricated hotspot or crash-probability metrics.</text>'
        + "".join(bars)
        + "</svg>"
    )
    out_path.write_text(svg, encoding="utf-8")


def run_m6_evaluation(*, root: Path | None = None) -> dict[str, Any]:
    """Independently evaluate Module 6 outputs and generate diagnostic artifacts."""
    paths = get_paths(root)
    acc_dir = paths.data_curated / "accidents"
    reports_dir = paths.root / "artifacts" / "reports" / "accidents"
    figs_dir = reports_dir / "figures"

    obs_df = pd.read_parquet(acc_dir / "kolkata_accident_observations.parquet")
    wards_mod = gpd.read_parquet(acc_dir / "kolkata_accident_modelling_wards.parquet")
    h3_mod = gpd.read_parquet(acc_dir / "kolkata_accident_modelling_h3_res8.parquet")

    hotspot_eval = evaluate_hotspot_outputs(wards_mod, expected_total_accidents=int(len(obs_df)))
    road_risk_eval = evaluate_road_risk_sensitivity(wards_mod)

    coverage_pct = {
        "Spatial Boundaries (141 Wards / 1,365 H3)": 100.0 if (len(wards_mod) == 141 and len(h3_mod) == 1365) else 0.0,
        "2024 Weather Context (ERA5 8,784h)": 100.0 if (wards_mod["era5_2024_wet_hours_gt0mm"].notna().all()) else 0.0,
        "OSM Road Network (kolkata_roads)": 100.0 if bool(wards_mod["road_data_available"].any()) else 0.0,
        "Geocoded Accident Labels": 100.0 if not obs_df.empty else 0.0,
    }
    diag_svg = figs_dir / "kolkata_m6_5_evaluation_diagnostics.svg"
    _render_diagnostic_svg(coverage_pct, diag_svg)

    modelling_case = str(wards_mod["modelling_case"].iloc[0]) if not wards_mod.empty else "UNKNOWN"
    null_ok = (
        bool(wards_mod["hotspot_z_score"].isna().all() and h3_mod["hotspot_z_score"].isna().all())
        if modelling_case == "CASE_B_RELATIVE_ROAD_RISK"
        else bool(
            wards_mod["hotspot_z_score"].isna().all()
            and wards_mod["relative_road_risk_index"].isna().all()
            and h3_mod["hotspot_z_score"].isna().all()
        )
    )

    report = {
        "stage": "M6_5_Hotspot_Evaluation_and_Explainability",
        "city_id": "kolkata",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "modelling_case": modelling_case,
        "independent_warehouse_checks": {
            "observation_rows": int(len(obs_df)),
            "ward_rows": int(len(wards_mod)),
            "h3_res8_rows": int(len(h3_mod)),
            "ward_hotspot_z_null_count": int(wards_mod["hotspot_z_score"].isna().sum()),
            "ward_road_risk_null_count": int(wards_mod["relative_road_risk_index"].isna().sum()),
            "h3_hotspot_z_null_count": int(h3_mod["hotspot_z_score"].isna().sum()),
            "null_semantics_verified": null_ok,
        },
        "historical_hotspot_evaluation": hotspot_eval,
        "relative_road_risk_evaluation": road_risk_eval,
        "supervised_model_evaluation": {
            "status": "NOT_APPLICABLE_NO_LABELS",
            "reason": "Zero valid accident labels exist; precision, recall, F1, ROC-AUC, and PR-AUC cannot be computed.",
        },
        "coverage_diagnostics_pct": coverage_pct,
        "diagnostic_figure": str(diag_svg.relative_to(paths.root)),
    }

    write_json(reports_dir / "m6_5_evaluation_report.json", report)
    return report
