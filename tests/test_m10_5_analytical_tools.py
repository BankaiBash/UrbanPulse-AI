"""Independent unit and integration tests for M10.5 Structured Analytical Tool Layer."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from pydantic import BaseModel

from urbanpulse.assistant.tool_schemas import (
    ToolCallRequest,
    ToolExecutionConfig,
    ToolResult,
    ToolStatus,
)
from urbanpulse.assistant.tools import (
    AnalyticalToolRegistry,
    ToolExecutor,
    build_default_tool_registry,
)
from urbanpulse.assistant.warehouse_queries import (
    DisallowedViewError,
    query_time_series_summary,
    validate_approved_view,
)
from urbanpulse.common.config import get_repo_root


def _executor() -> ToolExecutor:
    return ToolExecutor(
        build_default_tool_registry(repo_root=get_repo_root()),
        config=ToolExecutionConfig(timeout_seconds=15.0, max_calls_per_turn=3),
    )


def test_registry_contract_and_no_raw_sql() -> None:
    registry = build_default_tool_registry(repo_root=get_repo_root())
    specs = registry.list_specs()
    assert len(specs) == 14
    assert all(s.read_only for s in specs)
    assert all(s.input_schema.get("type") == "object" for s in specs)

    names = set(registry.tool_names())
    assert "execute_sql" not in names
    assert "run_sql" not in names

    executor = ToolExecutor(registry)
    res = executor.execute("execute_sql", {"query": "SELECT * FROM kolkata_wards"})
    assert res.status == ToolStatus.UNSUPPORTED
    assert res.error_code == "UNKNOWN_TOOL"


def test_input_validation_and_view_allowlist_guards() -> None:
    executor = _executor()

    # Unknown extra field rejected (extra="forbid")
    r_extra = executor.execute("dataset_availability", {"city": "kolkata", "drop_tables": True})
    assert r_extra.status == ToolStatus.VALIDATION_ERROR
    assert r_extra.error_code == "INVALID_ARGUMENTS"

    # SQL injection string in entity_id rejected
    r_inj = executor.execute(
        "time_series_summary",
        {
            "dataset_id": "nyc_mta_ridership",
            "metric": "ridership",
            "entity_id": "1'; DROP TABLE kolkata_wards; --",
        },
    )
    assert r_inj.status == ToolStatus.VALIDATION_ERROR

    # Invalid date ordering rejected
    r_date = executor.execute(
        "time_series_summary",
        {
            "dataset_id": "kolkata_weather_hourly",
            "metric": "temperature_2m",
            "start_date": "2024-06-10",
            "end_date": "2024-06-01",
        },
    )
    assert r_date.status == ToolStatus.VALIDATION_ERROR

    # Invalid metric rejected cleanly
    r_metric = executor.execute(
        "time_series_summary",
        {"dataset_id": "kolkata_weather_hourly", "metric": "nonexistent_var"},
    )
    assert r_metric.status == ToolStatus.VALIDATION_ERROR

    # Denylisted and non-approved warehouse views rejected
    for bad_view in (
        "air_quality_observations",
        "air_quality_stations",
        "kolkata_accident_observations",
        "kolkata_waterways",
        "sqlite_master",
    ):
        with pytest.raises(DisallowedViewError):
            validate_approved_view(bad_view)


def test_anti_substitution_city_isolation() -> None:
    executor = _executor()

    # Kolkata transit demand forecast must NOT silently substitute NYC MTA
    r_kol_transit = executor.execute(
        "transit_demand_forecast",
        {"city": "kolkata", "station_complex_id": "1", "horizon_hours": 1},
    )
    assert r_kol_transit.status == ToolStatus.UNSUPPORTED
    assert r_kol_transit.error_code == "NO_KOLKATA_RIDERSHIP"
    assert r_kol_transit.city_scope == ["kolkata"]

    # PEMS-BAY must NOT silently substitute METR-LA
    r_pems = executor.execute("traffic_analytics", {"dataset_id": "pems_bay"})
    assert r_pems.status == ToolStatus.UNAVAILABLE
    assert r_pems.error_code == "PEMS_BAY_UNAVAILABLE"

    r_pems_fc = executor.execute(
        "traffic_forecast",
        {"dataset_id": "pems_bay", "sensor_id": "716328", "horizon_minutes": 15},
    )
    assert r_pems_fc.status == ToolStatus.UNAVAILABLE
    assert r_pems_fc.error_code == "PEMS_BAY_UNAVAILABLE"


def test_live_all_14_tools_real_warehouse_and_models() -> None:
    executor = _executor()

    # 1. dataset_availability
    r1 = executor.execute("dataset_availability", {"city": "all"})
    assert r1.status == ToolStatus.OK
    assert len(r1.data["datasets"]) >= 10
    assert len(r1.data["unavailable_datasets"]) >= 3

    # 2. time_series_summary (Kolkata weather, OpenAQ, NYC MTA)
    r2_wx = executor.execute(
        "time_series_summary",
        {
            "dataset_id": "kolkata_weather_hourly",
            "metric": "temperature_2m",
            "start_date": "2024-05-01",
            "end_date": "2024-05-31",
        },
    )
    assert r2_wx.status == ToolStatus.OK
    assert r2_wx.units == {"temperature_2m": "°C"}
    assert r2_wx.data["total_rows"] > 700
    assert r2_wx.data["mean"] is not None

    r2_oaq = executor.execute(
        "time_series_summary",
        {"dataset_id": "kolkata_openaq", "metric": "pm25", "entity_id": "716"},
    )
    assert r2_oaq.status in {ToolStatus.OK, ToolStatus.UNAVAILABLE}
    assert r2_oaq.units == {"pm25": "µg/m³"}

    r2_nyc = executor.execute(
        "time_series_summary",
        {"dataset_id": "nyc_mta_ridership", "metric": "ridership", "entity_id": "1"},
    )
    assert r2_nyc.status == ToolStatus.OK
    assert r2_nyc.city_scope == ["nyc"]
    assert r2_nyc.data["total_rows"] > 1000

    # 3. weather_eda_summary
    r3 = executor.execute(
        "weather_eda_summary",
        {"scope": "full_year_2024", "variable": "temperature_2m"},
    )
    assert r3.status == ToolStatus.OK
    assert r3.city_scope == ["kolkata"]

    # 4. air_quality_analytics
    r4 = executor.execute(
        "air_quality_analytics",
        {"pollutant": "pm25", "include_ground_truth": True, "include_evaluation": True},
    )
    assert r4.status == ToolStatus.OK
    assert "REAL_OBSERVED" in r4.provenance_badges
    assert any("21/24" in lim for lim in r4.limitations)

    # 5. air_quality_forecast
    r5 = executor.execute(
        "air_quality_forecast",
        {"pollutant": "pm25", "horizon_hours": 1},
    )
    assert r5.status == ToolStatus.OK
    assert r5.city_scope == ["kolkata"]

    # 6. traffic_analytics (LA METR-LA)
    r6 = executor.execute("traffic_analytics", {"dataset_id": "metr_la", "horizon_minutes": 15})
    assert r6.status == ToolStatus.OK
    assert r6.city_scope == ["la"]
    assert r6.units == {"speed": "mph"}

    # 7. traffic_forecast (LA METR-LA)
    r7 = executor.execute(
        "traffic_forecast",
        {"dataset_id": "metr_la", "sensor_id": "716328", "horizon_minutes": 15},
    )
    assert r7.status == ToolStatus.OK
    assert r7.city_scope == ["la"]

    # 8. transit_analytics (NYC + Kolkata static)
    r8_nyc = executor.execute("transit_analytics", {"city": "nyc", "limit": 5})
    assert r8_nyc.status == ToolStatus.OK
    assert r8_nyc.city_scope == ["nyc"]

    r8_kol = executor.execute("transit_analytics", {"city": "kolkata", "limit": 5})
    assert r8_kol.status == ToolStatus.OK
    assert r8_kol.city_scope == ["kolkata"]
    assert "STATIC_INFRASTRUCTURE" in r8_kol.provenance_badges

    # 9. transit_demand_forecast (NYC + M8 XAI)
    r9 = executor.execute(
        "transit_demand_forecast",
        {"city": "nyc", "station_complex_id": "1", "horizon_hours": 1, "include_xai": True},
    )
    assert r9.status == ToolStatus.OK
    assert "xai_explanation" in r9.data

    # 10. model_evaluation_summary (all 3 domains)
    for dom in ("traffic", "air_quality", "transit"):
        r10 = executor.execute("model_evaluation_summary", {"domain": dom})
        assert r10.status == ToolStatus.OK

    # 11. flood_susceptibility
    r11 = executor.execute("flood_susceptibility", {"limit": 5, "include_contributions": True})
    assert r11.status == ToolStatus.OK
    assert r11.data["is_flood_probability"] is False
    assert "RULE_BASED_INDEX" in r11.provenance_badges

    # 12. road_exposure_analytics
    r12 = executor.execute("road_exposure_analytics", {"limit": 5})
    assert r12.status == ToolStatus.OK
    assert r12.data["case_a_accident_hotspots_available"] is False
    assert r12.data["accident_record_count"] == 0
    assert r12.data["assessment_mode"] == "CASE_B_RELATIVE_ROAD_RISK"

    # 13. scenario_catalog
    r13 = executor.execute("scenario_catalog", {"pollutant": "pm25"})
    assert r13.status == ToolStatus.OK

    # 14. scenario_simulation (NYC MTA bounded perturbation)
    r14 = executor.execute(
        "scenario_simulation",
        {
            "domain": "nyc_transit",
            "entity_id": "1",
            "horizon": 1,
            "variable": "temperature_2m",
            "op": "delta",
            "value": 2.0,
        },
    )
    assert r14.status == ToolStatus.OK
    assert "MODEL_BASED_SENSITIVITY_ESTIMATE" in r14.provenance_badges


def test_timeouts_crash_isolation_batch_cap_and_missing_db() -> None:
    class _EmptyInput(BaseModel):
        pass

    reg = AnalyticalToolRegistry()

    def _slow(_: BaseModel) -> ToolResult:
        time.sleep(0.4)
        return ToolResult(tool_name="slow", status=ToolStatus.OK, domain="test")

    def _boom(_: BaseModel) -> ToolResult:
        raise RuntimeError("secret path C:\\Users\\Example\\file.db exploded")

    reg.register(
        tool_name="slow",
        description="Sleeps past timeout",
        domain="test",
        city_scope=["platform"],
        provenance_badges=["SYSTEM_METADATA"],
        approved_views=[],
        input_model=_EmptyInput,
        handler=_slow,
    )
    reg.register(
        tool_name="boom",
        description="Raises exception",
        domain="test",
        city_scope=["platform"],
        provenance_badges=["SYSTEM_METADATA"],
        approved_views=[],
        input_model=_EmptyInput,
        handler=_boom,
    )

    executor = ToolExecutor(
        reg,
        config=ToolExecutionConfig(timeout_seconds=0.1, max_calls_per_turn=2),
    )

    r_timeout = executor.execute("slow", {})
    assert r_timeout.status == ToolStatus.TIMEOUT
    assert r_timeout.error_code == "TOOL_TIMEOUT"

    r_err = executor.execute("boom", {})
    assert r_err.status == ToolStatus.ERROR
    assert "C:\\" not in (r_err.error_message or "")

    # Batch cap enforcement
    batch = executor.execute_batch(
        [
            ToolCallRequest(tool_name="boom"),
            ToolCallRequest(tool_name="boom"),
            ToolCallRequest(tool_name="boom"),
        ]
    )
    assert len(batch) == 3
    assert batch[2].status == ToolStatus.VALIDATION_ERROR
    assert batch[2].error_code == "MAX_CALLS_EXCEEDED"

    # Missing DuckDB handled cleanly
    missing_reg = build_default_tool_registry(duckdb_path=Path("nonexistent_warehouse_m10_5.duckdb"))
    r_missing = ToolExecutor(missing_reg).execute("dataset_availability", {"city": "kolkata"})
    assert r_missing.status == ToolStatus.UNAVAILABLE
    assert r_missing.error_code == "ARTIFACT_UNAVAILABLE"

    # Direct query helper rejects invalid entity filter safely
    with pytest.raises(FileNotFoundError):
        query_time_series_summary(
            Path("nonexistent_warehouse_m10_5.duckdb"),
            dataset_id="kolkata_weather_hourly",
            metric="temperature_2m",
        )
