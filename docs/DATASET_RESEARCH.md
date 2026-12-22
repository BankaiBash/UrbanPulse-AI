# UrbanPulse AI — Dataset Research Catalog

This catalog documents publicly accessible real-world datasets investigated for **UrbanPulse AI**, clearly separating **Kolkata, India** sources from **alternative-city benchmark datasets**.

> **Verification Legend**
> - **Verified (search-confirmed)**: Official source, URL, access model, and primary variables confirmed via web search on `2026-12-22`. Live HTTP download tests will run in Module 1.
> - **Partially verified**: Source exists and is documented, but specific station coverage, file sizes, or schema columns must be inspected directly after download/API key setup.
> - **Unverified / Unavailable**: No reliable public machine-readable dataset confirmed.
>
> **Important**: Dataset sizes and exact raw column headers that were not directly returned in documentation are marked `Verify on download` rather than guessed.

---

## Summary Table by Domain

| Domain | Primary Kolkata Source | Alternative Benchmark Source | Access / API Key | Verification |
| --- | --- | --- | --- | --- |
| 1. Traffic Speed & Congestion | No open city-wide speed feed; aggregate index + narrow junction study | METR-LA / PEMS-BAY (California, USA) | Free (no key for benchmark mirrors) | Verified (benchmark); Limited (Kolkata) |
| 2. Air Pollution & AQI | OpenAQ API v3 (aggregating CPCB/WBPCB) + CPCB CCR portal + Open-Meteo AQ (CAMS) | — | OpenAQ: free key required; CPCB: portal export; Open-Meteo: no key | Verified |
| 3. Historical Weather | Open-Meteo Historical Weather API (ERA5 / ERA5-Land) | — | No key (non-commercial) | Verified |
| 4. Rainfall | Open-Meteo precipitation, NASA GPM IMERG, UCSB CHIRPS | — | Open-Meteo/CHIRPS: no key; Earthdata: free account | Verified |
| 5. Elevation & Terrain | Copernicus DEM GLO-30 & SRTM GL1 (30m) via OpenTopography / NASA Earthdata | — | OpenTopography / Earthdata free account (depending on endpoint) | Verified |
| 6. Road Networks & Boundaries | OpenStreetMap (Overpass / Geofabrik Eastern Zone) + DataMeet KMC Wards | — | No key | Verified |
| 7. Flooding & Waterlogging | Research repos (`kolkata-flood-mapping`, `INDOFLOODS`, `India Flood Inventory`), Sentinel-1 SAR | Global/national flood inventories | No key (repo/Zenodo) | Partially verified |
| 8. Road Accidents | MoRTH / NCRB annual aggregates (`data.gov.in`) | NYC Motor Vehicle Collisions & UK STATS19 | NYC/UK: no key; `data.gov.in`: free key | Verified (alt.); Limited (Kolkata) |
| 9. Public Transport Ridership | No open granular ridership or maintained GTFS feed confirmed | NYC MTA Subway Hourly Ridership & TfL NUMBAT | Free (no key for MTA Open Data) | Verified (alt.); Unavailable (Kolkata) |

---

## 1. Traffic Speed and Congestion

### 1.1 Kolkata — TomTom Traffic Index (Summary Metrics)
- **Original Source**: TomTom
- **Verified URL**: https://www.tomtom.com/traffic-index/kolkata-traffic/
- **Geographic Coverage**: Kolkata, India (city-wide aggregate)
- **Historical Date Range**: Annual/recent summaries (exact history requires portal inspection)
- **Available Columns**: Summary metrics (average rush-hour speed, congestion level %, extra travel time per 10 km); not raw road-segment time series
- **Spatial Resolution**: City aggregate
- **Temporal Resolution**: Annual / aggregate rush-hour summary (raw API requires commercial TomTom MOVE)
- **Dataset Size**: Verify on access
- **Licence**: Proprietary web summary (commercial raw data via TomTom MOVE)
- **API Key Requirements**: Commercial license required for raw probe data
- **Download Method**: Web view only (not suitable for automated raw ingestion without paid plan)
- **ML Suitability**: **Low** — too aggregated for forecasting or corridor modeling
- **Limitations**: No open segment-level historical speed time series
- **Module**: Contextual reference only (Module 2/3)

