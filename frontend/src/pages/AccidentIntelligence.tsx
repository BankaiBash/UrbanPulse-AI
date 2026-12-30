import { useEffect, useRef, useState } from 'react';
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
import { AlertCircle, AlertTriangle, Info, Layers, ShieldAlert } from 'lucide-react';
import { urbanPulseApi } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type {
  AccidentCoverageResponse,
  AccidentFeatureProperties,
  AccidentGeoJsonCollectionResponse,
  AccidentHotspotResponse,
  AccidentMethodologyResponse,
  AccidentOverviewResponse,
  AccidentRelationshipsResponse,
  AccidentRoadNetworkResponse,
  AccidentSpatialLevel,
  AccidentTemporalResponse,
} from '../types/accidents';

export function AccidentIntelligence() {
  const [level, setLevel] = useState<AccidentSpatialLevel>('wards');

  const [overview, setOverview] = useState<AccidentOverviewResponse | null>(null);
  const [coverage, setCoverage] = useState<AccidentCoverageResponse | null>(null);
  const [geoData, setGeoData] = useState<AccidentGeoJsonCollectionResponse | null>(null);
  const [hotspots, setHotspots] = useState<AccidentHotspotResponse | null>(null);
  const [roadNetwork, setRoadNetwork] = useState<AccidentRoadNetworkResponse | null>(null);
  const [temporal, setTemporal] = useState<AccidentTemporalResponse | null>(null);
  const [relationships, setRelationships] = useState<AccidentRelationshipsResponse | null>(null);
  const [methodology, setMethodology] = useState<AccidentMethodologyResponse | null>(null);

  const [selectedProps, setSelectedProps] = useState<AccidentFeatureProperties | null>(null);
  const [loadingMain, setLoadingMain] = useState(true);
  const [loadingMap, setLoadingMap] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapInstanceRef = useRef<L.Map | null>(null);
  const geoLayerRef = useRef<L.LayerGroup | null>(null);
  const [mapEpoch, setMapEpoch] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoadingMain(true);
    setErrorMsg(null);

    Promise.all([
      urbanPulseApi.getAccidentsOverview(controller.signal),
      urbanPulseApi.getAccidentsCoverage(controller.signal),
      urbanPulseApi.getAccidentsHotspots(controller.signal),
      urbanPulseApi.getAccidentsRoadNetwork(controller.signal),
      urbanPulseApi.getAccidentsTemporal(controller.signal),
      urbanPulseApi.getAccidentsRelationships(controller.signal),
      urbanPulseApi.getAccidentsMethodology(controller.signal),
    ])
      .then(([ov, cov, hot, rn, tp, rel, meth]) => {
        setOverview(ov);
        setCoverage(cov);
        setHotspots(hot);
        setRoadNetwork(rn);
        setTemporal(tp);
        setRelationships(rel);
        setMethodology(meth);
      })
      .catch((err: unknown) => {
        if ((err as Error)?.name !== 'AbortError') {
          setErrorMsg((err as Error).message || 'Failed to load Road Accident Intelligence data.');
        }
      })
      .finally(() => setLoadingMain(false));

    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!overview) return;
    const controller = new AbortController();
    setLoadingMap(true);

    const req =
      level === 'wards'
        ? urbanPulseApi.getAccidentsWards({ limit: 150, signal: controller.signal })
        : urbanPulseApi.getAccidentsH3(level === 'h3_res7' ? 7 : 8, {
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
  }, [overview, level]);

  useEffect(() => {
    const el = mapContainerRef.current;
    if (!el || loadingMain || errorMsg || !overview) return;

    const map = L.map(el, { zoomControl: true }).setView([22.545, 88.355], 11);
    L.tileLayer('https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png', {
      attribution: '&copy; OpenStreetMap contributors &copy; CARTO',
      maxZoom: 18,
    }).addTo(map);
    const layerGroup = L.layerGroup().addTo(map);
    mapInstanceRef.current = map;
    geoLayerRef.current = layerGroup;
    setMapEpoch((prev) => prev + 1);

    const resizeTimer = window.setTimeout(() => {
      map.invalidateSize();
    }, 100);

    return () => {
      window.clearTimeout(resizeTimer);
      layerGroup?.clearLayers();
      map?.remove();
      mapInstanceRef.current = null;
      geoLayerRef.current = null;
    };
  }, [loadingMain, errorMsg, overview]);

  useEffect(() => {
    const layerGroup = geoLayerRef.current;
    const map = mapInstanceRef.current;
    if (!layerGroup || !map || !geoData) return;

    layerGroup.clearLayers();
    const selectedKey = selectedProps?.ward_id ?? selectedProps?.h3_index;

    L.geoJSON(geoData as unknown as GeoJSON.GeoJsonObject, {
      style: (feature) => {
        const props = (feature?.properties ?? {}) as AccidentFeatureProperties;
        const key = props.ward_id ?? props.h3_index;
        const isSelected = selectedKey !== undefined && key === selectedKey;
        const risk = props.relative_road_risk_index;
        let fillColor = '#CBD5E1';
        if (risk !== null && risk !== undefined) {
          fillColor =
            risk >= 0.6
              ? '#DC2626'
              : risk >= 0.4
              ? '#F97316'
              : risk >= 0.2
              ? '#F59E0B'
              : '#10B981';
        } else if (props.road_data_available) {
          fillColor = '#3B82F6';
        }
        return {
          fillColor,
          fillOpacity: risk !== null && risk !== undefined ? 0.65 : 0.45,
          color: isSelected ? '#0F172A' : '#64748B',
          weight: isSelected ? 2.4 : 0.9,
        };
      },
      onEachFeature: (feature, layer) => {
        const props = (feature.properties ?? {}) as AccidentFeatureProperties;
        const label = props.ward_id ? `Ward ${props.ward_id}` : `H3 ${props.h3_index}`;
        const accTxt = props.accident_count == null ? 'Unavailable (NULL)' : String(props.accident_count);
        const roadTxt = props.road_length_km == null ? 'Unavailable (NULL)' : `${props.road_length_km.toFixed(2)} km`;
        const riskTxt =
          props.relative_road_risk_index == null ? 'Unavailable (NULL)' : props.relative_road_risk_index.toFixed(3);
        layer.bindTooltip(
          `<strong>${label}</strong><br/>Road Exposure Index: ${riskTxt}<br/>Road Length: ${roadTxt}<br/>Accidents: ${accTxt}`,
          { sticky: true },
        );
        layer.on('click', () => setSelectedProps(props));
      },
    }).addTo(layerGroup);
  }, [geoData, selectedProps, mapEpoch]);

  if (loadingMain) {
    return (
      <div className="space-y-4">
        <div className="h-24 rounded-lg bg-white border border-slate-200 animate-pulse" />
        <div className="h-[440px] rounded-lg bg-white border border-slate-200 animate-pulse" />
      </div>
    );
  }

  if (errorMsg || !overview) {
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 p-4 flex items-start gap-3 text-red-900">
        <AlertCircle className="w-5 h-5 shrink-0 mt-0.5 text-red-600" />
        <div>
          <p className="font-semibold text-sm">Road Accident Intelligence Unavailable</p>
          <p className="text-xs mt-1">{errorMsg || 'Unable to load accident intelligence endpoints.'}</p>
        </div>
      </div>
    );
  }

  const coverageEntries = Object.entries(coverage?.coverage_diagnostics_pct ?? {});
  const selectedLabel = selectedProps?.ward_id
    ? `KMC Ward ${selectedProps.ward_id}`
    : selectedProps?.h3_index
    ? `H3 Cell ${selectedProps.h3_index}`
    : 'Select a ward or H3 cell';

  return (
    <div className="space-y-6">
      {/* Honest Data-Availability Banner */}
      <div className="rounded-lg border border-amber-300 bg-amber-50 p-4 flex flex-col sm:flex-row sm:items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-sm font-semibold text-amber-950">
                Kolkata Road Accident Intelligence — {overview.modelling_case}
              </h2>
              <StatusBadge status={overview.availability_status} />
            </div>
            <p className="text-xs text-amber-900 mt-1">{overview.disclaimer}</p>
          </div>
        </div>
        <span className="shrink-0 text-[11px] font-mono px-2 py-1 rounded bg-white border border-amber-200 text-amber-900">
          Supervised ML: {overview.supervised_ml_feasible ? 'Yes' : 'Blocked (0 Labels)'}
        </span>
      </div>

      {/* KPI Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white rounded-lg border border-slate-200 p-4">
          <p className="text-[11px] uppercase tracking-wider text-slate-500 font-semibold">Modelling Regime</p>
          <p className="text-sm font-bold text-slate-900 mt-1 font-mono break-all">{overview.modelling_case}</p>
          <p className="text-xs text-slate-600 mt-1">No synthetic hotspots generated</p>
        </div>
        <div className="bg-white rounded-lg border border-slate-200 p-4">
          <p className="text-[11px] uppercase tracking-wider text-slate-500 font-semibold">Accident Records</p>
          <p className="text-2xl font-bold text-slate-900 mt-1">{overview.observation_count}</p>
          <p className="text-xs text-red-700 mt-1 font-medium">UNAVAILABLE (100% missing)</p>
        </div>
        <div className="bg-white rounded-lg border border-slate-200 p-4">
          <p className="text-[11px] uppercase tracking-wider text-slate-500 font-semibold">Spatial Grid Ready</p>
          <p className="text-2xl font-bold text-slate-900 mt-1">
            {overview.ward_count} <span className="text-sm font-normal text-slate-500">Wards</span>
          </p>
          <p className="text-xs text-slate-600 mt-1">
            {overview.h3_res7_count} H3 Res7 · {overview.h3_res8_count} H3 Res8
          </p>
        </div>
        <div className="bg-white rounded-lg border border-slate-200 p-4">
          <p className="text-[11px] uppercase tracking-wider text-slate-500 font-semibold">OSM Road Network</p>
          <p className="text-2xl font-bold text-slate-900 mt-1">
            {roadNetwork?.wards_with_roads ?? 0} <span className="text-sm font-normal text-slate-500">/ 141 Wards</span>
          </p>
          <p className="text-xs text-amber-800 mt-1">{roadNetwork?.availability_status ?? 'UNAVAILABLE'}</p>
        </div>
      </div>

      {/* Interactive Map + Zone Detail */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-white rounded-lg border border-slate-200 p-4 flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Layers className="w-4 h-4 text-slate-700" />
              <h3 className="text-sm font-semibold text-slate-900">
                Kolkata Spatial Coverage &amp; Readiness Map ({coverage?.boundary_crs ?? 'EPSG:4326'})
              </h3>
            </div>
            <div className="flex items-center gap-1 bg-slate-100 p-1 rounded-md">
              {(['wards', 'h3_res7', 'h3_res8'] as AccidentSpatialLevel[]).map((lvl) => (
                <button
                  key={lvl}
                  type="button"
                  onClick={() => setLevel(lvl)}
                  className={`px-2.5 py-1 text-xs font-medium rounded transition-colors ${
                    level === lvl ? 'bg-slate-900 text-white' : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  {lvl === 'wards' ? 'Wards (141)' : lvl === 'h3_res7' ? 'H3 Res 7 (195)' : 'H3 Res 8 (1,365)'}
                </button>
              ))}
            </div>
          </div>

          <div className="relative h-[400px] w-full rounded-md overflow-hidden border border-slate-200 bg-slate-50">
            <div ref={mapContainerRef} className="h-full w-full" aria-label="Kolkata accident coverage map" />
            {loadingMap && (
              <div className="absolute inset-0 bg-white/70 flex items-center justify-center text-xs font-medium text-slate-700">
                Loading {level} polygons…
              </div>
            )}
          </div>

          {/* Map Legend */}
          <div className="flex flex-wrap items-center gap-3 text-xs text-slate-600 pt-1">
            {overview.roads_available ? (
              <>
                <span className="font-semibold text-slate-700">Relative Road Exposure (NOT Accident Hotspots):</span>
                <span className="inline-flex items-center gap-1"><span className="w-3 h-3 rounded-sm bg-[#10B981] inline-block" /> &lt;0.20</span>
                <span className="inline-flex items-center gap-1"><span className="w-3 h-3 rounded-sm bg-[#F59E0B] inline-block" /> 0.20–0.40</span>
                <span className="inline-flex items-center gap-1"><span className="w-3 h-3 rounded-sm bg-[#F97316] inline-block" /> 0.40–0.60</span>
                <span className="inline-flex items-center gap-1"><span className="w-3 h-3 rounded-sm bg-[#DC2626] inline-block" /> &ge;0.60</span>
              </>
            ) : (
              <span className="inline-flex items-center gap-1.5">
                <span className="w-3 h-3 rounded-sm bg-[#CBD5E1] border border-slate-500 inline-block" />
                Verified Boundary · Accident &amp; Road Data Unavailable (NULL)
              </span>
            )}
          </div>
        </div>

        {/* Selected Zone Inspector */}
        <div className="bg-white rounded-lg border border-slate-200 p-4 flex flex-col gap-3">
          <div className="flex items-center justify-between border-b border-slate-100 pb-2">
            <h3 className="text-sm font-semibold text-slate-900">Selected Zone Diagnostics</h3>
            <StatusBadge status={overview.availability_status} />
          </div>
          <p className="text-xs font-mono font-semibold text-slate-800">{selectedLabel}</p>
          {selectedProps ? (
            <dl className="grid grid-cols-2 gap-y-2 gap-x-3 text-xs">
              <dt className="text-slate-500">Area (km²)</dt>
              <dd className="font-mono text-slate-900 text-right">
                {(selectedProps.area_km2 ?? selectedProps.cell_area_km2)?.toFixed(3) ?? '—'}
              </dd>
              <dt className="text-slate-500">Accident Count</dt>
              <dd className="font-mono text-amber-800 text-right">
                {selectedProps.accident_count ?? 'Unavailable (NULL)'}
              </dd>
              <dt className="text-slate-500">Hotspot Gi* z-score</dt>
              <dd className="font-mono text-amber-800 text-right">
                {selectedProps.hotspot_z_score ?? 'Unavailable (NULL)'}
              </dd>
              <dt className="text-slate-500">Road Risk Index</dt>
              <dd className="font-mono text-slate-900 text-right">
                {selectedProps.relative_road_risk_index != null
                  ? selectedProps.relative_road_risk_index.toFixed(4)
                  : 'Unavailable (NULL)'}
              </dd>
              <dt className="text-slate-500">Road Length (km)</dt>
              <dd className="font-mono text-slate-900 text-right">
                {selectedProps.road_length_km != null ? selectedProps.road_length_km.toFixed(2) : 'Unavailable (NULL)'}
              </dd>
              <dt className="text-slate-500">Intersections</dt>
              <dd className="font-mono text-slate-900 text-right">
                {selectedProps.intersection_count != null ? selectedProps.intersection_count : 'Unavailable (NULL)'}
              </dd>
              <dt className="text-slate-500">2024 Wet Hours (ERA5)</dt>
              <dd className="font-mono text-slate-900 text-right">
                {selectedProps.era5_2024_wet_hours_gt0mm ?? '—'} h
              </dd>
            </dl>
          ) : (
            <p className="text-xs text-slate-500">Click any polygon on the map to inspect its fields.</p>
          )}

          {/* Coverage Diagnostics */}
          <div className="border-t border-slate-100 pt-3 mt-1 space-y-2">
            <p className="text-xs font-semibold text-slate-800">Input Coverage Diagnostics</p>
            {coverageEntries.map(([label, pct]) => (
              <div key={label} className="space-y-1">
                <div className="flex justify-between text-[11px] text-slate-600">
                  <span>{label}</span>
                  <span className="font-mono font-semibold">{pct.toFixed(0)}%</span>
                </div>
                <div className="h-1.5 rounded-full bg-slate-100 overflow-hidden">
                  <div
                    className={`h-full ${pct === 100 ? 'bg-emerald-500' : 'bg-red-400'}`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Weather Hazard Context + Unavailable Analytical Domains */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white rounded-lg border border-slate-200 p-4">
          <div className="flex items-start justify-between gap-2 mb-3">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                2024 ERA5 Weather Hazard Context (Not Accident Counts)
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                {relationships?.weather_spatial_resolution} · n = {relationships?.weather_sample_size ?? 0} hours
              </p>
            </div>
            <StatusBadge status="CONTEXT_ONLY" />
          </div>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={relationships?.monthly_weather_hazard ?? []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="month" tick={{ fontSize: 10 }} />
                <YAxis tick={{ fontSize: 10 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="wet_hours" name="Wet Hours (>0 mm/h)" fill="#3B82F6" />
                <Bar dataKey="heavy_rain_hours_ge10mm" name="Heavy Rain (>=10 mm/h)" fill="#F97316" />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="text-[11px] text-slate-600 mt-2">{relationships?.weather_limitation}</p>
        </div>

        {/* Honest Unavailable Analytical Panels */}
        <div className="bg-white rounded-lg border border-slate-200 p-4 space-y-3">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-slate-700" />
            <h3 className="text-sm font-semibold text-slate-900">
              Analytical Modules Pending Required Datasets
            </h3>
          </div>
          <div className="space-y-2.5 text-xs">
            <div className="p-3 rounded border border-slate-200 bg-slate-50">
              <div className="flex justify-between font-semibold text-slate-800">
                <span>1. Hotspot Detection &amp; Statistical Significance (Gi* / DBSCAN)</span>
                <StatusBadge status={hotspots?.statistical_significance_status ?? 'UNAVAILABLE'} />
              </div>
              <p className="text-slate-600 mt-1">{hotspots?.note}</p>
            </div>
            <div className="p-3 rounded border border-slate-200 bg-slate-50">
              <div className="flex justify-between font-semibold text-slate-800">
                <span>2. Temporal Accident Trends &amp; Severity Distribution</span>
                <StatusBadge status={temporal?.availability_status ?? 'UNAVAILABLE'} />
              </div>
              <p className="text-slate-600 mt-1">{temporal?.limitation}</p>
            </div>
            <div className="p-3 rounded border border-slate-200 bg-slate-50">
              <div className="flex justify-between font-semibold text-slate-800">
                <span>3. Road Classification &amp; Traffic Congestion Relationships</span>
                <StatusBadge status={relationships?.traffic_relationship_status ?? 'UNAVAILABLE'} />
              </div>
              <p className="text-slate-600 mt-1">
                {roadNetwork?.note} {relationships?.traffic_limitation}
              </p>
            </div>
          </div>
        </div>
      </div>

      {/* Methodology, Provenance & Limitations */}
      {methodology && (
        <div className="bg-white rounded-lg border border-slate-200 p-4 space-y-3">
          <div className="flex items-center gap-2">
            <Info className="w-4 h-4 text-slate-700" />
            <h3 className="text-sm font-semibold text-slate-900">
              Methodology, Provenance &amp; Required Inputs
            </h3>
          </div>
          <p className="text-xs text-slate-700">{methodology.distinction_note}</p>
          <p className="text-xs text-slate-600">{methodology.reason}</p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs pt-1">
            <div>
              <p className="font-semibold text-slate-800 mb-1">Required Data to Unlock Modelling</p>
              <ul className="list-disc pl-4 space-y-1 text-slate-600">
                {methodology.required_data_to_unlock.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>
            <div>
              <p className="font-semibold text-slate-800 mb-1">Explicitly Excluded Datasets</p>
              <ul className="list-disc pl-4 space-y-1 text-slate-600">
                {Object.entries(methodology.excluded_datasets).map(([k, v]) => (
                  <li key={k}>
                    <span className="font-mono font-semibold">{k}</span>: {v}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
