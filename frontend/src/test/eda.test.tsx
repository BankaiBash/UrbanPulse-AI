import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { urbanPulseApi } from '../api/client';
import { AnomaliesQualityTab } from '../components/eda/AnomaliesQualityTab';
import { DistributionsTab } from '../components/eda/DistributionsTab';
import { SpatialEdaTab } from '../components/eda/SpatialEdaTab';
import { TemporalTab } from '../components/eda/TemporalTab';
import { ExploratoryIntelligence } from '../pages/ExploratoryIntelligence';
import type {
  DatasetProvenance,
  EdaAnomalyResponse,
  EdaGeospatialResponse,
  EdaTemporalResponse,
  UnivariateAnalysisResult,
} from '../types/eda';
import {
  correlationCellColor,
  formatNumber,
  toAcfChartData,
  toHistogramData,
  toKdeData,
  toPcaScreeData,
} from '../utils/edaTransforms';

const BASE_PROV: DatasetProvenance = {
  dataset_id: 'weather_observations',
  dataset_scope: 'pilot_jan_2025',
  warehouse_view: 'weather_observations',
  data_type: 'HISTORICAL',
  availability_status: 'AVAILABLE',
  source: 'Open-Meteo ERA5',
  city_id: 'kolkata',
  row_count: 720,
  distinct_timestamps: 720,
  temporal_coverage_start: '2025-01-01T00:00:00+05:30',
  temporal_coverage_end: '2025-01-30T23:00:00+05:30',
  available_variables: ['temperature_2m'],
  units: { temperature_2m: '°C' },
  limitations: [],
  caveats: [],
};

const SAMPLE_UNIVARIATE: UnivariateAnalysisResult = {
  dataset_scope: 'pilot_jan_2025',
  provenance: BASE_PROV,
  variable: 'temperature_2m',
  unit: '°C',
  descriptive: {
    variable: 'temperature_2m',
    unit: '°C',
    total_count: 720,
    valid_count: 720,
    missing_count: 0,
    missing_pct: 0,
    mean: 19.163,
    median: 18.2,
    variance: 14.89,
    std: 3.859,
    min: 12.3,
    max: 28.9,
    q1: 16.1,
    q3: 22.3,
    iqr: 6.2,
    percentiles: { p01: 12.8, p05: 13.6, p25: 16.1, p50: 18.2, p75: 22.3, p95: 26.0, p99: 27.4 },
    skewness: 0.368,
    excess_kurtosis: -0.881,
    is_constant: false,
    zero_fraction: 0,
    diagnostics: [],
  },
  circular: null,
  histogram: {
    variable: 'temperature_2m',
    method: 'fd',
    bin_count: 2,
    bin_edges: [12.0, 20.0, 28.0],
    counts: [400, 320],
    suppressed: false,
    suppression_reason: null,
  },
  kde: {
    variable: 'temperature_2m',
    x: [12.0, 20.0, 28.0],
    density: [0.02, 0.1, 0.03],
    suppressed: false,
    suppression_reason: null,
  },
  iqr_outliers: {
    lower_fence: 6.8,
    upper_fence: 31.6,
    below_lower_count: 0,
    above_upper_count: 0,
    total_flagged_count: 0,
    flagged_pct: 0,
    note: 'Statistical outliers may reflect extremes.',
  },
  diagnostics: [],
};