### 1.2 Kolkata — Crowdsourced Trajectory Junction Study (Zenodo)
- **Original Source**: Academic repository (`Kolkata_Data_PMC_paper_TrafficCountEstimationUsingCrowdSourcedTrajectory`)
- **Verified URL**: Referenced on https://zenodo.org/ (exact DOI record: verify manually on Zenodo)
- **Geographic Coverage**: Single junction area (Webel More, Kolkata)
- **Historical Date Range**: Verify on download
- **Available Columns**: Car trajectory, traffic signal status, volume counts (exact headers: verify on download)
- **Spatial Resolution**: Single intersection
- **Temporal Resolution**: Short-study capture (verify on download)
- **Dataset Size**: Verify on download
- **Licence**: Verify on Zenodo record
- **API Key Requirements**: None
- **Download Method**: Direct Zenodo archive download
- **ML Suitability**: **Low-Medium** — useful for a narrow case study, not city-wide traffic forecasting
- **Limitations**: Single-junction scope; limited generalizability
- **Module**: Optional supplementary study (Module 3)

### 1.3 Alternative City Benchmark — METR-LA & PEMS-BAY (California, USA)
- **Original Source**: California Department of Transportation (Caltrans) Performance Measurement System (PeMS); benchmarked by DCRNN (`liyaguang/DCRNN`)
- **Verified URLs**:
  - https://github.com/liyaguang/DCRNN
  - https://zenodo.org/ (mirrored CSV/HDF5 records; verify exact DOI before Module 1 ingestion)
- **Geographic Coverage**: **Alternative city** — Los Angeles County highways (`METR-LA`) and San Francisco Bay Area highways (`PEMS-BAY`), USA
- **Historical Date Range**: Multi-month continuous loop-detector benchmark (exact start/end: verify on download)
- **Available Columns**: Timestamped sensor speed readings per loop detector ID + road-network adjacency matrix (exact headers: verify on download)
- **Spatial Resolution**: Highway sensor network nodes (loop detectors)
- **Temporal Resolution**: 5-minute intervals (standard DCRNN benchmark format; verify on download)
- **Dataset Size**: Verify on download
- **Licence**: Public domain underlying Caltrans data; DCRNN code typically LGPL-2.1 (check mirror license on Zenodo/GitHub)
- **API Key Requirements**: None
- **Download Method**: Direct download from GitHub/Zenodo mirror
- **ML Suitability**: **Very High** — industry-standard benchmark for spatio-temporal traffic speed forecasting
- **Limitations**: **Not Kolkata**; must be clearly labeled as `Alternative Benchmark City (California, USA)` in UI and docs
- **Module**: Module 3 (Traffic Congestion Forecasting), Module 8 (SHAP), Module 9 (Simulation)

---

## 2. Air Pollution and AQI

### 2.1 Kolkata — OpenAQ API v3 (Aggregating CPCB / WBPCB Stations)
- **Original Source**: OpenAQ (aggregating official Indian monitoring stations such as CPCB/WBPCB)
- **Verified URLs**:
  - API: `https://api.openaq.org/v3/locations?country=IN&locality=Kolkata`
  - Explorer: https://explore.openaq.org
