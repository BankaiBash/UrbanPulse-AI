# UrbanPulse AI — API Architecture

## Layering
- **Entry Point**: `backend/app/main.py` (`create_app()` factory + lifespan startup + CORS + `request_context_middleware` adding `X-Request-ID` + sanitized global exception handler).
- **Routers**: `config.py`, `pipeline.py`, `ingestion.py`, `geospatial.py`, `warehouse.py` (zero duplicate routes).
- **Database Layer**: `backend/app/db/duckdb_client.py` defaults to **`read_only=True`** so concurrent GET requests never contend on DuckDB write locks or mutate analytical data.
- **Query Safety**: All SQL filters use parameterized `?` placeholders, bounded `LIMIT`/`OFFSET`, ISO date-range checks (`400`), and Pydantic `Literal`/`ge`/`le` constraints (`422`).
- **Missing-Data Contract**: Unavailable OSM road/waterway lengths serialize strictly as `null` with `*_data_available: false`. OpenAQ reports `PENDING_CREDENTIALS` / `available: false` until ingested.
