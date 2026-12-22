"""Read-only, thread-safe cached service layer exposing M2.2–M2.6 EDA capabilities."""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from app.schemas.eda import (
    EdaAnomalyResponse,
    EdaGeospatialResponse,
    EdaHypothesisTestsResponse,
    EdaMultivariateResponse,
    EdaOverviewResponse,
    EdaPaginationMeta,
    EdaScopeInfo,
    EdaTemporalResponse,
    HypothesisTestCard,
)
from urbanpulse.common.config import get_paths
from urbanpulse.eda import (
    DatasetScope,
    InvalidColumnError,
    UnsupportedScopeError,
    analyze_bivariate_frame,
    analyze_h3_grid,
    analyze_kolkata_wards,
    analyze_spatial_relationships,
    analyze_univariate_series,
    audit_spatial_dataset,
    audit_temporal_quality_from_frame,
    build_warehouse_quality_intelligence,
    compare_h3_resolutions,
    compute_acf_from_frame,
    compute_correlation_matrix_from_frame,
    compute_daily_aggregation_from_frame,
    compute_diurnal_profile_from_frame,
    compute_monthly_aggregation_from_frame,
    compute_morans_i,
    compute_pca_from_frame,
    compute_seasonal_comparison,
    compute_seasonal_comparison_from_frame,
    compute_vif_from_frame,
    compute_weekday_weekend,
    compute_weekday_weekend_from_frame,
    detect_anomalies,
    detect_anomalies_from_frame,
    get_scope_spec,
    list_supported_scopes,
    load_kolkata_wards_with_terrain,
    load_scope_dataset,
    load_wide_frame_for_scope,
)
from urbanpulse.eda.models import (
    BivariateAnalysisResult,
    DiagnosticMessage,
    UnivariateAnalysisResult,
    WarehouseQualityIntelligenceReport,
)
from urbanpulse.eda.temporal import _load_temporal_scope_frame

TEMPORAL_SCOPES = frozenset(
    {DatasetScope.PILOT_JAN_2025, DatasetScope.FULL_YEAR_2024, DatasetScope.CAMS_JAN_2025}
)
SPATIAL_SCOPES = frozenset({DatasetScope.WARDS, DatasetScope.H3_RES7, DatasetScope.H3_RES8})


class _BoundedEdaCache:
    """Thread-safe bounded LRU cache keyed by parameters + warehouse file fingerprint.

    Only caches successful responses; automatically invalidates if urbanpulse.duckdb changes.
    """

    def __init__(self, maxsize: int = 128) -> None:
        self._maxsize = maxsize
        self._store: OrderedDict[tuple[Any, ...], Any] = OrderedDict()
        self._lock = threading.RLock()
        self._hits = 0
        self._misses = 0

    def _warehouse_fingerprint(self, root: Path | None = None) -> tuple[int, int]:
        db_path = get_paths(root).warehouse_db
        if not db_path.exists():
            return (0, 0)
        st = db_path.stat()
        return (int(st.st_mtime_ns), int(st.st_size))

    def get_or_compute[T](
        self,
        key: tuple[Any, ...],
        compute_fn: Callable[[], T],
        *,
        root: Path | None = None,
    ) -> T:
        full_key = (self._warehouse_fingerprint(root), *key)
        with self._lock:
            if full_key in self._store:
                self._hits += 1
                self._store.move_to_end(full_key)
                cached: T = self._store[full_key]
                return cached
            self._misses += 1

        # Compute outside lock so concurrent distinct queries do not serialize unnecessarily
        result = compute_fn()

        with self._lock:
            self._store[full_key] = result
            self._store.move_to_end(full_key)
            while len(self._store) > self._maxsize:
                self._store.popitem(last=False)
        return result

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self._hits = 0
            self._misses = 0

    def stats(self, root: Path | None = None) -> dict[str, Any]:
        with self._lock:
            return {
                "size": len(self._store),
                "maxsize": self._maxsize,
                "hits": self._hits,
                "misses": self._misses,
                "warehouse_fingerprint": list(self._warehouse_fingerprint(root)),
            }


