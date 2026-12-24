import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { urbanPulseApi } from '../api/client';
import { AirQualityForecasting } from '../pages/AirQualityForecasting';

vi.mock('leaflet', () => {
  const mapMock = {
    setView: vi.fn().mockReturnThis(),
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
    },
  };
});

function setupAqMocks() {
  vi.spyOn(urbanPulseApi, 'getAqForecastOverview').mockResolvedValue({
    city_id: 'kolkata',
    city_label: 'Kolkata, West Bengal, India',
    dataset_id: 'kolkata_air_quality_cams',
    data_type: 'MODEL_PREDICTED',
    source_name: 'Open-Meteo Air Quality API (Copernicus CAMS)',
    spatial_scale: 'GRID_45KM',
    openaq_status: 'PENDING_CREDENTIALS',
    availability_status: 'AVAILABLE',
    total_clean_long_rows: 4464,
    total_aligned_rows: 744,
    matched_weather_rows: 720,
    temporal_start_utc: '2024-12-31T18:30:00+00:00',
    temporal_end_utc: '2025-01-31T17:30:00+00:00',
    supported_horizons_hours: [1, 3, 6, 12],
    unsupported_horizons_hours: [24],
    horizon_policy_note: 'Span is 31.0 days (< 60 days): 1h, 3h, 6h, 12h supported; 24h excluded.',
    dataset_sha256: 'abc123',
    model_version: 'm4_5_aq_v1',
    models_available_count: 72,
    caveats: ['OpenAQ v3 PENDING_CREDENTIALS'],
  });

  vi.spyOn(urbanPulseApi, 'getAqForecastPollutants').mockResolvedValue({
    dataset_id: 'kolkata_air_quality_cams',
    data_type: 'MODEL_PREDICTED',
    pollutants: [
      {
        parameter: 'pm25',
        unit: 'µg/m³',
        total_rows: 744,
        valid_rows: 744,
        missing_rows: 0,
        missing_pct: 0,
        outlier_flagged_rows: 16,
        min_value: 40,
        median_value: 123.9,
        max_value: 363.2,
        supported_horizons_hours: [1, 3, 6, 12],
        unsupported_horizons_hours: [24],
      },
      {
        parameter: 'o3',
        unit: 'µg/m³',
        total_rows: 744,
        valid_rows: 744,
        missing_rows: 0,
        missing_pct: 0,
        outlier_flagged_rows: 0,
        min_value: 0,
        median_value: 83.0,
        max_value: 280.0,
        supported_horizons_hours: [1, 3, 6, 12],
        unsupported_horizons_hours: [24],
      },
    ],
  });

  vi.spyOn(urbanPulseApi, 'getAqForecastStations').mockResolvedValue({
    city_id: 'kolkata',
    dataset_id: 'kolkata_air_quality_cams',
    openaq_status: 'PENDING_CREDENTIALS',
    stations: [
      {
        station_id: 'cams_grid_kolkata',
        station_name: 'Kolkata (CAMS ~45km Grid)',
        spatial_scale: 'GRID_45KM',
        latitude: 22.6,
        longitude: 88.4,
        city_id: 'kolkata',
        dataset_id: 'kolkata_air_quality_cams',
        data_type: 'MODEL_PREDICTED',
      },
    ],
    note: 'OpenAQ pending',
  });

  vi.spyOn(urbanPulseApi, 'getAqForecastEvaluation').mockResolvedValue({
    dataset_id: 'kolkata_air_quality_cams',
    data_type: 'MODEL_PREDICTED',
    model_version: 'm4_5_aq_v1',
    selection_criterion: 'Lowest validation RMSE',
    supported_horizons_hours: [1, 3, 6, 12],
    unsupported_horizons_hours: [24],
    selections: [
      {
        pollutant: 'pm25',
        horizon_hours: 1,
        selected_model: 'ridge',
        val_rmse: 22.1,
        test_metrics: { n_samples: 111, mae: 7.5, rmse: 10.2281, r2: 0.96, smape_pct: 5.5 },
        best_baseline_name: 'persistence',
        best_baseline_test_rmse: 10.2213,
        beats_best_baseline: false,
        rmse_improvement_vs_best_baseline_pct: -0.07,
        conformal_80_half_width: 26.5,
        test_conformal_80_coverage_pct: 99.1,
      },
      {
        pollutant: 'o3',
        horizon_hours: 3,
        selected_model: 'hist_gradient_boosting',
        val_rmse: 21.4,
        test_metrics: { n_samples: 109, mae: 17.2, rmse: 22.6146, r2: 0.87, smape_pct: 20.1 },
        best_baseline_name: 'diurnal_seasonal_naive_24h',
        best_baseline_test_rmse: 30.318,
        beats_best_baseline: true,
        rmse_improvement_vs_best_baseline_pct: 25.41,
        conformal_80_half_width: 19.2,
        test_conformal_80_coverage_pct: 56.88,
      },
    ],
    test_results: [
      {
        pollutant: 'pm25',
        horizon_hours: 1,
        model: 'ridge',
        eval_split: 'test',
        n_samples: 111,
        mae: 7.5,
        rmse: 10.2281,
        r2: 0.96,
        smape_pct: 5.5,
      },
      {
        pollutant: 'o3',
        horizon_hours: 3,
        model: 'hist_gradient_boosting',
        eval_split: 'test',
        n_samples: 109,
        mae: 17.2,
        rmse: 22.6146,
        r2: 0.87,
        smape_pct: 20.1,
      },
    ],
    underperformance_findings: [
      'pm25 h=1h: val-selected ridge (test RMSE=10.2281) underperformed persistence (test RMSE=10.2213; -0.07%).',
    ],
  });

  vi.spyOn(urbanPulseApi, 'getAqForecastMetadata').mockResolvedValue({
    city_id: 'kolkata',
    dataset_id: 'kolkata_air_quality_cams',
    data_type: 'MODEL_PREDICTED',
    openaq_status: 'PENDING_CREDENTIALS',
    manifest: {},
    model_registry: { bundle_sha256: 'deadbeef1234' },
  });

  vi.spyOn(urbanPulseApi, 'getAqForecastObservations').mockResolvedValue({
    dataset_id: 'kolkata_air_quality_cams',
    data_type: 'MODEL_PREDICTED',
    pollutant: 'pm25',
    station_id: 'cams_grid_kolkata',
    unit: 'µg/m³',
    pagination: { total: 1, offset: 0, limit: 144, returned: 1 },
    observations: [
      {
        timestamp_utc: '2025-01-27T00:00:00+00:00',
        timestamp_local: '2025-01-27T05:30:00+05:30',
        station_id: 'cams_grid_kolkata',
        parameter: 'pm25',
        value: 140.0,
        unit: 'µg/m³',
        data_type: 'MODEL_PREDICTED',
        quality_flag: 'VALID',
        temperature_2m: 16.5,
        relative_humidity_2m: 82.0,
        wind_speed_10m: 6.0,
      },
    ],
  });

  vi.spyOn(urbanPulseApi, 'getAqForecastActualVsPredicted').mockResolvedValue({
    dataset_id: 'kolkata_air_quality_cams',
    data_type: 'MODEL_PREDICTED',
    pollutant: 'pm25',
    horizon_hours: 1,
    unit: 'µg/m³',
    eval_split: 'test',
    pagination: { total: 1, offset: 0, limit: 112, returned: 1 },
    points: [
      {
        timestamp_utc: '2025-01-27T00:00:00+00:00',
        timestamp_local: '2025-01-27T05:30:00+05:30',
        station_id: 'cams_grid_kolkata',
        pollutant: 'pm25',
        horizon_hours: 1,
        selected_model: 'ridge',
        actual_value: 142.0,
        predicted_value: 139.5,
        interval_80_lower: 113.0,
        interval_80_upper: 166.0,
      },
    ],
  });

  vi.spyOn(urbanPulseApi, 'getAqForecastExplainability').mockResolvedValue({
    dataset_id: 'kolkata_air_quality_cams',
    data_type: 'MODEL_PREDICTED',
    pollutant: 'pm25',
    horizon_hours: 1,
    selected_model: 'ridge',
    model_version: 'm4_5_aq_v1',
    top_features: [
      { feature: 'target_at_t', importance: 0.72, method: 'standardized_abs_coef' },
    ],
    notes: [],
  });

  const forecastSpy = vi.spyOn(urbanPulseApi, 'postAqForecast').mockImplementation(async (body) => ({
    city_id: 'kolkata',
    dataset_id: 'kolkata_air_quality_cams',
    data_type: 'MODEL_PREDICTED',
    forecast_mode: 'HISTORICAL_BACKTEST',
    station_id: body.station_id,
    pollutant: body.pollutant,
    unit: 'µg/m³',
    horizon_hours: body.horizon_hours,
    model_name: body.pollutant === 'o3' ? 'hist_gradient_boosting' : 'ridge',
    is_val_selected_model: true,
    model_version: 'm4_5_aq_v1',
    artifact_sha256: 'a'.repeat(64),
    origin_timestamp_utc: '2025-01-31T15:30:00+00:00',
    target_timestamp_utc: '2025-01-31T16:30:00+00:00',
    forecast_generated_at_utc: '2026-12-23T08:00:00+00:00',
    current_value: 140.0,
    predicted_value: body.pollutant === 'o3' ? 92.4 : 138.2,
    actual_value: body.pollutant === 'o3' ? 90.0 : 139.0,
    absolute_error: 0.8,
    conformal_80_half_width: 26.5,
    conformal_80_lower: 111.7,
    conformal_80_upper: 164.7,
    notes: [],
  }));

  return { forecastSpy };
}

