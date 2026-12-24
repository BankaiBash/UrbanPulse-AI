import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { StrictMode } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import L from 'leaflet';
import { urbanPulseApi } from '../api/client';
import { TrafficIntelligence } from '../pages/TrafficIntelligence';

vi.mock('leaflet', () => {
  const mapMock = {
    setView: vi.fn().mockReturnThis(),
    fitBounds: vi.fn().mockReturnThis(),
    invalidateSize: vi.fn(),
    remove: vi.fn(),
  };
  const layerGroupMock = {
    addTo: vi.fn().mockReturnThis(),
    clearLayers: vi.fn(),
  };
  const markerMock = {
    bindTooltip: vi.fn().mockReturnThis(),
    on: vi.fn().mockReturnThis(),
    addTo: vi.fn().mockReturnThis(),
  };
  return {
    default: {
      map: vi.fn(() => mapMock),
      tileLayer: vi.fn(() => ({ addTo: vi.fn() })),
      layerGroup: vi.fn(() => layerGroupMock),
      circleMarker: vi.fn(() => markerMock),
      latLngBounds: vi.fn(() => ({})),
    },
  };
});

function setupTrafficApiMocks() {
  vi.spyOn(urbanPulseApi, 'getTrafficOverview').mockImplementation(async (ds = 'metr_la') => ({
    dataset_id: ds,
    display_name: ds === 'metr_la' ? 'METR-LA Highway Traffic Speed Benchmark' : 'PEMS-BAY',
    city_id: ds === 'metr_la' ? 'los_angeles' : 'san_francisco_bay',
    city_label:
      ds === 'metr_la'
        ? 'Los Angeles County, California, USA (Benchmark City — NOT Kolkata)'
        : 'San Francisco Bay Area, CA',
    data_type: 'BENCHMARK_CITY',
    speed_unit: 'mph',
    availability_status: ds === 'metr_la' ? 'AVAILABLE' : 'UNAVAILABLE',
    is_fixture: false,
    sensor_count: ds === 'metr_la' ? 2 : 0,
    timestamp_count: ds === 'metr_la' ? 34260 : 0,
    total_observations: ds === 'metr_la' ? 7091820 : 0,
    missing_observations: 0,
    zero_speed_observations: ds === 'metr_la' ? 573020 : 0,
    sampling_interval_minutes: 5,
    temporal_coverage_start_utc: '2012-03-01T08:00:00+00:00',
    temporal_coverage_end_utc: '2012-06-28T06:55:00+00:00',
    dataset_fingerprint_sha256: '25bbd6a3c57521bb8aa7ea745475315863e3de47f5a00865e641581af0a48b52',
    models_available_count: ds === 'metr_la' ? 15 : 0,
    evaluation_available: ds === 'metr_la',
    caveats: [],
  }));

  vi.spyOn(urbanPulseApi, 'getTrafficSensors').mockImplementation(async (ds = 'metr_la') => ({
    dataset_id: ds,
    city_id: 'los_angeles',
    data_type: 'BENCHMARK_CITY',
    availability_status: ds === 'metr_la' ? 'AVAILABLE' : 'UNAVAILABLE',
    pagination: { total: ds === 'metr_la' ? 2 : 0, offset: 0, limit: 250, returned: ds === 'metr_la' ? 2 : 0 },
    sensors:
      ds === 'metr_la'
        ? [
            {
              sensor_id: '773869',
              sensor_index: 0,
              latitude: 34.15497,
              longitude: -118.31829,
              coordinate_valid: true,
              city_id: 'los_angeles',
              data_type: 'BENCHMARK_CITY',
            },
            {
              sensor_id: '767541',
              sensor_index: 1,
              latitude: 34.11621,
              longitude: -118.23799,
              coordinate_valid: true,
              city_id: 'los_angeles',
              data_type: 'BENCHMARK_CITY',
            },
          ]
        : [],
  }));

  vi.spyOn(urbanPulseApi, 'getTrafficModels').mockResolvedValue({
    dataset_id: 'metr_la',
    city_id: 'los_angeles',
    data_type: 'BENCHMARK_CITY',
    availability_status: 'AVAILABLE',
    models: [
      {
        model_name: 'random_forest',
        horizon_minutes: 15,
        available: true,
        artifact_sha256: 'deadbeef',
        model_version: 'm3_5',
        eval_split_status: 'AVAILABLE',
      },
    ],
  });

  vi.spyOn(urbanPulseApi, 'getTrafficComparison').mockImplementation(async (_ds, horizon = 15) => ({
    dataset_id: 'metr_la',
    city_id: 'los_angeles',
    data_type: 'BENCHMARK_CITY',
    speed_unit: 'mph',
    eval_split: 'test',
    availability_status: 'AVAILABLE',
    validation_selected_models: { '15m': 'random_forest', '60m': 'random_forest' },
    test_best_models_by_rmse: { '15m': 'random_forest', '60m': 'random_forest' },
    test_best_models_by_mae: { '15m': 'persistence', '60m': 'persistence' },
    comparisons: [
      {
        horizon_minutes: horizon ?? 15,
        model_name: 'random_forest',
        is_validation_selected: true,
        mae: horizon === 60 ? 7.8024 : 4.1305,
        rmse: horizon === 60 ? 14.1796 : 8.9501,
        r2: horizon === 60 ? 0.6166 : 0.8471,
        mape_pct: horizon === 60 ? 16.41 : 8.95,
        smape_pct: 23.0,
        rmse_improvement_vs_persistence_pct: horizon === 60 ? 10.27 : 5.78,
        underperforms_persistence_mae: true,
        underperforms_persistence_rmse: false,
      },
    ],
    underperformance_findings: [
      'Horizon 15m — random_forest underperformed persistence MAE.',
      'Horizon 60m — random_forest underperformed persistence MAE.',
    ],
  }));

  vi.spyOn(urbanPulseApi, 'getTrafficEvaluation').mockResolvedValue({
    dataset_id: 'metr_la',
    city_id: 'los_angeles',
    data_type: 'BENCHMARK_CITY',
    availability_status: 'AVAILABLE',
    summary: {
      congestion_threshold_mph: 25,
      congestion_threshold_justification: 'HCM',
      evaluations: [
        {
          model_name: 'random_forest',
          horizon_minutes: 15,
          is_validation_selected: true,
          metrics: { mae: 4.1305, rmse: 8.9501, r2: 0.8471, smape_pct: 23.0, mape_pct: 8.95, sample_count: 100 },
          regime_metrics: [
            { regime: 'congested', sample_count: 48021, mae: 8.77, rmse: 12.1, mean_bias: -1.1 },
          ],
        },
      ],
    },
    message: null,
  });

  const obsSpy = vi.spyOn(urbanPulseApi, 'getTrafficObservations').mockResolvedValue({
    dataset_id: 'metr_la',
    city_id: 'los_angeles',
    data_type: 'BENCHMARK_CITY',
    speed_unit: 'mph',
    sensor_id: '773869',
    availability_status: 'AVAILABLE',
    pagination: { total: 1, offset: 0, limit: 144, returned: 1 },
    observations: [
      {
        timestamp_utc: '2012-03-01T08:00:00+00:00',
        timestamp_local: '2012-03-01T00:00:00-08:00',
        sensor_id: '773869',
        speed_mph: 64.375,
        unit: 'mph',
        is_missing: false,
        is_zero_speed: false,
      },
    ],
  });

  vi.spyOn(urbanPulseApi, 'getTrafficActualVsPredicted').mockResolvedValue({
    dataset_id: 'metr_la',
    city_id: 'los_angeles',
    data_type: 'BENCHMARK_CITY',
    speed_unit: 'mph',
    eval_split: 'test',
    availability_status: 'AVAILABLE',
    sensor_id: '717446',
    horizon_minutes: 15,
    pagination: { total: 1, offset: 0, limit: 96, returned: 1 },
    points: [
      {
        timestamp_utc: '2012-06-15T08:00:00+00:00',
        timestamp_local: '2012-06-15T01:00:00-07:00',
        sensor_id: '717446',
        horizon_minutes: 15,
        actual_speed_mph: 62.0,
        predictions_mph: { random_forest: 61.2 },
      },
    ],
  });

  const forecastSpy = vi.spyOn(urbanPulseApi, 'postTrafficForecast').mockResolvedValue({
    dataset_id: 'metr_la',
    city_id: 'los_angeles',
    city_label: 'Los Angeles County, California, USA (Benchmark City — NOT Kolkata)',
    data_type: 'BENCHMARK_CITY',
    forecast_mode: 'HISTORICAL_BACKTEST',
    sensor_id: '773869',
    horizon_minutes: 15,
    model_name: 'random_forest',
    model_version: 'm3_5_random_forest_deadbeef',
    origin_timestamp_utc: '2012-06-28T05:55:00+00:00',
    target_timestamp_utc: '2012-06-28T06:10:00+00:00',
    forecast_generated_at_utc: '2026-12-23T07:00:00+00:00',
    current_speed_mph: 64.5,
    predicted_speed_mph: 63.8,
    actual_speed_mph: 64.0,
    absolute_error_mph: 0.2,
    speed_unit: 'mph',
    notes: [],
  });

  return { obsSpy, forecastSpy };
}

