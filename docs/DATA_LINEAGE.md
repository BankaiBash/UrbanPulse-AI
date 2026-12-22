# M1.4 — Data Lineage & Dataset Registry

The `dataset_registry` table tracks every analytical entity with `dataset_id`, `dataset_name`, `source`, `license`, `city_id`, `geographic_coverage`, `temporal_coverage`, `storage_format`, `schema_version`, `record_count`, `retrieved_at_utc`, `last_successful_update`, `quality_status`, `availability_status`, `provenance`, and `crs`.

Allowed `availability_status` values:
- `AVAILABLE`
- `PARTIALLY_AVAILABLE`
- `UNAVAILABLE`
- `FAILED_INGESTION`
- `PENDING_CREDENTIALS`

API access: `GET /api/v1/warehouse/lineage` and `GET /api/v1/warehouse/datasets`.
