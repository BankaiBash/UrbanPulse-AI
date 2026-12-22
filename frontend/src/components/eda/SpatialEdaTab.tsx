import { useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { urbanPulseApi } from '../../api/client';
import { useAsyncResource } from '../../hooks/useAsyncResource';
import type { GeoFeatureCollection } from '../../types/api';
import type { SpatialLevel } from '../../types/eda';
import { formatNumber, terrainColor } from '../../utils/edaTransforms';
import { StatusBadge } from '../StatusBadge';
import { DiagnosticsList, EmptyPanel, ErrorPanel, LoadingPanel, ProvenanceBar } from './EdaShared';

const LEVEL_METRICS: Record<SpatialLevel, Array<{ id: string; label: string }>> = {
  wards: [
    { id: 'elevation_mean_m', label: 'Elevation Mean (m, DSM)' },
    { id: 'slope_mean_deg', label: 'Slope Mean (°, DSM)' },
    { id: 'area_km2', label: 'Ward Area (km²)' },
  ],
  h3_res7: [
    { id: 'elevation_mean_m', label: 'Elevation Mean (m, DSM)' },
    { id: 'slope_mean_deg', label: 'Slope Mean (°, DSM)' },
    { id: 'ward_count', label: 'Intersecting Ward Count' },
    { id: 'road_length_km', label: 'OSM Road Length (NULL / Unavailable)' },
  ],
  h3_res8: [
    { id: 'elevation_mean_m', label: 'Elevation Mean (m, DSM)' },
    { id: 'slope_mean_deg', label: 'Slope Mean (°, DSM)' },
    { id: 'ward_count', label: 'Intersecting Ward Count' },
    { id: 'road_length_km', label: 'OSM Road Length (NULL / Unavailable)' },
  ],
};

export function SpatialEdaTab() {
  const [level, setLevel] = useState<SpatialLevel>('wards');
  const [metric, setMetric] = useState<string>('elevation_mean_m');
  const [pageOffset, setPageOffset] = useState<number>(0);
  const [mapReady, setMapReady] = useState<boolean>(false);

  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.GeoJSON | null>(null);

  const handleLevelChange = (next: SpatialLevel) => {
    setLevel(next);
    setMetric(LEVEL_METRICS[next][0].id);
    setPageOffset(0);
  };

  const edaState = useAsyncResource(
    (signal) =>
      urbanPulseApi.getEdaGeospatial(level, metric, {
        includeMoransI: true,
        includeResolutionComparison: true,
        permutations: 199,
        offset: pageOffset,
        limit: 25,
        signal,
      }),
    [level, metric, pageOffset],
  );

  // Load actual Kolkata geometries for choropleth rendering
  const geoState = useAsyncResource<GeoFeatureCollection>(
    (signal) =>
      level === 'wards'
        ? urbanPulseApi.getWardsGeoJson(0, 200, signal)
        : urbanPulseApi.getH3GeoJson(level === 'h3_res7' ? 7 : 8, 0, 2000, signal),
    [level],
  );

  // Load full ward terrain lookup when rendering ward choropleth (cached on backend!)
  const allWardRecordsState = useAsyncResource(
    (signal) =>
      urbanPulseApi.getEdaGeospatial('wards', metric, {
        includeMoransI: false,
        includeResolutionComparison: false,
        offset: 0,
        limit: 141,
        signal,
      }),
    [metric],
    level === 'wards',
  );

  const wardValueLookup = useMemo(() => {
    const map: Record<string, number | null> = {};
    const records = allWardRecordsState.data?.wards_summary?.records ?? [];
    for (const r of records) {
      if (metric === 'elevation_mean_m') map[r.ward_id] = r.elevation_mean_m;
      else if (metric === 'slope_mean_deg') map[r.ward_id] = r.slope_mean_deg;
      else map[r.ward_id] = r.area_km2;
    }
    return map;
  }, [allWardRecordsState.data, metric]);

  const data = edaState.data;
  const hasData = Boolean(data);

  // Initialize Leaflet map once the container is mounted
  useEffect(() => {
    if (!hasData || !mapContainerRef.current || mapRef.current) return;
    const map = L.map(mapContainerRef.current, {
      center: [22.5726, 88.3639],
      zoom: 11,
      zoomControl: true,
    });
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '© OpenStreetMap contributors',
      maxZoom: 18,
    }).addTo(map);
    mapRef.current = map;
    setMapReady(true);
  }, [hasData]);

  // Clean up Leaflet instance on unmount
  useEffect(() => {
    return () => {
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
        layerRef.current = null;
      }
    };
  }, []);

  // Render real GeoJSON choropleth layer
  useEffect(() => {
    const map = mapRef.current;
    if (!mapReady || !map || !geoState.data) return;

    if (layerRef.current) {
      layerRef.current.remove();
      layerRef.current = null;
    }

    const features = geoState.data.features ?? [];
    const numericVals: number[] = [];
    for (const f of features) {
      const props = f.properties ?? {};
      const val =
        level === 'wards'
          ? wardValueLookup[String(props.ward_id ?? '')]
          : (props[metric] as number | null | undefined);
      if (typeof val === 'number' && Number.isFinite(val)) {
        numericVals.push(val);
      }
    }
    const minVal = numericVals.length ? Math.min(...numericVals) : 0;
    const maxVal = numericVals.length ? Math.max(...numericVals) : 1;

    const layer = L.geoJSON(geoState.data as unknown as GeoJSON.GeoJsonObject, {
      style: (feature) => {
        const props = (feature?.properties ?? {}) as Record<string, unknown>;
        const val =
          level === 'wards'
            ? wardValueLookup[String(props.ward_id ?? '')]
            : (props[metric] as number | null | undefined);
        return {
          color: '#1E293B',
          weight: level === 'h3_res8' ? 0.5 : 1,
          fillColor: terrainColor(val, minVal, maxVal),
          fillOpacity: val === null || val === undefined ? 0.15 : 0.62,
        };
      },
      onEachFeature: (feature, lyr) => {
        const props = (feature.properties ?? {}) as Record<string, unknown>;
        const idLabel =
          level === 'wards' ? `Ward ${String(props.ward_id ?? '—')}` : `H3 ${String(props.h3_index ?? '—')}`;
        const val =
          level === 'wards'
            ? wardValueLookup[String(props.ward_id ?? '')]
            : (props[metric] as number | null | undefined);
        lyr.bindTooltip(`${idLabel} · ${metric}: ${formatNumber(val, 2)}`, { sticky: true });
      },
    }).addTo(map);

    layerRef.current = layer;
    map.invalidateSize();
  }, [mapReady, geoState.data, level, metric, wardValueLookup]);

  return (
    <div className="space-y-4">
      {/* Controls */}
      <div className="bg-white border border-slate-200 rounded-lg p-3.5 flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1 min-w-[200px]">
          <label htmlFor="spatial-level" className="text-[11px] font-medium text-slate-600">
            Spatial Granularity
          </label>
          <select
            id="spatial-level"
            value={level}
            onChange={(e) => handleLevelChange(e.target.value as SpatialLevel)}
            className="h-8 px-2.5 rounded border border-slate-300 bg-white text-xs"
          >
            <option value="wards">KMC Administrative Wards (141)</option>
            <option value="h3_res7">Kolkata H3 Resolution 7 (195)</option>
            <option value="h3_res8">Kolkata H3 Resolution 8 (1,365)</option>
          </select>
        </div>

        <div className="flex flex-col gap-1 min-w-[220px]">
          <label htmlFor="spatial-metric" className="text-[11px] font-medium text-slate-600">
            Terrain / Spatial Metric
          </label>
          <select
            id="spatial-metric"
            value={metric}
            onChange={(e) => setMetric(e.target.value)}
            className="h-8 px-2.5 rounded border border-slate-300 bg-white text-xs"
          >
            {LEVEL_METRICS[level].map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>
        </div>

        <button
          type="button"
          onClick={() => handleLevelChange('wards')}
          className="h-8 px-3 rounded border border-slate-300 bg-slate-50 hover:bg-slate-100 text-xs font-medium text-slate-700"
        >
          Reset
        </button>
      </div>

      {edaState.loading && !data && <LoadingPanel label="Computing spatial diagnostics and Moran's I…" />}
      {edaState.error && <ErrorPanel message={edaState.error} />}

      {data && (
        <div className="space-y-4">
          <ProvenanceBar
            provenance={data.validation.provenance}
            extra={`Features: ${data.validation.feature_count.toLocaleString()} · Valid: ${data.validation.valid_geometry_count.toLocaleString()} · CRS: ${data.validation.crs_epsg ?? 'NULL'}`}
          />

          {/* Map + Moran's I Card */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="lg:col-span-2 bg-white border border-slate-200 rounded-lg p-3 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <h3 className="font-semibold text-slate-800">
                  Kolkata Spatial Choropleth — <span className="font-mono">{metric}</span>
                </h3>
                <span className="text-[11px] text-slate-500">
                  Real geometries · Copernicus GLO-30 DSM (not bare-earth DTM)
                </span>
              </div>
              <div
                ref={mapContainerRef}
                className="h-[340px] w-full rounded border border-slate-200 z-0"
                aria-label="Kolkata spatial exploratory choropleth map"
              />
              <div className="flex flex-wrap items-center justify-between text-[11px] text-slate-500">
                <div className="flex items-center gap-2">
                  <span>Low</span>
                  <span className="inline-flex h-2.5 w-28 rounded overflow-hidden">
                    <span className="flex-1 bg-[#1E3A8A]" />
                    <span className="flex-1 bg-[#0284C7]" />
                    <span className="flex-1 bg-[#0D9488]" />
                    <span className="flex-1 bg-[#D97706]" />
                    <span className="flex-1 bg-[#B91C1C]" />
                  </span>
                  <span>High</span>
                  <span className="ml-2 inline-flex items-center gap-1">
                    <span className="w-2.5 h-2.5 rounded-sm bg-slate-300 inline-block" /> NULL / Unavailable
                  </span>
                </div>
                <span className="font-mono">OSM Roads/Waterways: UNAVAILABLE</span>
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3" data-testid="morans-panel">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                  Global Moran&apos;s I
                </h3>
                {data.morans_i?.clustering_pattern && (
                  <StatusBadge status={data.morans_i.clustering_pattern} />
                )}
              </div>

              {!data.morans_i || !data.morans_i.computed ? (
                <EmptyPanel
                  title="Moran's I Suppressed"
                  message={
                    data.morans_i?.suppression_reason ??
                    'Insufficient spatial coverage or variance to compute Moran’s I.'
                  }
                />
              ) : (
                <>
                  <dl className="space-y-2 text-xs">
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Moran&apos;s I</dt>
                      <dd className="font-mono font-semibold text-slate-900">
                        {formatNumber(data.morans_i.morans_i, 4)}
                      </dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Expected E[I]</dt>
                      <dd className="font-mono text-slate-700">
                        {formatNumber(data.morans_i.expected_i, 4)}
                      </dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Permutation pseudo-p</dt>
                      <dd className="font-mono font-semibold">
                        {formatNumber(data.morans_i.pseudo_p_value, 4)}
                      </dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Permutation z-score</dt>
                      <dd className="font-mono">{formatNumber(data.morans_i.z_score_perm, 2)}</dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Weights / Connected</dt>
                      <dd className="font-mono text-slate-700">
                        {data.morans_i.weights_type} ({data.morans_i.connected_units.toLocaleString()})
                      </dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Mean Neighbors</dt>
                      <dd className="font-mono">{formatNumber(data.morans_i.mean_neighbors, 2)}</dd>
                    </div>
                  </dl>
                  <p className="text-[11px] text-slate-600 leading-relaxed pt-2 border-t border-slate-100">
                    {data.morans_i.interpretation}
                  </p>
                </>
              )}
            </div>
          </div>

          {/* H3 Resolution Comparison & Multi-Ward Overlap */}
          {data.h3_comparison && (
            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <h3 className="text-xs font-semibold text-slate-800 mb-3">
                H3 Resolution 7 vs. Resolution 8 Summary (MAUP & Multi-Ward Overlap)
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-left text-[11px] text-slate-500">
                      <th className="py-1.5 pr-3">Grid</th>
                      <th className="py-1.5 px-2 text-right">Cells</th>
                      <th className="py-1.5 px-2 text-right">Intersecting / Multi-Ward</th>
                      <th className="py-1.5 px-2 text-right">Elev Mean ± Std (m)</th>
                      <th className="py-1.5 px-2 text-right">Slope Mean (°)</th>
                      <th className="py-1.5 pl-2 text-right">OSM Road / Water NULL</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 font-mono">
                    {[data.h3_comparison.res7, data.h3_comparison.res8].map((grid) => (
                      <tr key={grid.resolution}>
                        <td className="py-1.5 pr-3 font-sans font-medium text-slate-800">
                          H3 Res {grid.resolution}
                        </td>
                        <td className="py-1.5 px-2 text-right">{grid.cell_count.toLocaleString()}</td>
                        <td className="py-1.5 px-2 text-right">
                          {grid.ward_intersecting_cells} / {grid.multi_ward_cells} (
                          {grid.multi_ward_pct_of_intersecting}%)
                        </td>
                        <td className="py-1.5 px-2 text-right">
                          {formatNumber(grid.elevation_stats?.mean, 2)} ±{' '}
                          {formatNumber(grid.elevation_stats?.std, 2)}
                        </td>
                        <td className="py-1.5 px-2 text-right">
                          {formatNumber(grid.slope_stats?.mean, 2)}
                        </td>
                        <td className="py-1.5 pl-2 text-right text-amber-800">
                          {grid.road_length_null_cells} / {grid.waterway_length_null_cells} NULL
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Paginated Ward Terrain Table (when Wards level selected) */}
          {data.wards_summary && data.records_pagination && (
            <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-xs font-semibold text-slate-800">
                  KMC Ward Terrain & Coverage Table ({data.wards_summary.ward_count} wards ·{' '}
                  {data.wards_summary.elevation_coverage_pct}% DEM coverage)
                </h3>
                <div className="flex items-center gap-2 text-xs">
                  <button
                    type="button"
                    disabled={pageOffset === 0}
                    onClick={() => setPageOffset((p) => Math.max(0, p - 25))}
                    className="px-2.5 py-1 rounded border border-slate-300 disabled:opacity-40"
                  >
                    Prev
                  </button>
                  <span className="font-mono text-[11px] text-slate-600">
                    {data.records_pagination.offset + 1}–
                    {data.records_pagination.offset + data.records_pagination.returned} of{' '}
                    {data.records_pagination.total}
                  </span>
                  <button
                    type="button"
                    disabled={
                      data.records_pagination.offset + data.records_pagination.returned >=
                      data.records_pagination.total
                    }
                    onClick={() => setPageOffset((p) => p + 25)}
                    className="px-2.5 py-1 rounded border border-slate-300 disabled:opacity-40"
                  >
                    Next
                  </button>
                </div>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-left text-[11px] text-slate-500">
                      <th className="py-1.5 pr-2">Ward ID</th>
                      <th className="py-1.5 px-2 text-right">Area (km²)</th>
                      <th className="py-1.5 px-2 text-right">Elev Mean (m)</th>
                      <th className="py-1.5 px-2 text-right">Elev Median (m)</th>
                      <th className="py-1.5 px-2 text-right">Slope Mean (°)</th>
                      <th className="py-1.5 pl-2 text-right">DEM Coverage</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 font-mono">
                    {data.wards_summary.records.map((rec) => (
                      <tr key={rec.ward_id}>
                        <td className="py-1.5 pr-2 font-semibold text-slate-800">Ward {rec.ward_id}</td>
                        <td className="py-1.5 px-2 text-right">{formatNumber(rec.area_km2, 3)}</td>
                        <td className="py-1.5 px-2 text-right">{formatNumber(rec.elevation_mean_m, 2)}</td>
                        <td className="py-1.5 px-2 text-right">{formatNumber(rec.elevation_median_m, 2)}</td>
                        <td className="py-1.5 px-2 text-right">{formatNumber(rec.slope_mean_deg, 2)}</td>
                        <td className="py-1.5 pl-2 text-right">{rec.elevation_coverage_pct}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Spatial Relationships Table */}
          <div className="bg-white border border-slate-200 rounded-lg p-4">
            <h3 className="text-xs font-semibold text-slate-800 mb-3">
              Spatial Attribute Relationships (Non-Causal)
            </h3>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-left text-[11px] text-slate-500">
                    <th className="py-1.5 pr-2">Pair</th>
                    <th className="py-1.5 px-2 text-right">Valid Pairs</th>
                    <th className="py-1.5 px-2 text-right">Pearson r</th>
                    <th className="py-1.5 px-2 text-right">Spearman ρ</th>
                    <th className="py-1.5 pl-2">Diagnostic Note</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.relationships.relationships.map((rel) => (
                    <tr key={`${rel.x_variable}-${rel.y_variable}`}>
                      <td className="py-1.5 pr-2 font-mono text-slate-800 whitespace-nowrap">
                        {rel.x_variable} vs {rel.y_variable}
                      </td>
                      <td className="py-1.5 px-2 text-right font-mono">{rel.valid_pairs.toLocaleString()}</td>
                      <td className="py-1.5 px-2 text-right font-mono">{formatNumber(rel.pearson_r, 4)}</td>
                      <td className="py-1.5 px-2 text-right font-mono">{formatNumber(rel.spearman_rho, 4)}</td>
                      <td className="py-1.5 pl-2 text-slate-600">{rel.note}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <DiagnosticsList
            diagnostics={[
              ...data.validation.diagnostics,
              ...(data.wards_summary?.diagnostics ?? []),
              ...(data.h3_summary?.diagnostics ?? []),
              ...(data.morans_i?.diagnostics ?? []),
            ]}
          />
        </div>
      )}
    </div>
  );
}
