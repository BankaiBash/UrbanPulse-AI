"""Run Module 8.2 — Offline Global Permutation Importance for NYC MTA Transit Models."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT / "src", ROOT / "backend"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from urbanpulse.transit.explainability import compute_global_permutation_importance  # noqa: E402


def main() -> None:
    report = compute_global_permutation_importance(root=ROOT)
    summary = {
        h: {
            "model": v["model"],
            "n_eval_samples": v["n_eval_samples"],
            "top_3": [f["feature"] for f in v["features"][:3]],
        }
        for h, v in report["horizons"].items()
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
