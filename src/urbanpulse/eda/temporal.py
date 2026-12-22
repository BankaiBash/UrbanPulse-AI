"""M2.4 — Temporal exploratory intelligence: diurnal, daily, monthly, seasonal, ACF & weekday/weekend."""

from __future__ import annotations

import calendar
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from urbanpulse.eda.data_loader import get_scope_spec, load_scope_dataset
from urbanpulse.eda.models import (
    AcfLagPoint,
    AcfResult,
    DailyAggregateRow,
    DailyAggregationResult,
    DatasetProvenance,
    DatasetScope,
    DiagnosticMessage,
    DiurnalProfileResult,
    HourlyProfileBin,
    MonthlyAggregateRow,
    MonthlyAggregationResult,
    SeasonalComparisonResult,
    SeasonSummaryRow,
    TemporalQualityReport,
    WeekdayWeekendGroupStats,
    WeekdayWeekendResult,
)
from urbanpulse.eda.validation import (
    InvalidColumnError,
    UnsupportedScopeError,
    is_constant_series,
    safe_float,
    validate_numeric_series,
)

DEFAULT_TIMEZONE = "Asia/Kolkata"
Z_95 = 1.959963984540054

# IMD-aligned Kolkata meteorological seasons
KOLKATA_SEASONS: tuple[tuple[str, tuple[int, ...]], ...] = (
    ("Winter", (12, 1, 2)),
    ("Pre-monsoon", (3, 4, 5)),
    ("Monsoon", (6, 7, 8, 9)),
    ("Post-monsoon", (10, 11)),
)
MONTH_TO_SEASON: dict[int, str] = {
    month: name for name, months in KOLKATA_SEASONS for month in months
}

SINGLE_MONTH_SCOPES: frozenset[DatasetScope] = frozenset(
    {DatasetScope.PILOT_JAN_2025, DatasetScope.CAMS_JAN_2025}
)


@dataclass
class _PreparedTemporalSeries:
    """Validated, timezone-normalized temporal series with full timestamp integrity audit."""

    timestamps: pd.DatetimeIndex  # sorted valid local timestamps (may include duplicates)
    values: np.ndarray  # float64 aligned with timestamps (NaN preserved)
    dedup_index: pd.DatetimeIndex  # unique sorted valid timestamps (first kept)
    dedup_values: np.ndarray  # float64 aligned with dedup_index
    total_rows: int
    valid_value_count: int
    missing_value_count: int
    missing_value_pct: float
    invalid_timestamp_count: int
    duplicate_timestamp_count: int
    is_monotonic_increasing: bool
    expected_hourly_slots: int
    observed_unique_timestamps: int
    missing_hourly_intervals: int
    hourly_coverage_pct: float
    coverage_start: str | None
    coverage_end: str | None
    missing_interval_samples: list[str]
    timezone: str
    diagnostics: list[DiagnosticMessage]


def _t_confidence_interval(values: np.ndarray) -> tuple[float | None, float | None]:
    """Compute 95% t-based confidence interval for the sample mean (n >= 2)."""
    n = int(values.size)
    if n < 2:
        return None, None
    mean_val = float(np.mean(values))
    std_val = float(np.std(values, ddof=1))
    if not math.isfinite(std_val):
        return None, None
    if std_val == 0.0:
        rounded = safe_float(mean_val)
        return rounded, rounded
    t_crit = float(stats.t.ppf(0.975, df=n - 1))
    margin = t_crit * std_val / math.sqrt(n)
    return safe_float(mean_val - margin), safe_float(mean_val + margin)


