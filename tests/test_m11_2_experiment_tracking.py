"""M11.2 — Tests for reproducible training and experiment tracking."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from urbanpulse.air_quality.advanced_models import run_m4_advanced_models
from urbanpulse.mlops.adapters import import_representative_experiments
from urbanpulse.mlops.schemas import (
    ArtifactRef,
    BaselineComparison,
    DatasetMetadata,
    ExperimentRecord,
    ExperimentStatus,
)
from urbanpulse.mlops.tracker import (
    ExperimentTracker,
    build_feature_config,
    capture_environment,
    compute_feature_hash,
    normalize_relative_path,
)


def _sample_record(
    run_id: str,
    *,
    model_name: str = "ridge",
    val_rmse: float = 10.5,
    test_rmse: float = 11.2,
    seed: int = 42,
    dataset_fp: str = "a" * 64,
    features: list[str] | None = None,
    extra_config: dict[str, object] | None = None,
) -> ExperimentRecord:
    feats = features or ["f1", "f2", "f3"]
    return ExperimentRecord(
        experiment_id="exp_demo",
        run_id=run_id,
        module="M4",
        domain="air_quality",
        model_id=f"demo_{model_name}",
        model_name=model_name,
        model_version="v1",
        task_key="demo:pm25:1h",
        status=ExperimentStatus.COMPLETED,
        is_backfill_import=False,
        started_at_utc="2026-12-30T00:00:00+00:00",
        finished_at_utc="2026-12-30T00:00:05+00:00",
        duration_seconds=5.0,
        random_seed=seed,
        training_config=extra_config or {"split": "chronological"},
        hyperparameters={"alpha": 10.0} if model_name == "ridge" else {"n_estimators": 50},
        dataset=DatasetMetadata(
            dataset_id="kolkata_air_quality_cams",
            city_id="kolkata",
            data_type="MODEL_PREDICTED",
            source_fingerprint_sha256=dataset_fp,
            split_row_counts={"train": 521, "val": 111, "test": 112},
        ),
        features=build_feature_config(
            feats,
            target_column="target_1h",
            horizon=1,
            horizon_unit="hours",
            preprocessing_steps=["median_imputer"],
        ),
        train_metrics={"rmse": val_rmse - 1.0, "mae": 5.0},
        val_metrics={"rmse": val_rmse, "mae": 7.0},
        test_metrics={"rmse": test_rmse, "mae": 7.5},
        baseline_comparison=BaselineComparison(
            baseline_name="persistence",
            eval_split="test",
            baseline_rmse=12.0,
            model_rmse=test_rmse,
            rmse_improvement_pct=round(((12.0 - test_rmse) / 12.0) * 100.0, 2),
            beats_baseline_rmse=test_rmse < 12.0,
        ),
        artifacts=[
            ArtifactRef(role="model", relative_path="artifacts/models/demo.joblib", sha256="b" * 64, size_bytes=123)
        ],
        environment=capture_environment(include_git=False),
        reproduce_command="python scripts/run_m4_5_advanced.py",
        tags={"pollutant": "pm25"},
    )


def test_tracker_immutable_history_and_integrity_verification(tmp_path: Path) -> None:
    tracker = ExperimentTracker(tmp_path / "exp")
    rec = _sample_record("run_001")
    run_file = tracker.log_run(rec)
    assert run_file.exists()

    # Duplicate run_id rejected (append-only history)
    with pytest.raises(FileExistsError):
        tracker.log_run(rec)

    # Idempotent skip_if_exists preserves original file
    assert tracker.log_run(rec, skip_if_exists=True) == run_file

    # Integrity verification passes on untouched record
    verdict = tracker.verify_run_integrity("run_001")
    assert verdict["integrity_ok"] is True
    assert verdict["db_digest_ok"] is True
    assert verdict["file_digest_ok"] is True

    # Tampering with immutable JSON file is detected
    data = json.loads(run_file.read_text(encoding="utf-8"))
    data["val_metrics"]["rmse"] = 0.01
    run_file.write_text(json.dumps(data), encoding="utf-8")
    tampered = tracker.verify_run_integrity("run_001")
    assert tampered["integrity_ok"] is False
    assert tampered["file_digest_ok"] is False


def test_tracker_redacts_secrets_and_personal_paths(tmp_path: Path) -> None:
    tracker = ExperimentTracker(tmp_path / "exp")
    rec = _sample_record(
        "run_secret_test",
        extra_config={
            "api_key": "should-never-appear-123",
            "nested": {"password": "pw", "bearer": "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"},
            "note": "raw=sk-testdummysecretvalue0123456789 path=C:\\Users\\fakeuser\\secret.env",
            "unix_note": "/home/fakeuser/.env",
        },
    )
    run_file = tracker.log_run(rec)
    raw_text = run_file.read_text(encoding="utf-8")
    for forbidden in (
        "should-never-appear-123",
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9",
        "sk-testdummysecretvalue0123456789",
        "fakeuser",
    ):
        assert forbidden not in raw_text
    assert "[REDACTED_SECRET]" in raw_text
    assert "[REDACTED_PATH]" in raw_text

    # Stored environment never contains environment variables
    loaded = tracker.get_run("run_secret_test")
    assert loaded is not None
    assert loaded.environment.python_version
    assert "scikit-learn" in loaded.environment.package_versions


def test_compare_runs_ranks_and_flags_drift(tmp_path: Path) -> None:
    tracker = ExperimentTracker(tmp_path / "exp")
    tracker.log_run(_sample_record("r_ridge", model_name="ridge", val_rmse=10.0, test_rmse=11.0, seed=42))
    tracker.log_run(
        _sample_record(
            "r_rf",
            model_name="random_forest",
            val_rmse=12.5,
            test_rmse=13.0,
            seed=99,
            dataset_fp="c" * 64,
            features=["f1", "f2"],
        )
    )

    cmp_val = tracker.compare_runs(task_key="demo:pm25:1h", primary_metric="rmse", eval_split="val")
    assert cmp_val.run_count == 2
    assert cmp_val.best_run_id == "r_ridge"
    assert cmp_val.rows[0].run_id == "r_ridge"
    assert cmp_val.rows[0].delta_vs_best == 0.0
    assert cmp_val.rows[1].delta_vs_best == 2.5
    assert cmp_val.rows[1].delta_vs_best_pct == 25.0
    assert any("Dataset fingerprint mismatch" in w for w in cmp_val.consistency_warnings)
    assert any("Feature configuration hash differs" in w for w in cmp_val.consistency_warnings)
    assert any("Different random seeds" in w for w in cmp_val.consistency_warnings)


def test_feature_hash_and_relative_path_normalization() -> None:
    assert compute_feature_hash(["a", "b"]) == compute_feature_hash(["a", "b"])
    assert compute_feature_hash(["a", "b"]) != compute_feature_hash(["b", "a"])

    root = Path(__file__).resolve().parents[1]
    abs_path = root / "artifacts" / "models" / "transit" / "model_registry.json"
    assert normalize_relative_path(abs_path, root) == "artifacts/models/transit/model_registry.json"


def test_import_representative_m3_m4_m7_runs(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    tracker = ExperimentTracker(tmp_path / "exp", repo_root=root)

    first = import_representative_experiments(tracker, root=root)
    assert len(first["M3"]) == 6  # 2 ML models x 3 horizons
    assert len(first["M4"]) == 12  # 2 pollutants x 2 horizons x 3 models
    assert len(first["M7"]) == 6  # 2 horizons x 3 models

    total = len(tracker.list_runs(limit=100))
    assert total == 24

    # Idempotent repeat import creates zero duplicates
    import_representative_experiments(tracker, root=root)
    assert len(tracker.list_runs(limit=100)) == 24

    # Every imported record uses relative POSIX paths, honest backfill flag, and valid digest
    for rec in tracker.list_runs(limit=100):
        assert rec.is_backfill_import is True
        assert rec.dataset.source_fingerprint_sha256
        assert rec.features.feature_count > 0
        assert tracker.verify_run_integrity(rec.run_id)["integrity_ok"] is True
        for art in rec.artifacts:
            assert not Path(art.relative_path).is_absolute()
            assert ":\\" not in art.relative_path

    # Cross-model comparison works on imported NYC MTA 1h runs
    cmp_m7 = tracker.compare_runs(task_key="nyc_mta:1h", eval_split="test", primary_metric="rmse")
    assert cmp_m7.run_count == 3
    assert cmp_m7.best_run_id is not None
    assert cmp_m7.consistency_warnings == []


def test_live_tracked_m4_reproducibility_isolated(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    tracker_dir = tmp_path / "exp"
    r1 = run_m4_advanced_models(
        root=root,
        output_dir=tmp_path / "m4_run1",
        pollutants=("pm25",),
        track_experiment=True,
        tracker_dir=tracker_dir,
    )
    tracker = ExperimentTracker(tracker_dir, repo_root=root)
    runs = tracker.list_runs(module="M4", task_key="kolkata_air_quality_cams:pm25:1h")
    assert len(runs) == 3
    assert all(r.is_backfill_import is False for r in runs)
    assert all(tracker.verify_run_integrity(r.run_id)["integrity_ok"] for r in runs)

    # Re-running with same seed produces identical pm25 1h test RMSE
    r2 = run_m4_advanced_models(
        root=root,
        output_dir=tmp_path / "m4_run2",
        pollutants=("pm25",),
        track_experiment=False,
    )
    sel1 = next(s for s in r1["selections"] if s["pollutant"] == "pm25" and s["horizon_hours"] == 1)
    sel2 = next(s for s in r2["selections"] if s["pollutant"] == "pm25" and s["horizon_hours"] == 1)
    assert sel1["selected_model"] == sel2["selected_model"]
    assert sel1["test_metrics"]["rmse"] == sel2["test_metrics"]["rmse"]