- **Geographic Coverage**: Kolkata, India (multiple monitoring stations, e.g., Ballygunge, Jadavpur, Rabindra Bharati University — confirm active station list in Module 1)
- **Historical Date Range**: Multi-year rolling archive (varies by station/sensor; verify per sensor in Module 1)
- **Available Columns**: Location/sensor metadata, coordinates, parameter ID/name (`pm25`, `pm10`, and other gases where reported), timestamp, measurement value, units, license reference
- **Spatial Resolution**: Point monitoring stations across Kolkata
- **Temporal Resolution**: Hourly / daily aggregated endpoints (`/v3/sensors/{sensors_id}/measurements/hourly`)
- **Dataset Size**: Depends on date range queried (small-to-medium CSV/Parquet)
- **Licence**: Aggregator-hosted open data (typically CC BY 4.0 or upstream provider terms; verify programmatically via `/v3/licenses`)
- **API Key Requirements**: **Yes** — free API key via `X-API-Key` header
- **Download Method**: REST API (`GET` with pagination)
- **ML Suitability**: **Very High** — real, multi-station urban time series for forecasting and NAQI estimation
- **Limitations**: Sensor downtime/missingness varies by station; station density is sparse across outer suburbs
- **Module**: Module 1, Module 2, **Module 4 (Air Quality Forecasting)**, Module 8, Module 9

### 2.2 Kolkata — Central Pollution Control Board (CPCB) CCR Portal
- **Original Source**: Central Pollution Control Board (Government of India)
- **Verified URLs**:
  - https://airquality.cpcb.gov.in/
  - https://app.cpcbccr.com/ccr/#/caaqm-dashboard-all/caaqm-landing
- **Geographic Coverage**: Kolkata, India (official CAAQMS stations such as Victoria, Jadavpur, Bidhannagar, Fort William, Rabindra Sarobar, Ballygunge — verify current list on portal)
- **Historical Date Range**: Multi-year continuous archives (subject to station commissioning dates)
- **Available Columns**: Timestamp, station, PM2.5, PM10, NO₂, SO₂, CO, O₃, and additional station-reported parameters (exact export columns: verify on download)
- **Spatial Resolution**: Point stations
- **Temporal Resolution**: 15-minute, hourly, or daily averages (15-min exports often require small weekly chunks)
- **Dataset Size**: Verify on download
- **Licence**: Indian government public monitoring data (verify redistribution terms on portal)
- **API Key Requirements**: None (manual portal export; automated scraping not assumed)
- **Download Method**: Interactive web report export (CSV/Excel)
- **ML Suitability**: **Very High** — authoritative ground-truth observations for India
- **Limitations**: Manual export size limits; occasional gaps and calibration spikes
- **Module**: Module 1, Module 2, Module 4 (ground-truth validation / bulk archive)

### 2.3 Kolkata — Open-Meteo Air Quality API (CAMS Global Fallback / Enrichment)
- **Original Source**: Open-Meteo serving ECMWF Copernicus Atmosphere Monitoring Service (CAMS)
- **Verified URL**: `https://api.open-meteo.com/v1/air-quality`
- **Geographic Coverage**: Global (~0.4° / ~45 km resolution outside Europe, covering Kolkata)
- **Historical Date Range**: Forecast / recent historical archive (verify exact lookback window in Module 1)
- **Available Columns**: `pm2_5`, `pm10`, `nitrogen_dioxide`, `sulphur_dioxide`, `carbon_monoxide`, `ozone`, `ammonia`, `dust`, `aerosol_optical_depth`, `uv_index`, `european_aqi`, `us_aqi`
- **Spatial Resolution**: ~45 km gridded global model (coarse for intra-city variation)
- **Temporal Resolution**: Hourly
- **Dataset Size**: Small JSON/Parquet per coordinate
- **Licence**: CC BY 4.0 (attribution to Open-Meteo and Copernicus CAMS required); non-commercial free tier up to 10,000 API calls/day
- **API Key Requirements**: None (non-commercial)
- **Download Method**: REST API (`GET`)
- **ML Suitability**: **Medium (Complementary)** — gap-free modeled baseline/exogenous covariate, *not* a substitute for ground-truth Kolkata station sensors
- **Limitations**: Coarse spatial resolution (~45 km); model-derived estimates (`CAMS`), not direct ground measurements
- **Module**: Module 4 (exogenous feature / comparison baseline)

