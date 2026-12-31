"""Pydantic v2 schemas for M11.4 modular ML pipeline orchestration."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class StageStatus(StrEnum):
    """Execution status of a single DAG pipeline stage."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED_UPSTREAM_FAILED = "skipped_upstream_failed"


class StageResult(BaseModel):
    """Structured output record for one executed or skipped pipeline stage."""

    model_config = ConfigDict(extra="forbid")

    stage_name: str
    depends_on: list[str] = Field(default_factory=list)
    status: StageStatus
    started_at_utc: str | None = None
    finished_at_utc: str | None = None
    duration_seconds: float | None = None
    outputs: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, Any] = Field(default_factory=dict)
    validation_checks: dict[str, bool] = Field(default_factory=dict)
    artifact_hashes: dict[str, str] = Field(default_factory=dict)
    error_message: str | None = None


class PipelineConfig(BaseModel):
    """Configurable, reproducible parameters for one pipeline execution."""

    model_config = ConfigDict(extra="forbid")

    pipeline_name: str
    run_id: str
    module: str
    domain: str
    task_key: str
    model_version: str
    random_seed: int = 42
    params: dict[str, Any] = Field(default_factory=dict)


class PipelineRunReport(BaseModel):
    """Immutable run manifest persisted for every pipeline execution (pass or fail)."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0.0"
    pipeline_name: str
    run_id: str
    module: str
    domain: str
    task_key: str
    model_version: str
    status: StageStatus
    started_at_utc: str
    finished_at_utc: str
    duration_seconds: float = Field(ge=0.0)
    random_seed: int
    run_dir: str
    execution_order: list[str] = Field(default_factory=list)
    stages: list[StageResult] = Field(default_factory=list)
    failed_stage: str | None = None
    registered_model_keys: list[str] = Field(default_factory=list)
    experiment_run_ids: list[str] = Field(default_factory=list)
    production_artifacts_untouched: bool = True
    notes: list[str] = Field(default_factory=list)
    manifest_sha256: str = ""
