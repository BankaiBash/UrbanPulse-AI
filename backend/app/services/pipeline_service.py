"""Real data pipeline service backing the Data Pipeline Monitor API."""

from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path
from typing import Any

from urbanpulse.common.config import get_paths, get_repo_root, load_city_config, load_env_file
from urbanpulse.data_engineering.ingestion import find_latest_raw_file
from urbanpulse.data_engineering.pipeline import run_pipeline
from urbanpulse.data_engineering.schemas import DATASET_REGISTRY, get_dataset_spec


def _report_dir(dataset_id: str, root: Path | None = None) -> Path:
    return get_paths(root).artifacts_reports / dataset_id


def load_saved_report(dataset_id: str, root: Path | None = None) -> dict[str, Any] | None:
    report_path = _report_dir(dataset_id, root) / "quality_report.json"
    if not report_path.exists():
        return None
    return json.loads(report_path.read_text(encoding="utf-8"))


def list_datasets(root: Path | None = None) -> list[dict[str, Any]]:
    """Return catalog metadata enriched with real local ingestion/report state."""
    base = root or get_repo_root()
    load_env_file(base)
    summaries: list[dict[str, Any]] = []
    for dataset_id, spec in DATASET_REGISTRY.items():
        city = load_city_config(spec.city_id, root=base)
        raw_file = find_latest_raw_file(dataset_id, city.city_id, root=base)
        report = load_saved_report(dataset_id, root=base)
        api_key_configured = True
        if spec.api_key_env_var:
            api_key_configured = bool(os.getenv(spec.api_key_env_var, "").strip())

        summaries.append(
            {
                "dataset_id": spec.dataset_id,
                "display_name": spec.display_name,
                "description": spec.description,
                "city_id": city.city_id,
                "city_display_name": city.display_name,
                "source_name": spec.source_name,
                "source_url": spec.source_url,
                "license": spec.license,
                "data_type": spec.data_type.value,
                "module": spec.module,
                "temporal_resolution": spec.temporal_resolution,
                "spatial_resolution": spec.spatial_resolution,
                "ingestion_mode": spec.ingestion_mode,
                "api_key_env_var": spec.api_key_env_var,
                "api_key_configured": api_key_configured,
                "default_start_date": spec.default_start_date,
                "default_end_date": spec.default_end_date,
                "caveats": spec.caveats,
                "has_raw_data": raw_file is not None,
                "has_processed_report": report is not None,
                "last_run_at_utc": (
                    report.get("run_metadata", {}).get("run_at_utc") if report else None
                ),
                "quality_score": (
                    report.get("quality_score", {}).get("overall_score") if report else None
                ),
                "quality_grade": (
                    report.get("quality_score", {}).get("grade") if report else None
                ),
                "raw_row_count": (
                    report.get("comparison", {}).get("before", {}).get("row_count")
                    if report
                    else None
                ),
                "clean_row_count": (
                    report.get("comparison", {}).get("after", {}).get("row_count")
                    if report
                    else None
                ),
            }
        )
    return summaries


def execute_dataset_pipeline(
    dataset_id: str,
    *,
    fetch_live: bool = False,
    start_date: str | None = None,
    end_date: str | None = None,
    input_file: Path | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    get_dataset_spec(dataset_id)  # validate ID early
    return run_pipeline(
        dataset_id,
        input_file=input_file,
        fetch_live=fetch_live,
        start_date=start_date,
        end_date=end_date,
        root=root,
    )


def get_preview(
    dataset_id: str,
    stage: str = "processed",
    offset: int = 0,
    limit: int = 25,
    root: Path | None = None,
) -> dict[str, Any]:
    get_dataset_spec(dataset_id)
    if stage not in {"raw", "processed"}:
        raise ValueError("stage must be 'raw' or 'processed'.")
    preview_path = _report_dir(dataset_id, root) / f"{stage}_preview.json"
    if not preview_path.exists():
        raise FileNotFoundError(
            f"No {stage} preview available for '{dataset_id}'. Run the pipeline first."
        )
    rows: list[dict[str, Any]] = json.loads(preview_path.read_text(encoding="utf-8"))
    sliced = rows[offset : offset + limit]
    columns = list(rows[0].keys()) if rows else []
    return {
        "dataset_id": dataset_id,
        "stage": stage,
        "total_available": len(rows),
        "offset": offset,
        "limit": limit,
        "columns": columns,
        "rows": sliced,
    }


def render_report_csv(report: dict[str, Any]) -> str:
    """Flatten column-level quality report into a downloadable CSV document."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    ds = report["dataset"]
    qs = report["quality_score"]
    cmp_ = report["comparison"]

    writer.writerow(["# UrbanPulse AI Data Quality Report"])
    writer.writerow(["dataset_id", ds["dataset_id"]])
    writer.writerow(["city_id", ds["city_id"]])
    writer.writerow(["data_type", ds["data_type"]])
    writer.writerow(["source_name", ds["source_name"]])
    writer.writerow(["run_at_utc", report["run_metadata"]["run_at_utc"]])
    writer.writerow(["raw_rows", cmp_["before"]["row_count"]])
    writer.writerow(["clean_rows", cmp_["after"]["row_count"]])
    writer.writerow(["quality_score", qs["overall_score"]])
    writer.writerow(["quality_grade", qs["grade"]])
    writer.writerow(["formula", qs["formula"]])
    writer.writerow([])
    writer.writerow(
        [
            "column",
            "dtype",
            "non_null_count",
            "missing_count",
            "missing_pct",
            "iqr_outlier_count",
            "range_violation_count",
        ]
    )
    outlier_map = {
        c["column"]: c for c in report.get("outliers", {}).get("per_column", [])
    }
    for col in report.get("missing_values", {}).get("per_column", []):
        o = outlier_map.get(col["column"], {})
        writer.writerow(
            [
                col["column"],
                col["dtype"],
                col["non_null_count"],
                col["missing_count"],
                col["missing_pct"],
                o.get("iqr_outlier_count", 0),
                o.get("range_violation_count", 0),
            ]
        )
    return buf.getvalue()