describe('M3.8 TrafficIntelligence Page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('mounts Leaflet markers on initial StrictMode load, filters findings by horizon, and avoids spurious pems_bay forecast calls', async () => {
    const { forecastSpy, obsSpy } = setupTrafficApiMocks();

    const { unmount } = render(
      <StrictMode>
        <TrafficIntelligence />
      </StrictMode>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Benchmark City Scope: Los Angeles County/i)).toBeInTheDocument();
      expect(screen.getByText('63.80 mph')).toBeInTheDocument();
      expect(screen.getByText('4.1305')).toBeInTheDocument();
      // Regression 1: Leaflet circleMarkers MUST be rendered on initial load (never skipped!)
      expect(L.map).toHaveBeenCalled();
      expect(L.circleMarker).toHaveBeenCalledWith([34.15497, -118.31829], expect.any(Object));
      expect(L.circleMarker).toHaveBeenCalledWith([34.11621, -118.23799], expect.any(Object));
    });

    // Regression 2: Horizon-filtered underperformance findings (15m only initially)
    expect(screen.getByText(/Horizon 15m — random_forest/i)).toBeInTheDocument();
    expect(screen.queryByText(/Horizon 60m — random_forest/i)).not.toBeInTheDocument();

    // Switch horizon to 60m -> findings update to 60m & map re-initializes cleanly
    fireEvent.change(screen.getByLabelText('Forecast Horizon'), { target: { value: '60' } });
    await waitFor(() => {
      expect(screen.getByText('7.8024')).toBeInTheDocument();
      expect(screen.getByText(/Horizon 60m — random_forest/i)).toBeInTheDocument();
      expect(screen.queryByText(/Horizon 15m — random_forest/i)).not.toBeInTheDocument();
    });

    // Regression 3: Switch to un-ingested pems_bay -> must NOT call postTrafficForecast or getTrafficObservations for pems_bay
    const forecastCountBeforeSwitch = forecastSpy.mock.calls.length;
    const obsCountBeforeSwitch = obsSpy.mock.calls.length;
    fireEvent.change(screen.getByLabelText('Benchmark Dataset'), { target: { value: 'pems_bay' } });

    await waitFor(() => {
      expect(screen.getByText(/has not been ingested into the local DuckDB warehouse/i)).toBeInTheDocument();
    });
    expect(forecastSpy.mock.calls.length).toBe(forecastCountBeforeSwitch);
    expect(obsSpy.mock.calls.length).toBe(obsCountBeforeSwitch);
    expect(forecastSpy.mock.calls.some((c) => c[0].dataset_id === 'pems_bay')).toBe(false);

    // Switch back to metr_la -> map and markers restore cleanly
    const mapCallsBeforeRestore = vi.mocked(L.map).mock.calls.length;
    fireEvent.change(screen.getByLabelText('Benchmark Dataset'), { target: { value: 'metr_la' } });
    await waitFor(() => {
      expect(screen.getByText('63.80 mph')).toBeInTheDocument();
    });
    expect(vi.mocked(L.map).mock.calls.length).toBeGreaterThan(mapCallsBeforeRestore);

    unmount();
  });
});