_EDA_CACHE = _BoundedEdaCache(maxsize=128)


def clear_eda_cache() -> None:
    """Clear the bounded read-only EDA cache (useful in tests or after data refresh)."""
    _EDA_CACHE.clear()


def get_eda_cache_stats(root: Path | None = None) -> dict[str, Any]:
    """Return current cache utilization and hit/miss counters."""
    return _EDA_CACHE.stats(root=root)


def _validate_iso_date_range(
    start_date: str | None,
    end_date: str | None,
) -> tuple[date | None, date | None]:
    parsed_start: date | None = None
    parsed_end: date | None = None
    if start_date is not None:
        try:
            parsed_start = date.fromisoformat(start_date)
        except ValueError as exc:
            raise ValueError(f"Invalid start_date '{start_date}'. Expected ISO YYYY-MM-DD.") from exc
    if end_date is not None:
        try:
            parsed_end = date.fromisoformat(end_date)
        except ValueError as exc:
            raise ValueError(f"Invalid end_date '{end_date}'. Expected ISO YYYY-MM-DD.") from exc
    if parsed_start and parsed_end and parsed_start > parsed_end:
        raise ValueError(f"start_date ({start_date}) must not be after end_date ({end_date}).")
    return parsed_start, parsed_end


def _filter_frame_by_local_dates(
    df: pd.DataFrame,
    timestamp_col: str,
    start_d: date | None,
    end_d: date | None,
) -> pd.DataFrame:
    if start_d is None and end_d is None:
        return df
    ts = pd.to_datetime(df[timestamp_col], errors="coerce")
    if getattr(ts.dt, "tz", None) is not None:
        ts_local = ts.dt.tz_convert("Asia/Kolkata")
    else:
        ts_local = ts
    local_dates = ts_local.dt.date
    mask = pd.Series(True, index=df.index)
    if start_d is not None:
        mask &= local_dates >= start_d
    if end_d is not None:
        mask &= local_dates <= end_d
    return df.loc[mask].reset_index(drop=True)


