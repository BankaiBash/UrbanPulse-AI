"""Deterministic mocked unit tests for M1.2 Weather & Air Quality ingestion."""

from __future__ import annotations

from pathlib import Path

import duckdb
import httpx
import pandas as pd
import pytest

from urbanpulse.common.config import load_city_config
from urbanpulse.ingestion.http_client import HttpRequestError, fetch_json_with_retry
from urbanpulse.ingestion.open_meteo import ingest_weather, parse_open_meteo_payload
from urbanpulse.ingestion.openaq import (
    discover_stations_and_sensors,
    ingest_air_quality,
    parse_openaq_measurements,
    parse_openaq_stations,
)
from urbanpulse.ingestion.quality import (
    validate_air_quality_dataframe,
    validate_weather_dataframe,
)
from urbanpulse.ingestion.runner import run_all_ingestion


def _seed_kolkata(root: Path) -> None:
    cfg = root / "configs" / "cities"
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "kolkata.yaml").write_text(
        """city_id: kolkata
display_name: Kolkata, West Bengal, India
region: West Bengal
country: India
city_role: primary
timezone: Asia/Kolkata
storage_crs: EPSG:4326
metric_crs: EPSG:32645
center:
  latitude: 22.5726
  longitude: 88.3639
bounds:
  min_lat: 22.40
  max_lat: 22.72
  min_lon: 88.20
  max_lon: 88.50
reference_points: []
""",
        encoding="utf-8",
    )


def _sample_open_meteo_payload() -> dict:
    return {
        "latitude": 22.57,
        "longitude": 88.36,
        "timezone": "Asia/Kolkata",
        "hourly_units": {
            "temperature_2m": "°C",
            "relative_humidity_2m": "%",
            "precipitation": "mm",
            "rain": "mm",
            "wind_speed_10m": "km/h",
            "wind_direction_10m": "°",
            "surface_pressure": "hPa",
            "cloud_cover": "%",
        },
        "hourly": {
            "time": ["2025-01-01T00:00", "2025-01-01T01:00"],
            "temperature_2m": [16.5, 16.0],
            "relative_humidity_2m": [78, 80],
            "precipitation": [0.0, 0.2],
            "rain": [0.0, 0.2],
            "wind_speed_10m": [6.5, 5.8],
            "wind_direction_10m": [320, 315],
            "surface_pressure": [1014.2, 1014.0],
            "cloud_cover": [10, 15],
        },
    }


def test_parse_open_meteo_and_idempotent_ingestion(tmp_path: Path):
    _seed_kolkata(tmp_path)
    payload = _sample_open_meteo_payload()

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client:
        rec1 = ingest_weather(
            "kolkata", start_date="2025-01-01", end_date="2025-01-01", root=tmp_path, client=client
        )
        rec2 = ingest_weather(
            "kolkata", start_date="2025-01-01", end_date="2025-01-01", root=tmp_path, client=client
        )

    assert rec1.status == "succeeded"
    assert rec1.records_retrieved == 16  # 8 vars × 2 hours
    assert rec1.metadata["net_new_records"] == 16
    assert rec2.metadata["net_new_records"] == 0  # idempotent rerun!
    assert rec2.metadata["total_stored_records"] == 16

    parquet_path = tmp_path / "data" / "processed" / "weather" / "kolkata_weather_observations.parquet"
    assert parquet_path.exists()
    df = pd.read_parquet(parquet_path)
    assert len(df) == 16

    # DuckDB query verification
    db_path = tmp_path / "data" / "warehouses" / "urbanpulse.duckdb"
    con = duckdb.connect(str(db_path))
    try:
        cnt = con.execute("SELECT COUNT(*) FROM v_weather_observations").fetchone()[0]
    finally:
        con.close()
    assert cnt == 16


def test_weather_validation_flags_anomalies_without_deleting(tmp_path: Path):
    _seed_kolkata(tmp_path)
    city = load_city_config("kolkata", root=tmp_path)
    payload = _sample_open_meteo_payload()
    payload["hourly"]["precipitation"] = [-1.5, 0.0]  # negative precip -> INVALID
    payload["hourly_units"]["temperature_2m"] = "K"  # unexpected unit -> WARNING
    payload["hourly"]["time"] = ["bad-timestamp", "2025-01-01T03:00"]  # invalid ts + gap

    df = parse_open_meteo_payload(payload, city=city, run_id="test_run")
    validated, report = validate_weather_dataframe(
        df, bounds=city.bounds, run_id="test_run", city_id="kolkata", source="open_meteo_era5"
    )
    assert len(validated) == len(df)  # nothing deleted silently
    assert report["rules"]["negative_precipitation"] == 1
    assert report["rules"]["unexpected_units"] == 2
    assert report["rules"]["invalid_timestamps"] >= 1
    assert report["status_counts"]["INVALID"] >= 1
    assert report["status_counts"]["WARNING"] >= 1


