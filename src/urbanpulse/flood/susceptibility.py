"""Module 5.4 — Transparent Relative Urban Flood Susceptibility Index.

Because zero credible observed flood labels exist in the warehouse, this module
implements a transparent, rule-based Multi-Criteria Susceptibility Index
(`RULE_BASED_INDEX`, 0.0–1.0) rather than a fabricated supervised classifier.
Outputs are explicitly labeled as relative terrain-driven susceptibility,
NOT calibrated flood probability.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy import stats

from urbanpulse.common.config import get_paths
from urbanpulse.geospatial.storage import (
    register_duckdb_geo_view,
    save_geodata,
    sha256_file,
    write_json,
)

BASELINE_WEIGHTS: dict[str, float] = {
    "inv_elevation": 0.25,
    "twi_norm": 0.30,
    "inv_slope": 0.20,
    "sink_norm": 0.25,
}

SENSITIVITY_SCHEMES: dict[str, dict[str, float]] = {
    "equal_weights": {"inv_elevation": 0.25, "twi_norm": 0.25, "inv_slope": 0.25, "sink_norm": 0.25},
    "twi_drainage_heavy": {"inv_elevation": 0.15, "twi_norm": 0.45, "inv_slope": 0.15, "sink_norm": 0.25},
    "depression_heavy": {"inv_elevation": 0.20, "twi_norm": 0.25, "inv_slope": 0.15, "sink_norm": 0.40},
    "elevation_heavy": {"inv_elevation": 0.40, "twi_norm": 0.25, "inv_slope": 0.15, "sink_norm": 0.20},
}


def robust_minmax_norm(series: pd.Series, *, invert: bool = False) -> pd.Series:
    """Normalize series to [0, 1] using 5th–95th percentile bounds to resist DSM outliers."""
    s = pd.to_numeric(series, errors="coerce").astype("float64")
    valid = s.dropna()
    if valid.empty:
        return pd.Series(np.nan, index=series.index, dtype="float64")

    p5 = float(np.percentile(valid, 5.0))
    p95 = float(np.percentile(valid, 95.0))
    span = p95 - p5
    if span <= 1e-12:
        norm = pd.Series(0.5, index=series.index, dtype="float64").where(s.notna(), np.nan)
    else:
        norm = ((s - p5) / span).clip(0.0, 1.0)
    return (1.0 - norm) if invert else norm


def assign_susceptibility_tier(score: float | None) -> str:
    """Map relative [0, 1] susceptibility score to interpretable risk tiers."""
    if score is None or not np.isfinite(score):
        return "INSUFFICIENT_DATA"
    if score < 0.25:
        return "LOW"
    if score < 0.50:
        return "MODERATE"
    if score < 0.75:
        return "HIGH"
    return "VERY_HIGH"


def compute_susceptibility_index(
    gdf: gpd.GeoDataFrame,
    *,
    weights: dict[str, float] | None = None,
    min_available_weight: float = 0.50,
) -> gpd.GeoDataFrame:
    """Compute relative flood susceptibility index and handle missing factors explicitly."""
    w = weights or BASELINE_WEIGHTS
    if abs(sum(w.values()) - 1.0) > 1e-6:
        raise ValueError(f"Weights must sum to 1.0 (got {sum(w.values())}).")

    out = gdf.copy()
    out["inv_elevation"] = robust_minmax_norm(out["elevation_mean_m"], invert=True)
    out["twi_norm"] = robust_minmax_norm(out["twi_mean"], invert=False)
    out["inv_slope"] = robust_minmax_norm(out["slope_mean_deg"], invert=True)
    out["sink_norm"] = robust_minmax_norm(out["sink_depth_mean_m"], invert=False)

    factor_cols = list(w.keys())
    scores: list[float | None] = []
    tiers: list[str] = []
    avail_weights: list[float] = []

    for _, row in out[factor_cols].iterrows():
        num = 0.0
        den = 0.0
        for col, weight in w.items():
            val = row[col]
            if pd.notna(val) and np.isfinite(float(val)):
                num += weight * float(val)
                den += weight
        avail_weights.append(round(den, 4))
        if den < min_available_weight or den <= 0.0:
            scores.append(None)
            tiers.append("INSUFFICIENT_DATA")
        else:
            sc = round(num / den, 4)
            scores.append(sc)
            tiers.append(assign_susceptibility_tier(sc))

    out["available_factor_weight"] = avail_weights
    out["susceptibility_score"] = pd.Series(scores, index=out.index, dtype="float64")
    out["susceptibility_tier"] = tiers
    out["score_type"] = "RELATIVE_SUSCEPTIBILITY_INDEX"
    out["provenance_class"] = "RULE_BASED_INDEX"
    out["is_flood_probability"] = False
    return out


def run_weight_sensitivity_analysis(gdf: gpd.GeoDataFrame) -> list[dict[str, Any]]:
    """Compare baseline index rankings & tiers against alternative weighting schemes."""
    base = compute_susceptibility_index(gdf, weights=BASELINE_WEIGHTS)
    base_scores = base["susceptibility_score"]
    base_ranks = base_scores.rank(ascending=False, method="min")

    results: list[dict[str, Any]] = []
    for name, alt_weights in SENSITIVITY_SCHEMES.items():
        alt = compute_susceptibility_index(gdf, weights=alt_weights)
        pair = pd.DataFrame({"b": base_scores, "a": alt["susceptibility_score"]}).dropna()
        rho_val, _ = stats.spearmanr(pair["b"], pair["a"])
        alt_ranks = alt["susceptibility_score"].rank(ascending=False, method="min")
        max_rank_shift = int((base_ranks - alt_ranks).abs().max())
        tier_agree_pct = round(
            float((base["susceptibility_tier"] == alt["susceptibility_tier"]).mean()) * 100.0,
            2,
        )
        results.append(
            {
                "scheme": name,
                "weights": alt_weights,
                "n_units": int(len(pair)),
                "spearman_rho_vs_baseline": round(float(rho_val), 4),
                "tier_agreement_pct": tier_agree_pct,
                "max_rank_shift": max_rank_shift,
            }
        )
    return results


def run_m5_susceptibility_modelling(root: Path | None = None) -> dict[str, Any]:
    """Generate ward and H3 relative susceptibility indices, sensitivity, and DuckDB views."""
    paths = get_paths(root)
    curated_flood = paths.data_curated / "flood"
    reports_dir = paths.root / "artifacts" / "reports" / "flood"
    reports_dir.mkdir(parents=True, exist_ok=True)

    levels = {
        "wards": (
            curated_flood / "kolkata_flood_features_wards.parquet",
            curated_flood / "kolkata_flood_susceptibility_wards.parquet",
            curated_flood / "kolkata_flood_susceptibility_wards.geojson",
            "kolkata_flood_susceptibility_wards",
        ),
        "h3_res7": (
            curated_flood / "kolkata_flood_features_h3_res7.parquet",
            curated_flood / "kolkata_flood_susceptibility_h3_res7.parquet",
            curated_flood / "kolkata_flood_susceptibility_h3_res7.geojson",
            "kolkata_flood_susceptibility_h3_res7",
        ),
        "h3_res8": (
            curated_flood / "kolkata_flood_features_h3_res8.parquet",
            curated_flood / "kolkata_flood_susceptibility_h3_res8.parquet",
            curated_flood / "kolkata_flood_susceptibility_h3_res8.geojson",
            "kolkata_flood_susceptibility_h3_res8",
        ),
    }

    level_summaries: dict[str, Any] = {}
    sensitivity_by_level: dict[str, Any] = {}
    top_wards: list[dict[str, Any]] = []

    for lvl, (in_pq, out_pq, out_gj, view_name) in levels.items():
        gdf = gpd.read_parquet(in_pq)
        scored = compute_susceptibility_index(gdf, weights=BASELINE_WEIGHTS)
        sizes = save_geodata(scored, parquet_path=out_pq, geojson_path=out_gj)
        register_duckdb_geo_view(view_name, out_pq, root=root)

        tier_counts = scored["susceptibility_tier"].value_counts().to_dict()
        level_summaries[lvl] = {
            "row_count": int(len(scored)),
            "parquet": str(out_pq.relative_to(paths.root)),
            "parquet_sha256": sha256_file(out_pq),
            "geojson": str(out_gj.relative_to(paths.root)),
            "duckdb_view": view_name,
            "score_mean": round(float(scored["susceptibility_score"].mean()), 4),
            "score_median": round(float(scored["susceptibility_score"].median()), 4),
            "score_min": round(float(scored["susceptibility_score"].min()), 4),
            "score_max": round(float(scored["susceptibility_score"].max()), 4),
            "tier_counts": {str(k): int(v) for k, v in tier_counts.items()},
            **sizes,
        }
        sensitivity_by_level[lvl] = run_weight_sensitivity_analysis(gdf)

        if lvl == "wards":
            top_wards = (
                scored[
                    [
                        "ward_id",
                        "susceptibility_score",
                        "susceptibility_tier",
                        "elevation_mean_m",
                        "twi_mean",
                        "slope_mean_deg",
                        "sink_depth_mean_m",
                    ]
                ]
                .sort_values("susceptibility_score", ascending=False)
                .head(10)
                .to_dict(orient="records")
            )

    summary = {
        "stage": "M5_4_flood_susceptibility_modelling",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "city_id": "kolkata",
        "selected_approach": "RULE_BASED_INDEX",
        "reason": (
            "Zero credible observed flood labels exist in the warehouse; supervised ML cannot be "
            "trained without fabricating labels. Implemented a transparent, normalized 4-factor "
            "hydrological terrain index (NOT calibrated flood probability)."
        ),
        "is_flood_probability": False,
        "baseline_weights": BASELINE_WEIGHTS,
        "tier_thresholds": {
            "LOW": "[0.00, 0.25)",
            "MODERATE": "[0.25, 0.50)",
            "HIGH": "[0.50, 0.75)",
            "VERY_HIGH": "[0.75, 1.00]",
        },
        "excluded_unavailable_factors": [
            "waterway_proximity (kolkata_waterways = NULL)",
            "road_density (kolkata_roads = NULL)",
            "impervious_built_up_fraction (ESA WorldCover = NULL)",
        ],
        "levels": level_summaries,
        "top_10_susceptible_wards": top_wards,
        "sensitivity_analysis": sensitivity_by_level,
    }
    write_json(reports_dir / "m5_4_susceptibility_summary.json", summary)
    return summary
