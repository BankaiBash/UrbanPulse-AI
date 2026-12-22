"""Idempotent raw/processed/curated Parquet storage, manifests, and DuckDB views."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from urbanpulse.common.config import get_paths
from urbanpulse.ingestion.models import IngestionRunRecord


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def ensure_domain_dirs(domain: str, root: Path | None = None) -> dict[str, Path]:
    paths = get_paths(root)
    dirs = {
        "raw": paths.data_raw / domain,
        "processed": paths.data_processed / domain,
        "curated": paths.data_curated / domain,
        "reports": paths.root / "artifacts" / "reports" / "ingestion" / domain,
        "warehouse_dir": paths.warehouse_db.parent,
    }
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    return dirs


def save_raw_json(
    domain: str,
    filename_stem: str,
    payload: dict[str, Any] | list[Any],
    *,
    root: Path | None = None,
) -> tuple[Path, str]:
    """Persist an immutable raw API response JSON without overwriting previous captures."""
    dirs = ensure_domain_dirs(domain, root)
    ts_tag = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    target = dirs["raw"] / f"{filename_stem}_{ts_tag}.json"
    raw_text = json.dumps(payload, indent=2, default=str)
    raw_bytes = raw_text.encode("utf-8")
    target.write_bytes(raw_bytes)
    return target, sha256_bytes(raw_bytes)


def merge_and_save_parquet(
    new_df: pd.DataFrame,
    parquet_path: Path,
    dedup_key: str = "observation_id",
) -> tuple[pd.DataFrame, int]:
    """Idempotently merge new records into a Parquet file deduplicated by key.

    Returns `(combined_df, net_new_rows)`.
    """
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    if parquet_path.exists():
        existing_df = pd.read_parquet(parquet_path)
        before_count = len(existing_df)
        if not new_df.empty:
            combined = pd.concat([existing_df, new_df], ignore_index=True)
            if dedup_key in combined.columns:
                combined = combined.drop_duplicates(subset=[dedup_key], keep="last").reset_index(
                    drop=True
                )
        else:
            combined = existing_df
    else:
        before_count = 0
        combined = (
            new_df.drop_duplicates(subset=[dedup_key], keep="last").reset_index(drop=True)
            if (not new_df.empty and dedup_key in new_df.columns)
            else new_df.copy()
        )

    combined.to_parquet(parquet_path, index=False)
    net_new = max(0, len(combined) - before_count)
    return combined, net_new


def write_manifest(manifest_path: Path, manifest: dict[str, Any]) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")


def write_quality_report(domain: str, name: str, report: dict[str, Any], root: Path | None = None) -> Path:
    dirs = ensure_domain_dirs(domain, root)
    report_path = dirs["reports"] / f"{name}_quality_report.json"
    report_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return report_path


def append_ingestion_run(record: IngestionRunRecord, root: Path | None = None) -> Path:
    """Append an auditable IngestionRunRecord to the JSONL ledger."""
    ledger_dir = get_paths(root).root / "artifacts" / "reports" / "ingestion"
    ledger_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = ledger_dir / "runs.jsonl"
    with ledger_path.open("a", encoding="utf-8") as fh:
        fh.write(record.model_dump_json() + "\n")
    return ledger_path


def register_duckdb_view(view_name: str, parquet_path: Path, root: Path | None = None) -> None:
    """Create or replace a DuckDB view backed by a Parquet dataset."""
    db_path = get_paths(root).warehouse_db
    db_path.parent.mkdir(parents=True, exist_ok=True)
    escaped = str(parquet_path.resolve()).replace("'", "''")
    safe_view = "".join(c if c.isalnum() or c == "_" else "_" for c in view_name)
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            f"CREATE OR REPLACE VIEW {safe_view} AS SELECT * FROM read_parquet('{escaped}')"
        )
    finally:
        con.close()


def load_ingestion_runs(root: Path | None = None, limit: int = 100) -> list[dict[str, Any]]:
    ledger_path = get_paths(root).root / "artifacts" / "reports" / "ingestion" / "runs.jsonl"
    if not ledger_path.exists():
        return []
    lines = [line.strip() for line in ledger_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    runs = [json.loads(line) for line in reversed(lines)]
    return runs[:limit]


def load_quality_reports(root: Path | None = None) -> list[dict[str, Any]]:
    base = get_paths(root).root / "artifacts" / "reports" / "ingestion"
    if not base.exists():
        return []
    reports: list[dict[str, Any]] = []
    for path in sorted(base.rglob("*_quality_report.json")):
        reports.append(json.loads(path.read_text(encoding="utf-8")))
    return reports
