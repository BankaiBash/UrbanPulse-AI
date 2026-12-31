"""Pydantic v2 schemas for M11.3 immutable Model Versioning and Registry."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from urbanpulse.mlops.schemas import BaselineComparison, DatasetMetadata, FeatureConfig


class ModelStatus(StrEnum):
    """Explicit lifecycle state distinguishing experimental, validated, and production models."""

    EXPERIMENTAL = "experimental"
    VALIDATED = "validated"
    PRODUCTION = "production"
    ARCHIVED = "archived"
    REJECTED = "rejected"


class DependencyInfo(BaseModel):
    """Non-sensitive runtime dependency snapshot recorded with a model version."""

    model_config = ConfigDict(extra="forbid")

    python_version: str
    package_versions: dict[str, str] = Field(default_factory=dict)


class ModelVersionEntry(BaseModel):
    """Immutable versioned metadata record for one persisted model artifact."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0.0"
    model_key: str
    model_name: str
    version: str
    module: str
    domain: str
    task_key: str
    model_type: str = "ml"
    dataset: DatasetMetadata
    feature_schema: FeatureConfig
    model_config_params: dict[str, Any] = Field(default_factory=dict)
    trained_at_utc: str
    random_seed: int | None = None
    val_metrics: dict[str, float | int | str | None] = Field(default_factory=dict)
    test_metrics: dict[str, float | int | str | None] = Field(default_factory=dict)
    baseline_comparison: BaselineComparison | None = None
    artifact_path: str
    artifact_sha256: str
    artifact_size_bytes: int = Field(ge=0)
    dependencies: DependencyInfo
    status: ModelStatus = ModelStatus.EXPERIMENTAL
    known_limitations: list[str] = Field(default_factory=list)
    experiment_run_id: str | None = None
    approved_by: str | None = None
    approved_at_utc: str | None = None
    registered_at_utc: str
    entry_sha256: str = ""


class PromotionEvent(BaseModel):
    """Append-only audit record for every lifecycle transition, promotion, or rollback."""

    model_config = ConfigDict(extra="forbid")

    event_id: str
    model_key: str
    version: str
    task_key: str
    from_status: str | None
    to_status: str
    actor: str
    reason: str
    approved: bool = False
    gate_passed: bool = True
    override_used: bool = False
    override_reason: str | None = None
    timestamp_utc: str


class RegistryPointer(BaseModel):
    """Active production pointer and rollback target for a single task slot."""

    model_config = ConfigDict(extra="forbid")

    task_key: str
    production_model_key: str | None = None
    production_version: str | None = None
    previous_production_model_key: str | None = None
    previous_production_version: str | None = None
    updated_at_utc: str
    updated_by: str


class ArtifactIntegrityResult(BaseModel):
    """Verification outcome for one registered model binary."""

    model_key: str
    version: str
    artifact_path: str
    expected_sha256: str
    actual_sha256: str | None = None
    exists: bool
    integrity_ok: bool
    status_code: str


class ModelComparisonRow(BaseModel):
    """Single row in a registry model-comparison table."""

    model_key: str
    model_name: str
    version: str
    status: str
    artifact_exists: bool
    artifact_sha256: str
    dataset_fingerprint_sha256: str | None = None
    feature_hash_sha256: str
    primary_metric_value: float | None = None
    delta_vs_best: float | None = None
    delta_vs_best_pct: float | None = None
    val_rmse: float | None = None
    val_mae: float | None = None
    test_rmse: float | None = None
    test_mae: float | None = None
    beats_baseline_rmse: bool | None = None


class ModelComparisonReport(BaseModel):
    """Comparison across registered versions/models for a task or explicit list."""

    primary_metric: str
    eval_split: str
    lower_is_better: bool
    model_count: int
    best_model_key: str | None = None
    best_version: str | None = None
    best_metric_value: float | None = None
    consistency_warnings: list[str] = Field(default_factory=list)
    rows: list[ModelComparisonRow] = Field(default_factory=list)
