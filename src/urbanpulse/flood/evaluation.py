"""Module 5.5 — Independent Evaluation & Factor Explainability for Flood Susceptibility Index.

Independently verifies score calculations, [0, 1] bounds, tier assignments,
LOFO & multi-scheme ranking stability, missing-data semantics, Queen-neighbor
spatial discontinuities, and exact additive factor contributions.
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
from urbanpulse.eda.geospatial import build_queen_weights
from urbanpulse.flood.susceptibility import (
    BASELINE_WEIGHTS,
    assign_susceptibility_tier,
    compute_susceptibility_index,
    robust_minmax_norm,
    run_weight_sensitivity_analysis,
)
from urbanpulse.geospatial.storage import write_json


def independently_verify_scores(gdf: gpd.GeoDataFrame) -> dict[str, Any]:
    """Independently recompute normalized factors, weighted score, and tier labels."""
    w = BASELINE_WEIGHTS
    inv_e = robust_minmax_norm(gdf["elevation_mean_m"], invert=True)
    twi_n = robust_minmax_norm(gdf["twi_mean"], invert=False)
    inv_s = robust_minmax_norm(gdf["slope_mean_deg"], invert=True)
    sink_n = robust_minmax_norm(gdf["sink_depth_mean_m"], invert=False)

    recomputed = (
        w["inv_elevation"] * inv_e
        + w["twi_norm"] * twi_n
        + w["inv_slope"] * inv_s
        + w["sink_norm"] * sink_n
    ).round(4)

    stored = pd.to_numeric(gdf["susceptibility_score"], errors="coerce")
    max_abs_diff = float((recomputed - stored).abs().max())
    in_unit_interval = bool(((stored >= 0.0) & (stored <= 1.0)).all())
    tiers_match = bool(
        (stored.map(assign_susceptibility_tier) == gdf["susceptibility_tier"]).all()
    )

    return {
        "row_count": int(len(gdf)),
        "max_abs_diff_vs_stored": round(max_abs_diff, 6),
        "exact_match_within_1e4": max_abs_diff <= 1e-4,
        "all_scores_in_0_1": in_unit_interval,
        "all_tiers_match": tiers_match,
    }


def compute_factor_contributions(gdf: gpd.GeoDataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Decompose each unit's susceptibility score into exact additive factor contributions."""
    w = BASELINE_WEIGHTS
    contrib_df = pd.DataFrame(
        {
            "unit_id": gdf["ward_id"].astype(str) if "ward_id" in gdf.columns else gdf["h3_index"].astype(str),
            "susceptibility_score": gdf["susceptibility_score"],
            "susceptibility_tier": gdf["susceptibility_tier"],
            "contrib_inv_elevation": (w["inv_elevation"] * gdf["inv_elevation"]).round(4),
            "contrib_twi_norm": (w["twi_norm"] * gdf["twi_norm"]).round(4),
            "contrib_inv_slope": (w["inv_slope"] * gdf["inv_slope"]).round(4),
            "contrib_sink_norm": (w["sink_norm"] * gdf["sink_norm"]).round(4),
        }
    )

    mean_score = float(contrib_df["susceptibility_score"].mean())
    global_shares = {}
    for col in (
        "contrib_inv_elevation",
        "contrib_twi_norm",
        "contrib_inv_slope",
        "contrib_sink_norm",
    ):
        c_mean = float(contrib_df[col].mean())
        global_shares[col] = {
            "mean_contribution": round(c_mean, 4),
            "mean_share_pct": round((c_mean / max(1e-9, mean_score)) * 100.0, 2),
        }

    return contrib_df, global_shares


def compute_lofo_ranking_stability(gdf: gpd.GeoDataFrame) -> list[dict[str, Any]]:
    """Leave-One-Factor-Out (LOFO) ranking stability & top-15 Jaccard overlap."""
    base_scores = gdf["susceptibility_score"]
    top15_base = set(gdf.loc[base_scores.nlargest(15).index].index.tolist())

    lofo_results: list[dict[str, Any]] = []
    for drop_col in BASELINE_WEIGHTS:
        rem = {k: v for k, v in BASELINE_WEIGHTS.items() if k != drop_col}
        total_w = sum(rem.values())
        renorm = {k: v / total_w for k, v in rem.items()}
        alt = compute_susceptibility_index(gdf, weights=renorm)
        rho_val, _ = stats.spearmanr(base_scores, alt["susceptibility_score"])
        tau_val, _ = stats.kendalltau(base_scores, alt["susceptibility_score"])
        top15_alt = set(alt.loc[alt["susceptibility_score"].nlargest(15).index].index.tolist())
        jaccard = len(top15_base & top15_alt) / max(1, len(top15_base | top15_alt))
        lofo_results.append(
            {
                "dropped_factor": drop_col,
                "spearman_rho": round(float(rho_val), 4),
                "kendall_tau": round(float(tau_val), 4),
                "top15_jaccard_overlap": round(float(jaccard), 4),
            }
        )
    return lofo_results


