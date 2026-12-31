import { Suspense, lazy, useEffect, useState } from 'react';
import {
  AlertTriangle,
  BarChart3,
  Bot,
  Car,
  Compass,
  Database,
  LayoutDashboard,
  Map,
  Menu,
  ShieldCheck,
  SlidersHorizontal,
  ThermometerSun,
  TrainFront,
  Wind,
  X,
} from 'lucide-react';
import { urbanPulseApi } from './api/client';

const OverviewDashboard = lazy(() =>
  import('./pages/OverviewDashboard').then((m) => ({ default: m.OverviewDashboard })),
);
const GeospatialIntelligence = lazy(() =>
  import('./pages/GeospatialIntelligence').then((m) => ({ default: m.GeospatialIntelligence })),
);
const WeatherIntelligence = lazy(() =>
  import('./pages/WeatherIntelligence').then((m) => ({ default: m.WeatherIntelligence })),
);
const AirQualityIntelligence = lazy(() =>
  import('./pages/AirQualityIntelligence').then((m) => ({ default: m.AirQualityIntelligence })),
);
const AirQualityForecasting = lazy(() =>
  import('./pages/AirQualityForecasting').then((m) => ({ default: m.AirQualityForecasting })),
);
const FloodSusceptibility = lazy(() =>
  import('./pages/FloodSusceptibility').then((m) => ({ default: m.FloodSusceptibility })),
);
const AccidentIntelligence = lazy(() =>
  import('./pages/AccidentIntelligence').then((m) => ({ default: m.AccidentIntelligence })),
);
const DataExplorer = lazy(() =>
  import('./pages/DataExplorer').then((m) => ({ default: m.DataExplorer })),
);
const DataQualityLineage = lazy(() =>
  import('./pages/DataQualityLineage').then((m) => ({ default: m.DataQualityLineage })),
);
const ExploratoryIntelligence = lazy(() =>
  import('./pages/ExploratoryIntelligence').then((m) => ({ default: m.ExploratoryIntelligence })),
);
const TrafficIntelligence = lazy(() =>
  import('./pages/TrafficIntelligence').then((m) => ({ default: m.TrafficIntelligence })),
);
const TransitIntelligence = lazy(() =>
  import('./pages/TransitIntelligence').then((m) => ({ default: m.TransitIntelligence })),
);
const ScenarioSimulator = lazy(() =>
  import('./pages/ScenarioSimulator').then((m) => ({ default: m.ScenarioSimulator })),
);
const UrbanAssistant = lazy(() =>
  import('./pages/UrbanAssistant').then((m) => ({ default: m.UrbanAssistant })),
);

export type PageId =
  | 'overview'
  | 'eda'
  | 'traffic'
  | 'transit'
  | 'scenarios'
  | 'assistant'
  | 'geospatial'
  | 'weather'
  | 'air-quality'
  | 'aq-forecast'
  | 'flood'
  | 'accidents'
  | 'explorer'
  | 'quality';

const NAV_ITEMS: Array<{ id: PageId; label: string; icon: typeof LayoutDashboard }> = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'eda', label: 'Exploratory Intelligence', icon: BarChart3 },
  { id: 'traffic', label: 'Traffic Intelligence', icon: Car },
  { id: 'transit', label: 'Transit Forecasting', icon: TrainFront },
  { id: 'scenarios', label: 'Scenario Simulator', icon: SlidersHorizontal },
  { id: 'assistant', label: 'AI Assistant', icon: Bot },
  { id: 'geospatial', label: 'Geospatial Intelligence', icon: Map },
  { id: 'weather', label: 'Weather Intelligence', icon: ThermometerSun },
  { id: 'air-quality', label: 'Air Quality', icon: Wind },
  { id: 'aq-forecast', label: 'AQ Forecasting', icon: Compass },
  { id: 'flood', label: 'Flood Susceptibility', icon: Map },
  { id: 'accidents', label: 'Accident Intelligence', icon: AlertTriangle },
  { id: 'explorer', label: 'Data Explorer', icon: Database },
  { id: 'quality', label: 'Quality & Lineage', icon: ShieldCheck },
];

function PageFallback() {
  return (
    <div className="h-64 rounded-lg bg-white border border-slate-200 animate-pulse" aria-label="Loading page" />
  );
}

