import { useEffect, useState } from 'react';
import { AlertCircle, ArrowRight, GitBranch, ShieldCheck } from 'lucide-react';
import { urbanPulseApi } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type { LineageItem, QualityResultItem } from '../types/api';

export function DataQualityLineage() {
  const [quality, setQuality] = useState<QualityResultItem[]>([]);
  const [lineage, setLineage] = useState<LineageItem[]>([]);
  const [runs, setRuns] = useState<Array<Record<string, unknown>>>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const [q, lin, r] = await Promise.all([
          urbanPulseApi.getWarehouseQuality(),
          urbanPulseApi.getWarehouseLineage(),
          urbanPulseApi.getIngestionRuns(20),
        ]);
        if (!active) return;
        setQuality(q.items);
        setLineage(lin.items);
        setRuns(r.items);
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'Unable to load quality & lineage data.');
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="flex flex-col gap-5">
      <div>
        <h2 className="text-lg font-semibold text-slate-900">Data Quality &amp; Lineage</h2>
        <p className="text-xs text-slate-500 mt-0.5">
          Unavailable datasets report NULL quality scores intentionally—never disguised as high completeness
        </p>
      </div>

      {error && (
        <div className="rounded-lg bg-white border border-red-200 p-3 flex items-center gap-2 text-sm text-red-700">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="h-60 rounded-lg bg-white border border-slate-200 animate-pulse" />
      ) : (
        <>
          <div className="bg-white rounded-lg border border-slate-200 overflow-x-auto">
            <div className="px-4 py-3 border-b border-slate-200 flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-slate-600" />
              <h3 className="text-sm font-semibold text-slate-900">Quality Results</h3>
            </div>
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-left text-slate-500 uppercase">
                  <th className="py-2 px-3 font-medium">Dataset</th>
                  <th className="py-2 px-3 font-medium">Status</th>
                  <th className="py-2 px-3 font-medium text-right">Completeness</th>
                  <th className="py-2 px-3 font-medium text-right">Validity</th>
                  <th className="py-2 px-3 font-medium text-right">Uniqueness</th>
                  <th className="py-2 px-3 font-medium text-right">Quality Score</th>
                  <th className="py-2 px-3 font-medium">Notes</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                {quality.map((q) => (
                  <tr key={q.dataset_id}>
                    <td className="py-2 px-3 font-medium text-slate-900">{q.dataset_id}</td>
                    <td className="py-2 px-3">
                      <StatusBadge status={q.availability_status} />
                    </td>
                    <td className="py-2 px-3 text-right text-slate-700">
                      {q.completeness_pct !== null ? `${q.completeness_pct.toFixed(1)}%` : 'NULL'}
                    </td>
                    <td className="py-2 px-3 text-right text-slate-700">
                      {q.validity_pct !== null ? `${q.validity_pct.toFixed(1)}%` : 'NULL'}
                    </td>
                    <td className="py-2 px-3 text-right text-slate-700">
                      {q.uniqueness_pct !== null ? `${q.uniqueness_pct.toFixed(1)}%` : 'NULL'}
                    </td>
                    <td className="py-2 px-3 text-right font-semibold text-slate-900">
                      {q.quality_score !== null ? `${q.quality_score.toFixed(1)}` : 'NULL'}
                    </td>
                    <td className="py-2 px-3 font-sans text-slate-600">{q.notes}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="bg-white rounded-lg border border-slate-200 p-4">
              <div className="flex items-center gap-2 mb-3">
                <GitBranch className="w-4 h-4 text-slate-600" />
                <h3 className="text-sm font-semibold text-slate-900">Dataset Lineage</h3>
              </div>
              <ul className="space-y-2.5 text-xs">
                {lineage.map((item) => (
                  <li key={item.target} className="p-2.5 rounded bg-slate-50 border border-slate-200">
                    <div className="font-mono font-semibold text-slate-900">{item.target}</div>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-slate-600">
                      {item.upstream.map((src, i) => (
                        <span key={src} className="inline-flex items-center gap-1">
                          {i > 0 && <ArrowRight className="w-3 h-3 text-slate-400" />}
                          <span className="font-mono text-[11px] bg-white border border-slate-200 px-1.5 py-0.5 rounded">
                            {src}
                          </span>
                        </span>
                      ))}
                    </div>
                  </li>
                ))}
              </ul>
            </div>

            <div className="bg-white rounded-lg border border-slate-200 p-4">
              <h3 className="text-sm font-semibold text-slate-900 mb-3">Ingestion History</h3>
              {runs.length === 0 ? (
                <p className="text-xs text-slate-500">No ingestion runs recorded yet.</p>
              ) : (
                <ul className="space-y-2 text-xs">
                  {runs.map((r, idx) => (
                    <li
                      key={`${String(r.run_id)}-${idx}`}
                      className="p-2.5 rounded bg-slate-50 border border-slate-200 flex items-center justify-between gap-2"
                    >
                      <div className="min-w-0">
                        <div className="font-mono font-medium text-slate-900 truncate">
                          {String(r.operation ?? '')} · {String(r.source ?? '')}
                        </div>
                        <div className="text-[11px] font-mono text-slate-500">
                          {String(r.started_at_utc ?? '')} · Retrieved {Number(r.records_retrieved ?? 0).toLocaleString()}
                        </div>
                      </div>
                      <StatusBadge status={String(r.status ?? 'unknown')} />
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
