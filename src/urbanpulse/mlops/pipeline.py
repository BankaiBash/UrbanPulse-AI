"""M11.4 — Lightweight topological DAG runner for reproducible ML pipelines.

Zero external orchestrator required. Enforces:
- Explicit dependency resolution with cycle and missing-dependency detection.
- Hard isolation guardrail refusing to write inside ``artifacts/models/``.
- Structured JSON logging with ``run_id`` context.
- Intermediate validation checks (any ``False`` check fails the stage).
- Safe upstream-failure propagation (dependents marked ``skipped_upstream_failed``).
- Atomic SHA-256-sealed ``pipeline_manifest.json`` written on both pass and fail.
"""

from __future__ import annotations

import hashlib
import heapq
import json
import logging
import os
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from urbanpulse.common.config import get_repo_root
from urbanpulse.common.logging_utils import get_logger, log_event, set_run_id
from urbanpulse.mlops.pipeline_schemas import (
    PipelineConfig,
    PipelineRunReport,
    StageResult,
    StageStatus,
)
from urbanpulse.mlops.tracker import (
    normalize_relative_path,
    redact_tracking_string,
    sanitize_tracking_payload,
)

DEFAULT_PIPELINES_DIR = Path("artifacts/pipelines")


@dataclass
class StageOutcome:
    """Return payload emitted by a stage handler function."""

    outputs: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    validation_checks: dict[str, bool] = field(default_factory=dict)
    artifact_hashes: dict[str, str] = field(default_factory=dict)


@dataclass
class PipelineContext:
    """Shared mutable execution context passed between sequential DAG stages."""

    config: PipelineConfig
    repo_root: Path
    run_dir: Path
    logger: logging.Logger
    state: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PipelineStage:
    """Declarative DAG stage definition with explicit upstream dependencies."""

    name: str
    depends_on: tuple[str, ...]
    fn: Callable[[PipelineContext], StageOutcome]


def resolve_execution_order(stages: Sequence[PipelineStage]) -> list[str]:
    """Deterministically sort stages topologically using Kahn's algorithm."""
    names = [s.name for s in stages]
    if len(names) != len(set(names)):
        raise ValueError("Duplicate stage names detected in pipeline definition.")

    known = set(names)
    indegree: dict[str, int] = {s.name: 0 for s in stages}
    adj: dict[str, list[str]] = {s.name: [] for s in stages}

    for stage in stages:
        for dep in stage.depends_on:
            if dep not in known:
                raise ValueError(f"Stage '{stage.name}' depends on unknown stage '{dep}'.")
            if dep == stage.name:
                raise ValueError(f"Stage '{stage.name}' cannot depend on itself.")
            adj[dep].append(stage.name)
            indegree[stage.name] += 1

    heap = [name for name, deg in indegree.items() if deg == 0]
    heapq.heapify(heap)
    order: list[str] = []

    while heap:
        curr = heapq.heappop(heap)
        order.append(curr)
        for nxt in sorted(adj[curr]):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                heapq.heappush(heap, nxt)

    if len(order) != len(stages):
        unresolved = sorted(name for name in known if name not in order)
        raise ValueError(f"Cycle detected in pipeline dependencies involving: {unresolved}")
    return order


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _assert_not_production_models_dir(target_dir: Path, repo_root: Path) -> None:
    """Block writing pipeline run outputs directly into live ``artifacts/models/``."""
    prod_models = (repo_root / "artifacts" / "models").resolve()
    resolved = target_dir.resolve()
    if resolved == prod_models or prod_models in resolved.parents:
        raise PermissionError(
            "Pipeline run directory cannot reside inside live 'artifacts/models/'. "
            "Use an isolated directory under 'artifacts/pipelines/' or a temporary path."
        )