export default function App() {
  const [page, setPage] = useState<PageId>('overview');
  const [mobileOpen, setMobileOpen] = useState(false);
  const [apiStatus, setApiStatus] = useState<'checking' | 'connected' | 'disconnected'>('checking');

  useEffect(() => {
    const controller = new AbortController();
    urbanPulseApi
      .getHealth(controller.signal)
      .then((res) => {
        setApiStatus(res.status === 'ok' ? 'connected' : 'disconnected');
      })
      .catch((err) => {
        if ((err as Error)?.name !== 'AbortError') {
          setApiStatus('disconnected');
        }
      });
    return () => controller.abort();
  }, []);

  const currentLabel = NAV_ITEMS.find((n) => n.id === page)?.label ?? 'Overview';

  return (
    <div className="min-h-screen flex bg-[#F4F6F9] text-slate-900">
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/50 lg:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {/* Dark Navy / Charcoal Navigation Rail */}
      <aside
        className={`fixed lg:static inset-y-0 left-0 z-50 w-[236px] shrink-0 bg-[#0F172A] text-slate-200 flex flex-col transition-transform duration-150 ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        }`}
      >
        <div className="h-[52px] px-4 flex items-center justify-between border-b border-slate-800">
          <div className="flex items-center gap-2">
            <Compass className="w-4 h-4 text-sky-400" />
            <span className="text-sm font-semibold tracking-tight text-white">UrbanPulse AI</span>
          </div>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="lg:hidden text-slate-400 hover:text-white"
            aria-label="Close navigation menu"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <nav className="flex-1 px-2.5 py-4 flex flex-col gap-1" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = page === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  setPage(item.id);
                  setMobileOpen(false);
                }}
                aria-current={active ? 'page' : undefined}
                className={`w-full flex items-center gap-2.5 px-3 py-2 rounded text-[13px] font-medium transition-colors text-left ${
                  active
                    ? 'bg-slate-800 text-white border border-slate-700'
                    : 'text-slate-400 hover:text-slate-100 hover:bg-slate-800/50 border border-transparent'
                }`}
              >
                <Icon className={`w-4 h-4 shrink-0 ${active ? 'text-sky-400' : 'text-slate-500'}`} />
                <span className="truncate">{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="px-4 py-3 border-t border-slate-800 text-[11px] font-mono text-slate-400 space-y-1">
          <div>City: Kolkata, WB, IN</div>
          <div className="flex items-center gap-1.5" data-testid="api-status-indicator">
            <span
              className={`w-2 h-2 rounded-full ${
                apiStatus === 'connected'
                  ? 'bg-emerald-400'
                  : apiStatus === 'disconnected'
                  ? 'bg-red-400'
                  : 'bg-amber-400'
              }`}
            />
            <span>
              API:{' '}
              {apiStatus === 'connected'
                ? 'Connected'
                : apiStatus === 'disconnected'
                ? 'Offline'
                : 'Checking…'}
            </span>
          </div>
        </div>
      </aside>

      {/* Main Content Workspace */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="h-[52px] shrink-0 px-4 lg:px-6 bg-white border-b border-slate-200 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="lg:hidden text-slate-600 hover:text-slate-900"
              aria-label="Open navigation menu"
            >
              <Menu className="w-5 h-5" />
            </button>
            <h1 className="text-[15px] font-semibold text-slate-900 truncate">{currentLabel}</h1>
          </div>
          <span className="px-2.5 py-0.5 rounded bg-slate-100 border border-slate-200 text-[11px] font-mono text-slate-600">
            KOLKATA · M2.8
          </span>
        </header>

        <main className="flex-1 p-4 lg:p-6 max-w-[1440px] w-full mx-auto">
          <Suspense fallback={<PageFallback />}>
            {page === 'overview' && <OverviewDashboard />}
            {page === 'eda' && <ExploratoryIntelligence />}
            {page === 'traffic' && <TrafficIntelligence />}
            {page === 'transit' && <TransitIntelligence />}
            {page === 'scenarios' && <ScenarioSimulator />}
            {page === 'assistant' && <UrbanAssistant onNavigate={setPage} />}
            {page === 'geospatial' && <GeospatialIntelligence />}
            {page === 'weather' && <WeatherIntelligence />}
            {page === 'air-quality' && <AirQualityIntelligence />}
            {page === 'aq-forecast' && <AirQualityForecasting />}
            {page === 'flood' && <FloodSusceptibility />}
            {page === 'accidents' && <AccidentIntelligence />}
            {page === 'explorer' && <DataExplorer />}
            {page === 'quality' && <DataQualityLineage />}
          </Suspense>
        </main>
      </div>
    </div>
  );
}