---

## 3. Historical Weather

### 3.1 Kolkata — Open-Meteo Historical Weather API (ERA5 / ERA5-Land)
- **Original Source**: Open-Meteo (aggregating ECMWF ERA5 / ERA5-Land reanalysis)
- **Verified URL**: `https://archive-api.open-meteo.com/v1/archive`
- **Geographic Coverage**: Global (query exact Kolkata coordinates, e.g., `22.57° N, 88.36° E`, or multi-point grid)
- **Historical Date Range**: 1940 to near-present (gap-free reanalysis)
- **Available Columns**:
  - Hourly: `temperature_2m`, `relative_humidity_2m`, `dewpoint_2m`, `apparent_temperature`, `vapour_pressure_deficit`, `precipitation`, `rain`, `wind_speed_10m`, `wind_speed_100m`, `wind_direction_10m`, `wind_gusts_10m`, `surface_pressure`, `cloud_cover`, `shortwave_radiation`, `soil_moisture_*`, `soil_temperature_*`, `et0_fao_evapotranspiration`, `weather_code`
  - Daily: `temperature_2m_max`, `temperature_2m_min`, `temperature_2m_mean`, `precipitation_sum`, `rain_sum`, `precipitation_hours`, `wind_speed_10m_max`, `wind_gusts_10m_max`, `wind_direction_10m_dominant`, `sunshine_duration`
- **Spatial Resolution**: Reanalysis grid (ERA5 / ERA5-Land resolution)
- **Temporal Resolution**: Hourly and daily
- **Dataset Size**: Very small per multi-year CSV/Parquet (tens of MBs)
- **Licence**: CC BY 4.0 (attribution required); free non-commercial tier up to 10,000 API calls/day
- **API Key Requirements**: None (non-commercial)
- **Download Method**: REST API (`GET`) returning JSON (easily saved to Parquet)
- **ML Suitability**: **Very High** — clean, gap-free, rich exogenous predictors for AQI, flooding, traffic, and transit
- **Limitations**: Reanalysis grid smooths micro-climate effects (e.g., urban heat island pockets or localized cloudbursts)
- **Module**: Module 1, Module 2, **Module 3, Module 4, Module 5, Module 7**

---

## 4. Rainfall

### 4.1 Kolkata — NASA GPM IMERG
- **Original Source**: NASA / JAXA (hosted on GES DISC / Earthdata Cloud / Google Earth Engine)
- **Verified URL**: https://gpm.nasa.gov/data/imerg (general program page; GES DISC subsetting requires Earthdata login)
- **Geographic Coverage**: Global (covers Kolkata)
- **Historical Date Range**: June 2000 to near-present (reprocessed products extend back to 1998)
- **Available Columns**: Precipitation rate/accumulation grids (Early, Late, Final runs; exact NetCDF/GeoTIFF band names: verify on download)
- **Spatial Resolution**: `0.1° × 0.1°` (~10 km at equator)
- **Temporal Resolution**: Half-hourly, daily, monthly
- **Dataset Size**: Small when spatially subsetted to Kolkata
- **Licence**: CC BY 4.0 / open NASA Earth Science data policy (with citation)
- **API Key Requirements**: Free NASA Earthdata account for direct GES DISC downloads
- **Download Method**: GES DISC subsetting / Earthdata Cloud / Google Earth Engine
- **ML Suitability**: **High** — valuable for sub-daily extreme monsoon rainfall analysis
- **Limitations**: ~10 km grid cells cannot isolate street-level cloudbursts
- **Module**: Module 1, Module 2, Module 5 (Flood Susceptibility)

