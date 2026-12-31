"""CLI for M11.3 Immutable Model Versioning and Registry.

Examples (Windows PowerShell):
    .\\.venv\\Scripts\\python.exe scripts\\mlops_registry.py ensure-sidecars
    .\\.venv\\Scripts\\python.exe scripts\\mlops_registry.py sync
    .\\.venv\\Scripts\\python.exe scripts\\mlops_registry.py verify --all
    .\\.venv\\Scripts\\python.exe scripts\\mlops_registry.py list --module M7 --status experimental
    .\\.venv\\Scripts\\python.exe scripts\\mlops_registry.py compare --task-key nyc_mta:1h --split test
    .\\.venv\\Scripts\\python.exe scripts\\mlops_registry.py validate nyc_mta:1h:hist_gradient_boosting m7_4_v1 --actor reviewer --reason "Verified held-out RMSE"
    .\\.venv\\Scripts\\python.exe scripts\\mlops_registry.py promote nyc_mta:1h:hist_gradient_boosting m7_4_v1 --actor reviewer --reason "Approved after validation" --approved
    .\\.venv\\Scripts\\python.exe scripts\\mlops_registry.py rollback nyc_mta:1h --actor reviewer --reason "Revert regression"
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.mlops.registry import ModelRegistry  # noqa: E402
from urbanpulse.mlops.registry_sync import (  # noqa: E402
    ensure_m3_baseline_sidecars,
    sync_existing_models_to_registry,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="UrbanPulse AI M11.3 Model Registry CLI")
    parser.add_argument("--registry-dir", type=Path, default=None)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("ensure-sidecars", help="Write missing .sha256 sidecars for M3 linear baseline binaries.")
    sub.add_parser("sync", help="Idempotently register all 108 persisted M3/M4/M7 models as experimental.")

    p_list = sub.add_parser("list", help="List registered model versions.")
    p_list.add_argument("--module", default=None)
    p_list.add_argument("--domain", default=None)
    p_list.add_argument("--task-key", default=None)
    p_list.add_argument("--status", default=None)
    p_list.add_argument("--limit", type=int, default=200)

    p_show = sub.add_parser("show", help="Show full immutable entry JSON.")
    p_show.add_argument("model_key")
    p_show.add_argument("version")

    p_ver = sub.add_parser("verify", help="Verify SHA-256 artifact integrity.")
    p_ver.add_argument("--all", action="store_true")
    p_ver.add_argument("model_key", nargs="?")
    p_ver.add_argument("version", nargs="?")

    p_cmp = sub.add_parser("compare", help="Compare registered models for a task.")
    p_cmp.add_argument("--task-key", required=True)
    p_cmp.add_argument("--split", choices=["val", "test"], default="test")
    p_cmp.add_argument("--metric", default="rmse")
    p_cmp.add_argument("--higher-is-better", action="store_true")

    p_val = sub.add_parser("validate", help="Promote experimental -> validated after checks.")
    p_val.add_argument("model_key")
    p_val.add_argument("version")
    p_val.add_argument("--actor", required=True)
    p_val.add_argument("--reason", required=True)

    p_prom = sub.add_parser("promote", help="Promote validated -> production (requires --approved).")
    p_prom.add_argument("model_key")
    p_prom.add_argument("version")
    p_prom.add_argument("--actor", required=True)
    p_prom.add_argument("--reason", required=True)
    p_prom.add_argument("--approved", action="store_true")
    p_prom.add_argument("--override-baseline-gate", action="store_true")
    p_prom.add_argument("--override-reason", default=None)

    p_rb = sub.add_parser("rollback", help="Roll back production pointer to previous verified version.")
    p_rb.add_argument("task_key")
    p_rb.add_argument("--actor", required=True)
    p_rb.add_argument("--reason", required=True)
    p_rb.add_argument("--target-model-key", default=None)
    p_rb.add_argument("--target-version", default=None)

    sub.add_parser("export-manifest", help="Export deterministic manifest.json with manifest_sha256.")

    p_log = sub.add_parser("audit-log", help="List append-only promotion/rollback events.")
    p_log.add_argument("--task-key", default=None)
    p_log.add_argument("--limit", type=int, default=100)

    args = parser.parse_args()
    registry = ModelRegistry(args.registry_dir, repo_root=ROOT)

    if args.command == "ensure-sidecars":
        written = ensure_m3_baseline_sidecars(root=ROOT)
        print(json.dumps({"sidecars_written": len(written), "paths": written}, indent=2))
        return 0

    if args.command == "sync":
        counts = sync_existing_models_to_registry(registry, root=ROOT, export_manifest=True)
        print(json.dumps(counts, indent=2))
        return 0

    if args.command == "list":
        models = registry.list_models(
            module=args.module,
            domain=args.domain,
            task_key=args.task_key,
            status=args.status,
            limit=args.limit,
        )
        rows = [
            {
                "model_key": m.model_key,
                "version": m.version,
                "module": m.module,
                "task_key": m.task_key,
                "status": m.status.value,
                "val_rmse": m.val_metrics.get("rmse"),
                "test_rmse": m.test_metrics.get("rmse"),
            }
            for m in models
        ]
        print(json.dumps({"count": len(rows), "models": rows}, indent=2))
        return 0

    if args.command == "show":
        entry = registry.get(args.model_key, args.version)
        if entry is None:
            print(json.dumps({"error": "Model version not found"}), file=sys.stderr)
            return 1
        print(entry.model_dump_json(indent=2))
        return 0

    if args.command == "verify":
        if args.all:
            audit = registry.audit_all_artifacts()
            print(json.dumps(audit, indent=2))
            return 0 if audit["all_ok"] else 1
        if not args.model_key or not args.version:
            parser.error("Provide --all or <model_key> <version>.")
        res = registry.verify_artifact(args.model_key, args.version)
        print(res.model_dump_json(indent=2))
        return 0 if res.integrity_ok else 1

    if args.command == "compare":
        rep = registry.compare_models(
            task_key=args.task_key,
            eval_split=args.split,
            primary_metric=args.metric,
            lower_is_better=not args.higher_is_better,
        )
        print(rep.model_dump_json(indent=2))
        return 0

    if args.command == "validate":
        out = registry.validate_version(args.model_key, args.version, actor=args.actor, reason=args.reason)
        registry.export_manifest()
        print(json.dumps({"model_key": out.model_key, "version": out.version, "status": out.status.value}, indent=2))
        return 0

    if args.command == "promote":
        out = registry.promote_to_production(
            args.model_key,
            args.version,
            actor=args.actor,
            reason=args.reason,
            approved=args.approved,
            override_baseline_gate=args.override_baseline_gate,
            override_reason=args.override_reason,
        )
        registry.export_manifest()
        print(
            json.dumps(
                {
                    "model_key": out.model_key,
                    "version": out.version,
                    "status": out.status.value,
                    "approved_by": out.approved_by,
                },
                indent=2,
            )
        )
        return 0

    if args.command == "rollback":
        out = registry.rollback(
            args.task_key,
            actor=args.actor,
            reason=args.reason,
            target_model_key=args.target_model_key,
            target_version=args.target_version,
        )
        registry.export_manifest()
        print(json.dumps({"model_key": out.model_key, "version": out.version, "status": out.status.value}, indent=2))
        return 0

    if args.command == "export-manifest":
        m = registry.export_manifest()
        print(json.dumps({"total_models": m["total_models"], "manifest_sha256": m["manifest_sha256"]}, indent=2))
        return 0

    if args.command == "audit-log":
        events = [e.model_dump(mode="json") for e in registry.list_events(task_key=args.task_key, limit=args.limit)]
        print(json.dumps({"count": len(events), "events": events}, indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
