"""M10.5 — Typed, validated, timeout-protected analytical tool registry and executor."""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from urbanpulse.assistant.security import redact_sensitive_text
from urbanpulse.assistant.tool_schemas import (
    AirQualityAnalyticsInput,
    AirQualityForecastInput,
    DatasetAvailabilityInput,
    FloodSusceptibilityInput,
    ModelEvaluationInput,
    RoadExposureInput,
    ScenarioCatalogInput,
    ScenarioSimulationInput,
    TimeSeriesSummaryInput,
    ToolCallRequest,
    ToolExecutionConfig,
    ToolResult,
    ToolSpec,
    ToolStatus,
    TrafficAnalyticsInput,
    TrafficForecastInput,
    TransitAnalyticsInput,
    TransitDemandForecastInput,
    WeatherEdaInput,
)
from urbanpulse.assistant.warehouse_queries import (
    DisallowedViewError,
    query_dataset_freshness_summary,
    query_time_series_summary,
    resolve_duckdb_path,
)
from urbanpulse.common.config import get_repo_root


def _ensure_backend_on_path(repo_root: Path) -> None:
    backend_dir = str((repo_root / "backend").resolve())
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)


def _compact_data(obj: Any, *, max_items: int = 25, depth: int = 0) -> Any:
    """Recursively compact large lists/arrays so tool outputs stay bounded and JSON-safe."""
    if depth > 6:
        return str(type(obj).__name__)
    if isinstance(obj, BaseModel):
        return _compact_data(obj.model_dump(mode="json"), max_items=max_items, depth=depth)
    if isinstance(obj, dict):
        return {str(k): _compact_data(v, max_items=max_items, depth=depth + 1) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_compact_data(item, max_items=max_items, depth=depth + 1) for item in obj[:max_items]]
    if isinstance(obj, tuple):
        return [_compact_data(item, max_items=max_items, depth=depth + 1) for item in obj[:max_items]]
    return obj


def _sanitize_error_message(exc: Exception) -> str:
    raw_msg = str(exc).strip()
    msg = redact_sensitive_text(raw_msg)
    if len(msg) > 240:
        msg = msg[:240] + "..."
    # Avoid leaking absolute Windows/POSIX paths from internal exceptions
    if ":\\" in msg or "/Users/" in msg or "/home/" in msg:
        return f"Tool execution error ({type(exc).__name__})."
    return msg or f"Tool execution error ({type(exc).__name__})."


@dataclass(frozen=True)
class RegisteredTool:
    """Typed registry entry combining schema metadata and read-only handler."""

    spec: ToolSpec
    input_model: type[BaseModel]
    handler: Callable[[BaseModel], ToolResult]


class AnalyticalToolRegistry:
    """Controlled allowlist registry of typed UrbanPulse analytical tools (zero raw SQL)."""

    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(
        self,
        *,
        tool_name: str,
        description: str,
        domain: str,
        city_scope: list[str],
        provenance_badges: list[str],
        approved_views: list[str],
        input_model: type[BaseModel],
        handler: Callable[[BaseModel], ToolResult],
        units: dict[str, str] | None = None,
    ) -> None:
        spec = ToolSpec(
            tool_name=tool_name,
            description=description,
            domain=domain,
            city_scope=city_scope,
            provenance_badges=provenance_badges,
            approved_views=approved_views,
            units=units or {},
            input_schema=input_model.model_json_schema(),
            read_only=True,
        )
        self._tools[tool_name] = RegisteredTool(spec=spec, input_model=input_model, handler=handler)

    def get(self, tool_name: str) -> RegisteredTool | None:
        return self._tools.get(tool_name)

    def list_specs(self) -> list[ToolSpec]:
        return [self._tools[name].spec for name in sorted(self._tools)]

    def tool_names(self) -> list[str]:
        return sorted(self._tools)


