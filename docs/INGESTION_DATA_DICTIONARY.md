# M1.2 — Ingestion Data Dictionary

## Weather Observations (`v_weather_observations`)

| Column | Type | Description |
| --- | --- | --- |
| `observation_id` | string | Deterministic SHA-1 hash (`city|source|parameter|observed_at_utc`) |
| `city_id` | string | Configured city ID (e.g., `kolkata`) |
| `source` | string | Source identifier (`open_meteo_era5`) |
| `model` | string | Atmospheric model (`era5`) |
| `parameter` | string | Variable name (`temperature_2m`, `precipitation`, etc.) |
| `value` | float64 (nullable) | Observed/reanalysis value preserved verbatim |
| `unit` | string | Unit returned by source API (`°C`, `%`, `mm`, `km/h`, `°`, `hPa`) |
| `source_timestamp_raw` | string | Original timestamp string from source response |
| `source_timezone` | string | Source timezone string (`Asia/Kolkata`) |
| `observed_at_utc` | timestamp (UTC) | Standardized UTC timestamp |
| `observed_at_local` | timestamp (IST) | Local city timestamp (`Asia/Kolkata`) |
| `latitude` / `longitude` | float64 | Grid coordinates (`EPSG:4326`) |
| `ingestion_run_id` | string | Run identifier linking to `runs.jsonl` |
| `retrieved_at` | timestamp (UTC) | Retrieval time |
| `data_quality_status` | string | `VALID`, `WARNING`, or `INVALID` |
| `quality_notes` | string (nullable) | Semicolon-delimited validation flags |

## Air Quality Observations (`v_air_quality_observations`)

| Column | Type | Description |
| --- | --- | --- |
| `observation_id` | string | Deterministic SHA-1 hash (`city|openaq_v3|station_id|sensor_id|parameter|observed_at_utc`) |
| `city_id` | string | Configured city ID |
| `source` | string | `openaq_v3` |
| `station_id` | int64 (nullable) | OpenAQ v3 location ID |
| `station_name` | string (nullable) | Monitoring station name |
| `sensor_id` | int64 (nullable) | OpenAQ v3 sensor ID |
| `parameter` | string | Pollutant (`pm25`, `pm10`, `no2`, `so2`, `co`, `o3`) |
| `value` | float64 (nullable) | Raw concentration value |
| `unit` | string | Unit preserved from OpenAQ metadata |
| `observed_at_utc` | timestamp (UTC) | Standardized UTC timestamp |
| `observed_at_local` | timestamp (IST) | Local city timestamp (`Asia/Kolkata`) |
| `latitude` / `longitude` | float64 (nullable) | Station coordinates (`EPSG:4326`) |
| `ingestion_run_id` | string | Run identifier linking to `runs.jsonl` |
| `retrieved_at` | timestamp (UTC) | Retrieval time |
| `data_quality_status` | string | `VALID`, `WARNING`, or `INVALID` |
| `quality_notes` | string (nullable) | Semicolon-delimited validation flags |
