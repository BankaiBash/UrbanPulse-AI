"""Integration tests for M8.2 transit XAI service on persisted M7.4 models & artifacts."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.schemas.transit import TransitForecastRequest  # noqa: E402
from app.services import transit_service  # noqa: E402


def test_explain_forecast_all_horizons_and_caching() -> None:
    transit_service.clear_model_cache()
    stations = transit_service.get_stations(limit=1).stations
    sid = stations[0].station_complex_id

    for h in (1, 3, 6, 12, 24):
        exp = transit_service.explain_forecast(
            TransitForecastRequest(station_complex_id=sid, horizon_hours=h)
        )
        fc = transit_service.generate_forecast(
            TransitForecastRequest(
                station_complex_id=sid,
                horizon_hours=h,
                origin_timestamp_utc=exp.origin_timestamp_utc,
            )
        )
        assert exp.feature_count == 38
        assert exp.feature_order_verified is True
        assert exp.reconstruction_error < 1e-4
        assert exp.clipped_prediction == fc.predicted_ridership
        assert exp.artifact_sha256 == fc.artifact_sha256
        assert len(exp.contributions) == 38

    # Cache hit returns identical object
    exp1 = transit_service.explain_forecast(TransitForecastRequest(station_complex_id=sid, horizon_hours=1))
    exp2 = transit_service.explain_forecast(TransitForecastRequest(station_complex_id=sid, horizon_hours=1))
    assert exp1 is exp2


def test_global_importance_and_error_handling() -> None:
    gi = transit_service.get_global_importance()
    assert len(gi.horizons) == 5
    for h in ("1h", "3h", "6h", "12h", "24h"):
        assert len(gi.horizons[h].features) == 38
        assert gi.horizons[h].n_eval_samples == 5000

    with pytest.raises(KeyError, match="Unknown"):
        transit_service.explain_forecast(TransitForecastRequest(station_complex_id="INVALID_999", horizon_hours=1))

    with pytest.raises(ValueError, match="Unsupported horizon_hours"):
        transit_service.explain_forecast(TransitForecastRequest(station_complex_id="1", horizon_hours=5))

    with pytest.raises(ValueError, match="DST"):
        transit_service.explain_forecast(
            TransitForecastRequest(
                station_complex_id="603",
                horizon_hours=1,
                origin_timestamp_utc="2026-11-01T05:00:00Z",
            )
        )
