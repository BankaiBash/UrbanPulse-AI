import { useEffect, useMemo, useRef, useState } from 'react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertCircle } from 'lucide-react';
import { urbanPulseApi } from '../api/client';
import type { WeatherAggregateItem } from '../types/api';

const WEATHER_LABELS: Record<string, { label: string; color: string }> = {
  temperature_2m: { label: 'Temperature (2m)', color: '#2563eb' },
  relative_humidity_2m: { label: 'Relative Humidity (2m)', color: '#0d9488' },
  precipitation: { label: 'Precipitation', color: '#0284c7' },
  rain: { label: 'Rain', color: '#0369a1' },
  wind_speed_10m: { label: 'Wind Speed (10m)', color: '#4f46e5' },
  wind_direction_10m: { label: 'Wind Direction (10m)', color: '#7c3aed' },
  surface_pressure: { label: 'Surface Pressure', color: '#475569' },
  cloud_cover: { label: 'Cloud Cover', color: '#64748b' },
};

export function WeatherIntelligence() {
  const [granularity, setGranularity] = useState<'daily' | 'monthly'>('daily');
  const [parameter, setParameter] = useState<string>('temperature_2m');
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');
  const [rows, setRows] = useState<WeatherAggregateItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const reqSeqRef = useRef(0);

  useEffect(() => {
    const controller = new AbortController();
    const seq = ++reqSeqRef.current;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const res = await urbanPulseApi.getWeatherAggregates(granularity, parameter, {
          startDate: startDate || undefined,
          endDate: endDate || undefined,
          limit: 200,
          signal: controller.signal,
        });
        if (controller.signal.aborted || seq !== reqSeqRef.current) return;
        setRows(res.items);
      } catch (err) {
        if (controller.signal.aborted || seq !== reqSeqRef.current || (err as Error)?.name === 'AbortError') {
          return;
        }
        setError(err instanceof Error ? err.message : 'Unable to load weather aggregates.');
      } finally {
        if (!controller.signal.aborted && seq === reqSeqRef.current) {
          setLoading(false);
        }
      }
    }
    void load();
    return () => controller.abort();
  }, [granularity, parameter, startDate, endDate]);

  const meta = WEATHER_LABELS[parameter] ?? { label: parameter, color: '#2563eb' };
  const unit = rows[0]?.unit ?? '';

  const stats = useMemo(() => {
    if (rows.length === 0) return null;
    const mins = rows.map((r) => r.min_val).filter((v): v is number => v !== null);
    const maxs = rows.map((r) => r.max_val).filter((v): v is number => v !== null);
    const avgs = rows.map((r) => r.avg_val).filter((v): v is number => v !== null);
    const totalObs = rows.reduce((acc, r) => acc + r.non_null_rows, 0);
    return {
      min: mins.length ? Math.min(...mins) : null,
      max: maxs.length ? Math.max(...maxs) : null,
      mean: avgs.length ? avgs.reduce((a, b) => a + b, 0) / avgs.length : null,
      totalObs,
    };
  }, [rows]);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Weather Intelligence</h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Source: Open-Meteo Historical Weather API (ECMWF ERA5 · CC BY 4.0) · Timezone: Asia/Kolkata
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <select
            value={parameter}
            onChange={(e) => setParameter(e.target.value)}
            aria-label="Select weather parameter"
            className="px-3 py-1.5 rounded border border-slate-200 bg-white text-slate-800"
          >
            {Object.entries(WEATHER_LABELS).map(([key, info]) => (
              <option key={key} value={key}>
                {info.label}
              </option>
            ))}
          </select>
          <input
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            aria-label="Start date"
            className="px-2.5 py-1.5 rounded border border-slate-200 bg-white font-mono text-slate-700"
          />
          <input
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            aria-label="End date"
            className="px-2.5 py-1.5 rounded border border-slate-200 bg-white font-mono text-slate-700"
          />
          {(startDate || endDate) && (
            <button
              type="button"
              onClick={() => {
                setStartDate('');
                setEndDate('');
              }}
              className="px-2.5 py-1.5 rounded border border-slate-200 bg-white text-slate-600 hover:text-slate-900"
            >
              Reset
            </button>
          )}
          <div className="inline-flex rounded border border-slate-200 overflow-hidden bg-white">
            <button
              type="button"
              onClick={() => setGranularity('daily')}
              className={`px-3 py-1.5 ${granularity === 'daily' ? 'bg-slate-900 text-white' : 'text-slate-600'}`}
            >
              Daily
            </button>
            <button
              type="button"
              onClick={() => setGranularity('monthly')}
              className={`px-3 py-1.5 ${granularity === 'monthly' ? 'bg-slate-900 text-white' : 'text-slate-600'}`}
            >
              Monthly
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

      {stats && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="bg-white rounded-lg border border-slate-200 p-3">
            <div className="text-[11px] uppercase text-slate-500">Window Min</div>
            <div className="mt-1 font-mono text-lg font-semibold tabular-nums text-slate-900">
              {stats.min !== null ? `${stats.min.toFixed(1)} ${unit}` : 'NULL'}
            </div>
          </div>
          <div className="bg-white rounded-lg border border-slate-200 p-3">
            <div className="text-[11px] uppercase text-slate-500">Period Mean</div>
            <div className="mt-1 font-mono text-lg font-semibold tabular-nums text-slate-900">
              {stats.mean !== null ? `${stats.mean.toFixed(2)} ${unit}` : 'NULL'}
            </div>
          </div>
          <div className="bg-white rounded-lg border border-slate-200 p-3">
            <div className="text-[11px] uppercase text-slate-500">Window Max</div>
            <div className="mt-1 font-mono text-lg font-semibold tabular-nums text-slate-900">
              {stats.max !== null ? `${stats.max.toFixed(1)} ${unit}` : 'NULL'}
            </div>
          </div>
          <div className="bg-white rounded-lg border border-slate-200 p-3">
            <div className="text-[11px] uppercase text-slate-500">Valid Hourly Readings</div>
            <div className="mt-1 font-mono text-lg font-semibold tabular-nums text-slate-900">
              {stats.totalObs.toLocaleString()}
            </div>
          </div>
        </div>
      )}

      <div className="bg-white rounded-lg border border-slate-200 p-4">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold text-slate-900">
            {meta.label} {unit ? `(${unit})` : ''} — {granularity === 'daily' ? 'Daily' : 'Monthly'} Min / Avg / Max
          </h3>
          <span className="text-xs font-mono text-slate-500">{rows.length} period(s)</span>
        </div>

        {loading ? (
          <div className="h-[320px] rounded bg-slate-100 animate-pulse" />
        ) : rows.length === 0 ? (
          <div className="h-[240px] flex items-center justify-center text-sm text-slate-500">
            No weather observations available for this date range or parameter.
          </div>
        ) : (
          <div className="h-[320px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={rows} margin={{ top: 8, right: 16, left: 4, bottom: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="period" tick={{ fontSize: 11, fill: '#64748b' }} />
                <YAxis tick={{ fontSize: 11, fill: '#64748b' }} unit={unit ? ` ${unit}` : ''} width={68} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#ffffff',
                    border: '1px solid #cbd5e1',
                    fontSize: '12px',
                  }}
                />
                <Line type="monotone" dataKey="max_val" name="Max" stroke="#94a3b8" strokeDasharray="4 4" dot={false} />
                <Line type="monotone" dataKey="avg_val" name="Avg" stroke={meta.color} strokeWidth={2} dot={{ r: 2 }} />
                <Line type="monotone" dataKey="min_val" name="Min" stroke="#cbd5e1" strokeDasharray="4 4" dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>
    </div>
  );
}