def _prepare_temporal_frame(
    df: pd.DataFrame,
    timestamp_col: str,
    variable: str,
    *,
    timezone: str = DEFAULT_TIMEZONE,
) -> _PreparedTemporalSeries:
    """Validate timestamps, enforce explicit timezone, detect duplicates/gaps without filling."""
    if timestamp_col not in df.columns:
        raise InvalidColumnError(f"Timestamp column '{timestamp_col}' not found in dataset.")
    if variable not in df.columns:
        raise InvalidColumnError(f"Variable column '{variable}' not found in dataset.")

    total_rows = int(len(df))
    diagnostics: list[DiagnosticMessage] = []

    if total_rows == 0:
        empty_idx = pd.DatetimeIndex([], tz=timezone)
        diagnostics.append(
            DiagnosticMessage(
                code="EMPTY_TEMPORAL_DATASET",
                severity="warning",
                message="Dataset contains 0 rows; temporal analysis cannot be computed.",
            )
        )
        return _PreparedTemporalSeries(
            timestamps=empty_idx,
            values=np.array([], dtype=np.float64),
            dedup_index=empty_idx,
            dedup_values=np.array([], dtype=np.float64),
            total_rows=0,
            valid_value_count=0,
            missing_value_count=0,
            missing_value_pct=0.0,
            invalid_timestamp_count=0,
            duplicate_timestamp_count=0,
            is_monotonic_increasing=True,
            expected_hourly_slots=0,
            observed_unique_timestamps=0,
            missing_hourly_intervals=0,
            hourly_coverage_pct=0.0,
            coverage_start=None,
            coverage_end=None,
            missing_interval_samples=[],
            timezone=timezone,
            diagnostics=diagnostics,
        )

    numeric = validate_numeric_series(df[variable], name=variable)
    vals_raw = numeric.to_numpy(dtype=np.float64, na_value=np.nan)
    vals_raw = np.where(np.isfinite(vals_raw), vals_raw, np.nan)

    raw_ts = df[timestamp_col]
    parsed = pd.to_datetime(raw_ts, errors="coerce")
    invalid_ts_mask = parsed.isna()
    invalid_ts_count = int(invalid_ts_mask.sum())
    if invalid_ts_count > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="INVALID_TIMESTAMPS_DROPPED",
                severity="warning",
                message=f"Excluded {invalid_ts_count:,} row(s) with unparseable timestamps.",
            )
        )

    valid_ts_mask = ~invalid_ts_mask
    valid_parsed = parsed.loc[valid_ts_mask]
    valid_vals = vals_raw[valid_ts_mask.to_numpy()]

    if valid_parsed.empty:
        empty_idx = pd.DatetimeIndex([], tz=timezone)
        return _PreparedTemporalSeries(
            timestamps=empty_idx,
            values=np.array([], dtype=np.float64),
            dedup_index=empty_idx,
            dedup_values=np.array([], dtype=np.float64),
            total_rows=total_rows,
            valid_value_count=0,
            missing_value_count=total_rows,
            missing_value_pct=100.0,
            invalid_timestamp_count=invalid_ts_count,
            duplicate_timestamp_count=0,
            is_monotonic_increasing=True,
            expected_hourly_slots=0,
            observed_unique_timestamps=0,
            missing_hourly_intervals=0,
            hourly_coverage_pct=0.0,
            coverage_start=None,
            coverage_end=None,
            missing_interval_samples=[],
            timezone=timezone,
            diagnostics=diagnostics,
        )

    # Explicit timezone conversion/localization
    if getattr(valid_parsed.dt, "tz", None) is None:
        # Handle mixed object tz-aware timestamps if pandas kept object dtype
        try:
            utc_parsed = pd.to_datetime(raw_ts.loc[valid_ts_mask], errors="coerce", utc=True)
            if utc_parsed.notna().all() and raw_ts.loc[valid_ts_mask].astype(str).str.contains(
                r"[+-]\d{2}:?\d{2}|Z$", regex=True
            ).any():
                local_ts = utc_parsed.dt.tz_convert(timezone)
            else:
                local_ts = valid_parsed.dt.tz_localize(timezone)
                diagnostics.append(
                    DiagnosticMessage(
                        code="NAIVE_TIMESTAMPS_LOCALIZED",
                        severity="warning",
                        message=f"Naive timestamps were explicitly localized to '{timezone}'.",
                    )
                )
        except Exception:
            local_ts = valid_parsed.dt.tz_localize(timezone)
            diagnostics.append(
                DiagnosticMessage(
                    code="NAIVE_TIMESTAMPS_LOCALIZED",
                    severity="warning",
                    message=f"Naive timestamps were explicitly localized to '{timezone}'.",
                )
            )
    else:
        local_ts = valid_parsed.dt.tz_convert(timezone)

    ts_index_orig = pd.DatetimeIndex(local_ts)
    is_mono = bool(ts_index_orig.is_monotonic_increasing)
    if not is_mono:
        diagnostics.append(
            DiagnosticMessage(
                code="OUT_OF_ORDER_TIMESTAMPS",
                severity="warning",
                message="Source timestamps were not monotonically ordered; sorted chronologically for analysis.",
            )
        )

    order = np.argsort(ts_index_orig.asi8, kind="mergesort")
    sorted_idx = ts_index_orig[order]
    sorted_vals = valid_vals[order]

    dup_mask = sorted_idx.duplicated(keep="first")
    dup_count = int(dup_mask.sum())
    if dup_count > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="DUPLICATE_TIMESTAMPS_DETECTED",
                severity="warning",
                message=(
                    f"Detected {dup_count:,} duplicate timestamp(s); first occurrence retained "
                    "for hourly grid alignment without modifying raw records."
                ),
            )
        )

    dedup_idx = sorted_idx[~dup_mask]
    dedup_vals = sorted_vals[~dup_mask]

    valid_val_count = int(np.sum(np.isfinite(dedup_vals)))
    missing_val_count = int(dedup_vals.size - valid_val_count)
    missing_val_pct = round(
        (missing_val_count / dedup_vals.size * 100.0) if dedup_vals.size > 0 else 0.0, 2
    )

    # Regular hourly cadence audit (strictly read-only; never fills missing values)
    start_ts = dedup_idx.min()
    end_ts = dedup_idx.max()
    expected_grid = pd.date_range(start=start_ts, end=end_ts, freq="1h", tz=timezone)
    expected_slots = int(len(expected_grid))
    observed_unique = int(len(dedup_idx))
    missing_grid = expected_grid.difference(dedup_idx)
    missing_intervals = int(len(missing_grid))
    coverage_pct = round(
        ((expected_slots - missing_intervals) / expected_slots * 100.0) if expected_slots > 0 else 0.0,
        2,
    )
    missing_samples = [ts.isoformat() for ts in missing_grid[:20]]

    if missing_intervals > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="MISSING_HOURLY_INTERVALS",
                severity="warning",
                message=(
                    f"Detected {missing_intervals:,} missing hourly timestamp interval(s) "
                    f"out of {expected_slots:,} expected slots ({coverage_pct:.2f}% coverage). "
                    "Missing hours are preserved as NULL and never interpolated."
                ),
            )
        )

    return _PreparedTemporalSeries(
        timestamps=sorted_idx,
        values=sorted_vals,
        dedup_index=dedup_idx,
        dedup_values=dedup_vals,
        total_rows=total_rows,
        valid_value_count=valid_val_count,
        missing_value_count=missing_val_count,
        missing_value_pct=missing_val_pct,
        invalid_timestamp_count=invalid_ts_count,
        duplicate_timestamp_count=dup_count,
        is_monotonic_increasing=is_mono,
        expected_hourly_slots=expected_slots,
        observed_unique_timestamps=observed_unique,
        missing_hourly_intervals=missing_intervals,
        hourly_coverage_pct=coverage_pct,
        coverage_start=start_ts.isoformat(),
        coverage_end=end_ts.isoformat(),
        missing_interval_samples=missing_samples,
        timezone=timezone,
        diagnostics=diagnostics,
    )


def _load_temporal_scope_frame(
    scope: str | DatasetScope,
    variable: str,
    *,
    root: Path | None = None,
) -> tuple[pd.DataFrame, str, str, str | None, DatasetProvenance]:
    """Load an allowlisted temporal scope from DuckDB, rejecting non-temporal scopes."""
    spec = get_scope_spec(scope)
    if spec.timestamp_col is None:
        raise UnsupportedScopeError(
            f"Scope '{spec.scope.value}' is static spatial data without timestamps; "
            "temporal analysis supports pilot_jan_2025, full_year_2024, and cams_jan_2025."
        )

    if spec.is_long_format:
        loaded = load_scope_dataset(spec.scope, parameter=variable, root=root)
        if loaded.df.empty:
            raise InvalidColumnError(
                f"Parameter '{variable}' not found in scope '{spec.scope.value}'."
            )
        frame = loaded.df[[spec.timestamp_col, "value"]].rename(columns={"value": variable})
        unit = loaded.provenance.units.get(variable)
        return frame, spec.timestamp_col, variable, unit, loaded.provenance

    loaded = load_scope_dataset(spec.scope, columns=[spec.timestamp_col, variable], root=root)
    unit = loaded.provenance.units.get(variable)
    return loaded.df, spec.timestamp_col, variable, unit, loaded.provenance


# ---------------------------------------------------------------------------
# 1. Temporal Data Quality & Cadence Audit
# ---------------------------------------------------------------------------


