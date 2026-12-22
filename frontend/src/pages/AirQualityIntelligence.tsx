import { useEffect, useState } from 'react';
import { AlertCircle, KeyRound, Wind } from 'lucide-react';
import { urbanPulseApi } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type { DomainSummaryResponse } from '../types/api';

export function AirQualityIntelligence() {
  const [summary, setSummary] = useState<DomainSummaryResponse | null>(null);
  const [stations, setStations] = useState<Array<Record<string, unknown>>>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const [sum, stns] = await Promise.all([
          urbanPulseApi.getAirQualitySummary(),
          urbanPulseApi.getAirQualityStations(),
        ]);
        if (!active) return;
        setSummary(sum);
        setStations(stns.items);
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'Unable to load air quality status.');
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
    <div className="flex flex-col gap-4">
      <div>
        <h2 className="text-lg font-semibold text-slate-900">Air Quality Intelligence</h2>
        <p className="text-xs text-slate-500 mt-0.5">
          Source: OpenAQ API v3 (CPCB / WBPCB monitoring stations in Kolkata)
        </p>
      </div>

      {error && (
        <div className="rounded-lg bg-white border border-red-200 p-3 flex items-center gap-2 text-sm text-red-700">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="h-48 rounded-lg bg-white border border-slate-200 animate-pulse" />
      ) : summary && !summary.available ? (
        <div className="bg-white rounded-lg border border-amber-200 p-6 flex flex-col gap-3">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div className="flex items-center gap-2 text-slate-900 font-semibold text-sm">
              <KeyRound className="w-4 h-4 text-amber-600" />
              OpenAQ v3 Data Unavailable — Credentials Required
            </div>
            <StatusBadge status="PENDING_CREDENTIALS" />
          </div>
          <p className="text-sm text-slate-600 leading-relaxed">
            {summary.message ??
              'No ground-truth OpenAQ v3 observations are stored yet. UrbanPulse AI does not display synthetic or fabricated pollutant values.'}
          </p>
          <div className="rounded bg-slate-50 border border-slate-200 p-3 text-xs font-mono text-slate-700 space-y-1">
            <div>1. Sign up free at https://explore.openaq.org and generate an API key.</div>
            <div>2. Set OPENAQ_API_KEY=your_key in your local .env file (never commit .env).</div>
            <div>3. Run: .\.venv\Scripts\python.exe scripts\run_m1_2_ingestion.py ingest-air-quality --city kolkata</div>
            <div>4. Refresh warehouse: .\.venv\Scripts\python.exe scripts\build_warehouse.py --city kolkata</div>
          </div>
        </div>
      ) : (
        <div className="bg-white rounded-lg border border-slate-200 p-4 flex flex-col gap-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <Wind className="w-4 h-4 text-teal-600" />
            Available Air Quality Observations: {summary?.record_count.toLocaleString() ?? 0}
          </div>
          <div className="text-xs text-slate-600">
            Stations discovered: {stations.length} · Parameters: {summary?.parameters.join(', ') || 'None'}
          </div>
        </div>
      )}
    </div>
  );
}
