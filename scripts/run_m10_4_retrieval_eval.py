"""Reproducible CLI runner for M10.4 Retrieval Strategy Evaluation."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from urbanpulse.assistant.knowledge_prep import DEFAULT_KNOWLEDGE_OUTPUT_DIR  # noqa: E402
from urbanpulse.assistant.retrieval import KnowledgeRetriever  # noqa: E402
from urbanpulse.assistant.retrieval_eval import (  # noqa: E402
    load_eval_dataset,
    run_retrieval_benchmark,
)
from urbanpulse.assistant.retrieval_schemas import RetrievalFilter  # noqa: E402

DEFAULT_DATASET_PATH = REPO_ROOT / "tests" / "fixtures" / "m10_4_retrieval_eval_dataset.json"
DEFAULT_REPORT_PATH = REPO_ROOT / "artifacts" / "reports" / "assistant" / "m10_4_retrieval_eval.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Benchmark M10.4 retrieval strategies on the M10.3 knowledge store."
    )
    parser.add_argument(
        "--store-dir",
        type=Path,
        default=REPO_ROOT / DEFAULT_KNOWLEDGE_OUTPUT_DIR,
        help="Path to M10.3 knowledge store directory.",
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DEFAULT_DATASET_PATH,
        help="Path to labeled retrieval evaluation dataset JSON.",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
        help="Maximum hits per query during benchmark.",
    )
    parser.add_argument(
        "--fresh-clone-only",
        action="store_true",
        help="Restrict evaluation filters to fresh-clone reproducible documents only.",
    )
    parser.add_argument(
        "--report-path",
        type=Path,
        default=DEFAULT_REPORT_PATH,
        help="Path to write JSON evaluation report.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    retriever = KnowledgeRetriever.from_store(args.store_dir)
    dataset = load_eval_dataset(args.dataset)
    if args.fresh_clone_only:
        updated = []
        for item in dataset:
            flt = (item.filters or RetrievalFilter()).model_copy(
                update={"fresh_clone_only": True}
            )
            updated.append(item.model_copy(update={"filters": flt}))
        dataset = updated

    report = run_retrieval_benchmark(
        retriever,
        dataset,
        dataset_name=args.dataset.stem + ("_fresh_clone" if args.fresh_clone_only else ""),
        top_k=args.top_k,
    )
    args.report_path.parent.mkdir(parents=True, exist_ok=True)
    args.report_path.write_text(
        json.dumps(report.model_dump(mode="json"), indent=2),
        encoding="utf-8",
    )
    print(json.dumps(report.model_dump(mode="json"), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