def audit_temporal_quality_from_frame(
    df: pd.DataFrame,
    timestamp_col: str,
    variable: str,
    *,
    provenance: DatasetProvenance,
    timezone: str = DEFAULT_TIMEZONE,
) -> TemporalQualityReport:
    """Audit timestamp ordering, duplicates, missing hourly intervals, and value missingness."""
    prep = _prepare_temporal_frame(df, timestamp_col, variable, timezone=timezone)
    return TemporalQualityReport(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        variable=variable,
        timezone=prep.timezone,
        total_rows=prep.total_rows,
        valid_value_count=prep.valid_value_count,
        missing_value_count=prep.missing_value_count,
        missing_value_pct=prep.missing_value_pct,
        invalid_timestamp_count=prep.invalid_timestamp_count,
        duplicate_timestamp_count=prep.duplicate_timestamp_count,
        is_monotonic_increasing=prep.is_monotonic_increasing,
        expected_hourly_slots=prep.expected_hourly_slots,
        observed_unique_timestamps=prep.observed_unique_timestamps,
        missing_hourly_intervals=prep.missing_hourly_intervals,
        hourly_coverage_pct=prep.hourly_coverage_pct,
        temporal_coverage_start=prep.coverage_start,
        temporal_coverage_end=prep.coverage_end,
        missing_interval_samples=prep.missing_interval_samples,
        diagnostics=prep.diagnostics,
    )


def audit_temporal_quality(
    scope: str | DatasetScope,
    variable: str,
    *,
    timezone: str = DEFAULT_TIMEZONE,
    root: Path | None = None,
) -> TemporalQualityReport:
    """Audit temporal integrity for a warehouse scope variable."""
    frame, ts_col, var, _, prov = _load_temporal_scope_frame(scope, variable, root=root)
    return audit_temporal_quality_from_frame(frame, ts_col, var, provenance=prov, timezone=timezone)


# ---------------------------------------------------------------------------
# 2. Hourly & Diurnal Analysis
# ---------------------------------------------------------------------------


def compute_diurnal_profile_from_frame(
    df: pd.DataFrame,
    timestamp_col: str,
    variable: str,
    *,
    provenance: DatasetProvenance,
    unit: str | None = None,
    timezone: str = DEFAULT_TIMEZONE,
) -> DiurnalProfileResult:
    """Compute 24-hour diurnal cycle statistics (0..23 local time) with incomplete-day tracking."""
    prep = _prepare_temporal_frame(df, timestamp_col, variable, timezone=timezone)
    diagnostics = list(prep.diagnostics)

    if prep.dedup_index.empty or prep.valid_value_count == 0:
        return DiurnalProfileResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            timezone=prep.timezone,
            sample_count=0,
            missing_count=prep.missing_value_count,
            missing_pct=prep.missing_value_pct,
            temporal_coverage_start=prep.coverage_start,
            temporal_coverage_end=prep.coverage_end,
            bins=[],
            incomplete_days_count=0,
            diagnostics=diagnostics,
        )

    start_day = prep.dedup_index.min().normalize()
    end_day = prep.dedup_index.max().normalize()
    all_days = pd.date_range(start=start_day, end=end_day, freq="D", tz=timezone)
    expected_days = int(len(all_days))

    # Count incomplete days (fewer than 24 valid finite observations)
    finite_mask = np.isfinite(prep.dedup_values)
    valid_ts = prep.dedup_index[finite_mask]
    valid_vals = prep.dedup_values[finite_mask]
    day_counts = pd.Series(valid_vals, index=valid_ts).groupby(valid_ts.normalize()).count()
    incomplete_days = int(sum(int(day_counts.get(day, 0)) < 24 for day in all_days))
    if incomplete_days > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="INCOMPLETE_DAYS_IN_DIURNAL",
                severity="info",
                message=(
                    f"{incomplete_days:,} of {expected_days:,} calendar day(s) have fewer than "
                    "24 valid hourly observations; hourly averages use available observations only."
                ),
            )
        )

    if is_constant_series(valid_vals):
        diagnostics.append(
            DiagnosticMessage(
                code="CONSTANT_SERIES",
                severity="info",
                message=f"Variable '{variable}' is constant across valid observations; diurnal amplitude is 0.",
            )
        )

    hours = valid_ts.hour
    bins: list[HourlyProfileBin] = []
    best_hour: int | None = None
    best_mean: float | None = None
    worst_hour: int | None = None
    worst_mean: float | None = None

    for h in range(24):
        h_vals = valid_vals[hours == h]
        n_h = int(h_vals.size)
        miss_h = max(0, expected_days - n_h)
        if n_h == 0:
            bins.append(
                HourlyProfileBin(
                    hour=h,
                    valid_count=0,
                    expected_days=expected_days,
                    missing_count=miss_h,
                )
            )
            continue

        mean_h = safe_float(float(np.mean(h_vals)))
        median_h = safe_float(float(np.median(h_vals)))
        min_h = safe_float(float(np.min(h_vals)))
        max_h = safe_float(float(np.max(h_vals)))
        std_h = safe_float(float(np.std(h_vals, ddof=1))) if n_h >= 2 else None
        p10_h, p90_h = np.percentile(h_vals, [10.0, 90.0])

        bins.append(
            HourlyProfileBin(
                hour=h,
                valid_count=n_h,
                expected_days=expected_days,
                missing_count=miss_h,
                mean=mean_h,
                median=median_h,
                min=min_h,
                max=max_h,
                std=std_h,
                p10=safe_float(float(p10_h)),
                p90=safe_float(float(p90_h)),
            )
        )
        if mean_h is not None:
            if best_mean is None or mean_h > best_mean:
                best_mean = mean_h
                best_hour = h
            if worst_mean is None or mean_h < worst_mean:
                worst_mean = mean_h
                worst_hour = h

    amplitude = (
        safe_float(best_mean - worst_mean)
        if best_mean is not None and worst_mean is not None
        else None
    )

    return DiurnalProfileResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        variable=variable,
        unit=unit,
        timezone=prep.timezone,
        sample_count=prep.valid_value_count,
        missing_count=prep.missing_value_count + prep.missing_hourly_intervals,
        missing_pct=round(
            (
                (prep.missing_value_count + prep.missing_hourly_intervals)
                / max(1, prep.expected_hourly_slots)
                * 100.0
            ),
            2,
        ),
        temporal_coverage_start=prep.coverage_start,
        temporal_coverage_end=prep.coverage_end,
        bins=bins,
        peak_hour=best_hour,
        peak_mean=best_mean,
        trough_hour=worst_hour,
        trough_mean=worst_mean,
        diurnal_amplitude=amplitude,
        incomplete_days_count=incomplete_days,
        diagnostics=diagnostics,
    )


def compute_diurnal_profile(
    scope: str | DatasetScope,
    variable: str,
    *,
    timezone: str = DEFAULT_TIMEZONE,
    root: Path | None = None,
) -> DiurnalProfileResult:
    """Compute 24-hour diurnal cycle profile for a warehouse scope variable."""
    frame, ts_col, var, unit, prov = _load_temporal_scope_frame(scope, variable, root=root)
    return compute_diurnal_profile_from_frame(
        frame, ts_col, var, provenance=prov, unit=unit, timezone=timezone
    )


# ---------------------------------------------------------------------------
# 3. Daily Aggregation
# ---------------------------------------------------------------------------


