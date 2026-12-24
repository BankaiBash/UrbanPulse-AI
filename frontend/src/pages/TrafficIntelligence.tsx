import { useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertTriangle, RefreshCw } from 'lucide-react';
import { urbanPulseApi } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type {
  TrafficActualVsPredictedResponse,
  TrafficComparisonResponse,
  TrafficEvaluationResponse,
  TrafficForecastResponse,
  TrafficHorizon,
  TrafficModelName,
  TrafficModelsResponse,
  TrafficObservationsResponse,
  TrafficOverviewResponse,
  TrafficSensorRecord,
} from '../types/traffic';

const MODEL_SHORT_LABELS: Record<string, string> = {
  persistence: 'Pers.',
  historical_average: 'HistAvg',
  linear_regression: 'LinReg',
  hist_gradient_boosting: 'HistGB',
  random_forest: 'RF',
};

const MODEL_OPTIONS: Array<{ value: TrafficModelName; label: string }> = [
  { value: 'random_forest', label: 'Random Forest (Val-Selected)' },
  { value: 'hist_gradient_boosting', label: 'HistGradientBoosting' },
  { value: 'linear_regression', label: 'Linear Regression' },
  { value: 'persistence', label: 'Persistence Baseline' },
  { value: 'historical_average', label: 'Historical Average' },
];