def get_eda_overview(
    weather_scope: str | DatasetScope = DatasetScope.PILOT_JAN_2025,
    *,
    root: Path | None = None,
) -> EdaOverviewResponse:
    spec = get_scope_spec(weather_scope)
    if spec.scope not in TEMPORAL_SCOPES:
        raise UnsupportedScopeError(
            f"weather_scope must be a temporal scope (pilot_jan_2025, full_year_2024, cams_jan_2025); got '{spec.scope.value}'."
        )

    def _compute() -> EdaOverviewResponse:
        scopes_info: list[EdaScopeInfo] = []
        for s in list_supported_scopes():
            loaded = load_scope_dataset(s, exclude_geometry=True, root=root)
            prov = loaded.provenance
            avail_vars = list(prov.available_variables)
            units = dict(prov.units)
            if s == DatasetScope.WARDS:
                for extra_var, extra_u in (
                    ("elevation_mean_m", "m"),
                    ("elevation_median_m", "m"),
                    ("slope_mean_deg", "°"),
                ):
                    if extra_var not in avail_vars:
                        avail_vars.append(extra_var)
                    units[extra_var] = extra_u

            scopes_info.append(
                EdaScopeInfo(
                    scope=s,
                    dataset_id=prov.dataset_id,
                    data_type=prov.data_type,
                    availability_status=prov.availability_status,
                    source=prov.source,
                    row_count=prov.row_count,
                    distinct_timestamps=prov.distinct_timestamps,
                    temporal_coverage_start=prov.temporal_coverage_start,
                    temporal_coverage_end=prov.temporal_coverage_end,
                    available_variables=avail_vars,
                    units=units,
                    supports_temporal=s in TEMPORAL_SCOPES,
                    supports_seasonal=s == DatasetScope.FULL_YEAR_2024,
                    supports_spatial=s in SPATIAL_SCOPES,
                    limitations=prov.limitations,
                    caveats=prov.caveats,
                )
            )

        unavailable_domains = [
            {
                "domain": "air_quality_ground_truth",
                "dataset_id": "air_quality_observations",
                "status": "PENDING_CREDENTIALS",
                "reason": "OPENAQ_API_KEY not configured; CAMS Jan 2025 is MODEL_PREDICTED only.",
            },
            {
                "domain": "osm_roads",
                "dataset_id": "kolkata_roads",
                "status": "UNAVAILABLE",
                "reason": "Overpass API unavailable during M1.3; H3 road_length_km remains NULL.",
            },
            {
                "domain": "osm_waterways",
                "dataset_id": "kolkata_waterways",
                "status": "UNAVAILABLE",
                "reason": "Overpass API unavailable during M1.3; H3 waterway_length_km remains NULL.",
            },
            {
                "domain": "ward_level_weather",
                "dataset_id": "none",
                "status": "UNAVAILABLE",
                "reason": "ERA5 weather covers a single ~25 km Central Kolkata grid cell, not individual wards.",
            },
        ]

        selected_var = "pm2_5" if spec.scope == DatasetScope.CAMS_JAN_2025 else "temperature_2m"
        u_highlight = get_univariate_analysis(spec.scope, selected_var, root=root)
        highlights: dict[str, Any] = {
            "selected_scope": spec.scope.value,
            "selected_variable": selected_var,
            "valid_count": u_highlight.descriptive.valid_count,
            "mean": u_highlight.descriptive.mean,
            "median": u_highlight.descriptive.median,
            "std": u_highlight.descriptive.std,
            "unit": u_highlight.unit,
            "provenance_data_type": u_highlight.provenance.data_type.value,
        }

        return EdaOverviewResponse(
            city_id="kolkata",
            selected_weather_scope=spec.scope,
            scopes=scopes_info,
            unavailable_domains=unavailable_domains,
            highlights=highlights,
            cache_stats=get_eda_cache_stats(root=root),
            diagnostics=[
                DiagnosticMessage(
                    code="SCOPE_SEPARATION_POLICY",
                    severity="info",
                    message=(
                        "pilot_jan_2025 (30d), full_year_2024 (366d), and cams_jan_2025 (MODEL_PREDICTED) "
                        "are strictly separated; never interpret CAMS model output as ground-truth OpenAQ sensors."
                    ),
                )
            ],
        )

    return _EDA_CACHE.get_or_compute(("overview", spec.scope.value), _compute, root=root)


def get_univariate_analysis(
    scope: str | DatasetScope,
    variable: str,
    *,
    bins: int = 20,
    kde_points: int = 100,
    start_date: str | None = None,
    end_date: str | None = None,
    root: Path | None = None,
) -> UnivariateAnalysisResult:
    spec = get_scope_spec(scope)
    start_d, end_d = _validate_iso_date_range(start_date, end_date)
    if (start_d or end_d) and spec.scope not in TEMPORAL_SCOPES:
        raise ValueError(f"Date filtering is only supported for temporal scopes, not '{spec.scope.value}'.")

    def _compute() -> UnivariateAnalysisResult:
        if spec.scope == DatasetScope.WARDS:
            gdf, prov = load_kolkata_wards_with_terrain(root=root)
            if variable not in gdf.columns:
                raise InvalidColumnError(f"Variable '{variable}' not found in scope 'wards'.")
            unit = {
                "area_km2": "km²",
                "elevation_mean_m": "m",
                "elevation_median_m": "m",
                "slope_mean_deg": "°",
            }.get(variable)
            return analyze_univariate_series(
                gdf[variable], variable=variable, provenance=prov, unit=unit, bins=bins, kde_points=kde_points
            )

        if spec.scope in TEMPORAL_SCOPES:
            frame, ts_col, var, unit, prov = _load_temporal_scope_frame(spec.scope, variable, root=root)
            filtered = _filter_frame_by_local_dates(frame, ts_col, start_d, end_d)
            return analyze_univariate_series(
                filtered[var], variable=var, provenance=prov, unit=unit, bins=bins, kde_points=kde_points
            )

        loaded = load_scope_dataset(spec.scope, exclude_geometry=True, root=root)
        if variable not in loaded.df.columns:
            raise InvalidColumnError(f"Variable '{variable}' not found in scope '{spec.scope.value}'.")
        return analyze_univariate_series(
            loaded.df[variable],
            variable=variable,
            provenance=loaded.provenance,
            unit=loaded.provenance.units.get(variable),
            bins=bins,
            kde_points=kde_points,
        )

    return _EDA_CACHE.get_or_compute(
        ("univariate", spec.scope.value, variable, bins, kde_points, start_date, end_date),
        _compute,
        root=root,
    )


