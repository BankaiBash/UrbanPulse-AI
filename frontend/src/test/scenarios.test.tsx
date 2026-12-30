import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ScenarioSimulator } from '../pages/ScenarioSimulator';
import { urbanPulseApi } from '../api/client';
import type { ScenarioCatalog, ScenarioCompareResult, ScenarioResult } from '../types/scenarios';

vi.mock('recharts', async () => {
  const actual = await vi.importActual<typeof import('recharts')>('recharts');
  return {
    ...actual,
    ResponsiveContainer: ({ children }: { children: React.ReactNode }) => (
      <div style={{ width: 800, height: 300 }}>{children}</div>
    ),
  };
});

const MOCK_CATALOG: ScenarioCatalog = {
  generated_at_utc: '2026-12-30T09:00:00+00:00',
  estimation_disclaimer:
    'All scenario outputs are model-based sensitivity estimates computed from historical correlations, not proven causal effects.',
  domains: [
    {
      domain: 'nyc_transit',
      display_name: 'NYC MTA Transit Demand',
      city_label: 'New York City (Benchmark)',
      data_type: 'BENCHMARK_CITY',
      support_tier: 'PRIMARY',
      horizon_unit: 'hours',
      supported_horizons: [1, 3, 6, 12, 24],
      supported_models: ['hist_gradient_boosting', 'random_forest'],
      pollutants: [],
      xai_supported: true,
      variables: [
        {
          name: 'temperature_2m',
          label: 'Temperature (2m)',
          unit: '°C',
          physical_min: -40,
          physical_max: 55,
          empirical_range: {
            source_parquet: 'nyc_mta_features_train.parquet',
            source_sha256: 'abc',
            train_rows: 2337002,
            na_pct: 0,
            zero_pct: 0.38,
            min: -18.4,
            p1: -13.9,
            p5: -8.8,
            p50: 10.3,
            p95: 29.3,
            p99: 33.6,
            max: 40.5,
          },
          coupled_outputs: ['rain'],
          allowed_ops: ['delta', 'pct_delta', 'set'],
          support_level: 'FEASIBLE',
          notes: 'Temp check',
        },
        {
          name: 'precipitation',
          label: 'Total Precipitation',
          unit: 'mm/h',
          physical_min: 0,
          physical_max: 100,
          empirical_range: null,
          coupled_outputs: ['rain'],
          allowed_ops: ['delta', 'pct_delta', 'set'],
          support_level: 'FEASIBLE',
          notes: 'Precip check',
        },
      ],
      limitations: ['NYC MTA benchmark only — does NOT represent Kolkata.'],
    },
    {
      domain: 'kolkata_air_quality',
      display_name: 'Kolkata Air Quality (CAMS Prototype)',
      city_label: 'Kolkata, West Bengal, India',
      data_type: 'MODEL_PREDICTED',
      support_tier: 'LIMITED',
      horizon_unit: 'hours',
      supported_horizons: [1, 3, 6, 12],
      supported_models: ['ridge', 'random_forest', 'hist_gradient_boosting'],
      pollutants: ['pm25', 'o3'],
      xai_supported: false,
      variables: [
        {
          name: 'wind_speed_10m',
          label: 'Wind Speed (10m)',
          unit: 'km/h',
          physical_min: 0,
          physical_max: 120,
          empirical_range: null,
          coupled_outputs: ['wind_u', 'wind_v'],
          allowed_ops: ['delta', 'pct_delta', 'set'],
          support_level: 'LIMITED',
          notes: 'Recomputes wind_u and wind_v',
        },
      ],
      limitations: ['Copernicus CAMS ~45 km model-derived grid; 21/24 tasks underperformed baselines.'],
    },
    {
      domain: 'la_traffic',
      display_name: 'Los Angeles Highway Traffic (METR-LA)',
      city_label: 'Los Angeles County (METR-LA Benchmark)',
      data_type: 'BENCHMARK_CITY',
      support_tier: 'LIMITED',
      horizon_unit: 'minutes',
      supported_horizons: [15, 30, 60],
      supported_models: ['random_forest'],
      pollutants: [],
      xai_supported: false,
      variables: [
        {
          name: 'speed_at_t_mph',
          label: 'Traffic Speed at Origin',
          unit: 'mph',
          physical_min: 0,
          physical_max: 75,
          empirical_range: null,
          coupled_outputs: ['speed_diff_1', 'is_congested_at_t'],
          allowed_ops: ['delta', 'pct_delta', 'set'],
          support_level: 'LIMITED',
          notes: 'No weather features',
        },
      ],
      limitations: ['LA 2012 benchmark only — never Kolkata.'],
    },
  ],
  blocked_scenarios: [
    {
      scenario_id: 'kolkata_transit_demand',
      domain: 'kolkata_transit',
      title: 'Kolkata Transit Demand What-if',
      reason: 'Zero historical ridership observations exist.',
      missing_requirements: [],
    },
    {
      scenario_id: 'kolkata_flood_rainfall',
      domain: 'kolkata_flood',
      title: 'Kolkata Flood / Waterlogging Rainfall What-if',
      reason: 'Static DSM terrain index only.',
      missing_requirements: [],
    },
  ],
};

