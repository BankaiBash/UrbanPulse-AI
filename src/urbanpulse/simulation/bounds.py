"""Load precomputed train-only empirical distribution bounds for M9.2 scenario checks."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from urbanpulse.common.config import get_paths
from urbanpulse.simulation.models import EmpiricalRange, ScenarioArtifactUnavailableError


@lru_cache(maxsize=8)
def _read_bounds_json(path_str: str, mtime_ns: int) -> dict[str, Any]:
    _ = mtime_ns
    return dict(json.loads(Path(path_str).read_text(encoding="utf-8")))


def clear_bounds_cache() -> None:
    """Clear the cached empirical bounds JSON (used in tests)."""
    _read_bounds_json.cache_clear()


def bounds_artifact_path(*, root: Path | None = None) -> Path:
    return get_paths(root).root / "artifacts" / "reports" / "simulation" / "empirical_bounds.json"


def load_empirical_bounds(*, root: Path | None = None) -> dict[str, Any]:
    """Load `artifacts/reports/simulation/empirical_bounds.json` with mtime-keyed caching."""
    path = bounds_artifact_path(root=root)
    if not path.exists():
        raise ScenarioArtifactUnavailableError(
            "Precomputed empirical training bounds artifact is missing. "
            "Run scripts/build_m9_empirical_bounds.py to generate it.",
            details={"expected_file": "artifacts/reports/simulation/empirical_bounds.json"},
        )
    st = path.stat()
    return _read_bounds_json(str(path.resolve()), int(st.st_mtime_ns))


def load_empirical_bounds_optional(*, root: Path | None = None) -> dict[str, Any] | None:
    """Return precomputed empirical bounds dict if present, else None (no fabrication)."""
    path = bounds_artifact_path(root=root)
    if not path.exists():
        return None
    st = path.stat()
    return _read_bounds_json(str(path.resolve()), int(st.st_mtime_ns))


def get_feature_empirical_range(
    bounds: dict[str, Any],
    domain: str,
    feature: str,
) -> EmpiricalRange | None:
    """Return typed EmpiricalRange for `(domain, feature)` if present in the artifact."""
    domain_entry = bounds.get("domains", {}).get(domain)
    if not isinstance(domain_entry, dict):
        return None
    raw = domain_entry.get("features", {}).get(feature)
    if not isinstance(raw, dict):
        return None
    return EmpiricalRange(**raw)
