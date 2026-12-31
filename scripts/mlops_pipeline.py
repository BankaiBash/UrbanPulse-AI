"""CLI for M11.4 Automated Modular ML Pipeline Engineering.

Examples (Windows PowerShell):
    .\\.venv\\Scripts\\python.exe scripts\\mlops_pipeline.py run-aq-pm25 --pollutant pm25 --horizon 1 --seed 42
    .\\.venv\\Scripts\\python.exe scripts\\mlops_pipeline.py run-nyc-verify --horizon 1
    .\\.venv\\Scripts\\python.exe scripts\\mlops_pipeline.py list
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.mlops.pipeline import DEFAULT_PIPELINES_DIR, MLPipelineRunner  # noqa: E402
from urbanpulse.mlops.pipeline_schemas import PipelineConfig, StageStatus  # noqa: E402
from urbanpulse.mlops.pipelines import (  # noqa: E402
    build_kolkata_aq_8stage_stages,
    build_nyc_mta_verify_8stage_stages,
)


def _new_run_id(prefix: str) -> str:
    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"{prefix}_{ts}_{uuid.uuid4().hex[:6]}"


def main() -> int:
    parser = argparse.ArgumentParser(description="UrbanPulse AI M11.4 ML Pipeline CLI")
    parser.add_argument("--pipelines-dir", type=Path, default=None)
    parser.add_argument("--tracker-dir", type=Path, default=None)
    parser.add_argument("--registry-dir", type=Path, default=None)
    sub = parser.add_subparsers(dest="command", required=True)

    p_aq = sub.add_parser(
        "run-aq-pm25",
        help="Run the live 8-stage Kolkata AQ pipeline (isolated output, registers as experimental).",
    )
    p_aq.add_argument("--pollutant", default="pm25", choices=["pm25", "pm10", "no2", "so2", "co", "o3"])
    p_aq.add_argument("--horizon", type=int, default=1, choices=[1, 3, 6, 12])
    p_aq.add_argument("--seed", type=int, default=42)
    p_aq.add_argument("--model-version", default=None)
    p_aq.add_argument("--run-id", default=None)

    p_nyc = sub.add_parser(
        "run-nyc-verify",
        help="Run the non-retraining 8-stage verification DAG on persisted M7.4 NYC MTA models.",
    )
    p_nyc.add_argument("--horizon", type=int, default=1, choices=[1, 3, 6, 12, 24])
    p_nyc.add_argument("--run-id", default=None)

    sub.add_parser("list", help="List persisted pipeline run manifests.")

    args = parser.parse_args()
    pipelines_root = args.pipelines_dir or (ROOT / DEFAULT_PIPELINES_DIR)

    if args.command == "run-aq-pm25":
        run_id = args.run_id or _new_run_id(f"aq_{args.pollutant}_h{args.horizon}")
        model_version = args.model_version or f"pipe_{run_id}"
        stages = build_kolkata_aq_8stage_stages(
            pollutant=args.pollutant,
            horizon_hours=args.horizon,
            tracker_dir=args.tracker_dir,
            registry_dir=args.registry_dir,
        )
        runner = MLPipelineRunner(stages, repo_root=ROOT, pipelines_root=pipelines_root)
        cfg = PipelineConfig(
            pipeline_name=f"kolkata_aq_{args.pollutant}_{args.horizon}h",
            run_id=run_id,
            module="M4",
            domain="air_quality",
            task_key=f"kolkata_air_quality_cams:{args.pollutant}:{args.horizon}h",
            model_version=model_version,
            random_seed=args.seed,
            params={"pollutant": args.pollutant, "horizon_hours": args.horizon},
        )
        report = runner.run(cfg)
        print(report.model_dump_json(indent=2))
        return 0 if report.status == StageStatus.SUCCEEDED else 1

    if args.command == "run-nyc-verify":
        run_id = args.run_id or _new_run_id(f"nyc_verify_h{args.horizon}")
        stages = build_nyc_mta_verify_8stage_stages(
            horizon_hours=args.horizon,
            registry_dir=args.registry_dir,
        )
        runner = MLPipelineRunner(stages, repo_root=ROOT, pipelines_root=pipelines_root)
        cfg = PipelineConfig(
            pipeline_name=f"nyc_mta_{args.horizon}h_verify",
            run_id=run_id,
            module="M7",
            domain="transit",
            task_key=f"nyc_mta:{args.horizon}h",
            model_version="m7_4_v1",
            random_seed=42,
            params={"horizon_hours": args.horizon, "verify_only": True},
        )
        report = runner.run(cfg)
        print(report.model_dump_json(indent=2))
        return 0 if report.status == StageStatus.SUCCEEDED else 1

    if args.command == "list":
        manifests = sorted(pipelines_root.glob("*/*/pipeline_manifest.json")) if pipelines_root.exists() else []
        rows = []
        for mp in manifests:
            data = json.loads(mp.read_text(encoding="utf-8"))
            rows.append(
                {
                    "pipeline_name": data.get("pipeline_name"),
                    "run_id": data.get("run_id"),
                    "status": data.get("status"),
                    "duration_seconds": data.get("duration_seconds"),
                    "failed_stage": data.get("failed_stage"),
                    "production_artifacts_untouched": data.get("production_artifacts_untouched"),
                }
            )
        print(json.dumps({"count": len(rows), "runs": rows}, indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
