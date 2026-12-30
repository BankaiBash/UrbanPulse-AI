# Module 9.3 — Urban What-if Scenario Analysis API

**Date**: 2026-12-30  
**Router**: [scenarios.py](../backend/app/api/scenarios.py) (prefix `/api/v1/scenarios`, registered in [main.py](../backend/app/main.py))  
**Service**: [scenarios_service.py](../backend/app/services/scenarios_service.py) (thin delegation to M9.2 `urbanpulse.simulation` — zero duplicated prediction or feature logic)  
**Schemas**: [scenarios.py](../backend/app/schemas/scenarios.py)

---

## 1. Endpoints

| Method | Path | Purpose | Status Codes |
| --- | --- | --- | --- |
| `GET` | `/api/v1/scenarios/catalog` | Returns supported domains, dynamic variable specs, physical & train-only empirical ranges (optional `?pollutant=pm25|pm10|no2|so2|co|o3`), and `8` blocked scenarios. | `200`, `400`, `503` |
| `POST` | `/api/v1/scenarios/simulate` | Runs a validated baseline-vs-scenario model sensitivity estimate (`estimation_type="MODEL_BASED_SENSITIVITY_ESTIMATE"`), including changed features, warnings, provenance, baseline conditions, and optional M8 XAI shifts (NYC Transit only). | `200`, `400`, `404`, `422`, `500`, `503` |
| `POST` | `/api/v1/scenarios/compare` | Compares `1–4` named scenario variants against **one shared baseline, origin timestamp, and verified model artifact**. | `200`, `400`, `404`, `422`, `500`, `503` |
| `GET` | `/api/v1/scenarios/limitations` | Returns non-causality disclaimer, domain-level caveats, and blocked-scenario justifications. | `200`, `503` |

---

## 2. Error Translation & Sanitization

All M9.2 structured exceptions are mapped to clean JSON payloads (`{"detail": ..., "error_code": ..., "details": ...}`):

- `BlockedScenarioError` / `ScenarioValidationError` → **`400 Bad Request`** (`DOMAIN_BLOCKED`, `FEATURE_BLOCKED`, `HORIZON_BLOCKED`, `STATIC_FEATURE_BLOCKED`, `MISSING_WEATHER_ORIGIN`, `DST_GAP_ORIGIN`, `PHYSICAL_BOUNDS_VIOLATION`, `DUPLICATE_VARIANT_NAME`, `UNSUPPORTED_POLLUTANT`, etc.)
- `ScenarioEntityNotFoundError` → **`404 Not Found`** (`ENTITY_NOT_FOUND`)
- Pydantic schema violations (`extra="forbid"`, `max_length=4`, `NaN`/`Inf`) → **`422 Unprocessable Entity`**
- `ScenarioArtifactUnavailableError` → **`503 Service Unavailable`** (sanitized message; never exposes filesystem paths)
- `ModelIntegrityError` → **`500 Internal Server Error`** (sanitized message; never exposes filesystem paths or stack traces)

---

## 3. Request & Response Examples

### `POST /api/v1/scenarios/simulate`

```json
{
  "domain": "nyc_transit",
  "entity_id": "611",
  "horizon": 6,
  "mode": "origin_only",
  "include_xai": true,
  "perturbations": [
    { "feature": "precipitation", "op": "delta", "value": 2.0 },
    { "feature": "temperature_2m", "op": "delta", "value": -4.0 }
  ]
}
```

### `POST /api/v1/scenarios/compare`

```json
{
  "domain": "nyc_transit",
  "entity_id": "611",
  "horizon": 6,
  "scenarios": [
    { "name": "Base", "perturbations": [] },
    { "name": "Rain + Wind", "perturbations": [{ "feature": "precipitation", "op": "delta", "value": 2.0 }, { "feature": "wind_speed_10m", "op": "delta", "value": 6.0 }] }
  ]
}
```

---

## 4. Scientific Guarantees

- Reuses SHA-256-verified persisted M7, M4, and M3 models without retraining.
- Enforces `nyc_transit` (`BENCHMARK_CITY`), `kolkata_air_quality` (`MODEL_PREDICTED`, CAMS `~45 km`), and `la_traffic` (`BENCHMARK_CITY`, METR-LA 2012) provenance labels.
- Blocks Kolkata transit demand, Kolkata flood rainfall, Kolkata accident hotspots, M4 rainfall/`24h`/`2025-01-31` missing weather, M3 weather, static identity edits, and cross-domain cascades.
- Explicitly frames outputs as `MODEL_BASED_SENSITIVITY_ESTIMATE` (never causal claims).

---

## 5. Verification

Covered by [test_m9_3_scenarios_api.py](../tests/integration/test_m9_3_scenarios_api.py) (catalog/limitations, cross-API baseline parity for all 3 domains, shared-baseline `/compare` consistency and limits, structured `400/404/422/500/503` error sanitization, and zero local-path leaks).
