# UrbanPulse AI — M2.5 Implementation Report
## Geospatial Exploratory Data Intelligence

**Stage:** Module 2 — M2.5  
**Scope:** Reusable geospatial EDA engine (`src/urbanpulse/eda/geospatial.py`), typed Pydantic v2 geospatial models (`src/urbanpulse/eda/models.py`), deterministic synthetic unit tests, and real Kolkata warehouse + Copernicus GLO-30 integration tests.  
**Boundary:** Backend analytical library only — no FastAPI endpoints, no frontend changes, no Module 1 modifications, no new dependencies added.

---

## 1. Architecture & Files Created / Modified

| File | Action | Responsibility |
|---|---|---|
| `src/urbanpulse/eda/geospatial.py` | Created | Spatial geometry/CRS/duplicate/intersection validation, rasterio zonal ward terrain extraction, ward-level spatial summaries, H3 Res 7 & Res 8 summaries & cross-resolution comparison, Global Moran's I (Queen contiguity & H3 k=1 ring with deterministic permutation inference), and spatial attribute correlation analysis |
| `src/urbanpulse/eda/models.py` | Modified | Added 8 typed Pydantic v2 models (`SpatialValidationReport`, `WardTerrainRecord`, `WardSpatialSummaryResult`, `H3SpatialSummaryResult`, `H3ResolutionComparisonResult`, `MoransIResult`, `SpatialRelationshipItem`, `SpatialRelationshipsResult`) |
| `src/urbanpulse/eda/__init__.py` | Modified | Exported all M2.5 models and functions in `__all__` |
| `tests/unit/test_m2_5_geospatial_eda.py` | Created | 6 deterministic synthetic-geometry unit tests covering invalid/duplicate/empty/null/MultiPolygon geometries, CRS checks, metric area calculation, H3 intersection integrity, NULL preservation, Moran's I exactness/reproducibility/isolated-unit/constant/low-coverage guards, and spatial correlations |
| `tests/integration/test_m2_5_warehouse_geospatial.py` | Created | 3 real Kolkata warehouse & Copernicus GLO-30 integration tests independently cross-checking rasterio zonal stats, H3 resolution ratios, intersection consistency, Moran's I, and NULL OSM suppression |

---

## 2. Statistical & Geospatial Methodology

### 2.1 Spatial Validation (`validate_geodataframe`, `audit_spatial_dataset`, `audit_h3_ward_intersections`)
- Checks CRS against `EPSG:4326` (`MISSING_CRS` / `UNEXPECTED_CRS` warnings without silent reprojection).
- Reports `valid_geometry_count`, `invalid_geometry_count`, `empty_geometry_count`, `null_geometry_count`, `invalid_feature_ids`, geometry type distribution (`Polygon` / `MultiPolygon`), historical `was_geometry_repaired` provenance counts, and canonical WKB duplicate geometries — **never** silently deleting or repairing invalid geometries.
- Computes metric areas in `EPSG:32645` (UTM Zone 45N) over valid non-empty polygons, WGS84 bounding boxes, column-level missing counts, and 100%-NULL unavailable columns (`road_length_km`, `waterway_length_km`).
- Audits H3–ward intersection tables (`v_kolkata_h3_res7_wards`, `v_kolkata_h3_res8_wards`) for orphan cell/ward references, overlap percentage bounds `[0, 100]`, and `ward_count` consistency.

### 2.2 Ward-Level Terrain Zonal Statistics (`extract_ward_terrain_dataframe`, `analyze_kolkata_wards`)
- Computes exact polygon-clipped zonal statistics (`mean`, `median`, `min`, `max`, `std`, `valid_pixels`, `coverage_pct`) from the local Copernicus GLO-30 DSM GeoTIFF (`kolkata_copernicus_glo30_clipped.tif`) and derived slope GeoTIFF (`kolkata_slope_degrees.tif`) via `rasterio.mask.mask(..., crop=True, filled=False)`.
- Distinguishes measured raster-derived terrain attributes from unavailable domains (`osm_roads`, `osm_waterways`, `ward_level_weather`) and attaches `COPERNICUS_DSM_CAVEAT`.

