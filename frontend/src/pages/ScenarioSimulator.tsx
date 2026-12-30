import { useEffect, useMemo, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AlertTriangle, CheckCircle2, Info, Play, Plus, RotateCcw, ShieldAlert, Trash2 } from 'lucide-react';
import { urbanPulseApi } from '../api/client';
import type {
  DomainCatalogEntry,
  PerturbationOp,
  PerturbationSpec,
  PlausibilityTier,
  ScenarioCatalog,
  ScenarioCompareResult,
  ScenarioDomain,
  ScenarioResult,
  ScenarioVariantSpec,
  ShockMode,
  VariableSpec,
} from '../types/scenarios';
import type { TransitStationItem } from '../types/transit';
import type { TrafficSensorRecord } from '../types/traffic';

interface DraftControl {
  enabled: boolean;
  op: PerturbationOp;
  value: string;
}

function tierBadgeClass(tier: PlausibilityTier): string {
  if (tier === 'IN_DISTRIBUTION') return 'bg-emerald-50 text-emerald-700 border-emerald-200';
  if (tier === 'TAIL_DISTRIBUTION') return 'bg-amber-50 text-amber-800 border-amber-200';
  return 'bg-red-50 text-red-700 border-red-200';
}

function tierLabel(tier: PlausibilityTier): string {
  if (tier === 'IN_DISTRIBUTION') return 'In-Distribution (p5–p95)';
  if (tier === 'TAIL_DISTRIBUTION') return 'Training Tail';
  return 'Out-of-Distribution';
}

function formatNum(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return 'N/A';
  return value.toFixed(digits);
}

