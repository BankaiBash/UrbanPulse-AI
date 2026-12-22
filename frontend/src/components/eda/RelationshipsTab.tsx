import { useMemo, useState } from 'react';
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { urbanPulseApi } from '../../api/client';
import { useAsyncResource } from '../../hooks/useAsyncResource';
import type { EdaScope } from '../../types/eda';
import { correlationCellColor, formatNumber, toPcaScreeData } from '../../utils/edaTransforms';
import { StatusBadge } from '../StatusBadge';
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

export function RelationshipsTab() {
  const [scope, setScope] = useState<EdaScope>('pilot_jan_2025');
  const [xVar, setXVar] = useState<string>('temperature_2m');
  const [yVar, setYVar] = useState<string>('relative_humidity_2m');
  const [corrMethod, setCorrMethod] = useState<'pearson' | 'spearman'>('pearson');
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');

  const availableVars = SCOPE_DEFAULT_VARS[scope];
  const temporal = isTemporalScope(scope);

  const handleScopeChange = (nextScope: EdaScope) => {
    setScope(nextScope);
    const vars = SCOPE_DEFAULT_VARS[nextScope];
    setXVar(vars[0]);
    setYVar(vars[1] ?? vars[0]);
    setStartDate('');
    setEndDate('');
  };

  const handleReset = () => {
    setScope('pilot_jan_2025');
    setXVar('temperature_2m');
    setYVar('relative_humidity_2m');
    setCorrMethod('pearson');
    setStartDate('');
    setEndDate('');
  };

  const bivState = useAsyncResource(
    (signal) =>
      urbanPulseApi.getEdaBivariate(scope, xVar, yVar, {
        maxPoints: 500,
        startDate: temporal && startDate ? startDate : undefined,
        endDate: temporal && endDate ? endDate : undefined,
        signal,
      }),
    [scope, xVar, yVar, temporal ? startDate : '', temporal ? endDate : ''],
  );

  const multiState = useAsyncResource(
    (signal) =>
      urbanPulseApi.getEdaMultivariate(scope, {
        method: corrMethod,
        includeVif: true,
        includePca: true,
        maxScores: 200,
        signal,
      }),
    [scope, corrMethod],
  );

  const screeData = useMemo(
    () => toPcaScreeData(multiState.data?.pca ?? null),
    [multiState.data],
  );

  return (
    <div className="space-y-4">
      {/* Controls */}
      <div className="bg-white border border-slate-200 rounded-lg p-3.5 flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1 min-w-[210px] flex-1 sm:flex-none">
          <label htmlFor="rel-scope" className="text-[11px] font-medium text-slate-600">
            Dataset Scope
          </label>
          <select
            id="rel-scope"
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

        <div className="flex flex-col gap-1 min-w-[150px]">
          <label htmlFor="rel-x" className="text-[11px] font-medium text-slate-600">
            X Variable
          </label>
          <select
            id="rel-x"
            value={xVar}
            onChange={(e) => setXVar(e.target.value)}
            className="h-8 px-2.5 rounded border border-slate-300 bg-white text-xs font-mono"
          >
            {availableVars.map((v) => (
              <option key={v} value={v}>
                {v}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-1 min-w-[150px]">
          <label htmlFor="rel-y" className="text-[11px] font-medium text-slate-600">
            Y Variable
          </label>
          <select
            id="rel-y"
            value={yVar}
            onChange={(e) => setYVar(e.target.value)}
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
          <label htmlFor="rel-method" className="text-[11px] font-medium text-slate-600">
            Matrix Method
          </label>
          <select
            id="rel-method"
            value={corrMethod}
            onChange={(e) => setCorrMethod(e.target.value as 'pearson' | 'spearman')}
            className="h-8 px-2.5 rounded border border-slate-300 bg-white text-xs"
          >
            <option value="pearson">Pearson (Linear)</option>
            <option value="spearman">Spearman (Rank)</option>
          </select>
        </div>

        {temporal && (
          <>
            <div className="flex flex-col gap-1">
              <label htmlFor="rel-start" className="text-[11px] font-medium text-slate-600">
                Start Date
              </label>
              <input
                id="rel-start"
                type="date"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="h-8 px-2 rounded border border-slate-300 bg-white text-xs font-mono"
              />
            </div>
            <div className="flex flex-col gap-1">
              <label htmlFor="rel-end" className="text-[11px] font-medium text-slate-600">
                End Date
              </label>
              <input
                id="rel-end"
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

      {/* Bivariate Section */}
      {bivState.loading && !bivState.data && <LoadingPanel label="Computing bivariate correlations…" />}
      {bivState.error && <ErrorPanel title="Bivariate Analysis Error" message={bivState.error} />}

      {bivState.data && (
        <div className="space-y-3">
          <ProvenanceBar
            provenance={bivState.data.provenance}
            extra={`Valid pairs n = ${bivState.data.sample_size.toLocaleString()} · Dropped = ${bivState.data.dropped_missing_pairs.toLocaleString()}`}
          />

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <div className="lg:col-span-2 bg-white border border-slate-200 rounded-lg p-4">
              <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                <h3 className="text-xs font-semibold text-slate-800">
                  Scatter Plot: <span className="font-mono">{bivState.data.x_variable}</span> vs{' '}
                  <span className="font-mono">{bivState.data.y_variable}</span>
                </h3>
                <span className="text-[11px] font-mono text-slate-500">
                  Showing {bivState.data.scatter.displayed_pairs.toLocaleString()} of{' '}
                  {bivState.data.scatter.total_valid_pairs.toLocaleString()} pairs
                  {bivState.data.scatter.downsampled ? ' (deterministic stride)' : ''}
                </span>
              </div>
              {bivState.data.scatter.points.length === 0 ? (
                <EmptyPanel
                  title="No Valid Observation Pairs"
                  message="At least one variable is empty or completely NULL in the selected window."
                />
              ) : (
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <ScatterChart margin={{ top: 8, right: 12, bottom: 20, left: 4 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                      <XAxis
                        type="number"
                        dataKey="x"
                        name={bivState.data.x_variable}
                        tick={{ fontSize: 10, fill: '#475569' }}
                        label={{
                          value: bivState.data.x_unit
                            ? `${bivState.data.x_variable} (${bivState.data.x_unit})`
                            : bivState.data.x_variable,
                          position: 'insideBottom',
                          offset: -12,
                          fontSize: 10,
                          fill: '#64748B',
                        }}
                      />
                      <YAxis
                        type="number"
                        dataKey="y"
                        name={bivState.data.y_variable}
                        tick={{ fontSize: 10, fill: '#475569' }}
                        width={46}
                      />
                      <Tooltip cursor={{ strokeDasharray: '3 3' }} />
                      <Scatter data={bivState.data.scatter.points} fill="#0284C7" fillOpacity={0.55} />
                    </ScatterChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                Association Summary
              </h3>
              <dl className="space-y-2 text-xs">
                <div className="flex justify-between">
                  <dt className="text-slate-500">Pearson r</dt>
                  <dd className="font-mono font-semibold text-slate-900">
                    {formatNumber(bivState.data.pearson_r, 4)}
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-slate-500">95% Fisher-z CI</dt>
                  <dd className="font-mono text-slate-700">
                    [{formatNumber(bivState.data.pearson_ci_95_low, 3)},{' '}
                    {formatNumber(bivState.data.pearson_ci_95_high, 3)}]
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-slate-500">Spearman ρ</dt>
                  <dd className="font-mono font-semibold text-slate-900">
                    {formatNumber(bivState.data.spearman_rho, 4)}
                  </dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-slate-500">OLS Slope</dt>
                  <dd className="font-mono text-slate-700">{formatNumber(bivState.data.ols_slope, 4)}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-slate-500">Sample Size (n)</dt>
                  <dd className="font-mono text-slate-900">{bivState.data.sample_size.toLocaleString()}</dd>
                </div>
              </dl>
              <p className="text-xs text-slate-600 leading-relaxed pt-2 border-t border-slate-100">
                {bivState.data.interpretation}
              </p>
            </div>
          </div>

          <DiagnosticsList diagnostics={bivState.data.diagnostics} />
        </div>
      )}

      {/* Multivariate Section: Correlation Matrix + VIF + PCA */}
      {multiState.loading && !multiState.data && (
        <LoadingPanel label="Computing correlation matrix, VIF, and standardized PCA…" />
      )}
      {multiState.error && <ErrorPanel title="Multivariate Analysis Error" message={multiState.error} />}

      {multiState.data && (
        <div className="space-y-4">
          {/* Correlation Matrix Heatmap */}
          <div className="bg-white border border-slate-200 rounded-lg p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <h3 className="text-xs font-semibold text-slate-800">
                Pairwise Correlation Matrix ({multiState.data.correlation_matrix.method.toUpperCase()})
              </h3>
              <span className="text-[11px] text-slate-500">
                Association is non-causal · Circular & constant variables excluded explicitly
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-[11px] font-mono border-collapse">
                <thead>
                  <tr>
                    <th className="p-1.5 text-left text-slate-500 border-b border-slate-200">Variable</th>
                    {multiState.data.correlation_matrix.variables.map((col) => (
                      <th
                        key={col}
                        className="p-1.5 text-center text-slate-600 border-b border-slate-200 whitespace-nowrap"
                      >
                        {col}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {multiState.data.correlation_matrix.variables.map((rowVar, i) => (
                    <tr key={rowVar} className="border-b border-slate-100">
                      <td className="p-1.5 font-medium text-slate-700 whitespace-nowrap">{rowVar}</td>
                      {multiState.data!.correlation_matrix.matrix[i].map((val, j) => {
                        const nPair = multiState.data!.correlation_matrix.sample_counts[i]?.[j] ?? 0;
                        return (
                          <td
                            key={`${rowVar}-${j}`}
                            title={`${rowVar} vs ${multiState.data!.correlation_matrix.variables[j]}: ${formatNumber(val, 4)} (n=${nPair})`}
                            style={{ backgroundColor: correlationCellColor(val) }}
                            className="p-1.5 text-center text-slate-900 tabular-nums"
                          >
                            {val === null ? 'NULL' : val.toFixed(2)}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* VIF & PCA Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* VIF Table */}
            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="flex items-center justify-between mb-3">
                <h3 className="text-xs font-semibold text-slate-800">
                  Variance Inflation Factor (Multicollinearity)
                </h3>
                {multiState.data.vif && (
                  <span className="text-[11px] font-mono text-slate-500">
                    n = {multiState.data.vif.sample_size_used.toLocaleString()} (dropped:{' '}
                    {multiState.data.vif.rows_dropped_missing})
                  </span>
                )}
              </div>
              {!multiState.data.vif || multiState.data.vif.items.length === 0 ? (
                <EmptyPanel
                  title="VIF Unavailable"
                  message="Insufficient non-constant predictors or complete-case observations."
                />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 text-left text-[11px] text-slate-500">
                        <th className="py-1.5 pr-2">Predictor</th>
                        <th className="py-1.5 px-2 text-right">VIF</th>
                        <th className="py-1.5 pl-2">Severity</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {multiState.data.vif.items.map((item) => (
                        <tr key={item.variable}>
                          <td className="py-1.5 pr-2 font-mono text-slate-800">{item.variable}</td>
                          <td className="py-1.5 px-2 text-right font-mono tabular-nums">
                            {item.vif === null ? '∞ (Exact)' : formatNumber(item.vif, 2)}
                          </td>
                          <td className="py-1.5 pl-2">
                            <StatusBadge status={item.severity} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* PCA Scree Plot */}
            <div className="bg-white border border-slate-200 rounded-lg p-4">
              <div className="flex items-center justify-between mb-3">
                <h3 className="text-xs font-semibold text-slate-800">
                  Standardized PCA Explained Variance
                </h3>
                {multiState.data.pca && (
                  <span className="text-[11px] font-mono text-slate-500">
                    {multiState.data.pca.n_components} PCs · n ={' '}
                    {multiState.data.pca.sample_size_used.toLocaleString()} (dropped:{' '}
                    {multiState.data.pca.rows_dropped_missing})
                  </span>
                )}
              </div>
              {screeData.length === 0 ? (
                <EmptyPanel
                  title="PCA Not Applicable"
                  message="Insufficient complete-case rows or eligible non-constant numeric variables."
                />
              ) : (
                <div className="h-60 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart data={screeData} margin={{ top: 6, right: 12, bottom: 8, left: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                      <XAxis dataKey="component" tick={{ fontSize: 10, fill: '#475569' }} />
                      <YAxis
                        domain={[0, 100]}
                        tick={{ fontSize: 10, fill: '#475569' }}
                        unit="%"
                        width={42}
                      />
                      <Tooltip formatter={(val, name) => [`${val}%`, String(name)]} />
                      <Bar dataKey="explainedPct" name="Individual Var %" fill="#0284C7" radius={[2, 2, 0, 0]} />
                      <Line
                        type="monotone"
                        dataKey="cumulativePct"
                        name="Cumulative Var %"
                        stroke="#0F172A"
                        strokeWidth={2}
                        dot={{ r: 3 }}
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>
          </div>

          <DiagnosticsList
            diagnostics={[
              ...multiState.data.correlation_matrix.diagnostics,
              ...(multiState.data.vif?.diagnostics ?? []),
              ...(multiState.data.pca?.diagnostics ?? []),
            ]}
          />
        </div>
      )}
    </div>
  );
}
