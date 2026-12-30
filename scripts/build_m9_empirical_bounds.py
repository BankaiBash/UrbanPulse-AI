"""Build strictly train-only empirical quantile bounds for Module 9.2 scenario validation.

Each supported domain is evaluated independently so fresh or partial clones still
generate a valid artifact without fabricating bounds for missing training datasets.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from urbanpulse.common.config import get_paths  # noqa: E402
from urbanpulse.geospatial.storage import sha256_file, write_json  # noqa: E402

NYC_TRANSIT_COLS: tuple[str, ...] = (
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "rain",
    "wind_speed_10m",
    "cloud_cover",
    "weather_code",
    "ridership",
    "transfers",
    "is_us_federal_holiday",
)

KOLKATA_AQ_COLS: tuple[str, ...] = (
    "temperature_2m",
    "relative_humidity_2m",
    "surface_pressure",
    "cloud_cover",
    "precipitation",
    "wind_speed_10m",
    "pm25",
    "pm10",
    "no2",
    "so2",
    "co",
    "o3",
)


def _compute_feature_stats(
    series: pd.Series,
    *,
    source_parquet: str,
    source_sha256: str,
) -> dict[str, Any]:
    s = pd.to_numeric(series, errors="coerce")
    total_rows = int(len(s))
    na_pct = round(float(100.0 * s.isna().mean()), 4) if total_rows > 0 else 0.0
    valid = s.dropna().to_numpy(dtype=np.float64)
    if len(valid) == 0:
        raise ValueError(f"Feature has zero non-null values in training split ({source_parquet}).")
    zero_pct = round(float(100.0 * np.mean(valid == 0.0)), 4)
    q = np.percentile(valid, [0.0, 1.0, 5.0, 50.0, 95.0, 99.0, 100.0])
    return {
        "source_parquet": source_parquet,
        "source_sha256": source_sha256,
        "train_rows": int(len(valid)),
        "na_pct": na_pct,
        "zero_pct": zero_pct,
        "min": round(float(q[0]), 4),
        "p1": round(float(q[1]), 4),
        "p5": round(float(q[2]), 4),
        "p50": round(float(q[3]), 4),
        "p95": round(float(q[4]), 4),
        "p99": round(float(q[5]), 4),
        "max": round(float(q[6]), 4),
    }


def _unavailable_domain(missing_files: list[str]) -> dict[str, Any]:
    return {
        "status": "UNAVAILABLE",
        "split_row_count": 0,
        "missing_files": missing_files,
        "features": {},
    }


def _build_nyc_domain(repo: Path, data_curated: Path) -> dict[str, Any]:
    nyc_pq = data_curated / "transit" / "nyc_mta_features_train.parquet"
    nyc_rel = str(nyc_pq.relative_to(repo)).replace("\\", "/")
    if not nyc_pq.exists():
        return _unavailable_domain([nyc_rel])
    nyc_sha = sha256_file(nyc_pq)
    nyc_df = pd.read_parquet(nyc_pq, columns=list(NYC_TRANSIT_COLS))
    nyc_stats = {
        col: _compute_feature_stats(nyc_df[col], source_parquet=nyc_rel, source_sha256=nyc_sha)
        for col in NYC_TRANSIT_COLS
    }
    return {
        "status": "AVAILABLE",
        "split_row_count": int(len(nyc_df)),
        "source_parquet": nyc_rel,
        "source_sha256": nyc_sha,
        "features": nyc_stats,
    }


def _build_kolkata_aq_domain(repo: Path, data_curated: Path) -> dict[str, Any]:
    aq_pq = data_curated / "air_quality" / "kolkata_aq_weather_aligned.parquet"
    aq_manifest_path = data_curated / "air_quality" / "feature_manifest_pm25.json"
    aq_rel = str(aq_pq.relative_to(repo)).replace("\\", "/")
    manifest_rel = str(aq_manifest_path.relative_to(repo)).replace("\\", "/")
    missing = [
        rel
        for path, rel in ((aq_pq, aq_rel), (aq_manifest_path, manifest_rel))
        if not path.exists()
    ]
    if missing:
        return _unavailable_domain(missing)

    aq_manifest = json.loads(aq_manifest_path.read_text(encoding="utf-8"))
    train_end_utc = pd.Timestamp(aq_manifest["split_cutoffs_utc"]["train_end_utc"])
    if train_end_utc.tzinfo is None:
        train_end_utc = train_end_utc.tz_localize("UTC")
    else:
        train_end_utc = train_end_utc.tz_convert("UTC")

    aq_sha = sha256_file(aq_pq)
    aq_df = pd.read_parquet(aq_pq, columns=["timestamp_utc", *KOLKATA_AQ_COLS])
    aq_ts = pd.to_datetime(aq_df["timestamp_utc"], utc=True)
    aq_train = aq_df.loc[aq_ts <= train_end_utc]
    aq_stats = {
        col: _compute_feature_stats(aq_train[col], source_parquet=aq_rel, source_sha256=aq_sha)
        for col in KOLKATA_AQ_COLS
    }
    return {
        "status": "AVAILABLE",
        "split_row_count": int(len(aq_train)),
        "train_end_utc": train_end_utc.isoformat(),
        "source_parquet": aq_rel,
        "source_sha256": aq_sha,
        "features": aq_stats,
    }


def _build_la_traffic_domain(repo: Path, data_curated: Path) -> dict[str, Any]:
    la_pq = data_curated / "traffic" / "metr_la" / "features_train.parquet"
    la_rel = str(la_pq.relative_to(repo)).replace("\\", "/")
    if not la_pq.exists():
        return _unavailable_domain([la_rel])
    la_sha = sha256_file(la_pq)
    la_df = pd.read_parquet(la_pq, columns=["speed_at_t_mph"])
    la_speed_all = _compute_feature_stats(
        la_df["speed_at_t_mph"], source_parquet=la_rel, source_sha256=la_sha
    )
    la_nonzero = la_df.loc[la_df["speed_at_t_mph"] > 0.0, "speed_at_t_mph"]
    la_speed_nonzero = _compute_feature_stats(
        la_nonzero, source_parquet=la_rel, source_sha256=la_sha
    )
    return {
        "status": "AVAILABLE",
        "split_row_count": int(len(la_df)),
        "source_parquet": la_rel,
        "source_sha256": la_sha,
        "features": {
            "speed_at_t_mph": la_speed_all,
            "speed_at_t_mph_nonzero": la_speed_nonzero,
        },
    }


def build_empirical_bounds(*, root: Path | None = None) -> dict[str, Any]:
    """Compute train-only empirical distribution bounds for M7, M4, and M3 domains."""
    paths = get_paths(root)
    repo = paths.root
    data_curated = paths.data_curated

    payload: dict[str, Any] = {
        "stage": "M9_2_Empirical_Training_Bounds",
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "leakage_policy": "Computed strictly from training splits only (val and test excluded).",
        "domains": {
            "nyc_transit": _build_nyc_domain(repo, data_curated),
            "kolkata_air_quality": _build_kolkata_aq_domain(repo, data_curated),
            "la_traffic": _build_la_traffic_domain(repo, data_curated),
        },
    }

    out_path = repo / "artifacts" / "reports" / "simulation" / "empirical_bounds.json"
    write_json(out_path, payload)
    return payload


def main() -> None:
    payload = build_empirical_bounds()
    print(f"Wrote empirical bounds artifact ({payload['generated_at_utc']}).")
    for domain, entry in payload["domains"].items():
        status = entry["status"]
        if status == "AVAILABLE":
            print(
                f"  {domain}: AVAILABLE ({entry['split_row_count']} train rows, "
                f"{len(entry['features'])} features)"
            )
        else:
            missing = ", ".join(entry.get("missing_files", []))
            print(f"  {domain}: UNAVAILABLE (missing: {missing})")


if __name__ == "__main__":
    main()
