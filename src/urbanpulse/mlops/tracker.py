"""M11.2 — Append-only SQLite + immutable JSON experiment tracking ledger.

Zero external daemon or heavyweight dependency required. Preserves full run
history, captures non-sensitive runtime environment metadata, normalizes paths
to repo-relative POSIX, redacts credentials, and supports cross-run comparison
with tamper-evidence via SHA-256 record digests.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import re
import sqlite3
import subprocess
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from urbanpulse.common.config import get_repo_root
from urbanpulse.mlops.schemas import (
    ExecutionEnvironment,
    ExperimentComparisonReport,
    ExperimentComparisonRow,
    ExperimentRecord,
    FeatureConfig,
)

DEFAULT_EXPERIMENTS_DIR = Path("artifacts/experiments")

_TRACKED_PACKAGES: tuple[str, ...] = (
    "numpy",
    "pandas",
    "pyarrow",
    "duckdb",
    "scikit-learn",
    "scipy",
    "joblib",
    "pydantic",
    "pydantic-settings",
    "fastapi",
    "uvicorn",
    "httpx",
    "geopandas",
    "shapely",
    "rasterio",
    "h3",
)

_SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "api_key",
    "apikey",
    "secret",
    "password",
    "passwd",
    "token",
    "authorization",
    "credential",
    "private_key",
    "access_key",
    "cookie",
)

_SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----",
        re.MULTILINE,
    ),
    re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(
        r"(?i)\b(?:OPENAQ_API_KEY|URBANPULSE_LLM_API_KEY|OPENAI_API_KEY|"
        r"GEMINI_API_KEY|ANTHROPIC_API_KEY|API_KEY|SECRET_KEY|PASSWORD|ACCESS_TOKEN)"
        r"\s*[:=]\s*[^\s,;\"'`]+"
    ),
)

_LOCAL_PATH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)[A-Z]:\\Users\\[^\s\"'<>|]+"),
    re.compile(r"(?:/Users/|/home/)[^\s\"'<>|]+"),
)


def sha256_file(path: Path) -> str:
    """Compute hex SHA-256 checksum of a file in streaming chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compute_feature_hash(feature_names: Iterable[str]) -> str:
    """Deterministic SHA-256 hash of an ordered feature-name list."""
    payload = json.dumps(list(feature_names), separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_feature_config(
    feature_names: Iterable[str],
    *,
    target_column: str | None = None,
    horizon: int | None = None,
    horizon_unit: str | None = None,
    preprocessing_steps: list[str] | None = None,
) -> FeatureConfig:
    """Build a FeatureConfig with a deterministic SHA-256 signature."""
    ordered = list(feature_names)
    return FeatureConfig(
        feature_count=len(ordered),
        feature_names=ordered,
        feature_hash_sha256=compute_feature_hash(ordered),
        target_column=target_column,
        horizon=horizon,
        horizon_unit=horizon_unit,
        preprocessing_steps=list(preprocessing_steps or []),
    )


def redact_tracking_string(text: str) -> str:
    """Scrub common API keys, tokens, PEM blocks, and OS user home paths."""
    cleaned = text
    for pattern in _SECRET_VALUE_PATTERNS:
        cleaned = pattern.sub("[REDACTED_SECRET]", cleaned)
    for pattern in _LOCAL_PATH_PATTERNS:
        cleaned = pattern.sub("[REDACTED_PATH]", cleaned)
    return cleaned


def sanitize_tracking_payload(value: Any, *, key_name: str = "") -> Any:
    """Recursively redact credential-like keys, secret values, and local home paths."""
    lowered = key_name.lower()
    if lowered and any(tok in lowered for tok in _SENSITIVE_KEY_TOKENS):
        return "[REDACTED_SECRET]"
    if isinstance(value, str):
        return redact_tracking_string(value)
    if isinstance(value, dict):
        return {str(k): sanitize_tracking_payload(v, key_name=str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize_tracking_payload(item, key_name=key_name) for item in value]
    if isinstance(value, tuple):
        return [sanitize_tracking_payload(item, key_name=key_name) for item in value]
    return value


def normalize_relative_path(raw_path: str | Path, repo_root: Path | None = None) -> str:
    """Convert any local filesystem path into a portable repo-relative POSIX path."""
    root = (repo_root or get_repo_root()).resolve()
    text = str(raw_path).strip()
    if not text:
        return ""
    candidate = Path(text)
    if candidate.is_absolute():
        try:
            return candidate.resolve().relative_to(root).as_posix()
        except ValueError:
            return redact_tracking_string(text).replace("\\", "/")
    return text.replace("\\", "/")


def _safe_git_info(repo_root: Path) -> tuple[str | None, bool | None]:
    """Read short commit hash and dirty flag safely without failing outside Git."""
    try:
        sha_proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        commit = sha_proc.stdout.strip() if sha_proc.returncode == 0 and sha_proc.stdout.strip() else None
        status_proc = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        dirty = bool(status_proc.stdout.strip()) if status_proc.returncode == 0 else None
        return commit, dirty
    except Exception:
        return None, None


def capture_environment(*, repo_root: Path | None = None, include_git: bool = True) -> ExecutionEnvironment:
    """Capture non-sensitive runtime, CPU, package version, and optional Git metadata."""
    root = (repo_root or get_repo_root()).resolve()
    pkg_versions: dict[str, str] = {}
    for pkg in _TRACKED_PACKAGES:
        try:
            pkg_versions[pkg] = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            continue

    git_commit: str | None = None
    git_dirty: bool | None = None
    if include_git:
        git_commit, git_dirty = _safe_git_info(root)

    return ExecutionEnvironment(
        python_version=platform.python_version(),
        platform_system=platform.system(),
        platform_release=platform.release(),
        machine=platform.machine(),
        cpu_count=os.cpu_count(),
        package_versions=pkg_versions,
        git_commit=git_commit,
        git_dirty=git_dirty,
    )


def compute_record_sha256(record: ExperimentRecord) -> str:
    """Compute canonical SHA-256 digest of an ExperimentRecord excluding record_sha256."""
    payload = record.model_dump(mode="json", exclude={"record_sha256"})
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _sanitize_record(record: ExperimentRecord) -> ExperimentRecord:
    """Apply recursive redaction across free-form dicts, strings, and paths before storage."""
    raw = record.model_dump(mode="json")
    sanitized = sanitize_tracking_payload(raw)
    clean = ExperimentRecord.model_validate(sanitized)
    digest = compute_record_sha256(clean)
    return clean.model_copy(update={"record_sha256": digest})


class ExperimentTracker:
    """Append-only local SQLite + immutable JSON experiment tracking store."""

    def __init__(self, base_dir: Path | None = None, *, repo_root: Path | None = None) -> None:
        self.repo_root = (repo_root or get_repo_root()).resolve()
        self.base_dir = (base_dir or (self.repo_root / DEFAULT_EXPERIMENTS_DIR)).resolve()
        self.runs_dir = self.base_dir / "runs"
        self.db_path = self.base_dir / "experiments.db"
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path))
        con.row_factory = sqlite3.Row
        return con

    def _init_db(self) -> None:
        with self._connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS experiments (
                    run_id TEXT PRIMARY KEY,
                    experiment_id TEXT NOT NULL,
                    module TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    model_version TEXT NOT NULL,
                    task_key TEXT NOT NULL,
                    status TEXT NOT NULL,
                    is_backfill_import INTEGER NOT NULL,
                    random_seed INTEGER,
                    dataset_id TEXT NOT NULL,
                    dataset_fingerprint_sha256 TEXT,
                    feature_hash_sha256 TEXT NOT NULL,
                    val_rmse REAL,
                    val_mae REAL,
                    test_rmse REAL,
                    test_mae REAL,
                    duration_seconds REAL,
                    started_at_utc TEXT NOT NULL,
                    record_sha256 TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_exp_task ON experiments(task_key, module, domain)"
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_exp_model ON experiments(model_name, model_version)"
            )
            con.commit()

    def _as_float(self, mapping: dict[str, Any], key: str) -> float | None:
        val = mapping.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
        return None

    def exists(self, run_id: str) -> bool:
        with self._connect() as con:
            row = con.execute("SELECT 1 FROM experiments WHERE run_id = ?", (run_id,)).fetchone()
            return row is not None

    def log_run(self, record: ExperimentRecord, *, skip_if_exists: bool = False) -> Path:
        """Persist an immutable, sanitized, SHA-256-sealed experiment record."""
        run_id = record.run_id.strip()
        if not run_id or "/" in run_id or "\\" in run_id or ".." in run_id:
            raise ValueError(f"Invalid run_id: {record.run_id!r}")

        run_file = self.runs_dir / f"{run_id}.json"
        if self.exists(run_id) or run_file.exists():
            if skip_if_exists:
                return run_file
            raise FileExistsError(
                f"Experiment run '{run_id}' already exists. Experiment history is immutable/append-only."
            )

        sealed = _sanitize_record(record)
        serialized = json.dumps(sealed.model_dump(mode="json"), indent=2, sort_keys=True)

        # Write immutable JSON atomically (write temp then os.replace)
        tmp_file = run_file.with_suffix(".json.tmp")
        tmp_file.write_text(serialized, encoding="utf-8")
        os.replace(tmp_file, run_file)

        try:
            with self._connect() as con:
                con.execute(
                    """
                    INSERT INTO experiments (
                        run_id, experiment_id, module, domain, model_id, model_name,
                        model_version, task_key, status, is_backfill_import, random_seed,
                        dataset_id, dataset_fingerprint_sha256, feature_hash_sha256,
                        val_rmse, val_mae, test_rmse, test_mae, duration_seconds,
                        started_at_utc, record_sha256, payload_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sealed.run_id,
                        sealed.experiment_id,
                        sealed.module,
                        sealed.domain,
                        sealed.model_id,
                        sealed.model_name,
                        sealed.model_version,
                        sealed.task_key,
                        sealed.status.value,
                        1 if sealed.is_backfill_import else 0,
                        sealed.random_seed,
                        sealed.dataset.dataset_id,
                        sealed.dataset.source_fingerprint_sha256,
                        sealed.features.feature_hash_sha256,
                        self._as_float(sealed.val_metrics, "rmse"),
                        self._as_float(sealed.val_metrics, "mae"),
                        self._as_float(sealed.test_metrics, "rmse"),
                        self._as_float(sealed.test_metrics, "mae"),
                        sealed.duration_seconds,
                        sealed.started_at_utc,
                        sealed.record_sha256,
                        serialized,
                    ),
                )
                con.commit()
        except Exception:
            if run_file.exists():
                run_file.unlink()
            raise

        return run_file

    def get_run(self, run_id: str) -> ExperimentRecord | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT payload_json FROM experiments WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            if row is None:
                return None
            return ExperimentRecord.model_validate_json(str(row["payload_json"]))

    def list_runs(
        self,
        *,
        module: str | None = None,
        domain: str | None = None,
        task_key: str | None = None,
        model_name: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[ExperimentRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if module:
            clauses.append("module = ?")
            params.append(module)
        if domain:
            clauses.append("domain = ?")
            params.append(domain)
        if task_key:
            clauses.append("task_key = ?")
            params.append(task_key)
        if model_name:
            clauses.append("model_name = ?")
            params.append(model_name)
        if status:
            clauses.append("status = ?")
            params.append(status)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT payload_json FROM experiments {where_sql} ORDER BY started_at_utc DESC, run_id ASC LIMIT ?"
        params.append(max(1, min(int(limit), 1000)))
        with self._connect() as con:
            rows = con.execute(sql, tuple(params)).fetchall()
        return [ExperimentRecord.model_validate_json(str(r["payload_json"])) for r in rows]

    def verify_run_integrity(self, run_id: str) -> dict[str, Any]:
        """Verify SHA-256 tamper-evidence between SQLite index and immutable JSON file."""
        rec = self.get_run(run_id)
        if rec is None:
            return {"run_id": run_id, "exists": False, "integrity_ok": False, "reason": "RUN_NOT_FOUND"}

        recomputed_db = compute_record_sha256(rec)
        db_ok = recomputed_db == rec.record_sha256

        run_file = self.runs_dir / f"{run_id}.json"
        file_exists = run_file.exists()
        file_ok = False
        if file_exists:
            file_rec = ExperimentRecord.model_validate_json(run_file.read_text(encoding="utf-8"))
            file_ok = (
                compute_record_sha256(file_rec) == file_rec.record_sha256
                and file_rec.record_sha256 == rec.record_sha256
            )

        return {
            "run_id": run_id,
            "exists": True,
            "db_digest_ok": db_ok,
            "file_exists": file_exists,
            "file_digest_ok": file_ok,
            "record_sha256": rec.record_sha256,
            "integrity_ok": db_ok and file_exists and file_ok,
        }

    def compare_runs(
        self,
        run_ids: list[str] | None = None,
        *,
        task_key: str | None = None,
        primary_metric: str = "rmse",
        eval_split: str = "val",
        lower_is_better: bool = True,
    ) -> ExperimentComparisonReport:
        """Compare tracked experiments on a chosen metric/split and flag config drift."""
        if eval_split not in {"train", "val", "test"}:
            raise ValueError(f"Unsupported eval_split: {eval_split!r}")

        if run_ids:
            records: list[ExperimentRecord] = []
            for rid in run_ids:
                found = self.get_run(rid)
                if found is None:
                    raise KeyError(f"Experiment run not found: {rid}")
                records.append(found)
        elif task_key:
            records = self.list_runs(task_key=task_key, limit=200)
        else:
            raise ValueError("Provide either run_ids or task_key to compare experiments.")

        if not records:
            return ExperimentComparisonReport(
                primary_metric=primary_metric,
                eval_split=eval_split,
                lower_is_better=lower_is_better,
                run_count=0,
                rows=[],
            )

        warnings: list[str] = []
        unique_tasks = {r.task_key for r in records}
        if len(unique_tasks) > 1:
            warnings.append(f"Comparing runs across multiple tasks: {sorted(unique_tasks)}.")
        unique_fps = {r.dataset.source_fingerprint_sha256 for r in records if r.dataset.source_fingerprint_sha256}
        if len(unique_fps) > 1:
            warnings.append("Dataset fingerprint mismatch detected across compared runs.")
        unique_feat_hashes = {r.features.feature_hash_sha256 for r in records}
        if len(unique_feat_hashes) > 1:
            warnings.append("Feature configuration hash differs across compared runs.")
        unique_seeds = {r.random_seed for r in records if r.random_seed is not None}
        if len(unique_seeds) > 1:
            warnings.append(f"Different random seeds detected across compared runs: {sorted(unique_seeds)}.")

        def _split_map(rec: ExperimentRecord) -> dict[str, Any]:
            if eval_split == "train":
                return rec.train_metrics
            if eval_split == "test":
                return rec.test_metrics
            return rec.val_metrics

        scored: list[tuple[ExperimentRecord, float | None]] = [
            (r, self._as_float(_split_map(r), primary_metric)) for r in records
        ]
        valid_values = [val for _, val in scored if val is not None]
        best_val: float | None = None
        best_run_id: str | None = None
        if valid_values:
            best_val = min(valid_values) if lower_is_better else max(valid_values)
            for rec, val in scored:
                if val == best_val:
                    best_run_id = rec.run_id
                    break

        rows: list[ExperimentComparisonRow] = []
        for rec, val in scored:
            delta: float | None = None
            delta_pct: float | None = None
            if val is not None and best_val is not None:
                delta = round(val - best_val, 6)
                if best_val != 0.0:
                    delta_pct = round(((val - best_val) / abs(best_val)) * 100.0, 2)
            rows.append(
                ExperimentComparisonRow(
                    run_id=rec.run_id,
                    module=rec.module,
                    domain=rec.domain,
                    task_key=rec.task_key,
                    model_name=rec.model_name,
                    model_version=rec.model_version,
                    status=rec.status.value,
                    is_backfill_import=rec.is_backfill_import,
                    random_seed=rec.random_seed,
                    dataset_fingerprint_sha256=rec.dataset.source_fingerprint_sha256,
                    feature_hash_sha256=rec.features.feature_hash_sha256,
                    primary_metric_value=val,
                    delta_vs_best=delta,
                    delta_vs_best_pct=delta_pct,
                    beats_baseline_rmse=(
                        rec.baseline_comparison.beats_baseline_rmse
                        if rec.baseline_comparison is not None
                        else None
                    ),
                    val_rmse=self._as_float(rec.val_metrics, "rmse"),
                    val_mae=self._as_float(rec.val_metrics, "mae"),
                    test_rmse=self._as_float(rec.test_metrics, "rmse"),
                    test_mae=self._as_float(rec.test_metrics, "mae"),
                    duration_seconds=rec.duration_seconds,
                    hyperparameters=rec.hyperparameters,
                )
            )

        def _sort_key(row: ExperimentComparisonRow) -> tuple[int, float, str]:
            if row.primary_metric_value is None:
                return (1, 0.0, row.run_id)
            score = row.primary_metric_value if lower_is_better else -row.primary_metric_value
            return (0, score, row.run_id)

        rows.sort(key=_sort_key)
        return ExperimentComparisonReport(
            primary_metric=primary_metric,
            eval_split=eval_split,
            lower_is_better=lower_is_better,
            run_count=len(rows),
            best_run_id=best_run_id,
            best_metric_value=best_val,
            consistency_warnings=warnings,
            rows=rows,
        )
