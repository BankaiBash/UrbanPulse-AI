"""Typed Pydantic models for Module 4.2 Air Quality Data Engineering."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from urbanpulse.common.provenance import DataType


class PollutantQualitySummary(BaseModel):
    """Per-pollutant completeness, unit, and outlier summary."""

    parameter: str
    canonical_unit: str
    total_rows: int
    valid_rows: int
    missing_rows: int
    missing_pct: float
    invalid_negative_rows: int = 0
    outlier_flagged_rows: int = 0
    unit_converted_rows: int = 0
    incompatible_unit_rows: int = 0
    min_value: float | None = None
    median_value: float | None = None
    max_value: float | None = None


class AQAlignmentDiagnostics(BaseModel):
    """Temporal and geographic defensibility checks for AQ + weather alignment."""

    weather_dataset_id: str
    weather_data_type: DataType
    aq_row_count: int
    weather_timestamp_count: int
    matched_hourly_rows: int
    unmatched_aq_rows: int
    temporal_overlap_pct: float
    max_station_distance_km: float | None = None
    distance_threshold_km: float = 50.0
    geographically_defensible: bool
    alignment_status: Literal["ALIGNED", "PARTIAL_TEMPORAL_OVERLAP", "NO_OVERLAP", "GEOGRAPHICALLY_INVALID"]
    notes: list[str] = Field(default_factory=list)


class AQQualityReport(BaseModel):
    """Dataset-quality report for cleaned air-quality time series."""

    dataset_id: str
    city_id: str
    data_type: DataType
    source_name: str
    raw_row_count: int
    clean_row_count: int
    duplicate_rows_detected: int
    duplicate_rows_removed: int
    invalid_timestamp_rows: int
    cadence_gaps_detected: int
    station_count: int
    temporal_start_utc: str | None = None
    temporal_end_utc: str | None = None
    temporal_start_local: str | None = None
    temporal_end_local: str | None = None
    pollutant_summaries: list[PollutantQualitySummary] = Field(default_factory=list)
    alignment: AQAlignmentDiagnostics | None = None
    notes: list[str] = Field(default_factory=list)


class AQManifest(BaseModel):
    """Reproducible data manifest with provenance and SHA-256 fingerprints."""

    pipeline_stage: str = "M4.2_air_quality_data_engineering"
    generated_at_utc: str
    city_id: str
    dataset_id: str
    data_type: DataType
    source_name: str
    source_url: str
    license: str
    spatial_scale: str
    input_files: dict[str, str] = Field(default_factory=dict)
    input_sha256: dict[str, str] = Field(default_factory=dict)
    output_files: dict[str, str] = Field(default_factory=dict)
    output_sha256: dict[str, str] = Field(default_factory=dict)
    row_counts: dict[str, int] = Field(default_factory=dict)
    date_range_utc: dict[str, str | None] = Field(default_factory=dict)
    date_range_local: dict[str, str | None] = Field(default_factory=dict)
    missingness_pct_by_pollutant: dict[str, float] = Field(default_factory=dict)
    openaq_status: str = "PENDING_CREDENTIALS"
    caveats: list[str] = Field(default_factory=list)


class AQDataEngineeringResult(BaseModel):
    """Summary returned by the M4.2 air-quality data engineering runner."""

    manifest_path: str
    quality_report_path: str
    clean_long_parquet_path: str
    aligned_wide_parquet_path: str
    pollutant_parquet_paths: dict[str, str]
    openaq_status: str
    clean_long_rows: int
    aligned_wide_rows: int
    matched_weather_rows: int
    duckdb_views_registered: list[str]