def compute_daily_aggregation_from_frame(
    df: pd.DataFrame,
    timestamp_col: str,
    variable: str,
    *,
    provenance: DatasetProvenance,
    unit: str | None = None,
    timezone: str = DEFAULT_TIMEZONE,
) -> DailyAggregationResult:
    """Aggregate hourly observations by local calendar day without silent interpolation."""
    prep = _prepare_temporal_frame(df, timestamp_col, variable, timezone=timezone)
    diagnostics = list(prep.diagnostics)

    if prep.dedup_index.empty:
        return DailyAggregationResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            timezone=prep.timezone,
            sample_count=0,
            missing_count=prep.missing_value_count,
            missing_pct=prep.missing_value_pct,
            temporal_coverage_start=prep.coverage_start,
            temporal_coverage_end=prep.coverage_end,
            total_days=0,
            complete_days=0,
            incomplete_days=0,
            rows=[],
            diagnostics=diagnostics,
        )

    start_day = prep.dedup_index.min().normalize()
    end_day = prep.dedup_index.max().normalize()
    all_days = pd.date_range(start=start_day, end=end_day, freq="D", tz=timezone)

    finite_mask = np.isfinite(prep.dedup_values)
    valid_series = pd.Series(prep.dedup_values[finite_mask], index=prep.dedup_index[finite_mask])
    grouped = {day: grp.to_numpy(dtype=np.float64) for day, grp in valid_series.groupby(valid_series.index.normalize())}

    rows: list[DailyAggregateRow] = []
    complete_days = 0
    incomplete_days = 0

    for day in all_days:
        vals = grouped.get(day, np.array([], dtype=np.float64))
        n_d = int(vals.size)
        missing_h = max(0, 24 - n_d)
        is_comp = n_d == 24
        if is_comp:
            complete_days += 1
        else:
            incomplete_days += 1

        rows.append(
            DailyAggregateRow(
                date=day.strftime("%Y-%m-%d"),
                expected_hours=24,
                valid_count=n_d,
                missing_hours=missing_h,
                missing_pct=round(missing_h / 24.0 * 100.0, 2),
                is_complete=is_comp,
                mean=safe_float(float(np.mean(vals))) if n_d >= 1 else None,
                median=safe_float(float(np.median(vals))) if n_d >= 1 else None,
                min=safe_float(float(np.min(vals))) if n_d >= 1 else None,
                max=safe_float(float(np.max(vals))) if n_d >= 1 else None,
                std=safe_float(float(np.std(vals, ddof=1))) if n_d >= 2 else None,
                sum_value=safe_float(float(np.sum(vals))) if n_d >= 1 else None,
            )
        )

    if incomplete_days > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="INCOMPLETE_DAYS_DETECTED",
                severity="warning",
                message=(
                    f"{incomplete_days:,} of {len(all_days):,} calendar day(s) have missing hourly "
                    "observations; no missing values were interpolated."
                ),
            )
        )

    total_expected = len(all_days) * 24
    total_missing = max(0, total_expected - prep.valid_value_count)
    return DailyAggregationResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        variable=variable,
        unit=unit,
        timezone=prep.timezone,
        sample_count=prep.valid_value_count,
        missing_count=total_missing,
        missing_pct=round(total_missing / max(1, total_expected) * 100.0, 2),
        temporal_coverage_start=prep.coverage_start,
        temporal_coverage_end=prep.coverage_end,
        total_days=len(all_days),
        complete_days=complete_days,
        incomplete_days=incomplete_days,
        rows=rows,
        diagnostics=diagnostics,
    )


def compute_daily_aggregation(
    scope: str | DatasetScope,
    variable: str,
    *,
    timezone: str = DEFAULT_TIMEZONE,
    root: Path | None = None,
) -> DailyAggregationResult:
    """Compute daily aggregations for a warehouse scope variable."""
    frame, ts_col, var, unit, prov = _load_temporal_scope_frame(scope, variable, root=root)
    return compute_daily_aggregation_from_frame(
        frame, ts_col, var, provenance=prov, unit=unit, timezone=timezone
    )


# ---------------------------------------------------------------------------
# 4. Monthly Aggregation (Leap-Year Aware)
# ---------------------------------------------------------------------------


def _iter_year_months(start_ts: pd.Timestamp, end_ts: pd.Timestamp) -> list[tuple[int, int]]:
    months: list[tuple[int, int]] = []
    y, m = int(start_ts.year), int(start_ts.month)
    end_y, end_m = int(end_ts.year), int(end_ts.month)
    while (y, m) <= (end_y, end_m):
        months.append((y, m))
        if m == 12:
            y += 1
            m = 1
        else:
            m += 1
    return months


def compute_monthly_aggregation_from_frame(
    df: pd.DataFrame,
    timestamp_col: str,
    variable: str,
    *,
    provenance: DatasetProvenance,
    unit: str | None = None,
    timezone: str = DEFAULT_TIMEZONE,
) -> MonthlyAggregationResult:
    """Aggregate hourly observations by local calendar month with leap-year completeness checks."""
    prep = _prepare_temporal_frame(df, timestamp_col, variable, timezone=timezone)
    diagnostics = list(prep.diagnostics)

    if prep.dedup_index.empty:
        return MonthlyAggregationResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            timezone=prep.timezone,
            sample_count=0,
            missing_count=prep.missing_value_count,
            missing_pct=prep.missing_value_pct,
            temporal_coverage_start=prep.coverage_start,
            temporal_coverage_end=prep.coverage_end,
            total_months=0,
            complete_months=0,
            incomplete_months=0,
            rows=[],
            diagnostics=diagnostics,
        )

    ym_list = _iter_year_months(prep.dedup_index.min(), prep.dedup_index.max())
    finite_mask = np.isfinite(prep.dedup_values)
    valid_ts = prep.dedup_index[finite_mask]
    valid_vals = prep.dedup_values[finite_mask]

    rows: list[MonthlyAggregateRow] = []
    complete_months = 0
    incomplete_months = 0
    total_expected = 0
    prev_mean: float | None = None
    valid_monthly_means: list[float] = []

    for y, m in ym_list:
        days_in_m = calendar.monthrange(y, m)[1]
        exp_hours = days_in_m * 24
        total_expected += exp_hours
        is_leap_feb = m == 2 and days_in_m == 29

        mask = (valid_ts.year == y) & (valid_ts.month == m)
        vals = valid_vals[mask]
        n_m = int(vals.size)
        miss_m = max(0, exp_hours - n_m)
        is_comp = n_m == exp_hours
        if is_comp:
            complete_months += 1
        else:
            incomplete_months += 1

        mean_m = safe_float(float(np.mean(vals))) if n_m >= 1 else None
        mom_change = (
            safe_float(mean_m - prev_mean)
            if mean_m is not None and prev_mean is not None
            else None
        )
        if mean_m is not None:
            valid_monthly_means.append(mean_m)
        prev_mean = mean_m

        rows.append(
            MonthlyAggregateRow(
                year=y,
                month=m,
                year_month=f"{y:04d}-{m:02d}",
                days_in_month=days_in_m,
                is_leap_february=is_leap_feb,
                expected_hours=exp_hours,
                valid_count=n_m,
                missing_hours=miss_m,
                missing_pct=round(miss_m / exp_hours * 100.0, 2),
                is_complete=is_comp,
                mean=mean_m,
                median=safe_float(float(np.median(vals))) if n_m >= 1 else None,
                min=safe_float(float(np.min(vals))) if n_m >= 1 else None,
                max=safe_float(float(np.max(vals))) if n_m >= 1 else None,
                std=safe_float(float(np.std(vals, ddof=1))) if n_m >= 2 else None,
                sum_value=safe_float(float(np.sum(vals))) if n_m >= 1 else None,
                mom_mean_change=mom_change,
            )
        )

    if incomplete_months > 0:
        diagnostics.append(
            DiagnosticMessage(
                code="INCOMPLETE_MONTHS_DETECTED",
                severity="warning",
                message=(
                    f"{incomplete_months} of {len(ym_list)} calendar month(s) have incomplete "
                    "hourly coverage relative to full calendar-month hours."
                ),
            )
        )

    mom_std = (
        safe_float(float(np.std(valid_monthly_means, ddof=1)))
        if len(valid_monthly_means) >= 2
        else None
    )
    total_missing = max(0, total_expected - prep.valid_value_count)

    return MonthlyAggregationResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        variable=variable,
        unit=unit,
        timezone=prep.timezone,
        sample_count=prep.valid_value_count,
        missing_count=total_missing,
        missing_pct=round(total_missing / max(1, total_expected) * 100.0, 2),
        temporal_coverage_start=prep.coverage_start,
        temporal_coverage_end=prep.coverage_end,
        total_months=len(ym_list),
        complete_months=complete_months,
        incomplete_months=incomplete_months,
        month_to_month_mean_std=mom_std,
        rows=rows,
        diagnostics=diagnostics,
    )