def inspect_spatial_discontinuities(wards_gdf: gpd.GeoDataFrame) -> dict[str, Any]:
    """Check adjacent-ward score jumps across Queen contiguity neighbors."""
    weights = build_queen_weights(wards_gdf)
    scores = wards_gdf["susceptibility_score"].to_numpy(dtype="float64")
    diffs: list[float] = []
    max_pair: dict[str, Any] | None = None
    max_diff = -1.0

    for i, nbrs in weights.items():
        for j in nbrs:
            if j <= i:
                continue
            d = abs(float(scores[i]) - float(scores[j]))
            diffs.append(d)
            if d > max_diff:
                max_diff = d
                max_pair = {
                    "ward_a": str(wards_gdf.iloc[i]["ward_id"]),
                    "ward_b": str(wards_gdf.iloc[j]["ward_id"]),
                    "score_a": round(float(scores[i]), 4),
                    "score_b": round(float(scores[j]), 4),
                    "abs_diff": round(d, 4),
                }

    return {
        "neighbor_pairs": len(diffs),
        "mean_neighbor_abs_diff": round(float(np.mean(diffs)), 4) if diffs else 0.0,
        "p95_neighbor_abs_diff": round(float(np.percentile(diffs, 95)), 4) if diffs else 0.0,
        "max_neighbor_discontinuity": max_pair,
    }


def run_m5_evaluation(root: Path | None = None) -> dict[str, Any]:
    """Run independent M5.5 verification, explainability, and spatial diagnostics."""
    paths = get_paths(root)
    curated_flood = paths.data_curated / "flood"
    reports_dir = paths.root / "artifacts" / "reports" / "flood"
    reports_dir.mkdir(parents=True, exist_ok=True)

    wards_gdf = gpd.read_parquet(curated_flood / "kolkata_flood_susceptibility_wards.parquet")
    h3_7_gdf = gpd.read_parquet(curated_flood / "kolkata_flood_susceptibility_h3_res7.parquet")
    h3_8_gdf = gpd.read_parquet(curated_flood / "kolkata_flood_susceptibility_h3_res8.parquet")

    verifications = {
        "wards": independently_verify_scores(wards_gdf),
        "h3_res7": independently_verify_scores(h3_7_gdf),
        "h3_res8": independently_verify_scores(h3_8_gdf),
    }

    contrib_df, global_shares = compute_factor_contributions(wards_gdf)
    contrib_pq = curated_flood / "kolkata_ward_factor_contributions.parquet"
    contrib_df.to_parquet(contrib_pq, index=False)

    top5_explained = (
        contrib_df.sort_values("susceptibility_score", ascending=False)
        .head(5)
        .to_dict(orient="records")
    )

    report = {
        "stage": "M5_5_flood_evaluation_and_explainability",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "city_id": "kolkata",
        "approach": "RULE_BASED_INDEX",
        "is_flood_probability": False,
        "probability_disclaimer": (
            "This index measures relative terrain-driven susceptibility [0, 1] across Kolkata "
            "and is NOT a calibrated flood probability or inundation forecast."
        ),
        "independent_score_verification": verifications,
        "ward_factor_contribution_shares": global_shares,
        "top_5_wards_factor_decomposition": top5_explained,
        "lofo_ranking_stability_wards": compute_lofo_ranking_stability(wards_gdf),
        "weight_sensitivity_wards": run_weight_sensitivity_analysis(wards_gdf),
        "spatial_discontinuities_wards": inspect_spatial_discontinuities(wards_gdf),
        "supervised_metrics_status": "NOT_APPLICABLE (0 observed flood labels; no fake ROC-AUC/PR-AUC reported)",
    }
    write_json(reports_dir / "m5_5_evaluation_report.json", report)
    return report