### 4.2 Kolkata — UCSB CHIRPS (v2 / v3)
- **Original Source**: Climate Hazards Center (UC Santa Barbara) & USGS
- **Verified URL**: https://www.chc.ucsb.edu/data/chirps
- **Geographic Coverage**: Quasi-global land (50°S–50°N for v2; 60°S–60°N for v3)
- **Historical Date Range**: 1981 to near-present
- **Available Columns**: Gridded precipitation estimates blended with station data (GeoTIFF/NetCDF)
- **Spatial Resolution**: `0.05° × 0.05°` (~5 km)
- **Temporal Resolution**: Daily, pentad, monthly
- **Dataset Size**: Small when clipped to Kolkata
- **Licence**: Public Domain (CC0)
- **API Key Requirements**: None
- **Download Method**: Direct HTTP download / Google Earth Engine / R/Python tooling
- **ML Suitability**: **High** — long historical baseline for monsoon anomaly & rainfall climatology
- **Limitations**: Daily finest resolution (no hourly peak intensity)
- **Module**: Module 2, Module 5

---

## 5. Elevation and Terrain

### 5.1 Kolkata — Copernicus DEM GLO-30 (30m)
- **Original Source**: European Space Agency (ESA) / TanDEM-X
- **Verified URLs**:
  - https://opentopography.org/ (Global Datasets — Copernicus 30m)
  - https://dataspace.copernicus.eu/ (or official Copernicus DEM distribution)
- **Geographic Coverage**: Global (covers Kolkata completely)
- **Historical Date Range**: Static Digital Surface Model (DSM)
- **Available Columns**: Single-band elevation raster (GeoTIFF); derivable features: slope, aspect, curvature, flow direction/accumulation, Topographic Wetness Index (TWI)
- **Spatial Resolution**: 30 meters
- **Temporal Resolution**: Static
- **Dataset Size**: Small (~few MB to tens of MB clipped to Kolkata)
- **Licence**: Open Copernicus licence (verify exact attribution wording on download)
- **API Key Requirements**: OpenTopography API may require a free API key/account for programmatic downloads
- **Download Method**: OpenTopography bounding-box GeoTIFF export or API
- **ML Suitability**: **Very High** — essential terrain input for Kolkata flood susceptibility mapping
- **Limitations**: It is a **DSM** (includes building & tree canopy heights), not a bare-earth DTM—critical caveat in dense Kolkata neighborhoods where buildings affect flat-delta hydrology
- **Module**: Module 1, Module 2, **Module 5 (Flood Susceptibility Mapping)**

### 5.2 Kolkata — NASA SRTM GL1 (30m)
- **Original Source**: NASA LP DAAC / Shuttle Radar Topography Mission
- **Verified URL**: https://opentopography.org/ (Global Datasets — SRTM GL1 30m)
- **Geographic Coverage**: Near-global (covers Kolkata)
- **Historical Date Range**: Static (acquired 2000; Version 3 void-filled)
- **Available Columns**: Single-band elevation raster (GeoTIFF)
- **Spatial Resolution**: 30 meters
- **Temporal Resolution**: Static
- **Dataset Size**: Small when clipped to Kolkata
- **Licence**: Open / public NASA Earthdata terms
- **API Key Requirements**: Free Earthdata / OpenTopography account depending on download portal
- **Download Method**: OpenTopography or NASA Earthdata
- **ML Suitability**: **High** — useful cross-check against Copernicus GLO-30
- **Limitations**: Older acquisition (2000); vertical uncertainty matters in flat deltaic Kolkata (1.5–9m elevation range)
- **Module**: Module 5 (terrain cross-validation)

---

## 6. Road Networks and Administrative Boundaries

### 6.1 Kolkata — OpenStreetMap (Overpass API & Geofabrik Eastern Zone)
- **Original Source**: OpenStreetMap contributors
- **Verified URLs**:
  - Overpass Turbo: https://overpass-turbo.eu/
  - Geofabrik Eastern Zone: https://download.geofabrik.de/asia/india/eastern-zone.html