def get_bivariate_analysis(
    scope: str | DatasetScope,
    x_variable: str,
    y_variable: str,
    *,
    max_points: int = 500,
    start_date: str | None = None,
    end_date: str | None = None,
    root: Path | None = None,
) -> BivariateAnalysisResult:
    spec = get_scope_spec(scope)
    start_d, end_d = _validate_iso_date_range(start_date, end_date)
    if (start_d or end_d) and spec.scope not in TEMPORAL_SCOPES:
        raise ValueError(f"Date filtering is only supported for temporal scopes, not '{spec.scope.value}'.")

    def _compute() -> BivariateAnalysisResult:
        if spec.scope == DatasetScope.WARDS:
            gdf, prov = load_kolkata_wards_with_terrain(root=root)
            units = {
                "area_km2": "km²",
                "elevation_mean_m": "m",
                "elevation_median_m": "m",
                "slope_mean_deg": "°",
            }
            return analyze_bivariate_frame(
                pd.DataFrame(gdf.drop(columns=[gdf.geometry.name])),
                x_variable,
                y_variable,
                provenance=prov,
                x_unit=units.get(x_variable),
                y_unit=units.get(y_variable),
                max_scatter_points=max_points,
                is_temporal_series=False,
            )

        if spec.scope in TEMPORAL_SCOPES and (start_d or end_d):
            if spec.is_long_format:
                loaded = load_scope_dataset(spec.scope, root=root)
                assert spec.timestamp_col is not None
                filt = _filter_frame_by_local_dates(loaded.df, spec.timestamp_col, start_d, end_d)
                piv = (
                    filt.pivot_table(
                        index="observed_at_utc", columns="parameter", values="value", aggfunc="first"
                    )
                    .sort_index()
                    .reset_index(drop=True)
                )
                piv.columns = [str(c) for c in piv.columns]
                wide_df = piv
                prov = loaded.provenance
            else:
                loaded = load_scope_dataset(spec.scope, root=root)
                assert spec.timestamp_col is not None
                wide_df = _filter_frame_by_local_dates(loaded.df, spec.timestamp_col, start_d, end_d)
                prov = loaded.provenance
            return analyze_bivariate_frame(
                wide_df,
                x_variable,
                y_variable,
                provenance=prov,
                x_unit=prov.units.get(x_variable),
                y_unit=prov.units.get(y_variable),
                max_scatter_points=max_points,
                is_temporal_series=True,
            )

        wide_df, prov, is_temporal = load_wide_frame_for_scope(spec.scope, root=root)
        return analyze_bivariate_frame(
            wide_df,
            x_variable,
            y_variable,
            provenance=prov,
            x_unit=prov.units.get(x_variable),
            y_unit=prov.units.get(y_variable),
            max_scatter_points=max_points,
            is_temporal_series=is_temporal,
        )

    return _EDA_CACHE.get_or_compute(
        ("bivariate", spec.scope.value, x_variable, y_variable, max_points, start_date, end_date),
        _compute,
        root=root,
    )