function makeResult(overrides: Partial<ScenarioResult> = {}): ScenarioResult {
  return {
    estimation_type: 'MODEL_BASED_SENSITIVITY_ESTIMATE',
    domain: 'nyc_transit',
    city_label: 'New York City (Benchmark)',
    data_type: 'BENCHMARK_CITY',
    unit: 'passengers/hour',
    horizon: 6,
    horizon_unit: 'hours',
    mode: 'origin_only',
    plausibility_tier: 'TAIL_DISTRIBUTION',
    baseline_prediction: 3000,
    scenario_prediction: 2910,
    absolute_difference: -90,
    percentage_difference: -3,
    percentage_note: null,
    baseline_clipped: false,
    scenario_clipped: false,
    baseline_features: {
      temperature_2m: 12,
      precipitation: 0,
      wind_speed_10m: 8,
      speed_at_t_mph: 60,
    },
    changed_features: [
      {
        feature: 'precipitation',
        label: 'Total Precipitation',
        unit: 'mm/h',
        baseline_value: 0,
        scenario_value: 2,
        delta: 2,
        origin: 'user_perturbed',
      },
      {
        feature: 'rain',
        label: 'Liquid Rain',
        unit: 'mm/h',
        baseline_value: 0,
        scenario_value: 2,
        delta: 2,
        origin: 'derived_recomputed',
      },
    ],
    warnings: [
      {
        code: 'TAIL_DISTRIBUTION',
        severity: 'WARNING',
        feature: 'precipitation',
        message: 'precipitation=2.00 mm/h lies in the empirical training tail.',
      },
    ],
    xai_comparison: {
      method: 'tree_path_saabas_hist_gradient_boosting',
      feature_count: 38,
      baseline_base_value: 500,
      baseline_raw_prediction: 3000,
      baseline_reconstruction_error: 1e-12,
      scenario_base_value: 500,
      scenario_raw_prediction: 2910,
      scenario_reconstruction_error: 1e-12,
      top_shifts: [
        {
          feature: 'precipitation',
          label: 'Total Precipitation',
          category: 'Weather',
          baseline_contribution: 0,
          scenario_contribution: -90,
          delta_contribution: -90,
          delta_display: '-90.00 pax/hr',
          direction: 'negative',
        },
      ],
      limitations: ['Non-causal Saabas tree-path attribution.'],
    },
    provenance: {
      domain: 'nyc_transit',
      city_id: 'new_york_city',
      city_label: 'New York City (Benchmark)',
      dataset_id: 'nyc_mta_hourly_ridership',
      data_type: 'BENCHMARK_CITY',
      entity_id: '611',
      pollutant: null,
      model_name: 'hist_gradient_boosting',
      model_version: 'm7_4_hist_gradient_boosting_h6',
      artifact_sha256: '1234567890abcdef1234567890abcdef',
      feature_count: 38,
      horizon: 6,
      horizon_unit: 'hours',
      origin_timestamp_utc: '2026-11-30T22:00:00+00:00',
      target_timestamp_utc: '2026-12-01T04:00:00+00:00',
      forecast_mode: 'HISTORICAL_BACKTEST_SENSITIVITY',
      simulated_at_utc: '2026-12-30T09:05:00+00:00',
    },
    limitations: ['NYC MTA benchmark only — does NOT represent Kolkata.'],
    ...overrides,
  };
}

