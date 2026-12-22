# M1.3.3 — Elevation Data (Copernicus DEM GLO-30)

## Source & License
- **Source**: **Copernicus DEM GLO-30** Cloud-Optimized GeoTIFF (COG) via AWS Open Data
- **URL**: `https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N22_00_E088_00_DEM/Copernicus_DSM_COG_10_N22_00_E088_00_DEM.tif`
- **License**: Open Copernicus DEM License (free global access, no API key required)
- **Ingestion Method**: Windowed HTTP range read via `rasterio.windows.from_bounds` so **only the Kolkata bounding box** is downloaded (~4.17 MB raw clipped GeoTIFF).

## Verified Kolkata Subset Metadata
- **CRS**: `EPSG:4326`
- **Shape**: `1152 × 1080` (`1,244,160` valid pixels, `0` nodata)
- **Approx. Resolution**: `28.55 m × 30.71 m`
- **Elevation (`m`)**: min `-8.15`, p10 `1.923`, median `5.605`, mean `5.806`, p90 `10.103`, max `38.86`
- **Derived Slope (`deg`)**: min `0.0`, median `1.728`, mean `2.154`, p90 `4.582`, max `27.392`

## Critical Limitation
**Copernicus DEM GLO-30 is a Digital Surface Model (DSM), NOT a bare-earth DTM.** Buildings and tree canopy elevate apparent ground heights in dense Kolkata neighborhoods. **Elevation alone does NOT predict flooding.**