- **Geographic Coverage**: Kolkata & entire Eastern India
- **Historical Date Range**: Continuously updated snapshot (latest extract)
- **Available Columns**: Nodes/ways/relations including `highway` class, `name`, `lanes`, `maxspeed`, `surface`, `oneway`, waterways, canals, landuse, buildings, transit stops (completeness varies by tag)
- **Spatial Resolution**: Vector road/geometry level
- **Temporal Resolution**: Live / daily extracts
- **Dataset Size**: Geofabrik `eastern-zone-latest.osm.pbf` (verify exact MB on download); Kolkata-only road extract is small
- **Licence**: **ODbL (Open Database License)** — requires attribution (*© OpenStreetMap contributors*) and share-alike on derivative public databases
- **API Key Requirements**: None
- **Download Method**: Overpass API query, `osmnx` (Python), or Geofabrik `.osm.pbf`/shapefile download
- **ML Suitability**: **Very High** — backbone spatial graph, road density, intersection density, canal/drainage proximity, and land-use features
- **Limitations**: Optional attributes (`maxspeed`, `lanes`, `surface`) are unevenly mapped; crowd-contributed completeness varies by neighborhood
- **Module**: Module 1, Module 2, Module 5, Module 6, Module 7 (network context)

### 6.2 Kolkata — KMC Ward Boundaries GeoJSON (DataMeet)
- **Original Source**: DataMeet Community Municipal Spatial Data
- **Verified URL**: https://github.com/datameet/Municipal_Spatial_Data/tree/master/Kolkata
- **Geographic Coverage**: Kolkata Municipal Corporation (legacy wards 1–141)
- **Historical Date Range**: Static legacy boundary snapshot
- **Available Columns**: Ward polygon geometries and ward identifiers (verify exact GeoJSON property keys on download)
- **Spatial Resolution**: Municipal ward polygons
- **Temporal Resolution**: Static
- **Dataset Size**: Very small (single GeoJSON file)
- **Licence**: Verify repository README license before redistribution
- **API Key Requirements**: None
- **Download Method**: Direct raw GitHub download
- **ML Suitability**: **High** — practical spatial aggregation unit for Kolkata command-centre choropleths
- **Limitations**: Community-maintained legacy boundaries (141 wards); may omit newer boundary updates (e.g., wards 142–144 in Joka)
- **Module**: Module 1, Module 2, Module 5 (aggregation & visualization)

---

## 7. Historical Flooding and Waterlogging

### 7.1 Kolkata — Community Research Repository (`kolkata-flood-mapping`)
- **Original Source**: Independent research repo (`romit-basak/kolkata-flood-mapping`)
- **Verified URL**: https://github.com/romit-basak/kolkata-flood-mapping
- **Geographic Coverage**: Kolkata Metropolitan Area
- **Historical Date Range**: Verify inside repository
- **Available Columns**: Framework referencing SAR coverage, waterways, GPM rainfall, elevation/soil, tidal predictions (exact packaged CSV/raster files: **verify manually inside repo before relying on them**)
- **Spatial Resolution**: Grid / KMA (verify in repo)
- **Temporal Resolution**: Event-based / verify in repo
- **Dataset Size**: Verify on download
- **Licence**: Verify repository license
- **API Key Requirements**: None
- **Download Method**: Git clone / inspect release assets
- **ML Suitability**: **Medium (Partially verified)** — promising domain reference; must audit whether raw observed flood labels are packaged cleanly
- **Limitations**: Not an official municipal agency dataset; requires source verification of labels
- **Module**: Module 5 (research reference / potential label source)

### 7.2 India — INDOFLOODS Database & India Flood Inventory (Zenodo)
- **Original Source**: Academic research teams (IIT Delhi / IMD collaborators)
- **Verified URLs**: Hosted on https://zenodo.org/ (search `INDOFLOODS` and `India Flood Inventory`)
- **Geographic Coverage**: India (regional catchment/station level; limited intra-city Kolkata street waterlogging granularity)
- **Historical Date Range**: Multi-decade national records (verify exact span on Zenodo record)
- **Available Columns**: Event dates, station water levels, flood thresholds, catchment attributes (verify exact headers on download)
- **Spatial Resolution**: River gauge / catchment / district level (coarse for urban Kolkata street waterlogging)
- **Temporal Resolution**: Event-based / daily
- **Dataset Size**: Verify on download
- **Licence**: Open academic license (verify per Zenodo DOI)
- **API Key Requirements**: None
- **Download Method**: Direct Zenodo download
- **ML Suitability**: **Low-Medium for intra-city Kolkata** — better suited for regional riverine flood context than street-level KMC waterlogging
- **Limitations**: Does not provide complete municipal ward/street waterlogging logs
- **Module**: Module 5 (contextual validation)

