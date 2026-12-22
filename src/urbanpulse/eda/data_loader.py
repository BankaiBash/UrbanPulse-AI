"""Read-only DuckDB data loaders with explicit scope allowlisting and provenance preservation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import duckdb
import pandas as pd

from urbanpulse.common.config import get_paths
from urbanpulse.common.provenance import DataType
from urbanpulse.eda.models import DatasetProvenance, DatasetScope, LoadedDataset
from urbanpulse.eda.validation import InvalidColumnError, validate_columns_present, validate_scope


@dataclass(frozen=True)
class ScopeSpec:
    """Static definition mapping an allowlisted scope to its DuckDB view & provenance."""

    scope: DatasetScope
    dataset_id: str
    warehouse_view: str
    data_type: DataType
    availability_status: str
    source: str
    timestamp_col: str | None
    is_long_format: bool
    default_units: dict[str, str]
    limitations: tuple[str, ...]
    caveats: tuple[str, ...]


SCOPE_ALLOWLIST: dict[DatasetScope, ScopeSpec] = {
    DatasetScope.PILOT_JAN_2025: ScopeSpec(
        scope=DatasetScope.PILOT_JAN_2025,
        dataset_id="weather_observations",
        warehouse_view="weather_observations",
        data_type=DataType.HISTORICAL,
        availability_status="AVAILABLE",
        source="Open-Meteo Historical Weather API (ECMWF ERA5)",
        timestamp_col="observed_at_local",
        is_long_format=True,
        default_units={
            "temperature_2m": "°C",
            "relative_humidity_2m": "%",
            "precipitation": "mm",
            "rain": "mm",
            "wind_speed_10m": "km/h",
            "wind_direction_10m": "°",
            "surface_pressure": "hPa",
            "cloud_cover": "%",
        },
        limitations=(
            "30-day January 2025 winter pilot (720 hourly timestamps × 8 variables = 5,760 rows).",
            "Cannot support seasonal comparisons or multi-year climate trend claims.",
            "Single ~25 km ERA5 grid cell over Central Kolkata — not ward-level weather.",
        ),
        caveats=(
            "Hourly observations are temporally autocorrelated; standard i.i.d. p-values are exploratory only.",
            "Do not combine silently with full_year_2024.",
        ),
    ),
    DatasetScope.FULL_YEAR_2024: ScopeSpec(
        scope=DatasetScope.FULL_YEAR_2024,
        dataset_id="kolkata_weather_hourly",
        warehouse_view="kolkata_weather_hourly",
        data_type=DataType.HISTORICAL,
        availability_status="AVAILABLE",
        source="Open-Meteo Historical Weather API (ECMWF ERA5, Full-Year 2024)",
        timestamp_col="timestamp_local",
        is_long_format=False,
        default_units={
            "temperature_2m": "°C",
            "relative_humidity_2m": "%",
            "dewpoint_2m": "°C",
            "apparent_temperature": "°C",
            "precipitation": "mm",
            "rain": "mm",
            "surface_pressure": "hPa",
            "cloud_cover": "%",
            "shortwave_radiation": "W/m²",
            "wind_speed_10m": "km/h",
            "wind_direction_10m": "°",
            "wind_gusts_10m": "km/h",
        },
        limitations=(
            "Single leap year (2024, 8,784 hourly rows); supports seasonal comparisons within 2024, not multi-year trends.",
            "Single ERA5 grid cell centered on Central Kolkata — not ward-level micro-climate.",
        ),
        caveats=(
            "Explicitly distinct from pilot_jan_2025 (weather_observations).",
            "Hourly observations are temporally autocorrelated.",
        ),
    ),
    DatasetScope.CAMS_JAN_2025: ScopeSpec(
        scope=DatasetScope.CAMS_JAN_2025,
        dataset_id="kolkata_air_quality_cams",
        warehouse_view="kolkata_air_quality_cams",
        data_type=DataType.MODEL_PREDICTED,
        availability_status="AVAILABLE",
        source="Open-Meteo Air Quality API (ECMWF Copernicus CAMS Global ~45 km)",
        timestamp_col="timestamp_local",
        is_long_format=False,
        default_units={
            "pm2_5": "µg/m³",
            "pm10": "µg/m³",
            "nitrogen_dioxide": "µg/m³",
            "sulphur_dioxide": "µg/m³",
            "carbon_monoxide": "µg/m³",
            "ozone": "µg/m³",
            "dust": "µg/m³",
            "european_aqi": "index",
            "us_aqi": "index",
        },
        limitations=(
            "MODEL_PREDICTED global atmospheric model (~45 km grid), NOT ground-truth OpenAQ/CPCB station measurements.",
            "Covers January 2025 only (744 hourly rows); cannot establish annual or seasonal AQI patterns.",
        ),
        caveats=(
            "Ground-truth OpenAQ v3 observations remain PENDING_CREDENTIALS until OPENAQ_API_KEY is configured.",
        ),
    ),
    DatasetScope.H3_RES7: ScopeSpec(
        scope=DatasetScope.H3_RES7,
        dataset_id="kolkata_h3_res7",
        warehouse_view="kolkata_h3_res7",
        data_type=DataType.REAL_OBSERVED,
        availability_status="PARTIALLY_AVAILABLE",
        source="Derived H3 Res 7 grid over DataMeet KMC Wards & Copernicus DEM GLO-30",
        timestamp_col=None,
        is_long_format=False,
        default_units={
            "cell_area_km2": "km²",
            "elevation_mean_m": "m",
            "elevation_min_m": "m",
            "elevation_max_m": "m",
            "slope_mean_deg": "°",
            "road_length_km": "km",
            "waterway_length_km": "km",
        },
        limitations=(
            "OSM road_length_km and waterway_length_km are NULL (UNAVAILABLE — never zero).",
            "Copernicus DEM GLO-30 is a Digital Surface Model (DSM) including buildings and tree canopy.",
        ),
        caveats=("Cells may intersect multiple KMC wards; see v_kolkata_h3_res7_wards for exact overlap weights.",),
    ),
    DatasetScope.H3_RES8: ScopeSpec(
        scope=DatasetScope.H3_RES8,
        dataset_id="kolkata_h3_res8",
        warehouse_view="kolkata_h3_res8",
        data_type=DataType.REAL_OBSERVED,
        availability_status="PARTIALLY_AVAILABLE",
        source="Derived H3 Res 8 grid over DataMeet KMC Wards & Copernicus DEM GLO-30",
        timestamp_col=None,
        is_long_format=False,
        default_units={
            "cell_area_km2": "km²",
            "elevation_mean_m": "m",
            "elevation_min_m": "m",
            "elevation_max_m": "m",
            "slope_mean_deg": "°",
            "road_length_km": "km",
            "waterway_length_km": "km",
        },
        limitations=(
            "OSM road_length_km and waterway_length_km are NULL (UNAVAILABLE — never zero).",
            "Copernicus DEM GLO-30 is a Digital Surface Model (DSM) including buildings and tree canopy.",
        ),
        caveats=("Cells may intersect multiple KMC wards; see v_kolkata_h3_res8_wards for exact overlap weights.",),
    ),
    DatasetScope.WARDS: ScopeSpec(
        scope=DatasetScope.WARDS,
        dataset_id="kolkata_wards",
        warehouse_view="kolkata_wards",
        data_type=DataType.REAL_OBSERVED,
        availability_status="AVAILABLE",
        source="DataMeet Municipal Spatial Data (KMC legacy wards)",
        timestamp_col=None,
        is_long_format=False,
        default_units={"area_km2": "km²"},
        limitations=(
            "Legacy 141 KMC ward polygons (excludes newer wards 142–144 in Joka).",
            "No ward-level weather observations exist in the warehouse.",
        ),
        caveats=("1 polygon repaired transparently via shapely.make_valid during M1.3 ingestion.",),
    ),
}


def list_supported_scopes() -> list[DatasetScope]:
    """Return all allowlisted dataset scopes."""
    return list(SCOPE_ALLOWLIST.keys())


def get_scope_spec(scope: str | DatasetScope) -> ScopeSpec:
    """Return ScopeSpec for a validated DatasetScope."""
    validated = validate_scope(scope)
    return SCOPE_ALLOWLIST[validated]


def _get_view_columns(con: duckdb.DuckDBPyConnection, view_name: str) -> list[str]:
    rows = con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ? ORDER BY ordinal_position",
        [view_name],
    ).fetchall()
    return [str(r[0]) for r in rows]


def load_scope_dataset(
    scope: str | DatasetScope,
    *,
    columns: list[str] | None = None,
    parameter: str | None = None,
    exclude_geometry: bool = True,
    root: Path | None = None,
) -> LoadedDataset:
    """Load an allowlisted dataset scope from the existing DuckDB warehouse (read-only).

    Never accepts arbitrary table names or raw SQL; preserves NULL values and provenance.
    """
    spec = get_scope_spec(scope)
    db_path = get_paths(root).warehouse_db
    if not db_path.exists():
        raise FileNotFoundError(f"DuckDB warehouse not found: {db_path}")

    with duckdb.connect(str(db_path), read_only=True) as con:
        schema_cols = _get_view_columns(con, spec.warehouse_view)
        if not schema_cols:
            raise FileNotFoundError(
                f"Warehouse view '{spec.warehouse_view}' does not exist in {db_path}."
            )

        selected_cols = list(schema_cols)
        if exclude_geometry and "geometry" in selected_cols:
            selected_cols = [c for c in selected_cols if c != "geometry"]

        if columns is not None:
            missing = [c for c in columns if c not in schema_cols]
            if missing:
                raise InvalidColumnError(
                    f"Requested column(s) {missing} not in '{spec.warehouse_view}'. "
                    f"Available: {schema_cols}"
                )
            selected_cols = list(columns)

        quoted_cols = ", ".join(f'"{c}"' for c in selected_cols)
        # Safe: view_name comes strictly from SCOPE_ALLOWLIST and columns from information_schema
        if parameter is not None and spec.is_long_format:
            query = f'SELECT {quoted_cols} FROM "{spec.warehouse_view}" WHERE LOWER(parameter) = LOWER(?)'
            df = con.execute(query, [parameter]).df()
        else:
            query = f'SELECT {quoted_cols} FROM "{spec.warehouse_view}"'
            df = con.execute(query).df()

        # Build exact provenance metadata
        distinct_ts: int | None = None
        cov_start: str | None = None
        cov_end: str | None = None
        if spec.timestamp_col and spec.timestamp_col in df.columns and not df.empty:
            ts_series = pd.to_datetime(df[spec.timestamp_col], errors="coerce").dropna()
            if not ts_series.empty:
                distinct_ts = int(ts_series.nunique())
                cov_start = ts_series.min().isoformat()
                cov_end = ts_series.max().isoformat()

        if spec.is_long_format and "parameter" in df.columns:
            avail_vars = sorted(str(v) for v in df["parameter"].dropna().unique())
            units_map = dict(spec.default_units)
            if "unit" in df.columns:
                for p_val, u_val in (
                    df[["parameter", "unit"]].dropna().drop_duplicates().itertuples(index=False)
                ):
                    units_map[str(p_val)] = str(u_val)
        else:
            avail_vars = [c for c in selected_cols if c in spec.default_units or pd.api.types.is_numeric_dtype(df[c])]
            units_map = {k: v for k, v in spec.default_units.items() if k in selected_cols}

    provenance = DatasetProvenance(
        dataset_id=spec.dataset_id,
        dataset_scope=spec.scope,
        warehouse_view=spec.warehouse_view,
        data_type=spec.data_type,
        availability_status=spec.availability_status,
        source=spec.source,
        row_count=int(len(df)),
        distinct_timestamps=distinct_ts,
        temporal_coverage_start=cov_start,
        temporal_coverage_end=cov_end,
        available_variables=avail_vars,
        units=units_map,
        limitations=list(spec.limitations),
        caveats=list(spec.caveats),
    )
    return LoadedDataset(df=df, provenance=provenance)


def load_scope_variable_series(
    scope: str | DatasetScope,
    variable: str,
    *,
    root: Path | None = None,
) -> tuple[pd.Series, str | None, DatasetProvenance]:
    """Extract a single named numeric variable series + unit + provenance for any allowlisted scope."""
    spec = get_scope_spec(scope)
    if spec.is_long_format:
        loaded = load_scope_dataset(spec.scope, parameter=variable, root=root)
        if loaded.df.empty:
            raise InvalidColumnError(
                f"Parameter '{variable}' not found in long-form scope '{spec.scope.value}'."
            )
        unit = loaded.provenance.units.get(variable)
        return loaded.df["value"], unit, loaded.provenance

    loaded = load_scope_dataset(spec.scope, root=root)
    validate_columns_present(loaded.df, [variable])
    unit = loaded.provenance.units.get(variable)
    return loaded.df[variable], unit, loaded.provenance
