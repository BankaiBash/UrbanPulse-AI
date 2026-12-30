"""CLI entry point for Module 7.3: Transit EDA & Leakage-Safe Feature Engineering."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.transit.exploratory import run_m7_eda  # noqa: E402
from urbanpulse.transit.features import run_m7_feature_engineering  # noqa: E402


def main() -> int:
    eda = run_m7_eda(root=ROOT)
    print(
        f"[OK] M7.3 EDA complete: {eda['total_rows']} rows | "
        f"primary_cohort={eda['station_cohorts']['primary_cohort_ge95pct']}/428 stations"
    )
    feat = run_m7_feature_engineering(root=ROOT)
    print(
        f"[OK] M7.3 Features complete: train={feat['splits']['train_rows']}, "
        f"val={feat['splits']['val_rows']}, test={feat['splits']['test_rows']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