describe('M4.7 AirQualityForecasting Page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders Kolkata AQ overview, supports pollutant and horizon switching, and disables 24h', async () => {
    const { forecastSpy } = setupAqMocks();
    render(<AirQualityForecasting />);

    await waitFor(() => {
      expect(screen.getByText(/Kolkata Air Quality Forecasting/i)).toBeInTheDocument();
      expect(screen.getByText('138.20 µg/m³')).toBeInTheDocument();
      expect(screen.getByText(/Honest Underperformance Findings \(PM25\)/i)).toBeInTheDocument();
    });

    // 24h horizon option is explicitly disabled
    const opt24 = screen.getByRole('option', { name: /24 hours \(Unsupported/i }) as HTMLOptionElement;
    expect(opt24.disabled).toBe(true);

    // Switch pollutant to o3 and horizon to 3h
    fireEvent.change(screen.getByLabelText(/Pollutant/i), { target: { value: 'o3' } });
    fireEvent.change(screen.getByLabelText(/Forecast Horizon/i), { target: { value: '3' } });

    await waitFor(() => {
      expect(screen.getByText('92.40 µg/m³')).toBeInTheDocument();
      expect(screen.getByText(/22\.61 µg\/m³/i)).toBeInTheDocument();
    });

    expect(forecastSpy).toHaveBeenCalledWith(
      expect.objectContaining({ pollutant: 'o3', horizon_hours: 3 }),
      expect.any(AbortSignal),
    );
  });

  it('renders clean error banner when overview API fails', async () => {
    vi.spyOn(urbanPulseApi, 'getAqForecastOverview').mockRejectedValue(new Error('Backend unavailable'));
    vi.spyOn(urbanPulseApi, 'getAqForecastPollutants').mockRejectedValue(new Error('Backend unavailable'));
    vi.spyOn(urbanPulseApi, 'getAqForecastStations').mockRejectedValue(new Error('Backend unavailable'));
    vi.spyOn(urbanPulseApi, 'getAqForecastEvaluation').mockRejectedValue(new Error('Backend unavailable'));
    vi.spyOn(urbanPulseApi, 'getAqForecastMetadata').mockRejectedValue(new Error('Backend unavailable'));

    render(<AirQualityForecasting />);

    await waitFor(() => {
      expect(screen.getByText('Backend unavailable')).toBeInTheDocument();
    });
  });
});
