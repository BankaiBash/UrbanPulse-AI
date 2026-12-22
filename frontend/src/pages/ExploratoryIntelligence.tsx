import { Component, type ErrorInfo, type ReactNode, Suspense, lazy, useState } from 'react';
import { Activity, BarChart2, Clock, GitCompare, MapPin } from 'lucide-react';
import { urbanPulseApi } from '../api/client';
import { useAsyncResource } from '../hooks/useAsyncResource';
import { ErrorPanel, LoadingPanel } from '../components/eda/EdaShared';

class EdaTabErrorBoundary extends Component<
  { children: ReactNode; resetKey: string },
  { errorMessage: string | null }
> {
  state: { errorMessage: string | null } = { errorMessage: null };

  static getDerivedStateFromError(error: Error) {
    return { errorMessage: error.message || 'Unexpected rendering error in analytical tab.' };
  }

  componentDidUpdate(prevProps: { resetKey: string }) {
    if (prevProps.resetKey !== this.props.resetKey && this.state.errorMessage !== null) {
      this.setState({ errorMessage: null });
    }
  }

  componentDidCatch(_error: Error, _info: ErrorInfo) {
    // Error message captured cleanly in state for contained UI display.
  }

  render() {
    if (this.state.errorMessage) {
      return <ErrorPanel title="Analytical Panel Render Error" message={this.state.errorMessage} />;
    }
    return this.props.children;
  }
}

const DistributionsTab = lazy(() =>
  import('../components/eda/DistributionsTab').then((m) => ({ default: m.DistributionsTab })),
);
const RelationshipsTab = lazy(() =>
  import('../components/eda/RelationshipsTab').then((m) => ({ default: m.RelationshipsTab })),
);
const TemporalTab = lazy(() =>
  import('../components/eda/TemporalTab').then((m) => ({ default: m.TemporalTab })),
);
const SpatialEdaTab = lazy(() =>
  import('../components/eda/SpatialEdaTab').then((m) => ({ default: m.SpatialEdaTab })),
);
const AnomaliesQualityTab = lazy(() =>
  import('../components/eda/AnomaliesQualityTab').then((m) => ({ default: m.AnomaliesQualityTab })),
);

export type EdaTabId = 'distributions' | 'relationships' | 'temporal' | 'spatial' | 'anomalies';

const TABS: Array<{ id: EdaTabId; label: string; icon: typeof BarChart2 }> = [
  { id: 'distributions', label: 'Distributions', icon: BarChart2 },
  { id: 'relationships', label: 'Relationships', icon: GitCompare },
  { id: 'temporal', label: 'Temporal Intelligence', icon: Clock },
  { id: 'spatial', label: 'Spatial EDI', icon: MapPin },
  { id: 'anomalies', label: 'Anomalies & Quality', icon: Activity },
];

export function ExploratoryIntelligence() {
  const [activeTab, setActiveTab] = useState<EdaTabId>('distributions');
  const overviewState = useAsyncResource(
    (signal) => urbanPulseApi.getEdaOverview('pilot_jan_2025', signal),
    [],
  );

  return (
    <div className="space-y-4">
      {/* Compact Header & Scope Summary Strip */}
      <div className="bg-white border border-slate-200 rounded-lg px-4 py-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">
            Exploratory Data Intelligence — Kolkata
          </h2>
          <p className="text-xs text-slate-500">
            Real warehouse statistical, temporal, spatial, and anomaly analysis with strict provenance separation.
          </p>
        </div>
        {overviewState.data && (
          <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono text-slate-600">
            <span className="px-2 py-0.5 rounded bg-slate-100 border border-slate-200">
              {overviewState.data.scopes.length} Scopes
            </span>
            <span className="px-2 py-0.5 rounded bg-amber-50 border border-amber-200 text-amber-800">
              OpenAQ: PENDING_CREDENTIALS
            </span>
            <span className="px-2 py-0.5 rounded bg-slate-100 border border-slate-200">
              OSM: UNAVAILABLE (NULL)
            </span>
          </div>
        )}
      </div>

      {/* Accessible Tab Bar */}
      <div
        role="tablist"
        aria-label="Exploratory Intelligence analytical sections"
        className="flex flex-wrap gap-1.5 border-b border-slate-200 pb-2"
      >
        {TABS.map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              id={`eda-tab-${tab.id}`}
              aria-selected={active}
              aria-controls={`eda-panel-${tab.id}`}
              onClick={() => setActiveTab(tab.id)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-colors ${
                active
                  ? 'bg-[#0F172A] text-white'
                  : 'bg-white border border-slate-200 text-slate-700 hover:bg-slate-50'
              }`}
            >
              <Icon className={`w-3.5 h-3.5 ${active ? 'text-sky-400' : 'text-slate-400'}`} />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {/* Active Analytical Panel */}
      <div role="tabpanel" id={`eda-panel-${activeTab}`} aria-labelledby={`eda-tab-${activeTab}`}>
        <EdaTabErrorBoundary resetKey={activeTab}>
          <Suspense fallback={<LoadingPanel label="Loading analytical module…" />}>
            {activeTab === 'distributions' && <DistributionsTab />}
            {activeTab === 'relationships' && <RelationshipsTab />}
            {activeTab === 'temporal' && <TemporalTab />}
            {activeTab === 'spatial' && <SpatialEdaTab />}
            {activeTab === 'anomalies' && <AnomaliesQualityTab />}
          </Suspense>
        </EdaTabErrorBoundary>
      </div>
    </div>
  );
}
