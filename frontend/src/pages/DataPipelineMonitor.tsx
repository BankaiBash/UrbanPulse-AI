import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  Download,
  ExternalLink,
  FileJson,
  FileSpreadsheet,
  MapPin,
  Play,
  RefreshCw,
  ShieldCheck,
  Upload,
} from 'lucide-react';
import {
  fetchDatasets,
  fetchPreview,
  fetchQualityReport,
  getReportDownloadUrl,
  runPipelineApi,
  uploadDatasetFile,
} from '../api/pipelineApi';
import { CoordinateMapPreview } from '../components/CoordinateMapPreview';
import { ProvenanceBadge } from '../components/ProvenanceBadge';
import type { DatasetSummary, PreviewResponse, QualityReport } from '../types/pipeline';

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function DataPipelineMonitor() {
  const [datasets, setDatasets] = useState<DatasetSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string>('');
  const [report, setReport] = useState<QualityReport | null>(null);
  const [previewStage, setPreviewStage] = useState<'raw' | 'processed'>('processed');
  const [preview, setPreview] = useState<PreviewResponse | null>(null);
  const [previewOffset, setPreviewOffset] = useState(0);
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [loadingList, setLoadingList] = useState(true);
  const [loadingReport, setLoadingReport] = useState(false);
  const [executing, setExecuting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const selectedDataset = datasets.find((d) => d.dataset_id === selectedId) ?? null;

  const loadDatasetList = useCallback(async (preserveSelection = true) => {
    setLoadingList(true);
    setError(null);
    try {
      const list = await fetchDatasets();
      setDatasets(list);
      if (list.length > 0 && (!preserveSelection || !selectedId)) {
        const preferred = list.find((d) => d.has_processed_report) ?? list[0];
        setSelectedId(preferred.dataset_id);
        setStartDate(preferred.default_start_date);
        setEndDate(preferred.default_end_date);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load datasets from API.');
    } finally {
      setLoadingList(false);
    }
  }, [selectedId]);

  const loadReportAndPreview = useCallback(
    async (datasetId: string, stage: 'raw' | 'processed', offset: number) => {
      if (!datasetId) return;
      setLoadingReport(true);
      setError(null);
      try {
        const [rep, prev] = await Promise.all([
          fetchQualityReport(datasetId),
          fetchPreview(datasetId, stage, offset, 12),
        ]);
        setReport(rep);
        setPreview(prev);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load quality report.');
      } finally {
        setLoadingReport(false);
      }
    },
    [],
  );

  useEffect(() => {
    void loadDatasetList(false);
  }, []);

  useEffect(() => {
    if (!selectedId) return;
    const ds = datasets.find((d) => d.dataset_id === selectedId);
    if (ds) {
      setStartDate(ds.default_start_date);
      setEndDate(ds.default_end_date);
    }
    setPreviewOffset(0);
    void loadReportAndPreview(selectedId, previewStage, 0);
  }, [selectedId]);

  const handleStageChange = async (stage: 'raw' | 'processed') => {
    setPreviewStage(stage);
    setPreviewOffset(0);
    if (!selectedId) return;
    try {
      const prev = await fetchPreview(selectedId, stage, 0, 12);
      setPreview(prev);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to switch preview stage.');
    }
  };

  const handlePageChange = async (nextOffset: number) => {
    if (!selectedId || nextOffset < 0) return;
    setPreviewOffset(nextOffset);
    try {
      const prev = await fetchPreview(selectedId, previewStage, nextOffset, 12);
      setPreview(prev);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load preview page.');
    }
  };

  const handleRun = async (fetchLive: boolean) => {
    if (!selectedId) return;
    setExecuting(true);
    setError(null);
    try {
      const result = await runPipelineApi(selectedId, {
        fetch_live: fetchLive,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
      });
      setReport(result);
      setPreviewOffset(0);
      const [updatedList, prev] = await Promise.all([
        fetchDatasets(),
        fetchPreview(selectedId, previewStage, 0, 12),
      ]);
      setDatasets(updatedList);
      setPreview(prev);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Pipeline execution failed.');
    } finally {
      setExecuting(false);
    }
  };

  const handleUpload = async (file: File) => {
    if (!selectedId) return;
    setExecuting(true);
    setError(null);
    try {
      const result = await uploadDatasetFile(selectedId, file);
      setReport(result);
      setPreviewOffset(0);
      const [updatedList, prev] = await Promise.all([
        fetchDatasets(),
        fetchPreview(selectedId, previewStage, 0, 12),
      ]);
      setDatasets(updatedList);
      setPreview(prev);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'File upload failed.');
    } finally {
      setExecuting(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const scoreColor = (score: number) => {
    if (score >= 90) return 'text-[#34D399]';
    if (score >= 75) return 'text-[#22D3EE]';
    if (score >= 60) return 'text-[#F59E0B]';
    return 'text-[#EF4444]';
  };

  return (
    <div className="flex flex-col gap-4 p-4 lg:p-5 max-w-[1600px] mx-auto w-full">
      {/* Error Alert Banner */}
      {error && (
        <div className="flex items-start justify-between gap-3 px-4 py-3 rounded-[6px] bg-surface border border-borderSubtle border-l-[3px] border-l-[#EF4444]">
          <div className="flex items-start gap-2.5 text-[13px] text-[#E6EDF5]">
            <AlertTriangle className="w-4 h-4 text-[#EF4444] shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold text-[#F87171]">Pipeline Operation Error</div>
              <div className="text-[#94A3B8] mt-0.5">{error}</div>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setError(null)}
            className="text-[11px] font-mono text-[#94A3B8] hover:text-[#E6EDF5]"
          >
            DISMISS
          </button>
        </div>
      )}

      {/* Top Row: Dataset Selector & Execution Controls */}
      <section className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <div className="xl:col-span-5 bg-surface border border-borderSubtle rounded-[6px] p-4 flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <h2 className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#94A3B8]">
              Dataset Selection
            </h2>
            <button
              type="button"
              onClick={() => void loadDatasetList(true)}
              className="inline-flex items-center gap-1 text-[11px] text-[#94A3B8] hover:text-[#E6EDF5]"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loadingList ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </div>

          <div className="flex flex-col gap-2">
            {loadingList && datasets.length === 0 ? (
              <div className="h-24 rounded-[4px] bg-elevated animate-pulse" />
            ) : (
              datasets.map((ds) => {
                const active = ds.dataset_id === selectedId;
                return (
                  <button
                    key={ds.dataset_id}
                    type="button"
                    onClick={() => setSelectedId(ds.dataset_id)}
                    className={`w-full text-left p-3 rounded-[5px] border transition-colors ${
                      active
                        ? 'bg-elevated border-accent'
                        : 'bg-inset border-borderSubtle hover:border-borderStrong'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[13px] font-semibold text-[#E6EDF5] truncate">
                        {ds.display_name}
                      </span>
                      <ProvenanceBadge type={ds.data_type} />
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] font-mono text-[#94A3B8]">
                      <span>{ds.module}</span>
                      <span>·</span>
                      <span>
                        {ds.has_processed_report && ds.quality_score != null
                          ? `Score ${ds.quality_score}/100 (${ds.quality_grade})`
                          : ds.has_raw_data
                          ? 'Raw ready'
                          : 'Not ingested'}
                      </span>
                      {ds.ingestion_mode === 'api_key_required' && !ds.api_key_configured && (
                        <span className="text-[#F59E0B]">API key unset</span>
                      )}
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* Dataset Overview & Real Execution Controls */}
        <div className="xl:col-span-7 bg-surface border border-borderSubtle rounded-[6px] p-4 flex flex-col justify-between gap-4">
          {selectedDataset ? (
            <>
              <div className="flex flex-col gap-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Database className="w-4 h-4 text-cyan" />
                    <h2 className="text-[14px] font-semibold text-[#E6EDF5]">
                      {selectedDataset.display_name}
                    </h2>
                  </div>
                  <div className="flex items-center gap-2">
                    <ProvenanceBadge type={selectedDataset.data_type} />
                    <a
                      href={selectedDataset.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[4px] border border-borderSubtle text-[11px] text-[#94A3B8] hover:text-[#E6EDF5] hover:border-borderStrong"
                    >
                      Source <ExternalLink className="w-3 h-3" />
                    </a>
                  </div>
                </div>
                <p className="text-[13px] text-[#94A3B8] leading-relaxed">
                  {selectedDataset.description}
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1 text-[11px]">
                  <div className="px-2.5 py-2 rounded-[4px] bg-inset border border-borderSubtle">
                    <div className="text-[#64748B] uppercase tracking-[0.04em]">Source</div>
                    <div className="text-[#E6EDF5] mt-0.5 truncate">{selectedDataset.source_name}</div>
                  </div>
                  <div className="px-2.5 py-2 rounded-[4px] bg-inset border border-borderSubtle">
                    <div className="text-[#64748B] uppercase tracking-[0.04em]">Resolution</div>
                    <div className="text-[#E6EDF5] mt-0.5 truncate">
                      {selectedDataset.temporal_resolution}
                    </div>
                  </div>
                  <div className="px-2.5 py-2 rounded-[4px] bg-inset border border-borderSubtle">
                    <div className="text-[#64748B] uppercase tracking-[0.04em]">License</div>
                    <div className="text-[#E6EDF5] mt-0.5 truncate">{selectedDataset.license}</div>
                  </div>
                </div>
                {selectedDataset.caveats && (
                  <div className="px-3 py-2 rounded-[4px] bg-[#F59E0B]/10 border border-[#D97706]/40 text-[12px] text-[#FCD34D]">
                    {selectedDataset.caveats}
                  </div>
                )}
              </div>

              {/* Execution Controls */}
              <div className="pt-3 border-t border-borderSubtle flex flex-wrap items-end justify-between gap-3">
                <div className="flex flex-wrap items-end gap-2">
                  <label className="flex flex-col gap-1 text-[11px] text-[#94A3B8]">
                    Start Date
                    <input
                      type="date"
                      value={startDate}
                      onChange={(e) => setStartDate(e.target.value)}
                      className="px-2.5 py-1.5 rounded-[4px] bg-inset border border-borderSubtle text-[12px] font-mono text-[#E6EDF5] focus:outline-none focus:border-accent"
                    />
                  </label>
                  <label className="flex flex-col gap-1 text-[11px] text-[#94A3B8]">
                    End Date
                    <input
                      type="date"
                      value={endDate}
                      onChange={(e) => setEndDate(e.target.value)}
                      className="px-2.5 py-1.5 rounded-[4px] bg-inset border border-borderSubtle text-[12px] font-mono text-[#E6EDF5] focus:outline-none focus:border-accent"
                    />
                  </label>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".csv,.json"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) void handleUpload(f);
                    }}
                  />
                  <button
                    type="button"
                    disabled={executing}
                    onClick={() => fileInputRef.current?.click()}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[4px] bg-elevated border border-borderStrong text-[12px] font-medium text-[#E6EDF5] hover:border-accent disabled:opacity-50"
                  >
                    <Upload className="w-3.5 h-3.5" />
                    Upload CSV/JSON
                  </button>
                  <button
                    type="button"
                    disabled={executing || !selectedDataset.has_raw_data}
                    onClick={() => void handleRun(false)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-[4px] bg-elevated border border-borderStrong text-[12px] font-medium text-[#E6EDF5] hover:border-cyan disabled:opacity-40"
                    title="Re-run validation & Parquet build on preserved raw file"
                  >
                    <Play className="w-3.5 h-3.5 text-cyan" />
                    Re-run Pipeline
                  </button>
                  <button
                    type="button"
                    disabled={executing}
                    onClick={() => void handleRun(true)}
                    className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-[4px] bg-accent hover:bg-[#60A5FA] text-[12px] font-semibold text-white disabled:opacity-50"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${executing ? 'animate-spin' : ''}`} />
                    {executing ? 'Executing…' : 'Fetch & Process'}
                  </button>
                </div>
              </div>
            </>
          ) : (
            <div className="text-[13px] text-[#94A3B8]">Select a dataset to inspect.</div>
          )}
        </div>
      </section>

      {/* Empty State when dataset has not been processed yet */}
      {!loadingReport && !report && selectedDataset && (
        <div className="bg-surface border border-borderSubtle rounded-[6px] p-10 text-center flex flex-col items-center gap-3">
          <Database className="w-8 h-8 text-[#64748B]" />
          <h3 className="text-[14px] font-semibold text-[#E6EDF5]">
            No quality report generated yet for {selectedDataset.display_name}
          </h3>
          <p className="text-[13px] text-[#94A3B8] max-w-xl">
            UrbanPulse AI never displays placeholder metrics. Click{' '}
            <strong className="text-[#E6EDF5]">Fetch &amp; Process</strong> to retrieve real data
            from the source API, or upload a genuine CSV/JSON export to execute the validation and
            Parquet pipeline.
          </p>
        </div>
      )}

      {/* Main Real Report Content */}
      {report && (
        <>
          {/* KPI Strip */}
          <section className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-5 gap-3">
            <div className="bg-surface border border-borderSubtle rounded-[6px] p-3.5">
              <div className="text-[11px] uppercase tracking-[0.05em] text-[#94A3B8]">
                Raw Records
              </div>
              <div className="mt-1 font-mono text-[22px] font-semibold tabular-nums text-[#E6EDF5]">
                {report.comparison.before.row_count.toLocaleString()}
              </div>
              <div className="mt-0.5 text-[11px] font-mono text-[#64748B]">
                {report.comparison.before.column_count} cols · {report.comparison.before.format}
              </div>
            </div>

            <div className="bg-surface border border-borderSubtle rounded-[6px] p-3.5">
              <div className="text-[11px] uppercase tracking-[0.05em] text-[#94A3B8]">
                Clean Records
              </div>
              <div className="mt-1 font-mono text-[22px] font-semibold tabular-nums text-cyan">
                {report.comparison.after.row_count.toLocaleString()}
              </div>
              <div className="mt-0.5 text-[11px] font-mono text-[#64748B]">
                {report.comparison.after.column_count} cols · PARQUET
              </div>
            </div>

            <div className="bg-surface border border-borderSubtle rounded-[6px] p-3.5">
              <div className="text-[11px] uppercase tracking-[0.05em] text-[#94A3B8]">
                Missing Cells
              </div>
              <div className="mt-1 font-mono text-[22px] font-semibold tabular-nums text-[#E6EDF5]">
                {report.missing_values.overall_missing_pct.toFixed(2)}%
              </div>
              <div className="mt-0.5 text-[11px] font-mono text-[#64748B]">
                {report.missing_values.total_missing_cells.toLocaleString()} /{' '}
                {report.missing_values.total_cells.toLocaleString()} cells
              </div>
            </div>

            <div className="bg-surface border border-borderSubtle rounded-[6px] p-3.5">
              <div className="text-[11px] uppercase tracking-[0.05em] text-[#94A3B8]">
                Key Duplicates
              </div>
              <div className="mt-1 font-mono text-[22px] font-semibold tabular-nums text-[#E6EDF5]">
                {report.duplicates.key_duplicate_rows.toLocaleString()}
              </div>
              <div className="mt-0.5 text-[11px] font-mono text-[#64748B]">
                {report.duplicates.key_duplicate_pct.toFixed(2)}% · Flagged:{' '}
                {report.outliers.flagged_rows}
              </div>
            </div>

            <div className="bg-surface border border-borderSubtle rounded-[6px] p-3.5 col-span-2 md:col-span-1">
              <div className="flex items-center justify-between text-[11px] uppercase tracking-[0.05em] text-[#94A3B8]">
                <span>Quality Score</span>
                <span className="font-mono text-[#E6EDF5]">
                  Grade {report.quality_score.grade}
                </span>
              </div>
              <div
                className={`mt-1 font-mono text-[22px] font-semibold tabular-nums ${scoreColor(
                  report.quality_score.overall_score,
                )}`}
              >
                {report.quality_score.overall_score.toFixed(1)}
                <span className="text-[13px] text-[#64748B] font-normal"> / 100</span>
              </div>
              <div className="mt-0.5 text-[11px] text-[#94A3B8]">
                {report.quality_score.label}
              </div>
            </div>
          </section>

          {/* Pipeline Execution Steps + Quality Score Breakdown */}
          <section className="grid grid-cols-1 xl:grid-cols-12 gap-4">
            {/* Real Step Execution Trace */}
            <div className="xl:col-span-7 bg-surface border border-borderSubtle rounded-[6px] p-4 flex flex-col gap-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-[12px] font-semibold uppercase tracking-[0.05em] text-[#94A3B8]">
                  Pipeline Execution Trace
                </h3>
                <div className="flex items-center gap-3 font-mono text-[11px] text-[#64748B]">
                  <span>Total: {report.run_metadata.total_duration_ms.toFixed(1)} ms</span>
                  <a
                    href={getReportDownloadUrl(report.dataset.dataset_id, 'json')}
                    className="inline-flex items-center gap-1 text-[#94A3B8] hover:text-cyan"
                  >
                    <FileJson className="w-3.5 h-3.5" /> JSON
                  </a>
                  <a
                    href={getReportDownloadUrl(report.dataset.dataset_id, 'csv')}
                    className="inline-flex items-center gap-1 text-[#94A3B8] hover:text-cyan"
                  >
                    <FileSpreadsheet className="w-3.5 h-3.5" /> CSV
                  </a>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {report.steps.map((st, idx) => (
                  <div
                    key={`${st.step}-${idx}`}
                    className="px-3 py-2.5 rounded-[4px] bg-inset border border-borderSubtle flex items-start gap-2.5"
                  >
                    {st.status === 'completed' ? (
                      <CheckCircle2 className="w-4 h-4 text-[#10B981] shrink-0 mt-0.5" />
                    ) : (
                      <AlertTriangle className="w-4 h-4 text-[#F59E0B] shrink-0 mt-0.5" />
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[11px] font-semibold text-[#E6EDF5] truncate">
                          {idx + 1}. {st.step}
                        </span>
                        <span className="font-mono text-[10px] text-[#64748B] shrink-0">
                          {st.duration_ms.toFixed(1)} ms
                        </span>
                      </div>
                      <div className="mt-0.5 text-[11px] text-[#94A3B8] leading-snug">
                        {st.detail}
                      </div>
                    </div>
                  </div>
                ))}
              </div>

              {/* Lineage Strip */}
              <div className="pt-2 border-t border-borderSubtle grid grid-cols-1 sm:grid-cols-2 gap-2 font-mono text-[11px]">
                <div className="px-2.5 py-1.5 rounded-[4px] bg-inset border border-borderSubtle truncate">
                  <span className="text-[#64748B]">RAW: </span>
                  <span className="text-[#E6EDF5]">{report.run_metadata.raw_file}</span>
                  <span className="text-[#64748B]">
                    {' '}
                    ({formatBytes(report.run_metadata.raw_file_bytes)})
                  </span>
                </div>
                <div className="px-2.5 py-1.5 rounded-[4px] bg-inset border border-borderSubtle truncate">
                  <span className="text-[#64748B]">PARQUET: </span>
                  <span className="text-cyan">{report.run_metadata.processed_parquet}</span>
                  <span className="text-[#64748B]">
                    {' '}
                    ({formatBytes(report.run_metadata.processed_parquet_bytes)})
                  </span>
                </div>
              </div>
              <div className="font-mono text-[10px] text-[#64748B] truncate">
                SHA-256: {report.run_metadata.raw_sha256} &nbsp;·&nbsp; DuckDB view:{' '}
                <span className="text-[#94A3B8]">{report.run_metadata.duckdb_view}</span>
              </div>
            </div>

            {/* Documented Quality Score Formula */}
            <div className="xl:col-span-5 bg-surface border border-borderSubtle rounded-[6px] p-4 flex flex-col gap-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <ShieldCheck className="w-4 h-4 text-[#10B981]" />
                  <h3 className="text-[12px] font-semibold uppercase tracking-[0.05em] text-[#94A3B8]">
                    Quality Score Breakdown
                  </h3>
                </div>
                <span className="font-mono text-[12px] font-semibold text-[#E6EDF5]">
                  {report.quality_score.overall_score}/100
                </span>
              </div>

              <div className="px-2.5 py-2 rounded-[4px] bg-inset border border-borderSubtle font-mono text-[10px] text-[#94A3B8] leading-relaxed">
                {report.quality_score.formula}
              </div>

              <div className="flex flex-col gap-2.5">
                {report.quality_score.components.map((comp) => (
                  <div key={comp.name} className="flex flex-col gap-1">
                    <div className="flex items-center justify-between text-[12px]">
                      <span className="text-[#E6EDF5]">
                        {comp.name}{' '}
                        <span className="font-mono text-[10px] text-[#64748B]">
                          ({comp.weight_pct}%)
                        </span>
                      </span>
                      <span className="font-mono tabular-nums text-[#E6EDF5]">
                        {comp.score.toFixed(1)}
                      </span>
                    </div>
                    <div className="w-full h-1.5 rounded-full bg-inset overflow-hidden">
                      <div
                        className="h-full rounded-full transition-all"
                        style={{
                          width: `${Math.max(0, Math.min(100, comp.score))}%`,
                          backgroundColor:
                            comp.score >= 90
                              ? '#10B981'
                              : comp.score >= 75
                              ? '#22D3EE'
                              : '#F59E0B',
                        }}
                      />
                    </div>
                    <div className="text-[11px] text-[#64748B]">{comp.detail}</div>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* Before vs After + Coordinate Map Preview */}
          <section className="grid grid-cols-1 xl:grid-cols-12 gap-4">
            <div className="xl:col-span-6 bg-surface border border-borderSubtle rounded-[6px] p-4 flex flex-col gap-3">
              <h3 className="text-[12px] font-semibold uppercase tracking-[0.05em] text-[#94A3B8]">
                Before vs. After Transformation
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-[12px] border-collapse">
                  <thead>
                    <tr className="border-b border-borderSubtle text-left text-[11px] uppercase text-[#64748B]">
                      <th className="py-2 pr-3 font-medium">Metric</th>
                      <th className="py-2 px-3 font-medium">Raw Input</th>
                      <th className="py-2 pl-3 font-medium">Processed Output</th>
                    </tr>
                  </thead>
                  <tbody className="font-mono tabular-nums">
                    <tr className="border-b border-borderSubtle/60">
                      <td className="py-2 pr-3 font-sans text-[#94A3B8]">Row Count</td>
                      <td className="py-2 px-3 text-[#E6EDF5]">
                        {report.comparison.before.row_count.toLocaleString()}
                      </td>
                      <td className="py-2 pl-3 text-cyan">
                        {report.comparison.after.row_count.toLocaleString()}
                      </td>
                    </tr>
                    <tr className="border-b border-borderSubtle/60">
                      <td className="py-2 pr-3 font-sans text-[#94A3B8]">Column Count</td>
                      <td className="py-2 px-3 text-[#E6EDF5]">
                        {report.comparison.before.column_count}
                      </td>
                      <td className="py-2 pl-3 text-cyan">
                        {report.comparison.after.column_count}
                      </td>
                    </tr>
                    <tr className="border-b border-borderSubtle/60">
                      <td className="py-2 pr-3 font-sans text-[#94A3B8]">Key Duplicate Rows</td>
                      <td className="py-2 px-3 text-[#E6EDF5]">
                        {report.comparison.before.duplicate_rows}
                      </td>
                      <td className="py-2 pl-3 text-[#34D399]">
                        {report.comparison.after.duplicate_rows}
                      </td>
                    </tr>
                    <tr className="border-b border-borderSubtle/60">
                      <td className="py-2 pr-3 font-sans text-[#94A3B8]">Missing Cells</td>
                      <td className="py-2 px-3 text-[#E6EDF5]">
                        {report.comparison.before.missing_cells.toLocaleString()} (
                        {report.comparison.before.missing_pct}%)
                      </td>
                      <td className="py-2 pl-3 text-[#E6EDF5]">
                        {report.comparison.after.missing_cells.toLocaleString()} (
                        {report.comparison.after.missing_pct}%)
                      </td>
                    </tr>
                    <tr className="border-b border-borderSubtle/60">
                      <td className="py-2 pr-3 font-sans text-[#94A3B8]">Flagged Anomalies</td>
                      <td className="py-2 px-3 text-[#64748B]">Unchecked</td>
                      <td className="py-2 pl-3 text-[#F59E0B]">
                        {report.comparison.after.flagged_rows.toLocaleString()} flagged (kept)
                      </td>
                    </tr>
                    <tr>
                      <td className="py-2 pr-3 font-sans text-[#94A3B8]">Storage Format</td>
                      <td className="py-2 px-3 text-[#E6EDF5]">
                        {report.comparison.before.format}
                      </td>
                      <td className="py-2 pl-3 text-cyan">{report.comparison.after.format}</td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className="pt-2 border-t border-borderSubtle">
                <div className="text-[11px] uppercase tracking-[0.05em] text-[#64748B] mb-2">
                  Documented Transformations ({report.transformations.length})
                </div>
                <ul className="flex flex-col gap-1.5 text-[12px]">
                  {report.transformations.map((tx, idx) => (
                    <li
                      key={`${tx.name}-${idx}`}
                      className="px-2.5 py-1.5 rounded-[4px] bg-inset border border-borderSubtle"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[11px] text-cyan">{tx.name}</span>
                        <span className="font-mono text-[10px] text-[#64748B]">{tx.affected}</span>
                      </div>
                      <div className="text-[11px] text-[#94A3B8] mt-0.5">{tx.detail}</div>
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            {/* Geographic Coordinate Preview */}
            <div className="xl:col-span-6 bg-surface border border-borderSubtle rounded-[6px] p-4 flex flex-col gap-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <MapPin className="w-4 h-4 text-cyan" />
                  <h3 className="text-[12px] font-semibold uppercase tracking-[0.05em] text-[#94A3B8]">
                    Geographic Coordinate Preview
                  </h3>
                </div>
                <span className="font-mono text-[11px] text-[#94A3B8]">
                  {report.coordinates.applicable
                    ? `${report.coordinates.unique_points} point(s) · ${report.coordinates.validity_pct}% valid`
                    : 'No coordinate columns'}
                </span>
              </div>

              {report.coordinates.applicable ? (
                <>
                  <CoordinateMapPreview
                    points={report.coordinate_points}
                    bounds={report.coordinates.city_bounds}
                    storageCrs={report.dataset.storage_crs}
                    metricCrs={report.dataset.metric_crs}
                  />
                  <div className="grid grid-cols-3 gap-2 font-mono text-[11px]">
                    <div className="px-2.5 py-1.5 rounded-[4px] bg-inset border border-borderSubtle">
                      <div className="text-[#64748B] text-[10px]">VALID ROWS</div>
                      <div className="text-[#34D399]">
                        {report.coordinates.valid_count.toLocaleString()}
                      </div>
                    </div>
                    <div className="px-2.5 py-1.5 rounded-[4px] bg-inset border border-borderSubtle">
                      <div className="text-[#64748B] text-[10px]">OUT OF CITY</div>
                      <div className="text-[#F59E0B]">
                        {report.coordinates.out_of_city_bounds_count.toLocaleString()}
                      </div>
                    </div>
                    <div className="px-2.5 py-1.5 rounded-[4px] bg-inset border border-borderSubtle">
                      <div className="text-[#64748B] text-[10px]">MISSING / BAD</div>
                      <div className="text-[#E6EDF5]">
                        {(
                          report.coordinates.missing_count +
                          report.coordinates.out_of_global_bounds_count
                        ).toLocaleString()}
                      </div>
                    </div>
                  </div>
                </>
              ) : (
                <div className="h-[290px] flex items-center justify-center rounded-[6px] bg-inset border border-borderSubtle text-[13px] text-[#64748B]">
                  Dataset does not contain latitude/longitude columns.
                </div>
              )}
            </div>
          </section>

          {/* Column Missingness & Outlier Diagnostics */}
          <section className="bg-surface border border-borderSubtle rounded-[6px] p-4 flex flex-col gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-[12px] font-semibold uppercase tracking-[0.05em] text-[#94A3B8]">
                Column Missingness &amp; Outlier Diagnostics
              </h3>
              <span className="font-mono text-[11px] text-[#64748B]">
                {report.outliers.method} · {report.outliers.policy}
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-[12px] border-collapse">
                <thead>
                  <tr className="border-b border-borderSubtle text-left text-[11px] uppercase text-[#64748B]">
                    <th className="py-2 pr-3 font-medium">Column</th>
                    <th className="py-2 px-3 font-medium">Type</th>
                    <th className="py-2 px-3 font-medium">Missing</th>
                    <th className="py-2 px-3 font-medium">Min / Max</th>
                    <th className="py-2 px-3 font-medium">Median</th>
                    <th className="py-2 px-3 font-medium">IQR Outliers</th>
                    <th className="py-2 pl-3 font-medium">Range Violations</th>
                  </tr>
                </thead>
                <tbody className="font-mono tabular-nums">
                  {report.missing_values.per_column.map((col) => {
                    const out = report.outliers.per_column.find((o) => o.column === col.column);
                    return (
                      <tr key={col.column} className="border-b border-borderSubtle/50 hover:bg-elevated/40">
                        <td className="py-2 pr-3 text-[#E6EDF5] font-medium">{col.column}</td>
                        <td className="py-2 px-3 text-[#64748B]">{col.dtype}</td>
                        <td className="py-2 px-3">
                          <span
                            className={
                              col.missing_count > 0 ? 'text-[#F59E0B]' : 'text-[#34D399]'
                            }
                          >
                            {col.missing_count} ({col.missing_pct}%)
                          </span>
                        </td>
                        <td className="py-2 px-3 text-[#94A3B8]">
                          {out ? `${out.min} / ${out.max} ${out.unit}` : '—'}
                        </td>
                        <td className="py-2 px-3 text-[#94A3B8]">{out ? out.median : '—'}</td>
                        <td className="py-2 px-3">
                          {out ? (
                            <span
                              className={
                                out.iqr_outlier_count > 0 ? 'text-[#F59E0B]' : 'text-[#64748B]'
                              }
                            >
                              {out.iqr_outlier_count} ({out.iqr_outlier_pct}%)
                            </span>
                          ) : (
                            '—'
                          )}
                        </td>
                        <td className="py-2 pl-3">
                          {out ? (
                            <span
                              className={
                                out.range_violation_count > 0 ? 'text-[#EF4444]' : 'text-[#34D399]'
                              }
                            >
                              {out.range_violation_count}
                            </span>
                          ) : (
                            '—'
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          {/* Interactive Data Preview Table */}
          <section className="bg-surface border border-borderSubtle rounded-[6px] p-4 flex flex-col gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-3">
                <h3 className="text-[12px] font-semibold uppercase tracking-[0.05em] text-[#94A3B8]">
                  Interactive Data Preview
                </h3>
                <div className="inline-flex rounded-[4px] border border-borderSubtle overflow-hidden text-[11px] font-mono">
                  <button
                    type="button"
                    onClick={() => void handleStageChange('raw')}
                    className={`px-2.5 py-1 ${
                      previewStage === 'raw'
                        ? 'bg-accent text-white'
                        : 'bg-inset text-[#94A3B8] hover:text-[#E6EDF5]'
                    }`}
                  >
                    RAW
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleStageChange('processed')}
                    className={`px-2.5 py-1 ${
                      previewStage === 'processed'
                        ? 'bg-accent text-white'
                        : 'bg-inset text-[#94A3B8] hover:text-[#E6EDF5]'
                    }`}
                  >
                    PROCESSED
                  </button>
                </div>
              </div>
              {preview && (
                <div className="flex items-center gap-2 font-mono text-[11px] text-[#94A3B8]">
                  <span>
                    Rows {preview.offset + 1}–
                    {Math.min(preview.offset + preview.limit, preview.total_available)} of{' '}
                    {preview.total_available} (sample)
                  </span>
                  <button
                    type="button"
                    disabled={previewOffset === 0}
                    onClick={() => void handlePageChange(Math.max(0, previewOffset - 12))}
                    className="px-2 py-0.5 rounded-[4px] border border-borderSubtle bg-inset disabled:opacity-40 hover:border-borderStrong"
                  >
                    Prev
                  </button>
                  <button
                    type="button"
                    disabled={previewOffset + 12 >= preview.total_available}
                    onClick={() => void handlePageChange(previewOffset + 12)}
                    className="px-2 py-0.5 rounded-[4px] border border-borderSubtle bg-inset disabled:opacity-40 hover:border-borderStrong"
                  >
                    Next
                  </button>
                </div>
              )}
            </div>

            {preview && preview.rows.length > 0 ? (
              <div className="overflow-x-auto border border-borderSubtle rounded-[4px]">
                <table className="w-full text-[11px] font-mono tabular-nums border-collapse">
                  <thead>
                    <tr className="bg-inset border-b border-borderSubtle text-left text-[#94A3B8]">
                      {preview.columns.map((col) => (
                        <th key={col} className="px-2.5 py-2 whitespace-nowrap font-medium">
                          {col}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {preview.rows.map((row, rIdx) => (
                      <tr
                        key={rIdx}
                        className="border-b border-borderSubtle/40 hover:bg-elevated/40"
                      >
                        {preview.columns.map((col) => {
                          const val = row[col];
                          const isNull = val === null || val === undefined || val === '';
                          return (
                            <td
                              key={col}
                              className={`px-2.5 py-1.5 whitespace-nowrap ${
                                isNull ? 'text-[#F59E0B] italic' : 'text-[#E6EDF5]'
                              }`}
                            >
                              {isNull ? 'null' : String(val)}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="text-[12px] text-[#64748B] py-4">No preview rows available.</div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] text-[#64748B]">
              <span>
                Timestamp range: {report.timestamps.min_timestamp_utc ?? 'n/a'} →{' '}
                {report.timestamps.max_timestamp_utc ?? 'n/a'}
              </span>
              <a
                href={getReportDownloadUrl(report.dataset.dataset_id, 'json')}
                className="inline-flex items-center gap-1.5 text-cyan hover:underline"
              >
                <Download className="w-3.5 h-3.5" />
                Download Full Quality Report (JSON)
              </a>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