def get_multivariate_analysis(
    scope: str | DatasetScope,
    *,
    method: str = "pearson",
    variables: list[str] | None = None,
    include_vif: bool = True,
    include_pca: bool = True,
    max_scores: int = 300,
    root: Path | None = None,
) -> EdaMultivariateResponse:
    spec = get_scope_spec(scope)
    if method not in {"pearson", "spearman"}:
        raise ValueError("method must be 'pearson' or 'spearman'.")
    var_key = tuple(variables) if variables else None

    def _compute() -> EdaMultivariateResponse:
        if spec.scope == DatasetScope.WARDS:
            gdf, prov = load_kolkata_wards_with_terrain(root=root)
            wide_df = pd.DataFrame(gdf.drop(columns=[gdf.geometry.name]))
        else:
            wide_df, prov, _ = load_wide_frame_for_scope(spec.scope, root=root)

        corr = compute_correlation_matrix_from_frame(
            wide_df, provenance=prov, variables=variables, method=method
        )
        vif_res = (
            compute_vif_from_frame(wide_df, provenance=prov, variables=variables)
            if include_vif
            else None
        )
        pca_res = (
            compute_pca_from_frame(
                wide_df, provenance=prov, variables=variables, max_scores=max_scores
            )
            if include_pca
            else None
        )
        return EdaMultivariateResponse(
            dataset_scope=spec.scope,
            provenance=prov,
            correlation_matrix=corr,
            vif=vif_res,
            pca=pca_res,
        )

    return _EDA_CACHE.get_or_compute(
        ("multivariate", spec.scope.value, method, var_key, include_vif, include_pca, max_scores),
        _compute,
        root=root,
    )


def get_temporal_analysis(
    scope: str | DatasetScope,
    variable: str,
    *,
    granularity: str = "both",
    max_lag: int = 48,
    start_date: str | None = None,
    end_date: str | None = None,
    daily_offset: int = 0,
    daily_limit: int = 90,
    root: Path | None = None,
) -> EdaTemporalResponse:
    spec = get_scope_spec(scope)
    if spec.scope not in TEMPORAL_SCOPES:
        raise UnsupportedScopeError(
            f"Scope '{spec.scope.value}' is not temporal; use pilot_jan_2025, full_year_2024, or cams_jan_2025."
        )
    if granularity not in {"daily", "monthly", "both"}:
        raise ValueError("granularity must be 'daily', 'monthly', or 'both'.")
    start_d, end_d = _validate_iso_date_range(start_date, end_date)

    def _compute() -> EdaTemporalResponse:
        frame, ts_col, var, unit, prov = _load_temporal_scope_frame(spec.scope, variable, root=root)
        filtered = _filter_frame_by_local_dates(frame, ts_col, start_d, end_d)

        qual = audit_temporal_quality_from_frame(filtered, ts_col, var, provenance=prov)
        diurnal = compute_diurnal_profile_from_frame(filtered, ts_col, var, provenance=prov, unit=unit)
        seasonal = compute_seasonal_comparison_from_frame(filtered, ts_col, var, provenance=prov, unit=unit)
        acf = compute_acf_from_frame(filtered, ts_col, var, provenance=prov, unit=unit, max_lag=max_lag)
        ww = compute_weekday_weekend_from_frame(filtered, ts_col, var, provenance=prov, unit=unit)

        daily_res = None
        daily_pag = None
        if granularity in {"daily", "both"}:
            full_daily = compute_daily_aggregation_from_frame(
                filtered, ts_col, var, provenance=prov, unit=unit
            )
            total_days = len(full_daily.rows)
            sliced = full_daily.rows[daily_offset : daily_offset + daily_limit]
            daily_res = full_daily.model_copy(update={"rows": sliced})
            daily_pag = EdaPaginationMeta(
                offset=daily_offset, limit=daily_limit, total=total_days, returned=len(sliced)
            )

        monthly_res = (
            compute_monthly_aggregation_from_frame(filtered, ts_col, var, provenance=prov, unit=unit)
            if granularity in {"monthly", "both"}
            else None
        )

        return EdaTemporalResponse(
            dataset_scope=spec.scope,
            provenance=prov,
            variable=var,
            unit=unit,
            start_date=start_date,
            end_date=end_date,
            granularity=granularity,
            quality=qual,
            diurnal=diurnal,
            daily=daily_res,
            monthly=monthly_res,
            seasonal=seasonal,
            acf=acf,
            weekday_weekend=ww,
            daily_pagination=daily_pag,
        )

    return _EDA_CACHE.get_or_compute(
        (
            "temporal",
            spec.scope.value,
            variable,
            granularity,
            max_lag,
            start_date,
            end_date,
            daily_offset,
            daily_limit,
        ),
        _compute,
        root=root,
    )


