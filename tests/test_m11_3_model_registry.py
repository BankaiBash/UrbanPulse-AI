"""M11.3 — Independent validation tests for immutable Model Versioning and Registry."""

from __future__ import annotations

from pathlib import Path

import joblib
import pytest
from sklearn.linear_model import Ridge

from urbanpulse.mlops.registry import ModelRegistry, compute_entry_sha256
from urbanpulse.mlops.registry_schemas import DependencyInfo, ModelStatus, ModelVersionEntry
from urbanpulse.mlops.registry_sync import sync_existing_models_to_registry
from urbanpulse.mlops.schemas import BaselineComparison, DatasetMetadata
from urbanpulse.mlops.tracker import build_feature_config, sha256_file


def _make_dummy_model(path: Path, alpha: float = 1.0) -> tuple[str, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    model = Ridge(alpha=alpha)
    model.fit([[0.0], [1.0], [2.0]], [0.0, 2.0, 4.0])
    joblib.dump(model, path)
    return sha256_file(path), path.stat().st_size


def _make_entry(
    repo_root: Path,
    model_key: str,
    version: str,
    rel_path: str,
    sha: str,
    size: int,
    *,
    task_key: str = "demo:1h",
    val_rmse: float = 10.0,
    test_rmse: float = 10.5,
    beats_baseline: bool = True,
    requested_status: ModelStatus = ModelStatus.EXPERIMENTAL,
) -> ModelVersionEntry:
    _ = repo_root
    return ModelVersionEntry(
        model_key=model_key,
        model_name="ridge",
        version=version,
        module="M4",
        domain="air_quality",
        task_key=task_key,
        model_type="ml",
        dataset=DatasetMetadata(
            dataset_id="demo_ds",
            city_id="kolkata",
            data_type="MODEL_PREDICTED",
            source_fingerprint_sha256="a" * 64,
        ),
        feature_schema=build_feature_config(["x"], target_column="y", horizon=1, horizon_unit="hours"),
        model_config_params={"alpha": 1.0},
        trained_at_utc="2026-12-30T00:00:00+00:00",
        random_seed=42,
        val_metrics={"rmse": val_rmse, "mae": val_rmse * 0.8},
        test_metrics={"rmse": test_rmse, "mae": test_rmse * 0.8},
        baseline_comparison=BaselineComparison(
            baseline_name="persistence",
            eval_split="test",
            baseline_rmse=12.0,
            model_rmse=test_rmse,
            rmse_improvement_pct=round(((12.0 - test_rmse) / 12.0) * 100.0, 2),
            beats_baseline_rmse=beats_baseline,
        ),
        artifact_path=rel_path,
        artifact_sha256=sha,
        artifact_size_bytes=size,
        dependencies=DependencyInfo(python_version="3.13.6", package_versions={"scikit-learn": "1.10.0"}),
        status=requested_status,
        known_limitations=["Synthetic unit-test model."],
        registered_at_utc="2026-12-30T00:00:01+00:00",
    )


def test_immutability_and_no_auto_production_on_registration(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    sha, sz = _make_dummy_model(repo / "models" / "m_v1.joblib")
    reg = ModelRegistry(repo / "registry", repo_root=repo)

    # Even requesting PRODUCTION during register() MUST downgrade to EXPERIMENTAL
    entry = _make_entry(repo, "demo:1h:ridge", "v1", "models/m_v1.joblib", sha, sz, requested_status=ModelStatus.PRODUCTION)
    stored = reg.register(entry, actor="trainer")
    assert stored.status == ModelStatus.EXPERIMENTAL
    assert stored.approved_by is None
    assert compute_entry_sha256(stored) == stored.entry_sha256

    # Duplicate version rejected (no accidental replacement)
    with pytest.raises(FileExistsError):
        reg.register(entry)

    # Direct promotion from experimental -> production blocked
    with pytest.raises(ValueError, match="validate first"):
        reg.promote_to_production("demo:1h:ridge", "v1", actor="reviewer", reason="skip val", approved=True)

    # Path traversal rejected
    bad = _make_entry(repo, "demo:1h:bad", "v1", "../outside.joblib", sha, sz)
    with pytest.raises(ValueError, match="Unsafe"):
        reg.register(bad)


def test_full_lifecycle_promotion_baseline_gate_and_rollback(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    sha1, sz1 = _make_dummy_model(repo / "models" / "m_v1.joblib", alpha=1.0)
    sha2, sz2 = _make_dummy_model(repo / "models" / "m_v2.joblib", alpha=5.0)
    sha3, sz3 = _make_dummy_model(repo / "models" / "m_bad.joblib", alpha=50.0)
    reg = ModelRegistry(repo / "registry", repo_root=repo)

    reg.register(_make_entry(repo, "demo:1h:ridge", "v1", "models/m_v1.joblib", sha1, sz1, val_rmse=10.0, test_rmse=10.2))
    reg.register(_make_entry(repo, "demo:1h:ridge", "v2", "models/m_v2.joblib", sha2, sz2, val_rmse=9.2, test_rmse=9.4))
    reg.register(
        _make_entry(
            repo,
            "demo:1h:ridge",
            "v_bad",
            "models/m_bad.joblib",
            sha3,
            sz3,
            val_rmse=15.0,
            test_rmse=15.5,
            beats_baseline=False,
        )
    )

    reg.validate_version("demo:1h:ridge", "v1", actor="qa", reason="Metrics verified")
    reg.validate_version("demo:1h:ridge", "v2", actor="qa", reason="Metrics verified")
    reg.validate_version("demo:1h:ridge", "v_bad", actor="qa", reason="Logged underperformance")

    # Promotion without approved=True blocked
    with pytest.raises(PermissionError):
        reg.promote_to_production("demo:1h:ridge", "v1", actor="qa", reason="Missing approval", approved=False)

    # Underperforming model blocked by baseline gate unless explicit override reason provided
    with pytest.raises(ValueError, match="baseline gate"):
        reg.promote_to_production("demo:1h:ridge", "v_bad", actor="qa", reason="Try anyway", approved=True)

    # Promote v1 -> production
    reg.promote_to_production("demo:1h:ridge", "v1", actor="lead", reason="Initial release", approved=True)
    prod1 = reg.get_production("demo:1h")
    assert prod1 is not None and prod1.version == "v1"

    # Promote v2 -> production (archives v1)
    reg.promote_to_production("demo:1h:ridge", "v2", actor="lead", reason="Lower RMSE", approved=True)
    prod2 = reg.get_production("demo:1h")
    assert prod2 is not None and prod2.version == "v2"
    v1_after = reg.get("demo:1h:ridge", "v1")
    assert v1_after is not None and v1_after.status == ModelStatus.ARCHIVED

    # Rollback restores v1 to production and archives v2
    restored = reg.rollback("demo:1h", actor="ops", reason="Latency regression in v2")
    assert restored.version == "v1"
    assert restored.status == ModelStatus.PRODUCTION
    v2_after = reg.get("demo:1h:ridge", "v2")
    assert v2_after is not None and v2_after.status == ModelStatus.ARCHIVED

    # Safe load via task_key loads restored production model
    loaded_est = reg.load_model(task_key="demo:1h")
    assert hasattr(loaded_est, "predict")

    # Comparison ranks v2 ahead of v1 ahead of v_bad
    cmp = reg.compare_models(task_key="demo:1h", eval_split="test", primary_metric="rmse")
    assert cmp.best_version == "v2"
    assert len(cmp.rows) == 3

    # Full append-only audit trail recorded
    events = reg.list_events(task_key="demo:1h")
    assert len(events) >= 9


def test_missing_and_tampered_artifact_handling(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    m_path = repo / "models" / "m_v1.joblib"
    sha, sz = _make_dummy_model(m_path)
    reg = ModelRegistry(repo / "registry", repo_root=repo)
    reg.register(_make_entry(repo, "demo:1h:ridge", "v1", "models/m_v1.joblib", sha, sz))

    # Tamper with artifact binary
    m_path.write_bytes(b"corrupted bytes")
    tampered = reg.verify_artifact("demo:1h:ridge", "v1")
    assert tampered.integrity_ok is False
    assert tampered.status_code == "CHECKSUM_MISMATCH"
    with pytest.raises(ValueError, match="CHECKSUM_MISMATCH"):
        reg.load_model("demo:1h:ridge", "v1")
    with pytest.raises(ValueError, match="CHECKSUM_MISMATCH"):
        reg.validate_version("demo:1h:ridge", "v1", actor="qa", reason="should fail")

    # Remove artifact binary
    m_path.unlink()
    missing = reg.verify_artifact("demo:1h:ridge", "v1")
    assert missing.exists is False
    assert missing.status_code == "ARTIFACT_MISSING"
    assert len(reg.list_models()) == 1  # Listing never crashes
    with pytest.raises(FileNotFoundError):
        reg.load_model("demo:1h:ridge", "v1")

    audit = reg.audit_all_artifacts()
    assert audit["all_ok"] is False
    assert audit["status_counts"]["ARTIFACT_MISSING"] == 1


def test_real_workspace_sync_all_108_models_and_manifest_reproducibility(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    reg_dir = tmp_path / "registry"
    reg = ModelRegistry(reg_dir, repo_root=root)

    counts = sync_existing_models_to_registry(reg, root=root, export_manifest=True)
    assert counts["m3_baselines"] == 3
    assert counts["m3_advanced"] == 6
    assert counts["m4_cams"] == 72
    assert counts["m4_openaq"] == 12
    assert counts["m7_transit"] == 15
    assert counts["total"] == 108

    # Idempotent repeat sync
    counts2 = sync_existing_models_to_registry(reg, root=root, export_manifest=True)
    assert counts2["total"] == 108
    assert len(reg.list_models(limit=500)) == 108

    # All 108 models begin as EXPERIMENTAL (none auto-promoted)
    assert len(reg.list_models(status=ModelStatus.PRODUCTION, limit=500)) == 0
    assert len(reg.list_models(status=ModelStatus.EXPERIMENTAL, limit=500)) == 108

    # All 108 binaries pass SHA-256 integrity audit
    audit = reg.audit_all_artifacts()
    assert audit["total_models"] == 108
    assert audit["all_ok"] is True
    assert audit["status_counts"] == {"OK": 108}

    # Exported manifest is deterministic & contains zero absolute paths
    m1 = reg.export_manifest(tmp_path / "m1.json")
    m2 = reg.export_manifest(tmp_path / "m2.json")
    assert m1["manifest_sha256"] == m2["manifest_sha256"]
    for entry in m1["models"]:
        assert not Path(entry["artifact_path"]).is_absolute()
        assert ":\\" not in entry["artifact_path"]
