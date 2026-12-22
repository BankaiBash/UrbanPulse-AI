import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import { AlertCircle, Info, Layers } from 'lucide-react';
import { urbanPulseApi } from '../api/client';
import type { GeoFeatureCollection, GeospatialSummaryResponse } from '../types/api';

function elevationColor(elev: number | null): string {
  if (elev === null || Number.isNaN(elev)) return '#cbd5e1';
  if (elev < 3) return '#1d4ed8';
  if (elev < 6) return '#0284c7';
  if (elev < 9) return '#0d9488';
  if (elev < 12) return '#d97706';
  return '#dc2626';
}

export function GeospatialIntelligence() {
  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const wardLayerRef = useRef<L.GeoJSON | null>(null);
  const h3LayerRef = useRef<L.GeoJSON | null>(null);
  const fittedRef = useRef(false);

  const [summary, setSummary] = useState<GeospatialSummaryResponse | null>(null);
  const [wards, setWards] = useState<GeoFeatureCollection | null>(null);
  const [h3Data, setH3Data] = useState<GeoFeatureCollection | null>(null);
  const [showWards, setShowWards] = useState(true);
  const [showH3, setShowH3] = useState(true);
  const [h3Res, setH3Res] = useState<7 | 8>(7);
  const [selectedFeature, setSelectedFeature] = useState<{
    kind: 'ward' | 'h3';
    id: string;
    props: Record<string, unknown>;
  } | null>(null);
  const [loadingBase, setLoadingBase] = useState(true);
  const [loadingH3, setLoadingH3] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Fetch static base layers (summary + 141 KMC wards) once
  useEffect(() => {
    const controller = new AbortController();
    async function loadBase() {
      setLoadingBase(true);
      setError(null);
      try {
        const [sum, wFc] = await Promise.all([
          urbanPulseApi.getGeospatialSummary(controller.signal),
          urbanPulseApi.getWardsGeoJson(0, 200, controller.signal),
        ]);
        setSummary(sum);
        setWards(wFc);
      } catch (err) {
        if ((err as Error)?.name !== 'AbortError') {
          setError(err instanceof Error ? err.message : 'Failed to load Kolkata ward boundaries.');
        }
      } finally {
        setLoadingBase(false);
      }
    }
    void loadBase();
    return () => controller.abort();
  }, []);

  // Fetch H3 grid independently when resolution switches (no redundant 2.8 MB ward re-download!)
  useEffect(() => {
    const controller = new AbortController();
    async function loadH3() {
      setLoadingH3(true);
      try {
        const hFc = await urbanPulseApi.getH3GeoJson(h3Res, 0, 2000, controller.signal);
        setH3Data(hFc);
      } catch (err) {
        if ((err as Error)?.name !== 'AbortError') {
          setError(err instanceof Error ? err.message : `Failed to load H3 resolution ${h3Res}.`);
        }
      } finally {
        setLoadingH3(false);
      }
    }
    void loadH3();
    return () => controller.abort();
  }, [h3Res]);

  useEffect(() => {
    if (!mapContainerRef.current || mapRef.current) return;
    mapRef.current = L.map(mapContainerRef.current, {
      center: [22.56, 88.36],
      zoom: 11,
      zoomControl: true,
    });
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 18,
    }).addTo(mapRef.current);

    return () => {
      mapRef.current?.remove();
      mapRef.current = null;
      fittedRef.current = false;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    if (h3LayerRef.current) {
      map.removeLayer(h3LayerRef.current);
      h3LayerRef.current = null;
    }
    if (showH3 && h3Data) {
      h3LayerRef.current = L.geoJSON(h3Data as unknown as GeoJSON.GeoJsonObject, {
        style: (feature) => {
          const props = (feature?.properties ?? {}) as Record<string, unknown>;
          const elev = Number(props.elevation_mean_m ?? NaN);
          const isSelected =
            selectedFeature?.kind === 'h3' && selectedFeature.id === String(props.h3_index ?? '');
          return {
            color: isSelected ? '#0f172a' : '#475569',
            weight: isSelected ? 2.2 : 0.6,
            fillColor: elevationColor(Number.isFinite(elev) ? elev : null),
            fillOpacity: isSelected ? 0.65 : 0.35,
          };
        },
        onEachFeature: (feature, layer) => {
          layer.on('click', () => {
            const props = (feature.properties ?? {}) as Record<string, unknown>;
            setSelectedFeature({
              kind: 'h3',
              id: String(props.h3_index ?? ''),
              props,
            });
          });
        },
      }).addTo(map);
    }

    if (wardLayerRef.current) {
      map.removeLayer(wardLayerRef.current);
      wardLayerRef.current = null;
    }
    if (showWards && wards) {
      wardLayerRef.current = L.geoJSON(wards as unknown as GeoJSON.GeoJsonObject, {
        style: (feature) => {
          const props = (feature?.properties ?? {}) as Record<string, unknown>;
          const isSelected =
            selectedFeature?.kind === 'ward' && selectedFeature.id === String(props.ward_id ?? '');
          return {
            color: isSelected ? '#2563eb' : '#0f172a',
            weight: isSelected ? 2.5 : 1.0,
            fillColor: '#2563eb',
            fillOpacity: isSelected ? 0.28 : 0.06,
          };
        },
        onEachFeature: (feature, layer) => {
          layer.on('click', () => {
            const props = (feature.properties ?? {}) as Record<string, unknown>;
            setSelectedFeature({
              kind: 'ward',
              id: String(props.ward_id ?? ''),
              props,
            });
          });
        },
      }).addTo(map);

      if (!fittedRef.current && wardLayerRef.current.getBounds().isValid()) {
        map.fitBounds(wardLayerRef.current.getBounds(), { padding: [16, 16] });
        fittedRef.current = true;
      }
    }
  }, [wards, h3Data, showWards, showH3, selectedFeature]);

  const loading = loadingBase || loadingH3;
  const h3Loaded = h3Data?.features.length ?? 0;
  const h3Total = h3Data?.total ?? h3Loaded;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Geospatial Intelligence</h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Real Kolkata KMC wards (DataMeet) &amp; H3 hexagonal grids enriched with Copernicus DEM GLO-30 elevation (DSM)
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded bg-white border border-slate-200 cursor-pointer">
            <input
              type="checkbox"
              checked={showWards}
              onChange={(e) => setShowWards(e.target.checked)}
              aria-label="Toggle KMC Wards Layer"
            />
            <span>KMC Wards ({wards?.features.length ?? 0})</span>
          </label>
          <label className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded bg-white border border-slate-200 cursor-pointer">
            <input
              type="checkbox"
              checked={showH3}
              onChange={(e) => setShowH3(e.target.checked)}
              aria-label="Toggle H3 Grid Layer"
            />
            <span>
              H3 Res {h3Res} ({h3Loaded.toLocaleString()}
              {h3Total > h3Loaded ? ` / ${h3Total.toLocaleString()}` : ''})
            </span>
          </label>
          <div className="inline-flex rounded border border-slate-200 overflow-hidden bg-white">
            <button
              type="button"
              onClick={() => setH3Res(7)}
              className={`px-2.5 py-1.5 font-mono ${h3Res === 7 ? 'bg-slate-900 text-white' : 'text-slate-600'}`}
            >
              Res 7
            </button>
            <button
              type="button"
              onClick={() => setH3Res(8)}
              className={`px-2.5 py-1.5 font-mono ${h3Res === 8 ? 'bg-slate-900 text-white' : 'text-slate-600'}`}
            >
              Res 8
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="rounded-lg bg-white border border-red-200 p-3 flex items-center gap-2 text-sm text-red-700">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8 bg-white rounded-lg border border-slate-200 overflow-hidden relative">
          <div ref={mapContainerRef} className="w-full h-[460px] z-0" />
          {loading && (
            <div className="absolute top-3 right-3 z-[400] px-2.5 py-1 rounded bg-white/95 border border-slate-200 text-xs text-slate-600">
              Loading GeoJSON…
            </div>
          )}
          <div className="absolute bottom-3 left-3 z-[400] bg-white/95 border border-slate-200 rounded p-2.5 text-[11px]">
            <div className="font-semibold text-slate-800 mb-1">H3 Mean Elevation (m, DSM)</div>
            <div className="flex items-center gap-1.5 text-slate-600">
              <span className="w-3 h-3 rounded-sm bg-[#1d4ed8]" /> &lt;3
              <span className="w-3 h-3 rounded-sm bg-[#0284c7]" /> 3–6
              <span className="w-3 h-3 rounded-sm bg-[#0d9488]" /> 6–9
              <span className="w-3 h-3 rounded-sm bg-[#d97706]" /> 9–12
              <span className="w-3 h-3 rounded-sm bg-[#dc2626]" /> 12+
            </div>
          </div>
        </div>

        <div className="lg:col-span-4 flex flex-col gap-4">
          <div className="bg-white rounded-lg border border-slate-200 p-4">
            <div className="flex items-center gap-2 mb-2">
              <Layers className="w-4 h-4 text-slate-600" />
              <h3 className="text-sm font-semibold text-slate-900">Selected Feature Inspector</h3>
            </div>
            {selectedFeature ? (
              <dl className="grid grid-cols-2 gap-x-2 gap-y-1.5 text-xs mt-2">
                {selectedFeature.kind === 'ward' ? (
                  <>
                    <dt className="text-slate-500">Ward ID</dt>
                    <dd className="font-mono text-slate-900">{String(selectedFeature.props.ward_id ?? '—')}</dd>
                    <dt className="text-slate-500">Area (km²)</dt>
                    <dd className="font-mono text-slate-900">{String(selectedFeature.props.area_km2 ?? '—')}</dd>
                    <dt className="text-slate-500">Repaired?</dt>
                    <dd className="font-mono text-slate-900">
                      {selectedFeature.props.was_geometry_repaired ? 'Yes (make_valid)' : 'No'}
                    </dd>
                  </>
                ) : (
                  <>
                    <dt className="text-slate-500">H3 Index</dt>
                    <dd className="font-mono text-slate-900 truncate">{String(selectedFeature.props.h3_index ?? '—')}</dd>
                    <dt className="text-slate-500">Area (km²)</dt>
                    <dd className="font-mono text-slate-900">{String(selectedFeature.props.cell_area_km2 ?? '—')}</dd>
                    <dt className="text-slate-500">Intersecting Wards</dt>
                    <dd className="font-mono text-slate-900">{String(selectedFeature.props.ward_count ?? 0)}</dd>
                    <dt className="text-slate-500">Elev. Mean (m)</dt>
                    <dd className="font-mono text-slate-900">
                      {selectedFeature.props.elevation_mean_m != null
                        ? String(selectedFeature.props.elevation_mean_m)
                        : 'NULL'}
                    </dd>
                    <dt className="text-slate-500">Slope Mean (°)</dt>
                    <dd className="font-mono text-slate-900">
                      {selectedFeature.props.slope_mean_deg != null
                        ? String(selectedFeature.props.slope_mean_deg)
                        : 'NULL'}
                    </dd>
                    <dt className="text-slate-500">Road Length (km)</dt>
                    <dd className="font-mono text-amber-700">
                      {selectedFeature.props.road_length_km != null
                        ? String(selectedFeature.props.road_length_km)
                        : 'NULL (unavailable)'}
                    </dd>
                    <dt className="text-slate-500">Waterway (km)</dt>
                    <dd className="font-mono text-amber-700">
                      {selectedFeature.props.waterway_length_km != null
                        ? String(selectedFeature.props.waterway_length_km)
                        : 'NULL (unavailable)'}
                    </dd>
                  </>
                )}
              </dl>
            ) : (
              <p className="text-xs text-slate-500">
                Click any KMC ward polygon or H3 hexagon on the map to inspect attributes.
              </p>
            )}
          </div>

          <div className="bg-amber-50 rounded-lg border border-amber-200 p-4 text-xs text-amber-900 flex items-start gap-2">
            <Info className="w-4 h-4 shrink-0 mt-0.5 text-amber-700" />
            <div>
              <div className="font-semibold">Layer Availability Notes</div>
              <ul className="mt-1 space-y-1 list-disc list-inside text-amber-800">
                <li>
                  OSM roads &amp; waterways are currently <strong>unavailable</strong> (Overpass timeout in M1.3) and stored strictly as <code>NULL</code>.
                </li>
                <li>
                  Copernicus GLO-30 is a <strong>DSM</strong> (includes buildings/trees), not bare-earth DTM.
                </li>
                <li>
                  CRS: {summary?.storage_crs ?? 'EPSG:4326'} display, {summary?.metric_crs ?? 'EPSG:32645'} calculations.
                </li>
              </ul>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
