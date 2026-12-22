import { AlertTriangle, Info } from 'lucide-react';
import { StatusBadge } from '../StatusBadge';
import type { DatasetProvenance, DiagnosticMessage, EdaScope } from '../../types/eda';

export const SCOPE_LABELS: Record<EdaScope, string> = {
  pilot_jan_2025: 'Jan 2025 ERA5 Weather Pilot (30d)',
  full_year_2024: 'Full-Year 2024 ERA5 Weather (366d)',
  cams_jan_2025: 'Jan 2025 CAMS Air Quality (Modeled)',
  wards: 'KMC Municipal Wards (141)',
  h3_res7: 'Kolkata H3 Grid Res 7 (195)',
  h3_res8: 'Kolkata H3 Grid Res 8 (1,365)',
};

export const SCOPE_DEFAULT_VARS: Record<EdaScope, string[]> = {
  pilot_jan_2025: [
    'temperature_2m',
    'relative_humidity_2m',
    'precipitation',
    'rain',
    'wind_speed_10m',
    'wind_direction_10m',
    'surface_pressure',
    'cloud_cover',
  ],
  full_year_2024: [
    'temperature_2m',
    'relative_humidity_2m',
    'dewpoint_2m',
    'apparent_temperature',
    'precipitation',
    'rain',
    'surface_pressure',
    'cloud_cover',
    'shortwave_radiation',
    'wind_speed_10m',
    'wind_direction_10m',
    'wind_gusts_10m',
  ],
  cams_jan_2025: [
    'pm2_5',
    'pm10',
    'nitrogen_dioxide',
    'sulphur_dioxide',
    'carbon_monoxide',
    'ozone',
    'dust',
    'european_aqi',
    'us_aqi',
  ],
  wards: ['elevation_mean_m', 'elevation_median_m', 'slope_mean_deg', 'area_km2'],
  h3_res7: ['elevation_mean_m', 'slope_mean_deg', 'ward_count', 'cell_area_km2', 'road_length_km'],
  h3_res8: ['elevation_mean_m', 'slope_mean_deg', 'ward_count', 'cell_area_km2', 'road_length_km'],
};

export function isTemporalScope(scope: EdaScope): boolean {
  return scope === 'pilot_jan_2025' || scope === 'full_year_2024' || scope === 'cams_jan_2025';
}

export function ProvenanceBar({
  provenance,
  unit,
  extra,
}: {
  provenance: DatasetProvenance;
  unit?: string | null;
  extra?: string;
}) {
  return (
    <div className="bg-slate-50 border border-slate-200 rounded-md px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
      <div className="flex flex-wrap items-center gap-2 min-w-0">
        <StatusBadge status={provenance.data_type} />
        <StatusBadge status={provenance.availability_status} />
        <span className="font-medium text-slate-800 truncate">{provenance.source}</span>
        {unit && (
          <span className="px-1.5 py-0.5 rounded bg-white border border-slate-200 font-mono text-[11px] text-slate-600">
            Unit: {unit}
          </span>
        )}
      </div>
      <div className="text-[11px] font-mono text-slate-500 flex flex-wrap items-center gap-3">
        {provenance.temporal_coverage_start && provenance.temporal_coverage_end && (
          <span>
            {provenance.temporal_coverage_start.slice(0, 10)} →{' '}
            {provenance.temporal_coverage_end.slice(0, 10)}
          </span>
        )}
        {extra && <span>{extra}</span>}
      </div>
    </div>
  );
}

export function DiagnosticsList({ diagnostics }: { diagnostics: DiagnosticMessage[] }) {
  if (!diagnostics.length) return null;
  return (
    <div className="space-y-1.5">
      {diagnostics.map((d, idx) => {
        const isWarn = d.severity === 'warning';
        return (
          <div
            key={`${d.code}-${idx}`}
            className={`flex items-start gap-2 rounded-md border px-3 py-2 text-xs ${
              isWarn
                ? 'bg-amber-50 border-amber-200 text-amber-900'
                : 'bg-slate-50 border-slate-200 text-slate-700'
            }`}
          >
            {isWarn ? (
              <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5 text-amber-600" />
            ) : (
              <Info className="w-3.5 h-3.5 shrink-0 mt-0.5 text-slate-500" />
            )}
            <div className="min-w-0">
              <span className="font-mono text-[10px] uppercase tracking-wider mr-1.5 opacity-75">
                {d.code}
              </span>
              <span>{d.message}</span>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function LoadingPanel({ label = 'Loading analytical data…' }: { label?: string }) {
  return (
    <div
      className="bg-white border border-slate-200 rounded-lg p-6 space-y-3 animate-pulse"
      role="status"
      aria-label={label}
    >
      <div className="h-4 w-48 bg-slate-200 rounded" />
      <div className="h-44 w-full bg-slate-100 rounded" />
      <p className="text-xs text-slate-500">{label}</p>
    </div>
  );
}

export function ErrorPanel({ title = 'Analytical Request Failed', message }: { title?: string; message: string }) {
  return (
    <div
      className="bg-red-50 border border-red-200 rounded-lg p-4 flex items-start gap-2.5 text-red-900"
      role="alert"
    >
      <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-red-600" />
      <div>
        <div className="text-xs font-semibold">{title}</div>
        <div className="text-xs mt-0.5 text-red-800">{message}</div>
      </div>
    </div>
  );
}

export function EmptyPanel({ title, message }: { title: string; message: string }) {
  return (
    <div className="bg-slate-50 border border-dashed border-slate-300 rounded-lg p-6 text-center space-y-1">
      <div className="text-sm font-medium text-slate-700">{title}</div>
      <div className="text-xs text-slate-500 max-w-xl mx-auto">{message}</div>
    </div>
  );
}
