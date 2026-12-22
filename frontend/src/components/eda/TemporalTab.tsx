import { useMemo, useState } from 'react';
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  ComposedChart,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { urbanPulseApi } from '../../api/client';
import { useAsyncResource } from '../../hooks/useAsyncResource';
import type { TemporalScope } from '../../types/eda';
import { formatNumber, toAcfChartData } from '../../utils/edaTransforms';
import {
  DiagnosticsList,
  EmptyPanel,
  ErrorPanel,
  LoadingPanel,
  ProvenanceBar,
  SCOPE_DEFAULT_VARS,
  SCOPE_LABELS,
} from './EdaShared';

const TEMPORAL_OPTIONS: TemporalScope[] = ['full_year_2024', 'pilot_jan_2025', 'cams_jan_2025'];

export function TemporalTab() {
  const [scope, setScope] = useState<TemporalScope>('full_year_2024');
  const [variable, setVariable] = useState<string>('temperature_2m');
  const [trendMode, setTrendMode] = useState<'monthly' | 'daily'>('monthly');
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');

  const availableVars = SCOPE_DEFAULT_VARS[scope];

  const handleScopeChange = (nextScope: TemporalScope) => {
    setScope(nextScope);
    setVariable(SCOPE_DEFAULT_VARS[nextScope][0]);
    setTrendMode(nextScope === 'full_year_2024' ? 'monthly' : 'daily');
    setStartDate('');
    setEndDate('');
  };

  const handleReset = () => {
    setScope('full_year_2024');
    setVariable('temperature_2m');
    setTrendMode('monthly');
    setStartDate('');
    setEndDate('');
  };

  const { data, loading, error } = useAsyncResource(
    (signal) =>
      urbanPulseApi.getEdaTemporal(scope, variable, {
        granularity: 'both',
        maxLag: 48,
        startDate: startDate || undefined,
        endDate: endDate || undefined,
        dailyLimit: 366,
        signal,
      }),
    [scope, variable, startDate, endDate],
  );

  const acfData = useMemo(() => (data ? toAcfChartData(data.acf) : []), [data]);
  const acfBound = acfData[0]?.ciUpper ?? null;

  const trendSeries = useMemo(() => {
    if (!data) return [];
    if (trendMode === 'monthly' && data.monthly) {
      return data.monthly.rows.map((r) => ({
        period: r.year_month,
        mean: r.mean,
        min: r.min,
        max: r.max,
        complete: r.is_complete,
      }));
    }
    if (data.daily) {
      return data.daily.rows.map((r) => ({
        period: r.date,
        mean: r.mean,
        min: r.min,
        max: r.max,
        complete: r.is_complete,
      }));
    }
    return [];
  }, [data, trendMode]);

  return (
    <div className="space-y-4">
      {/* Controls */}
      <div className="bg-white border border-slate-200 rounded-lg p-3.5 flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1 min-w-[220px] flex-1 sm:flex-none">
          <label htmlFor="temp-scope" className="text-[11px] font-medium text-slate-600">
            Temporal Scope
          </label>
          <select
            id="temp-scope"
            value={scope}
            onChange={(e) => handleScopeChange(e.target.value as TemporalScope)}
            className="h-8 px-2.5 rounded border border-slate-300 bg-white text-xs"
          >
            {TEMPORAL_OPTIONS.map((k) => (
              <option key={k} value={k}>
                {SCOPE_LABELS[k]}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-1 min-w-[170px]">
          <label htmlFor="temp-var" className="text-[11px] font-medium text-slate-600">
            Variable
          </label>
          <select
            id="temp-var"
            value={variable}
            onChange={(e) => setVariable(e.target.value)}
            className="h-8 px-2.5 rounded border border-slate-300 bg-white text-xs font-mono"
          >
            {availableVars.map((v) => (
              <option key={v} value={v}>
                {v}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="temp-trend" className="text-[11px] font-medium text-slate-600">
            Trend Granularity
          </label>
          <select
            id="temp-trend"
            value={trendMode}
            onChange={(e) => setTrendMode(e.target.value as 'monthly' | 'daily')}
            className="h-8 px-2.5 rounded border border-slate-300 bg-white text-xs"
          >
            <option value="monthly">Monthly</option>
            <option value="daily">Daily</option>
          </select>
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="temp-start" className="text-[11px] font-medium text-slate-600">
            Start Date
          </label>
          <input
            id="temp-start"
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="h-8 px-2 rounded border border-slate-300 bg-white text-xs font-mono"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label htmlFor="temp-end" className="text-[11px] font-medium text-slate-600">
            End Date
          </label>
          <input
            id="temp-end"
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="h-8 px-2 rounded border border-slate-300 bg-white text-xs font-mono"
          />
        </div>

        <button
          type="button"
          onClick={handleReset}
          className="h-8 px-3 rounded border border-slate-300 bg-slate-50 hover:bg-slate-100 text-xs font-medium text-slate-700"
        >
          Reset
        </button>
      </div>

      {loading && !data && <LoadingPanel label="Computing diurnal, seasonal, and autocorrelation diagnostics…" />}
      {error && <ErrorPanel message={error} />}

      {data && (
        <div className="space-y-4">
          <ProvenanceBar
            provenance={data.provenance}
            unit={data.unit}
            extra={`Coverage: ${data.quality.hourly_coverage_pct}% · Missing intervals: ${data.quality.missing_hourly_intervals} · Duplicates: ${data.quality.duplicate_timestamp_count}`}
          />

          {data.diurnal.sample_count === 0 ? (
            <EmptyPanel
              title="No Observations in Selected Date Window"
              message="Adjust or reset the date filter to inspect available Kolkata observations."
            />
          ) : (
            <>
              {/* Diurnal Profile + Trend Grid */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="bg-white border border-slate-200 rounded-lg p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                    <h3 className="text-xs font-semibold text-slate-800">
                      24-Hour Diurnal Cycle (Asia/Kolkata IST)
                    </h3>
                    <span className="text-[11px] font-mono text-slate-500">
                      Peak {data.diurnal.peak_hour ?? '—'}:00 ({formatNumber(data.diurnal.peak_mean, 2)}) · Trough{' '}
                      {data.diurnal.trough_hour ?? '—'}:00 ({formatNumber(data.diurnal.trough_mean, 2)})
                    </span>
                  </div>
                  <div className="h-60 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <ComposedChart data={data.diurnal.bins} margin={{ top: 6, right: 10, left: 0, bottom: 16 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                        <XAxis
                          dataKey="hour"
                          tick={{ fontSize: 10, fill: '#475569' }}
                          tickFormatter={(h) => `${h}h`}
                        />
                        <YAxis tick={{ fontSize: 10, fill: '#475569' }} width={44} />
                        <Tooltip
                          labelFormatter={(h) => `${h}:00 IST`}
                          formatter={(val, name) => [`${val} ${data.unit ?? ''}`, String(name)]}
                        />
                        <Area
                          type="monotone"
                          dataKey="p90"
                          name="P90"
                          stroke="none"
                          fill="#E0F2FE"
                          fillOpacity={0.8}
                        />
                        <Line
                          type="monotone"
                          dataKey="mean"
                          name="Mean"
                          stroke="#0284C7"
                          strokeWidth={2}
                          dot={false}
                        />
                        <Line
                          type="monotone"
                          dataKey="median"
                          name="Median"
                          stroke="#0F766E"
                          strokeWidth={1.5}
                          strokeDasharray="4 3"
                          dot={false}
                        />
                      </ComposedChart>
                    </ResponsiveContainer>
                  </div>
                </div>

                <div className="bg-white border border-slate-200 rounded-lg p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                    <h3 className="text-xs font-semibold text-slate-800">
                      {trendMode === 'monthly' ? 'Monthly' : 'Daily'} Trajectory ({data.variable})
                    </h3>
                    <span className="text-[11px] font-mono text-slate-500">
                      {trendMode === 'monthly' && data.monthly
                        ? `${data.monthly.complete_months}/${data.monthly.total_months} complete months`
                        : data.daily
                        ? `${data.daily.complete_days}/${data.daily.total_days} complete days`
                        : ''}
                    </span>
                  </div>
                  <div className="h-60 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={trendSeries} margin={{ top: 6, right: 10, left: 0, bottom: 16 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                        <XAxis dataKey="period" tick={{ fontSize: 10, fill: '#475569' }} minTickGap={16} />
                        <YAxis tick={{ fontSize: 10, fill: '#475569' }} width={44} />
                        <Tooltip formatter={(val, name) => [`${val} ${data.unit ?? ''}`, String(name)]} />
                        <Line type="monotone" dataKey="max" name="Max" stroke="#D97706" strokeWidth={1.2} dot={false} />
                        <Line type="monotone" dataKey="mean" name="Mean" stroke="#0284C7" strokeWidth={2} dot={false} />
                        <Line type="monotone" dataKey="min" name="Min" stroke="#64748B" strokeWidth={1.2} dot={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </div>

              {/* Conditional Seasonal Comparisons (Honest Suppression on Jan 2025 Pilots!) */}
              <div className="bg-white border border-slate-200 rounded-lg p-4" data-testid="seasonal-panel">
                <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                  <h3 className="text-xs font-semibold text-slate-800">
                    Kolkata Meteorological Seasonal Comparison (IMD Seasons)
                  </h3>
                  {data.seasonal.supported && (
                    <span className="text-[11px] font-mono text-slate-500">
                      Kruskal–Wallis H = {formatNumber(data.seasonal.kruskal_wallis_h, 2)} · Range ={' '}
                      {formatNumber(data.seasonal.seasonal_range, 2)} {data.unit ?? ''}
                    </span>
                  )}
                </div>

                {!data.seasonal.supported ? (
                  <div
                    className="bg-amber-50 border border-amber-200 rounded-md px-3.5 py-3 text-xs text-amber-900"
                    data-testid="seasonal-suppressed-notice"
                  >
                    <strong>Seasonal Analysis Suppressed:</strong>{' '}
                    {data.seasonal.suppression_reason ??
                      'Seasonal comparisons are unavailable for single-month datasets.'}
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="border-b border-slate-200 text-left text-[11px] text-slate-500">
                          <th className="py-1.5 pr-3">Season</th>
                          <th className="py-1.5 px-2">Months</th>
                          <th className="py-1.5 px-2 text-right">Hours (n)</th>
                          <th className="py-1.5 px-2 text-right">Mean</th>
                          <th className="py-1.5 px-2 text-right">Median</th>
                          <th className="py-1.5 px-2 text-right">Std Dev</th>
                          <th className="py-1.5 pl-2 text-right">95% CI (Exploratory)</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 font-mono">
                        {data.seasonal.seasons.map((s) => (
                          <tr key={s.season}>
                            <td className="py-1.5 pr-3 font-sans font-medium text-slate-800">{s.season}</td>
                            <td className="py-1.5 px-2 text-slate-600">{s.months.join(', ')}</td>
                            <td className="py-1.5 px-2 text-right">{s.valid_count.toLocaleString()}</td>
                            <td className="py-1.5 px-2 text-right font-semibold">{formatNumber(s.mean, 3)}</td>
                            <td className="py-1.5 px-2 text-right">{formatNumber(s.median, 3)}</td>
                            <td className="py-1.5 px-2 text-right">{formatNumber(s.std, 3)}</td>
                            <td className="py-1.5 pl-2 text-right text-slate-600">
                              [{formatNumber(s.ci_95_low, 2)}, {formatNumber(s.ci_95_high, 2)}]
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {/* ACF (Lags 1-48) + Weekday vs Weekend */}
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                <div className="lg:col-span-2 bg-white border border-slate-200 rounded-lg p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                    <h3 className="text-xs font-semibold text-slate-800">
                      Gap-Aware Autocorrelation Function (Lags 1–{data.acf.max_lag}h)
                    </h3>
                    <span className="text-[11px] font-mono text-slate-500">
                      Lag 1h: {formatNumber(data.acf.lag_1_acf, 3)} · Lag 24h: {formatNumber(data.acf.lag_24_acf, 3)}
                    </span>
                  </div>
                  <div className="h-56 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={acfData} margin={{ top: 8, right: 10, left: 0, bottom: 10 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                        <XAxis dataKey="lag" tick={{ fontSize: 10, fill: '#475569' }} />
                        <YAxis domain={[-1, 1]} tick={{ fontSize: 10, fill: '#475569' }} width={38} />
                        <Tooltip
                          labelFormatter={(l) => `Lag ${l}h`}
                          formatter={(val) => [formatNumber(Number(val), 4), 'ACF']}
                        />
                        <ReferenceLine y={0} stroke="#64748B" />
                        {acfBound !== null && (
                          <>
                            <ReferenceLine y={acfBound} stroke="#D97706" strokeDasharray="3 3" />
                            <ReferenceLine y={-acfBound} stroke="#D97706" strokeDasharray="3 3" />
                          </>
                        )}
                        <Bar dataKey="acf" fill="#0284C7" />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                  <p className="text-[11px] text-slate-500 mt-2">{data.acf.interpretation}</p>
                </div>

                <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                    Weekday vs. Weekend
                  </h3>
                  <dl className="space-y-1.5 text-xs">
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Weekday Mean (n={data.weekday_weekend.weekday.valid_count})</dt>
                      <dd className="font-mono font-medium">{formatNumber(data.weekday_weekend.weekday.mean, 3)}</dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Weekend Mean (n={data.weekday_weekend.weekend.valid_count})</dt>
                      <dd className="font-mono font-medium">{formatNumber(data.weekday_weekend.weekend.mean, 3)}</dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Diff (WE − WD)</dt>
                      <dd className="font-mono font-semibold">{formatNumber(data.weekday_weekend.mean_difference, 4)}</dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Welch t / p</dt>
                      <dd className="font-mono">
                        {formatNumber(data.weekday_weekend.welch_t_stat, 2)} /{' '}
                        {formatNumber(data.weekday_weekend.welch_p_value, 4)}
                      </dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Mann–Whitney p</dt>
                      <dd className="font-mono">{formatNumber(data.weekday_weekend.mann_whitney_p_value, 4)}</dd>
                    </div>
                    <div className="flex justify-between">
                      <dt className="text-slate-500">Cohen&apos;s d / Rank-Bis. r</dt>
                      <dd className="font-mono font-semibold">
                        {formatNumber(data.weekday_weekend.cohens_d, 3)} /{' '}
                        {formatNumber(data.weekday_weekend.rank_biserial_r, 3)}
                      </dd>
                    </div>
                  </dl>
                  <p className="text-[11px] text-slate-600 pt-2 border-t border-slate-100 leading-relaxed">
                    {data.weekday_weekend.interpretation}
                  </p>
                </div>
              </div>
            </>
          )}

          <DiagnosticsList
            diagnostics={[
              ...data.quality.diagnostics,
              ...data.seasonal.diagnostics,
              ...data.weekday_weekend.diagnostics,
            ]}
          />
        </div>
      )}
    </div>
  );
}