def compute_monthly_aggregation(
    scope: str | DatasetScope,
    variable: str,
    *,
    timezone: str = DEFAULT_TIMEZONE,
    root: Path | None = None,
) -> MonthlyAggregationResult:
    """Compute leap-year-aware monthly aggregations for a warehouse scope variable."""
    frame, ts_col, var, unit, prov = _load_temporal_scope_frame(scope, variable, root=root)
    return compute_monthly_aggregation_from_frame(
        frame, ts_col, var, provenance=prov, unit=unit, timezone=timezone
    )


# ---------------------------------------------------------------------------
# 5. Seasonal Comparisons (Kolkata IMD Seasons; Strictly Guarded for Pilots)
# ---------------------------------------------------------------------------


def classify_kolkata_season(month: int) -> str:
    """Classify calendar month (1..12) into Kolkata's IMD meteorological seasons."""
    if month not in MONTH_TO_SEASON:
        raise ValueError(f"Month must be between 1 and 12; got {month}.")
    return MONTH_TO_SEASON[month]


def compute_seasonal_comparison_from_frame(
    df: pd.DataFrame,
    timestamp_col: str,
    variable: str,
    *,
    provenance: DatasetProvenance,
    unit: str | None = None,
    timezone: str = DEFAULT_TIMEZONE,
) -> SeasonalComparisonResult:
    """Compare Kolkata meteorological seasons; strictly suppressed on single-month pilots."""
    prep = _prepare_temporal_frame(df, timestamp_col, variable, timezone=timezone)
    diagnostics = list(prep.diagnostics)

    # Hard scope guard: never claim seasonal patterns from January 2025 pilots
    if provenance.dataset_scope in SINGLE_MONTH_SCOPES:
        reason = (
            f"Seasonal comparisons are suppressed for '{provenance.dataset_scope.value}' because "
            "it covers January 2025 only (~30–31 days). Use 'full_year_2024' for valid Kolkata seasonal comparisons."
        )
        diagnostics.append(
            DiagnosticMessage(
                code="SEASONAL_ANALYSIS_SUPPRESSED",
                severity="warning",
                message=reason,
            )
        )
        return SeasonalComparisonResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            timezone=prep.timezone,
            supported=False,
            suppression_reason=reason,
            sample_count=prep.valid_value_count,
            missing_count=prep.missing_value_count,
            missing_pct=prep.missing_value_pct,
            temporal_coverage_start=prep.coverage_start,
            temporal_coverage_end=prep.coverage_end,
            seasons=[],
            diagnostics=diagnostics,
        )

    if prep.dedup_index.empty or prep.valid_value_count == 0:
        reason = "Dataset has no valid observations for seasonal comparison."
        diagnostics.append(
            DiagnosticMessage(code="SEASONAL_ANALYSIS_SUPPRESSED", severity="warning", message=reason)
        )
        return SeasonalComparisonResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            timezone=prep.timezone,
            supported=False,
            suppression_reason=reason,
            sample_count=0,
            missing_count=prep.missing_value_count,
            missing_pct=prep.missing_value_pct,
            temporal_coverage_start=prep.coverage_start,
            temporal_coverage_end=prep.coverage_end,
            seasons=[],
            diagnostics=diagnostics,
        )

    finite_mask = np.isfinite(prep.dedup_values)
    valid_ts = prep.dedup_index[finite_mask]
    valid_vals = prep.dedup_values[finite_mask]

    span_days = (prep.dedup_index.max() - prep.dedup_index.min()).total_seconds() / 86400.0
    observed_seasons = {MONTH_TO_SEASON[int(m)] for m in valid_ts.month.unique()}
    if span_days < 60.0 or len(observed_seasons) < 2:
        reason = (
            f"Temporal span ({span_days:.1f} days, {len(observed_seasons)} season(s) observed) "
            "is insufficient for seasonal comparison (requires >= 60 days and >= 2 seasons)."
        )
        diagnostics.append(
            DiagnosticMessage(code="SEASONAL_ANALYSIS_SUPPRESSED", severity="warning", message=reason)
        )
        return SeasonalComparisonResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            timezone=prep.timezone,
            supported=False,
            suppression_reason=reason,
            sample_count=prep.valid_value_count,
            missing_count=prep.missing_value_count,
            missing_pct=prep.missing_value_pct,
            temporal_coverage_start=prep.coverage_start,
            temporal_coverage_end=prep.coverage_end,
            seasons=[],
            diagnostics=diagnostics,
        )

    # Calculate expected calendar hours per season across spanned calendar months
    spanned_yms = _iter_year_months(prep.dedup_index.min(), prep.dedup_index.max())
    season_expected: dict[str, int] = {name: 0 for name, _ in KOLKATA_SEASONS}
    for y, m in spanned_yms:
        s_name = MONTH_TO_SEASON[m]
        season_expected[s_name] += calendar.monthrange(y, m)[1] * 24

    season_rows: list[SeasonSummaryRow] = []
    kw_groups: list[np.ndarray] = []
    highest_season: str | None = None
    highest_mean: float | None = None
    lowest_season: str | None = None
    lowest_mean: float | None = None

    for s_name, s_months in KOLKATA_SEASONS:
        s_mask = np.isin(valid_ts.month, s_months)
        s_vals = valid_vals[s_mask]
        n_s = int(s_vals.size)
        exp_s = season_expected[s_name]
        miss_s = max(0, exp_s - n_s)
        miss_pct = round(miss_s / exp_s * 100.0, 2) if exp_s > 0 else 0.0

        mean_s = safe_float(float(np.mean(s_vals))) if n_s >= 1 else None
        median_s = safe_float(float(np.median(s_vals))) if n_s >= 1 else None
        std_s = safe_float(float(np.std(s_vals, ddof=1))) if n_s >= 2 else None
        min_s = safe_float(float(np.min(s_vals))) if n_s >= 1 else None
        max_s = safe_float(float(np.max(s_vals))) if n_s >= 1 else None
        ci_lo, ci_hi = _t_confidence_interval(s_vals)

        if n_s >= 1:
            kw_groups.append(s_vals)
        if mean_s is not None:
            if highest_mean is None or mean_s > highest_mean:
                highest_mean = mean_s
                highest_season = s_name
            if lowest_mean is None or mean_s < lowest_mean:
                lowest_mean = mean_s
                lowest_season = s_name

        season_rows.append(
            SeasonSummaryRow(
                season=s_name,
                months=list(s_months),
                expected_hours=exp_s,
                valid_count=n_s,
                missing_hours=miss_s,
                missing_pct=miss_pct,
                mean=mean_s,
                median=median_s,
                std=std_s,
                min=min_s,
                max=max_s,
                ci_95_low=ci_lo,
                ci_95_high=ci_hi,
            )
        )

    kw_h: float | None = None
    kw_p: float | None = None
    if len(kw_groups) >= 2 and not is_constant_series(valid_vals):
        kw = stats.kruskal(*kw_groups)
        kw_h = safe_float(float(kw.statistic))
        kw_p = safe_float(float(kw.pvalue), digits=8)

    diagnostics.append(
        DiagnosticMessage(
            code="TEMPORAL_AUTOCORRELATION_CAVEAT",
            severity="warning",
            message=(
                "Hourly observations within each season are temporally autocorrelated (non-i.i.d.); "
                "seasonal 95% confidence intervals and Kruskal-Wallis p-values are exploratory indicators only."
            ),
        )
    )
    diagnostics.append(
        DiagnosticMessage(
            code="SINGLE_YEAR_SEASONAL_SCOPE",
            severity="info",
            message=(
                "Seasonal comparison reflects the observed calendar period only (e.g., leap year 2024) "
                "and does not establish multi-year climatological normals or climate trends."
            ),
        )
    )

    total_exp = sum(season_expected.values())
    total_miss = max(0, total_exp - prep.valid_value_count)
    seasonal_range = (
        safe_float(highest_mean - lowest_mean)
        if highest_mean is not None and lowest_mean is not None
        else None
    )

    return SeasonalComparisonResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        variable=variable,
        unit=unit,
        timezone=prep.timezone,
        supported=True,
        suppression_reason=None,
        sample_count=prep.valid_value_count,
        missing_count=total_miss,
        missing_pct=round(total_miss / max(1, total_exp) * 100.0, 2),
        temporal_coverage_start=prep.coverage_start,
        temporal_coverage_end=prep.coverage_end,
        seasons=season_rows,
        kruskal_wallis_h=kw_h,
        kruskal_wallis_p=kw_p,
        highest_mean_season=highest_season,
        lowest_mean_season=lowest_season,
        seasonal_range=seasonal_range,
        diagnostics=diagnostics,
    )