### 7.3 Official KMC Municipal Waterlogging Telemetry
- **Status**: **Unverified / Unavailable** as a centralized, machine-readable public dataset.
- **Note**: KMC publishes periodic drainage reports/maps, not open API time series of street-level waterlogging.

---

## 8. Road Accidents

### 8.1 Kolkata — MoRTH / NCRB Official Statistics (`data.gov.in`)
- **Original Source**: Ministry of Road Transport and Highways (MoRTH) & National Crime Records Bureau (NCRB)
- **Verified URL**: https://data.gov.in/ (search `Road Accidents India`)
- **Geographic Coverage**: India, including million-plus city aggregates (Kolkata)
- **Historical Date Range**: Annual reports (multi-year tables available; verify latest year on portal)
- **Available Columns**: Aggregated totals by city/state, accident causes, severity counts (fatal/injured), junction/weather category breakdowns (no street-level coordinates)
- **Spatial Resolution**: City / district aggregate only
- **Temporal Resolution**: Annual
- **Dataset Size**: Small CSV tables
- **Licence**: Indian Government Open Data License (GODL — verify per resource)
- **API Key Requirements**: Free `data.gov.in` API key for programmatic API access
- **Download Method**: Portal CSV download or API
- **ML Suitability**: **Low for Hotspot Detection** — cannot compute street-level spatial hotspots without coordinates
- **Limitations**: No latitude/longitude, no timestamps, no street segments. *(Note: Community Kaggle datasets claiming Kolkata street coordinates often use synthetic/redistributed coordinates and must NOT be presented as `REAL_OBSERVED`.)*
- **Module**: Module 2 (macro safety statistics context only)

### 8.2 Alternative City Benchmark — NYC Motor Vehicle Collisions (Crashes)
- **Original Source**: NYPD via NYC Open Data (Socrata)
- **Verified URL**: https://data.cityofnewyork.us/ (dataset: `Motor Vehicle Collisions - Crashes`; verify exact dataset ID before Module 1 ingestion)
- **Geographic Coverage**: **Alternative city** — New York City, USA
- **Historical Date Range**: Multi-year continuous daily records (since 2012; verify latest date on access)
- **Available Columns**: Crash date/time, borough, zip code, `latitude`, `longitude`, street names, persons injured/killed (by pedestrian/cyclist/motorist), contributing factors, vehicle types (verify exact column names on download)
- **Spatial Resolution**: Exact crash coordinates (point level)
- **Temporal Resolution**: Event-level timestamps (minute resolution)
- **Dataset Size**: Large (~hundreds of MB full CSV; subset by date range for CPU efficiency)
- **Licence**: Open municipal public data (free reuse with attribution to City of New York / NYPD)
- **API Key Requirements**: None (Socrata app token optional for higher rate limits)
- **Download Method**: Socrata API or bulk CSV download
- **ML Suitability**: **Very High** — real, coordinate-level, rich timestamped crash records ideal for KDE, clustering, and risk modeling
- **Limitations**: **Not Kolkata**; must be clearly labeled `Alternative Benchmark City (New York City, USA)`
- **Module**: **Module 6 (Accident Hotspot Detection)**, Module 8, Module 9

