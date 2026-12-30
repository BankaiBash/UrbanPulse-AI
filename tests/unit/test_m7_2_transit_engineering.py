"""Unit tests for Module 7.2 Transit Data Engineering."""

from __future__ import annotations

from pathlib import Path

import httpx
import pandas as pd

from urbanpulse.transit.ingestion import fetch_nyc_mta_ridership_month, ingest_nyc_mta_ridership
from urbanpulse.transit.validation import (
    align_nyc_ridership_and_weather,
    validate_and_normalize_nyc_ridership,
    validate_and_normalize_nyc_weather,
)


def test_nyc_mta_pagination_mocked() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        offset = int(request.url.params.get("$offset", "0"))
        calls.append(offset)
        if offset == 0:
            return httpx.Response(
                200,
                json=[
                    {"transit_timestamp": "2026-01-01T00:00:00.000", "station_complex_id": "1", "station_complex": "S1", "borough": "Queens", "latitude": "40.77", "longitude": "-73.91", "ridership": "10", "transfers": "1"},
                    {"transit_timestamp": "2026-01-01T01:00:00.000", "station_complex_id": "1", "station_complex": "S1", "borough": "Queens", "latitude": "40.77", "longitude": "-73.91", "ridership": "20", "transfers": "2"},
                ],
            )
        return httpx.Response(
            200,
            json=[
                {"transit_timestamp": "2026-01-01T02:00:00.000", "station_complex_id": "1", "station_complex": "S1", "borough": "Queens", "latitude": "40.77", "longitude": "-73.91", "ridership": "30", "transfers": "0"}
            ],
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    df = fetch_nyc_mta_ridership_month("2026-01-01", "2026-01-31", page_limit=2, throttle_seconds=0.0, client=client)
    assert calls == [0, 2]
    assert len(df) == 3


def test_checkpoint_resume_reuses_existing_month(tmp_path: Path) -> None:
    ckpt_dir = tmp_path / "data" / "raw" / "transit" / "nyc_mta" / "checkpoints"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [{"transit_timestamp": "2026-01-01T00:00:00.000", "station_complex_id": "1", "station_complex": "S1", "borough": "Queens", "latitude": "40.77", "longitude": "-73.91", "ridership": "10", "transfers": "0"}]
    ).to_parquet(ckpt_dir / "mta_2026_01.parquet", index=False)

    def fail_if_called(request: httpx.Request) -> httpx.Response:
        raise AssertionError("Should not call API when checkpoint exists")

    client = httpx.Client(transport=httpx.MockTransport(fail_if_called))
    df, meta = ingest_nyc_mta_ridership(start_date="2026-01-01", end_date="2026-01-31", resume=True, root=tmp_path, client=client)
    assert len(df) == 1
    assert meta["reused_checkpoint_months"] == ["2026_01"]
    assert meta["fetched_months"] == []


def test_validation_timezone_dedup_missing_and_negative_rejection() -> None:
    raw = pd.DataFrame(
        [
            {"transit_timestamp": "2026-01-15T08:00:00.000", "station_complex_id": "10", "station_complex": "Times Sq", "borough": "Manhattan", "latitude": "40.75", "longitude": "-73.98", "ridership": "500", "transfers": "20"},
            {"transit_timestamp": "2026-01-15T08:00:00.000", "station_complex_id": "10", "station_complex": "Times Sq", "borough": "Manhattan", "latitude": "40.75", "longitude": "-73.98", "ridership": "500", "transfers": "20"},
            {"transit_timestamp": "2026-01-15T09:00:00.000", "station_complex_id": "10", "station_complex": "Times Sq", "borough": "Manhattan", "latitude": "40.75", "longitude": "-73.98", "ridership": None, "transfers": "0"},
            {"transit_timestamp": "2026-01-15T10:00:00.000", "station_complex_id": "10", "station_complex": "Times Sq", "borough": "Manhattan", "latitude": "40.75", "longitude": "-73.98", "ridership": "-5", "transfers": "0"},
            {"transit_timestamp": "2026-01-15T11:00:00.000", "station_complex_id": "10", "station_complex": "Times Sq", "borough": "Manhattan", "latitude": "22.57", "longitude": "88.36", "ridership": "10", "transfers": "0"},
        ]
    )
    clean, q = validate_and_normalize_nyc_ridership(raw)
    assert q["raw_rows"] == 5
    assert q["duplicates_removed"] == 1
    assert q["rejected_negative_ridership"] == 1
    assert q["rejected_invalid_coords"] == 1
    assert q["missing_ridership_rows"] == 1
    assert q["accepted_rows"] == 2
    assert pd.isna(clean.loc[1, "ridership"])  # Missing ridership never converted to 0.0
    assert (clean["city"] == "new_york_city").all()
    assert (clean["source_type"] == "REAL_OBSERVED").all()
    assert str(clean["timestamp_utc"].dt.tz) == "UTC"


def test_weather_normalization_and_alignment() -> None:
    wx_payload = {
        "latitude": 40.71,
        "longitude": -74.01,
        "hourly": {
            "time": ["2026-01-15T08:00", "2026-01-15T09:00"],
            "temperature_2m": [2.5, 3.1],
            "relative_humidity_2m": [60, 58],
            "precipitation": [0.0, 1.2],
            "rain": [0.0, 1.2],
            "wind_speed_10m": [14.0, 15.0],
            "cloud_cover": [40, 80],
            "weather_code": [1, 61],
        },
    }
    wx_df, wx_q = validate_and_normalize_nyc_weather(wx_payload)
    assert wx_q["row_count"] == 2

    rid_raw = pd.DataFrame(
        [{"transit_timestamp": "2026-01-15T08:00:00", "station_complex_id": "10", "station_complex": "Times Sq", "borough": "Manhattan", "latitude": 40.75, "longitude": -73.98, "ridership": 100.0, "transfers": 5.0}]
    )
    rid_df, _ = validate_and_normalize_nyc_ridership(rid_raw)
    aligned, align_q = align_nyc_ridership_and_weather(rid_df, wx_df)
    assert align_q["matched_weather_rows"] == 1
    assert align_q["coverage_pct"] == 100.0
    assert float(aligned.loc[0, "temperature_2m"]) == 2.5
