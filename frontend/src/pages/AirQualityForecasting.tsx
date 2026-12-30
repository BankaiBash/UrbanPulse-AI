import { useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertCircle, AlertTriangle, CheckCircle2, Info, ShieldAlert } from 'lucide-react';
import { urbanPulseApi } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type {
  AQActualVsPredictedResponse,
  AQEvaluationResponse,
  AQExplainabilityResponse,
  AQForecastResponse,
  AQGroundTruthValidationResponse,
  AQHorizonHours,
  AQMetadataResponse,
  AQModelName,
  AQObservationsResponse,
  AQOverviewResponse,
  AQPollutantId,
  AQPollutantInfo,
  AQStationInfo,
} from '../types/aqForecast';

const POLLUTANT_LABELS: Record<AQPollutantId, string> = {
  pm25: 'PM2.5 (µg/m³)',
  pm10: 'PM10 (µg/m³)',
  no2: 'NO₂ (µg/m³)',
  so2: 'SO₂ (µg/m³)',
  co: 'CO (µg/m³)',
  o3: 'O₃ (µg/m³)',
};

const MODEL_SHORT_LABELS: Record<string, string> = {
  persistence: 'Pers.',
  historical_average: 'HistAvg',
  diurnal_seasonal_naive_24h: 'Diurnal24',
  ridge: 'Ridge',
  random_forest: 'RF',
  hist_gradient_boosting: 'HistGB',
};

