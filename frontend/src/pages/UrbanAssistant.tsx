import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  AlertTriangle,
  ArrowUpRight,
  BookOpen,
  Bot,
  CheckCircle2,
  Clock,
  Cpu,
  FileSearch,
  HelpCircle,
  Info,
  Loader2,
  RotateCcw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Wrench,
} from 'lucide-react';
import { urbanPulseApi } from '../api/client';
import type { PageId } from '../App';
import type {
  AssistantCapabilitiesResponse,
  AssistantDocsSearchResponse,
  AssistantQueryResponse,
  AssistantResponseStatus,
  AssistantStatusResponse,
  ContextState,
  HistoryTurn,
  ResponseVerbosity,
} from '../types/assistant';

interface ConversationEntry {
  id: string;
  userQuery: string;
  timestamp: string;
  response: AssistantQueryResponse;
}

interface Props {
  onNavigate?: (page: PageId) => void;
}

const ROUTE_TO_PAGE: Record<string, PageId> = {
  '/': 'overview',
  '/overview': 'overview',
  '/eda': 'eda',
  '/traffic': 'traffic',
  '/transit': 'transit',
  '/scenarios': 'scenarios',
  '/geospatial': 'geospatial',
  '/weather': 'weather',
  '/air-quality': 'air-quality',
  '/air-quality-forecast': 'aq-forecast',
  '/flood': 'flood',
  '/accidents': 'accidents',
  '/explorer': 'explorer',
  '/quality': 'quality',
};

const MODULE_OPTIONS = ['', 'M1', 'M2', 'M3', 'M4', 'M5', 'M6', 'M7', 'M8', 'M9', 'M10'];

function statusBadgeStyle(status: AssistantResponseStatus): string {
  switch (status) {
    case 'ANSWERED':
      return 'bg-emerald-50 text-emerald-800 border-emerald-200';
    case 'ANSWERED_WITH_CAVEATS':
      return 'bg-sky-50 text-sky-800 border-sky-200';
    case 'PARTIAL_DATA':
      return 'bg-amber-50 text-amber-800 border-amber-200';
    case 'CLARIFICATION_NEEDED':
      return 'bg-indigo-50 text-indigo-800 border-indigo-200';
    case 'REFUSED_OUT_OF_SCOPE':
      return 'bg-rose-50 text-rose-800 border-rose-200';
    case 'UNAVAILABLE':
    default:
      return 'bg-slate-100 text-slate-700 border-slate-300';
  }
}

function epistemicBadgeInfo(badge: string): { label: string; className: string } {
  switch (badge) {
    case 'REAL_OBSERVED':
      return {
        label: 'Measured Observation',
        className: 'bg-emerald-50 text-emerald-800 border-emerald-200',
      };
    case 'MODEL_PREDICTED':
      return {
        label: 'Model Prediction',
        className: 'bg-cyan-50 text-cyan-800 border-cyan-200',
      };
    case 'HISTORICAL_BACKTEST':
      return {
        label: 'Historical Backtest',
        className: 'bg-blue-50 text-blue-800 border-blue-200',
      };
    case 'MODEL_BASED_SENSITIVITY_ESTIMATE':
      return {
        label: 'Non-Causal Simulation',
        className: 'bg-amber-50 text-amber-800 border-amber-200',
      };
    case 'RULE_BASED_INDEX':
      return {
        label: 'Static Rule-Based Index',
        className: 'bg-violet-50 text-violet-800 border-violet-200',
      };
    case 'STATIC_INFRASTRUCTURE':
      return {
        label: 'Static Infrastructure',
        className: 'bg-slate-100 text-slate-700 border-slate-300',
      };
    case 'DOCUMENTATION':
      return {
        label: 'Documentation',
        className: 'bg-sky-50 text-sky-700 border-sky-200',
      };
    case 'SYSTEM_METADATA':
      return {
        label: 'System Metadata',
        className: 'bg-slate-100 text-slate-700 border-slate-200',
      };
    case 'UNAVAILABLE':
    default:
      return {
        label: badge.replace(/_/g, ' '),
        className: 'bg-rose-50 text-rose-700 border-rose-200',
      };
  }
}

