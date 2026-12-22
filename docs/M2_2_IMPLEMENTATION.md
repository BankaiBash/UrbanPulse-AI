# M2.2 Implementation Report — Exploratory Analysis Engine & Statistical Foundations

## 1. Package Architecture (`src/urbanpulse/eda/`)
- `models.py` — Typed Pydantic v2 models (`DatasetScope`, `DatasetProvenance`, `DescriptiveStats`, `CircularStats`, `HistogramResult`, `KdeResult`, `MissingnessReport`, `DiagnosticMessage`, `LoadedDataset`).
- `validation.py` — Typed validation exceptions (`UnsupportedScopeError`, `InvalidColumnError`, `EmptyDatasetError`, `InsufficientSampleError`, `NonNumericColumnError`) and `safe_float()` / `is_constant_series()` helpers.
- `data_loader.py` — Read-only DuckDB loader using an explicit 6-scope allowlist (`SCOPE_ALLOWLIST`), parameterized filtering, strict schema checks, `NULL` preservation, and attached provenance/limitations metadata. Never mixes `pilot_jan_2025` with `full_year_2024`, and never represents `cams_jan_2025` as ground-truth OpenAQ sensors.
- `statistics.py` — Descriptive statistics (`ddof=1`, bias-corrected skewness & excess kurtosis, `p01`–`p99`, IQR), circular wind statistics (`circular_mean_deg`, resultant vector length `R`, undefined-mean guard), Freedman–Diaconis histograms with fixed-bin fallback, Gaussian KDE with zero-variance/degenerate suppression, missingness report, and data-driven diagnostics.

## 2. Supported Dataset Scopes (Verified Against Live DuckDB)
| Scope | DuckDB View | Provenance | Verified Rows | Timestamps |
| --- | --- | --- | ---: | ---: |
| `pilot_jan_2025` | `weather_observations` | `HISTORICAL` | `5,760` | `720` |
| `full_year_2024` | `kolkata_weather_hourly` | `HISTORICAL` | `8,784` | `8,784` |
| `cams_jan_2025` | `kolkata_air_quality_cams` | `MODEL_PREDICTED` | `744` | `744` |
| `wards` | `kolkata_wards` | `REAL_OBSERVED` | `141` | — |
| `h3_res7` | `kolkata_h3_res7` | `REAL_OBSERVED` (`PARTIALLY_AVAILABLE`) | `195` | — |
| `h3_res8` | `kolkata_h3_res8` | `REAL_OBSERVED` (`PARTIALLY_AVAILABLE`) | `1,365` | — |

## 3. Dependencies Added
- `scipy>=1.13.0,<2.0.0` (installed `1.18.1`)
- `scikit-learn>=1.5.0,<2.0.0` (installed `1.10.0`, ready for M2.3 PCA)
- Updated `requirements.txt`, `pyproject.toml`, and `requirements-lock.txt`.

## 4. Known Limitations & Next Stage
- OpenAQ ground-truth stations remain `PENDING_CREDENTIALS`; OSM roads/waterways remain `UNAVAILABLE` (`NULL` in H3).
- No FastAPI endpoints or frontend changes were introduced in M2.2 (per stage boundaries).
- **Next Stage**: **M2.3 — Univariate, Bivariate & Multivariate Analysis** (`univariate.py`, `bivariate.py`, `multivariate.py`).
