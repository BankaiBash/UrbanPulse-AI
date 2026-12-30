import { useEffect, useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { urbanPulseApi } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type {
  TransitCitiesResponse,
  TransitExplainMetadataResponse,
  TransitExplainResponse,
  TransitForecastResponse,
  TransitGlobalImportanceResponse,
  TransitHorizon,
  TransitKolkataInfrastructureResponse,
  TransitLimitationsResponse,
  TransitModelsResponse,
  TransitStationsResponse,
} from '../types/transit';

const HORIZONS: TransitHorizon[] = [1, 3, 6, 12, 24];

function shortUtc(ts: string): string {
  return ts.replace('T', ' ').slice(5, 16) + 'Z';
}

function formatContribution(value: number, direction: 'positive' | 'negative' | 'neutral'): string {
  const absVal = Math.abs(value);
  if (absVal <= 1e-12) return '0.00 pax/hr';
  if (absVal < 5e-5 || direction === 'neutral') return '~0.0000 pax/hr (negligible)';
  const sign = value > 0 ? '+' : '';
  if (absVal < 0.01) return `${sign}${value.toFixed(4)} pax/hr`;
  return `${sign}${value.toFixed(2)} pax/hr`;
}

export function TransitIntelligence() {
  const [cityTab, setCityTab] = useState<'nyc' | 'kolkata'>('nyc');
  const [cities, setCities] = useState<TransitCitiesResponse | null>(null);
  const [stationsData, setStationsData] = useState<TransitStationsResponse | null>(null);
  const [modelsData, setModelsData] = useState<TransitModelsResponse | null>(null);
  const [limitations, setLimitations] = useState<TransitLimitationsResponse | null>(null);
  const [kolkataInfra, setKolkataInfra] = useState<TransitKolkataInfrastructureResponse | null>(null);

  const [selectedBorough, setSelectedBorough] = useState<string>('');
  const [selectedStationId, setSelectedStationId] = useState<string>('');
  const [horizon, setHorizon] = useState<TransitHorizon>(1);

  const [forecast, setForecast] = useState<TransitForecastResponse | null>(null);
  const [explain, setExplain] = useState<TransitExplainResponse | null>(null);
  const [globalXai, setGlobalXai] = useState<TransitGlobalImportanceResponse | null>(null);
  const [explainMeta, setExplainMeta] = useState<TransitExplainMetadataResponse | null>(null);
  const [loadingInit, setLoadingInit] = useState(true);
  const [loadingForecast, setLoadingForecast] = useState(false);
  const [loadingExplain, setLoadingExplain] = useState(false);
  const [explainError, setExplainError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setLoadingInit(true);
    setError(null);
    Promise.all([
      urbanPulseApi.getTransitCities(controller.signal),
      urbanPulseApi.getTransitStations({ limit: 500, signal: controller.signal }),
      urbanPulseApi.getTransitModels(controller.signal),
      urbanPulseApi.getTransitLimitations(controller.signal),
      urbanPulseApi.getTransitKolkataInfrastructure(controller.signal),
      urbanPulseApi.getTransitGlobalImportance(controller.signal).catch(() => null),
      urbanPulseApi.getTransitExplainMetadata(controller.signal).catch(() => null),
    ])
      .then(([cRes, sRes, mRes, lRes, kRes, gxRes, emRes]) => {
        setCities(cRes);
        setStationsData(sRes);
        setModelsData(mRes);
        setLimitations(lRes);
        setKolkataInfra(kRes);
        setGlobalXai(gxRes);
        setExplainMeta(emRes);
        if (sRes.stations.length > 0) {
          setSelectedStationId(sRes.stations[0].station_complex_id);
        }
      })
      .catch((err: unknown) => {
        if ((err as { name?: string })?.name !== 'AbortError') {
          setError(err instanceof Error ? err.message : 'Failed to load transit intelligence data.');
        }
      })
      .finally(() => setLoadingInit(false));

    return () => controller.abort();
  }, []);

  const filteredStations = useMemo(() => {
    if (!stationsData) return [];
    if (!selectedBorough) return stationsData.stations;
    return stationsData.stations.filter((s) => s.borough === selectedBorough);
  }, [stationsData, selectedBorough]);

  useEffect(() => {
    if (filteredStations.length === 0) return;
    if (!filteredStations.some((s) => s.station_complex_id === selectedStationId)) {
      setSelectedStationId(filteredStations[0].station_complex_id);
    }
  }, [filteredStations, selectedStationId]);

  useEffect(() => {
    if (cityTab !== 'nyc' || !selectedStationId) return;
    const controller = new AbortController();
    setLoadingForecast(true);
    setExplain(null);
    setExplainError(null);
    setError(null);
    urbanPulseApi
      .postTransitForecast(
        { station_complex_id: selectedStationId, horizon_hours: horizon },
        controller.signal,
      )
      .then((res) => setForecast(res))
      .catch((err: unknown) => {
        if ((err as { name?: string })?.name !== 'AbortError') {
          setError(err instanceof Error ? err.message : 'Failed to generate transit forecast.');
        }
      })
      .finally(() => setLoadingForecast(false));

    return () => controller.abort();
  }, [cityTab, selectedStationId, horizon]);

  useEffect(() => {
    if (cityTab !== 'nyc' || !forecast) return;
    if (forecast.station_complex_id !== selectedStationId || forecast.requested_horizon_hours !== horizon) {
      return;
    }
    const controller = new AbortController();
    setLoadingExplain(true);
    setExplainError(null);
    urbanPulseApi
      .postTransitExplain(
        {
          station_complex_id: forecast.station_complex_id,
          horizon_hours: horizon,
          origin_timestamp_utc: forecast.origin_timestamp_utc,
        },
        controller.signal,
      )
      .then((res) => setExplain(res))
      .catch((err: unknown) => {
        if ((err as { name?: string })?.name !== 'AbortError') {
          setExplainError(err instanceof Error ? err.message : 'Explanation unavailable for this forecast.');
        }
      })
      .finally(() => setLoadingExplain(false));

    return () => controller.abort();
  }, [cityTab, forecast, selectedStationId, horizon]);

  const selectedStationMeta = useMemo(
    () => stationsData?.stations.find((s) => s.station_complex_id === selectedStationId) ?? null,
    [stationsData, selectedStationId],
  );

  const chartData = useMemo(() => {
    if (!forecast) return [];
    const histRows = forecast.history_window.map((pt) => ({
      time: shortUtc(pt.timestamp_utc),
      observed: pt.ridership,
      predicted: null as number | null,
      actualFuture: null as number | null,
      seasonal168: null as number | null,
    }));
    const fcRows = forecast.multi_horizon_forecasts.map((pt) => ({
      time: `${shortUtc(pt.target_timestamp_utc)} (+${pt.horizon_hours}h)`,
      observed: null as number | null,
      predicted: pt.predicted_ridership,
      actualFuture: pt.actual_ridership,
      seasonal168: pt.seasonal_naive_168h,
    }));
    return [...histRows, ...fcRows];
  }, [forecast]);

  const horizonPerfRows = useMemo(() => {
    if (!modelsData) return [];
    return modelsData.performance_table.filter((r) => r.horizon_hours === horizon);
  }, [modelsData, horizon]);

  if (loadingInit) {
    return (
      <div className="space-y-4">
        <div className="h-24 rounded-lg bg-white border border-slate-200 animate-pulse" />
        <div className="h-80 rounded-lg bg-white border border-slate-200 animate-pulse" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="bg-white border border-slate-200 rounded-lg p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-xl font-semibold text-slate-900">Transit Demand Forecasting</h2>
              <StatusBadge status={cityTab === 'nyc' ? 'BENCHMARK' : 'STATIC ONLY'} />
            </div>
            <p className="text-sm text-slate-600 mt-1">
              {cities?.nyc_benchmark_disclaimer ??
                'NYC MTA hourly subway ridership benchmark (386-station cohort). Separate from Kolkata static GTFS topology.'}
            </p>
          </div>
          <div className="flex items-center gap-2" role="tablist" aria-label="Transit dataset selector">
            <button
              type="button"
              role="tab"
              aria-selected={cityTab === 'nyc'}
              onClick={() => setCityTab('nyc')}
              className={`px-3 py-1.5 rounded-md text-xs font-medium border ${
                cityTab === 'nyc'
                  ? 'bg-slate-900 text-white border-slate-900'
                  : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
              }`}
            >
              NYC MTA (Forecasting Benchmark)
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={cityTab === 'kolkata'}
              onClick={() => setCityTab('kolkata')}
              className={`px-3 py-1.5 rounded-md text-xs font-medium border ${
                cityTab === 'kolkata'
                  ? 'bg-slate-900 text-white border-slate-900'
                  : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
              }`}
            >
              Kolkata GTFS (Static Infrastructure)
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 text-red-800 rounded-lg p-4 text-sm" role="alert">
          {error}
        </div>
      )}

      {cityTab === 'nyc' ? (
        <>
          <div className="bg-white border border-slate-200 rounded-lg p-5">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div>
                <label htmlFor="transit-borough" className="block text-xs font-medium text-slate-600 mb-1">
                  Borough
                </label>
                <select
                  id="transit-borough"
                  value={selectedBorough}
                  onChange={(e) => setSelectedBorough(e.target.value)}
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm bg-white"
                >
                  <option value="">All Boroughs ({stationsData?.total ?? 0} stations)</option>
                  {stationsData?.boroughs.map((b) => (
                    <option key={b} value={b}>
                      {b}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="transit-station" className="block text-xs font-medium text-slate-600 mb-1">
                  Station Complex
                </label>
                <select
                  id="transit-station"
                  value={selectedStationId}
                  onChange={(e) => setSelectedStationId(e.target.value)}
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm bg-white"
                >
                  {filteredStations.map((s) => (
                    <option key={s.station_complex_id} value={s.station_complex_id}>
                      {s.station_complex} ({s.borough})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <span className="block text-xs font-medium text-slate-600 mb-1">Forecast Horizon</span>
                <div className="flex flex-wrap gap-1.5">
                  {HORIZONS.map((h) => (
                    <button
                      key={h}
                      type="button"
                      onClick={() => setHorizon(h)}
                      className={`px-2.5 py-2 rounded-md text-xs font-semibold border whitespace-nowrap ${
                        horizon === h
                          ? 'bg-slate-900 text-white border-slate-900'
                          : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-50'
                      }`}
                    >
                      {`${h}h`}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {selectedStationMeta && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mt-4 pt-4 border-t border-slate-100 text-xs">
                <div>
                  <span className="text-slate-500 block">Station Coverage</span>
                  <span className="font-semibold text-slate-900">
                    {selectedStationMeta.coverage_pct.toFixed(2)}% ({selectedStationMeta.observation_count.toLocaleString()} hrs)
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">Historical Mean Ridership</span>
                  <span className="font-semibold text-slate-900">
                    {selectedStationMeta.mean_ridership?.toLocaleString() ?? 'N/A'} pax/hr
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">Selected Model ({horizon}h)</span>
                  <span className="font-semibold text-slate-900">{forecast?.selected_model ?? '—'}</span>
                </div>
                <div>
                  <span className="text-slate-500 block">Origin Forecast ({horizon}h)</span>
                  <span className="font-semibold text-slate-900">
                    {loadingForecast
                      ? 'Computing...'
                      : forecast
                        ? `${forecast.predicted_ridership.toLocaleString()} pax/hr`
                        : '—'}
                  </span>
                </div>
              </div>
            )}
          </div>

          {forecast && (
            <>
              <div className="bg-white border border-slate-200 rounded-lg p-5">
                <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                  <div>
                    <h3 className="text-base font-semibold text-slate-900">
                      Historical Ridership & Multi-Horizon Forecast — {forecast.station_complex}
                    </h3>
                    <p className="text-xs text-slate-500">
                      Origin: {shortUtc(forecast.origin_timestamp_utc)} · Unit: {forecast.unit} · SHA-256:{' '}
                      {forecast.artifact_sha256.slice(0, 12)}…
                    </p>
                  </div>
                  {forecast.actual_ridership !== null && (
                    <span className="text-xs bg-slate-100 text-slate-700 px-2.5 py-1 rounded">
                      Held-out Actual ({horizon}h): {forecast.actual_ridership.toLocaleString()} pax/hr
                    </span>
                  )}
                </div>
                <div className="h-72 w-full min-w-0 overflow-hidden">
                  <ResponsiveContainer width="100%" height="100%" minWidth={0} debounce={50}>
                    <ComposedChart data={chartData} margin={{ top: 8, right: 16, left: 0, bottom: 4 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="time" tick={{ fontSize: 10 }} minTickGap={24} />
                      <YAxis tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Legend />
                      <Line
                        type="monotone"
                        dataKey="observed"
                        name="Observed Ridership"
                        stroke="#0f172a"
                        strokeWidth={2}
                        dot={false}
                        connectNulls={false}
                        isAnimationActive={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="predicted"
                        name="ML Forecast"
                        stroke="#2563eb"
                        strokeWidth={2.5}
                        dot={{ r: 4 }}
                        isAnimationActive={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="actualFuture"
                        name="Actual (Held-Out)"
                        stroke="#16a34a"
                        strokeWidth={2}
                        dot={{ r: 4 }}
                        isAnimationActive={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="seasonal168"
                        name="Seasonal Naive 168h"
                        stroke="#94a3b8"
                        strokeDasharray="4 4"
                        dot={{ r: 3 }}
                        isAnimationActive={false}
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-6">
                <div className="bg-white border border-slate-200 rounded-lg p-5 overflow-x-auto">
                  <h3 className="text-base font-semibold text-slate-900 mb-3">
                    Forecast Values & Timestamps (Origin {shortUtc(forecast.origin_timestamp_utc)})
                  </h3>
                  <table className="w-full text-xs text-left">
                    <thead className="text-slate-500 border-b border-slate-200">
                      <tr>
                        <th className="py-2 pr-3">Horizon</th>
                        <th className="py-2 pr-3">Target UTC</th>
                        <th className="py-2 pr-3">Predicted</th>
                        <th className="py-2 pr-3">Actual</th>
                        <th className="py-2 pr-3">S-Naive 168h</th>
                        <th className="py-2">Model</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {forecast.multi_horizon_forecasts.map((pt) => (
                        <tr
                          key={pt.horizon_hours}
                          className={pt.horizon_hours === horizon ? 'bg-blue-50/60 font-medium' : ''}
                        >
                          <td className="py-2 pr-3">{pt.horizon_hours}h</td>
                          <td className="py-2 pr-3">{shortUtc(pt.target_timestamp_utc)}</td>
                          <td className="py-2 pr-3">{pt.predicted_ridership.toLocaleString()}</td>
                          <td className="py-2 pr-3">
                            {pt.actual_ridership !== null ? pt.actual_ridership.toLocaleString() : 'N/A'}
                          </td>
                          <td className="py-2 pr-3">
                            {pt.seasonal_naive_168h !== null ? pt.seasonal_naive_168h.toLocaleString() : 'N/A'}
                          </td>
                          <td className="py-2">{pt.model_used}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="bg-white border border-slate-200 rounded-lg p-5 overflow-x-auto">
                  <h3 className="text-base font-semibold text-slate-900 mb-3">
                    Model Performance Summary — {horizon}h Horizon (Validation & Test)
                  </h3>
                  <table className="w-full text-xs text-left">
                    <thead className="text-slate-500 border-b border-slate-200">
                      <tr>
                        <th className="py-2 pr-3">Model</th>
                        <th className="py-2 pr-3">Val MAE</th>
                        <th className="py-2 pr-3">Val RMSE</th>
                        <th className="py-2 pr-3">Test MAE</th>
                        <th className="py-2 pr-3">Test RMSE</th>
                        <th className="py-2">Test R²</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {horizonPerfRows.map((row) => (
                        <tr
                          key={row.model}
                          className={row.selected_on_val ? 'bg-emerald-50/70 font-semibold' : ''}
                        >
                          <td className="py-2 pr-3">
                            {row.model} {row.selected_on_val ? '(Selected)' : ''}
                          </td>
                          <td className="py-2 pr-3">{row.val_mae.toFixed(2)}</td>
                          <td className="py-2 pr-3">{row.val_rmse.toFixed(2)}</td>
                          <td className="py-2 pr-3">{row.test_mae.toFixed(2)}</td>
                          <td className="py-2 pr-3">{row.test_rmse.toFixed(2)}</td>
                          <td className="py-2">{row.test_r2.toFixed(4)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Module 8.3 — Explainable AI Section (NYC Benchmark Only) */}
              <div className="bg-white border border-slate-200 rounded-lg p-5 space-y-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h3 className="text-base font-semibold text-slate-900">
                      Explainability — Local Forecast Drivers &amp; Global Importance ({horizon}h)
                    </h3>
                    <p className="text-xs text-slate-500 mt-0.5">
                      {explain
                        ? `Model: ${explain.selected_model} · Method: ${explain.method} · Baseline: ${explain.base_value.toLocaleString()} pax/hr · Forecast: ${explain.clipped_prediction.toLocaleString()} pax/hr`
                        : 'Associative decision-tree feature attributions for the active NYC MTA benchmark forecast.'}
                    </p>
                  </div>
                  {explain && (
                    <span className="text-xs bg-slate-100 text-slate-700 px-2.5 py-1 rounded">
                      Reconstruction diff: {explain.reconstruction_error.toExponential(1)}
                    </span>
                  )}
                </div>

                <div className="bg-slate-50 border border-slate-200 rounded-md px-3.5 py-2.5 text-xs text-slate-700">
                  <strong>Non-Causal Attribution Notice:</strong>{' '}
                  {explainMeta?.non_causal_disclaimer ??
                    'Feature attributions reflect associative model contributions along decision-tree splits, not causal effects of weather, time, or ridership.'}
                </div>

                {loadingExplain && (
                  <div className="h-40 rounded-md bg-slate-100 animate-pulse" aria-label="Loading explanation" />
                )}

                {explainError && (
                  <div className="bg-red-50 border border-red-200 text-red-800 rounded-md p-3 text-xs" role="alert">
                    {explainError}
                  </div>
                )}

                {!loadingExplain && !explainError && explain && (
                  <div className="space-y-5">
                    <div className="h-72 w-full min-w-0 overflow-hidden">
                      <ResponsiveContainer width="100%" height="100%" minWidth={0} debounce={50}>
                        <BarChart
                          data={explain.contributions.slice(0, 10).map((c) => ({
                            name: c.label,
                            contribution: c.contribution,
                          }))}
                          layout="vertical"
                          margin={{ top: 4, right: 24, left: 20, bottom: 4 }}
                        >
                          <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                          <XAxis type="number" tick={{ fontSize: 10 }} />
                          <YAxis type="category" dataKey="name" width={190} tick={{ fontSize: 10 }} />
                          <Tooltip />
                          <ReferenceLine x={0} stroke="#64748b" />
                          <Bar dataKey="contribution" name="Contribution (pax/hr)" isAnimationActive={false}>
                            {explain.contributions.slice(0, 10).map((entry) => (
                              <Cell
                                key={entry.feature}
                                fill={
                                  entry.direction === 'positive'
                                    ? '#2563eb'
                                    : entry.direction === 'negative'
                                      ? '#e11d48'
                                      : '#64748b'
                                }
                              />
                            ))}
                          </Bar>
                        </BarChart>
                      </ResponsiveContainer>
                    </div>

                    <div className="overflow-x-auto">
                      <table className="w-full text-xs text-left">
                        <thead className="text-slate-500 border-b border-slate-200">
                          <tr>
                            <th className="py-2 pr-3">Feature</th>
                            <th className="py-2 pr-3">Origin Value</th>
                            <th className="py-2 pr-3">Contribution</th>
                            <th className="py-2 pr-3">Share</th>
                            <th className="py-2">Interpretation</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {explain.contributions.slice(0, 10).map((item) => (
                            <tr key={item.feature}>
                              <td className="py-2 pr-3 font-medium text-slate-900">{item.label}</td>
                              <td className="py-2 pr-3">
                                {item.is_missing || item.value === null ? 'Missing (NaN)' : item.value.toLocaleString()}
                              </td>
                              <td
                                className={`py-2 pr-3 font-semibold ${
                                  item.direction === 'positive'
                                    ? 'text-blue-700'
                                    : item.direction === 'negative'
                                      ? 'text-rose-700'
                                      : 'text-slate-600'
                                }`}
                              >
                                {formatContribution(item.contribution, item.direction)}
                              </td>
                              <td className="py-2 pr-3">{(item.relative_importance * 100).toFixed(1)}%</td>
                              <td className="py-2 text-slate-600">{item.explanation}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

                {globalXai?.horizons[`${horizon}h`] ? (
                  <div className="pt-4 border-t border-slate-200 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h4 className="text-sm font-semibold text-slate-900">
                        Global Feature Importance ({horizon}h — {globalXai.horizons[`${horizon}h`].model})
                      </h4>
                      <span className="text-xs text-slate-500">
                        {globalXai.horizons[`${horizon}h`].method} · n={globalXai.horizons[`${horizon}h`].n_eval_samples.toLocaleString()} val rows
                      </span>
                    </div>
                    <div className="h-64 w-full min-w-0 overflow-hidden">
                      <ResponsiveContainer width="100%" height="100%" minWidth={0} debounce={50}>
                        <BarChart
                          data={globalXai.horizons[`${horizon}h`].features.slice(0, 10).map((f) => ({
                            name: f.label,
                            rmseDelta: f.importance_rmse_delta,
                          }))}
                          layout="vertical"
                          margin={{ top: 4, right: 24, left: 20, bottom: 4 }}
                        >
                          <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                          <XAxis type="number" tick={{ fontSize: 10 }} />
                          <YAxis type="category" dataKey="name" width={190} tick={{ fontSize: 10 }} />
                          <Tooltip />
                          <Bar
                            dataKey="rmseDelta"
                            name="RMSE Increase on Permutation"
                            fill="#0f172a"
                            isAnimationActive={false}
                          />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-slate-500">
                    Global permutation importance summary is currently unavailable for {horizon}h.
                  </p>
                )}
              </div>
            </>
          )}
        </>
      ) : (
        <div className="bg-white border border-slate-200 rounded-lg p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-base font-semibold text-slate-900">
              Kolkata Static GTFS Infrastructure (No Demand Forecasting)
            </h3>
            <StatusBadge status="UNSUPPORTED" />
          </div>
          <p className="text-sm text-slate-700">{kolkataInfra?.reason}</p>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-4 text-xs bg-slate-50 p-4 rounded-md border border-slate-200">
            <div>
              <span className="text-slate-500 block">GTFS Stops Mapped</span>
              <span className="text-base font-semibold text-slate-900">
                {kolkataInfra?.stop_count.toLocaleString() ?? 0}
              </span>
            </div>
            <div>
              <span className="text-slate-500 block">Kolkata Wards Covered</span>
              <span className="text-base font-semibold text-slate-900">{kolkataInfra?.ward_count ?? 0}</span>
            </div>
            <div>
              <span className="text-slate-500 block">Source Provenance</span>
              <span className="font-semibold text-slate-900">{kolkataInfra?.source_provenance}</span>
            </div>
          </div>
          {kolkataInfra && kolkataInfra.ward_summaries.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="py-2 pr-4">Ward</th>
                    <th className="py-2 pr-4">Static GTFS Stops</th>
                    <th className="py-2">Routes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {kolkataInfra.ward_summaries.map((w) => (
                    <tr key={w.ward_no}>
                      <td className="py-2 pr-4">
                        Ward {w.ward_no}
                        {w.ward_name ? ` — ${w.ward_name}` : ''}
                      </td>
                      <td className="py-2 pr-4">{w.stop_count}</td>
                      <td className="py-2">{w.route_count ?? 'N/A'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {limitations && (
        <div className="bg-amber-50/70 border border-amber-200 rounded-lg p-5 text-xs text-slate-700 space-y-2">
          <h3 className="text-sm font-semibold text-slate-900">Data Provenance & Documented Limitations</h3>
          <p>
            <strong>DST Handling:</strong> {limitations.dst_limitation}
          </p>
          <p>
            <strong>Kolkata Separation:</strong> {limitations.kolkata_limitation}
          </p>
          <ul className="list-disc pl-5 space-y-1">
            {limitations.statistical_limitations.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
