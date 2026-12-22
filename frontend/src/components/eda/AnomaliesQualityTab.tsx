import { useState } from 'react';
import {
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
import type { EdaScope, TemporalScope } from '../../types/eda';
import { formatNumber } from '../../utils/edaTransforms';
import { StatusBadge } from '../StatusBadge';
import {
  DiagnosticsList,
  EmptyPanel,
  ErrorPanel,
  LoadingPanel,
  ProvenanceBar,
  SCOPE_DEFAULT_VARS,
  SCOPE_LABELS,
} from './EdaShared';

type MethodFilter = 'all' | 'consensus' | 'tukey_iqr' | 'z_score' | 'modified_z_mad';

export function AnomaliesQualityTab() {
  const [scope, setScope] = useState<EdaScope>('full_year_2024');
  const [variable, setVariable] = useState<string>('temperature_2m');
  const [method, setMethod] = useState<MethodFilter>('consensus');
  const [iqrMult, setIqrMult] = useState<number>(1.5);
  const [zThresh, setZThresh] = useState<number>(3.0);
  const [madThresh, setMadThresh] = useState<number>(3.5);
  const [offset, setOffset] = useState<number>(0);

  const availableVars = SCOPE_DEFAULT_VARS[scope];

  const handleScopeChange = (nextScope: EdaScope) => {
    setScope(nextScope);
    setVariable(SCOPE_DEFAULT_VARS[nextScope][0]);
    setOffset(0);
  };

  const handleReset = () => {
    setScope('full_year_2024');
    setVariable('temperature_2m');
    setMethod('consensus');
    setIqrMult(1.5);
    setZThresh(3.0);
    setMadThresh(3.5);
    setOffset(0);
  };

  const anomState = useAsyncResource(
    (signal) =>
      urbanPulseApi.getEdaAnomalies(scope, variable, {
        method,
        iqrMultiplier: iqrMult,
        zThreshold: zThresh,
        madThreshold: madThresh,
        offset,
        limit: 20,
        signal,
      }),
    [scope, variable, method, iqrMult, zThresh, madThresh, offset],
  );

  const qualityState = useAsyncResource(
    (signal) => urbanPulseApi.getEdaQualityIntelligence(signal),
    [],
  );

  const hypScope: TemporalScope =
    scope === 'pilot_jan_2025' || scope === 'cams_jan_2025' ? scope : 'full_year_2024';
  const hypState = useAsyncResource(
    (signal) => urbanPulseApi.getEdaHypothesisTests(hypScope, signal),
    [hypScope],
  );

  const anomData = anomState.data;

  return (
    <div className="space-y-5">
      {/* Anomaly Controls */}
      <div className="bg-white border border-slate-200 rounded-lg p-3.5 flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1 min-w-[210px] flex-1 sm:flex-none">
          <label htmlFor="anom-scope" className="text-[11px] font-medium text-slate-600">
            Dataset Scope
          </label>
          <select
            id="anom-scope"
            value={scope}
            onChange={(e) => handleScopeChange(e.target.value as EdaScope)}
            className="h-8 px-2.5 rounded border border-slate-300 bg-white text-xs"
          >
            {(Object.keys(SCOPE_LABELS) as EdaScope[]).map((k) => (
              <option key={k} value={k}>
                {SCOPE_LABELS[k]}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-1 min-w-[155px]">
          <label htmlFor="anom-var" className="text-[11px] font-medium text-slate-600">
            Variable
          </label>
          <select
            id="anom-var"
            value={variable}
            onChange={(e) => {
              setVariable(e.target.value);
              setOffset(0);
            }}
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
          <label htmlFor="anom-method" className="text-[11px] font-medium text-slate-600">
            Filter
          </label>
          <select
            id="anom-method"
            value={method}
            onChange={(e) => {
              setMethod(e.target.value as MethodFilter);
              setOffset(0);
            }}
            className="h-8 px-2.5 rounded border border-slate-300 bg-white text-xs"
          >
            <option value="consensus">Consensus (≥2 methods)</option>
            <option value="all">All Flagged (≥1 method)</option>
            <option value="tukey_iqr">Tukey IQR</option>
            <option value="z_score">Standard Z-score</option>
            <option value="modified_z_mad">Modified Z-score (MAD)</option>
          </select>
        </div>

        <div className="flex flex-col gap-1 w-20">
          <label htmlFor="anom-iqr" className="text-[11px] font-medium text-slate-600">
            IQR k
          </label>
          <input
            id="anom-iqr"
            type="number"
            step="0.5"
            min="0.5"
            max="5"
            value={iqrMult}
            onChange={(e) => setIqrMult(Math.max(0.5, Number(e.target.value) || 1.5))}
            className="h-8 px-2 rounded border border-slate-300 bg-white text-xs font-mono"
          />
        </div>

        <div className="flex flex-col gap-1 w-20">
          <label htmlFor="anom-z" className="text-[11px] font-medium text-slate-600">
            |z|
          </label>
          <input
            id="anom-z"
            type="number"
            step="0.5"
            min="1"
            max="6"
            value={zThresh}
            onChange={(e) => setZThresh(Math.max(1, Number(e.target.value) || 3.0))}
            className="h-8 px-2 rounded border border-slate-300 bg-white text-xs font-mono"
          />
        </div>

        <div className="flex flex-col gap-1 w-20">
          <label htmlFor="anom-mad" className="text-[11px] font-medium text-slate-600">
            |M| MAD
          </label>
          <input
            id="anom-mad"
            type="number"
            step="0.5"
            min="1"
            max="6"
            value={madThresh}
            onChange={(e) => setMadThresh(Math.max(1, Number(e.target.value) || 3.5))}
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

      {/* Anomaly Detection Section */}
      {anomState.loading && !anomData && <LoadingPanel label="Running IQR, Z-score, and MAD anomaly detection…" />}
      {anomState.error && <ErrorPanel title="Anomaly Detection Error" message={anomState.error} />}

      {anomData && (
        <div className="space-y-4">
          <ProvenanceBar
            provenance={anomData.result.provenance}
            unit={anomData.result.unit}
            extra={`Consensus: ${anomData.result.consensus_flagged_count} (${anomData.result.consensus_flagged_pct}%) · Any method: ${anomData.result.any_method_flagged_count}`}
          />

          {/* Method Comparison Table + Temporal Distribution */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="flex items-center justify-between mb-3">
                <h3 className="text-xs font-semibold text-slate-800">
                  Detection Method Summary ({anomData.result.label})
                </h3>
                <span className="text-[11px] font-mono text-slate-500">
                  Applicable: {anomData.result.applicable_method_count}/3
                </span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-left text-[11px] text-slate-500">
                      <th className="py-1.5 pr-2">Method</th>
                      <th className="py-1.5 px-2">Rule</th>
                      <th className="py-1.5 px-2 text-right">Bounds</th>
                      <th className="py-1.5 pl-2 text-right">Flagged</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 font-mono">
                    {anomData.result.methods.map((m) => (
                      <tr key={m.method}>
                        <td className="py-1.5 pr-2 font-semibold text-slate-800">{m.method}</td>
                        <td className="py-1.5 px-2 text-slate-600">{m.threshold_description}</td>
                        <td className="py-1.5 px-2 text-right text-slate-600">
                          {m.applicable
                            ? `[${formatNumber(m.lower_bound, 2)}, ${formatNumber(m.upper_bound, 2)}]`
                            : 'Suppressed'}
                        </td>
                        <td className="py-1.5 pl-2 text-right">
                          {m.applicable ? `${m.flagged_count} (${m.flagged_pct}%)` : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <h3 className="text-xs font-semibold text-slate-800 mb-3">
                Temporal Distribution of Flagged Observations
              </h3>
              {anomData.result.temporal_distribution.length === 0 ? (
                <EmptyPanel
                  title="No Temporal Anomaly Buckets"
                  message="Either no observations were flagged or the selected scope is a static spatial layer."
                />
              ) : (
                <div className="h-44 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={anomData.result.temporal_distribution}
                      margin={{ top: 4, right: 10, left: 0, bottom: 8 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                      <XAxis dataKey="period" tick={{ fontSize: 10, fill: '#475569' }} />
                      <YAxis tick={{ fontSize: 10, fill: '#475569' }} width={34} />
                      <Tooltip />
                      <Bar dataKey="total_flagged" name="Any Method" fill="#94A3B8" radius={[2, 2, 0, 0]} />
                      <Bar dataKey="consensus_flagged" name="Consensus (≥2)" fill="#D97706" radius={[2, 2, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>
          </div>

          {/* Inspectable Anomalies Table */}
          <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-semibold text-slate-800">
                Flagged Records — <span className="text-amber-800">Statistical Anomaly (Inspect)</span>
              </h3>
              <div className="flex items-center gap-2 text-xs">
                <button
                  type="button"
                  disabled={offset === 0}
                  onClick={() => setOffset((p) => Math.max(0, p - 20))}
                  className="px-2.5 py-1 rounded border border-slate-300 disabled:opacity-40"
                >
                  Prev
                </button>
                <span className="font-mono text-[11px] text-slate-600">
                  {anomData.pagination.total === 0
                    ? '0 of 0'
                    : `${anomData.pagination.offset + 1}–${anomData.pagination.offset + anomData.pagination.returned} of ${anomData.pagination.total}`}
                </span>
                <button
                  type="button"
                  disabled={anomData.pagination.offset + anomData.pagination.returned >= anomData.pagination.total}
                  onClick={() => setOffset((p) => p + 20)}
                  className="px-2.5 py-1 rounded border border-slate-300 disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>

            {anomData.result.anomalies.length === 0 ? (
              <EmptyPanel
                title="No Matching Statistical Anomalies"
                message="No observations matched the active method filter and thresholds (or the variable is unavailable/degenerate)."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-left text-[11px] text-slate-500">
                      <th className="py-1.5 pr-2">Timestamp / Unit</th>
                      <th className="py-1.5 px-2 text-right">Observed</th>
                      <th className="py-1.5 px-2">Label</th>
                      <th className="py-1.5 px-2">Methods</th>
                      <th className="py-1.5 pl-2">Diagnostic Explanation</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {anomData.result.anomalies.map((rec) => (
                      <tr key={`${rec.record_index}-${rec.observed_value}`}>
                        <td className="py-1.5 pr-2 font-mono text-[11px] text-slate-700 whitespace-nowrap">
                          {rec.timestamp ?? (rec.spatial_id ? `Unit ${rec.spatial_id}` : `Row #${rec.record_index}`)}
                        </td>
                        <td className="py-1.5 px-2 text-right font-mono font-semibold whitespace-nowrap">
                          {formatNumber(rec.observed_value, 2)} {rec.unit ?? ''}
                        </td>
                        <td className="py-1.5 px-2 whitespace-nowrap">
                          <span className="inline-flex px-1.5 py-0.5 rounded border text-[10px] font-mono bg-amber-50 text-amber-900 border-amber-200">
                            {rec.label}
                          </span>
                        </td>
                        <td className="py-1.5 px-2 font-mono text-[11px] text-slate-600 whitespace-nowrap">
                          {rec.flagged_by_methods.join(', ')}
                        </td>
                        <td className="py-1.5 pl-2 text-slate-600 min-w-[260px]">{rec.explanation}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          <DiagnosticsList diagnostics={anomData.result.diagnostics} />
        </div>
      )}

      {/* Cross-Warehouse Data Quality Intelligence */}
      <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
            Cross-Warehouse Data Quality Intelligence
          </h3>
          {qualityState.data && (
            <span className="text-[11px] font-mono text-slate-500">
              {qualityState.data.available_count} Available · {qualityState.data.partially_available_count} Partial ·{' '}
              {qualityState.data.pending_credentials_count} Pending · {qualityState.data.unavailable_count} Unavailable
            </span>
          )}
        </div>

        {qualityState.loading && !qualityState.data && <LoadingPanel label="Auditing warehouse quality…" />}
        {qualityState.error && <ErrorPanel title="Quality Intelligence Error" message={qualityState.error} />}

        {qualityState.data && (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-left text-[11px] text-slate-500">
                  <th className="py-1.5 pr-2">Dataset</th>
                  <th className="py-1.5 px-2">Provenance</th>
                  <th className="py-1.5 px-2">Status</th>
                  <th className="py-1.5 px-2 text-right">Rows</th>
                  <th className="py-1.5 px-2 text-right">Dupes</th>
                  <th className="py-1.5 px-2 text-right">Completeness</th>
                  <th className="py-1.5 px-2 text-right">Quality Score</th>
                  <th className="py-1.5 pl-2">Unavailable / Near-Constant</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {qualityState.data.datasets.map((ds) => (
                  <tr key={ds.dataset_id}>
                    <td className="py-1.5 pr-2 font-mono text-slate-800 whitespace-nowrap">{ds.dataset_id}</td>
                    <td className="py-1.5 px-2">
                      <StatusBadge status={ds.data_type} />
                    </td>
                    <td className="py-1.5 px-2">
                      <StatusBadge status={ds.availability_status} />
                    </td>
                    <td className="py-1.5 px-2 text-right font-mono">{ds.row_count.toLocaleString()}</td>
                    <td className="py-1.5 px-2 text-right font-mono">
                      {ds.duplicate_row_count === null ? 'NULL' : ds.duplicate_row_count}
                    </td>
                    <td className="py-1.5 px-2 text-right font-mono">
                      {ds.overall_completeness_pct === null ? 'NULL' : `${ds.overall_completeness_pct}%`}
                    </td>
                    <td className="py-1.5 px-2 text-right font-mono font-semibold">
                      {ds.registry_quality_score === null ? 'NULL' : ds.registry_quality_score}
                    </td>
                    <td className="py-1.5 pl-2 font-mono text-[11px] text-slate-500">
                      {ds.unavailable_null_columns.length > 0
                        ? `NULL: ${ds.unavailable_null_columns.join(', ')}`
                        : ds.near_constant_columns.length > 0
                        ? `Near-const: ${ds.near_constant_columns.slice(0, 3).join(', ')}`
                        : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Exploratory Hypothesis Test Cards */}
      {hypState.data && (
        <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
            Exploratory Hypothesis Tests ({hypState.data.weather_scope})
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {hypState.data.tests.map((t) => (
              <div key={t.test_id} className="border border-slate-200 rounded-md p-3 space-y-1.5 bg-slate-50/50">
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <span className="text-xs font-semibold text-slate-800">{t.title}</span>
                  <StatusBadge status={t.provenance_data_type} />
                </div>
                <div className="text-[11px] text-slate-500">{t.test_name}</div>
                {t.supported ? (
                  <div className="text-xs font-mono text-slate-800">
                    Stat: <strong>{formatNumber(t.statistic, 3)}</strong> · p:{' '}
                    <strong>{formatNumber(t.p_value, 4)}</strong> · {t.effect_size_name}:{' '}
                    <strong>{formatNumber(t.effect_size, 3)}</strong>
                  </div>
                ) : (
                  <div className="text-xs text-amber-800 font-medium">Suppressed: {t.suppression_reason}</div>
                )}
                <p className="text-[11px] text-slate-600 leading-relaxed">{t.interpretation}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
