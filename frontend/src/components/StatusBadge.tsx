interface Props {
  status: string;
}

const BADGE_MAP: Record<string, string> = {
  AVAILABLE: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  GOOD: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  VALID: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  PASS: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  succeeded: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  PARTIALLY_AVAILABLE: 'bg-sky-50 text-sky-700 border-sky-200',
  PARTIAL: 'bg-sky-50 text-sky-700 border-sky-200',
  PENDING_CREDENTIALS: 'bg-amber-50 text-amber-800 border-amber-200',
  WARNING: 'bg-amber-50 text-amber-800 border-amber-200',
  skipped: 'bg-amber-50 text-amber-800 border-amber-200',
  UNAVAILABLE: 'bg-slate-100 text-slate-600 border-slate-300',
  INVALID: 'bg-red-50 text-red-700 border-red-200',
  failed: 'bg-red-50 text-red-700 border-red-200',
  HISTORICAL: 'bg-slate-100 text-slate-700 border-slate-300',
  REAL_OBSERVED: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  MODEL_PREDICTED: 'bg-amber-50 text-amber-800 border-amber-300',
  BENCHMARK_CITY: 'bg-indigo-50 text-indigo-800 border-indigo-200',
  HISTORICAL_BACKTEST: 'bg-sky-50 text-sky-800 border-sky-200',
  CLUSTERED: 'bg-sky-50 text-sky-800 border-sky-200',
  DISPERSED: 'bg-amber-50 text-amber-800 border-amber-200',
  RANDOM_OR_WEAK: 'bg-slate-100 text-slate-600 border-slate-300',
  LOW: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  MODERATE: 'bg-amber-50 text-amber-800 border-amber-200',
  HIGH: 'bg-red-50 text-red-700 border-red-200',
  PERFECT_COLLINEARITY: 'bg-red-100 text-red-800 border-red-300',
};

export function StatusBadge({ status }: Props) {
  const cls = BADGE_MAP[status] ?? 'bg-slate-100 text-slate-700 border-slate-300';
  return (
    <span
      className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-mono font-medium whitespace-nowrap ${cls}`}
    >
      {status}
    </span>
  );
}
