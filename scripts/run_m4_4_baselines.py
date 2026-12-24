"""CLI entry point for Module 4.4: Baseline Air Quality Forecasting."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urbanpulse.air_quality.baselines import run_m4_baselines  # noqa: E402


def main() -> int:
    report = run_m4_baselines(root=ROOT)
    print(
        f"[OK] M4.4 Baselines complete ({report['dataset_id']} · {report['data_type']} · {report['test_partition_status']})"
    )
    print(f"     Evaluated rows : {len(report['results'])} pollutant × horizon × baseline combinations")
    for row in report["results"]:
        if row["pollutant"] == "pm25":
            print(
                f"     pm25 {row['horizon_hours']:>2}h | {row['model']:26s} | "
                f"MAE={row['mae']} | RMSE={row['rmse']} | R2={row['r2']} | sMAPE={row['smape_pct']}%"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