def _compute_manifest_sha256(report: PipelineRunReport) -> str:
    body = report.model_dump(mode="json", exclude={"manifest_sha256"})
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class MLPipelineRunner:
    """Executes a validated DAG of PipelineStage objects with full isolation & manifests."""

    def __init__(
        self,
        stages: Sequence[PipelineStage],
        *,
        repo_root: Path | None = None,
        pipelines_root: Path | None = None,
    ) -> None:
        self.repo_root = (repo_root or get_repo_root()).resolve()
        self.pipelines_root = (pipelines_root or (self.repo_root / DEFAULT_PIPELINES_DIR)).resolve()
        self.stages = list(stages)
        self.stage_map: dict[str, PipelineStage] = {s.name: s for s in self.stages}
        self.execution_order = resolve_execution_order(self.stages)
        self.logger = get_logger("urbanpulse.mlops.pipeline")

    def run(self, config: PipelineConfig, *, run_dir: Path | None = None) -> PipelineRunReport:
        """Execute all stages in topological order inside an isolated run directory."""
        if "/" in config.run_id or "\\" in config.run_id or ".." in config.run_id:
            raise ValueError(f"Invalid pipeline run_id: {config.run_id!r}")

        target_dir = (
            run_dir.resolve()
            if run_dir is not None
            else (self.pipelines_root / config.pipeline_name / config.run_id).resolve()
        )
        _assert_not_production_models_dir(target_dir, self.repo_root)
        if target_dir.exists() and (target_dir / "pipeline_manifest.json").exists():
            raise FileExistsError(
                f"Pipeline run directory already contains a manifest: {target_dir}. "
                "Use a new run_id for safe reruns."
            )
        target_dir.mkdir(parents=True, exist_ok=True)

        ctx = PipelineContext(
            config=config,
            repo_root=self.repo_root,
            run_dir=target_dir,
            logger=self.logger,
        )
        set_run_id(config.run_id)
        t_pipe = time.perf_counter()
        started_utc = _utc_now()
        results_by_name: dict[str, StageResult] = {}
        failed_stage: str | None = None

        log_event(
            self.logger,
            logging.INFO,
            "pipeline_started",
            pipeline_name=config.pipeline_name,
            task_key=config.task_key,
            random_seed=config.random_seed,
            stage_count=len(self.execution_order),
        )

        try:
            for name in self.execution_order:
                stage = self.stage_map[name]
                failed_upstream = [
                    dep
                    for dep in stage.depends_on
                    if results_by_name[dep].status
                    in {StageStatus.FAILED, StageStatus.SKIPPED_UPSTREAM_FAILED}
                ]
                if failed_upstream:
                    results_by_name[name] = StageResult(
                        stage_name=name,
                        depends_on=list(stage.depends_on),
                        status=StageStatus.SKIPPED_UPSTREAM_FAILED,
                        error_message=f"Skipped because upstream stage(s) failed: {failed_upstream}",
                    )
                    log_event(
                        self.logger,
                        logging.WARNING,
                        "pipeline_stage_skipped",
                        pipeline_name=config.pipeline_name,
                        stage_name=name,
                        upstream_failed=failed_upstream,
                    )
                    continue

                st_start = _utc_now()
                t0 = time.perf_counter()
                try:
                    outcome = stage.fn(ctx)
                    elapsed = round(time.perf_counter() - t0, 4)
                    failed_checks = [k for k, v in outcome.validation_checks.items() if not v]
                    if failed_checks:
                        if failed_stage is None:
                            failed_stage = name
                        results_by_name[name] = StageResult(
                            stage_name=name,
                            depends_on=list(stage.depends_on),
                            status=StageStatus.FAILED,
                            started_at_utc=st_start,
                            finished_at_utc=_utc_now(),
                            duration_seconds=elapsed,
                            outputs=sanitize_tracking_payload(outcome.outputs),
                            metrics=sanitize_tracking_payload(outcome.metrics),
                            validation_checks=outcome.validation_checks,
                            artifact_hashes=outcome.artifact_hashes,
                            error_message=f"Validation check(s) failed: {failed_checks}",
                        )
                        log_event(
                            self.logger,
                            logging.ERROR,
                            "pipeline_stage_validation_failed",
                            pipeline_name=config.pipeline_name,
                            stage_name=name,
                            failed_checks=failed_checks,
                        )
                    else:
                        results_by_name[name] = StageResult(
                            stage_name=name,
                            depends_on=list(stage.depends_on),
                            status=StageStatus.SUCCEEDED,
                            started_at_utc=st_start,
                            finished_at_utc=_utc_now(),
                            duration_seconds=elapsed,
                            outputs=sanitize_tracking_payload(outcome.outputs),
                            metrics=sanitize_tracking_payload(outcome.metrics),
                            validation_checks=outcome.validation_checks,
                            artifact_hashes=outcome.artifact_hashes,
                        )
                        log_event(
                            self.logger,
                            logging.INFO,
                            "pipeline_stage_succeeded",
                            pipeline_name=config.pipeline_name,
                            stage_name=name,
                            duration_s=elapsed,
                        )
                except Exception as exc:
                    elapsed = round(time.perf_counter() - t0, 4)
                    if failed_stage is None:
                        failed_stage = name
                    err_msg = redact_tracking_string(f"{type(exc).__name__}: {exc}")[:400]
                    results_by_name[name] = StageResult(
                        stage_name=name,
                        depends_on=list(stage.depends_on),
                        status=StageStatus.FAILED,
                        started_at_utc=st_start,
                        finished_at_utc=_utc_now(),
                        duration_seconds=elapsed,
                        error_message=err_msg,
                    )
                    log_event(
                        self.logger,
                        logging.ERROR,
                        "pipeline_stage_failed",
                        pipeline_name=config.pipeline_name,
                        stage_name=name,
                        error_type=type(exc).__name__,
                    )
        finally:
            set_run_id(None)

        overall_status = StageStatus.FAILED if failed_stage is not None else StageStatus.SUCCEEDED
        total_sec = round(time.perf_counter() - t_pipe, 4)
        ordered_results = [results_by_name[n] for n in self.execution_order]

        report = PipelineRunReport(
            pipeline_name=config.pipeline_name,
            run_id=config.run_id,
            module=config.module,
            domain=config.domain,
            task_key=config.task_key,
            model_version=config.model_version,
            status=overall_status,
            started_at_utc=started_utc,
            finished_at_utc=_utc_now(),
            duration_seconds=total_sec,
            random_seed=config.random_seed,
            run_dir=normalize_relative_path(target_dir, self.repo_root),
            execution_order=list(self.execution_order),
            stages=ordered_results,
            failed_stage=failed_stage,
            registered_model_keys=list(ctx.state.get("registered_model_keys", [])),
            experiment_run_ids=list(ctx.state.get("experiment_run_ids", [])),
            production_artifacts_untouched=True,
            notes=list(ctx.state.get("notes", [])),
        )
        sealed = report.model_copy(update={"manifest_sha256": _compute_manifest_sha256(report)})

        manifest_path = target_dir / "pipeline_manifest.json"
        tmp = manifest_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(sealed.model_dump(mode="json"), indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, manifest_path)
        return sealed
