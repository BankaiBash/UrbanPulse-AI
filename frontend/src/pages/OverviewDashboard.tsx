import { useEffect, useState } from 'react';
import { AlertCircle, Database, Layers, MapPin, Mountain, ThermometerSun } from 'lucide-react';
import { urbanPulseApi } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type {
  DomainSummaryResponse,
  GeospatialSummaryResponse,
  QualityResultItem,
  WarehouseSummaryResponse,
} from '../types/api';

export function OverviewDashboard() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [warehouse, setWarehouse] = useState<WarehouseSummaryResponse | null>(null);
  const [weather, setWeather] = useState<DomainSummaryResponse | null>(null);
  const [geo, setGeo] = useState<GeospatialSummaryResponse | null>(null);
  const [quality, setQuality] = useState<QualityResultItem[]>([]);
  const [latestRun, setLatestRun] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const [wSum, wxSum, geoSum, qRes, runs] = await Promise.all([
          urbanPulseApi.getWarehouseSummary(),
          urbanPulseApi.getWeatherSummary(),
          urbanPulseApi.getGeospatialSummary(),
          urbanPulseApi.getWarehouseQuality(),
          urbanPulseApi.getIngestionRuns(1),
        ]);
        if (!active) return;
        setWarehouse(wSum);
        setWeather(wxSum);
        setGeo(geoSum);
        setQuality(qRes.items);
        setLatestRun(runs.items[0] ?? null);
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'Unable to load dashboard summary.');
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, []);

  if (loading) {
    return (
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4" data-testid="overview-loading">
        {[...Array(4)].map((_, i) => (
          <div key={i} className="h-28 rounded-lg bg-white border border-slate-200 animate-pulse" />
        ))}
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-lg bg-white border border-red-200 border-l-4 border-l-red-600 p-4 flex items-start gap-3">
        <AlertCircle className="w-5 h-5 text-red-600 shrink-0 mt-0.5" />
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Backend Connection Error</h2>
          <p className="text-sm text-slate-600 mt-0.5">{error}</p>
        </div>
      </div>
    );
  }

  const wardCount = Number((geo?.wards as Record<string, unknown> | null)?.distinct_wards ?? 0);
  const wardArea = Number((geo?.wards as Record<string, unknown> | null)?.total_area_km2 ?? 0);
  const h3Res = (geo?.h3 as Record<string, unknown> | null)?.resolutions as
    | Record<string, Record<string, unknown>>
    | undefined;
  const h3Res7 = Number(h3Res?.['7']?.cell_count ?? 0);
  const h3Res8 = Number(h3Res?.['8']?.cell_count ?? 0);
  const elevStats = (geo?.elevation as Record<string, unknown> | null)?.elevation_stats_m as
    | Record<string, number>
    | undefined;

  return (
    <div className="flex flex-col gap-5">
      {/* Header Context */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Kolkata Urban Overview</h2>
          <p className="text-xs text-slate-500 mt-0.5">
            All metrics queried live from DuckDB warehouse · Storage CRS {geo?.storage_crs ?? 'EPSG:4326'} · Metric CRS {geo?.metric_crs ?? 'EPSG:32645'}
          </p>
        </div>
        {weather?.coverage_start_utc && (
          <div className="px-2.5 py-1 rounded border border-slate-200 bg-white text-xs font-mono text-slate-600">
            Weather window: {weather.coverage_start_utc.slice(0, 10)} → {weather.coverage_end_utc?.slice(0, 10)}
          </div>
        )}
      </div>

      {/* Primary KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="bg-white rounded-lg border border-slate-200 p-4">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>Weather Observations</span>
            <ThermometerSun className="w-4 h-4 text-blue-600" />
          </div>
          <div className="mt-2 text-2xl font-semibold font-mono tabular-nums text-slate-900">
            {weather?.available ? weather.record_count.toLocaleString() : '—'}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {weather?.parameters.length ?? 0} hourly ERA5 variables
          </div>
        </div>

        <div className="bg-white rounded-lg border border-slate-200 p-4">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>KMC Municipal Wards</span>
            <MapPin className="w-4 h-4 text-teal-600" />
          </div>
          <div className="mt-2 text-2xl font-semibold font-mono tabular-nums text-slate-900">
            {wardCount > 0 ? wardCount.toLocaleString() : '—'}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {wardArea > 0 ? `${wardArea.toFixed(1)} km² (DataMeet legacy)` : 'Unavailable'}
          </div>
        </div>

        <div className="bg-white rounded-lg border border-slate-200 p-4">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>H3 Spatial Index Cells</span>
            <Layers className="w-4 h-4 text-indigo-600" />
          </div>
          <div className="mt-2 text-2xl font-semibold font-mono tabular-nums text-slate-900">
            {h3Res7.toLocaleString()} <span className="text-sm font-normal text-slate-400">/</span>{' '}
            {h3Res8.toLocaleString()}
          </div>
          <div className="mt-1 text-xs text-slate-500">Res 7 / Res 8 (multi-ward aware)</div>
        </div>

        <div className="bg-white rounded-lg border border-slate-200 p-4">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>Elevation Coverage (DSM)</span>
            <Mountain className="w-4 h-4 text-slate-600" />
          </div>
          <div className="mt-2 text-2xl font-semibold font-mono tabular-nums text-slate-900">
            {elevStats ? `${elevStats.mean.toFixed(1)} m` : '—'}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {elevStats
              ? `Mean · ${elevStats.valid_pixels.toLocaleString()} px (Copernicus GLO-30)`
              : 'Unavailable'}
          </div>
        </div>
      </div>

      {/* Availability Breakdown & Latest Ingestion Run */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-7 bg-white rounded-lg border border-slate-200 p-4">
          <div className="flex items-center gap-2 mb-3">
            <Database className="w-4 h-4 text-slate-600" />
            <h3 className="text-sm font-semibold text-slate-900">
              Dataset Availability Summary ({warehouse?.total_datasets ?? 0} registered)
            </h3>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-4">
            {Object.entries(warehouse?.availability_breakdown ?? {}).map(([status, count]) => (
              <div key={status} className="rounded border border-slate-200 bg-slate-50 p-3 flex items-center justify-between gap-2">
                <StatusBadge status={status} />
                <div className="text-lg font-semibold font-mono tabular-nums text-slate-900">
                  {count}
                </div>
              </div>
            ))}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="border-b border-slate-200 text-left text-slate-500 uppercase">
                  <th className="py-2 pr-3 font-medium">Dataset</th>
                  <th className="py-2 px-3 font-medium">Status</th>
                  <th className="py-2 px-3 font-medium text-right">Records</th>
                  <th className="py-2 pl-3 font-medium">Provenance</th>
                </tr>
              </thead>
              <tbody className="font-mono tabular-nums">
                {warehouse?.datasets.map((ds) => (
                  <tr key={ds.dataset_id} className="border-b border-slate-100 last:border-0">
                    <td className="py-2 pr-3 text-slate-800 font-medium">{ds.dataset_id}</td>
                    <td className="py-2 px-3">
                      <StatusBadge status={ds.availability_status} />
                    </td>
                    <td className="py-2 px-3 text-right text-slate-700">
                      {ds.record_count.toLocaleString()}
                    </td>
                    <td className="py-2 pl-3 text-slate-500">{ds.provenance}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="lg:col-span-5 flex flex-col gap-4">
          {/* Latest Run */}
          <div className="bg-white rounded-lg border border-slate-200 p-4">
            <h3 className="text-sm font-semibold text-slate-900 mb-3">Latest Ingestion Run</h3>
            {latestRun ? (
              <div className="flex flex-col gap-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-slate-500">{String(latestRun.run_id ?? '')}</span>
                  <StatusBadge status={String(latestRun.status ?? 'unknown')} />
                </div>
                <div className="text-slate-800 font-medium">
                  {String(latestRun.operation ?? '')} · {String(latestRun.source ?? '')}
                </div>
                <div className="font-mono text-slate-500">
                  Retrieved: {Number(latestRun.records_retrieved ?? 0).toLocaleString()} · Accepted:{' '}
                  {Number(latestRun.records_accepted ?? 0).toLocaleString()}
                </div>
                <div className="font-mono text-[11px] text-slate-400">
                  {String(latestRun.started_at_utc ?? '')}
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-500">No ingestion runs recorded yet.</p>
            )}
          </div>

          {/* Quality Snapshot */}
          <div className="bg-white rounded-lg border border-slate-200 p-4 flex-1">
            <h3 className="text-sm font-semibold text-slate-900 mb-3">Data Quality Overview</h3>
            <div className="flex flex-col gap-2">
              {quality.map((q) => (
                <div
                  key={q.dataset_id}
                  className="flex items-center justify-between text-xs py-1.5 border-b border-slate-100 last:border-0"
                >
                  <span className="font-mono text-slate-700 truncate pr-2">{q.dataset_id}</span>
                  <span className="font-mono tabular-nums font-semibold text-slate-900 shrink-0">
                    {q.quality_score !== null ? `${q.quality_score.toFixed(1)} / 100` : 'NULL'}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
