import { useMemo, useState } from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { urbanPulseApi } from '../../api/client';
import { useAsyncResource } from '../../hooks/useAsyncResource';
import type { EdaScope } from '../../types/eda';
import { formatNumber, toHistogramData, toKdeData } from '../../utils/edaTransforms';
import {
  DiagnosticsList,
  EmptyPanel,
  ErrorPanel,
  isTemporalScope,
  LoadingPanel,
  ProvenanceBar,
  SCOPE_DEFAULT_VARS,
  SCOPE_LABELS,
} from './EdaShared';

export function DistributionsTab() {
  const [scope, setScope] = useState<EdaScope>('pilot_jan_2025');
  const [variable, setVariable] = useState<string>('temperature_2m');
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');

  const availableVars = SCOPE_DEFAULT_VARS[scope];
  const temporal = isTemporalScope(scope);

  const handleScopeChange = (nextScope: EdaScope) => {
    setScope(nextScope);
    setVariable(SCOPE_DEFAULT_VARS[nextScope][0]);
    setStartDate('');
    setEndDate('');
  };

  const handleReset = () => {
    setScope('pilot_jan_2025');
    setVariable('temperature_2m');
    setStartDate('');
    setEndDate('');
  };

  const { data, loading, error } = useAsyncResource(
    (signal) =>
      urbanPulseApi.getEdaUnivariate(scope, variable, {
        startDate: temporal && startDate ? startDate : undefined,
        endDate: temporal && endDate ? endDate : undefined,
        signal,
      }),
    [scope, variable, temporal ? startDate : '', temporal ? endDate : ''],
  );

  const histData = useMemo(() => (data ? toHistogramData(data.histogram) : []), [data]);
  const kdeData = useMemo(() => (data ? toKdeData(data.kde) : []), [data]);

  return (
    <div className="space-y-4">
      {/* Controls */}
      <div className="bg-white border border-slate-200 rounded-lg p-3.5 flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1 min-w-[210px] flex-1 sm:flex-none">
          <label htmlFor="dist-scope" className="text-[11px] font-medium text-slate-600">
            Dataset Scope
          </label>
          <select
            id="dist-scope"
            value={scope}
            onChange={(e) => handleScopeChange(e.target.value as EdaScope)}
            className="h-8 px-2.5 rounded border border-slate-300 bg-white text-xs text-slate-900"
          >
            {(Object.keys(SCOPE_LABELS) as EdaScope[]).map((k) => (
              <option key={k} value={k}>
                {SCOPE_LABELS[k]}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-1 min-w-[170px]">
          <label htmlFor="dist-var" className="text-[11px] font-medium text-slate-600">
            Variable
          </label>
          <select
            id="dist-var"
            value={variable}
            onChange={(e) => setVariable(e.target.value)}
            className="h-8 px-2.5 rounded border border-slate-300 bg-white text-xs font-mono text-slate-900"
          >
            {availableVars.map((v) => (
              <option key={v} value={v}>
                {v}
              </option>
            ))}
          </select>
        </div>

        {temporal && (
          <>
            <div className="flex flex-col gap-1">
              <label htmlFor="dist-start" className="text-[11px] font-medium text-slate-600">
                Start Date
              </label>
              <input
                id="dist-start"
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="h-8 px-2 rounded border border-slate-300 bg-white text-xs font-mono"
              />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="dist-end" className="text-[11px] font-medium text-slate-600">
                End Date
              </label>
              <input
                id="dist-end"
                type="date"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="h-8 px-2 rounded border border-slate-300 bg-white text-xs font-mono"
              />
            </div>
          </>
        )}

        <button
          type="button"
          onClick={handleReset}
          className="h-8 px-3 rounded border border-slate-300 bg-slate-50 hover:bg-slate-100 text-xs font-medium text-slate-700"
        >
          Reset
        </button>
      </div>

      {loading && !data && <LoadingPanel label="Computing univariate distribution statistics…" />}
      {error && <ErrorPanel message={error} />}

      {data && (
        <div className="space-y-4">
          <ProvenanceBar
            provenance={data.provenance}
            unit={data.unit}
            extra={`Valid n = ${data.descriptive.valid_count.toLocaleString()} · Missing = ${data.descriptive.missing_count.toLocaleString()} (${data.descriptive.missing_pct}%)`}
          />

          {data.descriptive.valid_count === 0 ? (
            <EmptyPanel
              title="No Valid Observations Available"
              message={`Variable '${data.variable}' has 0 finite observations for the selected scope/filter (${data.descriptive.missing_count.toLocaleString()} missing/NULL values preserved honestly).`}
            />
          ) : (
            <>
              {/* Compact Summary Metrics Strip */}
              <div className="bg-white border border-slate-200 rounded-lg overflow-hidden">
                <div className="px-4 py-2.5 border-b border-slate-200 flex items-center justify-between">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                    Descriptive Statistics — <span className="font-mono text-slate-900">{data.variable}</span>
                  </h2>
                  <span className="text-[11px] font-mono text-slate-500">
                    IQR Outliers (1.5×IQR): {data.iqr_outliers.total_flagged_count.toLocaleString()} (
                    {data.iqr_outliers.flagged_pct}%)
                  </span>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 divide-x divide-y sm:divide-y-0 divide-slate-200 text-xs">
                  {[
                    ['Mean', formatNumber(data.descriptive.mean, 3)],
                    ['Median', formatNumber(data.descriptive.median, 3)],
                    ['Std Dev', formatNumber(data.descriptive.std, 3)],
                    ['Min', formatNumber(data.descriptive.min, 3)],
                    ['Max', formatNumber(data.descriptive.max, 3)],
                    ['IQR', formatNumber(data.descriptive.iqr, 3)],
                    ['Skewness', formatNumber(data.descriptive.skewness, 3)],
                    ['Kurtosis', formatNumber(data.descriptive.excess_kurtosis, 3)],
                  ].map(([lbl, val]) => (
                    <div key={lbl} className="px-3 py-2.5">
                      <div className="text-[10px] uppercase tracking-wider text-slate-500">{lbl}</div>
                      <div className="font-mono font-semibold text-slate-900 mt-0.5 tabular-nums">{val}</div>
                    </div>
                  ))}
                </div>
                {/* Percentiles & IQR Fence Row */}
                <div className="px-4 py-2 bg-slate-50 border-t border-slate-200 flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono text-slate-600">
                  <div className="flex flex-wrap gap-3">
                    {['p01', 'p05', 'p25', 'p50', 'p75', 'p95', 'p99'].map((p) => (
                      <span key={p}>
                        {p}: <strong className="text-slate-800">{formatNumber(data.descriptive.percentiles[p], 2)}</strong>
                      </span>
                    ))}
                  </div>
                  <div>
                    Fences: [{formatNumber(data.iqr_outliers.lower_fence, 2)},{' '}
                    {formatNumber(data.iqr_outliers.upper_fence, 2)}]
                  </div>
                </div>
              </div>

              {/* Circular Wind Direction Panel when present */}
              {data.circular && (
                <div className="bg-sky-50 border border-sky-200 rounded-lg px-4 py-3 text-xs text-sky-950 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <strong>Circular Directional Summary (0° ≡ 360°):</strong> Circular Mean ={' '}
                    <span className="font-mono font-semibold">
                      {formatNumber(data.circular.circular_mean_deg, 1)}°
                    </span>{' '}
                    · Resultant Vector Length R ={' '}
                    <span className="font-mono font-semibold">
                      {formatNumber(data.circular.resultant_length, 3)}
                    </span>
                  </div>
                  <span className="text-[11px] text-sky-800">
                    Use circular mean rather than linear arithmetic mean for wind direction.
                  </span>
                </div>
              )}

              {/* Histogram & KDE Side-by-Side */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="bg-white border border-slate-200 rounded-lg p-4">
                  <div className="flex items-center justify-between mb-3">
                    <h3 className="text-xs font-semibold text-slate-800">
                      Histogram ({data.histogram.method.toUpperCase()} · {data.histogram.bin_count} bins)
                    </h3>
                    <span className="text-[11px] font-mono text-slate-500">
                      {data.unit ? `Axis: ${data.unit}` : 'Count'}
                    </span>
                  </div>
                  {data.histogram.suppressed || histData.length === 0 ? (
                    <EmptyPanel
                      title="Histogram Suppressed"
                      message={data.histogram.suppression_reason ?? 'Insufficient variation for histogram bins.'}
                    />
                  ) : (
                    <div className="h-60 w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={histData} margin={{ top: 6, right: 10, left: 0, bottom: 20 }}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                          <XAxis
                            dataKey="midpoint"
                            tick={{ fontSize: 10, fill: '#475569' }}
                            label={{
                              value: data.unit ? `${data.variable} (${data.unit})` : data.variable,
                              position: 'insideBottom',
                              offset: -12,
                              fontSize: 10,
                              fill: '#64748B',
                            }}
                          />
                          <YAxis tick={{ fontSize: 10, fill: '#475569' }} width={40} />
                          <Tooltip
                            formatter={(val) => [String(val), 'Observations']}
                            labelFormatter={(lbl) => `Bin center: ${lbl} ${data.unit ?? ''}`}
                          />
                          <Bar dataKey="count" fill="#0284C7" radius={[2, 2, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                </div>

                <div className="bg-white border border-slate-200 rounded-lg p-4">
                  <div className="flex items-center justify-between mb-3">
                    <h3 className="text-xs font-semibold text-slate-800">Gaussian Kernel Density (KDE)</h3>
                    <span className="text-[11px] font-mono text-slate-500">
                      {data.kde.suppressed ? 'Suppressed' : `${data.kde.x.length} grid pts`}
                    </span>
                  </div>
                  {data.kde.suppressed || kdeData.length === 0 ? (
                    <EmptyPanel
                      title="KDE Intentionally Suppressed"
                      message={data.kde.suppression_reason ?? 'Degenerate or zero-variance distribution.'}
                    />
                  ) : (
                    <div className="h-60 w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <AreaChart data={kdeData} margin={{ top: 6, right: 10, left: 0, bottom: 20 }}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                          <XAxis
                            dataKey="x"
                            tick={{ fontSize: 10, fill: '#475569' }}
                            label={{
                              value: data.unit ? `${data.variable} (${data.unit})` : data.variable,
                              position: 'insideBottom',
                              offset: -12,
                              fontSize: 10,
                              fill: '#64748B',
                            }}
                          />
                          <YAxis tick={{ fontSize: 10, fill: '#475569' }} width={48} />
                          <Tooltip
                            formatter={(val) => [String(val), 'Density']}
                            labelFormatter={(lbl) => `${data.variable}: ${lbl} ${data.unit ?? ''}`}
                          />
                          <Area
                            type="monotone"
                            dataKey="density"
                            stroke="#0F766E"
                            fill="#CCFBF1"
                            strokeWidth={2}
                          />
                        </AreaChart>
                      </ResponsiveContainer>
                    </div>
                  )}
                </div>
              </div>
            </>
          )}

          <DiagnosticsList diagnostics={data.diagnostics} />
        </div>
      )}
    </div>
  );
}
