"""Independent orchestrator for M1.2 Weather & Air Quality ingestion pipelines."""

from __future__ import annotations

from pathlib import Path

from urbanpulse.ingestion.models import IngestionRunRecord
from urbanpulse.ingestion.open_meteo import ingest_weather
from urbanpulse.ingestion.openaq import ingest_air_quality


def run_all_ingestion(
    city_id: str | None = None,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    root: Path | None = None,
) -> dict[str, IngestionRunRecord]:
    """Run weather and air quality pipelines independently.

    A failure or skipped credential check in OpenAQ never prevents weather ingestion.
    """
    weather_record = ingest_weather(
        city_id, start_date=start_date, end_date=end_date, root=root
    )
    aq_record = ingest_air_quality(
        city_id, start_date=start_date, end_date=end_date, root=root
    )
    return {"weather": weather_record, "air_quality": aq_record}
