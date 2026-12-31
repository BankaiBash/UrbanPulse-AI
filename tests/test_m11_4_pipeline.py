"""M11.4 — Tests for DAG pipeline runner, safety guardrails, and 8-stage pipelines."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

import pytest

from urbanpulse.mlops.pipeline import (
    MLPipelineRunner,
    PipelineContext,
    PipelineStage,
    StageOutcome,
    resolve_execution_order,
)
from urbanpulse.mlops.pipeline_schemas import PipelineConfig, StageStatus
from urbanpulse.mlops.pipelines import (
    build_kolkata_aq_8stage_stages,
    build_nyc_mta_verify_8stage_stages,
)
from urbanpulse.mlops.registry import ModelRegistry
from urbanpulse.mlops.registry_schemas import ModelStatus
from urbanpulse.mlops.registry_sync import sync_existing_models_to_registry


def test_dag_resolution_errors_and_determinism() -> None:
    def _noop(_ctx: PipelineContext) -> StageOutcome:
        return StageOutcome()

    # Valid diamond DAG resolved deterministically
    diamond = [
        PipelineStage("d", ("b", "c"), _noop),
        PipelineStage("c", ("a",), _noop),
        PipelineStage("b", ("a",), _noop),
        PipelineStage("a", (), _noop),
    ]
    assert resolve_execution_order(diamond) == ["a", "b", "c", "d"]

    # Duplicate stage
    with pytest.raises(ValueError, match="Duplicate"):
        resolve_execution_order([PipelineStage("a", (), _noop), PipelineStage("a", (), _noop)])

    # Missing dependency
    with pytest.raises(ValueError, match="unknown"):
        resolve_execution_order([PipelineStage("a", ("missing",), _noop)])

    # Cycle
    with pytest.raises(ValueError, match="Cycle"):
        resolve_execution_order([PipelineStage("a", ("b",), _noop), PipelineStage("b", ("a",), _noop)])


def test_production_models_dir_blocked_and_failure_propagates(tmp_path: Path) -> None:
    root = tmp_path / "repo"

    def _ok(_ctx: PipelineContext) -> StageOutcome:
        return StageOutcome(outputs={"ok": True}, validation_checks={"good": True})

    def _boom(_ctx: PipelineContext) -> StageOutcome:
        raise RuntimeError("Upstream failed with sk-testdummysecretvalue0123456789")

    def _bad_check(_ctx: PipelineContext) -> StageOutcome:
        return StageOutcome(validation_checks={"leakage_free": False})

    # Hard block on writing into artifacts/models/
    runner = MLPipelineRunner([PipelineStage("s1", (), _ok)], repo_root=root, pipelines_root=tmp_path / "pipes")
    cfg = PipelineConfig(
        pipeline_name="guard_test",
        run_id="r1",
        module="M4",
        domain="air_quality",
        task_key="demo",
        model_version="v1",
    )
    with pytest.raises(PermissionError, match="artifacts/models"):
        runner.run(cfg, run_dir=root / "artifacts" / "models" / "should_fail")

    # Failure propagation + secret redaction + manifest persisted
    fail_runner = MLPipelineRunner(
        [
            PipelineStage("s1", (), _ok),
            PipelineStage("s2", ("s1",), _boom),
            PipelineStage("s3", ("s2",), _ok),
            PipelineStage("s4", ("s1",), _bad_check),
        ],
        repo_root=root,
        pipelines_root=tmp_path / "pipes",
    )
    rep = fail_runner.run(cfg)
    assert rep.status == StageStatus.FAILED
    assert rep.failed_stage in {"s2", "s4"}
    status_by_name = {s.stage_name: s.status for s in rep.stages}
    assert status_by_name["s1"] == StageStatus.SUCCEEDED
    assert status_by_name["s2"] == StageStatus.FAILED
    assert status_by_name["s3"] == StageStatus.SKIPPED_UPSTREAM_FAILED
    assert status_by_name["s4"] == StageStatus.FAILED
    s2_err = next(s.error_message for s in rep.stages if s.stage_name == "s2")
    assert s2_err is not None
    assert "sk-testdummysecretvalue0123456789" not in s2_err
    assert "[REDACTED_SECRET]" in s2_err
    assert (tmp_path / "pipes" / "guard_test" / "r1" / "pipeline_manifest.json").exists()

    # Duplicate run_id prevented (safe reruns)
    with pytest.raises(FileExistsError):
        fail_runner.run(cfg)


def test_kolkata_aq_8stage_end_to_end_reproducible_and_isolated(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    # Place isolated run outputs inside repo_root/artifacts/pipelines/_pytest_* so
    # ModelRegistry containment checks (which reject paths outside repo_root) pass cleanly.
    pipes_dir = root / "artifacts" / "pipelines" / f"_pytest_{uuid.uuid4().hex[:8]}"
    tracker_dir = tmp_path / "exp"
    reg_dir = tmp_path / "reg"

    try:
        stages = build_kolkata_aq_8stage_stages(
            pollutant="pm25",
            horizon_hours=1,
            tracker_dir=tracker_dir,
            registry_dir=reg_dir,
        )
        runner = MLPipelineRunner(stages, repo_root=root, pipelines_root=pipes_dir)

        cfg1 = PipelineConfig(
            pipeline_name="kolkata_aq_pm25_1h",
            run_id="run_det_1",
            module="M4",
            domain="air_quality",
            task_key="kolkata_air_quality_cams:pm25:1h",
            model_version="pipe_v1",
            random_seed=42,
        )
        rep1 = runner.run(cfg1)
        assert rep1.status == StageStatus.SUCCEEDED
        assert rep1.production_artifacts_untouched is True
        assert len(rep1.stages) == 8
        assert all(s.status == StageStatus.SUCCEEDED for s in rep1.stages)
        assert len(rep1.registered_model_keys) == 3

        # Registered models must ALL be experimental (never auto-promoted)
        registry = ModelRegistry(reg_dir, repo_root=root)
        assert len(registry.list_models(status=ModelStatus.PRODUCTION)) == 0
        assert len(registry.list_models(status=ModelStatus.EXPERIMENTAL)) == 3
        audit = registry.audit_all_artifacts()
        assert audit["all_ok"] is True

        # Repeat run with identical seed produces identical test RMSE and selected model
        cfg2 = cfg1.model_copy(update={"run_id": "run_det_2", "model_version": "pipe_v2"})
        rep2 = runner.run(cfg2)
        assert rep2.status == StageStatus.SUCCEEDED
        ev1 = next(s for s in rep1.stages if s.stage_name == "evaluation")
        ev2 = next(s for s in rep2.stages if s.stage_name == "evaluation")
        assert ev1.outputs["selected_model"] == ev2.outputs["selected_model"]
        assert ev1.metrics["models"] == ev2.metrics["models"]
    finally:
        if pipes_dir.exists():
            shutil.rmtree(pipes_dir)


def test_nyc_mta_verify_8stage_no_retrain(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    reg_dir = tmp_path / "reg"
    reg = ModelRegistry(reg_dir, repo_root=root)
    sync_existing_models_to_registry(reg, root=root, export_manifest=False)

    stages = build_nyc_mta_verify_8stage_stages(horizon_hours=1, registry_dir=reg_dir)
    runner = MLPipelineRunner(stages, repo_root=root, pipelines_root=tmp_path / "pipes")
    cfg = PipelineConfig(
        pipeline_name="nyc_mta_1h_verify",
        run_id="nyc_ver_1",
        module="M7",
        domain="transit",
        task_key="nyc_mta:1h",
        model_version="m7_4_v1",
        random_seed=42,
    )
    rep = runner.run(cfg)
    assert rep.status == StageStatus.SUCCEEDED
    assert len(rep.stages) == 8
    assert all(s.status == StageStatus.SUCCEEDED for s in rep.stages)
    tr_stage = next(s for s in rep.stages if s.stage_name == "training")
    assert tr_stage.outputs["retrained"] is False
