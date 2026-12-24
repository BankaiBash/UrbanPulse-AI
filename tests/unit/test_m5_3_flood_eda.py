"""Unit tests for Module 5.3 Flood Exploratory Spatial Analysis."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import Polygon

from urbanpulse.flood.exploratory import (
    _render_ward_choropleth_svg,
    _summarize_numeric,
    analyze_rainfall_seasonality,
)


def test_summarize_numeric_and_svg_choropleth(tmp_path: Path) -> None:
    s = pd.Series([1.0, 2.0, 3.0, 4.0, None])
    res = _summarize_numeric(s, variable="test", unit="m")
    assert res["count"] == 4
    assert res["mean"] == 2.5

    gdf = gpd.GeoDataFrame(
        {
            "ward_id": ["1", "2"],
            "twi_mean": [7.5, None],
            "geometry": [
                Polygon([(88.3, 22.5), (88.35, 22.5), (88.35, 22.55), (88.3, 22.55)]),
                Polygon([(88.35, 22.5), (88.4, 22.5), (88.4, 22.55), (88.35, 22.55)]),
            ],
        },
        crs="EPSG:4326",
    )
    svg_path = tmp_path / "test_map.svg"
    _render_ward_choropleth_svg(gdf, "twi_mean", "Test Map", "TWI", svg_path)
    assert svg_path.exists()
    content = svg_path.read_text(encoding="utf-8")
    assert "<svg" in content
    assert 'fill="#E2E8F0"' in content  # NULL ward rendered in neutral missing fill


def test_analyze_rainfall_seasonality_on_synthetic_year(tmp_path: Path) -> None:
    ts = pd.date_range("2024-01-01T00:00:00+05:30", periods=8784, freq="1h")
    precip = pd.Series(0.0, index=ts)
    precip[ts.month == 7] = 1.0  # 744 mm in July monsoon
    df = pd.DataFrame({"timestamp_local": ts, "precipitation": precip.to_numpy()})
    pq = tmp_path / "weather.parquet"
    df.to_parquet(pq, index=False)

    res = analyze_rainfall_seasonality(pq)
    assert res["annual_total_mm"] == 744.0
    monsoon = next(s for s in res["imd_seasonal"] if s["season"] == "Monsoon (Jun-Sep)")
    assert monsoon["share_of_annual_pct"] == 100.0
