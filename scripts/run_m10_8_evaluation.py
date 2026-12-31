"""Reproducible CLI runner for M10.8 Assistant Evaluation & Hallucination Testing."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
BACKEND_DIR = REPO_ROOT / "backend"
for p in (SRC_DIR, BACKEND_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from urbanpulse.assistant.evaluation import run_full_m10_8_evaluation  # noqa: E402

DEFAULT_REPORT_PATH = REPO_ROOT / "artifacts" / "reports" / "assistant" / "m10_8_evaluation_results.json"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the M10.8 UrbanPulse AI Assistant evaluation and hallucination suite."
    )
    parser.add_argument(
        "--report-path",
        type=Path,
        default=DEFAULT_REPORT_PATH,
        help="Output path for the full JSON evaluation report.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = run_full_m10_8_evaluation(repo_root=REPO_ROOT)
    args.report_path.parent.mkdir(parents=True, exist_ok=True)
    args.report_path.write_text(
        json.dumps(report.model_dump(mode="json"), indent=2),
        encoding="utf-8",
    )
    summary = {
        "overall_verdict": report.overall_verdict,
        "benchmark_cases": report.benchmark_cases,
        "metrics": report.metrics,
        "per_category_summary": report.per_category_summary,
        "thresholds": [t.model_dump() for t in report.thresholds],
        "pre_integration_failures": report.pre_integration_failures,
        "external_llm_eval": report.external_llm_eval.model_dump(),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
