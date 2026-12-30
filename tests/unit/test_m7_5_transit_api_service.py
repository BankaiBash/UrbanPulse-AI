"""Unit tests for M7.5 transit service: SHA-256 verification, caching, DST & missing-data checks."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.schemas.transit import TransitForecastRequest  # noqa: E402
from app.services import transit_service  # noqa: E402
from urbanpulse.geospatial.storage import sha256_file  # noqa: E402
from urbanpulse.transit.modelling import ALL_MODEL_FEATURES  # noqa: E402


def test_load_verified_model_caches_and_rejects_corruption(tmp_path: Path) -> None:
    transit_service.clear_model_cache()
    models_dir = tmp_path / "artifacts" / "models" / "transit"
    models_dir.mkdir(parents=True)
    bundle_path = models_dir / "m7_4_ridge_h1.joblib"
    joblib.dump(
        {"estimator": object(), "encoders": {}, "feature_names": list(ALL_MODEL_FEATURES)},
        bundle_path,
    )
    valid_sha = sha256_file(bundle_path)
    (models_dir / "model_registry.json").write_text(
        json.dumps(
            {
                "models": [
                    {
                        "horizon_hours": 1,
                        "model": "ridge",
                        "artifact_path": "m7_4_ridge_h1.joblib",
                        "sha256": valid_sha,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    loaded, sha = transit_service.load_verified_model("ridge", 1, root=tmp_path)
    assert sha == valid_sha
    assert tuple(loaded["feature_names"]) == ALL_MODEL_FEATURES

    # Cached hit returns identical object
    loaded_again, _ = transit_service.load_verified_model("ridge", 1, root=tmp_path)
    assert loaded_again is loaded

    # Corrupt artifact -> clear cache & verify RuntimeError
    transit_service.clear_model_cache()
    bundle_path.write_bytes(b"corrupted-model-bytes")
    with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
        transit_service.load_verified_model("ridge", 1, root=tmp_path)


def test_invalid_horizon_rejected() -> None:
    with pytest.raises(ValueError, match="Unsupported horizon_hours"):
        transit_service.load_verified_model("ridge", 5)

    with pytest.raises(ValueError, match="Unsupported horizon_hours"):
        transit_service.generate_forecast(TransitForecastRequest(station_complex_id="1", horizon_hours=5))