### 8.3 Alternative Benchmark — UK STATS19 Road Safety Data
- **Original Source**: UK Department for Transport (DfT)
- **Verified URL**: https://www.data.gov.uk/ (search `Road Safety Data STATS19`)
- **Geographic Coverage**: **Alternative region** — Great Britain (e.g., London subset)
- **Historical Date Range**: Multi-decade annual releases
- **Available Columns**: Accident coordinates (OSGR/lat-lon), date/time, severity, road class, speed limit, light/weather/road-surface conditions, vehicles & casualties tables
- **Spatial Resolution**: Exact crash coordinates
- **Temporal Resolution**: Event-level timestamps
- **Dataset Size**: Moderate when filtered to one city (e.g., Greater London)
- **Licence**: **UK Open Government Licence (OGL) v3.0** (attribution: *© Crown copyright*)
- **API Key Requirements**: None
- **Download Method**: Direct CSV download
- **ML Suitability**: **Very High** — clean relational schema with rich road-environment covariates
- **Limitations**: **Not Kolkata**; must be clearly labeled `Alternative Benchmark Region (UK / London)`
- **Module**: Module 6 (strong alternative or comparison benchmark)

---

## 9. Public Transport Ridership

### 9.1 Kolkata — Kolkata Metro / WBTC Open Ridership & GTFS
- **Status**: **Unverified / Unavailable** as open, granular, machine-readable daily/hourly ridership logs or officially maintained GTFS feeds.
- **Note**: OpenStreetMap / PTNA provides partial route geometries (`https://www.openstreetmap.org/`), which are useful for network visualization but contain **no passenger ridership counts**.

### 9.2 Alternative City Benchmark — NYC MTA Subway Hourly Ridership
- **Original Source**: Metropolitan Transportation Authority (MTA), New York State Open Data
- **Verified URL**: https://data.ny.gov/ (datasets: `MTA Subway Hourly Ridership: 2020-2024` and `Beginning 2025`)
- **Geographic Coverage**: **Alternative city** — New York City Subway station complexes, USA
- **Historical Date Range**: 2020 to near-present (split across multi-year blocks)
- **Available Columns**: Transit timestamp, station complex ID/name, borough, payment method/fare class, ridership count, transfers, station coordinates (verify exact headers on download)
- **Spatial Resolution**: Station-complex level
- **Temporal Resolution**: Hourly
- **Dataset Size**: Large across all years (filter to subset of stations/months for CPU-first dev)
- **Licence**: NY State Open Data public terms (verify exact license string on dataset page)
- **API Key Requirements**: None (Socrata app token optional)
- **Download Method**: Socrata API or CSV export
- **ML Suitability**: **Very High** — real, high-resolution, multi-year hourly ridership perfect for demand forecasting
- **Limitations**: **Not Kolkata**; must be clearly labeled `Alternative Benchmark City (New York City, USA)`
- **Module**: **Module 7 (Public Transport Demand Forecasting)**, Module 8, Module 9

### 9.3 Alternative City Benchmark — TfL NUMBAT (London)
- **Original Source**: Transport for London (TfL)
- **Verified URL**: https://crowding.data.tfl.gov.uk/
- **Geographic Coverage**: **Alternative city** — London, UK (Underground, Overground, DLR, Elizabeth Line, Trams)
- **Historical Date Range**: Annual typical-day releases (autumn Weekday, Friday, Saturday, Sunday)
- **Available Columns**: 15-minute station entry/exit, line boarders, link loads, O/D matrices
- **Spatial Resolution**: Station & rail-link level
- **Temporal Resolution**: 15-minute typical-day slices
- **Dataset Size**: Verify on download
- **Licence**: TfL open data terms (verify attribution requirements)
- **API Key Requirements**: Check portal registration terms
- **Download Method**: Direct portal download
- **ML Suitability**: **Medium-High** — excellent for crowding/network profiling, less suited for continuous multi-year daily forecasting than NYC MTA
- **Limitations**: Typical-day snapshots rather than continuous calendar-day series; **Not Kolkata**
- **Module**: Module 7 (optional alternative/enrichment)
