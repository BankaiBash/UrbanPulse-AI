"""M2.7 — Read-only FastAPI router for Module 2 Exploratory Data Intelligence (/api/v1/eda)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from app.schemas.eda import (
    BivariateAnalysisResult,
    EdaAnomalyResponse,
    EdaGeospatialResponse,
    EdaHypothesisTestsResponse,
    EdaMultivariateResponse,
    EdaOverviewResponse,
    EdaTemporalResponse,
    UnivariateAnalysisResult,
    WarehouseQualityIntelligenceReport,
)
from app.services import eda_service
from urbanpulse.eda.validation import (
    EdaError,
    InvalidColumnError,
    NonNumericColumnError,
    UnsupportedScopeError,
)

router = APIRouter(prefix="/api/v1/eda", tags=["eda"])


def _execute_eda[T](fn: Callable[[], T]) -> T:
    """Translate domain validation errors to clean HTTP codes without exposing internal paths."""
    try:
        return fn()
    except (UnsupportedScopeError, InvalidColumnError, NonNumericColumnError, EdaError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=503,
            detail="Required analytical warehouse resource is currently unavailable.",
        ) from exc


@router.get(
    "/overview",
    response_model=EdaOverviewResponse,
    summary="EDA Overview & Available Scopes",
    description=(
        "Returns all allowlisted Kolkata EDA scopes, provenance metadata, unavailable domain disclosures "
        "(OpenAQ pending credentials, OSM unavailable, no ward-level weather), and headline summary stats."
    ),
)
def eda_overview(
    weather_scope: Literal["pilot_jan_2025", "full_year_2024", "cams_jan_2025"] = Query(
        default="pilot_jan_2025",
        description="Temporal dataset scope for headline meteorological/AQ overview.",
    ),
) -> EdaOverviewResponse:
    return _execute_eda(lambda: eda_service.get_eda_overview(weather_scope))


@router.get(
    "/univariate",
    response_model=UnivariateAnalysisResult,
    summary="Univariate Distribution Analysis",
    description=(
        "Computes descriptive statistics (ddof=1, percentiles p01–p99, bias-corrected skewness/kurtosis), "
        "Freedman-Diaconis histogram, Gaussian KDE, Tukey IQR bounds, and circular wind stats where applicable."
    ),
)
def eda_univariate(
    scope: str = Query(
        default="pilot_jan_2025",
        description="Allowlisted dataset scope (pilot_jan_2025, full_year_2024, cams_jan_2025, wards, h3_res7, h3_res8).",
    ),
    variable: str = Query(
        default="temperature_2m",
        min_length=1,
        max_length=64,
        description="Numeric variable name within the chosen scope.",
    ),
    bins: int = Query(default=20, ge=5, le=100, description="Fallback fixed histogram bin count."),
    kde_points: int = Query(default=100, ge=20, le=300, description="Number of KDE evaluation grid points."),
    start_date: str | None = Query(default=None, description="Optional inclusive ISO start date (YYYY-MM-DD, temporal scopes only)."),
    end_date: str | None = Query(default=None, description="Optional inclusive ISO end date (YYYY-MM-DD, temporal scopes only)."),
) -> UnivariateAnalysisResult:
    return _execute_eda(
        lambda: eda_service.get_univariate_analysis(
            scope,
            variable,
            bins=bins,
            kde_points=kde_points,
            start_date=start_date,
            end_date=end_date,
        )
    )


@router.get(
    "/bivariate",
    response_model=BivariateAnalysisResult,
    summary="Bivariate Correlation & Scatter Analysis",
    description=(
        "Computes Pearson r with Fisher-z 95% CI, Spearman rho, OLS visual reference line, and "
        "deterministically downsampled scatterplot coordinates with explicit non-causal & autocorrelation caveats."
    ),
)
def eda_bivariate(
    scope: str = Query(default="pilot_jan_2025", description="Allowlisted dataset scope."),
    x_var: str = Query(default="temperature_2m", min_length=1, max_length=64, description="X-axis numeric variable."),
    y_var: str = Query(default="relative_humidity_2m", min_length=1, max_length=64, description="Y-axis numeric variable."),
    max_points: int = Query(default=500, ge=10, le=2000, description="Maximum scatter points returned (full sample used for stats)."),
    start_date: str | None = Query(default=None, description="Optional inclusive ISO start date (YYYY-MM-DD)."),
    end_date: str | None = Query(default=None, description="Optional inclusive ISO end date (YYYY-MM-DD)."),
) -> BivariateAnalysisResult:
    return _execute_eda(
        lambda: eda_service.get_bivariate_analysis(
            scope,
            x_var,
            y_var,
            max_points=max_points,
            start_date=start_date,
            end_date=end_date,
        )
    )


@router.get(
    "/multivariate",
    response_model=EdaMultivariateResponse,
    summary="Multivariate Correlation Matrix, VIF & Standardized PCA",
    description=(
        "Returns pairwise Pearson/Spearman correlation matrix with exact pairwise sample counts, "
        "complete-case OLS VIF with intercept, and standardized deterministic PCA (zero silent imputation)."
    ),
)
def eda_multivariate(
    scope: str = Query(default="pilot_jan_2025", description="Allowlisted dataset scope."),
    method: Literal["pearson", "spearman"] = Query(default="pearson", description="Correlation matrix method."),
    variables: str | None = Query(
        default=None,
        description="Optional comma-separated variable allowlist subset.",
    ),
    include_vif: bool = Query(default=True, description="Include Variance Inflation Factor diagnostics."),
    include_pca: bool = Query(default=True, description="Include standardized Principal Component Analysis."),
    max_scores: int = Query(default=300, ge=10, le=1000, description="Maximum PCA score rows returned."),
) -> EdaMultivariateResponse:
    parsed_vars = (
        [v.strip() for v in variables.split(",") if v.strip()]
        if variables is not None
        else None
    )
    return _execute_eda(
        lambda: eda_service.get_multivariate_analysis(
            scope,
            method=method,
            variables=parsed_vars,
            include_vif=include_vif,
            include_pca=include_pca,
            max_scores=max_scores,
        )
    )


@router.get(
    "/temporal",
    response_model=EdaTemporalResponse,
    summary="Temporal Exploratory Intelligence",
    description=(
        "Computes timestamp integrity audit, 24-hour diurnal cycle (Asia/Kolkata), daily and leap-year-aware "
        "monthly aggregations, conditional Kolkata seasonal comparisons (suppressed on Jan 2025 pilots), "
        "gap-aware hourly ACF (lags 1–48), and weekday vs. weekend hypothesis tests."
    ),
)
def eda_temporal(
    scope: str = Query(default="pilot_jan_2025", description="Temporal scope (pilot_jan_2025, full_year_2024, cams_jan_2025)."),
    variable: str = Query(default="temperature_2m", min_length=1, max_length=64, description="Numeric variable."),
    granularity: Literal["daily", "monthly", "both"] = Query(default="both", description="Aggregation granularity."),
    max_lag: int = Query(default=48, ge=1, le=72, description="Maximum hourly ACF lag."),
    start_date: str | None = Query(default=None, description="Optional inclusive ISO start date (YYYY-MM-DD)."),
    end_date: str | None = Query(default=None, description="Optional inclusive ISO end date (YYYY-MM-DD)."),
    daily_offset: int = Query(default=0, ge=0, description="Pagination offset for daily rows."),
    daily_limit: int = Query(default=90, ge=1, le=366, description="Maximum daily rows returned."),
) -> EdaTemporalResponse:
    return _execute_eda(
        lambda: eda_service.get_temporal_analysis(
            scope,
            variable,
            granularity=granularity,
            max_lag=max_lag,
            start_date=start_date,
            end_date=end_date,
            daily_offset=daily_offset,
            daily_limit=daily_limit,
        )
    )


@router.get(
    "/geospatial",
    response_model=EdaGeospatialResponse,
    summary="Geospatial Exploratory Intelligence",
    description=(
        "Returns spatial validation (CRS, geometry, H3–ward intersections), ward-level Copernicus GLO-30 "
        "terrain stats or H3 Res 7/8 summaries, Global Moran's I spatial autocorrelation with permutation "
        "testing, and spatial attribute correlations while preserving NULL OSM columns."
    ),
)
def eda_geospatial(
    level: Literal["wards", "h3_res7", "h3_res8"] = Query(
        default="wards",
        description="Spatial unit granularity (wards, h3_res7, or h3_res8).",
    ),
    metric: str = Query(
        default="elevation_mean_m",
        min_length=1,
        max_length=64,
        description="Target spatial attribute for Moran's I analysis.",
    ),
    include_morans_i: bool = Query(default=True, description="Compute Global Moran's I with permutation test."),
    include_resolution_comparison: bool = Query(
        default=False,
        description="Include H3 Res 7 vs Res 8 cross-resolution MAUP comparison.",
    ),
    permutations: int = Query(default=199, ge=49, le=999, description="Deterministic Moran's I permutation count."),
    offset: int = Query(default=0, ge=0, description="Pagination offset for ward terrain records."),
    limit: int = Query(default=50, ge=1, le=141, description="Maximum ward terrain records returned."),
) -> EdaGeospatialResponse:
    return _execute_eda(
        lambda: eda_service.get_geospatial_analysis(
            level=level,
            metric=metric,
            include_morans_i=include_morans_i,
            include_resolution_comparison=include_resolution_comparison,
            permutations=permutations,
            offset=offset,
            limit=limit,
        )
    )


@router.get(
    "/anomalies",
    response_model=EdaAnomalyResponse,
    summary="Statistical Anomaly Detection (IQR, Z-Score & MAD Consensus)",
    description=(
        "Flags observations using Tukey IQR, Standard Z-score, and Modified Z-score (MAD) with configurable "
        "thresholds and >=2-method consensus. All flagged records carry the non-error label "
        "'Statistical Anomaly (Inspect)'."
    ),
)
def eda_anomalies(
    scope: str = Query(default="full_year_2024", description="Allowlisted dataset scope."),
    variable: str = Query(default="temperature_2m", min_length=1, max_length=64, description="Numeric variable."),
    method: Literal["all", "consensus", "tukey_iqr", "z_score", "modified_z_mad"] = Query(
        default="all",
        description="Filter returned anomaly records by detection method or consensus.",
    ),
    iqr_multiplier: float = Query(default=1.5, gt=0.0, le=10.0, description="Tukey IQR fence multiplier."),
    z_threshold: float = Query(default=3.0, gt=0.0, le=10.0, description="Standard Z-score |z| threshold."),
    mad_threshold: float = Query(default=3.5, gt=0.0, le=10.0, description="Modified Z-score (MAD) |M| threshold."),
    min_consensus_methods: int = Query(default=2, ge=1, le=3, description="Minimum agreeing methods for consensus."),
    start_date: str | None = Query(default=None, description="Optional inclusive ISO start date (YYYY-MM-DD)."),
    end_date: str | None = Query(default=None, description="Optional inclusive ISO end date (YYYY-MM-DD)."),
    offset: int = Query(default=0, ge=0, description="Pagination offset for flagged anomaly records."),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum flagged anomaly records returned."),
) -> EdaAnomalyResponse:
    return _execute_eda(
        lambda: eda_service.get_anomaly_analysis(
            scope,
            variable,
            method_filter=method,
            iqr_multiplier=iqr_multiplier,
            z_threshold=z_threshold,
            mad_threshold=mad_threshold,
            min_consensus_methods=min_consensus_methods,
            start_date=start_date,
            end_date=end_date,
            offset=offset,
            limit=limit,
        )
    )


@router.get(
    "/hypothesis-tests",
    response_model=EdaHypothesisTestsResponse,
    summary="Exploratory Statistical Hypothesis Tests",
    description=(
        "Runs predefined defensible statistical tests (weekday/weekend Welch & Mann-Whitney, "
        "conditional Kolkata seasonal Kruskal-Wallis, CAMS modeled PM2.5 check, and ward Moran's I) "
        "with explicit effect sizes, sample sizes, and non-i.i.d. caveats."
    ),
)
def eda_hypothesis_tests(
    weather_scope: Literal["pilot_jan_2025", "full_year_2024", "cams_jan_2025"] = Query(
        default="full_year_2024",
        description="Temporal scope for meteorological/AQ hypothesis tests.",
    ),
) -> EdaHypothesisTestsResponse:
    return _execute_eda(lambda: eda_service.get_hypothesis_tests(weather_scope))


@router.get(
    "/quality-intelligence",
    response_model=WarehouseQualityIntelligenceReport,
    summary="Cross-Warehouse Analytical Data Quality Intelligence",
    description=(
        "Unified data quality report across all 11 Kolkata warehouse datasets integrating completeness, "
        "duplicates, constant/near-constant columns, physical range violations, temporal/spatial integrity, "
        "and honest NULL quality scores for unavailable and partially available datasets."
    ),
)
def eda_quality_intelligence() -> WarehouseQualityIntelligenceReport:
    return _execute_eda(eda_service.get_quality_intelligence)
