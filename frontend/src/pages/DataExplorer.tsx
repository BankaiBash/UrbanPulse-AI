import { useEffect, useState } from 'react';
import { AlertCircle, Search } from 'lucide-react';
import { urbanPulseApi } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type { WarehouseDataset } from '../types/api';

const STATUS_OPTIONS = ['ALL', 'AVAILABLE', 'PARTIALLY_AVAILABLE', 'PENDING_CREDENTIALS', 'UNAVAILABLE'];
const PAGE_SIZE = 6;

export function DataExplorer() {
  const [datasets, setDatasets] = useState<WarehouseDataset[]>([]);
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [query, setQuery] = useState('');
  const [pageIdx, setPageIdx] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const res = await urbanPulseApi.getWarehouseDatasets(
          statusFilter === 'ALL' ? undefined : statusFilter,
          controller.signal,
        );
        setDatasets(res.items);
        setPageIdx(0);
      } catch (err) {
        if ((err as Error)?.name !== 'AbortError') {
          setError(err instanceof Error ? err.message : 'Unable to load dataset registry.');
        }
      } finally {
        setLoading(false);
      }
    }
    void load();
    return () => controller.abort();
  }, [statusFilter]);

  const filtered = datasets.filter(
    (d) =>
      d.dataset_id.toLowerCase().includes(query.toLowerCase()) ||
      d.dataset_name.toLowerCase().includes(query.toLowerCase()) ||
      d.source.toLowerCase().includes(query.toLowerCase()),
  );

  const pageCount = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(pageIdx, pageCount - 1);
  const pageItems = filtered.slice(safePage * PAGE_SIZE, (safePage + 1) * PAGE_SIZE);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Data Explorer</h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Central DuckDB dataset registry with availability, record counts, CRS, and provenance
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2" />
            <input
              type="text"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setPageIdx(0);
              }}
              placeholder="Filter datasets…"
              aria-label="Filter datasets"
              className="pl-8 pr-3 py-1.5 rounded border border-slate-200 bg-white text-slate-800"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter by availability status"
            className="px-3 py-1.5 rounded border border-slate-200 bg-white text-slate-800"
          >
            {STATUS_OPTIONS.map((opt) => (
              <option key={opt} value={opt}>
                {opt}
              </option>
            ))}
          </select>
        </div>
      </div>

      {error && (
        <div className="rounded-lg bg-white border border-red-200 p-3 flex items-center gap-2 text-sm text-red-700">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <div className="bg-white rounded-lg border border-slate-200 overflow-hidden">
        <div className="overflow-x-auto">
          {loading ? (
            <div className="h-48 bg-slate-50 animate-pulse" />
          ) : (
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-left text-slate-500 uppercase">
                  <th className="py-2.5 px-3 font-medium">Dataset ID</th>
                  <th className="py-2.5 px-3 font-medium">Availability</th>
                  <th className="py-2.5 px-3 font-medium text-right">Records</th>
                  <th className="py-2.5 px-3 font-medium">Source</th>
                  <th className="py-2.5 px-3 font-medium">Coverage</th>
                  <th className="py-2.5 px-3 font-medium">CRS</th>
                  <th className="py-2.5 px-3 font-medium">Provenance</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {pageItems.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="py-8 text-center text-slate-500">
                      No datasets match the current filter.
                    </td>
                  </tr>
                ) : (
                  pageItems.map((ds) => (
                    <tr key={ds.dataset_id} className="hover:bg-slate-50">
                      <td className="py-2.5 px-3 font-mono font-medium text-slate-900">
                        <div>{ds.dataset_id}</div>
                        <div className="font-sans text-[11px] text-slate-500 font-normal">
                          {ds.dataset_name}
                        </div>
                      </td>
                      <td className="py-2.5 px-3">
                        <StatusBadge status={ds.availability_status} />
                      </td>
                      <td className="py-2.5 px-3 font-mono tabular-nums text-right text-slate-800">
                        {ds.record_count.toLocaleString()}
                      </td>
                      <td className="py-2.5 px-3 text-slate-700">{ds.source}</td>
                      <td className="py-2.5 px-3 text-slate-600">
                        {ds.temporal_coverage ?? ds.geographic_coverage ?? '—'}
                      </td>
                      <td className="py-2.5 px-3 font-mono text-slate-600">{ds.crs ?? '—'}</td>
                      <td className="py-2.5 px-3 font-mono text-slate-600">{ds.provenance}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          )}
        </div>

        <div className="px-4 py-2.5 bg-slate-50 border-t border-slate-200 flex items-center justify-between text-xs font-mono text-slate-600">
          <span>
            Showing {filtered.length === 0 ? 0 : safePage * PAGE_SIZE + 1}–
            {Math.min((safePage + 1) * PAGE_SIZE, filtered.length)} of {filtered.length} dataset(s)
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={safePage === 0}
              onClick={() => setPageIdx((p) => Math.max(0, p - 1))}
              className="px-2.5 py-1 rounded border border-slate-200 bg-white disabled:opacity-40"
            >
              Prev
            </button>
            <span>
              Page {safePage + 1} / {pageCount}
            </span>
            <button
              type="button"
              disabled={safePage >= pageCount - 1}
              onClick={() => setPageIdx((p) => Math.min(pageCount - 1, p + 1))}
              className="px-2.5 py-1 rounded border border-slate-200 bg-white disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