function formatSigned(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return 'N/A';
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(digits)}`;
}

function shortUtc(ts: string): string {
  return ts.replace('T', ' ').slice(0, 16) + 'Z';
}

function validateControl(
  variable: VariableSpec,
  draft: DraftControl,
  baselineVal: number | null | undefined,
): string | null {
  if (!draft.enabled) return null;
  if (draft.value.trim() === '') return 'Enter a finite numeric value.';
  const parsed = Number(draft.value);
  if (!Number.isFinite(parsed)) return 'Value must be finite (no NaN or Infinity).';
  if (variable.name === 'is_us_federal_holiday' && parsed !== 0 && parsed !== 1) {
    return 'Must be exactly 0 or 1.';
  }

  let projected = parsed;
  if (draft.op === 'delta') {
    if (baselineVal === null || baselineVal === undefined) {
      return 'Baseline value is missing; cannot apply delta.';
    }
    projected = baselineVal + parsed;
  } else if (draft.op === 'pct_delta') {
    if (baselineVal === null || baselineVal === undefined) {
      return 'Baseline value is missing; cannot apply % delta.';
    }
    projected = baselineVal * (1 + parsed / 100);
  }

  if (projected < variable.physical_min || projected > variable.physical_max) {
    return `Result ${projected.toFixed(2)} ${variable.unit} violates physical bounds [${variable.physical_min}, ${variable.physical_max}] ${variable.unit}.`;
  }
  return null;
}

export function ScenarioSimulator() {
  const [catalog, setCatalog] = useState<ScenarioCatalog | null>(null);
  const [loadingCatalog, setLoadingCatalog] = useState(true);
  const [catalogError, setCatalogError] = useState<string | null>(null);

  const [domain, setDomain] = useState<ScenarioDomain>('nyc_transit');
  const [pollutant, setPollutant] = useState<string>('pm25');
  const [nycStations, setNycStations] = useState<TransitStationItem[]>([]);
  const [laSensors, setLaSensors] = useState<TrafficSensorRecord[]>([]);

  const [entityId, setEntityId] = useState<string>('611');
  const [horizon, setHorizon] = useState<number>(6);
  const [originUtc, setOriginUtc] = useState<string>('');
  const [mode, setMode] = useState<ShockMode>('origin_only');
  const [includeXai, setIncludeXai] = useState<boolean>(true);

  const [drafts, setDrafts] = useState<Record<string, DraftControl>>({});
  const [variantName, setVariantName] = useState<string>('');
  const [savedVariants, setSavedVariants] = useState<ScenarioVariantSpec[]>([]);

  const [baseline, setBaseline] = useState<ScenarioResult | null>(null);
  const [loadingBaseline, setLoadingBaseline] = useState(false);
  const [baselineError, setBaselineError] = useState<string | null>(null);

  const [simResult, setSimResult] = useState<ScenarioResult | null>(null);
  const [loadingSim, setLoadingSim] = useState(false);
  const [simError, setSimError] = useState<string | null>(null);

  const [compareResult, setCompareResult] = useState<ScenarioCompareResult | null>(null);
  const [loadingCompare, setLoadingCompare] = useState(false);
  const [compareError, setCompareError] = useState<string | null>(null);

  // Initial load of catalog + entity lists
  useEffect(() => {
    const controller = new AbortController();
    setLoadingCatalog(true);
    setCatalogError(null);
    urbanPulseApi
      .getScenarioCatalog(pollutant, controller.signal)
      .then((cat) => setCatalog(cat))
      .catch((err: unknown) => {
        if ((err as { name?: string })?.name !== 'AbortError') {
          setCatalogError(err instanceof Error ? err.message : 'Failed to load scenario catalog.');
        }
      })
      .finally(() => setLoadingCatalog(false));

    return () => controller.abort();
  }, [pollutant]);

  useEffect(() => {
    const controller = new AbortController();
    urbanPulseApi
      .getTransitStations({ limit: 500, signal: controller.signal })
      .then((res) => {
        setNycStations(res.stations);
      })
      .catch(() => {
        // fallback retains current selection
      });
    urbanPulseApi
      .getTrafficSensors('metr_la', { limit: 250, signal: controller.signal })
      .then((res) => {
        setLaSensors(res.sensors);
      })
      .catch(() => {
        // fallback retains current selection
      });
    return () => controller.abort();
  }, []);

  const domainEntry: DomainCatalogEntry | undefined = useMemo(
    () => catalog?.domains.find((d) => d.domain === domain),
    [catalog, domain],
  );

  // Reset controls & stale results when switching domain
  const handleDomainSwitch = (nextDomain: ScenarioDomain) => {
    if (nextDomain === domain) return;
    setDomain(nextDomain);
    setOriginUtc('');
    setMode('origin_only');
    setDrafts({});
    setSavedVariants([]);
    setVariantName('');
    setBaseline(null);
    setSimResult(null);
    setCompareResult(null);
    setBaselineError(null);
    setSimError(null);
    setCompareError(null);

    if (nextDomain === 'nyc_transit') {
      const preferred = nycStations.find((s) => s.station_complex_id === '611');
      setEntityId(preferred?.station_complex_id ?? nycStations[0]?.station_complex_id ?? '611');
      setHorizon(6);
      setIncludeXai(true);
    } else if (nextDomain === 'kolkata_air_quality') {
      setEntityId('cams_grid_kolkata');
      setHorizon(1);
      setIncludeXai(false);
    } else {
      const preferred = laSensors.find((s) => s.sensor_id === '716328');
      setEntityId(preferred?.sensor_id ?? laSensors[0]?.sensor_id ?? '716328');
      setHorizon(30);
      setIncludeXai(false);
    }
  };

  // Clear stale scenario/comparison results whenever baseline configuration changes
  useEffect(() => {
    setSimResult(null);
    setCompareResult(null);
    setSimError(null);
    setCompareError(null);
    setSavedVariants([]);
  }, [domain, entityId, pollutant, horizon, originUtc]);

  // Auto-fetch verified baseline conditions (zero perturbations)
  useEffect(() => {
    if (!domainEntry || !entityId) return;
    if (!domainEntry.supported_horizons.includes(horizon)) return;

    const controller = new AbortController();
    setLoadingBaseline(true);
    setBaselineError(null);
    setBaseline(null);

    urbanPulseApi
      .postScenarioSimulate(
        {
          domain,
          entity_id: entityId,
          horizon,
          pollutant: domain === 'kolkata_air_quality' ? pollutant : undefined,
          origin_timestamp_utc: originUtc.trim() || undefined,
          mode: 'origin_only',
          include_xai: false,
          perturbations: [],
        },
        controller.signal,
      )
      .then((res) => setBaseline(res))
      .catch((err: unknown) => {
        if ((err as { name?: string })?.name !== 'AbortError') {
          setBaselineError(err instanceof Error ? err.message : 'Failed to load baseline conditions.');
        }
      })
      .finally(() => setLoadingBaseline(false));

    return () => controller.abort();
  }, [domainEntry, domain, entityId, pollutant, horizon, originUtc]);

  // Initialize draft entries from catalog variables
  const getDraft = (v: VariableSpec): DraftControl => {
    return (
      drafts[v.name] ?? {
        enabled: false,
        op: v.allowed_ops[0] ?? 'delta',
        value: v.name === 'is_us_federal_holiday' ? '1' : '0',
      }
    );
  };

  const updateDraft = (v: VariableSpec, patch: Partial<DraftControl>) => {
    setDrafts((prev) => {
      const cur = prev[v.name] ?? {
        enabled: false,
        op: v.allowed_ops[0] ?? 'delta',
        value: v.name === 'is_us_federal_holiday' ? '1' : '0',
      };
      return { ...prev, [v.name]: { ...cur, ...patch } };
    });
  };

  const validationErrors = useMemo(() => {
    const errs: Record<string, string> = {};
    if (!domainEntry) return errs;
    for (const v of domainEntry.variables) {
      const err = validateControl(v, getDraft(v), baseline?.baseline_features[v.name]);
      if (err) errs[v.name] = err;
    }
    return errs;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [domainEntry, drafts, baseline]);

  const activePerturbations = useMemo<PerturbationSpec[]>(() => {
    if (!domainEntry) return [];
    const list: PerturbationSpec[] = [];
    for (const v of domainEntry.variables) {
      const d = getDraft(v);
      if (!d.enabled) continue;
      const num = Number(d.value);
      if (!Number.isFinite(num)) continue;
      list.push({ feature: v.name, op: d.op, value: num });
    }
    return list;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [domainEntry, drafts]);

  const hasValidationErrors = Object.keys(validationErrors).length > 0;

  const handleResetScenario = () => {
    setDrafts({});
    setSimResult(null);
    setSimError(null);
  };

  const handleRunSimulation = async () => {
    if (!domainEntry || hasValidationErrors) return;
    setLoadingSim(true);
    setSimError(null);
    try {
      const res = await urbanPulseApi.postScenarioSimulate({
        domain,
        entity_id: entityId,
        horizon,
        pollutant: domain === 'kolkata_air_quality' ? pollutant : undefined,
        origin_timestamp_utc: originUtc.trim() || undefined,
        mode,
        include_xai: domainEntry.xai_supported ? includeXai : false,
        perturbations: activePerturbations,
      });
      setSimResult(res);
    } catch (err: unknown) {
      setSimError(err instanceof Error ? err.message : 'Simulation failed.');
      setSimResult(null);
    } finally {
      setLoadingSim(false);
    }
  };

  const handleAddVariant = () => {
    if (savedVariants.length >= 4 || hasValidationErrors) return;
    const label = variantName.trim() || `Scenario ${savedVariants.length + 1}`;
    if (savedVariants.some((s) => s.name.toLowerCase() === label.toLowerCase())) {
      setCompareError(`Variant name "${label}" already exists. Choose a unique name.`);
      return;
    }
    setCompareError(null);
    setSavedVariants((prev) => [
      ...prev,
      { name: label, mode, perturbations: activePerturbations.map((p) => ({ ...p })) },
    ]);
    setVariantName('');
  };

  const handleRunCompare = async () => {
    if (!domainEntry || savedVariants.length === 0) return;
    setLoadingCompare(true);
    setCompareError(null);
    try {
      const res = await urbanPulseApi.postScenarioCompare({
        domain,
        entity_id: entityId,
        horizon,
        pollutant: domain === 'kolkata_air_quality' ? pollutant : undefined,
        origin_timestamp_utc: baseline?.provenance.origin_timestamp_utc ?? (originUtc.trim() || undefined),
        include_xai: false,
        scenarios: savedVariants,
      });
      setCompareResult(res);
    } catch (err: unknown) {
      setCompareError(err instanceof Error ? err.message : 'Scenario comparison failed.');
      setCompareResult(null);
    } finally {
      setLoadingCompare(false);
    }
  };

  const comparisonChartData = simResult
    ? [
        { name: 'Baseline', value: simResult.baseline_prediction },
        { name: 'Scenario', value: simResult.scenario_prediction },
      ]
    : [];

  const multiCompareChartData = compareResult
    ? [
        { name: 'Baseline', value: compareResult.baseline_prediction, isBase: true },
        ...compareResult.comparisons.map((c) => ({
          name: c.name,
          value: c.result.scenario_prediction,
          isBase: false,
        })),
      ]
    : [];

  const xaiChartData =
    simResult?.xai_comparison?.top_shifts.slice(0, 8).map((s) => ({
      feature: s.label.length > 26 ? `${s.label.slice(0, 24)}…` : s.label,
      delta: Number(s.delta_contribution.toFixed(4)),
      display: s.delta_display,
      direction: s.direction,
    })) ?? [];

  if (loadingCatalog && !catalog) {
    return (
      <div className="space-y-4">
        <div className="h-24 rounded-lg bg-white border border-slate-200 animate-pulse" />
        <div className="h-64 rounded-lg bg-white border border-slate-200 animate-pulse" />
      </div>
    );
  }

  if (catalogError && !catalog) {
    return (
      <div className="rounded-lg bg-red-50 border border-red-200 p-4 text-sm text-red-700">
        <div className="font-semibold mb-1">Scenario Catalog Unavailable</div>
        <p>{catalogError}</p>
      </div>
    );
  }

  return (
    <div className="space-y-5 min-w-0">
      {/* Domain Tabs & Persistent Non-Causality Banner */}
      <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Urban What-if Scenario Simulator</h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Read-only sensitivity analysis using verified M7, M4, and M3 models (no retraining).
            </p>
          </div>
          <div className="flex flex-wrap gap-2" role="tablist" aria-label="Scenario domains">
            {catalog?.domains.map((d) => {
              const active = d.domain === domain;
              return (
                <button
                  key={d.domain}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => handleDomainSwitch(d.domain)}
                  className={`px-3 py-1.5 rounded text-xs font-medium border transition-colors ${
                    active
                      ? 'bg-[#0F172A] text-white border-[#0F172A]'
                      : 'bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100'
                  }`}
                >
                  {d.domain === 'nyc_transit'
                    ? 'NYC MTA Transit'
                    : d.domain === 'kolkata_air_quality'
                    ? 'Kolkata Air Quality'
                    : 'LA Traffic (METR-LA)'}
                </button>
              );
            })}
          </div>
        </div>

        {/* Non-causality & geography disclosure */}
        <div className="rounded-md bg-amber-50 border border-amber-200 px-3 py-2 text-xs text-amber-900 flex items-start gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-600" />
          <div className="space-y-0.5 min-w-0">
            <div className="font-medium">
              {catalog?.estimation_disclaimer}
            </div>
            {domainEntry && (
              <div className="text-amber-800">
                Active scope: <strong>{domainEntry.city_label}</strong> ·{' '}
                <span className="font-mono">{domainEntry.data_type}</span> · Tier:{' '}
                <span className="font-mono">{domainEntry.support_tier}</span>
                {domainEntry.domain === 'nyc_transit' && ' · Does NOT represent Kolkata transit demand.'}
                {domainEntry.domain === 'la_traffic' && ' · Does NOT represent Kolkata traffic.'}
                {domainEntry.domain === 'kolkata_air_quality' &&
                  ' · CAMS ~45 km model-derived grid; 21/24 ML tasks underperformed baselines.'}
              </div>
            )}
          </div>
        </div>
        {catalog?.empirical_bounds_available === false && catalog.empirical_bounds_note && (
          <div
            className="rounded-md bg-sky-50 border border-sky-200 px-3 py-2 text-xs text-sky-900 flex items-start gap-2"
            role="status"
          >
            <Info className="w-4 h-4 shrink-0 mt-0.5 text-sky-600" />
            <div>{catalog.empirical_bounds_note}</div>
          </div>
        )}
      </section>

      {/* Baseline Configuration */}
      {domainEntry && (
        <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-900">1. Baseline Configuration</h3>
            {baseline && (
              <span className="text-xs font-mono text-slate-500">
                Origin: {shortUtc(baseline.provenance.origin_timestamp_utc)} · Model:{' '}
                {baseline.provenance.model_name}
              </span>
            )}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
            {/* Entity Selector */}
            <label className="block text-xs text-slate-600 space-y-1">
              <span className="font-medium text-slate-700">
                {domain === 'nyc_transit'
                  ? 'NYC Station Complex'
                  : domain === 'kolkata_air_quality'
                  ? 'Kolkata AQ Grid Point'
                  : 'METR-LA Sensor'}
              </span>
              {domain === 'nyc_transit' ? (
                <select
                  aria-label="NYC station"
                  value={entityId}
                  onChange={(e) => setEntityId(e.target.value)}
                  className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                >
                  {nycStations.length === 0 && <option value={entityId}>{entityId}</option>}
                  {nycStations.map((s) => (
                    <option key={s.station_complex_id} value={s.station_complex_id}>
                      {s.station_complex} ({s.borough}) [{s.station_complex_id}]
                    </option>
                  ))}
                </select>
              ) : domain === 'la_traffic' ? (
                <select
                  aria-label="LA traffic sensor"
                  value={entityId}
                  onChange={(e) => setEntityId(e.target.value)}
                  className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                >
                  {laSensors.length === 0 && <option value={entityId}>{entityId}</option>}
                  {laSensors.map((s) => (
                    <option key={s.sensor_id} value={s.sensor_id}>
                      Sensor {s.sensor_id} (#{s.sensor_index})
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type="text"
                  value={entityId}
                  readOnly
                  aria-label="Kolkata AQ station"
                  className="w-full rounded border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-mono text-slate-700"
                />
              )}
            </label>

            {/* Pollutant Selector for Kolkata AQ */}
            {domain === 'kolkata_air_quality' && (
              <label className="block text-xs text-slate-600 space-y-1">
                <span className="font-medium text-slate-700">Pollutant</span>
                <select
                  aria-label="Pollutant"
                  value={pollutant}
                  onChange={(e) => setPollutant(e.target.value)}
                  className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900 uppercase"
                >
                  {domainEntry.pollutants.map((p) => (
                    <option key={p} value={p}>
                      {p.toUpperCase()}
                    </option>
                  ))}
                </select>
              </label>
            )}

            {/* Horizon Selector */}
            <label className="block text-xs text-slate-600 space-y-1">
              <span className="font-medium text-slate-700">
                Forecast Horizon ({domainEntry.horizon_unit})
              </span>
              <select
                aria-label="Forecast horizon"
                value={horizon}
                onChange={(e) => setHorizon(Number(e.target.value))}
                className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
              >
                {domainEntry.supported_horizons.map((h) => (
                  <option key={h} value={h}>
                    +{h} {domainEntry.horizon_unit === 'hours' ? 'h' : 'min'}
                  </option>
                ))}
              </select>
            </label>

            {/* Shock Mode */}
            <label className="block text-xs text-slate-600 space-y-1">
              <span className="font-medium text-slate-700">Shock Mode</span>
              <select
                aria-label="Shock mode"
                value={mode}
                onChange={(e) => setMode(e.target.value as ShockMode)}
                className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
              >
                <option value="origin_only">Origin Only (single step t)</option>
                <option value="sustained_window">Sustained Window (trailing lags)</option>
              </select>
            </label>

            {/* Optional Origin Timestamp */}
            <label className="block text-xs text-slate-600 space-y-1">
              <span className="font-medium text-slate-700">Origin UTC (optional)</span>
              <input
                type="text"
                placeholder="Latest valid origin"
                value={originUtc}
                onChange={(e) => setOriginUtc(e.target.value)}
                aria-label="Origin timestamp UTC"
                className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-mono text-slate-900"
              />
            </label>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            {domainEntry.xai_supported ? (
              <label className="inline-flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeXai}
                  onChange={(e) => setIncludeXai(e.target.checked)}
                  className="rounded border-slate-300"
                />
                <span>Include M8 local tree-path attribution shifts (non-causal)</span>
              </label>
            ) : (
              <span className="text-xs text-slate-500">
                M8 local tree-path XAI attribution shifts are available for NYC MTA Transit only.
              </span>
            )}

            {loadingBaseline && (
              <span className="text-xs text-sky-700 font-medium">Loading verified baseline…</span>
            )}
            {baseline && !loadingBaseline && (
              <span className="text-xs text-emerald-700 font-medium inline-flex items-center gap-1">
                <CheckCircle2 className="w-3.5 h-3.5" />
                Baseline prediction: <strong className="font-mono">{formatNum(baseline.baseline_prediction)}</strong>{' '}
                {baseline.unit}
              </span>
            )}
          </div>

          {baselineError && (
            <div className="rounded bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700">
              {baselineError}
            </div>
          )}
        </section>
      )}

      {/* Dynamic Catalog Scenario Controls */}
      {domainEntry && (
        <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                2. Scenario Input Controls (Generated from API Catalog)
              </h3>
              <p className="text-xs text-slate-500">
                Enable variables to perturb relative to the verified historical baseline. Empirical ranges reflect training data only.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={handleResetScenario}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-slate-300 bg-white text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                Reset Scenario
              </button>
              <button
                type="button"
                onClick={handleRunSimulation}
                disabled={loadingSim || loadingBaseline || !baseline || hasValidationErrors}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded bg-[#0F172A] text-white text-xs font-medium hover:bg-slate-800 disabled:opacity-50"
              >
                <Play className="w-3.5 h-3.5" />
                {loadingSim ? 'Running…' : 'Run Simulation'}
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {domainEntry.variables.map((v) => {
              const draft = getDraft(v);
              const baseVal = baseline?.baseline_features[v.name];
              const errMsg = validationErrors[v.name];
              const er = v.empirical_range;

              return (
                <div
                  key={v.name}
                  className={`rounded-md border p-3 space-y-2 transition-colors ${
                    errMsg
                      ? 'border-red-300 bg-red-50/40'
                      : draft.enabled
                      ? 'border-sky-300 bg-sky-50/30'
                      : 'border-slate-200 bg-slate-50/40'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <label className="inline-flex items-center gap-2 cursor-pointer min-w-0">
                      <input
                        type="checkbox"
                        checked={draft.enabled}
                        onChange={(e) => updateDraft(v, { enabled: e.target.checked })}
                        aria-label={`Enable ${v.label}`}
                        className="rounded border-slate-300"
                      />
                      <span className="text-xs font-semibold text-slate-800 truncate">{v.label}</span>
                    </label>
                    <span className="text-[11px] font-mono text-slate-500 shrink-0">{v.unit}</span>
                  </div>

                  <div className="flex items-center justify-between text-[11px] text-slate-600 font-mono">
                    <span>Base: {formatNum(baseVal)}</span>
                    <span>
                      Phys: [{v.physical_min}, {v.physical_max}]
                    </span>
                  </div>

                  {er && (
                    <div className="text-[11px] text-slate-500 font-mono">
                      Train p5–p95: [{er.p5.toFixed(1)}, {er.p95.toFixed(1)}] · min–max: [{er.min.toFixed(1)},{' '}
                      {er.max.toFixed(1)}]
                    </div>
                  )}

                  <div className="flex items-center gap-2">
                    <select
                      aria-label={`${v.label} operation`}
                      value={draft.op}
                      disabled={!draft.enabled || v.allowed_ops.length === 1}
                      onChange={(e) => updateDraft(v, { op: e.target.value as PerturbationOp })}
                      className="rounded border border-slate-300 bg-white px-2 py-1 text-xs text-slate-800 disabled:opacity-60"
                    >
                      {v.allowed_ops.map((op) => (
                        <option key={op} value={op}>
                          {op === 'delta' ? 'Δ' : op === 'pct_delta' ? '% Δ' : 'Set'}
                        </option>
                      ))}
                    </select>
                    {v.name === 'is_us_federal_holiday' ? (
                      <select
                        aria-label={`${v.label} value`}
                        value={draft.value}
                        disabled={!draft.enabled}
                        onChange={(e) => updateDraft(v, { value: e.target.value })}
                        className="flex-1 min-w-0 rounded border border-slate-300 bg-white px-2 py-1 text-xs font-mono text-slate-900 disabled:opacity-60"
                      >
                        <option value="0">0 (Non-Holiday)</option>
                        <option value="1">1 (Federal Holiday)</option>
                      </select>
                    ) : (
                      <input
                        type="number"
                        step="any"
                        aria-label={`${v.label} value`}
                        value={draft.value}
                        disabled={!draft.enabled}
                        onChange={(e) => updateDraft(v, { value: e.target.value })}
                        className="flex-1 min-w-0 rounded border border-slate-300 bg-white px-2 py-1 text-xs font-mono text-slate-900 disabled:opacity-60"
                      />
                    )}
                  </div>

                  {v.coupled_outputs.length > 0 && (
                    <div className="text-[10px] text-slate-500">
                      Coupled: <span className="font-mono">{v.coupled_outputs.slice(0, 3).join(', ')}</span>
                      {v.coupled_outputs.length > 3 ? ` +${v.coupled_outputs.length - 3} more` : ''}
                    </div>
                  )}

                  {errMsg && (
                    <div className="text-[11px] text-red-700 font-medium" role="alert">
                      {errMsg}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {simError && (
            <div className="rounded bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700" role="alert">
              {simError}
            </div>
          )}
        </section>
      )}

      {/* Simulation Results */}
      {simResult ? (
        <section className="space-y-4">
          {/* KPI Summary Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
            <div className="bg-white border border-slate-200 rounded-lg p-3.5">
              <div className="text-xs text-slate-500">Baseline Prediction</div>
              <div className="text-xl font-semibold font-mono text-slate-900 mt-1">
                {formatNum(simResult.baseline_prediction)}
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">{simResult.unit}</div>
            </div>
            <div className="bg-white border border-slate-200 rounded-lg p-3.5">
              <div className="text-xs text-slate-500">Scenario Prediction</div>
              <div className="text-xl font-semibold font-mono text-sky-700 mt-1">
                {formatNum(simResult.scenario_prediction)}
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">{simResult.unit}</div>
            </div>
            <div className="bg-white border border-slate-200 rounded-lg p-3.5">
              <div className="text-xs text-slate-500">Absolute Change</div>
              <div className="text-xl font-semibold font-mono text-slate-900 mt-1">
                {formatSigned(simResult.absolute_difference)}
              </div>
              <div className="text-[11px] text-slate-500 mt-0.5">
                {simResult.percentage_difference !== null
                  ? `${formatSigned(simResult.percentage_difference)}%`
                  : simResult.percentage_note ?? 'N/A (near-zero baseline)'}
              </div>
            </div>
            <div className="bg-white border border-slate-200 rounded-lg p-3.5">
              <div className="text-xs text-slate-500">Plausibility Assessment</div>
              <div className="mt-1.5">
                <span
                  className={`inline-block px-2 py-0.5 rounded border text-xs font-medium ${tierBadgeClass(
                    simResult.plausibility_tier,
                  )}`}
                >
                  {tierLabel(simResult.plausibility_tier)}
                </span>
              </div>
              <div className="text-[11px] text-slate-500 mt-1">
                {simResult.changed_features.length} feature(s) changed
              </div>
            </div>
          </div>

          {/* Charts: Baseline vs Scenario & M8 XAI Shift */}
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <div className="bg-white border border-slate-200 rounded-lg p-4 min-w-0">
              <h3 className="text-sm font-semibold text-slate-900 mb-3">
                Baseline vs Scenario ({simResult.unit})
              </h3>
              <div className="h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={comparisonChartData} margin={{ top: 10, right: 20, left: 10, bottom: 5 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                    <XAxis dataKey="name" tick={{ fontSize: 12 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Bar dataKey="value" radius={[4, 4, 0, 0]}>
                      <Cell fill="#475569" />
                      <Cell fill="#0284C7" />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            {simResult.xai_comparison && (
              <div className="bg-white border border-slate-200 rounded-lg p-4 min-w-0">
                <h3 className="text-sm font-semibold text-slate-900">
                  M8 Local Attribution Shifts (Non-Causal)
                </h3>
                <p className="text-[11px] text-slate-500 mb-3">
                  Tree-path Saabas contribution change (Scenario − Baseline, {simResult.unit}).
                </p>
                <div className="h-60 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={xaiChartData}
                      layout="vertical"
                      margin={{ top: 5, right: 20, left: 10, bottom: 5 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                      <XAxis type="number" tick={{ fontSize: 11 }} />
                      <YAxis type="category" dataKey="feature" width={140} tick={{ fontSize: 10 }} />
                      <Tooltip />
                      <ReferenceLine x={0} stroke="#64748B" />
                      <Bar dataKey="delta" radius={[0, 3, 3, 0]}>
                        {xaiChartData.map((item, idx) => (
                          <Cell
                            key={`${item.feature}-${idx}`}
                            fill={item.delta >= 0 ? '#059669' : '#DC2626'}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}
          </div>

          {/* Warnings */}
          {simResult.warnings.length > 0 && (
            <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-2">
              <h3 className="text-sm font-semibold text-slate-900">Distribution & Plausibility Warnings</h3>
              {simResult.warnings.map((w, i) => (
                <div
                  key={`${w.code}-${i}`}
                  className={`rounded border px-3 py-2 text-xs flex items-start gap-2 ${
                    w.severity === 'OOD'
                      ? 'bg-red-50 border-red-200 text-red-800'
                      : w.severity === 'WARNING'
                      ? 'bg-amber-50 border-amber-200 text-amber-800'
                      : 'bg-sky-50 border-sky-200 text-sky-800'
                  }`}
                >
                  <Info className="w-4 h-4 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-mono font-semibold mr-1.5">{w.code}</span>
                    {w.message}
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Changed Features Breakdown Table */}
          <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
            <h3 className="text-sm font-semibold text-slate-900">Changed Feature Breakdown</h3>
            {simResult.changed_features.length === 0 ? (
              <p className="text-xs text-slate-500">
                No features differed from baseline (zero-change parity run).
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left border-collapse">
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500">
                      <th className="py-2 pr-3 font-medium">Feature</th>
                      <th className="py-2 pr-3 font-medium">Origin</th>
                      <th className="py-2 pr-3 font-medium text-right">Baseline</th>
                      <th className="py-2 pr-3 font-medium text-right">Scenario</th>
                      <th className="py-2 font-medium text-right">Delta</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 font-mono">
                    {simResult.changed_features.map((cf) => (
                      <tr key={cf.feature}>
                        <td className="py-1.5 pr-3 font-sans text-slate-800">
                          {cf.label} <span className="text-slate-400 font-mono">({cf.feature})</span>
                        </td>
                        <td className="py-1.5 pr-3">
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-sans font-medium ${
                              cf.origin === 'user_perturbed'
                                ? 'bg-sky-50 text-sky-700 border border-sky-200'
                                : 'bg-slate-100 text-slate-700 border border-slate-200'
                            }`}
                          >
                            {cf.origin === 'user_perturbed' ? 'User' : 'Derived'}
                          </span>
                        </td>
                        <td className="py-1.5 pr-3 text-right">{formatNum(cf.baseline_value)}</td>
                        <td className="py-1.5 pr-3 text-right text-sky-700">{formatNum(cf.scenario_value)}</td>
                        <td className="py-1.5 text-right">{formatSigned(cf.delta)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Provenance & Limitations */}
          <div className="bg-slate-50 border border-slate-200 rounded-lg p-4 text-xs text-slate-700 space-y-2">
            <div className="font-semibold text-slate-900">Model Provenance & Scientific Limitations</div>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2 font-mono text-[11px]">
              <div>Model: {simResult.provenance.model_name}</div>
              <div>Version: {simResult.provenance.model_version}</div>
              <div>SHA-256: {simResult.provenance.artifact_sha256.slice(0, 12)}…</div>
              <div>Origin: {shortUtc(simResult.provenance.origin_timestamp_utc)}</div>
              <div>Target: {shortUtc(simResult.provenance.target_timestamp_utc)}</div>
              <div>City: {simResult.provenance.city_label}</div>
            </div>
            <ul className="list-disc pl-5 space-y-0.5 text-slate-600">
              {simResult.limitations.map((lim, i) => (
                <li key={i}>{lim}</li>
              ))}
            </ul>
          </div>
        </section>
      ) : (
        <section className="bg-white border border-dashed border-slate-300 rounded-lg p-6 text-center text-xs text-slate-500">
          Configure baseline conditions, enable one or more catalog variables above, and click{' '}
          <strong>Run Simulation</strong> to compute a model-based sensitivity estimate.
        </section>
      )}

      {/* Multi-Scenario Comparison (up to 4 variants vs shared baseline) */}
      <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">
              3. Shared-Baseline Scenario Comparison (Max 4 Variants)
            </h3>
            <p className="text-xs text-slate-500">
              Save the current control configuration as a named variant and compare against the exact same baseline and model version.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              placeholder="Variant name (e.g., Storm)"
              value={variantName}
              onChange={(e) => setVariantName(e.target.value)}
              aria-label="Comparison variant name"
              className="rounded border border-slate-300 px-2.5 py-1.5 text-xs text-slate-900"
            />
            <button
              type="button"
              onClick={handleAddVariant}
              disabled={savedVariants.length >= 4 || hasValidationErrors || !baseline}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded border border-slate-300 bg-white text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <Plus className="w-3.5 h-3.5" />
              Save Variant
            </button>
            <button
              type="button"
              onClick={handleRunCompare}
              disabled={loadingCompare || savedVariants.length === 0 || !baseline}
              className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded bg-sky-700 text-white text-xs font-medium hover:bg-sky-800 disabled:opacity-50"
            >
              {loadingCompare ? 'Comparing…' : 'Compare Scenarios'}
            </button>
          </div>
        </div>

        {savedVariants.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {savedVariants.map((sv) => (
              <span
                key={sv.name}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-100 border border-slate-200 text-xs text-slate-800"
              >
                <span className="font-medium">{sv.name}</span>
                <span className="text-slate-500">({sv.perturbations.length} edit)</span>
                <button
                  type="button"
                  onClick={() => setSavedVariants((prev) => prev.filter((item) => item.name !== sv.name))}
                  aria-label={`Remove ${sv.name}`}
                  className="text-slate-400 hover:text-red-600"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </span>
            ))}
          </div>
        )}

        {compareError && (
          <div className="rounded bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700" role="alert">
            {compareError}
          </div>
        )}

        {compareResult && (
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 pt-1">
            <div className="h-56 w-full min-w-0">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={multiCompareChartData} margin={{ top: 10, right: 20, left: 10, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="value" radius={[4, 4, 0, 0]}>
                    {multiCompareChartData.map((row, idx) => (
                      <Cell key={`${row.name}-${idx}`} fill={row.isBase ? '#475569' : '#0284C7'} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-500">
                    <th className="py-2 pr-3 font-medium">Variant</th>
                    <th className="py-2 pr-3 font-medium text-right">Scenario</th>
                    <th className="py-2 pr-3 font-medium text-right">Δ Abs</th>
                    <th className="py-2 pr-3 font-medium text-right">Δ %</th>
                    <th className="py-2 font-medium">Tier</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-mono">
                  {compareResult.comparisons.map((item) => (
                    <tr key={item.name}>
                      <td className="py-1.5 pr-3 font-sans font-medium text-slate-800">{item.name}</td>
                      <td className="py-1.5 pr-3 text-right">{formatNum(item.result.scenario_prediction)}</td>
                      <td className="py-1.5 pr-3 text-right">{formatSigned(item.result.absolute_difference)}</td>
                      <td className="py-1.5 pr-3 text-right">
                        {item.result.percentage_difference !== null
                          ? `${formatSigned(item.result.percentage_difference)}%`
                          : 'N/A'}
                      </td>
                      <td className="py-1.5 font-sans">
                        <span
                          className={`px-1.5 py-0.5 rounded border text-[10px] ${tierBadgeClass(
                            item.result.plausibility_tier,
                          )}`}
                        >
                          {item.result.plausibility_tier}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

      {/* Explicitly Blocked / Unavailable Scenarios */}
      {catalog && (
        <section className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-slate-600" />
            <h3 className="text-sm font-semibold text-slate-900">
              Unavailable / Blocked Scenarios (Scientific Integrity)
            </h3>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {catalog.blocked_scenarios.map((b) => (
              <div key={b.scenario_id} className="rounded-md border border-slate-200 bg-slate-50 p-3 text-xs space-y-1">
                <div className="font-semibold text-slate-800">{b.title}</div>
                <div className="text-slate-600">{b.reason}</div>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