function renderInlineBold(text: string): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return (
        <strong key={idx} className="font-semibold text-slate-900">
          {part.slice(2, -2)}
        </strong>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

function FormattedAnswerBody({ text }: { text: string }) {
  const lines = text.split('\n');
  return (
    <div className="space-y-1.5 text-[13.5px] leading-relaxed text-slate-800 break-words">
      {lines.map((rawLine, idx) => {
        const line = rawLine.trim();
        if (!line) return <div key={idx} className="h-1" />;
        if (line.startsWith('- ')) {
          return (
            <div key={idx} className="flex items-start gap-2 pl-1">
              <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-slate-400" aria-hidden="true" />
              <span className="min-w-0">{renderInlineBold(line.slice(2))}</span>
            </div>
          );
        }
        return <p key={idx}>{renderInlineBold(line)}</p>;
      })}
    </div>
  );
}

function hasActiveContext(ctx: ContextState | null): boolean {
  if (!ctx) return false;
  return Boolean(
    ctx.active_city ||
      ctx.active_domain ||
      ctx.active_ward_id ||
      ctx.active_station_complex_id ||
      ctx.active_sensor_id ||
      ctx.active_pollutant,
  );
}

export function UrbanAssistant({ onNavigate }: Props) {
  const [status, setStatus] = useState<AssistantStatusResponse | null>(null);
  const [capabilities, setCapabilities] = useState<AssistantCapabilitiesResponse | null>(null);
  const [loadingInit, setLoadingInit] = useState(true);
  const [initError, setInitError] = useState<string | null>(null);

  const [entries, setEntries] = useState<ConversationEntry[]>([]);
  const [contextState, setContextState] = useState<ContextState | null>(null);
  const [queryInput, setQueryInput] = useState('');
  const [verbosity, setVerbosity] = useState<ResponseVerbosity>('concise');
  const [submitting, setSubmitting] = useState(false);
  const [queryError, setQueryError] = useState<string | null>(null);

  const [docQuery, setDocQuery] = useState('');
  const [docModule, setDocModule] = useState('');
  const [docSearching, setDocSearching] = useState(false);
  const [docError, setDocError] = useState<string | null>(null);
  const [docResults, setDocResults] = useState<AssistantDocsSearchResponse | null>(null);

  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  const loadMetadata = async () => {
    setLoadingInit(true);
    setInitError(null);
    try {
      const [st, cap] = await Promise.all([
        urbanPulseApi.getAssistantStatus(),
        urbanPulseApi.getAssistantCapabilities(),
      ]);
      setStatus(st);
      setCapabilities(cap);
    } catch (err) {
      setInitError((err as Error)?.message || 'Failed to reach UrbanPulse assistant backend.');
    } finally {
      setLoadingInit(false);
    }
  };

  useEffect(() => {
    void loadMetadata();
  }, []);

  const submitQuery = async (overrideText?: string) => {
    const trimmed = (overrideText ?? queryInput).trim();
    if (!trimmed || submitting) return;
    setQueryError(null);
    setSubmitting(true);

    const history: HistoryTurn[] = entries
      .slice(-3)
      .flatMap((entry) => [
        { role: 'user' as const, content: entry.userQuery.slice(0, 500) },
        { role: 'assistant' as const, content: entry.response.answer.slice(0, 500) },
      ]);

    try {
      const res = await urbanPulseApi.postAssistantQuery({
        query: trimmed,
        history,
        context_state: contextState,
        verbosity,
        include_tool_traces: true,
        max_citations: 5,
      });
      setEntries((prev) => [
        ...prev,
        {
          id: res.request_id || `${Date.now()}`,
          userQuery: trimmed,
          timestamp: new Date().toISOString().slice(11, 19) + 'Z',
          response: res,
        },
      ]);
      setContextState(res.context_state);
      if (!overrideText) {
        setQueryInput('');
      }
    } catch (err) {
      setQueryError((err as Error)?.message || 'Assistant query request failed.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    void submitQuery();
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      void submitQuery();
    }
  };

  const handleResetSession = () => {
    setEntries([]);
    setContextState(null);
    setQueryError(null);
    inputRef.current?.focus();
  };

  const handleDocsSearch = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = docQuery.trim();
    if (!trimmed || docSearching) return;
    setDocError(null);
    setDocSearching(true);
    try {
      const res = await urbanPulseApi.postAssistantDocsSearch({
        query: trimmed,
        top_k: 5,
        module: docModule || null,
      });
      setDocResults(res);
    } catch (err) {
      setDocError((err as Error)?.message || 'Documentation search failed.');
    } finally {
      setDocSearching(false);
    }
  };

  return (
    <div className="space-y-4 min-w-0">
      {/* Top Status & Governance Header */}
      <section className="bg-white border border-slate-200 rounded-lg p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <Bot className="w-5 h-5 text-sky-600 shrink-0" />
              <h2 className="text-[16px] font-semibold text-slate-900">
                Urban Intelligence Assistant
              </h2>
              <span className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold uppercase tracking-wider bg-slate-100 text-slate-700 border border-slate-200">
                No Raw SQL
              </span>
            </div>
            <p className="text-[12.5px] text-slate-600">
              Evidence-grounded analytical workbench backed exclusively by verified M1–M9 tools and
              indexed documentation. Zero fabricated values or fake streaming.
            </p>
          </div>

          {loadingInit ? (
            <div className="text-[12px] text-slate-500 flex items-center gap-1.5" aria-live="polite">
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              Checking runtime…
            </div>
          ) : initError ? (
            <button
              type="button"
              onClick={() => void loadMetadata()}
              className="px-3 py-1.5 rounded text-[12px] font-medium bg-red-50 text-red-700 border border-red-200 hover:bg-red-100"
            >
              Retry Connection
            </button>
          ) : status ? (
            <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
              <span
                className={`inline-flex items-center gap-1 px-2 py-1 rounded border font-semibold ${
                  status.status === 'READY'
                    ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                    : 'bg-amber-50 text-amber-800 border-amber-200'
                }`}
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                {status.status}
              </span>
              <span className="inline-flex items-center gap-1 px-2 py-1 rounded border bg-slate-50 text-slate-700 border-slate-200">
                <Cpu className="w-3.5 h-3.5 text-slate-500" />
                {status.external_llm_enabled
                  ? `LLM: ${status.requested_provider}`
                  : 'Deterministic Grounded'}
              </span>
              <span className="inline-flex items-center gap-1 px-2 py-1 rounded border bg-slate-50 text-slate-700 border-slate-200">
                <Wrench className="w-3.5 h-3.5 text-slate-500" />
                {status.registered_tools} Tools
              </span>
              <span className="inline-flex items-center gap-1 px-2 py-1 rounded border bg-slate-50 text-slate-700 border-slate-200">
                <BookOpen className="w-3.5 h-3.5 text-slate-500" />
                {status.docs_index_chunks.toLocaleString()} Chunks
              </span>
            </div>
          ) : null}
        </div>

        {initError && (
          <div
            role="alert"
            className="mt-3 p-3 rounded border border-red-200 bg-red-50 text-[12.5px] text-red-800 flex items-start gap-2"
          >
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{initError}</span>
          </div>
        )}
      </section>

      {/* Main Split Workspace */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start min-w-0">
        {/* Conversation & Evidence Briefing Column */}
        <div className="xl:col-span-8 space-y-4 min-w-0">
          {/* Empty State or Thread */}
          {entries.length === 0 ? (
            <section className="bg-white border border-slate-200 rounded-lg p-5 space-y-3">
              <div className="flex items-center gap-2 text-slate-900 font-semibold text-[14px]">
                <Sparkles className="w-4 h-4 text-sky-600" />
                Start an evidence-grounded inquiry
              </div>
              <p className="text-[13px] text-slate-600 leading-relaxed">
                Ask analytical, forecasting, scenario, or documentation questions. Every response
                separates measured observations, model predictions, static rule-based indices, and
                non-causal scenario simulations — and honestly refuses unsupported requests.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 pt-1 text-[12px]">
                <div className="p-3 rounded border border-slate-200 bg-slate-50">
                  <div className="font-semibold text-slate-800 mb-0.5">Kolkata (Primary)</div>
                  <div className="text-slate-600">
                    ERA5 weather, CAMS/OpenAQ AQ, M5 flood index, M6 road exposure, static stops.
                  </div>
                </div>
                <div className="p-3 rounded border border-slate-200 bg-slate-50">
                  <div className="font-semibold text-slate-800 mb-0.5">NYC MTA (Benchmark)</div>
                  <div className="text-slate-600">
                    1h–24h transit demand forecasts, M8 local XAI, M9 weather scenarios.
                  </div>
                </div>
                <div className="p-3 rounded border border-slate-200 bg-slate-50">
                  <div className="font-semibold text-slate-800 mb-0.5">LA METR-LA (Benchmark)</div>
                  <div className="text-slate-600">
                    2012 highway speed backtests (15/30/60 min, mph). PEMS-BAY unavailable.
                  </div>
                </div>
              </div>
            </section>
          ) : (
            <div className="space-y-4">
              {entries.map((entry) => {
                const res = entry.response;
                const toolChartData = res.tool_traces.map((t) => ({
                  name: t.tool_name,
                  duration_ms: Number(t.duration_ms.toFixed(1)),
                  status: t.status,
                }));

                return (
                  <article
                    key={entry.id}
                    className="bg-white border border-slate-200 rounded-lg overflow-hidden min-w-0"
                  >
                    {/* Question Header */}
                    <div className="px-4 py-3 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
                      <div className="text-[13.5px] font-semibold text-slate-900 break-words min-w-0">
                        {entry.userQuery}
                      </div>
                      <span className="text-[11px] font-mono text-slate-500 flex items-center gap-1 shrink-0">
                        <Clock className="w-3 h-3" />
                        {entry.timestamp} · {res.duration_ms.toFixed(0)} ms
                      </span>
                    </div>

                    <div className="p-4 space-y-4 min-w-0">
                      {/* Status + Epistemic Badges */}
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={`px-2 py-0.5 rounded border text-[10px] font-mono font-semibold uppercase tracking-wide ${statusBadgeStyle(
                            res.status,
                          )}`}
                        >
                          {res.status}
                        </span>
                        <span className="px-2 py-0.5 rounded border border-slate-200 bg-slate-50 text-[10px] font-mono text-slate-600 uppercase">
                          {res.intent}
                        </span>
                        {res.city_scope.map((city) => (
                          <span
                            key={city}
                            className="px-2 py-0.5 rounded border border-slate-200 bg-white text-[10px] font-mono text-slate-700 uppercase"
                          >
                            {city}
                          </span>
                        ))}
                        {res.provenance_badges.map((badge) => {
                          const info = epistemicBadgeInfo(badge);
                          return (
                            <span
                              key={badge}
                              className={`px-2 py-0.5 rounded border text-[10px] font-mono font-medium ${info.className}`}
                            >
                              {info.label}
                            </span>
                          );
                        })}
                        <span
                          className={`px-2 py-0.5 rounded border text-[10px] font-mono ${
                            res.provider_meta.fallback_used
                              ? 'bg-amber-50 text-amber-800 border-amber-200'
                              : 'bg-slate-50 text-slate-600 border-slate-200'
                          }`}
                        >
                          {res.provider_meta.llm_used
                            ? `LLM: ${res.provider_meta.executed_provider}`
                            : res.provider_meta.fallback_used
                            ? `Fallback: ${res.provider_meta.fallback_reason ?? 'deterministic'}`
                            : 'Deterministic'}
                        </span>
                      </div>

                      {/* Formatted Grounded Answer */}
                      <FormattedAnswerBody text={res.answer} />

                      {/* Structured Units & Time Periods */}
                      {(Object.keys(res.units).length > 0 || res.time_periods.length > 0) && (
                        <div className="flex flex-wrap gap-2 text-[11px] font-mono">
                          {Object.entries(res.units).map(([k, v]) =>
                            v ? (
                              <span
                                key={k}
                                className="px-2 py-1 rounded bg-slate-50 border border-slate-200 text-slate-700"
                              >
                                {k}: {v}
                              </span>
                            ) : null,
                          )}
                          {res.time_periods.map((tp, idx) => (
                            <span
                              key={idx}
                              className="px-2 py-1 rounded bg-slate-50 border border-slate-200 text-slate-600 break-all"
                            >
                              {tp}
                            </span>
                          ))}
                        </div>
                      )}

                      {/* Conflicts Notice */}
                      {res.conflicts.length > 0 && (
                        <div className="p-3 rounded border border-amber-200 bg-amber-50 space-y-1">
                          <div className="flex items-center gap-1.5 text-[12px] font-semibold text-amber-900">
                            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                            Source Differences / Conflicts
                          </div>
                          {res.conflicts.map((c, idx) => (
                            <p key={idx} className="text-[12px] text-amber-800 break-words">
                              <strong>{c.topic}:</strong> {c.summary}
                            </p>
                          ))}
                        </div>
                      )}

                      {/* Incomplete / Missing Data */}
                      {res.missing_notes.length > 0 && (
                        <div className="p-3 rounded border border-slate-300 bg-slate-50 space-y-1">
                          <div className="flex items-center gap-1.5 text-[12px] font-semibold text-slate-800">
                            <HelpCircle className="w-3.5 h-3.5 shrink-0" />
                            Incomplete or Unavailable Evidence
                          </div>
                          {res.missing_notes.map((m, idx) => (
                            <p key={idx} className="text-[12px] text-slate-700 break-words">
                              {m}
                            </p>
                          ))}
                        </div>
                      )}

                      {/* Limitations & Epistemic Notes */}
                      {res.limitations.length > 0 && (
                        <div className="p-3 rounded border border-sky-200 bg-sky-50/70 space-y-1">
                          <div className="flex items-center gap-1.5 text-[12px] font-semibold text-sky-900">
                            <Info className="w-3.5 h-3.5 shrink-0" />
                            Data Limitations & Uncertainty
                          </div>
                          <ul className="list-disc pl-5 space-y-0.5 text-[12px] text-sky-900">
                            {res.limitations.map((lim, idx) => (
                              <li key={idx} className="break-words">
                                {lim}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}

                      {/* Transparent Tool Activity Panel */}
                      {res.tool_traces.length > 0 && (
                        <section
                          aria-label="Executed analytical tools"
                          className="border border-slate-200 rounded-lg p-3 space-y-2.5 bg-slate-50/60"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-1.5 text-[12px] font-semibold text-slate-800">
                              <Wrench className="w-3.5 h-3.5 text-slate-600" />
                              Tool Activity ({res.tool_traces.length} verified read-only call
                              {res.tool_traces.length > 1 ? 's' : ''})
                            </div>
                            <span className="text-[10px] font-mono text-slate-500">
                              validator: {res.validation.passed ? 'PASS' : 'FALLBACK'}
                            </span>
                          </div>

                          <div className="overflow-x-auto">
                            <table className="w-full text-[11.5px] text-left border-collapse min-w-[420px]">
                              <thead>
                                <tr className="border-b border-slate-200 text-slate-500 font-mono">
                                  <th className="py-1.5 pr-3">Tool</th>
                                  <th className="py-1.5 pr-3">Status</th>
                                  <th className="py-1.5 pr-3">Duration</th>
                                  <th className="py-1.5 pr-3">Approved Views</th>
                                  <th className="py-1.5">Model</th>
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-slate-200/70 font-mono">
                                {res.tool_traces.map((t, idx) => (
                                  <tr key={`${t.tool_name}-${idx}`}>
                                    <td className="py-1.5 pr-3 text-slate-900 font-medium">
                                      {t.tool_name}
                                    </td>
                                    <td className="py-1.5 pr-3 text-emerald-700">{t.status}</td>
                                    <td className="py-1.5 pr-3 text-slate-700">
                                      {t.duration_ms.toFixed(1)} ms
                                    </td>
                                    <td className="py-1.5 pr-3 text-slate-600 break-all">
                                      {t.approved_views.join(', ') || '—'}
                                    </td>
                                    <td className="py-1.5 text-slate-600">
                                      {t.model_version || '—'}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>

                          <div className="h-[110px] w-full min-w-0">
                            <ResponsiveContainer width="100%" height="100%">
                              <BarChart
                                data={toolChartData}
                                layout="vertical"
                                margin={{ top: 4, right: 16, left: 8, bottom: 4 }}
                              >
                                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" horizontal={false} />
                                <XAxis type="number" tick={{ fontSize: 10, fill: '#64748B' }} unit=" ms" />
                                <YAxis
                                  type="category"
                                  dataKey="name"
                                  width={130}
                                  tick={{ fontSize: 10, fill: '#334155' }}
                                />
                                <Tooltip formatter={(val) => [`${String(val)} ms`, 'Execution Time']} />
                                <Bar dataKey="duration_ms" radius={[0, 4, 4, 0]}>
                                  {toolChartData.map((item, idx) => (
                                    <Cell
                                      key={idx}
                                      fill={item.status === 'OK' ? '#0284C7' : '#D97706'}
                                    />
                                  ))}
                                </Bar>
                              </BarChart>
                            </ResponsiveContainer>
                          </div>
                        </section>
                      )}

                      {/* Citations & Deep Links */}
                      {(res.citations.length > 0 || res.ui_routes.length > 0) && (
                        <section aria-label="Source citations" className="space-y-2">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="text-[12px] font-semibold text-slate-800 flex items-center gap-1.5">
                              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
                              Source Citations ({res.citations.length})
                            </div>
                            <div className="flex flex-wrap gap-1.5">
                              {res.ui_routes.map((route) => {
                                const targetPage = ROUTE_TO_PAGE[route];
                                if (!targetPage || !onNavigate) return null;
                                return (
                                  <button
                                    key={route}
                                    type="button"
                                    onClick={() => onNavigate(targetPage)}
                                    className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium bg-sky-50 text-sky-700 border border-sky-200 hover:bg-sky-100"
                                  >
                                    Open {route}
                                    <ArrowUpRight className="w-3 h-3" />
                                  </button>
                                );
                              })}
                            </div>
                          </div>

                          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                            {res.citations.map((cit) => (
                              <div
                                key={`${cit.citation_id}-${cit.source_id}`}
                                className="p-2.5 rounded border border-slate-200 bg-white text-[11.5px] space-y-1 min-w-0"
                              >
                                <div className="flex items-start justify-between gap-2">
                                  <span className="font-mono font-semibold text-slate-900 break-all">
                                    [{cit.citation_id}] {cit.source_id}
                                  </span>
                                  <span className="px-1.5 py-0.5 rounded bg-slate-100 text-[9.5px] font-mono text-slate-600 shrink-0">
                                    {cit.source_type}
                                  </span>
                                </div>
                                {cit.section && (
                                  <div className="text-slate-600 break-words">{cit.section}</div>
                                )}
                                {cit.excerpt && (
                                  <p className="text-slate-500 line-clamp-2 break-words">
                                    {cit.excerpt}
                                  </p>
                                )}
                              </div>
                            ))}
                          </div>
                        </section>
                      )}

                      {/* Suggested Follow-ups */}
                      {res.suggested_followups.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-1 border-t border-slate-100">
                          {res.suggested_followups.map((followup) => (
                            <button
                              key={followup}
                              type="button"
                              disabled={submitting}
                              onClick={() => void submitQuery(followup)}
                              className="px-2.5 py-1 rounded text-[11.5px] bg-slate-50 hover:bg-sky-50 text-slate-700 hover:text-sky-800 border border-slate-200 hover:border-sky-200 transition-colors text-left"
                            >
                              {followup}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          )}

          {/* Accessible Composer */}
          <form
            onSubmit={handleFormSubmit}
            className="bg-white border border-slate-200 rounded-lg p-4 space-y-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label htmlFor="assistant-query-input" className="text-[12.5px] font-semibold text-slate-800">
                Ask UrbanPulse AI
              </label>
              <div className="flex items-center gap-2">
                <div
                  role="group"
                  aria-label="Response verbosity"
                  className="inline-flex rounded border border-slate-200 bg-slate-50 p-0.5 text-[11px]"
                >
                  <button
                    type="button"
                    onClick={() => setVerbosity('concise')}
                    aria-pressed={verbosity === 'concise'}
                    className={`px-2 py-0.5 rounded font-medium ${
                      verbosity === 'concise'
                        ? 'bg-white text-slate-900 shadow-sm'
                        : 'text-slate-600 hover:text-slate-900'
                    }`}
                  >
                    Concise
                  </button>
                  <button
                    type="button"
                    onClick={() => setVerbosity('detailed')}
                    aria-pressed={verbosity === 'detailed'}
                    className={`px-2 py-0.5 rounded font-medium ${
                      verbosity === 'detailed'
                        ? 'bg-white text-slate-900 shadow-sm'
                        : 'text-slate-600 hover:text-slate-900'
                    }`}
                  >
                    Detailed
                  </button>
                </div>
                <button
                  type="button"
                  onClick={handleResetSession}
                  disabled={entries.length === 0 && !hasActiveContext(contextState)}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium text-slate-600 hover:text-slate-900 border border-slate-200 bg-white disabled:opacity-40"
                >
                  <RotateCcw className="w-3 h-3" />
                  Clear
                </button>
              </div>
            </div>

            <textarea
              ref={inputRef}
              id="assistant-query-input"
              rows={2}
              maxLength={1000}
              value={queryInput}
              onChange={(e) => setQueryInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="e.g., Show Kolkata ward 45 flood susceptibility score, or Simulate +2°C on NYC transit station 1 at 1h"
              className="w-full rounded border border-slate-300 px-3 py-2 text-[13.5px] text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-sky-500 focus:border-sky-500 resize-y"
            />

            {queryError && (
              <div
                role="alert"
                className="p-2.5 rounded border border-red-200 bg-red-50 text-[12px] text-red-800 flex items-start gap-2"
              >
                <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{queryError}</span>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] font-mono text-slate-500">
                {queryInput.length}/1000 · Enter to submit, Shift+Enter for newline
              </span>
              <button
                type="submit"
                disabled={submitting || !queryInput.trim()}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded text-[12.5px] font-semibold bg-[#0F172A] text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {submitting ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    Running verified tools…
                  </>
                ) : (
                  <>
                    <Send className="w-3.5 h-3.5" />
                    Submit Query
                  </>
                )}
              </button>
            </div>
          </form>
        </div>

        {/* Context, Capabilities & Docs Search Rail */}
        <aside className="xl:col-span-4 space-y-4 min-w-0">
          {/* Active Context Card */}
          <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[13px] font-semibold text-slate-900">Active Context State</h3>
              <button
                type="button"
                onClick={() => setContextState(null)}
                disabled={!hasActiveContext(contextState)}
                className="text-[11px] text-sky-700 hover:underline disabled:text-slate-400 disabled:no-underline"
              >
                Reset
              </button>
            </div>
            {hasActiveContext(contextState) && contextState ? (
              <div className="flex flex-wrap gap-1.5 text-[11px] font-mono">
                {contextState.active_city && (
                  <span className="px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-800">
                    city: {contextState.active_city}
                  </span>
                )}
                {contextState.active_domain && (
                  <span className="px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-800">
                    domain: {contextState.active_domain}
                  </span>
                )}
                {contextState.active_ward_id && (
                  <span className="px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-800">
                    ward: {contextState.active_ward_id}
                  </span>
                )}
                {contextState.active_station_complex_id && (
                  <span className="px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-800">
                    station: {contextState.active_station_complex_id}
                  </span>
                )}
                {contextState.active_sensor_id && (
                  <span className="px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-800">
                    sensor: {contextState.active_sensor_id}
                  </span>
                )}
                {contextState.active_pollutant && (
                  <span className="px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-800">
                    pollutant: {contextState.active_pollutant}
                  </span>
                )}
              </div>
            ) : (
              <p className="text-[12px] text-slate-500">
                No active entity filters yet. Context updates automatically across follow-up queries
                and resets safely when switching cities.
              </p>
            )}
          </section>

          {/* Capabilities & Quick Prompts */}
          {capabilities && (
            <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-[13px] font-semibold text-slate-900">Quick Prompts & Tiers</h3>
                <span className="text-[10px] font-mono text-slate-500">
                  {capabilities.supported_tools.length} tools
                </span>
              </div>
              <div className="space-y-2 max-h-[320px] overflow-y-auto pr-1">
                {capabilities.capabilities.map((cap) => (
                  <button
                    key={cap.domain}
                    type="button"
                    disabled={submitting}
                    onClick={() => void submitQuery(cap.example_query)}
                    className="w-full text-left p-2.5 rounded border border-slate-200 hover:border-sky-300 hover:bg-sky-50/40 transition-colors space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] font-mono font-semibold text-slate-700 uppercase truncate">
                        {cap.domain.replace(/_/g, ' ')}
                      </span>
                      <span
                        className={`px-1.5 py-0.5 rounded text-[9.5px] font-mono font-semibold border shrink-0 ${
                          cap.support_tier === 'SUPPORTED'
                            ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                            : cap.support_tier === 'LIMITED'
                            ? 'bg-amber-50 text-amber-800 border-amber-200'
                            : 'bg-rose-50 text-rose-700 border-rose-200'
                        }`}
                      >
                        {cap.support_tier}
                      </span>
                    </div>
                    <div className="text-[12px] text-slate-800 break-words">
                      {cap.example_query}
                    </div>
                  </button>
                ))}
              </div>
            </section>
          )}

          {/* Direct Documentation Passage Search */}
          <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
            <div className="flex items-center gap-1.5">
              <FileSearch className="w-4 h-4 text-sky-600" />
              <h3 className="text-[13px] font-semibold text-slate-900">
                Documentation Passage Search
              </h3>
            </div>
            <form onSubmit={handleDocsSearch} className="space-y-2">
              <label htmlFor="assistant-docs-query" className="sr-only">
                Search documentation passages
              </label>
              <input
                id="assistant-docs-query"
                type="text"
                maxLength={500}
                value={docQuery}
                onChange={(e) => setDocQuery(e.target.value)}
                placeholder="e.g., DST fallback gap"
                className="w-full rounded border border-slate-300 px-2.5 py-1.5 text-[12.5px] text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-500"
              />
              <div className="flex items-center gap-2">
                <label htmlFor="assistant-docs-module" className="sr-only">
                  Filter by module
                </label>
                <select
                  id="assistant-docs-module"
                  value={docModule}
                  onChange={(e) => setDocModule(e.target.value)}
                  className="rounded border border-slate-300 px-2 py-1.5 text-[12px] bg-white text-slate-800"
                >
                  {MODULE_OPTIONS.map((m) => (
                    <option key={m || 'ALL'} value={m}>
                      {m || 'All Modules'}
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  disabled={docSearching || !docQuery.trim()}
                  className="flex-1 px-3 py-1.5 rounded text-[12px] font-medium bg-sky-600 text-white hover:bg-sky-700 disabled:opacity-50"
                >
                  {docSearching ? 'Searching…' : 'Search Docs'}
                </button>
              </div>
            </form>

            {docError && (
              <div role="alert" className="p-2 rounded border border-red-200 bg-red-50 text-[11.5px] text-red-800">
                {docError}
              </div>
            )}

            {docResults && (
              <div className="space-y-2.5">
                <div className="text-[11px] font-mono text-slate-500">
                  {docResults.returned_hits} hit{docResults.returned_hits === 1 ? '' : 's'} ·{' '}
                  {docResults.retrieval_mode} · {docResults.duration_ms.toFixed(1)} ms
                </div>

                {docResults.hits.length === 0 ? (
                  <p className="text-[12px] text-slate-500">
                    No matching documentation passages found.
                  </p>
                ) : (
                  <>
                    <div className="h-[115px] w-full min-w-0">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart
                          data={docResults.hits.map((h) => ({
                            label: `#${h.rank}`,
                            score: Number(h.score.toFixed(3)),
                          }))}
                          margin={{ top: 4, right: 8, left: -16, bottom: 2 }}
                        >
                          <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                          <XAxis dataKey="label" tick={{ fontSize: 10, fill: '#64748B' }} />
                          <YAxis domain={[0, 1]} tick={{ fontSize: 10, fill: '#64748B' }} />
                          <Tooltip />
                          <Bar dataKey="score" fill="#0284C7" radius={[4, 4, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                    <div className="space-y-2">
                      {docResults.hits.map((hit) => (
                        <div
                          key={hit.chunk_id}
                          className="p-2.5 rounded border border-slate-200 bg-slate-50/70 space-y-1 text-[11.5px]"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono font-semibold text-slate-800 break-all">
                              {hit.source_path}
                            </span>
                            <span className="font-mono text-[10px] text-sky-700 shrink-0">
                              {hit.score.toFixed(3)}
                            </span>
                          </div>
                          <div className="text-[11px] text-slate-600 break-words">
                            {hit.heading_breadcrumb}
                          </div>
                          <p className="text-[11.5px] text-slate-700 line-clamp-3 break-words">
                            {hit.excerpt}
                          </p>
                        </div>
                      ))}
                    </div>
                  </>
                )}
              </div>
            )}
          </section>
        </aside>
      </div>
    </div>
  );
}