export function TrafficIntelligence() {
  const [datasetId, setDatasetId] = useState<'metr_la' | 'pems_bay'>('metr_la');
  const [horizon, setHorizon] = useState<TrafficHorizon>(15);
  const [modelName, setModelName] = useState<TrafficModelName>('random_forest');

  const [overview, setOverview] = useState<TrafficOverviewResponse | null>(null);
  const [sensors, setSensors] = useState<TrafficSensorRecord[]>([]);
  const [selectedSensorId, setSelectedSensorId] = useState<string>('');
  const [modelsResp, setModelsResp] = useState<TrafficModelsResponse | null>(null);
  const [comparison, setComparison] = useState<TrafficComparisonResponse | null>(null);
  const [evaluation, setEvaluation] = useState<TrafficEvaluationResponse | null>(null);

  const [observations, setObservations] = useState<TrafficObservationsResponse | null>(null);
  const [avpResp, setAvpResp] = useState<TrafficActualVsPredictedResponse | null>(null);
  const [forecast, setForecast] = useState<TrafficForecastResponse | null>(null);

  const [loadingMain, setLoadingMain] = useState(true);
  const [loadingForecast, setLoadingForecast] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [forecastError, setForecastError] = useState<string | null>(null);

  const mapContainerRef = useRef<HTMLDivElement | null>(null);
  const mapInstanceRef = useRef<L.Map | null>(null);
  const markersLayerRef = useRef<L.LayerGroup | null>(null);
  const lastFittedKeyRef = useRef<string>('');
  const [mapEpoch, setMapEpoch] = useState(0);

  // Load dataset overview, sensors, models, comparison, and evaluation
  useEffect(() => {
    const controller = new AbortController();
    setLoadingMain(true);
    setErrorMsg(null);
    setForecast(null);
    setObservations(null);
    setAvpResp(null);

    Promise.all([
      urbanPulseApi.getTrafficOverview(datasetId, controller.signal),
      urbanPulseApi.getTrafficSensors(datasetId, { limit: 250, signal: controller.signal }),
      urbanPulseApi.getTrafficModels(datasetId, controller.signal),
      urbanPulseApi.getTrafficComparison(datasetId, horizon, controller.signal),
      urbanPulseApi.getTrafficEvaluation(datasetId, controller.signal),
    ])
      .then(([ov, sen, mods, cmp, ev]) => {
        setOverview(ov);
        setSensors(sen.sensors);
        setModelsResp(mods);
        setComparison(cmp);
        setEvaluation(ev);
        if (sen.sensors.length > 0) {
          setSelectedSensorId((prev) =>
            sen.sensors.some((s) => s.sensor_id === prev) ? prev : sen.sensors[0].sensor_id,
          );
        } else {
          setSelectedSensorId('');
        }
      })
      .catch((err) => {
        if ((err as Error)?.name !== 'AbortError') {
          setErrorMsg((err as Error).message || 'Failed to load traffic forecasting resources.');
        }
      })
      .finally(() => setLoadingMain(false));

    return () => controller.abort();
  }, [datasetId, horizon]);

  // Load observations and actual-vs-predicted when sensor or horizon changes
  useEffect(() => {
    if (
      !selectedSensorId ||
      overview?.dataset_id !== datasetId ||
      overview?.availability_status !== 'AVAILABLE'
    ) {
      return;
    }
    const controller = new AbortController();

    urbanPulseApi
      .getTrafficObservations(datasetId, selectedSensorId, { limit: 144, signal: controller.signal })
      .then(setObservations)
      .catch(() => {
        // handled cleanly via empty state
      });

    urbanPulseApi
      .getTrafficActualVsPredicted(datasetId, {
        horizonMinutes: horizon,
        limit: 96,
        signal: controller.signal,
      })
      .then(setAvpResp)
      .catch(() => {
        setAvpResp(null);
      });

    return () => controller.abort();
  }, [datasetId, selectedSensorId, horizon, overview?.dataset_id, overview?.availability_status]);

  // Run backtest forecast whenever sensor, horizon, or model changes
  useEffect(() => {
    if (
      !selectedSensorId ||
      overview?.dataset_id !== datasetId ||
      overview?.availability_status !== 'AVAILABLE'
    ) {
      return;
    }
    const controller = new AbortController();
    setLoadingForecast(true);
    setForecastError(null);

    urbanPulseApi
      .postTrafficForecast(
        {
          dataset_id: datasetId,
          sensor_id: selectedSensorId,
          horizon_minutes: horizon,
          model_name: modelName,
        },
        controller.signal,
      )
      .then(setForecast)
      .catch((err) => {
        if ((err as Error)?.name !== 'AbortError') {
          setForecastError((err as Error).message || 'Forecast request failed.');
          setForecast(null);
        }
      })
      .finally(() => setLoadingForecast(false));

    return () => controller.abort();
  }, [
    datasetId,
    selectedSensorId,
    horizon,
    modelName,
    overview?.dataset_id,
    overview?.availability_status,
  ]);

  // Initialize and tear down Leaflet map cleanly across loading states, StrictMode, and dataset switches
  useEffect(() => {
    if (loadingMain || overview?.availability_status !== 'AVAILABLE' || !mapContainerRef.current) {
      return;
    }

    const map = L.map(mapContainerRef.current, { zoomControl: true }).setView([34.05, -118.24], 10);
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
  }, [loadingMain, overview?.availability_status, overview?.dataset_id]);

  // Populate genuine sensor markers & highlight selected sensor whenever sensors, selection, or mapEpoch updates
  useEffect(() => {
    const layer = markersLayerRef.current;
    const map = mapInstanceRef.current;
    if (!layer || !map || sensors.length === 0) return;

    layer.clearLayers();
    const bounds: L.LatLngExpression[] = [];
    for (const s of sensors) {
      const isSelected = s.sensor_id === selectedSensorId;
      bounds.push([s.latitude, s.longitude]);
      const marker = L.circleMarker([s.latitude, s.longitude], {
        radius: isSelected ? 8 : 4.5,
        color: isSelected ? '#0284C7' : '#0F172A',
        weight: isSelected ? 2.5 : 1,
        fillColor: isSelected ? '#38BDF8' : '#0EA5E9',
        fillOpacity: isSelected ? 0.95 : 0.65,
      });
      marker.bindTooltip(`Sensor ${s.sensor_id} (#${s.sensor_index})`);
      marker.on('click', () => setSelectedSensorId(s.sensor_id));
      marker.addTo(layer);
    }

    const fitKey = `${datasetId}:${mapEpoch}:${sensors.length}`;
    if (bounds.length > 0 && lastFittedKeyRef.current !== fitKey) {
      lastFittedKeyRef.current = fitKey;
      map.fitBounds(L.latLngBounds(bounds), { padding: [20, 20], maxZoom: 12 });
    }
  }, [sensors, selectedSensorId, mapEpoch, datasetId]);

  const obsChartData = useMemo(() => {
    if (!observations) return [];
    return observations.observations.map((o) => ({
      time: o.timestamp_local.slice(5, 16).replace('T', ' '),
      speed_mph: o.speed_mph,
      is_zero: o.is_zero_speed,
    }));
  }, [observations]);

  const avpChartData = useMemo(() => {
    if (!avpResp) return [];
    return avpResp.points.map((pt) => ({
      time: pt.timestamp_local.slice(5, 16).replace('T', ' '),
      actual: pt.actual_speed_mph,
      random_forest: pt.predictions_mph.random_forest ?? null,
      hist_gradient_boosting: pt.predictions_mph.hist_gradient_boosting ?? null,
      persistence: pt.predictions_mph.persistence ?? null,
    }));
  }, [avpResp]);

  const comparisonBarData = useMemo(() => {
    if (!comparison) return [];
    return comparison.comparisons.map((c) => ({
      model: MODEL_SHORT_LABELS[c.model_name] ?? c.model_name.replace(/_/g, ' '),
      mae: c.mae,
      rmse: c.rmse,
    }));
  }, [comparison]);

  const horizonUnderperformanceFindings = useMemo(() => {
    if (!comparison) return [];
    const prefix = `Horizon ${horizon}m`;
    return comparison.underperformance_findings.filter((note) => note.startsWith(prefix));
  }, [comparison, horizon]);

  const selectedRegimes = useMemo(() => {
    if (!evaluation?.summary) return [];
    const found = evaluation.summary.evaluations.find(
      (e) => e.model_name === modelName && e.horizon_minutes === horizon,
    );
    return found?.regime_metrics ?? [];
  }, [evaluation, modelName, horizon]);

  const forecastSeriesData = useMemo(() => {
    if (!forecast || obsChartData.length === 0) return [];
    const tail = obsChartData.slice(-12).map((d) => ({
      time: d.time,
      observed_mph: d.speed_mph,
      forecast_mph: null as number | null,
    }));
    const lastObs = tail[tail.length - 1];
    if (lastObs) {
      lastObs.forecast_mph = forecast.current_speed_mph;
    }
    tail.push({
      time: `+${forecast.horizon_minutes}m (${forecast.target_timestamp_utc.slice(11, 16)}Z)`,
      observed_mph: forecast.actual_speed_mph,
      forecast_mph: forecast.predicted_speed_mph,
    });
    return tail;
  }, [forecast, obsChartData]);

  return (
    <div className="space-y-5">
      {/* Benchmark City Provenance Banner */}
      <div className="bg-indigo-50 border border-indigo-200 rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-start gap-2.5 min-w-0">
          <AlertTriangle className="w-4 h-4 text-indigo-700 shrink-0 mt-0.5" />
          <div className="text-xs text-indigo-950 space-y-0.5">
            <div className="font-semibold">
              Benchmark City Scope: {overview?.city_label ?? 'Los Angeles County, California, USA'}
            </div>
            <div className="text-indigo-800">
              Kolkata lacks an open continuous highway speed feed; traffic forecasting uses verified
              Caltrans PeMS benchmark data in <span className="font-mono">mph</span> with{' '}
              <span className="font-mono">HISTORICAL_BACKTEST</span> inference (not live telemetry).
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge status={overview?.data_type ?? 'BENCHMARK_CITY'} />
          <StatusBadge status={overview?.availability_status ?? 'UNAVAILABLE'} />
        </div>
      </div>

      {/* Controls Bar */}
      <div className="bg-white border border-slate-200 rounded-lg p-4 flex flex-wrap items-end gap-4">
        <div>
          <label htmlFor="traffic-dataset-select" className="block text-[11px] font-medium text-slate-600 mb-1">
            Benchmark Dataset
          </label>
          <select
            id="traffic-dataset-select"
            value={datasetId}
            onChange={(e) => setDatasetId(e.target.value as 'metr_la' | 'pems_bay')}
            className="px-3 py-1.5 text-xs bg-white border border-slate-300 rounded font-mono"
          >
            <option value="metr_la">metr_la (Los Angeles · 207 sensors)</option>
            <option value="pems_bay">pems_bay (SF Bay · Un-ingested)</option>
          </select>
        </div>

        <div>
          <label htmlFor="traffic-horizon-select" className="block text-[11px] font-medium text-slate-600 mb-1">
            Forecast Horizon
          </label>
          <select
            id="traffic-horizon-select"
            value={horizon}
            onChange={(e) => setHorizon(Number(e.target.value) as TrafficHorizon)}
            className="px-3 py-1.5 text-xs bg-white border border-slate-300 rounded font-mono"
          >
            <option value={15}>15 minutes (+3 steps)</option>
            <option value={30}>30 minutes (+6 steps)</option>
            <option value={60}>60 minutes (+12 steps)</option>
          </select>
        </div>

        <div>
          <label htmlFor="traffic-model-select" className="block text-[11px] font-medium text-slate-600 mb-1">
            Forecasting Model
          </label>
          <select
            id="traffic-model-select"
            value={modelName}
            onChange={(e) => setModelName(e.target.value as TrafficModelName)}
            className="px-3 py-1.5 text-xs bg-white border border-slate-300 rounded"
          >
            {MODEL_OPTIONS.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>
        </div>

        {sensors.length > 0 && (
          <div>
            <label htmlFor="traffic-sensor-select" className="block text-[11px] font-medium text-slate-600 mb-1">
              Loop Detector Sensor ({sensors.length})
            </label>
            <select
              id="traffic-sensor-select"
              value={selectedSensorId}
              onChange={(e) => setSelectedSensorId(e.target.value)}
              className="px-3 py-1.5 text-xs bg-white border border-slate-300 rounded font-mono"
            >
              {sensors.map((s) => (
                <option key={s.sensor_id} value={s.sensor_id}>
                  #{s.sensor_index} · {s.sensor_id} ({s.latitude.toFixed(3)}, {s.longitude.toFixed(3)})
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {loadingMain && (
        <div className="bg-white border border-slate-200 rounded-lg p-6 text-xs text-slate-500 flex items-center gap-2">
          <RefreshCw className="w-4 h-4 animate-spin" />
          Loading traffic benchmark overview, sensor inventory, and evaluation metrics…
        </div>
      )}

      {errorMsg && (
        <div className="bg-red-50 border border-red-200 rounded-lg p-4 text-xs text-red-800">
          Error loading traffic resources: {errorMsg}
        </div>
      )}

      {/* Honest UNAVAILABLE state (e.g., pems_bay) */}
      {!loadingMain && overview && overview.availability_status !== 'AVAILABLE' && (
        <div className="bg-white border border-slate-200 rounded-lg p-6 space-y-2">
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold text-slate-900">{overview.display_name}</h2>
            <StatusBadge status={overview.availability_status} />
          </div>
          <p className="text-xs text-slate-600">
            Dataset <span className="font-mono">{overview.dataset_id}</span> is registered as a{' '}
            <span className="font-mono">{overview.data_type}</span> source but has not been ingested
            into the local DuckDB warehouse. No synthetic predictions or metrics are displayed.
          </p>
          <p className="text-[11px] font-mono text-slate-500">
            Run: .\.venv\Scripts\python.exe scripts\run_m3_1_traffic.py ingest --dataset {overview.dataset_id} --download
          </p>
        </div>
      )}

      {!loadingMain && overview?.availability_status === 'AVAILABLE' && (
        <>
          {/* KPI Summary Strip */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="text-[11px] text-slate-500 uppercase tracking-wide">Loop Sensors</div>
              <div className="text-xl font-semibold font-mono text-slate-900 mt-1">
                {overview.sensor_count.toLocaleString()}
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">Caltrans District 7</div>
            </div>
            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="text-[11px] text-slate-500 uppercase tracking-wide">Observations</div>
              <div className="text-xl font-semibold font-mono text-slate-900 mt-1">
                {overview.total_observations.toLocaleString()}
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">
                5-min cadence · {overview.zero_speed_observations.toLocaleString()} zero dropouts
              </div>
            </div>
            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="text-[11px] text-slate-500 uppercase tracking-wide">Trained Artifacts</div>
              <div className="text-xl font-semibold font-mono text-slate-900 mt-1">
                {overview.models_available_count} / {modelsResp?.models.length ?? 15}
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">Baselines + RF + HistGB</div>
            </div>
            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="text-[11px] text-slate-500 uppercase tracking-wide">
                Test RMSE Best ({horizon}m)
              </div>
              <div className="text-lg sm:text-xl font-semibold font-mono text-slate-900 mt-1 break-words">
                {comparison?.test_best_models_by_rmse[`${horizon}m`] ?? 'N/A'}
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">Held-out chronological test</div>
            </div>
          </div>

          {/* Sensor Map + Historical Backtest Forecast */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900">
                  Los Angeles Loop-Detector Network ({sensors.length} Sensors)
                </h2>
                <span className="text-[11px] font-mono text-slate-500">Click marker to select</span>
              </div>
              <div ref={mapContainerRef} className="h-[300px] w-full rounded border border-slate-200" />
            </section>

            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-slate-900">
                  Speed Forecast ({horizon}m · Sensor {selectedSensorId})
                </h2>
                <StatusBadge status={forecast?.forecast_mode ?? 'HISTORICAL_BACKTEST'} />
              </div>

              {loadingForecast && (
                <div className="text-xs text-slate-500 py-8 text-center">Running model inference…</div>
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
                      <div className="text-[10px] text-slate-500">Current ({forecast.origin_timestamp_utc.slice(11, 16)}Z)</div>
                      <div className="font-mono font-semibold text-slate-900 mt-0.5">
                        {forecast.current_speed_mph.toFixed(2)} mph
                      </div>
                    </div>
                    <div className="bg-sky-50 border border-sky-200 rounded p-2.5">
                      <div className="text-[10px] text-sky-700">Predicted (+{horizon}m)</div>
                      <div className="font-mono font-semibold text-sky-900 mt-0.5">
                        {forecast.predicted_speed_mph.toFixed(2)} mph
                      </div>
                    </div>
                    <div className="bg-slate-50 border border-slate-200 rounded p-2.5">
                      <div className="text-[10px] text-slate-500">Observed (+{horizon}m)</div>
                      <div className="font-mono font-semibold text-slate-900 mt-0.5">
                        {forecast.actual_speed_mph !== null ? `${forecast.actual_speed_mph.toFixed(2)} mph` : 'N/A'}
                      </div>
                    </div>
                    <div className="bg-slate-50 border border-slate-200 rounded p-2.5">
                      <div className="text-[10px] text-slate-500">Abs Error</div>
                      <div className="font-mono font-semibold text-slate-900 mt-0.5">
                        {forecast.absolute_error_mph !== null ? `${forecast.absolute_error_mph.toFixed(2)} mph` : 'N/A'}
                      </div>
                    </div>
                  </div>
                  <div className="text-[11px] font-mono text-slate-500 truncate">
                    Model: {forecast.model_version} · Generated: {forecast.forecast_generated_at_utc.slice(0, 19)}Z
                  </div>
                  <div className="h-[180px] w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={forecastSeriesData}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                        <XAxis dataKey="time" tick={{ fontSize: 10 }} />
                        <YAxis domain={[0, 80]} tick={{ fontSize: 10 }} unit=" mph" />
                        <Tooltip />
                        <ReferenceLine y={25} stroke="#D97706" strokeDasharray="4 4" label={{ value: 'Congestion 25 mph', fontSize: 10, fill: '#B45309' }} />
                        <Line type="monotone" dataKey="observed_mph" name="Observed" stroke="#0F172A" strokeWidth={2} dot={{ r: 2 }} />
                        <Line type="monotone" dataKey="forecast_mph" name="Forecast" stroke="#0284C7" strokeWidth={2.5} dot={{ r: 4 }} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </>
              )}
            </section>
          </div>

          {/* Historical Speed Series + Congestion Regimes */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            <section className="lg:col-span-2 bg-white border border-slate-200 rounded-lg p-4 space-y-3">
              <h2 className="text-sm font-semibold text-slate-900">
                Historical Sensor Speeds (Sensor {selectedSensorId} · Earliest 144 Intervals)
              </h2>
              <div className="h-[240px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={obsChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="time" tick={{ fontSize: 10 }} minTickGap={24} />
                    <YAxis domain={[0, 80]} tick={{ fontSize: 10 }} unit=" mph" />
                    <Tooltip />
                    <ReferenceLine y={25} stroke="#D97706" strokeDasharray="4 4" />
                    <Line type="monotone" dataKey="speed_mph" name="Speed (mph)" stroke="#0284C7" strokeWidth={1.75} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
              <h2 className="text-sm font-semibold text-slate-900">
                Congestion Regime Performance ({modelName.replace(/_/g, ' ')})
              </h2>
              <p className="text-[11px] text-slate-500">
                Congested: <span className="font-mono">0 &lt; speed &lt; 25 mph</span> (HCM breakdown threshold)
              </p>
              <div className="space-y-2">
                {selectedRegimes.map((rg) => (
                  <div key={rg.regime} className="bg-slate-50 border border-slate-200 rounded p-2.5 text-xs flex items-center justify-between">
                    <div>
                      <div className="font-mono font-medium text-slate-800">{rg.regime}</div>
                      <div className="text-[10px] text-slate-500">n = {rg.sample_count.toLocaleString()}</div>
                    </div>
                    <div className="text-right font-mono">
                      <div>MAE: {rg.mae !== null ? `${rg.mae.toFixed(2)}` : 'N/A'}</div>
                      <div className="text-[10px] text-slate-500">RMSE: {rg.rmse !== null ? `${rg.rmse.toFixed(2)}` : 'N/A'}</div>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          </div>

          {/* Model Comparison Bar Chart + Actual vs Predicted Sample */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
              <h2 className="text-sm font-semibold text-slate-900">
                Held-Out Test Model Comparison ({horizon}m · MAE vs RMSE)
              </h2>
              <div className="h-[240px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={comparisonBarData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="model" tick={{ fontSize: 10 }} interval={0} />
                    <YAxis tick={{ fontSize: 10 }} unit=" mph" />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Bar dataKey="mae" name="MAE (mph)" fill="#0284C7" />
                    <Bar dataKey="rmse" name="RMSE (mph)" fill="#0F172A" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
              <h2 className="text-sm font-semibold text-slate-900">
                Actual vs. Predicted Test Series ({horizon}m · Sensor {avpResp?.sensor_id ?? 'Sample'})
              </h2>
              <div className="h-[240px] w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={avpChartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="time" tick={{ fontSize: 10 }} minTickGap={20} />
                    <YAxis domain={[0, 80]} tick={{ fontSize: 10 }} unit=" mph" />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Line type="monotone" dataKey="actual" name="Actual" stroke="#0F172A" strokeWidth={2} dot={false} />
                    <Line type="monotone" dataKey="random_forest" name="Random Forest" stroke="#0284C7" strokeWidth={1.75} dot={false} />
                    <Line type="monotone" dataKey="hist_gradient_boosting" name="HistGB" stroke="#10B981" strokeWidth={1.5} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </section>
          </div>

          {/* Model Comparison Table + Model Availability */}
          <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
            <h2 className="text-sm font-semibold text-slate-900">
              Test Evaluation Metrics & Model Availability ({horizon}m Horizon)
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500 font-mono text-[11px]">
                    <th className="py-2 pr-3">Model</th>
                    <th className="py-2 px-3">MAE</th>
                    <th className="py-2 px-3">RMSE</th>
                    <th className="py-2 px-3">R²</th>
                    <th className="py-2 px-3">MAPE (&ge;5 mph)</th>
                    <th className="py-2 px-3">RMSE vs Persistence</th>
                    <th className="py-2 pl-3">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {comparison?.comparisons.map((row) => (
                    <tr key={`${row.horizon_minutes}-${row.model_name}`} className="border-b border-slate-100">
                      <td className="py-2 pr-3 font-mono font-medium text-slate-900">
                        {row.model_name}
                        {row.is_validation_selected && (
                          <span className="ml-2 px-1.5 py-0.5 text-[10px] rounded bg-sky-50 text-sky-700 border border-sky-200">
                            VAL-SELECTED
                          </span>
                        )}
                      </td>
                      <td className="py-2 px-3 font-mono">{row.mae.toFixed(4)}</td>
                      <td className="py-2 px-3 font-mono">{row.rmse.toFixed(4)}</td>
                      <td className="py-2 px-3 font-mono">{row.r2 !== null ? row.r2.toFixed(4) : 'NULL'}</td>
                      <td className="py-2 px-3 font-mono">{row.mape_pct !== null ? `${row.mape_pct.toFixed(2)}%` : 'NULL'}</td>
                      <td className="py-2 px-3 font-mono">
                        {row.rmse_improvement_vs_persistence_pct >= 0 ? '+' : ''}
                        {row.rmse_improvement_vs_persistence_pct.toFixed(2)}%
                      </td>
                      <td className="py-2 pl-3">
                        <StatusBadge status={row.underperforms_persistence_mae ? 'WARNING' : 'PASS'} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {horizonUnderperformanceFindings.length > 0 && (
              <div className="bg-amber-50 border border-amber-200 rounded p-3 text-[11px] text-amber-900 space-y-1">
                <div className="font-semibold">Honest Baseline Comparison Notes ({horizon}m):</div>
                {horizonUnderperformanceFindings.map((note) => (
                  <div key={note}>• {note}</div>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