def get_geospatial_analysis(
    *,
    level: str = "wards",
    metric: str = "elevation_mean_m",
    include_morans_i: bool = True,
    include_resolution_comparison: bool = False,
    permutations: int = 199,
    offset: int = 0,
    limit: int = 50,
    root: Path | None = None,
) -> EdaGeospatialResponse:
    level_to_scope = {
        "wards": DatasetScope.WARDS,
        "h3_res7": DatasetScope.H3_RES7,
        "h3_res8": DatasetScope.H3_RES8,
    }
    if level not in level_to_scope:
        raise ValueError("level must be one of: wards, h3_res7, h3_res8.")
    scope = level_to_scope[level]

    def _compute() -> EdaGeospatialResponse:
        validation = audit_spatial_dataset(scope, root=root)
        morans = (
            compute_morans_i(scope, metric, permutations=permutations, random_seed=42, root=root)
            if include_morans_i
            else None
        )
        relationships = analyze_spatial_relationships(scope, root=root)

        wards_sum = None
        h3_sum = None
        rec_pag = None
        if scope == DatasetScope.WARDS:
            full_wards = analyze_kolkata_wards(root=root)
            total_recs = len(full_wards.records)
            sliced_recs = full_wards.records[offset : offset + limit]
            wards_sum = full_wards.model_copy(update={"records": sliced_recs})
            rec_pag = EdaPaginationMeta(
                offset=offset, limit=limit, total=total_recs, returned=len(sliced_recs)
            )
        else:
            res_num = 7 if scope == DatasetScope.H3_RES7 else 8
            h3_sum = analyze_h3_grid(res_num, root=root)

        h3_comp = compare_h3_resolutions(root=root) if include_resolution_comparison else None
        return EdaGeospatialResponse(
            level=level,
            metric=metric,
            validation=validation,
            wards_summary=wards_sum,
            h3_summary=h3_sum,
            h3_comparison=h3_comp,
            morans_i=morans,
            relationships=relationships,
            records_pagination=rec_pag,
        )

    return _EDA_CACHE.get_or_compute(
        (
            "geospatial",
            level,
            metric,
            include_morans_i,
            include_resolution_comparison,
            permutations,
            offset,
            limit,
        ),
        _compute,
        root=root,
    )


def get_anomaly_analysis(
    scope: str | DatasetScope,
    variable: str,
    *,
    method_filter: str = "all",
    iqr_multiplier: float = 1.5,
    z_threshold: float = 3.0,
    mad_threshold: float = 3.5,
    min_consensus_methods: int = 2,
    start_date: str | None = None,
    end_date: str | None = None,
    offset: int = 0,
    limit: int = 50,
    root: Path | None = None,
) -> EdaAnomalyResponse:
    spec = get_scope_spec(scope)
    if method_filter not in {"all", "consensus", "tukey_iqr", "z_score", "modified_z_mad"}:
        raise ValueError("method_filter must be all, consensus, tukey_iqr, z_score, or modified_z_mad.")
    start_d, end_d = _validate_iso_date_range(start_date, end_date)
    if (start_d or end_d) and spec.scope not in TEMPORAL_SCOPES:
        raise ValueError(f"Date filtering is only supported for temporal scopes, not '{spec.scope.value}'.")

    def _compute() -> EdaAnomalyResponse:
        if spec.scope in TEMPORAL_SCOPES and (start_d or end_d):
            frame, ts_col, var, unit, prov = _load_temporal_scope_frame(spec.scope, variable, root=root)
            filtered = _filter_frame_by_local_dates(frame, ts_col, start_d, end_d)
            full_res = detect_anomalies_from_frame(
                filtered,
                var,
                provenance=prov,
                unit=unit,
                timestamp_col=ts_col,
                iqr_multiplier=iqr_multiplier,
                z_threshold=z_threshold,
                mad_threshold=mad_threshold,
                min_consensus_methods=min_consensus_methods,
                max_records=10_000,
            )
        else:
            full_res = detect_anomalies(
                spec.scope,
                variable,
                iqr_multiplier=iqr_multiplier,
                z_threshold=z_threshold,
                mad_threshold=mad_threshold,
                min_consensus_methods=min_consensus_methods,
                max_records=10_000,
                root=root,
            )

        if method_filter == "consensus":
            matched = [r for r in full_res.anomalies if r.is_consensus]
        elif method_filter in {"tukey_iqr", "z_score", "modified_z_mad"}:
            matched = [r for r in full_res.anomalies if method_filter in r.flagged_by_methods]
        else:
            matched = list(full_res.anomalies)

        total_matched = len(matched)
        sliced = matched[offset : offset + limit]
        paginated = full_res.model_copy(update={"anomalies": sliced})
        return EdaAnomalyResponse(
            method_filter=method_filter,
            pagination=EdaPaginationMeta(
                offset=offset, limit=limit, total=total_matched, returned=len(sliced)
            ),
            result=paginated,
        )

    return _EDA_CACHE.get_or_compute(
        (
            "anomalies",
            spec.scope.value,
            variable,
            method_filter,
            iqr_multiplier,
            z_threshold,
            mad_threshold,
            min_consensus_methods,
            start_date,
            end_date,
            offset,
            limit,
        ),
        _compute,
        root=root,
    )


