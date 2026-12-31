"""M11.3 — Immutable local SQLite Model Registry with integrity checks, promotion, and rollback."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib

from urbanpulse.common.config import get_repo_root
from urbanpulse.mlops.registry_schemas import (
    ArtifactIntegrityResult,
    ModelComparisonReport,
    ModelComparisonRow,
    ModelStatus,
    ModelVersionEntry,
    PromotionEvent,
    RegistryPointer,
)
from urbanpulse.mlops.tracker import (
    normalize_relative_path,
    sanitize_tracking_payload,
    sha256_file,
)

DEFAULT_REGISTRY_DIR = Path("artifacts/registry")


def compute_entry_sha256(entry: ModelVersionEntry) -> str:
    """Compute canonical SHA-256 digest of a ModelVersionEntry excluding entry_sha256."""
    payload = entry.model_dump(mode="json", exclude={"entry_sha256"})
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _as_float(mapping: dict[str, Any], key: str) -> float | None:
    val = mapping.get(key)
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    return None


def _is_safe_relative_path(rel_path: str) -> bool:
    if not rel_path or rel_path.startswith("/") or ":\\" in rel_path:
        return False
    parts = Path(rel_path).parts
    return ".." not in parts


class ModelRegistry:
    """SQLite-backed immutable model versioning registry with explicit promotion & rollback."""

    def __init__(self, base_dir: Path | None = None, *, repo_root: Path | None = None) -> None:
        self.repo_root = (repo_root or get_repo_root()).resolve()
        self.base_dir = (base_dir or (self.repo_root / DEFAULT_REGISTRY_DIR)).resolve()
        self.db_path = self.base_dir / "registry.db"
        self.manifest_path = self.base_dir / "manifest.json"
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path))
        con.row_factory = sqlite3.Row
        return con

    def _init_db(self) -> None:
        with self._connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS model_versions (
                    model_key TEXT NOT NULL,
                    version TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    module TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    task_key TEXT NOT NULL,
                    status TEXT NOT NULL,
                    artifact_path TEXT NOT NULL,
                    artifact_sha256 TEXT NOT NULL,
                    val_rmse REAL,
                    test_rmse REAL,
                    trained_at_utc TEXT NOT NULL,
                    registered_at_utc TEXT NOT NULL,
                    entry_sha256 TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (model_key, version)
                )
                """
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_reg_task ON model_versions(task_key, status)"
            )
            con.execute(
                "CREATE INDEX IF NOT EXISTS idx_reg_mod ON model_versions(module, domain, status)"
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS registry_pointers (
                    task_key TEXT PRIMARY KEY,
                    production_model_key TEXT,
                    production_version TEXT,
                    previous_production_model_key TEXT,
                    previous_production_version TEXT,
                    updated_at_utc TEXT NOT NULL,
                    updated_by TEXT NOT NULL
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS promotion_events (
                    event_id TEXT PRIMARY KEY,
                    model_key TEXT NOT NULL,
                    version TEXT NOT NULL,
                    task_key TEXT NOT NULL,
                    from_status TEXT,
                    to_status TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    approved INTEGER NOT NULL,
                    gate_passed INTEGER NOT NULL,
                    override_used INTEGER NOT NULL,
                    override_reason TEXT,
                    timestamp_utc TEXT NOT NULL
                )
                """
            )
            con.commit()

    def _resolve_contained_path(self, rel_path: str) -> Path | None:
        if not _is_safe_relative_path(rel_path):
            return None
        candidate = (self.repo_root / rel_path).resolve()
        try:
            candidate.relative_to(self.repo_root)
        except ValueError:
            return None
        return candidate

    def _write_event(self, con: sqlite3.Connection, event: PromotionEvent) -> None:
        con.execute(
            """
            INSERT INTO promotion_events (
                event_id, model_key, version, task_key, from_status, to_status,
                actor, reason, approved, gate_passed, override_used, override_reason,
                timestamp_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event.event_id,
                event.model_key,
                event.version,
                event.task_key,
                event.from_status,
                event.to_status,
                event.actor,
                event.reason,
                1 if event.approved else 0,
                1 if event.gate_passed else 0,
                1 if event.override_used else 0,
                event.override_reason,
                event.timestamp_utc,
            ),
        )

    def _update_entry_status(
        self,
        con: sqlite3.Connection,
        entry: ModelVersionEntry,
        new_status: ModelStatus,
        *,
        approved_by: str | None = None,
        approved_at_utc: str | None = None,
    ) -> ModelVersionEntry:
        updated = entry.model_copy(
            update={
                "status": new_status,
                "approved_by": approved_by if approved_by is not None else entry.approved_by,
                "approved_at_utc": approved_at_utc if approved_at_utc is not None else entry.approved_at_utc,
            }
        )
        sealed = updated.model_copy(update={"entry_sha256": compute_entry_sha256(updated)})
        payload = json.dumps(sealed.model_dump(mode="json"), sort_keys=True)
        con.execute(
            """
            UPDATE model_versions
            SET status = ?, entry_sha256 = ?, payload_json = ?
            WHERE model_key = ? AND version = ?
            """,
            (new_status.value, sealed.entry_sha256, payload, sealed.model_key, sealed.version),
        )
        return sealed

    def exists(self, model_key: str, version: str) -> bool:
        with self._connect() as con:
            row = con.execute(
                "SELECT 1 FROM model_versions WHERE model_key = ? AND version = ?",
                (model_key, version),
            ).fetchone()
            return row is not None

    def register(
        self,
        entry: ModelVersionEntry,
        *,
        skip_if_exists: bool = False,
        actor: str = "system",
    ) -> ModelVersionEntry:
        """Register an immutable model version (always starts as ``experimental``)."""
        if self.exists(entry.model_key, entry.version):
            if skip_if_exists:
                existing = self.get(entry.model_key, entry.version)
                assert existing is not None
                return existing
            raise FileExistsError(
                f"Model version ({entry.model_key}, {entry.version}) already exists. "
                "Versions are immutable and cannot be replaced."
            )

        rel_art = normalize_relative_path(entry.artifact_path, self.repo_root)
        if not _is_safe_relative_path(rel_art):
            raise ValueError(f"Unsafe or non-relative artifact path rejected: {entry.artifact_path!r}")

        sanitized_dict = sanitize_tracking_payload(entry.model_dump(mode="json"))
        sanitized_dict["artifact_path"] = rel_art
        # Never allow a model to bypass review and become production purely on registration
        sanitized_dict["status"] = ModelStatus.EXPERIMENTAL.value
        sanitized_dict["approved_by"] = None
        sanitized_dict["approved_at_utc"] = None

        clean = ModelVersionEntry.model_validate(sanitized_dict)
        sealed = clean.model_copy(update={"entry_sha256": compute_entry_sha256(clean)})
        payload = json.dumps(sealed.model_dump(mode="json"), sort_keys=True)

        with self._connect() as con:
            con.execute(
                """
                INSERT INTO model_versions (
                    model_key, version, model_name, module, domain, task_key,
                    status, artifact_path, artifact_sha256, val_rmse, test_rmse,
                    trained_at_utc, registered_at_utc, entry_sha256, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sealed.model_key,
                    sealed.version,
                    sealed.model_name,
                    sealed.module,
                    sealed.domain,
                    sealed.task_key,
                    sealed.status.value,
                    sealed.artifact_path,
                    sealed.artifact_sha256,
                    _as_float(sealed.val_metrics, "rmse"),
                    _as_float(sealed.test_metrics, "rmse"),
                    sealed.trained_at_utc,
                    sealed.registered_at_utc,
                    sealed.entry_sha256,
                    payload,
                ),
            )
            self._write_event(
                con,
                PromotionEvent(
                    event_id=f"ev_{uuid.uuid4().hex[:12]}",
                    model_key=sealed.model_key,
                    version=sealed.version,
                    task_key=sealed.task_key,
                    from_status=None,
                    to_status=ModelStatus.EXPERIMENTAL.value,
                    actor=actor,
                    reason="Initial immutable registration (experimental by default).",
                    approved=False,
                    gate_passed=True,
                    timestamp_utc=_utc_now(),
                ),
            )
            con.commit()
        return sealed

    def get(self, model_key: str, version: str) -> ModelVersionEntry | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT payload_json FROM model_versions WHERE model_key = ? AND version = ?",
                (model_key, version),
            ).fetchone()
            if row is None:
                return None
            return ModelVersionEntry.model_validate_json(str(row["payload_json"]))

    def get_pointer(self, task_key: str) -> RegistryPointer | None:
        with self._connect() as con:
            row = con.execute(
                "SELECT * FROM registry_pointers WHERE task_key = ?",
                (task_key,),
            ).fetchone()
            if row is None:
                return None
            return RegistryPointer(
                task_key=str(row["task_key"]),
                production_model_key=row["production_model_key"],
                production_version=row["production_version"],
                previous_production_model_key=row["previous_production_model_key"],
                previous_production_version=row["previous_production_version"],
                updated_at_utc=str(row["updated_at_utc"]),
                updated_by=str(row["updated_by"]),
            )

    def get_production(self, task_key: str) -> ModelVersionEntry | None:
        ptr = self.get_pointer(task_key)
        if ptr is None or not ptr.production_model_key or not ptr.production_version:
            return None
        return self.get(ptr.production_model_key, ptr.production_version)

    def list_models(
        self,
        *,
        module: str | None = None,
        domain: str | None = None,
        task_key: str | None = None,
        status: ModelStatus | str | None = None,
        limit: int = 200,
    ) -> list[ModelVersionEntry]:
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
        if status:
            st = status.value if isinstance(status, ModelStatus) else str(status)
            clauses.append("status = ?")
            params.append(st)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT payload_json FROM model_versions {where_sql} ORDER BY module, domain, task_key, model_key, version LIMIT ?"
        params.append(max(1, min(int(limit), 1000)))
        with self._connect() as con:
            rows = con.execute(sql, tuple(params)).fetchall()
        return [ModelVersionEntry.model_validate_json(str(r["payload_json"])) for r in rows]

    def list_events(self, *, task_key: str | None = None, limit: int = 200) -> list[PromotionEvent]:
        if task_key:
            sql = "SELECT * FROM promotion_events WHERE task_key = ? ORDER BY timestamp_utc DESC LIMIT ?"
            params: tuple[Any, ...] = (task_key, max(1, min(int(limit), 1000)))
        else:
            sql = "SELECT * FROM promotion_events ORDER BY timestamp_utc DESC LIMIT ?"
            params = (max(1, min(int(limit), 1000)),)
        with self._connect() as con:
            rows = con.execute(sql, params).fetchall()
        return [
            PromotionEvent(
                event_id=str(r["event_id"]),
                model_key=str(r["model_key"]),
                version=str(r["version"]),
                task_key=str(r["task_key"]),
                from_status=r["from_status"],
                to_status=str(r["to_status"]),
                actor=str(r["actor"]),
                reason=str(r["reason"]),
                approved=bool(r["approved"]),
                gate_passed=bool(r["gate_passed"]),
                override_used=bool(r["override_used"]),
                override_reason=r["override_reason"],
                timestamp_utc=str(r["timestamp_utc"]),
            )
            for r in rows
        ]

    def verify_artifact(self, model_key: str, version: str) -> ArtifactIntegrityResult:
        entry = self.get(model_key, version)
        if entry is None:
            raise KeyError(f"Model version not found: ({model_key}, {version})")

        resolved = self._resolve_contained_path(entry.artifact_path)
        if resolved is None:
            return ArtifactIntegrityResult(
                model_key=model_key,
                version=version,
                artifact_path=entry.artifact_path,
                expected_sha256=entry.artifact_sha256,
                exists=False,
                integrity_ok=False,
                status_code="PATH_UNSAFE",
            )
        if not resolved.exists():
            return ArtifactIntegrityResult(
                model_key=model_key,
                version=version,
                artifact_path=entry.artifact_path,
                expected_sha256=entry.artifact_sha256,
                exists=False,
                integrity_ok=False,
                status_code="ARTIFACT_MISSING",
            )
        actual = sha256_file(resolved)
        ok = actual == entry.artifact_sha256
        return ArtifactIntegrityResult(
            model_key=model_key,
            version=version,
            artifact_path=entry.artifact_path,
            expected_sha256=entry.artifact_sha256,
            actual_sha256=actual,
            exists=True,
            integrity_ok=ok,
            status_code="OK" if ok else "CHECKSUM_MISMATCH",
        )

    def audit_all_artifacts(self) -> dict[str, Any]:
        models = self.list_models(limit=1000)
        results = [self.verify_artifact(m.model_key, m.version) for m in models]
        counts: dict[str, int] = {}
        failures: list[dict[str, str]] = []
        for r in results:
            counts[r.status_code] = counts.get(r.status_code, 0) + 1
            if not r.integrity_ok:
                failures.append(
                    {
                        "model_key": r.model_key,
                        "version": r.version,
                        "artifact_path": r.artifact_path,
                        "status_code": r.status_code,
                    }
                )
        return {
            "total_models": len(results),
            "status_counts": counts,
            "all_ok": len(failures) == 0,
            "failures": failures,
        }

    def load_model(self, model_key: str | None = None, version: str | None = None, *, task_key: str | None = None) -> Any:
        """Safely load a registered model binary after strict containment and SHA-256 verification."""
        if model_key is None or version is None:
            if not task_key:
                raise ValueError("Provide either (model_key, version) or task_key.")
            prod = self.get_production(task_key)
            if prod is None:
                raise FileNotFoundError(f"No production model approved for task '{task_key}'.")
            model_key = prod.model_key
            version = prod.version

        integrity = self.verify_artifact(model_key, version)
        if integrity.status_code == "ARTIFACT_MISSING":
            raise FileNotFoundError(f"Model artifact missing: {integrity.artifact_path}")
        if not integrity.integrity_ok:
            raise ValueError(
                f"Refusing to load model ({model_key}, {version}): {integrity.status_code}"
            )
        resolved = self._resolve_contained_path(integrity.artifact_path)
        assert resolved is not None
        return joblib.load(resolved)

    def validate_version(
        self,
        model_key: str,
        version: str,
        *,
        actor: str,
        reason: str,
    ) -> ModelVersionEntry:
        """Transition ``experimental`` -> ``validated`` only after integrity + metric checks pass."""
        entry = self.get(model_key, version)
        if entry is None:
            raise KeyError(f"Model version not found: ({model_key}, {version})")
        if entry.status not in {ModelStatus.EXPERIMENTAL, ModelStatus.REJECTED}:
            raise ValueError(f"Cannot validate model in status '{entry.status.value}'.")

        integrity = self.verify_artifact(model_key, version)
        if not integrity.integrity_ok:
            raise ValueError(f"Validation blocked: artifact check returned {integrity.status_code}.")
        if not entry.val_metrics:
            raise ValueError("Validation blocked: validation metrics are missing.")
        if not actor.strip() or not reason.strip():
            raise ValueError("actor and reason are required for validation.")

        with self._connect() as con:
            updated = self._update_entry_status(con, entry, ModelStatus.VALIDATED)
            self._write_event(
                con,
                PromotionEvent(
                    event_id=f"ev_{uuid.uuid4().hex[:12]}",
                    model_key=model_key,
                    version=version,
                    task_key=entry.task_key,
                    from_status=entry.status.value,
                    to_status=ModelStatus.VALIDATED.value,
                    actor=actor.strip(),
                    reason=reason.strip(),
                    approved=False,
                    gate_passed=True,
                    timestamp_utc=_utc_now(),
                ),
            )
            con.commit()
        return updated

    def promote_to_production(
        self,
        model_key: str,
        version: str,
        *,
        actor: str,
        reason: str,
        approved: bool = False,
        override_baseline_gate: bool = False,
        override_reason: str | None = None,
    ) -> ModelVersionEntry:
        """Explicitly promote a ``validated`` (or ``archived``) version to ``production``."""
        if not approved:
            raise PermissionError("Explicit approval (approved=True) is required to promote to production.")
        if not actor.strip() or not reason.strip():
            raise ValueError("actor and reason are required for production promotion.")

        entry = self.get(model_key, version)
        if entry is None:
            raise KeyError(f"Model version not found: ({model_key}, {version})")
        if entry.status == ModelStatus.PRODUCTION:
            raise ValueError(f"Model ({model_key}, {version}) is already in production.")
        if entry.status not in {ModelStatus.VALIDATED, ModelStatus.ARCHIVED}:
            raise ValueError(
                f"Cannot promote status '{entry.status.value}' directly to production; validate first."
            )

        integrity = self.verify_artifact(model_key, version)
        if not integrity.integrity_ok:
            raise ValueError(f"Promotion blocked: artifact check returned {integrity.status_code}.")

        # Baseline non-regression gate
        override_used = False
        if (
            entry.baseline_comparison is not None
            and entry.baseline_comparison.beats_baseline_rmse is False
        ):
            if not override_baseline_gate or not (override_reason and override_reason.strip()):
                raise ValueError(
                    "Promotion blocked by baseline gate: model underperforms best baseline RMSE. "
                    "Supply override_baseline_gate=True and non-empty override_reason only if justified."
                )
            override_used = True

        now = _utc_now()
        with self._connect() as con:
            current_prod = self.get_production(entry.task_key)
            prev_key: str | None = None
            prev_ver: str | None = None
            if current_prod is not None:
                prev_key = current_prod.model_key
                prev_ver = current_prod.version
                self._update_entry_status(con, current_prod, ModelStatus.ARCHIVED)
                self._write_event(
                    con,
                    PromotionEvent(
                        event_id=f"ev_{uuid.uuid4().hex[:12]}",
                        model_key=current_prod.model_key,
                        version=current_prod.version,
                        task_key=entry.task_key,
                        from_status=ModelStatus.PRODUCTION.value,
                        to_status=ModelStatus.ARCHIVED.value,
                        actor=actor.strip(),
                        reason=f"Superseded by ({model_key}, {version}).",
                        approved=True,
                        gate_passed=True,
                        timestamp_utc=now,
                    ),
                )

            promoted = self._update_entry_status(
                con,
                entry,
                ModelStatus.PRODUCTION,
                approved_by=actor.strip(),
                approved_at_utc=now,
            )
            con.execute(
                """
                INSERT INTO registry_pointers (
                    task_key, production_model_key, production_version,
                    previous_production_model_key, previous_production_version,
                    updated_at_utc, updated_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_key) DO UPDATE SET
                    production_model_key = excluded.production_model_key,
                    production_version = excluded.production_version,
                    previous_production_model_key = excluded.previous_production_model_key,
                    previous_production_version = excluded.previous_production_version,
                    updated_at_utc = excluded.updated_at_utc,
                    updated_by = excluded.updated_by
                """,
                (entry.task_key, model_key, version, prev_key, prev_ver, now, actor.strip()),
            )
            self._write_event(
                con,
                PromotionEvent(
                    event_id=f"ev_{uuid.uuid4().hex[:12]}",
                    model_key=model_key,
                    version=version,
                    task_key=entry.task_key,
                    from_status=entry.status.value,
                    to_status=ModelStatus.PRODUCTION.value,
                    actor=actor.strip(),
                    reason=reason.strip(),
                    approved=True,
                    gate_passed=not override_used,
                    override_used=override_used,
                    override_reason=override_reason.strip() if override_used and override_reason else None,
                    timestamp_utc=now,
                ),
            )
            con.commit()
        return promoted

    def rollback(
        self,
        task_key: str,
        *,
        actor: str,
        reason: str,
        target_model_key: str | None = None,
        target_version: str | None = None,
    ) -> ModelVersionEntry:
        """Roll back production pointer to previous production (or explicit verified version)."""
        if not actor.strip() or not reason.strip():
            raise ValueError("actor and reason are required for rollback.")
        ptr = self.get_pointer(task_key)
        if ptr is None:
            raise KeyError(f"No registry pointer exists for task '{task_key}'.")

        dest_key = target_model_key or ptr.previous_production_model_key
        dest_ver = target_version or ptr.previous_production_version
        if not dest_key or not dest_ver:
            raise ValueError(f"No rollback target available for task '{task_key}'.")

        target = self.get(dest_key, dest_ver)
        if target is None:
            raise KeyError(f"Rollback target not found: ({dest_key}, {dest_ver})")

        integrity = self.verify_artifact(dest_key, dest_ver)
        if not integrity.integrity_ok:
            raise ValueError(f"Rollback blocked: target artifact returned {integrity.status_code}.")

        now = _utc_now()
        with self._connect() as con:
            curr = self.get_production(task_key)
            prev_key: str | None = None
            prev_ver: str | None = None
            if curr is not None:
                prev_key = curr.model_key
                prev_ver = curr.version
                self._update_entry_status(con, curr, ModelStatus.ARCHIVED)
                self._write_event(
                    con,
                    PromotionEvent(
                        event_id=f"ev_{uuid.uuid4().hex[:12]}",
                        model_key=curr.model_key,
                        version=curr.version,
                        task_key=task_key,
                        from_status=ModelStatus.PRODUCTION.value,
                        to_status=ModelStatus.ARCHIVED.value,
                        actor=actor.strip(),
                        reason=f"Rolled back in favor of ({dest_key}, {dest_ver}): {reason.strip()}",
                        approved=True,
                        gate_passed=True,
                        timestamp_utc=now,
                    ),
                )

            restored = self._update_entry_status(
                con,
                target,
                ModelStatus.PRODUCTION,
                approved_by=actor.strip(),
                approved_at_utc=now,
            )
            con.execute(
                """
                UPDATE registry_pointers
                SET production_model_key = ?, production_version = ?,
                    previous_production_model_key = ?, previous_production_version = ?,
                    updated_at_utc = ?, updated_by = ?
                WHERE task_key = ?
                """,
                (dest_key, dest_ver, prev_key, prev_ver, now, actor.strip(), task_key),
            )
            self._write_event(
                con,
                PromotionEvent(
                    event_id=f"ev_{uuid.uuid4().hex[:12]}",
                    model_key=dest_key,
                    version=dest_ver,
                    task_key=task_key,
                    from_status=target.status.value,
                    to_status=ModelStatus.PRODUCTION.value,
                    actor=actor.strip(),
                    reason=f"Rollback restored: {reason.strip()}",
                    approved=True,
                    gate_passed=True,
                    timestamp_utc=now,
                ),
            )
            con.commit()
        return restored

    def reject_version(
        self,
        model_key: str,
        version: str,
        *,
        actor: str,
        reason: str,
    ) -> ModelVersionEntry:
        entry = self.get(model_key, version)
        if entry is None:
            raise KeyError(f"Model version not found: ({model_key}, {version})")
        if entry.status == ModelStatus.PRODUCTION:
            raise ValueError("Cannot reject active production model; roll back first.")
        with self._connect() as con:
            updated = self._update_entry_status(con, entry, ModelStatus.REJECTED)
            self._write_event(
                con,
                PromotionEvent(
                    event_id=f"ev_{uuid.uuid4().hex[:12]}",
                    model_key=model_key,
                    version=version,
                    task_key=entry.task_key,
                    from_status=entry.status.value,
                    to_status=ModelStatus.REJECTED.value,
                    actor=actor.strip(),
                    reason=reason.strip(),
                    approved=False,
                    gate_passed=False,
                    timestamp_utc=_utc_now(),
                ),
            )
            con.commit()
        return updated

    def compare_models(
        self,
        *,
        task_key: str | None = None,
        keys: list[tuple[str, str]] | None = None,
        eval_split: str = "test",
        primary_metric: str = "rmse",
        lower_is_better: bool = True,
    ) -> ModelComparisonReport:
        if eval_split not in {"val", "test"}:
            raise ValueError(f"Unsupported eval_split: {eval_split!r}")
        if keys:
            entries: list[ModelVersionEntry] = []
            for mk, ver in keys:
                found = self.get(mk, ver)
                if found is None:
                    raise KeyError(f"Model version not found: ({mk}, {ver})")
                entries.append(found)
        elif task_key:
            entries = self.list_models(task_key=task_key, limit=500)
        else:
            raise ValueError("Provide either task_key or keys.")

        if not entries:
            return ModelComparisonReport(
                primary_metric=primary_metric,
                eval_split=eval_split,
                lower_is_better=lower_is_better,
                model_count=0,
                rows=[],
            )

        warnings: list[str] = []
        if len({e.task_key for e in entries}) > 1:
            warnings.append("Comparing models across multiple tasks.")
        if len({e.dataset.source_fingerprint_sha256 for e in entries if e.dataset.source_fingerprint_sha256}) > 1:
            warnings.append("Dataset fingerprint differs across compared models.")
        if len({e.feature_schema.feature_hash_sha256 for e in entries}) > 1:
            warnings.append("Feature schema hash differs across compared models.")

        def _metric(e: ModelVersionEntry) -> float | None:
            return _as_float(e.val_metrics if eval_split == "val" else e.test_metrics, primary_metric)

        scored = [(e, _metric(e)) for e in entries]
        valid = [v for _, v in scored if v is not None]
        best_val: float | None = None
        best_key: str | None = None
        best_ver: str | None = None
        if valid:
            best_val = min(valid) if lower_is_better else max(valid)
            for e, v in scored:
                if v == best_val:
                    best_key = e.model_key
                    best_ver = e.version
                    break

        rows: list[ModelComparisonRow] = []
        for e, v in scored:
            resolved = self._resolve_contained_path(e.artifact_path)
            exists = resolved is not None and resolved.exists()
            delta = round(v - best_val, 6) if (v is not None and best_val is not None) else None
            delta_pct = (
                round(((v - best_val) / abs(best_val)) * 100.0, 2)
                if (v is not None and best_val is not None and best_val != 0.0)
                else None
            )
            rows.append(
                ModelComparisonRow(
                    model_key=e.model_key,
                    model_name=e.model_name,
                    version=e.version,
                    status=e.status.value,
                    artifact_exists=exists,
                    artifact_sha256=e.artifact_sha256,
                    dataset_fingerprint_sha256=e.dataset.source_fingerprint_sha256,
                    feature_hash_sha256=e.feature_schema.feature_hash_sha256,
                    primary_metric_value=v,
                    delta_vs_best=delta,
                    delta_vs_best_pct=delta_pct,
                    val_rmse=_as_float(e.val_metrics, "rmse"),
                    val_mae=_as_float(e.val_metrics, "mae"),
                    test_rmse=_as_float(e.test_metrics, "rmse"),
                    test_mae=_as_float(e.test_metrics, "mae"),
                    beats_baseline_rmse=(
                        e.baseline_comparison.beats_baseline_rmse
                        if e.baseline_comparison is not None
                        else None
                    ),
                )
            )

        rows.sort(
            key=lambda r: (
                1 if r.primary_metric_value is None else 0,
                (r.primary_metric_value if lower_is_better else -r.primary_metric_value)
                if r.primary_metric_value is not None
                else 0.0,
                r.model_key,
                r.version,
            )
        )
        return ModelComparisonReport(
            primary_metric=primary_metric,
            eval_split=eval_split,
            lower_is_better=lower_is_better,
            model_count=len(rows),
            best_model_key=best_key,
            best_version=best_ver,
            best_metric_value=best_val,
            consistency_warnings=warnings,
            rows=rows,
        )

    def export_manifest(self, output_path: Path | None = None) -> dict[str, Any]:
        """Export deterministic, repo-relative, secret-free JSON manifest with SHA-256 digest."""
        entries = self.list_models(limit=1000)
        with self._connect() as con:
            ptr_rows = con.execute("SELECT * FROM registry_pointers ORDER BY task_key").fetchall()
        pointers = [
            {
                "task_key": str(r["task_key"]),
                "production_model_key": r["production_model_key"],
                "production_version": r["production_version"],
                "previous_production_model_key": r["previous_production_model_key"],
                "previous_production_version": r["previous_production_version"],
                "updated_at_utc": str(r["updated_at_utc"]),
                "updated_by": str(r["updated_by"]),
            }
            for r in ptr_rows
        ]
        status_counts: dict[str, int] = {}
        for e in entries:
            status_counts[e.status.value] = status_counts.get(e.status.value, 0) + 1

        body: dict[str, Any] = {
            "schema_version": "1.0.0",
            "total_models": len(entries),
            "status_counts": dict(sorted(status_counts.items())),
            "pointers": pointers,
            "models": [e.model_dump(mode="json") for e in entries],
        }
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        body["manifest_sha256"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

        target = output_path or self.manifest_path
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(body, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, target)
        return body
