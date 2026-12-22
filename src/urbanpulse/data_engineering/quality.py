"""Documented, reproducible Data Quality Score calculation (0–100)."""

from __future__ import annotations

from typing import Any

FORMULA_DESCRIPTION = (
    "Score = 0.30 × Completeness + 0.20 × Uniqueness + "
    "0.25 × Schema&TimestampValidity + 0.15 × Plausibility + 0.10 × SpatialValidity"
)


def compute_quality_score(
    schema_report: dict[str, Any],
    missing_report: dict[str, Any],
    duplicate_report: dict[str, Any],
    timestamp_report: dict[str, Any],
    outlier_report: dict[str, Any],
    coord_report: dict[str, Any],
) -> dict[str, Any]:
    """Compute a transparent weighted Data Quality Score from real diagnostic reports."""
    completeness = max(0.0, min(100.0, 100.0 - float(missing_report["overall_missing_pct"])))
    uniqueness = max(0.0, min(100.0, 100.0 - float(duplicate_report["key_duplicate_pct"])))

    req_cols = schema_report.get("required_columns", [])
    miss_cols = schema_report.get("missing_columns", [])
    schema_pct = (
        ((len(req_cols) - len(miss_cols)) / len(req_cols) * 100.0)
        if req_cols
        else 100.0
    )
    ts_pct = float(timestamp_report.get("validity_pct", 0.0))
    schema_and_ts = 0.5 * schema_pct + 0.5 * ts_pct

    # Physical range violations carry full penalty; statistical IQR outliers carry a gentle
    # capped penalty (max 15 pts) because extreme monsoon/winter events can be genuine.
    range_pct = float(outlier_report.get("range_violation_pct", 0.0))
    iqr_pct = float(outlier_report.get("iqr_outlier_pct", 0.0))
    plausibility = max(0.0, min(100.0, 100.0 - (range_pct * 5.0) - min(15.0, iqr_pct * 0.5)))

    spatial_applicable = bool(coord_report.get("applicable", False))
    if spatial_applicable:
        spatial = max(0.0, min(100.0, float(coord_report.get("validity_pct", 0.0))))
        weights = {
            "completeness": 0.30,
            "uniqueness": 0.20,
            "schema_and_timestamp": 0.25,
            "plausibility": 0.15,
            "spatial": 0.10,
        }
    else:
        spatial = 100.0
        # Redistribute spatial weight proportionally when dataset has no coordinates
        weights = {
            "completeness": 0.3333,
            "uniqueness": 0.2222,
            "schema_and_timestamp": 0.2778,
            "plausibility": 0.1667,
            "spatial": 0.0,
        }

    overall = (
        weights["completeness"] * completeness
        + weights["uniqueness"] * uniqueness
        + weights["schema_and_timestamp"] * schema_and_ts
        + weights["plausibility"] * plausibility
        + weights["spatial"] * spatial
    )
    overall = round(max(0.0, min(100.0, overall)), 1)

    if overall >= 90:
        grade = "A"
        label = "Production-Ready"
    elif overall >= 75:
        grade = "B"
        label = "Usable with Review"
    elif overall >= 60:
        grade = "C"
        label = "Needs Remediation"
    else:
        grade = "D"
        label = "Poor Quality"

    return {
        "overall_score": overall,
        "grade": grade,
        "label": label,
        "formula": FORMULA_DESCRIPTION,
        "spatial_weight_applied": spatial_applicable,
        "components": [
            {
                "name": "Completeness",
                "weight_pct": round(weights["completeness"] * 100, 1),
                "score": round(completeness, 1),
                "detail": f"{missing_report['overall_missing_pct']}% missing cells",
            },
            {
                "name": "Uniqueness",
                "weight_pct": round(weights["uniqueness"] * 100, 1),
                "score": round(uniqueness, 1),
                "detail": f"{duplicate_report['key_duplicate_rows']} key duplicate rows ({duplicate_report['key_duplicate_pct']}%)",
            },
            {
                "name": "Schema & Timestamps",
                "weight_pct": round(weights["schema_and_timestamp"] * 100, 1),
                "score": round(schema_and_ts, 1),
                "detail": (
                    f"{len(miss_cols)} missing required cols; "
                    f"{timestamp_report['validity_pct']}% valid timestamps"
                ),
            },
            {
                "name": "Plausibility",
                "weight_pct": round(weights["plausibility"] * 100, 1),
                "score": round(plausibility, 1),
                "detail": (
                    f"{outlier_report['total_range_violations']} range violations; "
                    f"{outlier_report['total_iqr_outliers']} IQR outliers (flagged, preserved)"
                ),
            },
            {
                "name": "Spatial Validity",
                "weight_pct": round(weights["spatial"] * 100, 1),
                "score": round(spatial, 1),
                "detail": (
                    f"{coord_report['validity_pct']}% valid Kolkata coords"
                    if spatial_applicable
                    else "Not applicable (no coordinate columns)"
                ),
            },
        ],
    }
