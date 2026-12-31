"""Reproducible CLI runner for M10.3 Assistant Data & Knowledge Preparation."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from urbanpulse.assistant.knowledge_prep import (  # noqa: E402
    DEFAULT_KNOWLEDGE_OUTPUT_DIR,
    DEFAULT_KNOWLEDGE_REPORT_PATH,
    run_knowledge_preparation,
)
from urbanpulse.assistant.knowledge_schemas import KnowledgePrepConfig  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build or incrementally update the M10.3 UrbanPulse knowledge store."
    )
    parser.add_argument(
        "--fresh-clone-only",
        action="store_true",
        help="Index only tracked/built-in sources reproducible from a fresh Git clone.",
    )
    parser.add_argument(
        "--full-rebuild",
        action="store_true",
        help="Disable incremental chunk reuse and rebuild all documents from scratch.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / DEFAULT_KNOWLEDGE_OUTPUT_DIR,
        help="Target directory for knowledge Parquet tables and manifest JSON.",
    )
    parser.add_argument(
        "--report-path",
        type=Path,
        default=REPO_ROOT / DEFAULT_KNOWLEDGE_REPORT_PATH,
        help="Path for writing the compact JSON preparation report.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = KnowledgePrepConfig(
        include_local_artifacts=not args.fresh_clone_only,
        incremental=not args.full_rebuild,
    )
    report = run_knowledge_preparation(
        repo_root=REPO_ROOT,
        output_dir=args.output_dir,
        report_path=args.report_path,
        config=config,
    )
    print(json.dumps(report.model_dump(mode="json"), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