def compute_seasonal_comparison(
    scope: str | DatasetScope,
    variable: str,
    *,
    timezone: str = DEFAULT_TIMEZONE,
    root: Path | None = None,
) -> SeasonalComparisonResult:
    """Compare Kolkata meteorological seasons for a warehouse scope variable."""
    frame, ts_col, var, unit, prov = _load_temporal_scope_frame(scope, variable, root=root)
    return compute_seasonal_comparison_from_frame(
        frame, ts_col, var, provenance=prov, unit=unit, timezone=timezone
    )


# ---------------------------------------------------------------------------
# 6. Gap-Aware Autocorrelation Analysis (Lags 1..48)
# ---------------------------------------------------------------------------


def compute_acf_from_frame(
    df: pd.DataFrame,
    timestamp_col: str,
    variable: str,
    *,
    provenance: DatasetProvenance,
    unit: str | None = None,
    max_lag: int = 48,
    timezone: str = DEFAULT_TIMEZONE,
) -> AcfResult:
    """Compute gap-aware hourly ACF (lags 1..max_lag) preserving missing hours as NaN."""
    if max_lag < 1:
        raise ValueError("max_lag must be >= 1.")

    prep = _prepare_temporal_frame(df, timestamp_col, variable, timezone=timezone)
    diagnostics = list(prep.diagnostics)

    base_caveat = (
        "Autocorrelation quantifies temporal persistence/dependence across exact hourly lags "
        "and does not imply causation. Missing hours are aligned on an exact 1-hour grid as NaN "
        "so observations separated by gaps are never treated as consecutive hours."
    )

    if prep.dedup_index.empty or prep.valid_value_count < 4:
        diagnostics.append(
            DiagnosticMessage(
                code="INSUFFICIENT_SAMPLES_FOR_ACF",
                severity="warning",
                message=(
                    f"ACF requires at least 4 valid observations; found {prep.valid_value_count}."
                ),
            )
        )
        return AcfResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            timezone=prep.timezone,
            sample_count=prep.valid_value_count,
            missing_count=prep.missing_value_count + prep.missing_hourly_intervals,
            missing_pct=round(
                (prep.missing_value_count + prep.missing_hourly_intervals)
                / max(1, prep.expected_hourly_slots)
                * 100.0,
                2,
            ),
            temporal_coverage_start=prep.coverage_start,
            temporal_coverage_end=prep.coverage_end,
            max_lag=max_lag,
            lags=[],
            interpretation=f"Autocorrelation undefined due to insufficient samples. {base_caveat}",
            diagnostics=diagnostics,
        )

    finite_vals = prep.dedup_values[np.isfinite(prep.dedup_values)]
    if is_constant_series(finite_vals):
        diagnostics.append(
            DiagnosticMessage(
                code="CONSTANT_SERIES_FOR_ACF",
                severity="warning",
                message=f"Variable '{variable}' has zero variance; autocorrelation is undefined.",
            )
        )
        return AcfResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            timezone=prep.timezone,
            sample_count=prep.valid_value_count,
            missing_count=prep.missing_value_count + prep.missing_hourly_intervals,
            missing_pct=round(
                (prep.missing_value_count + prep.missing_hourly_intervals)
                / max(1, prep.expected_hourly_slots)
                * 100.0,
                2,
            ),
            temporal_coverage_start=prep.coverage_start,
            temporal_coverage_end=prep.coverage_end,
            max_lag=max_lag,
            lags=[AcfLagPoint(lag=k, label=f"{k}h", acf=None, pair_count=0) for k in range(1, max_lag + 1)],
            interpretation=f"Autocorrelation is undefined for a constant series. {base_caveat}",
            diagnostics=diagnostics,
        )

    # Reindex strictly onto exact 1-hour grid with NaN for missing hours (ZERO interpolation)
    hourly_grid = pd.date_range(
        start=prep.dedup_index.min(), end=prep.dedup_index.max(), freq="1h", tz=timezone
    )
    aligned = (
        pd.Series(prep.dedup_values, index=prep.dedup_index)
        .reindex(hourly_grid)
        .to_numpy(dtype=np.float64)
    )
    grid_len = int(aligned.size)

    lags: list[AcfLagPoint] = []
    strongest_lag: int | None = None
    strongest_acf: float | None = None
    lag_1_acf: float | None = None
    lag_24_acf: float | None = None

    for k in range(1, max_lag + 1):
        if k >= grid_len:
            lags.append(AcfLagPoint(lag=k, label=f"{k}h", acf=None, pair_count=0))
            continue

        x_t = aligned[:-k]
        x_tk = aligned[k:]
        valid_pair = np.isfinite(x_t) & np.isfinite(x_tk)
        pair_count = int(np.sum(valid_pair))

        if pair_count < 3:
            lags.append(AcfLagPoint(lag=k, label=f"{k}h", acf=None, pair_count=pair_count))
            continue

        a = x_t[valid_pair]
        b = x_tk[valid_pair]
        bound = safe_float(Z_95 / math.sqrt(pair_count), digits=6)
        if is_constant_series(a) or is_constant_series(b):
            acf_val: float | None = None
        else:
            acf_val = safe_float(float(stats.pearsonr(a, b).statistic), digits=6)

        lags.append(
            AcfLagPoint(
                lag=k,
                label=f"{k}h",
                acf=acf_val,
                pair_count=pair_count,
                ci_95_upper=bound,
                ci_95_lower=-bound if bound is not None else None,
            )
        )
        if k == 1:
            lag_1_acf = acf_val
        if k == 24:
            lag_24_acf = acf_val
        if acf_val is not None and (strongest_acf is None or abs(acf_val) > abs(strongest_acf)):
            strongest_acf = acf_val
            strongest_lag = k

    diagnostics.append(
        DiagnosticMessage(
            code="AUTOCORRELATION_DEPENDENCE_NOTE",
            severity="info",
            message=(
                "Confidence bounds use the white-noise approximation ±1.96/sqrt(n_pairs) per lag; "
                "high lag-1 or lag-24 ACF reflects temporal persistence and diurnal cycles, not causation."
            ),
        )
    )

    summary_bits: list[str] = []
    if lag_1_acf is not None:
        summary_bits.append(f"lag-1h ACF={lag_1_acf:.3f}")
    if lag_24_acf is not None:
        summary_bits.append(f"lag-24h ACF={lag_24_acf:.3f}")
    summary_text = ", ".join(summary_bits) if summary_bits else "no valid lag correlations"
    interpretation = f"Observed {summary_text}. {base_caveat}"

    return AcfResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        variable=variable,
        unit=unit,
        timezone=prep.timezone,
        sample_count=prep.valid_value_count,
        missing_count=prep.missing_value_count + prep.missing_hourly_intervals,
        missing_pct=round(
            (prep.missing_value_count + prep.missing_hourly_intervals)
            / max(1, prep.expected_hourly_slots)
            * 100.0,
            2,
        ),
        temporal_coverage_start=prep.coverage_start,
        temporal_coverage_end=prep.coverage_end,
        max_lag=max_lag,
        lags=lags,
        strongest_lag=strongest_lag,
        strongest_acf=strongest_acf,
        lag_1_acf=lag_1_acf,
        lag_24_acf=lag_24_acf,
        interpretation=interpretation,
        diagnostics=diagnostics,
    )