describe('ScenarioSimulator', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(urbanPulseApi, 'getScenarioCatalog').mockResolvedValue(MOCK_CATALOG);
    vi.spyOn(urbanPulseApi, 'getTransitStations').mockResolvedValue({
      city: 'New York City (Benchmark)',
      total: 1,
      boroughs: ['Manhattan'],
      stations: [
        {
          station_complex_id: '611',
          station_complex: 'Times Sq-42 St',
          borough: 'Manhattan',
          latitude: 40.755,
          longitude: -73.987,
          observation_count: 8759,
          coverage_pct: 100,
          mean_ridership: 4200,
        },
      ],
    });
    vi.spyOn(urbanPulseApi, 'getTrafficSensors').mockResolvedValue({
      dataset_id: 'metr_la',
      city_id: 'los_angeles',
      data_type: 'BENCHMARK_CITY',
      availability_status: 'AVAILABLE',
      pagination: { total: 1, offset: 0, limit: 250, returned: 1 },
      sensors: [
        {
          sensor_id: '716328',
          sensor_index: 0,
          latitude: 34.05,
          longitude: -118.25,
          coordinate_valid: true,
          city_id: 'los_angeles',
          data_type: 'BENCHMARK_CITY',
        },
      ],
    });
  });

  it('renders dynamic catalog controls, runs simulation, displays XAI/warnings, and resets cleanly', async () => {
    const simSpy = vi
      .spyOn(urbanPulseApi, 'postScenarioSimulate')
      .mockResolvedValueOnce(makeResult({ scenario_prediction: 3000, absolute_difference: 0, changed_features: [], warnings: [], xai_comparison: null }))
      .mockResolvedValueOnce(makeResult());

    render(<ScenarioSimulator />);

    await waitFor(() => {
      expect(screen.getByText('Urban What-if Scenario Simulator')).toBeInTheDocument();
      expect(screen.getByText(/Baseline prediction:/i)).toBeInTheDocument();
    });

    // Non-causality & blocked scenarios transparency visible
    expect(screen.getByText(/not proven causal effects/i)).toBeInTheDocument();
    expect(screen.getByText('Kolkata Transit Demand What-if')).toBeInTheDocument();
    expect(screen.getByText('Kolkata Flood / Waterlogging Rainfall What-if')).toBeInTheDocument();

    // Enable precipitation and set delta = 2
    fireEvent.click(screen.getByLabelText('Enable Total Precipitation'));
    fireEvent.change(screen.getByLabelText('Total Precipitation value'), { target: { value: '2' } });
    fireEvent.click(screen.getByRole('button', { name: 'Run Simulation' }));

    await waitFor(() => {
      expect(simSpy).toHaveBeenCalledTimes(2);
      expect(screen.getByText('2910.00')).toBeInTheDocument();
      expect(screen.getByText('-90.00')).toBeInTheDocument();
      expect(screen.getByText('TAIL_DISTRIBUTION')).toBeInTheDocument();
      expect(screen.getByText('M8 Local Attribution Shifts (Non-Causal)')).toBeInTheDocument();
      expect(screen.getByText('Derived')).toBeInTheDocument();
    });

    // Reset clears result
    fireEvent.click(screen.getByRole('button', { name: 'Reset Scenario' }));
    expect(screen.queryByText('Changed Feature Breakdown')).not.toBeInTheDocument();
  });

  it('validates physical bounds client-side and clears stale results on domain switch', async () => {
    vi.spyOn(urbanPulseApi, 'postScenarioSimulate')
      .mockResolvedValueOnce(makeResult({ changed_features: [], warnings: [], xai_comparison: null }))
      .mockResolvedValueOnce(makeResult())
      .mockResolvedValueOnce(
        makeResult({
          domain: 'kolkata_air_quality',
          city_label: 'Kolkata, West Bengal, India',
          data_type: 'MODEL_PREDICTED',
          unit: 'µg/m³',
          xai_comparison: null,
        }),
      );

    render(<ScenarioSimulator />);
    await waitFor(() => expect(screen.getByText(/Baseline prediction:/i)).toBeInTheDocument());

    // Invalid physical bound blocks simulation
    fireEvent.click(screen.getByLabelText('Enable Total Precipitation'));
    fireEvent.change(screen.getByLabelText('Total Precipitation value'), { target: { value: '-10' } });
    expect(screen.getByRole('alert')).toHaveTextContent(/violates physical bounds/i);
    expect(screen.getByRole('button', { name: 'Run Simulation' })).toBeDisabled();

    // Fix value, run simulation
    fireEvent.change(screen.getByLabelText('Total Precipitation value'), { target: { value: '2' } });
    fireEvent.click(screen.getByRole('button', { name: 'Run Simulation' }));
    await waitFor(() => expect(screen.getByText('2910.00')).toBeInTheDocument());

    // Switch domain -> stale NYC results cleared, Kolkata AQ has NO rainfall control
    fireEvent.click(screen.getByRole('tab', { name: 'Kolkata Air Quality' }));
    await waitFor(() => {
      expect(screen.queryByText('Changed Feature Breakdown')).not.toBeInTheDocument();
      expect(screen.getByLabelText('Enable Wind Speed (10m)')).toBeInTheDocument();
      expect(screen.queryByLabelText('Enable Total Precipitation')).not.toBeInTheDocument();
    });

    // Switch to LA Traffic -> NO weather controls exposed
    fireEvent.click(screen.getByRole('tab', { name: 'LA Traffic (METR-LA)' }));
    await waitFor(() => {
      expect(screen.getByLabelText('Enable Traffic Speed at Origin')).toBeInTheDocument();
      expect(screen.queryByLabelText('Enable Wind Speed (10m)')).not.toBeInTheDocument();
      expect(screen.queryByLabelText('Enable Temperature (2m)')).not.toBeInTheDocument();
    });
  });

  it('supports shared-baseline scenario comparison and displays API errors', async () => {
    vi.spyOn(urbanPulseApi, 'postScenarioSimulate')
      .mockResolvedValueOnce(makeResult({ changed_features: [], warnings: [], xai_comparison: null }))
      .mockRejectedValueOnce(new Error('Backend simulation error'));

    const mockCmp: ScenarioCompareResult = {
      estimation_type: 'MODEL_BASED_SENSITIVITY_ESTIMATE',
      domain: 'nyc_transit',
      city_label: 'New York City (Benchmark)',
      data_type: 'BENCHMARK_CITY',
      unit: 'passengers/hour',
      horizon: 6,
      horizon_unit: 'hours',
      baseline_prediction: 3000,
      baseline_features: { temperature_2m: 12 },
      provenance: makeResult().provenance,
      comparisons: [{ name: 'Storm', result: makeResult() }],
      limitations: [],
    };
    const cmpSpy = vi.spyOn(urbanPulseApi, 'postScenarioCompare').mockResolvedValueOnce(mockCmp);

    render(<ScenarioSimulator />);
    await waitFor(() => expect(screen.getByText(/Baseline prediction:/i)).toBeInTheDocument());

    // Error handling
    fireEvent.click(screen.getByRole('button', { name: 'Run Simulation' }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Backend simulation error'));

    // Save variant & compare
    fireEvent.change(screen.getByLabelText('Comparison variant name'), { target: { value: 'Storm' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save Variant' }));
    fireEvent.click(screen.getByRole('button', { name: 'Compare Scenarios' }));

    await waitFor(() => {
      expect(cmpSpy).toHaveBeenCalledTimes(1);
      expect(screen.getAllByText('Storm').length).toBeGreaterThanOrEqual(2);
      expect(screen.getByText('-3.00%')).toBeInTheDocument();
    });
  });
});
