import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { TransitIntelligence } from '../pages/TransitIntelligence';
import { urbanPulseApi } from '../api/client';

vi.mock('recharts', async () => {
  const actual = await vi.importActual<typeof import('recharts')>('recharts');
  return {
    ...actual,
    ResponsiveContainer: ({ children }: { children: React.ReactNode }) => (
      <div style={{ width: 800, height: 300 }}>{children}</div>
    ),
  };
});

describe('TransitIntelligence', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(urbanPulseApi, 'getTransitCities').mockResolvedValue({
      cities: [
        {
          city: 'New York City',
          dataset_id: 'nyc_mta_hourly_ridership',
          role: 'demand_forecasting_benchmark',
          forecasting_supported: true,
          station_or_stop_count: 386,
          time_range_utc: '2025-12-01 to 2026-12-01',
          coverage_note: '386-station primary cohort',
          source: 'MTA',
          limitations: [],
        },
      ],
      kolkata_forecasting_supported: false,
      nyc_benchmark_disclaimer: 'NYC MTA benchmark only. Does not represent Kolkata.',
    });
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
          coverage_pct: 100.0,
          mean_ridership: 4200,
        },
      ],
    });
    vi.spyOn(urbanPulseApi, 'getTransitModels').mockResolvedValue({
      benchmark_scope: 'NYC MTA',
      random_seed: 42,
      feature_count: 38,
      selected_models: {},
      performance_table: [
        {
          horizon_hours: 1,
          model: 'hist_gradient_boosting',
          kind: 'ml',
          selected_on_val: true,
          n_val_samples: 493819,
          val_mae: 37.33,
          val_rmse: 112.59,
          val_r2: 0.9797,
          n_test_samples: 492883,
          test_mae: 43.37,
          test_rmse: 124.09,
          test_r2: 0.978,
        },
      ],
      station_test_summaries: {},
      model_registry: [],
    });
    vi.spyOn(urbanPulseApi, 'getTransitLimitations').mockResolvedValue({
      benchmark_scope: 'NYC MTA',
      dst_limitation: 'DST_FALLBACK_UPSTREAM_COLLAPSED',
      kolkata_limitation: 'Kolkata GTFS is static only.',
      statistical_limitations: ['Aggregate RMSE is Manhattan-weighted.'],
      data_coverage: {},
    });
    vi.spyOn(urbanPulseApi, 'getTransitKolkataInfrastructure').mockResolvedValue({
      city: 'Kolkata',
      forecasting_supported: false,
      reason: 'Static GTFS stops only; no passenger ridership series.',
      stop_count: 4200,
      ward_count: 141,
      ward_summaries: [{ ward_no: '63', ward_name: 'Esplanade', stop_count: 55, route_count: 12 }],
      source_provenance: 'WBTC GTFS',
    });
    vi.spyOn(urbanPulseApi, 'postTransitForecast').mockImplementation(async (body) => ({
      city: 'New York City (Benchmark)',
      benchmark_disclaimer: 'NYC MTA benchmark only.',
      station_complex_id: body.station_complex_id,
      station_complex: 'Times Sq-42 St',
      borough: 'Manhattan',
      origin_timestamp_utc: '2026-11-30T04:00:00+00:00',
      requested_horizon_hours: body.horizon_hours,
      unit: 'passengers/hour',
      predicted_ridership: 1250.5,
      actual_ridership: 1260.0,
      selected_model: 'hist_gradient_boosting',
      artifact_sha256: 'abc123def456',
      multi_horizon_forecasts: [
        {
          horizon_hours: 1,
          target_timestamp_utc: '2026-11-30T05:00:00+00:00',
          predicted_ridership: 1250.5,
          actual_ridership: 1260.0,
          persistence_baseline: 1100.0,
          seasonal_naive_24h: 1200.0,
          seasonal_naive_168h: 1230.0,
          model_used: 'hist_gradient_boosting',
        },
      ],
      history_window: [
        {
          timestamp_utc: '2026-11-30T03:00:00+00:00',
          timestamp_local: '2026-11-29 22:00:00-05:00',
          ridership: 1100.0,
          transfers: 100.0,
          is_missing_ridership: false,
          temperature_2m: 8.0,
          precipitation: 0.0,
        },
      ],
      missing_features_note: null,
      dst_limitation: 'DST_FALLBACK_UPSTREAM_COLLAPSED',
    }));
    vi.spyOn(urbanPulseApi, 'postTransitExplain').mockImplementation(async (body) => ({
      city: 'New York City (Benchmark)',
      benchmark_disclaimer: 'NYC MTA benchmark only.',
      station_complex_id: body.station_complex_id,
      station_complex: 'Times Sq-42 St',
      borough: 'Manhattan',
      origin_timestamp_utc: '2026-11-30T04:00:00+00:00',
      horizon_hours: body.horizon_hours,
      selected_model: body.horizon_hours === 24 ? 'random_forest' : 'hist_gradient_boosting',
      artifact_sha256: 'abc123def456',
      method:
        body.horizon_hours === 24
          ? 'tree_path_saabas_random_forest'
          : 'tree_path_saabas_hist_gradient_boosting',
      feature_order_verified: true,
      feature_count: 38,
      base_value: 380.0,
      raw_prediction: 1250.5,
      clipped_prediction: 1250.5,
      clipping_applied: false,
      reconstruction_error: 1e-12,
      missing_features: [],
      contributions: [
        {
          feature: 'ridership',
          label: 'Current Ridership at Origin',
          category: 'Recent Ridership',
          value: 1100.0,
          is_missing: false,
          contribution: 620.5,
          relative_importance: 0.7,
          direction: 'positive',
          explanation: 'Current Ridership at Origin (1100.00 pax/hr) associated with +620.50 pax/hr.',
        },
        {
          feature: 'temperature_2m',
          label: 'Temperature (2m)',
          category: 'Weather',
          value: 8.0,
          is_missing: false,
          contribution: -0.0012,
          relative_importance: 0.01,
          direction: 'negative',
          explanation: 'Temperature (2m) (8.00 °C) associated with -0.0012 pax/hr relative to baseline.',
        },
        {
          feature: 'precipitation',
          label: 'Precipitation',
          category: 'Weather',
          value: 0.0,
          is_missing: false,
          contribution: 0.0025,
          relative_importance: 0.01,
          direction: 'positive',
          explanation: 'Precipitation (0.00 mm) associated with +0.0025 pax/hr relative to baseline.',
        },
        {
          feature: 'rain',
          label: 'Rain',
          category: 'Weather',
          value: 0.0,
          is_missing: false,
          contribution: -0.00001,
          relative_importance: 0.0,
          direction: 'neutral',
          explanation: 'Rain (0.00 mm) associated with ~0.0000 pax/hr (negligible) relative to baseline.',
        },
        {
          feature: 'cloud_cover',
          label: 'Cloud Cover',
          category: 'Weather',
          value: 10.0,
          is_missing: false,
          contribution: 0.0,
          relative_importance: 0.0,
          direction: 'neutral',
          explanation: 'Cloud Cover (10.00 %) associated with 0.00 pax/hr relative to baseline.',
        },
      ],
      limitations: ['Non-causal associative attribution.'],
    }));
    vi.spyOn(urbanPulseApi, 'getTransitGlobalImportance').mockResolvedValue({
      stage: 'M8_2_Transit_Global_XAI',
      generated_at_utc: '2026-12-24T14:41:00+00:00',
      benchmark_scope: 'NYC MTA',
      random_seed: 42,
      limitations: ['Validation split only.'],
      horizons: {
        '1h': {
          horizon_hours: 1,
          model: 'hist_gradient_boosting',
          artifact_sha256: 'abc123',
          method: 'validation_permutation_importance_rmse',
          n_eval_samples: 5000,
          n_repeats: 3,
          features: [
            {
              feature: 'ridership',
              label: 'Current Ridership at Origin',
              category: 'Recent Ridership',
              importance_rmse_delta: 420.5,
              importance_std: 4.1,
              relative_importance: 0.45,
            },
          ],
        },
      },
    });
    vi.spyOn(urbanPulseApi, 'getTransitExplainMetadata').mockResolvedValue({
      benchmark_scope: 'NYC MTA',
      kolkata_explanations_supported: false,
      supported_horizons: [1, 3, 6, 12, 24],
      feature_count: 38,
      supported_methods_by_horizon: {},
      non_causal_disclaimer: 'Feature attributions reflect associative contributions, not causal effects.',
      limitations: [],
    });
  });

  it('renders NYC benchmark forecast, XAI section, and separates Kolkata static GTFS tab', async () => {
    render(<TransitIntelligence />);

    await waitFor(() => {
      expect(screen.getAllByText(/Times Sq-42 St/).length).toBeGreaterThan(0);
      expect(screen.getAllByText(/1,250\.5 pax\/hr/).length).toBeGreaterThan(0);
      expect(screen.getByText(/Local Forecast Drivers/i)).toBeInTheDocument();
      expect(screen.getByText(/Non-Causal Attribution Notice:/i)).toBeInTheDocument();
      expect(screen.getAllByText(/\+620\.50 pax\/hr/).length).toBeGreaterThan(0);
      expect(screen.getAllByText(/-0\.0012 pax\/hr/).length).toBeGreaterThan(0);
      expect(screen.getAllByText(/\+0\.0025 pax\/hr/).length).toBeGreaterThan(0);
      expect(screen.getAllByText(/~0\.0000 pax\/hr \(negligible\)/).length).toBeGreaterThan(0);
      expect(screen.getAllByText(/^0\.00 pax\/hr$/).length).toBeGreaterThan(0);
    });

    const btn24 = screen.getByRole('button', { name: '24h' });
    fireEvent.click(btn24);
    await waitFor(() => {
      expect(urbanPulseApi.postTransitForecast).toHaveBeenCalledWith(
        { station_complex_id: '611', horizon_hours: 24 },
        expect.anything(),
      );
      expect(urbanPulseApi.postTransitExplain).toHaveBeenCalledWith(
        {
          station_complex_id: '611',
          horizon_hours: 24,
          origin_timestamp_utc: '2026-11-30T04:00:00+00:00',
        },
        expect.anything(),
      );
    });

    fireEvent.click(screen.getByRole('tab', { name: /Kolkata GTFS/i }));
    await waitFor(() => {
      expect(screen.getByText(/Kolkata Static GTFS Infrastructure/i)).toBeInTheDocument();
      expect(screen.getByText(/Static GTFS stops only/i)).toBeInTheDocument();
      expect(screen.queryByText(/Local Forecast Drivers/i)).not.toBeInTheDocument();
    });
  });
});