def compute_acf(
    scope: str | DatasetScope,
    variable: str,
    *,
    max_lag: int = 48,
    timezone: str = DEFAULT_TIMEZONE,
    root: Path | None = None,
) -> AcfResult:
    """Compute gap-aware hourly ACF (lags 1..max_lag) for a warehouse scope variable."""
    frame, ts_col, var, unit, prov = _load_temporal_scope_frame(scope, variable, root=root)
    return compute_acf_from_frame(
        frame, ts_col, var, provenance=prov, unit=unit, max_lag=max_lag, timezone=timezone
    )


# ---------------------------------------------------------------------------
# 7. Weekday vs. Weekend Comparison
# ---------------------------------------------------------------------------


def _build_group_stats(name: str, all_vals: np.ndarray) -> tuple[WeekdayWeekendGroupStats, np.ndarray]:
    finite = all_vals[np.isfinite(all_vals)]
    n = int(finite.size)
    miss = int(all_vals.size - n)
    mean_v = safe_float(float(np.mean(finite))) if n >= 1 else None
    med_v = safe_float(float(np.median(finite))) if n >= 1 else None
    std_v = safe_float(float(np.std(finite, ddof=1))) if n >= 2 else None
    ci_lo, ci_hi = _t_confidence_interval(finite)
    return (
        WeekdayWeekendGroupStats(
            group=name,
            valid_count=n,
            missing_count=miss,
            mean=mean_v,
            median=med_v,
            std=std_v,
            ci_95_low=ci_lo,
            ci_95_high=ci_hi,
        ),
        finite,
    )