### 2.3 H3 Spatial Analysis & Resolution Comparison (`analyze_h3_grid`, `compare_h3_resolutions`)
- Quantifies cell counts, total area, single-ward / multi-ward / zero-ward distributions, multi-ward share of ward-intersecting cells, `max_wards_per_cell`, elevation/slope coverage and descriptive distributions, and explicit `NULL` counts for `road_length_km` and `waterway_length_km`.
- Compares Res 7 (`195`) against Res 8 (`1,365`), highlighting scale ratios and the Modifiable Areal Unit Problem (MAUP).

### 2.4 Spatial Weights & Global Moran's I (`build_queen_weights`, `build_h3_neighbor_weights`, `compute_morans_i`)
- **Ward polygons:** Queen contiguity (shared edge or vertex) constructed via GeoPandas STRtree spatial index (`sindex.query(..., predicate="intersects")`), supporting both `Polygon` and `MultiPolygon`.
- **H3 grids:** Exact `k=1` hexagonal ring neighbors via `h3.grid_disk(cell_id, 1)` intersected with observed study-area cells.
- **Weight Normalization & Isolated Units:** Row-standardized weights ($\sum_j w_{ij} = 1$ for every connected unit, so $S_0 = n_{\text{connected}}$). Isolated spatial units (0 valid neighbors) are explicitly counted, flagged via `ISOLATED_SPATIAL_UNITS`, and excluded from row-standardized weights.
- **Coverage & Variance Guards:** Refuses computation (`computed = False`, `MORANS_I_SUPPRESSED`) when valid spatial coverage `< 50%`, valid units `< 5`, connected units `< 3`, or variance is zero (`CONSTANT_SPATIAL_VARIABLE`).
- **Formula & Deterministic Permutation Test:**
  $$I = \frac{n}{S_0}\cdot\frac{z^\top W z}{z^\top z}, \qquad E[I] = -\frac{1}{n - 1}$$
  Significance uses a deterministic two-sided permutation test (`np.random.default_rng(random_seed)`, default `999` permutations, `seed=42`):
  $$p_{\text{pseudo}} = \frac{\#\{|I_{\text{perm}} - E[I]| \ge |I_{\text{obs}} - E[I]|\} + 1}{M + 1}$$
- Always attaches `SPATIAL_AUTOCORRELATION_NON_CAUSAL` noting that clustering is non-causal and motivates spatial block cross-validation in downstream ML modules.

---

## 3. Actual Kolkata Warehouse Findings

### 3.1 Spatial Validation & Intersection Integrity

| Scope | Features | CRS | Valid / Invalid / Repaired | Total Area (km²) | Intersections (Consistent?) | Unavailable (`100% NULL`) Columns |
|---|---:|---|---|---:|---|---|
| `wards` | 141 | `EPSG:4326` | 141 / 0 / 1 *(M1.3)* | 186.574 | — | None |
| `h3_res7` | 195 | `EPSG:4326` | 195 / 0 / 0 | 1,095.809 | 340 (`True`, 0 orphans) | `road_length_km`, `waterway_length_km` |
| `h3_res8` | 1,365 | `EPSG:4326` | 1,365 / 0 / 0 | 1,095.822 | 815 (`True`, 0 orphans) | `road_length_km`, `waterway_length_km` |

### 3.2 Ward-Level Terrain Summary (`141` KMC Wards, `100%` Copernicus GLO-30 Coverage)
- **Area:** Mean `1.323 km²`, median `0.888 km²`, range `0.164–11.943 km²` (total `186.573 km²`).
- **DSM Elevation (mean per ward):** Mean `9.11 m`, median `9.13 m`, std `2.16 m`, range `3.04–17.34 m`.
  - Lowest mean elevation wards: **Ward 108** (`3.04 m`, `11.94 km²`, East Kolkata Wetlands fringe), **Ward 109** (`4.08 m`, `7.10 km²`), **Ward 57** (`5.44 m`), **Ward 107** (`5.44 m`), **Ward 58** (`5.63 m`, `10.81 km²`).
  - Highest apparent DSM elevation wards: **Ward 42** (`17.34 m`, `0.32 km²`, dense Burrabazar core), **Ward 23** (`16.37 m`, `0.16 km²`).
- **Slope (mean per ward):** Mean `2.96°`, median `2.83°`, std `0.83°`, range `1.45°–6.22°`.

### 3.3 H3 Resolution 7 vs. Resolution 8 Comparison
- **Scale ratio:** `1,365 / 195 = 7.0×` cell count; mean cell area drops from `5.620 km²` (Res 7) to `0.803 km²` (Res 8).
- **Multi-ward overlap:** `46/58` (`79.31%`, max `21` wards/cell) at Res 7 vs. `215/295` (`72.88%`, max `8` wards/cell) at Res 8 (`-6.43` percentage-point reduction).
- **MAUP terrain variance:** Elevation std increases from `2.007 m` (Res 7) to `2.355 m` (Res 8, `+0.348 m`); slope std increases from `0.606°` to `0.778°`.
- **OSM NULL preservation:** `195/195` (Res 7) and `1,365/1,365` (Res 8) cells preserve `NULL` for `road_length_km` and `waterway_length_km`.

### 3.4 Global Moran's I Results (`999` Permutations, `seed=42`, Row-Standardized)

| Scope | Variable | Weights | Connected / Isolated | Mean Neighbors | Moran's $I$ | $E[I]$ | $z_{\text{perm}}$ | Pseudo-$p$ | Pattern |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| `wards` | `elevation_mean_m` | Queen contiguity | 141 / 0 | 5.31 | **+0.7387** | -0.0071 | +14.12 | 0.001 | `CLUSTERED` |
| `wards` | `slope_mean_deg` | Queen contiguity | 141 / 0 | 5.31 | **+0.6068** | -0.0071 | +11.78 | 0.001 | `CLUSTERED` |
| `wards` | `area_km2` | Queen contiguity | 141 / 0 | 5.31 | **+0.2887** | -0.0071 | +6.55 | 0.001 | `CLUSTERED` |
| `h3_res7` | `elevation_mean_m` | H3 k=1 ring | 195 / 0 | 5.43 | **+0.7362** | -0.0052 | +17.15 | 0.001 | `CLUSTERED` |
| `h3_res7` | `slope_mean_deg` | H3 k=1 ring | 195 / 0 | 5.43 | **+0.5837** | -0.0052 | +13.43 | 0.001 | `CLUSTERED` |
| `h3_res8` | `elevation_mean_m` | H3 k=1 ring | 1,365 / 0 | 5.78 | **+0.7468** | -0.0007 | +46.20 | 0.001 | `CLUSTERED` |
| `h3_res8` | `slope_mean_deg` | H3 k=1 ring | 1,365 / 0 | 5.78 | **+0.6059** | -0.0007 | +37.34 | 0.001 | `CLUSTERED` |
| `h3_res8` | `road_length_km` | H3 k=1 ring | 0 / 0 *(0% cov.)* | — | `NULL` | — | — | — | Suppressed |

### 3.5 Spatial Attribute Relationships

| Scope | X vs. Y | Valid Pairs | Pearson $r$ | Spearman $\rho$ | Exploratory Note |
|---|---|---:|---:|---:|---|
| `wards` | `area_km2` vs. `elevation_mean_m` | 141 | -0.5522 | -0.7241 | Smaller central wards show higher apparent DSM surface height |
| `wards` | `elevation_mean_m` vs. `slope_mean_deg` | 141 | +0.6844 | +0.6684 | Higher DSM surface wards exhibit steeper local surface gradients |
| `wards` | `area_km2` vs. `slope_mean_deg` | 141 | -0.2754 | -0.4095 | Larger eastern peripheral wards are flatter |
| `h3_res7` | `elevation_mean_m` vs. `slope_mean_deg` | 195 | +0.7989 | +0.7840 | Consistent across scales (non-causal) |
| `h3_res8` | `elevation_mean_m` vs. `slope_mean_deg` | 1,365 | +0.7646 | +0.7528 | Consistent across scales (non-causal) |

---

## 4. Provenance & Limitations

1. **Copernicus GLO-30 is a DSM (Not Bare-Earth DTM):** Urban buildings, flyovers, and canopy elevate apparent surface height and local surface slope in dense central Kolkata wards (e.g., Wards 42 and 23).
2. **Unavailable Spatial Domains:** OSM roads (`kolkata_roads`) and waterways (`kolkata_waterways`) remain `UNAVAILABLE` (`NULL` in H3); no verified ward-level weather observations exist.
3. **Legacy KMC Ward Extent:** Covers the 141 legacy DataMeet KMC wards (`186.573 km²`), excluding newer Joka wards 142–144.
4. **Spatial Autocorrelation & MAUP:** Strong spatial clustering ($I \approx 0.74$) inflates nominal i.i.d. correlation p-values and requires spatial block cross-validation for downstream flood/spatial ML models.
