import { useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertCircle, AlertTriangle, Info, Layers } from 'lucide-react';
import { urbanPulseApi } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type {
  FloodContributionsResponse,
  FloodDistributionResponse,
  FloodFeatureProperties,
  FloodGeoJsonCollectionResponse,
  FloodMethodologyResponse,
  FloodOverviewResponse,
  FloodSpatialLevel,
  FloodTier,
} from '../types/flood';

const TIER_COLORS: Record<FloodTier, string> = {
  LOW: '#10B981',
  MODERATE: '#F59E0B',
  HIGH: '#F97316',
  VERY_HIGH: '#DC2626',
  INSUFFICIENT_DATA: '#CBD5E1',
};

const FACTOR_LABELS: Record<string, string> = {
  contrib_twi_norm: 'D8 TWI Proxy (0.30)',
  contrib_inv_elevation: 'Low DSM Elevation (0.25)',
  contrib_inv_slope: 'Flat Slope (0.20)',
  contrib_sink_norm: 'Morphological Sink Depth (0.25)',
};

export function FloodSusceptibility() {
  const [level, setLevel] = useState<FloodSpatialLevel>('wards');
  const [tierFilter, setTierFilter] = useState<'ALL' | FloodTier>('ALL');

  const [overview, setOverview] = useState<FloodOverviewResponse | null>(null);
  const [geoData, setGeoData] = useState<FloodGeoJsonCollectionResponse | null>(null);
  const [distribution, setDistribution] = useState<FloodDistributionResponse | null>(null);
  const [contributions, setContributions] = useState<FloodContributionsResponse | null>(null);
  const [methodology, setMethodology] = useState<FloodMethodologyResponse | null>(null);

  const [selectedProps, setSelectedProps] = useState<FloodFeatureProperties | null>(null);
  const [loadingMain, setLoadingMain] = useState(true);
  const [loadingMap, setLoadingMap] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapInstanceRef = useRef<L.Map | null>(null);
  const geoLayerRef = useRef<L.LayerGroup | null>(null);
  const [mapEpoch, setMapEpoch] = useState(0);

  // Load overview, distribution, contributions, and methodology
  useEffect(() => {
    const controller = new AbortController();
    setLoadingMain(true);
    setErrorMsg(null);

    Promise.all([
      urbanPulseApi.getFloodOverview(controller.signal),
      urbanPulseApi.getFloodDistribution(controller.signal),
      urbanPulseApi.getFloodContributions({ limit: 150, signal: controller.signal }),
      urbanPulseApi.getFloodMethodology(controller.signal),
    ])
      .then(([ov, dist, contrib, meth]) => {
        setOverview(ov);
        setDistribution(dist);
        setContributions(contrib);
        setMethodology(meth);
      })
      .catch((err: unknown) => {
        if ((err as Error)?.name !== 'AbortError') {
          setErrorMsg((err as Error).message || 'Failed to load Kolkata flood susceptibility data.');
        }
      })
      .finally(() => setLoadingMain(false));

    return () => controller.abort();
  }, []);

  // Load spatial GeoJSON whenever spatial level or tier filter changes
  useEffect(() => {
    if (!overview || overview.availability_status !== 'AVAILABLE') return;
    const controller = new AbortController();
    setLoadingMap(true);
    const tierArg = tierFilter === 'ALL' ? undefined : tierFilter;

    const req =
      level === 'wards'
        ? urbanPulseApi.getFloodWards({ tier: tierArg, limit: 150, signal: controller.signal })
        : urbanPulseApi.getFloodH3(level === 'h3_res7' ? 7 : 8, {
            tier: tierArg,
            limit: 1400,
            signal: controller.signal,
          });

    req
      .then((res) => {
        setGeoData(res);
        setSelectedProps(res.features[0]?.properties ?? null);
      })
      .catch((err: unknown) => {
        if ((err as Error)?.name !== 'AbortError') {
          setGeoData(null);
          setSelectedProps(null);
        }
      })
      .finally(() => setLoadingMap(false));

    return () => controller.abort();
  }, [overview, level, tierFilter]);

  // Leaflet map lifecycle
  useEffect(() => {
    if (loadingMain || overview?.availability_status !== 'AVAILABLE' || !mapContainerRef.current) {
      return;
    }

    const map = L.map(mapContainerRef.current, { zoomControl: true }).setView([22.56, 88.36], 11);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 18,
    }).addTo(map);
    const layer = L.layerGroup().addTo(map);
    mapInstanceRef.current = map;
    geoLayerRef.current = layer;
    setMapEpoch((n) => n + 1);

    const timer = setTimeout(() => {
      if (mapInstanceRef.current === map) {
        map?.invalidateSize?.();
      }
    }, 50);

    return () => {
      clearTimeout(timer);
      map?.remove?.();
      if (mapInstanceRef.current === map) {
        mapInstanceRef.current = null;
        geoLayerRef.current = null;
      }
    };
  }, [loadingMain, overview?.availability_status]);

  // Render GeoJSON polygons colored by susceptibility tier (NULL/INSUFFICIENT_DATA distinct)
  useEffect(() => {
    const layer = geoLayerRef.current;
    const map = mapInstanceRef.current;
    if (!layer || !map || !geoData) return;

    layer.clearLayers();
    if (geoData.features.length === 0) return;

    const geoJsonLayer = L.geoJSON(geoData as unknown as GeoJSON.GeoJsonObject, {
      style: (feature) => {
        const props = (feature?.properties ?? {}) as FloodFeatureProperties;
        const tier = props.susceptibility_tier ?? 'INSUFFICIENT_DATA';
        const isSel =
          (props.ward_id && props.ward_id === selectedProps?.ward_id) ||
          (props.h3_index && props.h3_index === selectedProps?.h3_index);
        return {
          color: isSel ? '#0F172A' : '#FFFFFF',
          weight: isSel ? 2.2 : 0.7,
          fillColor: TIER_COLORS[tier] ?? '#CBD5E1',
          fillOpacity: props.susceptibility_score === null ? 0.5 : 0.72,
        };
      },
      onEachFeature: (feature, featureLayer) => {
        const props = (feature.properties ?? {}) as FloodFeatureProperties;
        const label = props.ward_id ? `Ward ${props.ward_id}` : `H3 ${props.h3_index ?? ''}`;
        const scoreStr =
          props.susceptibility_score !== null ? props.susceptibility_score.toFixed(3) : 'NULL';
        featureLayer.bindTooltip(`${label} · ${props.susceptibility_tier} (${scoreStr})`);
        featureLayer.on('click', () => setSelectedProps(props));
      },
    });
    geoJsonLayer.addTo(layer);
  }, [geoData, selectedProps, mapEpoch]);

  const activeLevelDist = useMemo(
    () => distribution?.levels.find((l) => l.level === level) ?? null,
    [distribution, level],
  );

  const tierChartData = useMemo(() => {
    if (!activeLevelDist) return [];
    return (['LOW', 'MODERATE', 'HIGH', 'VERY_HIGH'] as FloodTier[]).map((t) => ({
      tier: t,
      count: activeLevelDist.tier_counts[t] ?? 0,
    }));
  }, [activeLevelDist]);

  const factorShareChartData = useMemo(() => {
    if (!contributions?.global_factor_shares) return [];
    return Object.entries(contributions.global_factor_shares).map(([key, val]) => ({
      factor: FACTOR_LABELS[key] ?? key,
      sharePct: val.mean_share_pct,
      meanContribution: val.mean_contribution,
    }));
  }, [contributions]);

  const selectedUnitContrib = useMemo(() => {
    if (!selectedProps?.ward_id || !contributions) return null;
    return contributions.items.find((c) => c.unit_id === selectedProps.ward_id) ?? null;
  }, [selectedProps, contributions]);

  const highVeryHighCount =
    (activeLevelDist?.tier_counts.HIGH ?? 0) + (activeLevelDist?.tier_counts.VERY_HIGH ?? 0);

  return (
    <div className="space-y-5">
      {/* Epistemic Disclaimer Banner */}
      <div className="bg-amber-50 border border-amber-200 rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-start gap-2.5 min-w-0">
          <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
          <div className="text-xs text-amber-950 space-y-0.5">
            <div className="font-semibold">
              Kolkata Relative Flood Susceptibility Index · NOT Flood Probability
            </div>
            <div className="text-amber-900">
              {overview?.probability_disclaimer ??
                'Relative terrain-driven susceptibility [0, 1] from Copernicus GLO-30 DSM, slope, TWI, and sink depth. Zero observed flood labels exist; waterways, roads, and land cover remain NULL.'}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge status="RULE_BASED_INDEX" />
          <StatusBadge status={overview?.availability_status ?? 'AVAILABLE'} />
        </div>
      </div>

      {/* Controls Strip */}
      <div className="bg-white border border-slate-200 rounded-lg p-4 flex flex-wrap items-end gap-4">
        <div>
          <label htmlFor="flood-level-select" className="block text-[11px] font-medium text-slate-600 mb-1">
            Spatial Aggregation Level
          </label>
          <select
            id="flood-level-select"
            value={level}
            onChange={(e) => setLevel(e.target.value as FloodSpatialLevel)}
            className="px-3 py-1.5 text-xs bg-white border border-slate-300 rounded font-mono"
          >
            <option value="wards">KMC Wards (141 Polygons)</option>
            <option value="h3_res7">H3 Resolution 7 (195 Cells)</option>
            <option value="h3_res8">H3 Resolution 8 (1,365 Cells)</option>
          </select>
        </div>

        <div>
          <label htmlFor="flood-tier-select" className="block text-[11px] font-medium text-slate-600 mb-1">
            Susceptibility Tier Filter
          </label>
          <select
            id="flood-tier-select"
            value={tierFilter}
            onChange={(e) => setTierFilter(e.target.value as 'ALL' | FloodTier)}
            className="px-3 py-1.5 text-xs bg-white border border-slate-300 rounded font-mono"
          >
            <option value="ALL">All Tiers</option>
            <option value="VERY_HIGH">VERY_HIGH (0.75–1.00)</option>
            <option value="HIGH">HIGH (0.50–0.75)</option>
            <option value="MODERATE">MODERATE (0.25–0.50)</option>
            <option value="LOW">LOW (0.00–0.25)</option>
            <option value="INSUFFICIENT_DATA">INSUFFICIENT_DATA (Missing)</option>
          </select>
        </div>
      </div>

      {errorMsg && (
        <div className="bg-red-50 border border-red-200 rounded-lg p-4 flex items-center gap-2.5 text-xs text-red-800">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {loadingMain && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-24 bg-white border border-slate-200 rounded-lg animate-pulse" />
          ))}
        </div>
      )}

      {!loadingMain && overview?.availability_status === 'AVAILABLE' && (
        <>
          {/* KPI Strip */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="text-[11px] text-slate-500 uppercase tracking-wide">Spatial Units</div>
              <div className="text-xl font-semibold font-mono text-slate-900 mt-1">
                {activeLevelDist?.row_count.toLocaleString() ?? overview.ward_count}
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">Level: {level}</div>
            </div>

            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="text-[11px] text-slate-500 uppercase tracking-wide">Mean Relative Score</div>
              <div className="text-xl font-semibold font-mono text-slate-900 mt-1">
                {activeLevelDist?.score_mean.toFixed(4) ?? '—'}
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">
                Range: {activeLevelDist?.score_min.toFixed(2)}–{activeLevelDist?.score_max.toFixed(2)}
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="text-[11px] text-slate-500 uppercase tracking-wide">High + Very High Units</div>
              <div className="text-xl font-semibold font-mono text-slate-900 mt-1">
                {highVeryHighCount.toLocaleString()}
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">Score ≥ 0.50 relative threshold</div>
            </div>

            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="text-[11px] text-slate-500 uppercase tracking-wide">Excluded NULL Layers</div>
              <div className="text-xl font-semibold font-mono text-slate-900 mt-1">
                {overview.excluded_unavailable_factors.length}
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">Waterways, Roads, Land Cover</div>
            </div>
          </div>

          {/* Interactive Leaflet Map + Selected Unit Inspector */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <section className="lg:col-span-2 bg-white border border-slate-200 rounded-lg p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-slate-900 flex items-center gap-1.5">
                  <Layers className="w-4 h-4 text-sky-600" />
                  Kolkata Susceptibility Map ({geoData?.pagination.returned ?? 0} Displayed)
                </h2>
                <div className="flex flex-wrap items-center gap-2 text-[10px] font-mono">
                  {(['LOW', 'MODERATE', 'HIGH', 'VERY_HIGH', 'INSUFFICIENT_DATA'] as FloodTier[]).map(
                    (t) => (
                      <span key={t} className="inline-flex items-center gap-1">
                        <span
                          className="w-2.5 h-2.5 rounded-sm inline-block border border-slate-300"
                          style={{ backgroundColor: TIER_COLORS[t] }}
                        />
                        {t === 'INSUFFICIENT_DATA' ? 'MISSING' : t}
                      </span>
                    ),
                  )}
                </div>
              </div>

              {loadingMap && (
                <div className="text-xs text-slate-500">Loading spatial geometries…</div>
              )}
              {geoData && geoData.features.length === 0 && !loadingMap && (
                <div className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded p-4">
                  No spatial units match tier filter <span className="font-mono">{tierFilter}</span>.
                </div>
              )}
              <div ref={mapContainerRef} className="h-[340px] w-full rounded border border-slate-200" />
            </section>

            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
              <h2 className="text-sm font-semibold text-slate-900">Selected Unit Inspector</h2>
              {!selectedProps ? (
                <div className="text-xs text-slate-500 py-8 text-center">
                  Click a ward or H3 cell on the map to inspect terrain factors and missing-data fields.
                </div>
              ) : (
                <div className="space-y-3 text-xs">
                  <div className="flex items-center justify-between gap-2 pb-2 border-b border-slate-100">
                    <span className="font-mono font-semibold text-slate-900">
                      {selectedProps.ward_id
                        ? `Ward ${selectedProps.ward_id}`
                        : `H3 ${selectedProps.h3_index}`}
                    </span>
                    <StatusBadge status={selectedProps.susceptibility_tier} />
                  </div>

                  <div className="grid grid-cols-2 gap-2 font-mono">
                    <div className="bg-slate-50 border border-slate-200 rounded p-2">
                      <div className="text-[10px] text-slate-500 font-sans">Relative Score</div>
                      <div className="font-semibold text-slate-900">
                        {selectedProps.susceptibility_score?.toFixed(4) ?? 'NULL'}
                      </div>
                    </div>
                    <div className="bg-slate-50 border border-slate-200 rounded p-2">
                      <div className="text-[10px] text-slate-500 font-sans">D8 TWI Mean</div>
                      <div className="font-semibold text-slate-900">
                        {selectedProps.twi_mean?.toFixed(2) ?? 'NULL'}
                      </div>
                    </div>
                    <div className="bg-slate-50 border border-slate-200 rounded p-2">
                      <div className="text-[10px] text-slate-500 font-sans">DSM Elevation</div>
                      <div className="font-semibold text-slate-900">
                        {selectedProps.elevation_mean_m !== null
                          ? `${selectedProps.elevation_mean_m.toFixed(2)} m`
                          : 'NULL'}
                      </div>
                    </div>
                    <div className="bg-slate-50 border border-slate-200 rounded p-2">
                      <div className="text-[10px] text-slate-500 font-sans">Sink Depth Mean</div>
                      <div className="font-semibold text-slate-900">
                        {selectedProps.sink_depth_mean_m !== null
                          ? `${selectedProps.sink_depth_mean_m.toFixed(2)} m`
                          : 'NULL'}
                      </div>
                    </div>
                  </div>

                  {selectedUnitContrib && (
                    <div className="bg-sky-50 border border-sky-200 rounded p-2.5 space-y-1">
                      <div className="text-[11px] font-semibold text-sky-950">
                        Additive Factor Contributions
                      </div>
                      <div className="grid grid-cols-2 gap-1 text-[11px] font-mono text-sky-900">
                        <div>TWI: +{selectedUnitContrib.contrib_twi_norm?.toFixed(4)}</div>
                        <div>InvElev: +{selectedUnitContrib.contrib_inv_elevation?.toFixed(4)}</div>
                        <div>InvSlope: +{selectedUnitContrib.contrib_inv_slope?.toFixed(4)}</div>
                        <div>Sink: +{selectedUnitContrib.contrib_sink_norm?.toFixed(4)}</div>
                      </div>
                    </div>
                  )}

                  <div className="text-[11px] text-slate-500 space-y-0.5 pt-1">
                    <div>
                      Waterway length: <span className="font-mono">NULL (Unavailable)</span>
                    </div>
                    <div>
                      Impervious fraction: <span className="font-mono">NULL (Unavailable)</span>
                    </div>
                    <div>
                      Observed flood label: <span className="font-mono">NULL (Unavailable)</span>
                    </div>
                  </div>
                </div>
              )}
            </section>
          </div>

          {/* Tier Distribution & Global Factor Shares */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-2">
              <h2 className="text-sm font-semibold text-slate-900">
                Susceptibility Tier Distribution ({level})
              </h2>
              <div className="h-[230px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={tierChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="tier" tick={{ fontSize: 10 }} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: '11px' }} />
                    <Bar dataKey="count" name="Spatial Units" fill="#0284C7" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-2">
              <h2 className="text-sm font-semibold text-slate-900">
                Global Ward Factor Contribution Shares (%)
              </h2>
              <div className="h-[230px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={factorShareChartData} layout="vertical" margin={{ left: 35 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis type="number" tick={{ fontSize: 10 }} />
                    <YAxis dataKey="factor" type="category" tick={{ fontSize: 10 }} width={155} />
                    <Tooltip />
                    <Bar dataKey="sharePct" name="Mean Share (%)" fill="#0F766E" radius={[0, 3, 3, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>
          </div>

          {/* Methodology, Sensitivity & Provenance Footer */}
          {methodology && (
            <section className="bg-slate-50 border border-slate-200 rounded-lg p-4 text-xs text-slate-700 space-y-2">
              <div className="flex items-center gap-2 font-semibold text-slate-900">
                <Info className="w-4 h-4 text-slate-500" />
                Methodology, Sensitivity & Provenance
              </div>
              <p>{methodology.supervised_metrics_status}</p>
              <div className="flex flex-wrap gap-3 text-[11px] font-mono text-slate-600">
                {methodology.sensitivity_analysis_wards.map((s) => (
                  <span key={s.scheme} className="bg-white border border-slate-200 rounded px-2 py-1">
                    {s.scheme}: ρ={s.spearman_rho_vs_baseline.toFixed(3)} ({s.tier_agreement_pct}%)
                  </span>
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
