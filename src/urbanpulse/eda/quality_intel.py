"""M2.6 — Analytical Data Quality Intelligence integrating M2.2–M2.5 and warehouse metadata."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd

from urbanpulse.common.config import get_paths
from urbanpulse.common.provenance import DataType
from urbanpulse.eda.bivariate import load_wide_frame_for_scope
from urbanpulse.eda.data_loader import get_scope_spec, load_scope_dataset
from urbanpulse.eda.geospatial import audit_spatial_dataset, validate_geodataframe
from urbanpulse.eda.models import (
    DatasetProvenance,
    DatasetQualityIntelligence,
    DatasetScope,
    DiagnosticMessage,
    SpatialValidationReport,
    TemporalQualityReport,
    VariableQualityProfile,
    WarehouseQualityIntelligenceReport,
)
from urbanpulse.eda.statistics import compute_missingness
from urbanpulse.eda.temporal import audit_temporal_quality_from_frame
from urbanpulse.eda.validation import safe_float

# Defensible physical bounds checked strictly on non-null finite observations.
# Format: (min_inclusive, max_inclusive, strictly_positive_min)
PHYSICAL_RANGE_RULES: dict[str, tuple[float | None, float | None, bool]] = {
    "temperature_2m": (-20.0, 60.0, False),
    "dewpoint_2m": (-30.0, 50.0, False),
    "apparent_temperature": (-25.0, 70.0, False),
    "relative_humidity_2m": (0.0, 100.0, False),
    "cloud_cover": (0.0, 100.0, False),
    "precipitation": (0.0, 500.0, False),
    "rain": (0.0, 500.0, False),
    "wind_speed_10m": (0.0, 400.0, False),
    "wind_gusts_10m": (0.0, 450.0, False),
    "wind_direction_10m": (0.0, 360.0, False),
    "surface_pressure": (850.0, 1085.0, False),
    "shortwave_radiation": (0.0, 1500.0, False),
    "pm2_5": (0.0, None, False),
    "pm10": (0.0, None, False),
    "nitrogen_dioxide": (0.0, None, False),
    "sulphur_dioxide": (0.0, None, False),
    "carbon_monoxide": (0.0, None, False),
    "ozone": (0.0, None, False),
    "dust": (0.0, None, False),
    "european_aqi": (0.0, None, False),
    "us_aqi": (0.0, None, False),
    "area_km2": (0.0, None, True),
    "cell_area_km2": (0.0, None, True),
    "slope_mean_deg": (0.0, 90.0, False),
    "elevation_mean_m": (-500.0, 9000.0, False),
    "road_length_km": (0.0, None, False),
    "waterway_length_km": (0.0, None, False),
}

UNAVAILABLE_STATUSES = frozenset({"UNAVAILABLE", "PENDING_CREDENTIALS"})


def _parse_age_hours(freshness_utc: str | None, reference_utc: datetime) -> float | None:
    if not freshness_utc:
        return None
    try:
        dt = datetime.fromisoformat(freshness_utc.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        delta_h = (reference_utc - dt.astimezone(UTC)).total_seconds() / 3600.0
        return safe_float(max(0.0, delta_h), digits=2)
    except ValueError:
        return None


def _check_physical_range(col: str, series: pd.Series) -> tuple[int, str | None]:
    rule = PHYSICAL_RANGE_RULES.get(col)
    if rule is None:
        return 0, None
    lo, hi, strict_min = rule
    numeric = pd.to_numeric(series, errors="coerce").to_numpy(dtype=np.float64)
    finite = numeric[np.isfinite(numeric)]
    if finite.size == 0:
        label = _format_range_rule(lo, hi, strict_min)
        return 0, label

    bad = np.zeros(finite.size, dtype=bool)
    if lo is not None:
        bad |= (finite <= lo) if strict_min else (finite < lo)
    if hi is not None:
        bad |= finite > hi
    return int(np.sum(bad)), _format_range_rule(lo, hi, strict_min)


def _format_range_rule(lo: float | None, hi: float | None, strict_min: bool) -> str:
    left = "(" if strict_min else "["
    if lo is not None and hi is not None:
        return f"{left}{lo}, {hi}]"
    if lo is not None:
        return f"> {lo}" if strict_min else f">= {lo}"
    if hi is not None:
        return f"<= {hi}"
    return "any"


def profile_dataframe_quality(
    df: pd.DataFrame,
    *,
    dataset_id: str,
    dataset_name: str,
    source: str,
    data_type: DataType,
    availability_status: str = "AVAILABLE",
    dataset_scope: DatasetScope | None = None,
    provenance: DatasetProvenance | None = None,
    timestamp_col: str | None = None,
    temporal_audit_var: str | None = None,
    spatial_id_col: str | None = None,
    freshness_utc: str | None = None,
    registry_quality_score: float | None = None,
    near_constant_threshold_pct: float = 95.0,
    reference_utc: datetime | None = None,
) -> DatasetQualityIntelligence:
    """Profile column completeness, duplicates, constant/near-constant fields, ranges, and temporal/spatial integrity.

    Preserves NULL semantics and never invents artificial scores for unavailable datasets.
    """
    ref_time = reference_utc or datetime.now(UTC)
    diagnostics: list[DiagnosticMessage] = []

    if availability_status in UNAVAILABLE_STATUSES:
        diagnostics.append(
            DiagnosticMessage(
                code="DATASET_UNAVAILABLE_OR_PENDING",
                severity="warning",
                message=(
                    f"Dataset '{dataset_id}' status is '{availability_status}'; "
                    "quality score and completeness remain NULL (never disguised as complete)."
                ),
            )
        )
        return DatasetQualityIntelligence(
            dataset_id=dataset_id,
            dataset_scope=dataset_scope,
            dataset_name=dataset_name,
            source=source,
            data_type=data_type,
            availability_status=availability_status,
            row_count=0,
            duplicate_row_count=None,
            overall_completeness_pct=None,
            registry_quality_score=None,
            freshness_utc=None,
            dataset_age_hours=None,
            diagnostics=diagnostics,
        )

    is_geo = isinstance(df, gpd.GeoDataFrame)
    non_geom_df = (
        pd.DataFrame(df.drop(columns=[df.geometry.name])) if is_geo else df
    )
    row_count = int(len(non_geom_df))
    dup_rows = int(non_geom_df.duplicated().sum()) if row_count > 0 else 0
    if dup_rows > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="DUPLICATE_ROWS_DETECTED",
                severity="warning",
                message=f"Detected {dup_rows:,} exact duplicate row(s) in '{dataset_id}'.",
            )
        )

    # Reuse M2.2 missingness report
    miss_rep = compute_missingness(non_geom_df)

    variables: list[VariableQualityProfile] = []
    constant_cols: list[str] = []
    near_constant_cols: list[str] = []
    unavailable_null_cols: list[str] = []
    range_violation_total = 0

    for col_meta in miss_rep.columns:
        col = col_meta.column
        s = non_geom_df[col]
        valid_s = s.dropna()
        n_valid = int(len(valid_s))
        is_all_null = col_meta.total_count > 0 and col_meta.valid_count == 0

        is_const = False
        is_near_const = False
        dom_pct: float | None = None
        notes: list[str] = []

        if is_all_null:
            unavailable_null_cols.append(col)
            notes.append("100% NULL (unavailable attribute preserved honestly as NULL, never 0.0).")
        elif n_valid > 0:
            vc = valid_s.value_counts(dropna=True)
            n_unique = int(len(vc))
            top_count = int(vc.iloc[0])
            dom_pct = round(top_count / n_valid * 100.0, 2)
            if n_unique == 1:
                is_const = True
                constant_cols.append(col)
                notes.append("Constant column (all valid values identical).")
            elif dom_pct >= near_constant_threshold_pct:
                is_near_const = True
                near_constant_cols.append(col)
                notes.append(
                    f"Near-constant column ({dom_pct:.2f}% of valid values equal {vc.index[0]!r})."
                )

        bad_range, range_rule = _check_physical_range(col, s)
        range_violation_total += bad_range
        if bad_range > 0:
            notes.append(
                f"{bad_range:,} valid observation(s) outside defensible physical range {range_rule}."
            )

        variables.append(
            VariableQualityProfile(
                column=col,
                dtype=str(s.dtype),
                total_count=col_meta.total_count,
                valid_count=col_meta.valid_count,
                missing_count=col_meta.missing_count,
                missing_pct=col_meta.missing_pct,
                completeness_pct=round(100.0 - col_meta.missing_pct, 2),
                is_all_null=is_all_null,
                is_constant=is_const,
                is_near_constant=is_near_const,
                dominant_value_pct=dom_pct,
                out_of_range_count=bad_range,
                expected_range_rule=range_rule,
                notes=notes,
            )
        )

    if unavailable_null_cols:
        diagnostics.append(
            DiagnosticMessage(
                code="UNAVAILABLE_NULL_COLUMNS",
                severity="info",
                message=(
                    f"Columns {unavailable_null_cols} are 100% NULL (unavailable upstream data); "
                    "not conflated with zero values."
                ),
            )
        )
    if range_violation_total > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="PHYSICAL_RANGE_VIOLATIONS",
                severity="warning",
                message=(
                    f"Detected {range_violation_total:,} value(s) outside defensible physical bounds."
                ),
            )
        )

    # Reuse M2.4 temporal integrity audit when timestamp_col is provided
    temporal_integrity: TemporalQualityReport | None = None
    cov_start = provenance.temporal_coverage_start if provenance else None
    cov_end = provenance.temporal_coverage_end if provenance else None
    if timestamp_col and timestamp_col in non_geom_df.columns and provenance is not None:
        audit_var = temporal_audit_var
        if audit_var is None or audit_var not in non_geom_df.columns:
            num_cols = [
                c
                for c in non_geom_df.columns
                if c != timestamp_col and pd.api.types.is_numeric_dtype(non_geom_df[c])
                and not pd.api.types.is_bool_dtype(non_geom_df[c])
            ]
            audit_var = num_cols[0] if num_cols else None
        if audit_var is not None:
            temporal_integrity = audit_temporal_quality_from_frame(
                non_geom_df, timestamp_col, audit_var, provenance=provenance
            )
            cov_start = temporal_integrity.temporal_coverage_start
            cov_end = temporal_integrity.temporal_coverage_end

    # Reuse M2.5 spatial validation when GeoDataFrame is provided
    spatial_integrity: SpatialValidationReport | None = None
    if is_geo and provenance is not None:
        spatial_integrity = validate_geodataframe(
            df, provenance=provenance, id_col=spatial_id_col
        )

    # Never assign an artificial registry quality score to partial/unavailable datasets
    safe_reg_score = (
        None if availability_status != "AVAILABLE" else safe_float(registry_quality_score, digits=2)
    )
    overall_comp = (
        None if row_count == 0 else round(miss_rep.overall_completeness_pct, 2)
    )

    return DatasetQualityIntelligence(
        dataset_id=dataset_id,
        dataset_scope=dataset_scope,
        dataset_name=dataset_name,
        source=source,
        data_type=data_type,
        availability_status=availability_status,
        row_count=row_count,
        duplicate_row_count=dup_rows,
        overall_completeness_pct=overall_comp,
        registry_quality_score=safe_reg_score,
        freshness_utc=freshness_utc,
        dataset_age_hours=_parse_age_hours(freshness_utc, ref_time),
        temporal_coverage_start=cov_start,
        temporal_coverage_end=cov_end,
        temporal_integrity=temporal_integrity,
        spatial_integrity=spatial_integrity,
        constant_columns=constant_cols,
        near_constant_columns=near_constant_cols,
        unavailable_null_columns=unavailable_null_cols,
        range_violation_total=range_violation_total,
        variables=variables,
        diagnostics=diagnostics,
    )


def _fetch_registry_and_quality_metadata(
    root: Path | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    db_path = get_paths(root).warehouse_db
    with duckdb.connect(str(db_path), read_only=True) as con:
        reg_df = con.execute("SELECT * FROM dataset_registry").df()
        qual_df = con.execute("SELECT * FROM data_quality_results").df()
    reg_map = {str(r["dataset_id"]): dict(r) for _, r in reg_df.iterrows()}
    qual_map = {str(r["dataset_id"]): dict(r) for _, r in qual_df.iterrows()}
    return reg_map, qual_map


def _clean_opt_str(val: Any) -> str | None:
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return None
    text = str(val).strip()
    return text if text and text.lower() != "nan" else None


def _clean_opt_float(val: Any) -> float | None:
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return None
    try:
        return safe_float(float(val), digits=2)
    except (TypeError, ValueError):
        return None


def analyze_scope_quality(
    scope: str | DatasetScope,
    *,
    reference_utc: datetime | None = None,
    root: Path | None = None,
) -> DatasetQualityIntelligence:
    """Run full analytical data-quality intelligence for an allowlisted warehouse scope."""
    spec = get_scope_spec(scope)
    reg_map, qual_map = _fetch_registry_and_quality_metadata(root=root)
    reg = reg_map.get(spec.dataset_id, {})
    qual = qual_map.get(spec.dataset_id, {})

    freshness = _clean_opt_str(qual.get("freshness_utc")) or _clean_opt_str(reg.get("retrieved_at_utc"))
    reg_score = _clean_opt_float(qual.get("quality_score"))
    dataset_name = _clean_opt_str(reg.get("dataset_name")) or spec.dataset_id

    if spec.scope == DatasetScope.PILOT_JAN_2025:
        # Audit long-form table on pivoted wide measurements + original timestamp integrity
        loaded = load_scope_dataset(spec.scope, root=root)
        wide_df, _, _ = load_wide_frame_for_scope(spec.scope, root=root)
        # Re-attach sorted unique local timestamps for M2.4 temporal integrity audit
        ts_unique = (
            pd.to_datetime(loaded.df["observed_at_local"])
            .drop_duplicates()
            .sort_values()
            .reset_index(drop=True)
        )
        wide_with_ts = wide_df.copy()
        wide_with_ts.insert(0, "observed_at_local", ts_unique)
        res = profile_dataframe_quality(
            wide_with_ts,
            dataset_id=spec.dataset_id,
            dataset_name=dataset_name,
            source=spec.source,
            data_type=spec.data_type,
            availability_status=spec.availability_status,
            dataset_scope=spec.scope,
            provenance=loaded.provenance,
            timestamp_col="observed_at_local",
            temporal_audit_var="temperature_2m",
            freshness_utc=freshness,
            registry_quality_score=reg_score,
            reference_utc=reference_utc,
        )
        # Preserve actual warehouse long-form row count note in diagnostics
        res.diagnostics.append(
            DiagnosticMessage(
                code="LONG_FORMAT_PIVOTED_FOR_QUALITY",
                severity="info",
                message=(
                    f"Audited {len(wide_with_ts):,} hourly wide-pivoted timestamps "
                    f"(from {len(loaded.df):,} long-format warehouse rows across 8 weather variables)."
                ),
            )
        )
        return res

    if spec.scope in {DatasetScope.FULL_YEAR_2024, DatasetScope.CAMS_JAN_2025}:
        loaded = load_scope_dataset(spec.scope, root=root)
        audit_var = "temperature_2m" if spec.scope == DatasetScope.FULL_YEAR_2024 else "pm2_5"
        return profile_dataframe_quality(
            loaded.df,
            dataset_id=spec.dataset_id,
            dataset_name=dataset_name,
            source=spec.source,
            data_type=spec.data_type,
            availability_status=spec.availability_status,
            dataset_scope=spec.scope,
            provenance=loaded.provenance,
            timestamp_col=spec.timestamp_col,
            temporal_audit_var=audit_var,
            freshness_utc=freshness,
            registry_quality_score=reg_score,
            reference_utc=reference_utc,
        )

    # Spatial scopes (wards, h3_res7, h3_res8): reuse M2.5 spatial audit + attribute profiling
    loaded = load_scope_dataset(spec.scope, exclude_geometry=True, root=root)
    spatial_rep = audit_spatial_dataset(spec.scope, root=root)
    res = profile_dataframe_quality(
        loaded.df,
        dataset_id=spec.dataset_id,
        dataset_name=dataset_name,
        source=spec.source,
        data_type=spec.data_type,
        availability_status=spec.availability_status,
        dataset_scope=spec.scope,
        provenance=loaded.provenance,
        freshness_utc=freshness,
        registry_quality_score=reg_score,
        reference_utc=reference_utc,
    )
    res.spatial_integrity = spatial_rep
    return res


def build_warehouse_quality_intelligence(
    *,
    reference_utc: datetime | None = None,
    root: Path | None = None,
) -> WarehouseQualityIntelligenceReport:
    """Build a unified cross-warehouse data quality intelligence report across all datasets."""
    ref_time = reference_utc or datetime.now(UTC)
    reg_map, qual_map = _fetch_registry_and_quality_metadata(root=root)

    datasets: list[DatasetQualityIntelligence] = []
    seen_ids: set[str] = set()

    # 1. All 6 allowlisted EDA scopes (full column + temporal/spatial profiling)
    for scope in (
        DatasetScope.PILOT_JAN_2025,
        DatasetScope.FULL_YEAR_2024,
        DatasetScope.CAMS_JAN_2025,
        DatasetScope.WARDS,
        DatasetScope.H3_RES7,
        DatasetScope.H3_RES8,
    ):
        item = analyze_scope_quality(scope, reference_utc=ref_time, root=root)
        datasets.append(item)
        seen_ids.add(item.dataset_id)

    # 2. Remaining registered warehouse datasets (including UNAVAILABLE & PENDING_CREDENTIALS & elevation raster)
    for ds_id, reg in sorted(reg_map.items()):
        if ds_id in seen_ids:
            continue
        qual = qual_map.get(ds_id, {})
        avail = str(reg.get("availability_status", "UNAVAILABLE"))
        prov_str = str(reg.get("provenance", "REAL_OBSERVED"))
        try:
            dtype_enum = DataType(prov_str)
        except ValueError:
            dtype_enum = DataType.REAL_OBSERVED

        freshness = _clean_opt_str(qual.get("freshness_utc")) or _clean_opt_str(
            reg.get("retrieved_at_utc")
        )
        reg_score = None if avail != "AVAILABLE" else _clean_opt_float(qual.get("quality_score"))
        comp_pct = None if avail != "AVAILABLE" else _clean_opt_float(qual.get("completeness_pct"))
        row_cnt = int(reg.get("record_count") or 0)
        note_str = _clean_opt_str(qual.get("notes"))
        diags: list[DiagnosticMessage] = []
        if avail in UNAVAILABLE_STATUSES:
            diags.append(
                DiagnosticMessage(
                    code="DATASET_UNAVAILABLE_OR_PENDING",
                    severity="warning",
                    message=note_str or f"Dataset '{ds_id}' is '{avail}'; quality score intentionally NULL.",
                )
            )
        elif note_str:
            diags.append(DiagnosticMessage(code="REGISTRY_QUALITY_NOTE", severity="info", message=note_str))

        datasets.append(
            DatasetQualityIntelligence(
                dataset_id=ds_id,
                dataset_scope=None,
                dataset_name=str(reg.get("dataset_name", ds_id)),
                source=str(reg.get("source", "Unknown")),
                data_type=dtype_enum,
                availability_status=avail,
                row_count=row_cnt,
                duplicate_row_count=0 if avail == "AVAILABLE" else None,
                overall_completeness_pct=comp_pct,
                registry_quality_score=reg_score,
                freshness_utc=freshness,
                dataset_age_hours=_parse_age_hours(freshness, ref_time),
                diagnostics=diags,
            )
        )

    avail_cnt = sum(1 for d in datasets if d.availability_status == "AVAILABLE")
    partial_cnt = sum(1 for d in datasets if d.availability_status == "PARTIALLY_AVAILABLE")
    pending_cnt = sum(1 for d in datasets if d.availability_status == "PENDING_CREDENTIALS")
    unavail_cnt = sum(1 for d in datasets if d.availability_status == "UNAVAILABLE")

    summary_diags = [
        DiagnosticMessage(
            code="WAREHOUSE_AVAILABILITY_SUMMARY",
            severity="info",
            message=(
                f"Audited {len(datasets)} warehouse datasets: {avail_cnt} AVAILABLE, "
                f"{partial_cnt} PARTIALLY_AVAILABLE, {pending_cnt} PENDING_CREDENTIALS, "
                f"{unavail_cnt} UNAVAILABLE. Unavailable and partial datasets retain NULL quality scores."
            ),
        )
    ]

    return WarehouseQualityIntelligenceReport(
        generated_at_utc=ref_time.isoformat(),
        total_datasets=len(datasets),
        available_count=avail_cnt,
        partially_available_count=partial_cnt,
        pending_credentials_count=pending_cnt,
        unavailable_count=unavail_cnt,
        datasets=datasets,
        diagnostics=summary_diags,
    )
