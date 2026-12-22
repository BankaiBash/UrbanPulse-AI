import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { urbanPulseApi } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import { AirQualityIntelligence } from '../pages/AirQualityIntelligence';
import { DataExplorer } from '../pages/DataExplorer';
import { DataQualityLineage } from '../pages/DataQualityLineage';
import { OverviewDashboard } from '../pages/OverviewDashboard';
import { WeatherIntelligence } from '../pages/WeatherIntelligence';

describe('UrbanPulse AI Frontend — M1.6 Audited Suite', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders honest availability badges', () => {
    const { rerender } = render(<StatusBadge status="AVAILABLE" />);
    expect(screen.getByText('AVAILABLE')).toBeInTheDocument();
    rerender(<StatusBadge status="PENDING_CREDENTIALS" />);
    expect(screen.getByText('PENDING_CREDENTIALS')).toBeInTheDocument();
    rerender(<StatusBadge status="UNAVAILABLE" />);
    expect(screen.getByText('UNAVAILABLE')).toBeInTheDocument();
  });

  it('surfaces backend HTTP error detail cleanly in urbanPulseApi', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ detail: 'start_date must not be after end_date' }), {
        status: 400,
        headers: { 'Content-Type': 'application/json' },
      }),
    );
    await expect(urbanPulseApi.getHealth()).rejects.toThrow('start_date must not be after end_date');
  });

  it('renders OverviewDashboard loading state then live backend metrics', async () => {
    vi.spyOn(urbanPulseApi, 'getWarehouseSummary').mockResolvedValue({
      total_datasets: 9,
      availability_breakdown: { AVAILABLE: 3, PENDING_CREDENTIALS: 2, UNAVAILABLE: 2, PARTIALLY_AVAILABLE: 2 },
      ingestion_runs_recorded: 2,
      datasets: [{ dataset_id: 'weather_observations', availability_status: 'AVAILABLE', record_count: 5760, provenance: 'HISTORICAL' }],
    });
    vi.spyOn(urbanPulseApi, 'getWeatherSummary').mockResolvedValue({
      domain: 'weather',
      city_id: 'kolkata',
      available: true,
      record_count: 5760,
      valid_count: 5760,
      warning_count: 0,
      invalid_count: 0,
      coverage_start_utc: '2025-01-01T00:00:00+05:30',
      coverage_end_utc: '2025-01-30T23:00:00+05:30',
      parameters: ['temperature_2m', 'precipitation'],
    });
    vi.spyOn(urbanPulseApi, 'getGeospatialSummary').mockResolvedValue({
      city_id: 'kolkata',
      storage_crs: 'EPSG:4326',
      metric_crs: 'EPSG:32645',
      wards: { distinct_wards: 141, total_area_km2: 186.573 },
      roads: null,
      waterways: null,
      elevation: { elevation_stats_m: { mean: 5.806, valid_pixels: 1244160 } },
      h3: { resolutions: { '7': { cell_count: 195 }, '8': { cell_count: 1365 } } },
    });
    vi.spyOn(urbanPulseApi, 'getWarehouseQuality').mockResolvedValue({
      count: 1,
      items: [
        {
          dataset_id: 'kolkata_roads',
          availability_status: 'UNAVAILABLE',
          record_count: 0,
          completeness_pct: null,
          validity_pct: null,
          uniqueness_pct: null,
          consistency_status: 'UNAVAILABLE',
          freshness_utc: null,
          quality_score: null,
          notes: 'Overpass timed out',
        },
      ],
    });
    vi.spyOn(urbanPulseApi, 'getIngestionRuns').mockResolvedValue({ count: 0, items: [] });

    render(<OverviewDashboard />);
    expect(screen.getByTestId('overview-loading')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('Kolkata Urban Overview')).toBeInTheDocument();
    });
    expect(screen.getAllByText('5,760').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('141')).toBeInTheDocument();
    expect(screen.getByText('NULL')).toBeInTheDocument();
  });

  it('displays error banner when backend fails on OverviewDashboard', async () => {
    vi.spyOn(urbanPulseApi, 'getWarehouseSummary').mockRejectedValue(new Error('Network offline'));
    vi.spyOn(urbanPulseApi, 'getWeatherSummary').mockRejectedValue(new Error('Network offline'));
    vi.spyOn(urbanPulseApi, 'getGeospatialSummary').mockRejectedValue(new Error('Network offline'));
    vi.spyOn(urbanPulseApi, 'getWarehouseQuality').mockRejectedValue(new Error('Network offline'));
    vi.spyOn(urbanPulseApi, 'getIngestionRuns').mockRejectedValue(new Error('Network offline'));

    render(<OverviewDashboard />);
    await waitFor(() => {
      expect(screen.getByText('Backend Connection Error')).toBeInTheDocument();
    });
    expect(screen.getByText('Network offline')).toBeInTheDocument();
  });

  it('renders WeatherIntelligence summary stats and switches granularity', async () => {
    const spy = vi.spyOn(urbanPulseApi, 'getWeatherAggregates').mockResolvedValue({
      count: 2,
      items: [
        { period: '2025-01-01', parameter: 'temperature_2m', unit: '°C', total_rows: 24, non_null_rows: 24, min_val: 14.0, avg_val: 19.5, max_val: 25.0 },
        { period: '2025-01-02', parameter: 'temperature_2m', unit: '°C', total_rows: 24, non_null_rows: 24, min_val: 13.5, avg_val: 20.5, max_val: 26.5 },
      ],
    });

    render(<WeatherIntelligence />);
    await waitFor(() => {
      expect(screen.getByText('13.5 °C')).toBeInTheDocument();
    });
    expect(screen.getByText('26.5 °C')).toBeInTheDocument();
    expect(screen.getByText('48')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Monthly' }));
    await waitFor(() => {
      expect(spy).toHaveBeenCalledWith('monthly', 'temperature_2m', expect.any(Object));
    });
  });

  it('ignores stale out-of-order weather responses when date filters change rapidly', async () => {
    let resolveFirst!: (v: { count: number; items: Array<{ period: string; parameter: string; unit: string; total_rows: number; non_null_rows: number; min_val: number; avg_val: number; max_val: number }> }) => void;
    let resolveSecond!: (v: { count: number; items: Array<{ period: string; parameter: string; unit: string; total_rows: number; non_null_rows: number; min_val: number; avg_val: number; max_val: number }> }) => void;

    const firstPromise = new Promise<{ count: number; items: Array<{ period: string; parameter: string; unit: string; total_rows: number; non_null_rows: number; min_val: number; avg_val: number; max_val: number }> }>((res) => {
      resolveFirst = res;
    });
    const secondPromise = new Promise<{ count: number; items: Array<{ period: string; parameter: string; unit: string; total_rows: number; non_null_rows: number; min_val: number; avg_val: number; max_val: number }> }>((res) => {
      resolveSecond = res;
    });

    vi.spyOn(urbanPulseApi, 'getWeatherAggregates')
      .mockReturnValueOnce(firstPromise)
      .mockReturnValueOnce(secondPromise);

    render(<WeatherIntelligence />);
    fireEvent.change(screen.getByLabelText('Start date'), { target: { value: '2025-01-05' } });

    // Newer second request resolves first
    resolveSecond({
      count: 1,
      items: [{ period: '2025-01-05', parameter: 'temperature_2m', unit: '°C', total_rows: 24, non_null_rows: 24, min_val: 15.0, avg_val: 20.0, max_val: 25.0 }],
    });
    await waitFor(() => {
      expect(screen.getByText('1 period(s)')).toBeInTheDocument();
    });

    // Stale first request resolves later and MUST NOT overwrite newer 1-period state
    resolveFirst({
      count: 2,
      items: [
        { period: '2025-01-01', parameter: 'temperature_2m', unit: '°C', total_rows: 24, non_null_rows: 24, min_val: 10.0, avg_val: 15.0, max_val: 20.0 },
        { period: '2025-01-02', parameter: 'temperature_2m', unit: '°C', total_rows: 24, non_null_rows: 24, min_val: 11.0, avg_val: 16.0, max_val: 21.0 },
      ],
    });
    await waitFor(() => {
      expect(screen.getByText('1 period(s)')).toBeInTheDocument();
    });
  });

  it('filters and paginates DataExplorer datasets cleanly', async () => {
    const items = Array.from({ length: 8 }, (_, idx) => ({
      dataset_id: `dataset_${idx + 1}`,
      dataset_name: `Dataset ${idx + 1}`,
      source: 'Test Source',
      license: 'CC BY 4.0',
      city_id: 'kolkata',
      storage_format: 'Parquet',
      schema_version: '1.0.0',
      record_count: (idx + 1) * 100,
      quality_status: 'GOOD',
      availability_status: 'AVAILABLE',
      provenance: 'HISTORICAL',
      crs: 'EPSG:4326',
    }));
    vi.spyOn(urbanPulseApi, 'getWarehouseDatasets').mockResolvedValue({ count: 8, items });

    render(<DataExplorer />);
    await waitFor(() => {
      expect(screen.getByText('Showing 1–6 of 8 dataset(s)')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect(screen.getByText('Showing 7–8 of 8 dataset(s)')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Filter datasets'), { target: { value: 'dataset_3' } });
    expect(screen.getByText('Showing 1–1 of 1 dataset(s)')).toBeInTheDocument();
  });

  it('shows honest PENDING_CREDENTIALS state on AirQualityIntelligence', async () => {
    vi.spyOn(urbanPulseApi, 'getAirQualitySummary').mockResolvedValue({
      domain: 'air_quality',
      city_id: 'kolkata',
      available: false,
      record_count: 0,
      valid_count: 0,
      warning_count: 0,
      invalid_count: 0,
      coverage_start_utc: null,
      coverage_end_utc: null,
      parameters: [],
      message: 'OPENAQ_API_KEY not configured.',
    });
    vi.spyOn(urbanPulseApi, 'getAirQualityStations').mockResolvedValue({ count: 0, items: [] });

    render(<AirQualityIntelligence />);
    await waitFor(() => {
      expect(screen.getByText(/OpenAQ v3 Data Unavailable/)).toBeInTheDocument();
    });
    expect(screen.getByText('PENDING_CREDENTIALS')).toBeInTheDocument();
  });

  it('never displays fake score when backend returns NULL on DataQualityLineage', async () => {
    vi.spyOn(urbanPulseApi, 'getWarehouseQuality').mockResolvedValue({
      count: 1,
      items: [
        {
          dataset_id: 'air_quality_observations',
          availability_status: 'PENDING_CREDENTIALS',
          record_count: 0,
          completeness_pct: null,
          validity_pct: null,
          uniqueness_pct: null,
          consistency_status: 'PENDING_CREDENTIALS',
          freshness_utc: null,
          quality_score: null,
          notes: 'Pending key',
        },
      ],
    });
    vi.spyOn(urbanPulseApi, 'getWarehouseLineage').mockResolvedValue({
      count: 1,
      items: [{ target: 'air_quality_observations', upstream: ['OpenAQ v3'] }],
    });
    vi.spyOn(urbanPulseApi, 'getIngestionRuns').mockResolvedValue({ count: 0, items: [] });

    render(<DataQualityLineage />);
    await waitFor(() => {
      expect(screen.getByText('Quality Results')).toBeInTheDocument();
    });
    expect(screen.getAllByText('NULL').length).toBeGreaterThanOrEqual(4);
  });
});
