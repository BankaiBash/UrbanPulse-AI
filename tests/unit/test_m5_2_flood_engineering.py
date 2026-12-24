"""Unit tests for Module 5.2 Flood Geospatial Data Engineering."""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import Polygon

from urbanpulse.flood.data_engineering import _validate_spatial_gdf
from urbanpulse.flood.terrain import (
    compute_d8_twi,
    compute_laplacian_curvature,
    compute_morphological_sink_depth,
    compute_topographic_position_index,
)
from urbanpulse.geospatial.elevation import compute_slope_degrees


def test_terrain_derivatives_on_synthetic_basin() -> None:
    # 15x15 flat plane at 10.0m with a 3m deep pit in the center (7,7)
    elev = np.full((15, 15), 10.0, dtype=np.float64)
    elev[7, 7] = 7.0

    tpi = compute_topographic_position_index(elev, window_size=5)
    sink = compute_morphological_sink_depth(elev, window_size=5)
    curv = compute_laplacian_curvature(elev, dx_m=30.0, dy_m=30.0)

    # Center pit must have negative TPI, positive 3.0m sink depth, and positive/concave laplace
    assert float(tpi[7, 7]) < -2.5
    assert float(sink[7, 7]) == pytest.approx(3.0)
    assert float(sink[0, 0]) == pytest.approx(0.0)
    assert float(curv[7, 7]) > 0.0  # discrete laplacian at minimum > 0

    # D8 TWI on a sloped plane: downslope cells accumulate more area -> higher TWI
    y_idx = np.arange(10, dtype=np.float64)[:, None]
    sloped = 20.0 - 0.5 * y_idx + np.zeros((10, 10), dtype=np.float64)
    slope_deg = compute_slope_degrees(sloped, dx_m=30.0, dy_m=30.0)
    twi = compute_d8_twi(sloped, slope_deg, dx_m=30.0, dy_m=30.0)
    assert float(twi[9, 5]) > float(twi[0, 5])


def test_validate_spatial_gdf_rejects_non_wgs84() -> None:
    poly = Polygon([(88.3, 22.5), (88.4, 22.5), (88.4, 22.6), (88.3, 22.6)])
    gdf_utm = gpd.GeoDataFrame({"id": ["w1"], "geometry": [poly]}, crs="EPSG:32645")
    with pytest.raises(ValueError, match="EPSG:4326"):
        _validate_spatial_gdf(gdf_utm, "test_layer")