def get_hypothesis_tests(
    weather_scope: str | DatasetScope = DatasetScope.FULL_YEAR_2024,
    *,
    root: Path | None = None,
) -> EdaHypothesisTestsResponse:
    spec = get_scope_spec(weather_scope)
    if spec.scope not in TEMPORAL_SCOPES:
        raise UnsupportedScopeError(
            f"weather_scope must be temporal (pilot_jan_2025, full_year_2024, cams_jan_2025); got '{spec.scope.value}'."
        )

    def _compute() -> EdaHypothesisTestsResponse:
        tests: list[HypothesisTestCard] = []

        # 1. Weekday vs Weekend check on selected scope primary variable
        primary_var = "pm2_5" if spec.scope == DatasetScope.CAMS_JAN_2025 else "temperature_2m"
        ww = compute_weekday_weekend(spec.scope, primary_var, root=root)
        tests.append(
            HypothesisTestCard(
                test_id=f"weekday_weekend_{spec.scope.value}_{primary_var}",
                title=f"Weekday vs. Weekend ({primary_var}, {spec.scope.value})",
                dataset_scope=spec.scope,
                provenance_data_type=ww.provenance.data_type,
                variable=primary_var,
                test_name="Welch's two-sample t-test & Mann-Whitney U",
                null_hypothesis=f"No difference in {primary_var} distribution between weekdays and weekends.",
                sample_sizes={"weekday": ww.weekday.valid_count, "weekend": ww.weekend.valid_count},
                statistic=ww.welch_t_stat,
                p_value=ww.welch_p_value,
                effect_size_name="cohens_d",
                effect_size=ww.cohens_d,
                supported=ww.welch_t_stat is not None,
                caveats=[d.message for d in ww.diagnostics],
                interpretation=ww.interpretation,
            )
        )

        # 2. Seasonal Kruskal-Wallis test (supported on full_year_2024, honestly suppressed on Jan 2025 pilots)
        seas = compute_seasonal_comparison(spec.scope, primary_var, root=root)
        tests.append(
            HypothesisTestCard(
                test_id=f"seasonal_kruskal_{spec.scope.value}_{primary_var}",
                title=f"Kolkata Seasonal Comparison ({primary_var}, {spec.scope.value})",
                dataset_scope=spec.scope,
                provenance_data_type=seas.provenance.data_type,
                variable=primary_var,
                test_name="Kruskal-Wallis H-test across IMD Kolkata seasons",
                null_hypothesis=f"Identical {primary_var} distributions across Winter, Pre-monsoon, Monsoon, and Post-monsoon.",
                sample_sizes={row.season: row.valid_count for row in seas.seasons},
                statistic=seas.kruskal_wallis_h,
                p_value=seas.kruskal_wallis_p,
                effect_size_name="seasonal_mean_range",
                effect_size=seas.seasonal_range,
                supported=seas.supported,
                suppression_reason=seas.suppression_reason,
                caveats=[d.message for d in seas.diagnostics],
                interpretation=(
                    f"Highest mean in {seas.highest_mean_season}, lowest in {seas.lowest_mean_season} "
                    f"(range {seas.seasonal_range} {seas.unit or ''})."
                    if seas.supported
                    else (seas.suppression_reason or "Seasonal comparison not supported for this scope.")
                ),
            )
        )

        # 3. CAMS PM2.5 Weekday vs Weekend (always tagged MODEL_PREDICTED)
        if spec.scope != DatasetScope.CAMS_JAN_2025:
            cams_ww = compute_weekday_weekend(DatasetScope.CAMS_JAN_2025, "pm2_5", root=root)
            tests.append(
                HypothesisTestCard(
                    test_id="weekday_weekend_cams_pm25",
                    title="Weekday vs. Weekend CAMS Modeled PM2.5 (Jan 2025)",
                    dataset_scope=DatasetScope.CAMS_JAN_2025,
                    provenance_data_type=cams_ww.provenance.data_type,
                    variable="pm2_5",
                    test_name="Welch's t-test & Mann-Whitney U (MODEL_PREDICTED CAMS)",
                    null_hypothesis="No difference in CAMS modeled PM2.5 between weekdays and weekends.",
                    sample_sizes={
                        "weekday": cams_ww.weekday.valid_count,
                        "weekend": cams_ww.weekend.valid_count,
                    },
                    statistic=cams_ww.welch_t_stat,
                    p_value=cams_ww.welch_p_value,
                    effect_size_name="cohens_d",
                    effect_size=cams_ww.cohens_d,
                    supported=cams_ww.welch_t_stat is not None,
                    caveats=[d.message for d in cams_ww.diagnostics],
                    interpretation=cams_ww.interpretation,
                )
            )

        # 4. Spatial Autocorrelation Permutation Test (KMC Wards Elevation via Queen Contiguity)
        morans = compute_morans_i(
            DatasetScope.WARDS, "elevation_mean_m", permutations=199, random_seed=42, root=root
        )
        tests.append(
            HypothesisTestCard(
                test_id="spatial_morans_i_wards_elevation",
                title="Spatial Clustering of KMC Ward Surface Elevation (Copernicus GLO-30 DSM)",
                dataset_scope=DatasetScope.WARDS,
                provenance_data_type=morans.provenance.data_type,
                variable="elevation_mean_m",
                test_name="Global Moran's I Permutation Test (Queen contiguity, 199 permutations)",
                null_hypothesis="Ward-level surface elevation is spatially random across Kolkata's 141 KMC wards.",
                sample_sizes={"connected_wards": morans.connected_units, "isolated_wards": morans.isolated_units},
                statistic=morans.morans_i,
                p_value=morans.pseudo_p_value,
                effect_size_name="z_score_perm",
                effect_size=morans.z_score_perm,
                supported=morans.computed,
                suppression_reason=morans.suppression_reason,
                caveats=[d.message for d in morans.diagnostics],
                interpretation=morans.interpretation,
            )
        )

        return EdaHypothesisTestsResponse(
            weather_scope=spec.scope,
            tests=tests,
            diagnostics=[
                DiagnosticMessage(
                    code="EXPLORATORY_INFERENCE_CAVEAT",
                    severity="info",
                    message=(
                        "All hypothesis tests are exploratory; temporal and spatial autocorrelation "
                        "violate i.i.d. assumptions, so prioritize physical effect sizes alongside p-values."
                    ),
                )
            ],
        )

    return _EDA_CACHE.get_or_compute(("hypothesis_tests", spec.scope.value), _compute, root=root)


def get_quality_intelligence(*, root: Path | None = None) -> WarehouseQualityIntelligenceReport:
    return _EDA_CACHE.get_or_compute(
        ("quality_intelligence",),
        lambda: build_warehouse_quality_intelligence(root=root),
        root=root,
    )