export function AirQualityForecasting() {
  const [pollutant, setPollutant] = useState<AQPollutantId>('pm25');
  const [horizon, setHorizon] = useState<AQHorizonHours>(1);
  const [stationId, setStationId] = useState<string>('cams_grid_kolkata');
  const [modelOverride, setModelOverride] = useState<'auto' | AQModelName>('auto');

  const [overview, setOverview] = useState<AQOverviewResponse | null>(null);
  const [pollutants, setPollutants] = useState<AQPollutantInfo[]>([]);
  const [stations, setStations] = useState<AQStationInfo[]>([]);
  const [evaluation, setEvaluation] = useState<AQEvaluationResponse | null>(null);
  const [metadata, setMetadata] = useState<AQMetadataResponse | null>(null);

  const [observations, setObservations] = useState<AQObservationsResponse | null>(null);
  const [avpResp, setAvpResp] = useState<AQActualVsPredictedResponse | null>(null);
  const [explainability, setExplainability] = useState<AQExplainabilityResponse | null>(null);
  const [forecast, setForecast] = useState<AQForecastResponse | null>(null);
  const [gtStationId, setGtStationId] = useState<string>('10633');
  const [groundTruth, setGroundTruth] = useState<AQGroundTruthValidationResponse | null>(null);

  const [loadingMain, setLoadingMain] = useState(true);
  const [loadingForecast, setLoadingForecast] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [forecastError, setForecastError] = useState<string | null>(null);

  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapInstanceRef = useRef<L.Map | null>(null);
  const markersLayerRef = useRef<L.LayerGroup | null>(null);
  const [mapEpoch, setMapEpoch] = useState(0);

  // Load static overview, pollutants, stations, evaluation, and metadata
  useEffect(() => {
    const controller = new AbortController();
    setLoadingMain(true);
    setErrorMsg(null);

    Promise.all([
      urbanPulseApi.getAqForecastOverview(controller.signal),
      urbanPulseApi.getAqForecastPollutants(controller.signal),
      urbanPulseApi.getAqForecastStations(controller.signal),
      urbanPulseApi.getAqForecastEvaluation(controller.signal),
      urbanPulseApi.getAqForecastMetadata(controller.signal),
    ])
      .then(([ov, pol, stn, ev, meta]) => {
        setOverview(ov);
        setPollutants(pol.pollutants);
        setStations(stn.stations);
        setEvaluation(ev);
        setMetadata(meta);
        if (stn.stations.length > 0 && !stn.stations.some((s) => s.station_id === stationId)) {
          setStationId(stn.stations[0].station_id);
        }
      })
      .catch((err: unknown) => {
        if ((err as Error)?.name !== 'AbortError') {
          setErrorMsg((err as Error).message || 'Failed to load Kolkata AQ forecasting resources.');
        }
      })
      .finally(() => setLoadingMain(false));

    return () => controller.abort();
  }, []);

  // Load observations, actual-vs-predicted, and explainability when pollutant/horizon/station changes
  useEffect(() => {
    if (!overview || overview.availability_status !== 'AVAILABLE' || !stationId) return;
    const controller = new AbortController();

    urbanPulseApi
      .getAqForecastObservations(pollutant, stationId, { limit: 144, signal: controller.signal })
      .then(setObservations)
      .catch(() => setObservations(null));

    urbanPulseApi
      .getAqForecastActualVsPredicted(pollutant, horizon, { limit: 112, signal: controller.signal })
      .then(setAvpResp)
      .catch(() => setAvpResp(null));

    urbanPulseApi
      .getAqForecastExplainability(pollutant, horizon, controller.signal)
      .then(setExplainability)
      .catch(() => setExplainability(null));

    return () => controller.abort();
  }, [overview, pollutant, horizon, stationId]);

  // Load M4.9 multi-station ground-truth validation (OpenAQ vs. CAMS)
  useEffect(() => {
    if (!overview || overview.availability_status !== 'AVAILABLE') return;
    const controller = new AbortController();
    urbanPulseApi
      .getAqGroundTruth({ stationId: gtStationId, pollutant, limit: 168, signal: controller.signal })
      .then(setGroundTruth)
      .catch(() => setGroundTruth(null));
    return () => controller.abort();
  }, [overview, gtStationId, pollutant]);

  // Run persisted-model backtest forecast
  useEffect(() => {
    if (!overview || overview.availability_status !== 'AVAILABLE' || !stationId) return;
    const controller = new AbortController();
    setLoadingForecast(true);
    setForecastError(null);

    urbanPulseApi
      .postAqForecast(
        {
          pollutant,
          horizon_hours: horizon,
          station_id: stationId,
          model_name: modelOverride === 'auto' ? undefined : modelOverride,
        },
        controller.signal,
      )
      .then(setForecast)
      .catch((err: unknown) => {
        if ((err as Error)?.name !== 'AbortError') {
          setForecastError((err as Error).message || 'Forecast request failed.');
          setForecast(null);
        }
      })
      .finally(() => setLoadingForecast(false));

    return () => controller.abort();
  }, [overview, pollutant, horizon, stationId, modelOverride]);

  // Leaflet spatial map lifecycle
  useEffect(() => {
    if (loadingMain || overview?.availability_status !== 'AVAILABLE' || !mapContainerRef.current) {
      return;
    }

    const map = L.map(mapContainerRef.current, { zoomControl: true }).setView([22.5726, 88.3639], 11);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 18,
    }).addTo(map);
    const layer = L.layerGroup().addTo(map);
    mapInstanceRef.current = map;
    markersLayerRef.current = layer;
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
        markersLayerRef.current = null;
      }
    };
  }, [loadingMain, overview?.availability_status]);

  useEffect(() => {
    const layer = markersLayerRef.current;
    const map = mapInstanceRef.current;
    if (!layer || !map || stations.length === 0) return;

    layer.clearLayers();
    for (const s of stations) {
      const isSelected = s.station_id === stationId;
      const marker = L.circleMarker([s.latitude, s.longitude], {
        radius: isSelected ? 9 : 6,
        color: isSelected ? '#D97706' : '#0F172A',
        weight: 2,
        fillColor: isSelected ? '#F59E0B' : '#0284C7',
        fillOpacity: 0.85,
      });
      marker.bindTooltip(`${s.station_name} (${s.spatial_scale})`);
      marker.on('click', () => setStationId(s.station_id));
      marker.addTo(layer);
    }
  }, [stations, stationId, mapEpoch]);

  const activeSelection = useMemo(
    () =>
      evaluation?.selections.find(
        (s) => s.pollutant === pollutant && s.horizon_hours === horizon,
      ) ?? null,
    [evaluation, pollutant, horizon],
  );

  const comparisonRows = useMemo(
    () =>
      evaluation?.test_results.filter(
        (r) => r.pollutant === pollutant && r.horizon_hours === horizon,
      ) ?? [],
    [evaluation, pollutant, horizon],
  );

  const pollutantFindings = useMemo(
    () =>
      evaluation?.underperformance_findings.filter((msg) =>
        msg.toLowerCase().startsWith(`${pollutant} `),
      ) ?? [],
    [evaluation, pollutant],
  );

  const avpChartData = useMemo(() => {
    if (!avpResp) return [];
    return avpResp.points.map((pt) => {
      const hasBand = pt.interval_80_lower !== null && pt.interval_80_upper !== null;
      return {
        time: pt.timestamp_local.slice(5, 16).replace('T', ' '),
        actual: pt.actual_value,
        predicted: pt.predicted_value,
        bandBase: hasBand ? pt.interval_80_lower : null,
        bandSpan:
          hasBand && pt.interval_80_upper !== null && pt.interval_80_lower !== null
            ? Math.max(0, Number((pt.interval_80_upper - pt.interval_80_lower).toFixed(4)))
            : null,
      };
    });
  }, [avpResp]);

  const obsChartData = useMemo(() => {
    if (!observations) return [];
    return observations.observations.map((o) => ({
      time: o.timestamp_local.slice(5, 16).replace('T', ' '),
      value: o.value,
      quality: o.quality_flag,
    }));
  }, [observations]);

  const comparisonChartData = useMemo(
    () =>
      comparisonRows.map((r) => ({
        model: MODEL_SHORT_LABELS[r.model] ?? r.model,
        fullName: r.model,
        rmse: r.rmse,
        mae: r.mae,
      })),
    [comparisonRows],
  );

  const activePollutantInfo = pollutants.find((p) => p.parameter === pollutant) ?? null;

  return (
    <div className="space-y-5">
      {/* Epistemic & Spatial Scope Banner */}
      <div className="bg-amber-50 border border-amber-200 rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-start gap-2.5 min-w-0">
          <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
          <div className="text-xs text-amber-950 space-y-0.5">
            <div className="font-semibold">
              Kolkata Air Quality Forecasting · {overview?.source_name ?? 'Copernicus CAMS'}
            </div>
            <div className="text-amber-900">
              Current forecasts use <span className="font-mono">MODEL_PREDICTED</span> Copernicus CAMS (~45 km grid) over
              31 winter days (Jan 2025), aligned with 720h ERA5 weather. OpenAQ v3 ground stations are{' '}
              <span className="font-mono">{overview?.openaq_status ?? 'PENDING_CREDENTIALS'}</span> — a single ~45 km
              grid point does not represent ward-level street variation across all 141 KMC wards.
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge status={overview?.data_type ?? 'MODEL_PREDICTED'} />
          <StatusBadge status={overview?.openaq_status ?? 'PENDING_CREDENTIALS'} />
        </div>
      </div>

      {/* Controls Strip */}
      <div className="bg-white border border-slate-200 rounded-lg p-4 flex flex-wrap items-end gap-4">
        <div>
          <label htmlFor="aq-pollutant-select" className="block text-[11px] font-medium text-slate-600 mb-1">
            Pollutant (µg/m³)
          </label>
          <select
            id="aq-pollutant-select"
            value={pollutant}
            onChange={(e) => setPollutant(e.target.value as AQPollutantId)}
            className="px-3 py-1.5 text-xs bg-white border border-slate-300 rounded font-mono"
          >
            {(Object.keys(POLLUTANT_LABELS) as AQPollutantId[]).map((pid) => (
              <option key={pid} value={pid}>
                {POLLUTANT_LABELS[pid]}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="aq-horizon-select" className="block text-[11px] font-medium text-slate-600 mb-1">
            Forecast Horizon
          </label>
          <select
            id="aq-horizon-select"
            value={horizon}
            onChange={(e) => setHorizon(Number(e.target.value) as AQHorizonHours)}
            className="px-3 py-1.5 text-xs bg-white border border-slate-300 rounded font-mono"
          >
            <option value={1}>1 hour (+1h)</option>
            <option value={3}>3 hours (+3h)</option>
            <option value={6}>6 hours (+6h)</option>
            <option value={12}>12 hours (+12h)</option>
            <option value={24} disabled>
              24 hours (Unsupported &lt;60d)
            </option>
          </select>
        </div>

        <div>
          <label htmlFor="aq-station-select" className="block text-[11px] font-medium text-slate-600 mb-1">
            Station / Grid Point
          </label>
          <select
            id="aq-station-select"
            value={stationId}
            onChange={(e) => setStationId(e.target.value)}
            className="px-3 py-1.5 text-xs bg-white border border-slate-300 rounded font-mono"
          >
            {stations.length === 0 ? (
              <option value="cams_grid_kolkata">cams_grid_kolkata (45km Grid)</option>
            ) : (
              stations.map((s) => (
                <option key={s.station_id} value={s.station_id}>
                  {s.station_id} ({s.spatial_scale})
                </option>
              ))
            )}
          </select>
        </div>

        <div>
          <label htmlFor="aq-model-select" className="block text-[11px] font-medium text-slate-600 mb-1">
            Model Override
          </label>
          <select
            id="aq-model-select"
            value={modelOverride}
            onChange={(e) => setModelOverride(e.target.value as 'auto' | AQModelName)}
            className="px-3 py-1.5 text-xs bg-white border border-slate-300 rounded"
          >
            <option value="auto">Val-Selected ({activeSelection?.selected_model ?? 'auto'})</option>
            <option value="ridge">Ridge Regression</option>
            <option value="random_forest">Random Forest</option>
            <option value="hist_gradient_boosting">HistGradientBoosting</option>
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
          {/* KPI Summary Strip */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="text-[11px] text-slate-500 uppercase tracking-wide">Aligned Hours</div>
              <div className="text-xl font-semibold font-mono text-slate-900 mt-1">
                {overview.total_aligned_rows.toLocaleString()} h
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">
                {overview.matched_weather_rows}h ERA5 weather overlap
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="text-[11px] text-slate-500 uppercase tracking-wide">
                {pollutant.toUpperCase()} Median / Max
              </div>
              <div className="text-xl font-semibold font-mono text-slate-900 mt-1">
                {activePollutantInfo?.median_value?.toFixed(1) ?? '—'} /{' '}
                {activePollutantInfo?.max_value?.toFixed(1) ?? '—'}
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">
                µg/m³ · {activePollutantInfo?.missing_pct ?? 0}% missing
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="text-[11px] text-slate-500 uppercase tracking-wide">
                Test RMSE ({horizon}h)
              </div>
              <div className="text-lg sm:text-xl font-semibold font-mono text-slate-900 mt-1 leading-tight break-words">
                {activeSelection?.test_metrics.rmse?.toFixed(2) ?? '—'} µg/m³
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5 break-words">
                {activeSelection?.selected_model ?? '—'} vs {activeSelection?.best_baseline_name ?? '—'}{' '}
                ({activeSelection?.best_baseline_test_rmse.toFixed(2) ?? '—'})
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="text-[11px] text-slate-500 uppercase tracking-wide">
                80% Conformal Band
              </div>
              <div className="text-xl font-semibold font-mono text-slate-900 mt-1">
                ±{activeSelection?.conformal_80_half_width?.toFixed(1) ?? '—'} µg/m³
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">
                Test coverage: {activeSelection?.test_conformal_80_coverage_pct?.toFixed(1) ?? '—'}%
              </div>
            </div>
          </div>

          {/* Spatial Grid Map + Persisted Backtest Forecast Card */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-slate-900">
                  Kolkata Spatial Coverage ({stations.length} Active Point)
                </h2>
                <StatusBadge status="MODEL_PREDICTED" />
              </div>
              <div ref={mapContainerRef} className="h-[260px] w-full rounded border border-slate-200" />
              <div className="text-[11px] text-slate-500">
                Point: <span className="font-mono">{stationId}</span> · Note: Represents a ~45 km CAMS model cell, not
                individual KMC wards.
              </div>
            </section>

            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-slate-900">
                  {pollutant.toUpperCase()} Forecast (+{horizon}h · {stationId})
                </h2>
                <StatusBadge status={forecast?.forecast_mode ?? 'HISTORICAL_BACKTEST'} />
              </div>

              {loadingForecast && (
                <div className="text-xs text-slate-500 py-8 text-center">Loading persisted model forecast…</div>
              )}
              {forecastError && (
                <div className="text-xs text-red-700 bg-red-50 border border-red-200 rounded p-3">
                  {forecastError}
                </div>
              )}
              {forecast && !loadingForecast && (
                <>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                    <div className="bg-slate-50 border border-slate-200 rounded p-2.5">
                      <div className="text-[10px] text-slate-500">At Origin (t)</div>
                      <div className="font-mono font-semibold text-slate-900 mt-0.5">
                        {forecast.current_value.toFixed(2)} {forecast.unit}
                      </div>
                    </div>
                    <div className="bg-sky-50 border border-sky-200 rounded p-2.5">
                      <div className="text-[10px] text-sky-700">Predicted (t+{horizon}h)</div>
                      <div className="font-mono font-semibold text-sky-900 mt-0.5">
                        {forecast.predicted_value.toFixed(2)} {forecast.unit}
                      </div>
                    </div>
                    <div className="bg-slate-50 border border-slate-200 rounded p-2.5">
                      <div className="text-[10px] text-slate-500">Reference (t+{horizon}h)</div>
                      <div className="font-mono font-semibold text-slate-900 mt-0.5">
                        {forecast.actual_value !== null
                          ? `${forecast.actual_value.toFixed(2)} ${forecast.unit}`
                          : 'N/A'}
                      </div>
                    </div>
                    <div className="bg-slate-50 border border-slate-200 rounded p-2.5">
                      <div className="text-[10px] text-slate-500">80% Conformal Band</div>
                      <div className="font-mono font-semibold text-slate-900 mt-0.5">
                        {forecast.conformal_80_lower !== null && forecast.conformal_80_upper !== null
                          ? `[${forecast.conformal_80_lower.toFixed(1)}, ${forecast.conformal_80_upper.toFixed(1)}]`
                          : 'Val-Selected Only'}
                      </div>
                    </div>
                  </div>
                  <div className="text-[11px] text-slate-500 space-y-1 pt-1">
                    <div>
                      Model: <span className="font-mono text-slate-700">{forecast.model_name}</span> · Version:{' '}
                      <span className="font-mono text-slate-700">{forecast.model_version}</span> · SHA-256:{' '}
                      <span className="font-mono">{forecast.artifact_sha256.slice(0, 12)}…</span>
                    </div>
                    <div>
                      Origin: <span className="font-mono">{forecast.origin_timestamp_utc}</span> → Target:{' '}
                      <span className="font-mono">{forecast.target_timestamp_utc}</span>
                    </div>
                  </div>
                </>
              )}
            </section>
          </div>

          {/* Held-Out Test Actual vs Predicted + Uncertainty Band */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-slate-900">
                  Held-Out Test: Reference vs Model Predicted ({pollutant.toUpperCase()} · +{horizon}h)
                </h2>
                <span className="text-[11px] font-mono text-slate-500">
                  {avpResp?.points[0]?.selected_model ?? 'model'} + 80% band
                </span>
              </div>
              <div className="h-[250px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={avpChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="time" tick={{ fontSize: 10 }} minTickGap={24} />
                    <YAxis
                      tick={{ fontSize: 10 }}
                      label={{ value: 'µg/m³', angle: -90, position: 'insideLeft', fontSize: 10 }}
                    />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: '11px' }} />
                    <Area
                      type="monotone"
                      dataKey="bandBase"
                      stackId="ci"
                      stroke="none"
                      fill="transparent"
                      legendType="none"
                      name="Lower 80%"
                    />
                    <Area
                      type="monotone"
                      dataKey="bandSpan"
                      stackId="ci"
                      stroke="none"
                      fill="#BAE6FD"
                      fillOpacity={0.45}
                      name="80% Conformal Interval"
                    />
                    <Line
                      type="monotone"
                      dataKey="actual"
                      stroke="#0F172A"
                      strokeWidth={2}
                      dot={false}
                      name="Reference (CAMS)"
                    />
                    <Line
                      type="monotone"
                      dataKey="predicted"
                      stroke="#0284C7"
                      strokeWidth={2}
                      strokeDasharray="4 2"
                      dot={false}
                      name="Model Predicted"
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-slate-900">
                  Recent Historical {pollutant.toUpperCase()} Series (Jan 2025)
                </h2>
                <StatusBadge status={observations?.data_type ?? 'MODEL_PREDICTED'} />
              </div>
              <div className="h-[250px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={obsChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="time" tick={{ fontSize: 10 }} minTickGap={24} />
                    <YAxis
                      tick={{ fontSize: 10 }}
                      label={{ value: 'µg/m³', angle: -90, position: 'insideLeft', fontSize: 10 }}
                    />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: '11px' }} />
                    <Line
                      type="monotone"
                      dataKey="value"
                      stroke="#0F766E"
                      strokeWidth={1.75}
                      dot={false}
                      name={`${pollutant.toUpperCase()} (µg/m³)`}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </section>
          </div>

          {/* Model Comparison & Explainability */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-2">
              <h2 className="text-sm font-semibold text-slate-900">
                Held-Out Test RMSE Comparison ({pollutant.toUpperCase()} · +{horizon}h)
              </h2>
              <div className="h-[230px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={comparisonChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="model" tick={{ fontSize: 10 }} interval={0} />
                    <YAxis tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: '11px' }} />
                    <Bar dataKey="rmse" name="Test RMSE (µg/m³)" fill="#0284C7" radius={[3, 3, 0, 0]} />
                    <Bar dataKey="mae" name="Test MAE (µg/m³)" fill="#64748B" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-slate-900">
                  Top Feature Importances ({explainability?.selected_model ?? 'model'})
                </h2>
                <span className="text-[11px] font-mono text-slate-500">
                  {explainability?.top_features[0]?.method ?? ''}
                </span>
              </div>
              <div className="h-[230px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={explainability?.top_features ?? []}
                    layout="vertical"
                    margin={{ left: 30 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis type="number" tick={{ fontSize: 10 }} />
                    <YAxis dataKey="feature" type="category" tick={{ fontSize: 10 }} width={120} />
                    <Tooltip />
                    <Bar dataKey="importance" name="Normalized Importance" fill="#0F766E" radius={[0, 3, 3, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>
          </div>

          {/* Honest Baseline Comparison & Underperformance Notes */}
          <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
            <div className="flex items-center gap-2">
              {activeSelection?.beats_best_baseline ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
              ) : (
                <ShieldAlert className="w-4 h-4 text-amber-600" />
              )}
              <h2 className="text-sm font-semibold text-slate-900">
                Held-Out Test Evaluation & Baseline Audit ({pollutant.toUpperCase()} · +{horizon}h)
              </h2>
            </div>

            {pollutantFindings.length > 0 && (
              <div className="bg-amber-50 border border-amber-200 rounded p-3 text-xs text-amber-950 space-y-1">
                <div className="font-semibold">Honest Underperformance Findings ({pollutant.toUpperCase()}):</div>
                <ul className="list-disc pl-4 space-y-0.5">
                  {pollutantFindings.map((f) => (
                    <li key={f}>{f}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="py-2 pr-3 font-medium">Model</th>
                    <th className="py-2 px-3 font-medium">Samples</th>
                    <th className="py-2 px-3 font-medium">MAE (µg/m³)</th>
                    <th className="py-2 px-3 font-medium">RMSE (µg/m³)</th>
                    <th className="py-2 px-3 font-medium">R²</th>
                    <th className="py-2 pl-3 font-medium">sMAPE (%)</th>
                  </tr>
                </thead>
                <tbody>
                  {comparisonRows.map((row) => {
                    const isSel = row.model === activeSelection?.selected_model;
                    return (
                      <tr key={row.model} className="border-b border-slate-100">
                        <td className="py-2 pr-3 font-mono text-slate-900">
                          {row.model} {isSel && <span className="text-sky-700 font-semibold">(Selected)</span>}
                        </td>
                        <td className="py-2 px-3 font-mono">{row.n_samples}</td>
                        <td className="py-2 px-3 font-mono">{row.mae?.toFixed(4) ?? '—'}</td>
                        <td className="py-2 px-3 font-mono">{row.rmse?.toFixed(4) ?? '—'}</td>
                        <td className="py-2 px-3 font-mono">{row.r2?.toFixed(4) ?? '—'}</td>
                        <td className="py-2 pl-3 font-mono">{row.smape_pct?.toFixed(2) ?? '—'}%</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          {/* M4.9 Multi-Station Ground-Truth Validation (OpenAQ v3 vs. CAMS) */}
          {groundTruth && (
            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="text-sm font-semibold text-slate-900">
                      M4.9 Ground-Truth Validation: OpenAQ Stations vs. CAMS Grid
                    </h3>
                    <StatusBadge status={groundTruth.classification} />
                  </div>
                  <p className="text-xs text-slate-500 mt-0.5">
                    {groundTruth.station_count} stations · {groundTruth.evaluated_pairs} evaluated pairs ·{' '}
                    {groundTruth.matched_timeseries_rows.toLocaleString()} matched hours · Pollutants:{' '}
                    {groundTruth.evaluated_pollutants.join(', ').toUpperCase()}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <label htmlFor="gt-station-select" className="text-[11px] font-medium text-slate-600">
                    Validation Station
                  </label>
                  <select
                    id="gt-station-select"
                    value={gtStationId}
                    onChange={(e) => setGtStationId(e.target.value)}
                    className="px-2.5 py-1 text-xs bg-white border border-slate-300 rounded font-mono"
                  >
                    {Array.from(
                      new Map(
                        groundTruth.comparisons
                          .filter((c) => c.status === 'EVALUATED')
                          .map((c) => [c.station_id, c.station_name]),
                      ).entries(),
                    ).map(([sid, sname]) => (
                      <option key={sid} value={sid}>
                        {sid} — {sname}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Matched OpenAQ vs CAMS Hourly Series */}
              {groundTruth.timeseries.length > 0 && (
                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={groundTruth.timeseries}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                      <XAxis dataKey="timestamp_local" tick={{ fontSize: 10 }} tickFormatter={(v: string) => v.slice(5, 13)} />
                      <YAxis tick={{ fontSize: 10 }} />
                      <Tooltip />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Line type="monotone" dataKey="openaq_value" name="OpenAQ Station (REAL_OBSERVED)" stroke="#0F766E" dot={false} strokeWidth={1.8} />
                      <Line type="monotone" dataKey="cams_value" name="CAMS ~45km Grid (MODEL_PREDICTED)" stroke="#2563EB" dot={false} strokeWidth={1.5} strokeDasharray="4 2" />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}

              {/* Station-Pollutant Comparison Table for Selected Pollutant */}
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left border-collapse">
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500">
                      <th className="py-1.5 pr-3 font-medium">Station</th>
                      <th className="py-1.5 px-2 font-medium">Dist (km)</th>
                      <th className="py-1.5 px-2 font-medium">Matched h</th>
                      <th className="py-1.5 px-2 font-medium">Cov %</th>
                      <th className="py-1.5 px-2 font-medium">MAE</th>
                      <th className="py-1.5 px-2 font-medium">RMSE</th>
                      <th className="py-1.5 px-2 font-medium">Bias</th>
                      <th className="py-1.5 px-2 font-medium">Pearson r</th>
                      <th className="py-1.5 pl-2 font-medium">Spearman ρ</th>
                    </tr>
                  </thead>
                  <tbody>
                    {groundTruth.comparisons
                      .filter((c) => c.parameter === pollutant)
                      .map((c) => (
                        <tr key={`${c.station_id}-${c.parameter}`} className="border-b border-slate-100">
                          <td className="py-1.5 pr-3 font-mono text-slate-900">
                            {c.station_id} · {c.station_name}
                          </td>
                          <td className="py-1.5 px-2 font-mono">{c.distance_to_cams_km.toFixed(2)}</td>
                          <td className="py-1.5 px-2 font-mono">{c.n_matched_hours}</td>
                          <td className="py-1.5 px-2 font-mono">{c.temporal_coverage_pct?.toFixed(1) ?? '—'}%</td>
                          <td className="py-1.5 px-2 font-mono">{c.mae?.toFixed(2) ?? '—'}</td>
                          <td className="py-1.5 px-2 font-mono">{c.rmse?.toFixed(2) ?? '—'}</td>
                          <td className="py-1.5 px-2 font-mono">{c.bias_cams_minus_station?.toFixed(2) ?? '—'}</td>
                          <td className="py-1.5 px-2 font-mono">{c.pearson_r?.toFixed(3) ?? '—'}</td>
                          <td className="py-1.5 pl-2 font-mono">{c.spearman_rho?.toFixed(3) ?? '—'}</td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
              <p className="text-[11px] text-slate-500">
                {groundTruth.provenance_note} Retired 2016–2022 stations without 2025 records:{' '}
                {groundTruth.retired_stations_without_2025_data.length}.
              </p>
            </section>
          )}

          {/* Provenance & Reproducibility Footer */}
          <section className="bg-slate-50 border border-slate-200 rounded-lg p-4 text-[11px] text-slate-600 flex items-start gap-2.5">
            <Info className="w-4 h-4 text-slate-500 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <div>
                <strong>Provenance:</strong> {overview.source_name} ({overview.data_type}) ·{' '}
                {overview.temporal_start_utc?.slice(0, 10)} → {overview.temporal_end_utc?.slice(0, 10)} ·{' '}
                {overview.models_available_count} persisted models ({overview.model_version})
              </div>
              <div className="font-mono break-all">
                Dataset SHA-256: {overview.dataset_sha256 ?? '—'} · Bundle SHA-256:{' '}
                {String(metadata?.model_registry?.bundle_sha256 ?? '—')}
              </div>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
