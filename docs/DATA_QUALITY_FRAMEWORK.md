# M1.4 — Data Quality Framework

Every dataset registered in `data_quality_results` is evaluated across 5 dimensions:
1. **Completeness**: Percentage of non-null measurement values (`NULL` when dataset unavailable).
2. **Validity**: Percentage of rows classified `VALID` by domain rules (`NULL` when dataset unavailable).
3. **Uniqueness**: Distinct `observation_id` / entity ID ratio (`NULL` when dataset unavailable).
4. **Consistency**: Cross-dataset `city_id`, CRS (`EPSG:4326` storage / `EPSG:32645` metric), and schema checks.
5. **Freshness**: UTC timestamp of last successful ingestion/retrieval.

**Score Integrity Rule**: Unavailable or credential-blocked datasets intentionally receive `quality_score = NULL`—never a disguised high completeness score.