describe('M2.8 Exploratory Data Intelligence Frontend Suite', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('transforms histogram, KDE, PCA scree, ACF, and safe NULL numbers deterministically', () => {
    expect(formatNumber(null, 2)).toBe('NULL');
    expect(formatNumber(19.1626, 2)).toBe('19.16');
    expect(correlationCellColor(null)).toBe('#F1F5F9');
    expect(correlationCellColor(0.8)).toContain('rgba(2, 132, 199');
    expect(correlationCellColor(-0.8)).toContain('rgba(217, 119, 6');

    const hist = toHistogramData(SAMPLE_UNIVARIATE.histogram);
    expect(hist).toHaveLength(2);
    expect(hist[0]).toEqual({ label: '12.0–20.0', midpoint: 16, count: 400 });
    expect(toHistogramData({ ...SAMPLE_UNIVARIATE.histogram, suppressed: true })).toEqual([]);

    expect(toKdeData(SAMPLE_UNIVARIATE.kde)).toHaveLength(3);
    expect(toKdeData({ ...SAMPLE_UNIVARIATE.kde, suppressed: true })).toEqual([]);

    const scree = toPcaScreeData({
      dataset_scope: 'pilot_jan_2025',
      provenance: BASE_PROV,
      standardized: true,
      sample_size_used: 720,
      rows_dropped_missing: 0,
      included_variables: ['a', 'b'],
      excluded_variables: {},
      n_components: 2,
      explained_variance_ratio: [0.75, 0.25],
      cumulative_explained_variance: [0.75, 1.0],
      loadings: {},
      scores_total: 720,
      scores_displayed: 2,
      scores_downsampled: true,
      scores: [],
      diagnostics: [],
    });
    expect(scree[0]).toEqual({ component: 'PC1', explainedPct: 75, cumulativePct: 75 });

    const acf = toAcfChartData({
      dataset_scope: 'pilot_jan_2025',
      variable: 'temperature_2m',
      max_lag: 1,
      confidence_bound_method: 'white_noise',
      lags: [{ lag: 1, label: '1h', acf: 0.92, pair_count: 719, ci_95_upper: 0.07, ci_95_lower: -0.07 }],
      strongest_lag: 1,
      strongest_acf: 0.92,
      lag_1_acf: 0.92,
      lag_24_acf: null,
      interpretation: 'Dependence only.',
      diagnostics: [],
    });
    expect(acf[0].acf).toBe(0.92);
  });

  it('builds exact EDA API URLs in urbanPulseApi', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify(SAMPLE_UNIVARIATE), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    );

    await urbanPulseApi.getEdaUnivariate('cams_jan_2025', 'pm2_5', {
      startDate: '2025-01-01',
      endDate: '2025-01-10',
    });

    const calledUrl = String(fetchSpy.mock.calls[0][0]);
    expect(calledUrl).toContain('/eda/univariate?');
    expect(calledUrl).toContain('scope=cams_jan_2025');
    expect(calledUrl).toContain('variable=pm2_5');
    expect(calledUrl).toContain('start_date=2025-01-01');
  });

  it('renders ExploratoryIntelligence tabs and DistributionsTab loading, provenance, variable change, and empty state', async () => {
    vi.spyOn(urbanPulseApi, 'getEdaOverview').mockResolvedValue({
      city_id: 'kolkata',
      selected_weather_scope: 'pilot_jan_2025',
      scopes: [
        {
          scope: 'pilot_jan_2025',
          dataset_id: 'weather_observations',
          data_type: 'HISTORICAL',
          availability_status: 'AVAILABLE',
          source: 'Open-Meteo ERA5',
          row_count: 5760,
          distinct_timestamps: 720,
          temporal_coverage_start: '2025-01-01',
          temporal_coverage_end: '2025-01-30',
          available_variables: ['temperature_2m'],
          units: { temperature_2m: '°C' },
          supports_temporal: true,
          supports_seasonal: false,
          supports_spatial: false,
          limitations: [],
          caveats: [],
        },
      ],
      unavailable_domains: [],
      highlights: {},
      cache_stats: {},
      diagnostics: [],
    });

    const uniSpy = vi.spyOn(urbanPulseApi, 'getEdaUnivariate').mockResolvedValue(SAMPLE_UNIVARIATE);

    render(<ExploratoryIntelligence />);
    expect(screen.getByRole('tab', { name: 'Distributions' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'Relationships' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Temporal Intelligence' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Spatial EDI' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Anomalies & Quality' })).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('HISTORICAL')).toBeInTheDocument();
    });
    expect(screen.getByText('19.163')).toBeInTheDocument();

    // Switch scope to CAMS and verify new API call + MODEL_PREDICTED provenance
    uniSpy.mockResolvedValueOnce({
      ...SAMPLE_UNIVARIATE,
      dataset_scope: 'cams_jan_2025',
      variable: 'pm2_5',
      unit: 'µg/m³',
      provenance: { ...BASE_PROV, dataset_scope: 'cams_jan_2025', data_type: 'MODEL_PREDICTED' },
      descriptive: { ...SAMPLE_UNIVARIATE.descriptive, valid_count: 0, missing_count: 744, missing_pct: 100 },
    });

    fireEvent.change(screen.getByLabelText('Dataset Scope'), { target: { value: 'cams_jan_2025' } });
    await waitFor(() => {
      expect(screen.getByText('MODEL_PREDICTED')).toBeInTheDocument();
    });
    expect(screen.getByText('No Valid Observations Available')).toBeInTheDocument();
  });

  it('displays error banner cleanly in DistributionsTab when API fails', async () => {
    vi.spyOn(urbanPulseApi, 'getEdaUnivariate').mockRejectedValue(new Error('Invalid variable requested'));
    render(<DistributionsTab />);
    await waitFor(() => {
      expect(screen.getByRole('alert')).toBeInTheDocument();
    });
    expect(screen.getByText('Invalid variable requested')).toBeInTheDocument();
  });

  it('honestly suppresses seasonal comparison for January-only scope in TemporalTab', async () => {
    const tempPayload: EdaTemporalResponse = {
      dataset_scope: 'pilot_jan_2025',
      provenance: BASE_PROV,
      variable: 'temperature_2m',
      unit: '°C',
      start_date: null,
      end_date: null,
      granularity: 'both',
      quality: {
        dataset_scope: 'pilot_jan_2025',
        provenance: BASE_PROV,
        variable: 'temperature_2m',
        timezone: 'Asia/Kolkata',
        total_rows: 720,
        valid_value_count: 720,
        missing_value_count: 0,
        missing_value_pct: 0,
        invalid_timestamp_count: 0,
        duplicate_timestamp_count: 0,
        is_monotonic_increasing: true,
        expected_hourly_slots: 720,
        observed_unique_timestamps: 720,
        missing_hourly_intervals: 0,
        hourly_coverage_pct: 100,
        temporal_coverage_start: '2025-01-01',
        temporal_coverage_end: '2025-01-30',
        missing_interval_samples: [],
        diagnostics: [],
      },
      diurnal: {
        dataset_scope: 'pilot_jan_2025',
        provenance: BASE_PROV,
        variable: 'temperature_2m',
        unit: '°C',
        timezone: 'Asia/Kolkata',
        sample_count: 720,
        missing_count: 0,
        missing_pct: 0,
        bins: [{ hour: 14, valid_count: 30, expected_days: 30, missing_count: 0, mean: 25.65, median: 25.5, min: 21, max: 28.9, std: 1.5, p10: 23, p90: 27 }],
        peak_hour: 14,
        peak_mean: 25.65,
        trough_hour: 4,
        trough_mean: 14.64,
        diurnal_amplitude: 11.01,
        incomplete_days_count: 0,
        diagnostics: [],
      },
      daily: { dataset_scope: 'pilot_jan_2025', variable: 'temperature_2m', unit: '°C', total_days: 30, complete_days: 30, incomplete_days: 0, rows: [], diagnostics: [] },
      monthly: { dataset_scope: 'pilot_jan_2025', variable: 'temperature_2m', unit: '°C', total_months: 1, complete_months: 0, incomplete_months: 1, month_to_month_mean_std: null, rows: [], diagnostics: [] },
      seasonal: {
        dataset_scope: 'pilot_jan_2025',
        variable: 'temperature_2m',
        unit: '°C',
        supported: false,
        suppression_reason: 'Seasonal comparisons are suppressed for pilot_jan_2025 (January only).',
        seasons: [],
        kruskal_wallis_h: null,
        kruskal_wallis_p: null,
        highest_mean_season: null,
        lowest_mean_season: null,
        seasonal_range: null,
        diagnostics: [],
      },
      acf: {
        dataset_scope: 'pilot_jan_2025',
        variable: 'temperature_2m',
        max_lag: 48,
        confidence_bound_method: 'white_noise',
        lags: [{ lag: 1, label: '1h', acf: 0.928, pair_count: 719, ci_95_upper: 0.073, ci_95_lower: -0.073 }],
        strongest_lag: 24,
        strongest_acf: 0.93,
        lag_1_acf: 0.928,
        lag_24_acf: 0.93,
        interpretation: 'Temporal dependence only.',
        diagnostics: [],
      },
      weekday_weekend: {
        dataset_scope: 'pilot_jan_2025',
        variable: 'temperature_2m',
        unit: '°C',
        weekday: { group: 'weekday', valid_count: 528, missing_count: 0, mean: 19.22, median: 18.4, std: 3.9, ci_95_low: 18.9, ci_95_high: 19.5 },
        weekend: { group: 'weekend', valid_count: 192, missing_count: 0, mean: 19.01, median: 17.7, std: 3.7, ci_95_low: 18.5, ci_95_high: 19.5 },
        mean_difference: -0.208,
        median_difference: -0.7,
        diff_ci_95_low: -0.83,
        diff_ci_95_high: 0.41,
        welch_t_stat: -0.656,
        welch_p_value: 0.513,
        mann_whitney_u: 49192.5,
        mann_whitney_p_value: 0.545,
        cohens_d: -0.054,
        rank_biserial_r: -0.03,
        interpretation: 'Negligible calendar difference.',
        diagnostics: [],
      },
      daily_pagination: { offset: 0, limit: 366, total: 30, returned: 30 },
    };

    vi.spyOn(urbanPulseApi, 'getEdaTemporal').mockResolvedValue(tempPayload);

    render(<TemporalTab />);
    await waitFor(() => {
      expect(screen.getByTestId('seasonal-suppressed-notice')).toBeInTheDocument();
    });
    expect(screen.getByText(/Seasonal comparisons are suppressed/i)).toBeInTheDocument();
  });

  it('renders Moran I suppressed state honestly in SpatialEdaTab when OSM road_length_km is NULL', async () => {
    const geoPayload: EdaGeospatialResponse = {
      level: 'h3_res8',
      metric: 'road_length_km',
      validation: {
        dataset_scope: 'h3_res8',
        provenance: { ...BASE_PROV, dataset_scope: 'h3_res8', data_type: 'REAL_OBSERVED', availability_status: 'PARTIALLY_AVAILABLE' },
        feature_count: 1365,
        crs_epsg: 'EPSG:4326',
        expected_crs: 'EPSG:4326',
        crs_is_expected: true,
        geometry_types: { Polygon: 1365 },
        valid_geometry_count: 1365,
        invalid_geometry_count: 0,
        empty_geometry_count: 0,
        null_geometry_count: 0,
        duplicate_geometry_count: 0,
        repaired_geometry_count: 0,
        total_area_km2: 1095.82,
        intersection_integrity: null,
        unavailable_columns: ['road_length_km', 'waterway_length_km'],
        diagnostics: [],
      },
      wards_summary: null,
      h3_summary: null,
      h3_comparison: null,
      morans_i: {
        dataset_scope: 'h3_res8',
        provenance: { ...BASE_PROV, dataset_scope: 'h3_res8', data_type: 'REAL_OBSERVED' },
        variable: 'road_length_km',
        unit: 'km',
        weights_type: 'h3_k1_ring',
        weight_normalization: 'row_standardized',
        computed: false,
        suppression_reason: 'Insufficient spatial coverage (0% valid; OSM unavailable).',
        total_units: 1365,
        valid_units: 0,
        coverage_pct: 0,
        connected_units: 0,
        isolated_units: 0,
        total_neighbor_links: 0,
        mean_neighbors: null,
        morans_i: null,
        expected_i: null,
        permutations: 199,
        random_seed: 42,
        pseudo_p_value: null,
        z_score_perm: null,
        clustering_pattern: null,
        interpretation: 'Insufficient spatial coverage.',
        diagnostics: [],
      },
      relationships: {
        dataset_scope: 'h3_res8',
        provenance: { ...BASE_PROV, dataset_scope: 'h3_res8', data_type: 'REAL_OBSERVED' },
        relationships: [],
        diagnostics: [],
      },
      records_pagination: null,
    };

    vi.spyOn(urbanPulseApi, 'getEdaGeospatial').mockResolvedValue(geoPayload);
    vi.spyOn(urbanPulseApi, 'getWardsGeoJson').mockResolvedValue({ type: 'FeatureCollection', features: [] });
    vi.spyOn(urbanPulseApi, 'getH3GeoJson').mockResolvedValue({ type: 'FeatureCollection', features: [] });

    render(<SpatialEdaTab />);
    await waitFor(() => {
      expect(screen.getByText("Moran's I Suppressed")).toBeInTheDocument();
    });
    expect(screen.getByText(/OSM unavailable/i)).toBeInTheDocument();
  });

  it('filters anomalies and renders Statistical Anomaly (Inspect) + NULL quality scores in AnomaliesQualityTab', async () => {
    const anomResp: EdaAnomalyResponse = {
      method_filter: 'consensus',
      pagination: { offset: 0, limit: 20, total: 1, returned: 1 },
      result: {
        dataset_scope: 'full_year_2024',
        provenance: { ...BASE_PROV, dataset_scope: 'full_year_2024' },
        variable: 'temperature_2m',
        unit: '°C',
        label: 'Statistical Anomaly (Inspect)',
        total_rows: 8784,
        valid_count: 8784,
        missing_count: 0,
        missing_pct: 0,
        median: 26.9,
        mean: 26.2,
        std: 5.3,
        mad: 3.0,
        skewness: -0.35,
        iqr_multiplier: 1.5,
        z_threshold: 3.0,
        mad_threshold: 3.5,
        min_consensus_methods: 2,
        applicable_method_count: 3,
        methods: [
          { method: 'tukey_iqr', applicable: true, suppression_reason: null, threshold_description: 'k = 1.5 × IQR', lower_bound: 13.75, upper_bound: 38.95, flagged_count: 223, flagged_pct: 2.54 },
        ],
        any_method_flagged_count: 223,
        any_method_flagged_pct: 2.54,
        consensus_flagged_count: 21,
        consensus_flagged_pct: 0.24,
        consensus_possible: true,
        temporal_distribution: [{ period: '2024-04', total_flagged: 69, consensus_flagged: 18 }],
        anomalies: [
          {
            label: 'Statistical Anomaly (Inspect)',
            dataset_scope: 'full_year_2024',
            provenance_data_type: 'HISTORICAL',
            variable: 'temperature_2m',
            unit: '°C',
            record_index: 2893,
            timestamp: '2024-04-30T13:00:00+05:30',
            spatial_id: null,
            observed_value: 43.9,
            direction: 'HIGH',
            flagged_by_methods: ['tukey_iqr', 'z_score', 'modified_z_mad'],
            method_count: 3,
            is_consensus: true,
            z_score: 3.34,
            modified_z_score: 3.82,
            deviation_from_median: 17.0,
            iqr_distance_beyond_fence: 4.95,
            thresholds_crossed: {},
            explanation: 'Heatwave peak; inspect as physical extreme.',
          },
        ],
        diagnostics: [],
      },
    };

    const anomSpy = vi.spyOn(urbanPulseApi, 'getEdaAnomalies').mockResolvedValue(anomResp);
    vi.spyOn(urbanPulseApi, 'getEdaQualityIntelligence').mockResolvedValue({
      generated_at_utc: '2026-12-22T12:00:00+00:00',
      total_datasets: 1,
      available_count: 0,
      partially_available_count: 0,
      pending_credentials_count: 1,
      unavailable_count: 0,
      datasets: [
        {
          dataset_id: 'air_quality_observations',
          dataset_scope: null,
          dataset_name: 'OpenAQ v3',
          source: 'OpenAQ',
          data_type: 'REAL_OBSERVED',
          availability_status: 'PENDING_CREDENTIALS',
          row_count: 0,
          duplicate_row_count: null,
          overall_completeness_pct: null,
          registry_quality_score: null,
          freshness_utc: null,
          dataset_age_hours: null,
          temporal_coverage_start: null,
          temporal_coverage_end: null,
          temporal_integrity: null,
          spatial_integrity: null,
          constant_columns: [],
          near_constant_columns: [],
          unavailable_null_columns: [],
          range_violation_total: 0,
          variables: [],
          diagnostics: [],
        },
      ],
      diagnostics: [],
    });
    vi.spyOn(urbanPulseApi, 'getEdaHypothesisTests').mockResolvedValue({
      weather_scope: 'full_year_2024',
      tests: [],
      diagnostics: [],
    });

    render(<AnomaliesQualityTab />);
    await waitFor(() => {
      expect(screen.getAllByText('Statistical Anomaly (Inspect)').length).toBeGreaterThanOrEqual(2);
    });
    expect(screen.getByText('43.90 °C')).toBeInTheDocument();
    expect(screen.getByText('PENDING_CREDENTIALS')).toBeInTheDocument();
    expect(screen.getAllByText('NULL').length).toBeGreaterThanOrEqual(1);

    // Filter change triggers updated backend query
    fireEvent.change(screen.getByLabelText('Filter'), { target: { value: 'tukey_iqr' } });
    await waitFor(() => {
      expect(anomSpy).toHaveBeenCalledWith(
        'full_year_2024',
        'temperature_2m',
        expect.objectContaining({ method: 'tukey_iqr' }),
      );
    });
  });
});
