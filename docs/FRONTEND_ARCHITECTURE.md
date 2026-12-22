# M1.6 — Frontend Architecture

## Stack
- **React 18** + **TypeScript 5** + **Vite 5** + **Tailwind CSS 3**
- **Mapping**: **Leaflet** (`react`-wrapped via ref lifecycle) rendering real Kolkata KMC wards & H3 hexagonal GeoJSON polygons from FastAPI.
- **Charting**: **Recharts** (`LineChart` with `ResponsiveContainer`) consuming live DuckDB weather aggregates.
- **Testing**: **Vitest 2** + **React Testing Library** + **jsdom**.

## Visual System
- Light neutral analytics canvas (`#F4F6F9` background, `#FFFFFF` cards, `#E2E8F0` borders) paired with a dark navy navigation rail (`#0F172A`).
- Semantic badges only: green (`AVAILABLE`), sky (`PARTIALLY_AVAILABLE`), amber (`PENDING_CREDENTIALS`), slate (`UNAVAILABLE`), red (`INVALID`/`failed`).
- Responsive desktop sidebar transitioning to a mobile drawer menu below `1024px`.

## Pages Implemented
1. `OverviewDashboard` — Real KPI cards, availability breakdown, latest ingestion run, quality overview.
2. `GeospatialIntelligence` — Interactive Leaflet map with toggleable KMC wards & H3 Res 7/8 grids colored by real Copernicus GLO-30 mean elevation (DSM), feature inspector, legend, and honest OSM/DSM notes.
3. `WeatherIntelligence` — Recharts Min/Avg/Max time-series across ERA5 variables with Daily/Monthly toggle.
4. `AirQualityIntelligence` — Honest `PENDING_CREDENTIALS` empty state with setup steps (zero fake pollutant values).
5. `DataExplorer` — Filterable & searchable central DuckDB dataset registry table.
6. `DataQualityLineage` — Quality metrics table (renders literal `NULL` when unavailable), lineage graph, and run history.