def test_openaq_parse_pagination_and_validation(tmp_path: Path):
    _seed_kolkata(tmp_path)
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if "/locations" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 9001,
                            "name": "Test Station Kolkata",
                            "locality": "Kolkata",
                            "country": {"code": "IN"},
                            "provider": {"name": "CPCB"},
                            "coordinates": {"latitude": 22.55, "longitude": 88.36},
                            "sensors": [
                                {
                                    "id": 5001,
                                    "parameter": {"name": "pm25", "units": "µg/m³", "displayName": "PM2.5"},
                                }
                            ],
                        }
                    ]
                },
            )
        if "/measurements/hourly" in request.url.path:
            page = request.url.params.get("page", "1")
            if page == "1":
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "value": 85.4,
                                "parameter": {"name": "pm25", "units": "µg/m³"},
                                "period": {"datetimeFrom": {"utc": "2025-01-01T00:00:00Z"}},
                            },
                            {
                                "value": -4.0,  # negative pollutant -> INVALID
                                "parameter": {"name": "pm25", "units": "µg/m³"},
                                "period": {"datetimeFrom": {"utc": "2025-01-01T01:00:00Z"}},
                            },
                        ]
                    },
                )
            return httpx.Response(200, json={"results": []})
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        rec = ingest_air_quality(
            "kolkata",
            start_date="2025-01-01",
            end_date="2025-01-01",
            page_limit=2,
            throttle_seconds=0.0,
            root=tmp_path,
            client=client,
            api_key_override="test-key-not-real",
        )

    assert rec.records_retrieved == 2
    assert rec.records_accepted == 1
    assert rec.records_rejected == 1
    assert len(calls) >= 2


def test_openaq_missing_api_key_skips_gracefully_and_weather_independent(tmp_path: Path, monkeypatch):
    _seed_kolkata(tmp_path)
    monkeypatch.delenv("OPENAQ_API_KEY", raising=False)

    disc_rec, stations, sensors = discover_stations_and_sensors("kolkata", root=tmp_path)
    assert disc_rec.status == "skipped"
    assert stations == [] and sensors == []
    assert "OPENAQ_API_KEY" in disc_rec.warnings[0]

    # Mock weather succeeding even though OpenAQ key is absent
    def fake_ingest_weather(city_id, start_date=None, end_date=None, root=None):
        from urbanpulse.ingestion.models import IngestionRunRecord

        return IngestionRunRecord(
            run_id="w1",
            operation="ingest_weather",
            domain="weather",
            source="open_meteo_era5",
            city_id="kolkata",
            status="succeeded",
            started_at_utc="2025-01-01T00:00:00Z",
            finished_at_utc="2025-01-01T00:00:01Z",
            duration_ms=10.0,
            records_retrieved=10,
            records_accepted=10,
        )

    monkeypatch.setattr("urbanpulse.ingestion.runner.ingest_weather", fake_ingest_weather)
    results = run_all_ingestion("kolkata", root=tmp_path)
    assert results["weather"].status == "succeeded"
    assert results["air_quality"].status == "skipped"


def test_http_retry_recovers_from_503_and_fails_on_400():
    attempts = {"count": 0}

    def retry_handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] < 2:
            return httpx.Response(503, text="Service Unavailable")
        return httpx.Response(200, json={"ok": True})

    with httpx.Client(transport=httpx.MockTransport(retry_handler)) as client:
        data = fetch_json_with_retry(
            "https://example.test/api",
            max_retries=3,
            backoff_seconds=0.0,
            client=client,
        )
    assert data == {"ok": True}
    assert attempts["count"] == 2

    def bad_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="Bad Request")

    with httpx.Client(transport=httpx.MockTransport(bad_handler)) as client:
        with pytest.raises(HttpRequestError, match="400"):
            fetch_json_with_retry(
                "https://example.test/bad",
                max_retries=2,
                backoff_seconds=0.0,
                client=client,
            )


def test_openaq_validation_flags_missing_sensor_meta_and_bad_units(tmp_path: Path):
    _seed_kolkata(tmp_path)
    city = load_city_config("kolkata", root=tmp_path)
    stations, sensors = parse_openaq_stations(
        [
            {
                "id": 10,
                "name": "Stn",
                "coordinates": {"latitude": 22.5, "longitude": 88.35},
                "sensors": [{"id": 20, "parameter": {"name": "pm25", "units": "ppm"}}],
            }
        ],
        city_id="kolkata",
        run_id="r1",
    )
    df = parse_openaq_measurements(
        [
            {
                "value": 12.0,
                "parameter": {"name": "pm25", "units": "ppm"},  # unexpected unit for pm25
                "period": {"datetimeFrom": {"utc": "2025-01-01T00:00:00Z"}},
            }
        ],
        city=city,
        station=stations[0],
        sensor=sensors[0],
        run_id="r1",
    )
    df.loc[0, "sensor_id"] = None
    _, report = validate_air_quality_dataframe(
        df, bounds=city.bounds, run_id="r1", city_id="kolkata", source="openaq_v3"
    )
    assert report["rules"]["unexpected_units"] == 1
    assert report["rules"]["missing_sensor_metadata"] == 1