class ToolExecutor:
    """Safe execution harness enforcing input validation, call caps, timeouts, and error isolation."""

    def __init__(
        self,
        registry: AnalyticalToolRegistry,
        *,
        config: ToolExecutionConfig | None = None,
    ) -> None:
        self.registry = registry
        self.config = config or ToolExecutionConfig()

    def execute(self, tool_name: str, arguments: dict[str, Any] | None = None) -> ToolResult:
        t0 = time.perf_counter()
        entry = self.registry.get(tool_name)
        if entry is None:
            return ToolResult(
                tool_name=tool_name,
                status=ToolStatus.UNSUPPORTED,
                domain="unknown",
                error_code="UNKNOWN_TOOL",
                error_message=(
                    f"Tool '{tool_name}' is not registered. Unrestricted SQL or arbitrary tools are disallowed."
                ),
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        try:
            validated = entry.input_model.model_validate(arguments or {})
        except ValidationError as exc:
            return ToolResult(
                tool_name=tool_name,
                status=ToolStatus.VALIDATION_ERROR,
                city_scope=entry.spec.city_scope,
                domain=entry.spec.domain,
                error_code="INVALID_ARGUMENTS",
                error_message=exc.errors()[0].get("msg", "Invalid tool arguments.") if exc.errors() else "Invalid arguments.",
                data={"validation_errors": [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()[:5]]},
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(entry.handler, validated)
        try:
            result = future.result(timeout=self.config.timeout_seconds)
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            return result.model_copy(update={"duration_ms": elapsed})
        except FuturesTimeoutError:
            future.cancel()
            return ToolResult(
                tool_name=tool_name,
                status=ToolStatus.TIMEOUT,
                city_scope=entry.spec.city_scope,
                domain=entry.spec.domain,
                error_code="TOOL_TIMEOUT",
                error_message=f"Tool '{tool_name}' exceeded timeout of {self.config.timeout_seconds}s.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        except FileNotFoundError:
            return ToolResult(
                tool_name=tool_name,
                status=ToolStatus.UNAVAILABLE,
                city_scope=entry.spec.city_scope,
                domain=entry.spec.domain,
                error_code="ARTIFACT_UNAVAILABLE",
                error_message="Required dataset, warehouse, or persisted model artifact is unavailable.",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        except DisallowedViewError as exc:
            return ToolResult(
                tool_name=tool_name,
                status=ToolStatus.UNSUPPORTED,
                city_scope=entry.spec.city_scope,
                domain=entry.spec.domain,
                error_code="DISALLOWED_VIEW",
                error_message=_sanitize_error_message(exc),
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        except Exception as exc:
            return ToolResult(
                tool_name=tool_name,
                status=ToolStatus.ERROR,
                city_scope=entry.spec.city_scope,
                domain=entry.spec.domain,
                error_code=type(exc).__name__.upper(),
                error_message=_sanitize_error_message(exc),
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def execute_batch(self, requests: list[ToolCallRequest]) -> list[ToolResult]:
        """Execute a bounded batch of tool requests honoring max_calls_per_turn."""
        results: list[ToolResult] = []
        for idx, req in enumerate(requests):
            if idx >= self.config.max_calls_per_turn:
                results.append(
                    ToolResult(
                        tool_name=req.tool_name,
                        status=ToolStatus.VALIDATION_ERROR,
                        domain="orchestration",
                        error_code="MAX_CALLS_EXCEEDED",
                        error_message=(
                            f"Exceeded maximum of {self.config.max_calls_per_turn} tool calls per turn."
                        ),
                    )
                )
            else:
                results.append(self.execute(req.tool_name, req.arguments))
        return results


def build_default_tool_registry(
    *,
    repo_root: Path | None = None,
    duckdb_path: Path | None = None,
) -> AnalyticalToolRegistry:
    """Build the controlled registry of 14 supported UrbanPulse M1-M9 analytical tools."""
    root = (repo_root or get_repo_root()).resolve()
    db_path = resolve_duckdb_path(duckdb_path, root)
    _ensure_backend_on_path(root)

    registry = AnalyticalToolRegistry()

    # 1. Dataset availability & metadata
    def _dataset_availability(inp: BaseModel) -> ToolResult:
        args = DatasetAvailabilityInput.model_validate(inp.model_dump())
        payload = query_dataset_freshness_summary(db_path, city=args.city)
        cities: list[str] = ["kolkata", "nyc", "la"] if args.city == "all" else [args.city]
        return ToolResult(
            tool_name="dataset_availability",
            status=ToolStatus.OK,
            city_scope=cities,
            domain="metadata",
            provenance_badges=["SYSTEM_METADATA"],
            data_freshness={"utc_verified": True, "live_feed": False},
            approved_views=[d["view_name"] for d in payload["datasets"]],
            limitations=["All warehouse datasets are historical archives or static spatial layers; no live feeds."],
            ui_route="/explorer",
            data=payload,
        )

    registry.register(
        tool_name="dataset_availability",
        description="List approved UrbanPulse datasets, exact row counts, UTC coverage bounds, and unavailable gaps.",
        domain="metadata",
        city_scope=["kolkata", "nyc", "la"],
        provenance_badges=["SYSTEM_METADATA"],
        approved_views=["kolkata_weather_hourly", "v_air_quality_observations", "metr_la_observations", "nyc_mta_hourly_ridership"],
        input_model=DatasetAvailabilityInput,
        handler=_dataset_availability,
    )

    # 2. Parameterized time-series summary
    def _time_series_summary(inp: BaseModel) -> ToolResult:
        args = TimeSeriesSummaryInput.model_validate(inp.model_dump())
        try:
            payload = query_time_series_summary(
                db_path,
                dataset_id=args.dataset_id,
                metric=args.metric,
                start_date=args.start_date,
                end_date=args.end_date,
                entity_id=args.entity_id,
            )
        except ValueError as exc:
            return ToolResult(
                tool_name="time_series_summary",
                status=ToolStatus.VALIDATION_ERROR,
                domain="time_series",
                error_code="INVALID_METRIC_OR_FILTER",
                error_message=str(exc),
            )
        status = ToolStatus.OK if payload["total_rows"] > 0 else ToolStatus.UNAVAILABLE
        limitations = ["Descriptive statistics over approved historical warehouse view (NULLs preserved)."]
        if args.dataset_id == "nyc_mta_ridership":
            limitations.append("NYC benchmark only (NOT Kolkata); DST gap at 2026-11-01T05:00Z.")
        elif args.dataset_id == "metr_la":
            limitations.append("Los Angeles 2012 benchmark only (NOT Kolkata); zero weather inputs.")
        elif args.dataset_id == "kolkata_air_quality_cams":
            limitations.append("Coarse ~45 km CAMS reanalysis (MODEL_PREDICTED), not station measurements.")
        return ToolResult(
            tool_name="time_series_summary",
            status=status,
            city_scope=[payload["city"]],
            domain="time_series",
            provenance_badges=payload["provenance_badges"],
            data_freshness={
                "coverage_start_utc": payload["coverage_start_utc"],
                "coverage_end_utc": payload["coverage_end_utc"],
            },
            units={payload["metric"]: payload["unit"]},
            approved_views=[payload["view_name"]],
            limitations=limitations,
            data=payload,
        )

    registry.register(
        tool_name="time_series_summary",
        description="Compute parameterized count/null/min/max/mean/median/p95 stats over an approved time-series view.",
        domain="time_series",
        city_scope=["kolkata", "nyc", "la"],
        provenance_badges=["REAL_OBSERVED", "MODEL_PREDICTED", "HISTORICAL_BACKTEST"],
        approved_views=[
            "kolkata_weather_hourly",
            "kolkata_air_quality_cams",
            "v_air_quality_observations",
            "metr_la_observations",
            "nyc_mta_hourly_ridership",
        ],
        input_model=TimeSeriesSummaryInput,
        handler=_time_series_summary,
    )

    # 3. Kolkata weather EDA summary
    def _weather_eda(inp: BaseModel) -> ToolResult:
        from app.services import eda_service

        args = WeatherEdaInput.model_validate(inp.model_dump())
        res = eda_service.get_univariate_analysis(
            args.scope,
            args.variable,
            start_date=args.start_date,
            end_date=args.end_date,
            root=root,
        )
        dumped = _compact_data(res)
        return ToolResult(
            tool_name="weather_eda_summary",
            status=ToolStatus.OK,
            city_scope=["kolkata"],
            domain="weather_eda",
            provenance_badges=["MODEL_PREDICTED"],
            data_freshness={"scope": args.scope, "start_date": args.start_date, "end_date": args.end_date},
            units={args.variable: str(dumped.get("unit", ""))},
            approved_views=["kolkata_weather_hourly", "v_weather_observations"],
            limitations=["ERA5 reanalysis model-predicted meteorology, not direct weather station readings."],
            ui_route="/weather",
            data=dumped,
        )

    registry.register(
        tool_name="weather_eda_summary",
        description="Retrieve Kolkata ERA5 hourly weather univariate EDA statistics for 2024 or Jan 2025 pilot.",
        domain="weather_eda",
        city_scope=["kolkata"],
        provenance_badges=["MODEL_PREDICTED"],
        approved_views=["kolkata_weather_hourly", "v_weather_observations"],
        input_model=WeatherEdaInput,
        handler=_weather_eda,
    )

    # 4. Kolkata air-quality analytics (CAMS + OpenAQ v3 validation)
    def _aq_analytics(inp: BaseModel) -> ToolResult:
        from app.services import aq_forecast_service

        args = AirQualityAnalyticsInput.model_validate(inp.model_dump())
        payload: dict[str, Any] = {"overview": _compact_data(aq_forecast_service.get_overview())}
        badges = ["MODEL_PREDICTED"]
        views = ["kolkata_air_quality_cams", "kolkata_aq_clean"]
        if args.include_ground_truth:
            gt = aq_forecast_service.get_ground_truth_validation(
                station_id=args.station_id,
                pollutant=args.pollutant,
                limit=24,
            )
            payload["ground_truth_validation"] = _compact_data(gt)
            badges.append("REAL_OBSERVED")
            views.append("kolkata_m4_9_ground_truth_matched")
        if args.include_evaluation:
            payload["evaluation"] = _compact_data(aq_forecast_service.get_evaluation())
        return ToolResult(
            tool_name="air_quality_analytics",
            status=ToolStatus.OK,
            city_scope=["kolkata"],
            domain="air_quality",
            provenance_badges=badges,
            data_freshness={"cams_window": "2025-01", "openaq_window": "2025-01 to 2025-03"},
            units={args.pollutant: "µg/m³"},
            approved_views=views,
            limitations=[
                "CAMS reanalysis spatial resolution is ~45 km.",
                "M4 advanced ML models underperformed simple baselines on 21/24 evaluation tasks.",
            ],
            ui_route="/air-quality-forecast",
            data=payload,
        )

    registry.register(
        tool_name="air_quality_analytics",
        description="Kolkata CAMS overview, OpenAQ v3 ground-truth validation metrics, and M4 model evaluation.",
        domain="air_quality",
        city_scope=["kolkata"],
        provenance_badges=["MODEL_PREDICTED", "REAL_OBSERVED"],
        approved_views=["kolkata_air_quality_cams", "kolkata_aq_clean", "kolkata_m4_9_ground_truth_matched"],
        units={"pollutants": "µg/m³"},
        input_model=AirQualityAnalyticsInput,
        handler=_aq_analytics,
    )

    # 5. Kolkata CAMS air-quality forecast
    def _aq_forecast(inp: BaseModel) -> ToolResult:
        from app.schemas.aq_forecast import AQForecastRequest
        from app.services import aq_forecast_service

        args = AirQualityForecastInput.model_validate(inp.model_dump())
        req = AQForecastRequest(
            pollutant=args.pollutant,
            horizon_hours=args.horizon_hours,
            model_name=args.model_name,
            origin_index=args.origin_index,
        )
        res = aq_forecast_service.generate_forecast(req)
        dumped = _compact_data(res)
        return ToolResult(
            tool_name="air_quality_forecast",
            status=ToolStatus.OK,
            city_scope=["kolkata"],
            domain="air_quality_forecast",
            provenance_badges=["MODEL_PREDICTED"],
            data_freshness={"archive_window": "2025-01 (CAMS historical)"},
            units={args.pollutant: str(dumped.get("unit", "µg/m³"))},
            approved_views=["kolkata_air_quality_cams", "kolkata_aq_clean"],
            model_version=str(dumped.get("model_name", "m4_cams_model")),
            limitations=[
                "CAMS ~45 km reanalysis forecast (NOT live station forecast).",
                "Advanced ML models underperformed simple baselines on 21/24 M4 evaluation tasks.",
            ],
            ui_route="/air-quality-forecast",
            data=dumped,
        )

    registry.register(
        tool_name="air_quality_forecast",
        description="Run persisted M4 Kolkata CAMS 1h-12h pollutant forecast (no live retraining).",
        domain="air_quality_forecast",
        city_scope=["kolkata"],
        provenance_badges=["MODEL_PREDICTED"],
        approved_views=["kolkata_air_quality_cams", "kolkata_aq_clean"],
        units={"pollutants": "µg/m³"},
        input_model=AirQualityForecastInput,
        handler=_aq_forecast,
    )

    # 6. Traffic analytics (LA METR-LA only; pems_bay unavailable)
    def _traffic_analytics(inp: BaseModel) -> ToolResult:
        from app.services import traffic_service

        args = TrafficAnalyticsInput.model_validate(inp.model_dump())
        if args.dataset_id == "pems_bay":
            return ToolResult(
                tool_name="traffic_analytics",
                status=ToolStatus.UNAVAILABLE,
                city_scope=["la"],
                domain="traffic",
                provenance_badges=["UNAVAILABLE"],
                error_code="PEMS_BAY_UNAVAILABLE",
                error_message="PEMS-BAY dataset is unavailable; refusing to silently substitute METR-LA.",
                limitations=["Use dataset_id='metr_la' explicitly for Los Angeles 2012 backtests."],
                ui_route="/traffic",
            )
        payload = {
            "overview": _compact_data(traffic_service.get_traffic_overview("metr_la", root=root)),
            "comparison": _compact_data(
                traffic_service.get_traffic_comparison(
                    "metr_la",
                    horizon_minutes=args.horizon_minutes,
                    root=root,
                )
            ),
        }
        return ToolResult(
            tool_name="traffic_analytics",
            status=ToolStatus.OK,
            city_scope=["la"],
            domain="traffic",
            provenance_badges=["HISTORICAL_BACKTEST"],
            data_freshness={"archive_window": "2012-03-01 to 2012-06-28 UTC"},
            units={"speed": "mph"},
            approved_views=["metr_la_observations", "metr_la_sensors"],
            limitations=["Los Angeles METR-LA 2012 historical benchmark ONLY (NOT Kolkata); zero weather features."],
            ui_route="/traffic",
            data=payload,
        )

    registry.register(
        tool_name="traffic_analytics",
        description="Los Angeles METR-LA 2012 traffic overview and model comparison (never substitutes for Kolkata or PEMS-BAY).",
        domain="traffic",
        city_scope=["la"],
        provenance_badges=["HISTORICAL_BACKTEST"],
        approved_views=["metr_la_observations", "metr_la_sensors"],
        units={"speed": "mph"},
        input_model=TrafficAnalyticsInput,
        handler=_traffic_analytics,
    )

    # 7. Traffic backtest forecast (LA METR-LA only)
    def _traffic_forecast(inp: BaseModel) -> ToolResult:
        from app.schemas.traffic import TrafficForecastRequest
        from app.services import traffic_service

        args = TrafficForecastInput.model_validate(inp.model_dump())
        if args.dataset_id == "pems_bay":
            return ToolResult(
                tool_name="traffic_forecast",
                status=ToolStatus.UNAVAILABLE,
                city_scope=["la"],
                domain="traffic_forecast",
                provenance_badges=["UNAVAILABLE"],
                error_code="PEMS_BAY_UNAVAILABLE",
                error_message="PEMS-BAY dataset and models are unavailable; refusing substitution.",
                ui_route="/traffic",
            )
        req = TrafficForecastRequest(
            dataset_id=args.dataset_id,
            sensor_id=args.sensor_id,
            horizon_minutes=args.horizon_minutes,
            model_name=args.model_name,
            origin_timestamp_utc=args.origin_timestamp_utc,
        )
        res = traffic_service.run_traffic_forecast(req, root=root)
        dumped = _compact_data(res)
        return ToolResult(
            tool_name="traffic_forecast",
            status=ToolStatus.OK,
            city_scope=["la"],
            domain="traffic_forecast",
            provenance_badges=["HISTORICAL_BACKTEST", "MODEL_PREDICTED"],
            data_freshness={"archive_window": "2012-03-01 to 2012-06-28 UTC"},
            units={"speed": "mph"},
            approved_views=["metr_la_observations", "metr_la_sensors"],
            model_version=args.model_name,
            limitations=["Historical 2012 LA METR-LA backtest ONLY (NOT live, NOT Kolkata)."],
            ui_route="/traffic",
            data=dumped,
        )

    registry.register(
        tool_name="traffic_forecast",
        description="Run persisted M3 LA METR-LA 15/30/60-min historical traffic speed backtest.",
        domain="traffic_forecast",
        city_scope=["la"],
        provenance_badges=["HISTORICAL_BACKTEST", "MODEL_PREDICTED"],
        approved_views=["metr_la_observations", "metr_la_sensors"],
        units={"speed": "mph"},
        input_model=TrafficForecastInput,
        handler=_traffic_forecast,
    )

    # 8. Transit analytics (NYC MTA benchmark or Kolkata static topology)
    def _transit_analytics(inp: BaseModel) -> ToolResult:
        from app.services import transit_service

        args = TransitAnalyticsInput.model_validate(inp.model_dump())
        if args.city == "kolkata":
            infra = transit_service.get_kolkata_infrastructure(root=root)
            return ToolResult(
                tool_name="transit_analytics",
                status=ToolStatus.OK,
                city_scope=["kolkata"],
                domain="transit",
                provenance_badges=["STATIC_INFRASTRUCTURE"],
                data_freshness={"layer_type": "static_gtfs_osm"},
                units={"stops": "count"},
                approved_views=["kolkata_transit_stops", "kolkata_transit_ward_summary"],
                limitations=["Static GTFS/OSM topology only (733 stops); ZERO observed Kolkata ridership."],
                ui_route="/transit",
                data=_compact_data(infra, max_items=args.limit),
            )
        stations = transit_service.get_stations(
            borough=args.borough,
            search=args.station_search,
            offset=0,
            limit=args.limit,
            root=root,
        )
        return ToolResult(
            tool_name="transit_analytics",
            status=ToolStatus.OK,
            city_scope=["nyc"],
            domain="transit",
            provenance_badges=["REAL_OBSERVED"],
            data_freshness={"archive_window": "2025-12-01 to 2026-12-01 UTC"},
            units={"ridership": "entries/hour"},
            approved_views=["nyc_mta_hourly_ridership"],
            limitations=[
                "NYC MTA benchmark ONLY (NOT Kolkata).",
                "Upstream DST fall-back collapse at 2026-11-01T05:00Z.",
            ],
            ui_route="/transit",
            data=_compact_data(stations, max_items=args.limit),
        )

    registry.register(
        tool_name="transit_analytics",
        description="NYC MTA station inventory (benchmark) or Kolkata static GTFS/OSM stop topology (no ridership).",
        domain="transit",
        city_scope=["nyc", "kolkata"],
        provenance_badges=["REAL_OBSERVED", "STATIC_INFRASTRUCTURE"],
        approved_views=["nyc_mta_hourly_ridership", "kolkata_transit_stops", "kolkata_transit_ward_summary"],
        input_model=TransitAnalyticsInput,
        handler=_transit_analytics,
    )

    # 9. Transit demand forecast (+ optional M8 XAI) — NYC only
    def _transit_forecast(inp: BaseModel) -> ToolResult:
        from app.schemas.transit import TransitForecastRequest
        from app.services import transit_service

        args = TransitDemandForecastInput.model_validate(inp.model_dump())
        if args.city == "kolkata":
            return ToolResult(
                tool_name="transit_demand_forecast",
                status=ToolStatus.UNSUPPORTED,
                city_scope=["kolkata"],
                domain="transit_forecast",
                provenance_badges=["UNAVAILABLE"],
                error_code="NO_KOLKATA_RIDERSHIP",
                error_message="Kolkata has static transit topology only (zero observed ridership); refusing to substitute NYC MTA forecasts.",
                limitations=["Use city='nyc' explicitly for NYC MTA benchmark demand forecasts."],
                ui_route="/transit",
            )
        req = TransitForecastRequest(
            station_complex_id=args.station_complex_id,
            horizon_hours=args.horizon_hours,
            origin_timestamp_utc=args.origin_timestamp_utc,
        )
        fc = transit_service.generate_forecast(req, root=root)
        payload: dict[str, Any] = {"forecast": _compact_data(fc)}
        model_ver = str(getattr(fc, "selected_model", None) or getattr(fc, "model_name", f"m7_h{args.horizon_hours}"))
        unit_label = str(getattr(fc, "unit", "passengers/hour"))
        if args.include_xai:
            xai = transit_service.explain_forecast(req, root=root)
            payload["xai_explanation"] = _compact_data(xai, max_items=15)
        return ToolResult(
            tool_name="transit_demand_forecast",
            status=ToolStatus.OK,
            city_scope=["nyc"],
            domain="transit_forecast",
            provenance_badges=["MODEL_PREDICTED"],
            data_freshness={"archive_window": "2025-12-01 to 2026-12-01 UTC"},
            units={"ridership": unit_label},
            approved_views=["nyc_mta_features_test", "nyc_mta_hourly_ridership"],
            model_version=model_ver,
            limitations=[
                "NYC MTA benchmark ONLY (NOT Kolkata).",
                "DST_FALLBACK_UPSTREAM_COLLAPSED gap preserved at 2026-11-01T05:00Z.",
            ],
            ui_route="/transit",
            data=payload,
        )

    registry.register(
        tool_name="transit_demand_forecast",
        description="Run persisted M7 NYC MTA 1h-24h demand forecast with optional M8 local XAI (refuses Kolkata).",
        domain="transit_forecast",
        city_scope=["nyc"],
        provenance_badges=["MODEL_PREDICTED"],
        approved_views=["nyc_mta_features_test", "nyc_mta_hourly_ridership"],
        units={"ridership": "entries/hour"},
        input_model=TransitDemandForecastInput,
        handler=_transit_forecast,
    )

    # 10. Model performance & evaluation summary
    def _model_eval(inp: BaseModel) -> ToolResult:
        from app.services import aq_forecast_service, traffic_service, transit_service

        args = ModelEvaluationInput.model_validate(inp.model_dump())
        if args.domain == "traffic":
            data = _compact_data(traffic_service.get_traffic_evaluation("metr_la", root=root))
            return ToolResult(
                tool_name="model_evaluation_summary",
                status=ToolStatus.OK,
                city_scope=["la"],
                domain="traffic",
                provenance_badges=["HISTORICAL_BACKTEST"],
                units={"mae": "mph", "rmse": "mph"},
                approved_views=["metr_la_observations"],
                limitations=["LA METR-LA 2012 benchmark evaluation ONLY (NOT Kolkata)."],
                ui_route="/traffic",
                data=data,
            )
        if args.domain == "air_quality":
            data = _compact_data(aq_forecast_service.get_evaluation())
            return ToolResult(
                tool_name="model_evaluation_summary",
                status=ToolStatus.OK,
                city_scope=["kolkata"],
                domain="air_quality",
                provenance_badges=["MODEL_PREDICTED"],
                units={"mae": "µg/m³", "rmse": "µg/m³"},
                approved_views=["kolkata_air_quality_cams"],
                limitations=["Advanced ML models underperformed simple baselines on 21/24 evaluation tasks."],
                ui_route="/air-quality-forecast",
                data=data,
            )
        data = _compact_data(transit_service.get_models_summary(root=root))
        return ToolResult(
            tool_name="model_evaluation_summary",
            status=ToolStatus.OK,
            city_scope=["nyc"],
            domain="transit",
            provenance_badges=["MODEL_PREDICTED"],
            units={"mae": "entries/hour", "rmse": "entries/hour"},
            approved_views=["nyc_mta_features_test"],
            limitations=["NYC MTA benchmark evaluation ONLY (NOT Kolkata)."],
            ui_route="/transit",
            data=data,
        )

    registry.register(
        tool_name="model_evaluation_summary",
        description="Retrieve frozen test/validation model evaluation metrics for traffic, air_quality, or transit.",
        domain="evaluation",
        city_scope=["kolkata", "nyc", "la"],
        provenance_badges=["MODEL_PREDICTED", "HISTORICAL_BACKTEST"],
        approved_views=["metr_la_observations", "kolkata_air_quality_cams", "nyc_mta_features_test"],
        input_model=ModelEvaluationInput,
        handler=_model_eval,
    )

    # 11. Flood susceptibility outputs (M5 static rule-based index)
    def _flood_susceptibility(inp: BaseModel) -> ToolResult:
        from app.services import flood_service

        args = FloodSusceptibilityInput.model_validate(inp.model_dump())
        payload: dict[str, Any] = {
            "is_flood_probability": False,
            "overview": _compact_data(flood_service.get_flood_overview()),
            "wards": _compact_data(
                flood_service.get_ward_susceptibility(
                    tier=args.tier,
                    ward_id=args.ward_id,
                    offset=0,
                    limit=args.limit,
                ),
                max_items=args.limit,
            ),
        }
        if args.include_contributions:
            payload["contributions"] = _compact_data(
                flood_service.get_flood_contributions(ward_id=args.ward_id, offset=0, limit=args.limit),
                max_items=args.limit,
            )
        return ToolResult(
            tool_name="flood_susceptibility",
            status=ToolStatus.OK,
            city_scope=["kolkata"],
            domain="flood",
            provenance_badges=["RULE_BASED_INDEX"],
            data_freshness={"layer_type": "static_terrain_index"},
            units={"susceptibility_score": "0-1 relative index"},
            approved_views=["kolkata_flood_susceptibility_wards", "kolkata_flood_susceptibility_h3_res8"],
            model_version="m5_rule_based_index",
            limitations=[
                "Relative terrain susceptibility index ONLY (is_flood_probability=False); NOT a calibrated flood probability.",
                "No historical flood labels, drainage/waterways, or land-cover layers are available.",
            ],
            ui_route="/flood",
            data=payload,
        )

    registry.register(
        tool_name="flood_susceptibility",
        description="Kolkata M5 static rule-based terrain flood susceptibility scores and factor contributions (not flood probability).",
        domain="flood",
        city_scope=["kolkata"],
        provenance_badges=["RULE_BASED_INDEX"],
        approved_views=["kolkata_flood_susceptibility_wards", "kolkata_flood_susceptibility_h3_res8"],
        units={"susceptibility_score": "0-1 relative index"},
        input_model=FloodSusceptibilityInput,
        handler=_flood_susceptibility,
    )

    # 12. Road-network & structural exposure summary (M6 CASE_B only)
    def _road_exposure(inp: BaseModel) -> ToolResult:
        from app.services import accidents_service

        args = RoadExposureInput.model_validate(inp.model_dump())
        payload: dict[str, Any] = {
            "case_a_accident_hotspots_available": False,
            "accident_record_count": 0,
            "assessment_mode": "CASE_B_RELATIVE_ROAD_RISK",
            "overview": _compact_data(accidents_service.get_accidents_overview()),
            "road_network": _compact_data(accidents_service.get_road_network_analysis()),
            "wards": _compact_data(
                accidents_service.get_ward_statistics(ward_id=args.ward_id, offset=0, limit=args.limit),
                max_items=args.limit,
            ),
        }
        return ToolResult(
            tool_name="road_exposure_analytics",
            status=ToolStatus.OK,
            city_scope=["kolkata"],
            domain="road_exposure",
            provenance_badges=["RULE_BASED_INDEX", "STATIC_INFRASTRUCTURE"],
            data_freshness={"layer_type": "static_osm_road_network"},
            units={"road_length": "km"},
            approved_views=["kolkata_roads", "kolkata_accident_ward_summary", "kolkata_accident_modelling_wards"],
            model_version="m6_case_b_structural_exposure",
            limitations=[
                "CASE_B_RELATIVE_ROAD_RISK structural road exposure ONLY; zero geocoded crash records exist (CASE_A blocked).",
                "Accident counts remain NULL/unavailable and are never coerced to zero.",
            ],
            ui_route="/accidents",
            data=payload,
        )

    registry.register(
        tool_name="road_exposure_analytics",
        description="Kolkata M6 OSM road-network metrics and CASE_B structural road exposure (zero accident/hotspot data).",
        domain="road_exposure",
        city_scope=["kolkata"],
        provenance_badges=["RULE_BASED_INDEX", "STATIC_INFRASTRUCTURE"],
        approved_views=["kolkata_roads", "kolkata_accident_ward_summary", "kolkata_accident_modelling_wards"],
        units={"road_length": "km"},
        input_model=RoadExposureInput,
        handler=_road_exposure,
    )

    # 13. Scenario catalog (M9)
    def _scenario_catalog(inp: BaseModel) -> ToolResult:
        from app.services import scenarios_service

        args = ScenarioCatalogInput.model_validate(inp.model_dump())
        cat = scenarios_service.get_catalog(pollutant=args.pollutant, root=root)
        return ToolResult(
            tool_name="scenario_catalog",
            status=ToolStatus.OK,
            city_scope=["nyc", "kolkata", "la"],
            domain="scenarios",
            provenance_badges=["SYSTEM_METADATA"],
            approved_views=["nyc_mta_features_test", "kolkata_air_quality_cams", "metr_la_observations"],
            limitations=["All scenarios estimate non-causal model sensitivity within empirical training quantiles."],
            ui_route="/scenarios",
            data=_compact_data(cat),
        )

    registry.register(
        tool_name="scenario_catalog",
        description="List M9 supported scenario domains, perturbable variables, empirical bounds, and blocked scenarios.",
        domain="scenarios",
        city_scope=["nyc", "kolkata", "la"],
        provenance_badges=["SYSTEM_METADATA"],
        approved_views=["nyc_mta_features_test", "kolkata_air_quality_cams", "metr_la_observations"],
        input_model=ScenarioCatalogInput,
        handler=_scenario_catalog,
    )

    # 14. Scenario simulation (M9)
    def _scenario_simulation(inp: BaseModel) -> ToolResult:
        from app.services import scenarios_service
        from urbanpulse.simulation.models import PerturbationSpec, ScenarioRequest

        args = ScenarioSimulationInput.model_validate(inp.model_dump())
        req = ScenarioRequest(
            domain=args.domain,
            entity_id=args.entity_id,
            horizon=args.horizon,
            pollutant=args.pollutant,
            mode=args.mode,
            include_xai=args.include_xai,
            perturbations=[PerturbationSpec(feature=args.variable, op=args.op, value=args.value)],
        )
        res = scenarios_service.run_simulation(req, root=root)
        city = "nyc" if args.domain == "nyc_transit" else ("kolkata" if args.domain == "kolkata_air_quality" else "la")
        return ToolResult(
            tool_name="scenario_simulation",
            status=ToolStatus.OK,
            city_scope=[city],
            domain="scenarios",
            provenance_badges=["MODEL_BASED_SENSITIVITY_ESTIMATE"],
            approved_views=["nyc_mta_features_test", "kolkata_air_quality_cams", "metr_la_observations"],
            limitations=[
                "MODEL_BASED_SENSITIVITY_ESTIMATE: non-causal counterfactual sensitivity estimate, NOT a policy forecast."
            ],
            ui_route="/scenarios",
            data=_compact_data(res),
        )

    registry.register(
        tool_name="scenario_simulation",
        description="Run a bounded M9 single-variable what-if sensitivity simulation (non-causal).",
        domain="scenarios",
        city_scope=["nyc", "kolkata", "la"],
        provenance_badges=["MODEL_BASED_SENSITIVITY_ESTIMATE"],
        approved_views=["nyc_mta_features_test", "kolkata_air_quality_cams", "metr_la_observations"],
        input_model=ScenarioSimulationInput,
        handler=_scenario_simulation,
    )

    return registry