def compute_weekday_weekend_from_frame(
    df: pd.DataFrame,
    timestamp_col: str,
    variable: str,
    *,
    provenance: DatasetProvenance,
    unit: str | None = None,
    timezone: str = DEFAULT_TIMEZONE,
) -> WeekdayWeekendResult:
    """Compare weekday (Mon–Fri) vs. weekend (Sat–Sun) distributions with Welch t, MW-U, and effect sizes."""
    prep = _prepare_temporal_frame(df, timestamp_col, variable, timezone=timezone)
    diagnostics = list(prep.diagnostics)

    if prep.dedup_index.empty:
        empty_wd = WeekdayWeekendGroupStats(group="weekday", valid_count=0, missing_count=0)
        empty_we = WeekdayWeekendGroupStats(group="weekend", valid_count=0, missing_count=0)
        return WeekdayWeekendResult(
            dataset_scope=provenance.dataset_scope,
            provenance=provenance,
            variable=variable,
            unit=unit,
            timezone=prep.timezone,
            sample_count=0,
            missing_count=0,
            missing_pct=0.0,
            weekday=empty_wd,
            weekend=empty_we,
            interpretation="Weekday vs. weekend comparison is undefined for an empty dataset.",
            diagnostics=diagnostics,
        )

    is_weekend = prep.dedup_index.day_of_week >= 5
    wd_stats, wd_vals = _build_group_stats("weekday", prep.dedup_values[~is_weekend])
    we_stats, we_vals = _build_group_stats("weekend", prep.dedup_values[is_weekend])

    mean_diff = (
        safe_float(we_stats.mean - wd_stats.mean)
        if we_stats.mean is not None and wd_stats.mean is not None
        else None
    )
    med_diff = (
        safe_float(we_stats.median - wd_stats.median)
        if we_stats.median is not None and wd_stats.median is not None
        else None
    )

    welch_t: float | None = None
    welch_p: float | None = None
    diff_ci_lo: float | None = None
    diff_ci_hi: float | None = None
    mw_u: float | None = None
    mw_p: float | None = None
    cohens_d: float | None = None
    rank_biserial_r: float | None = None

    n_wd = int(wd_vals.size)
    n_we = int(we_vals.size)

    if n_wd < 2 or n_we < 2:
        diagnostics.append(
            DiagnosticMessage(
                code="INSUFFICIENT_GROUP_SAMPLES",
                severity="warning",
                message=(
                    f"Weekday/weekend hypothesis tests require at least 2 observations per group "
                    f"(weekday n={n_wd}, weekend n={n_we})."
                ),
            )
        )
    else:
        # Mann-Whitney U (two-sided; weekend vs weekday)
        if is_constant_series(np.concatenate([wd_vals, we_vals])):
            diagnostics.append(
                DiagnosticMessage(
                    code="CONSTANT_SERIES",
                    severity="warning",
                    message=f"Variable '{variable}' is constant across weekdays and weekends; test statistics are undefined.",
                )
            )
        else:
            mw = stats.mannwhitneyu(we_vals, wd_vals, alternative="two-sided")
            mw_u = safe_float(float(mw.statistic), digits=4)
            mw_p = safe_float(float(mw.pvalue), digits=8)
            # Rank-biserial r in [-1, 1]: positive when weekend tends larger than weekday
            rank_biserial_r = safe_float((2.0 * float(mw.statistic)) / (n_we * n_wd) - 1.0, digits=6)

            var_wd = float(np.var(wd_vals, ddof=1))
            var_we = float(np.var(we_vals, ddof=1))
            se_sq = var_we / n_we + var_wd / n_wd
            if se_sq > 0.0:
                wt = stats.ttest_ind(we_vals, wd_vals, equal_var=False)
                welch_t = safe_float(float(wt.statistic), digits=6)
                welch_p = safe_float(float(wt.pvalue), digits=8)

                # Welch-Satterthwaite degrees of freedom for 95% CI on (weekend - weekday)
                num = se_sq**2
                den = ((var_we / n_we) ** 2) / (n_we - 1) + ((var_wd / n_wd) ** 2) / (n_wd - 1)
                df_w = num / den if den > 0 else float(n_we + n_wd - 2)
                t_crit = float(stats.t.ppf(0.975, df=df_w))
                se = math.sqrt(se_sq)
                assert mean_diff is not None
                diff_ci_lo = safe_float(mean_diff - t_crit * se)
                diff_ci_hi = safe_float(mean_diff + t_crit * se)

            # Cohen's d using average variance sqrt((s1^2 + s2^2)/2) appropriate for unequal-variance Welch comparison
            avg_var = 0.5 * (var_we + var_wd)
            if avg_var > 0.0 and mean_diff is not None:
                cohens_d = safe_float(mean_diff / math.sqrt(avg_var), digits=6)

    diagnostics.append(
        DiagnosticMessage(
            code="TEMPORAL_AUTOCORRELATION_CAVEAT",
            severity="warning",
            message=(
                "Hourly observations violate the i.i.d. assumption of Welch's t-test and Mann-Whitney U; "
                "treat p-values as exploratory indicators and prioritize physical effect sizes."
            ),
        )
    )
    diagnostics.append(
        DiagnosticMessage(
            code="STATISTICAL_VS_PRACTICAL_SIGNIFICANCE",
            severity="info",
            message=(
                "Statistical significance does not establish practical importance; with large hourly "
                "samples, negligible physical differences can yield small p-values."
            ),
        )
    )

    if mean_diff is not None and cohens_d is not None:
        abs_d = abs(cohens_d)
        mag = (
            "negligible"
            if abs_d < 0.2
            else "small"
            if abs_d < 0.5
            else "medium"
            if abs_d < 0.8
            else "large"
        )
        unit_str = f" {unit}" if unit else ""
        interpretation = (
            f"Weekend minus weekday mean difference is {mean_diff:+.4f}{unit_str} "
            f"({mag} standardized effect, Cohen's d={cohens_d:+.3f}; weekday n={n_wd:,}, weekend n={n_we:,}). "
            "Statistical significance does not imply practical importance or calendar causation."
        )
    else:
        interpretation = (
            "Weekday vs. weekend test statistics are undefined due to insufficient samples or zero variance."
        )

    return WeekdayWeekendResult(
        dataset_scope=provenance.dataset_scope,
        provenance=provenance,
        variable=variable,
        unit=unit,
        timezone=prep.timezone,
        sample_count=prep.valid_value_count,
        missing_count=prep.missing_value_count,
        missing_pct=prep.missing_value_pct,
        temporal_coverage_start=prep.coverage_start,
        temporal_coverage_end=prep.coverage_end,
        weekday=wd_stats,
        weekend=we_stats,
        mean_difference=mean_diff,
        median_difference=med_diff,
        diff_ci_95_low=diff_ci_lo,
        diff_ci_95_high=diff_ci_hi,
        welch_t_stat=welch_t,
        welch_p_value=welch_p,
        mann_whitney_u=mw_u,
        mann_whitney_p_value=mw_p,
        cohens_d=cohens_d,
        rank_biserial_r=rank_biserial_r,
        interpretation=interpretation,
        diagnostics=diagnostics,
    )


def compute_weekday_weekend(
    scope: str | DatasetScope,
    variable: str,
    *,
    timezone: str = DEFAULT_TIMEZONE,
    root: Path | None = None,
) -> WeekdayWeekendResult:
    """Compare weekday vs. weekend patterns for a warehouse scope variable."""
    frame, ts_col, var, unit, prov = _load_temporal_scope_frame(scope, variable, root=root)
    return compute_weekday_weekend_from_frame(
        frame, ts_col, var, provenance=prov, unit=unit, timezone=timezone
    )
