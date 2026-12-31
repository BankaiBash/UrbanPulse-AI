"""Pydantic v2 schemas for M11.2 reproducible experiment tracking."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ExperimentStatus(StrEnum):
    """Lifecycle status for a tracked training or backfilled evaluation run."""

    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    IMPORTED = "imported"


class DatasetMetadata(BaseModel):
    """Dataset identity, fingerprint, and chronological split metadata."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    city_id: str
    data_type: str
    source_parquet: str | None = None
    source_fingerprint_sha256: str | None = None
    split_strategy: str = "chronological"
    split_row_counts: dict[str, int] = Field(default_factory=dict)
    split_cutoffs_utc: dict[str, str] = Field(default_factory=dict)
    temporal_coverage: dict[str, str] = Field(default_factory=dict)
    feature_manifest_path: str | None = None
    sensor_or_station_count: int | None = None
    notes: list[str] = Field(default_factory=list)


class FeatureConfig(BaseModel):
    """Reproducible feature-set specification and deterministic SHA-256 hash."""

    model_config = ConfigDict(extra="forbid")

    feature_count: int = Field(ge=0)
    feature_names: list[str] = Field(default_factory=list)
    feature_hash_sha256: str
    target_column: str | None = None
    horizon: int | None = None
    horizon_unit: str | None = None
    preprocessing_steps: list[str] = Field(default_factory=list)


class ExecutionEnvironment(BaseModel):
    """Non-sensitive runtime environment & dependency snapshot."""

    model_config = ConfigDict(extra="forbid")

    python_version: str
    platform_system: str
    platform_release: str
    machine: str
    cpu_count: int | None = None
    package_versions: dict[str, str] = Field(default_factory=dict)
    git_commit: str | None = None
    git_dirty: bool | None = None


class ArtifactRef(BaseModel):
    """Repo-relative POSIX reference to a persisted artifact with checksum."""

    model_config = ConfigDict(extra="forbid")

    role: str
    relative_path: str
    sha256: str | None = None
    size_bytes: int | None = None


class BaselineComparison(BaseModel):
    """Comparison against the best baseline evaluated on the identical split."""

    model_config = ConfigDict(extra="forbid")

    baseline_name: str
    eval_split: str
    baseline_mae: float | None = None
    baseline_rmse: float | None = None
    model_mae: float | None = None
    model_rmse: float | None = None
    rmse_improvement_pct: float | None = None
    beats_baseline_rmse: bool | None = None


class ExperimentRecord(BaseModel):
    """Immutable, tamper-evidenced record for one model experiment run."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0.0"
    experiment_id: str
    run_id: str
    parent_run_id: str | None = None
    module: str
    domain: str
    model_id: str
    model_name: str
    model_version: str
    task_key: str
    status: ExperimentStatus
    is_backfill_import: bool = False
    started_at_utc: str
    finished_at_utc: str | None = None
    duration_seconds: float | None = None
    random_seed: int | None = None
    training_config: dict[str, Any] = Field(default_factory=dict)
    hyperparameters: dict[str, Any] = Field(default_factory=dict)
    dataset: DatasetMetadata
    features: FeatureConfig
    train_metrics: dict[str, float | int | str | None] = Field(default_factory=dict)
    val_metrics: dict[str, float | int | str | None] = Field(default_factory=dict)
    test_metrics: dict[str, float | int | str | None] = Field(default_factory=dict)
    baseline_comparison: BaselineComparison | None = None
    artifacts: list[ArtifactRef] = Field(default_factory=list)
    environment: ExecutionEnvironment
    reproduce_command: str | None = None
    tags: dict[str, str] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)
    record_sha256: str = ""


class ExperimentComparisonRow(BaseModel):
    """Single row inside an experiment comparison matrix."""

    run_id: str
    module: str
    domain: str
    task_key: str
    model_name: str
    model_version: str
    status: str
    is_backfill_import: bool
    random_seed: int | None = None
    dataset_fingerprint_sha256: str | None = None
    feature_hash_sha256: str
    primary_metric_value: float | None = None
    delta_vs_best: float | None = None
    delta_vs_best_pct: float | None = None
    beats_baseline_rmse: bool | None = None
    val_rmse: float | None = None
    val_mae: float | None = None
    test_rmse: float | None = None
    test_mae: float | None = None
    duration_seconds: float | None = None
    hyperparameters: dict[str, Any] = Field(default_factory=dict)


class ExperimentComparisonReport(BaseModel):
    """Structured comparison across two or more tracked experiment runs."""

    primary_metric: str
    eval_split: str
    lower_is_better: bool
    run_count: int
    best_run_id: str | None = None
    best_metric_value: float | None = None
    consistency_warnings: list[str] = Field(default_factory=list)
    rows: list[ExperimentComparisonRow] = Field(default_factory=list)
