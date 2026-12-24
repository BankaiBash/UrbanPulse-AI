import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { urbanPulseApi } from '../api/client';
import { FloodSusceptibility } from '../pages/FloodSusceptibility';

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
  const geoJsonMock = {
    addTo: vi.fn().mockReturnThis(),
  };
  return {
    default: {
      map: vi.fn(() => mapMock),
      tileLayer: vi.fn(() => ({ addTo: vi.fn() })),
      layerGroup: vi.fn(() => layerGroupMock),
      geoJSON: vi.fn(() => geoJsonMock),
    },
  };
});

function setupFloodMocks() {
  vi.spyOn(urbanPulseApi, 'getFloodOverview').mockResolvedValue({
    city_id: 'kolkata',
    city_label: 'Kolkata, West Bengal, India',
    approach: 'RULE_BASED_INDEX',
    score_type: 'RELATIVE_SUSCEPTIBILITY_INDEX',
    is_flood_probability: false,
    availability_status: 'AVAILABLE',
    ward_count: 141,
    h3_res7_count: 195,
    h3_res8_count: 1365,
    ward_tier_counts: { MODERATE: 70, HIGH: 61, VERY_HIGH: 5, LOW: 5 },
    excluded_unavailable_factors: ['waterway_proximity', 'road_density', 'impervious_built_up_fraction'],
    probability_disclaimer: 'Relative terrain-driven susceptibility [0, 1] — NOT calibrated flood probability.',
  });

  vi.spyOn(urbanPulseApi, 'getFloodDistribution').mockResolvedValue({
    city_id: 'kolkata',
    approach: 'RULE_BASED_INDEX',
    is_flood_probability: false,
    levels: [
      {
        level: 'wards',
        row_count: 141,
        score_mean: 0.4843,
        score_median: 0.49,
        score_min: 0.14,
        score_max: 0.85,
        tier_counts: { LOW: 5, MODERATE: 70, HIGH: 61, VERY_HIGH: 5 },
      },
      {
        level: 'h3_res7',
        row_count: 195,
        score_mean: 0.4629,
        score_median: 0.47,
        score_min: 0.18,
        score_max: 0.81,
        tier_counts: { LOW: 2, MODERATE: 118, HIGH: 69, VERY_HIGH: 6 },
      },
    ],
  });

  vi.spyOn(urbanPulseApi, 'getFloodContributions').mockResolvedValue({
    city_id: 'kolkata',
    approach: 'RULE_BASED_INDEX',
    global_factor_shares: {
      contrib_twi_norm: { mean_contribution: 0.1357, mean_share_pct: 28.02 },
    },
    pagination: { total: 1, offset: 0, limit: 150, returned: 1 },
    items: [
      {
        unit_id: '108',
        susceptibility_score: 0.84,
        susceptibility_tier: 'VERY_HIGH',
        contrib_inv_elevation: 0.24,
        contrib_twi_norm: 0.26,
        contrib_inv_slope: 0.16,
        contrib_sink_norm: 0.18,
      },
    ],
  });

  vi.spyOn(urbanPulseApi, 'getFloodMethodology').mockResolvedValue({
    city_id: 'kolkata',
    approach: 'RULE_BASED_INDEX',
    is_flood_probability: false,
    probability_disclaimer: 'NOT flood probability.',
    baseline_weights: { inv_elevation: 0.25, twi_norm: 0.3, inv_slope: 0.2, sink_norm: 0.25 },
    tier_thresholds: { LOW: '[0.00, 0.25)' },
    excluded_unavailable_factors: ['waterway_proximity'],
    sensitivity_analysis_wards: [
      { scheme: 'equal_weights', spearman_rho_vs_baseline: 0.999, tier_agreement_pct: 99.3, max_rank_shift: 8 },
    ],
    lofo_ranking_stability_wards: [],
    spatial_discontinuities_wards: {},
    supervised_metrics_status: 'NOT_APPLICABLE (0 observed flood labels)',
    notes: [],
  });

  vi.spyOn(urbanPulseApi, 'getFloodWards').mockResolvedValue({
    type: 'FeatureCollection',
    level: 'wards',
    approach: 'RULE_BASED_INDEX',
    is_flood_probability: false,
    pagination: { total: 1, offset: 0, limit: 150, returned: 1 },
    features: [
      {
        type: 'Feature',
        geometry: {
          type: 'Polygon',
          coordinates: [[[88.3, 22.5], [88.35, 22.5], [88.35, 22.55], [88.3, 22.55], [88.3, 22.5]]],
        },
        properties: {
          ward_id: '108',
          susceptibility_score: 0.84,
          susceptibility_tier: 'VERY_HIGH',
          elevation_mean_m: 3.04,
          slope_mean_deg: 1.1,
          tpi_mean_m: -0.2,
          sink_depth_mean_m: 2.3,
          twi_mean: 9.4,
          waterway_length_km: null,
          built_up_fraction: null,
          observed_flood_label: null,
          is_flood_probability: false,
        },
      },
    ],
  });

  const h3Spy = vi.spyOn(urbanPulseApi, 'getFloodH3').mockResolvedValue({
    type: 'FeatureCollection',
    level: 'h3_res7',
    approach: 'RULE_BASED_INDEX',
    is_flood_probability: false,
    pagination: { total: 1, offset: 0, limit: 1400, returned: 1 },
    features: [
      {
        type: 'Feature',
        geometry: {
          type: 'Polygon',
          coordinates: [[[88.3, 22.5], [88.35, 22.5], [88.35, 22.55], [88.3, 22.55], [88.3, 22.5]]],
        },
        properties: {
          h3_index: '873cc1a00ffffff',
          susceptibility_score: 0.62,
          susceptibility_tier: 'HIGH',
          elevation_mean_m: 4.5,
          slope_mean_deg: 1.4,
          tpi_mean_m: -0.1,
          sink_depth_mean_m: 1.8,
          twi_mean: 8.2,
          waterway_length_km: null,
          built_up_fraction: null,
          observed_flood_label: null,
          is_flood_probability: false,
        },
      },
    ],
  });

  return { h3Spy };
}

describe('M5.7 FloodSusceptibility Page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders Kolkata flood index, ward inspector, NULL disclosures, and switches to H3 Res 7', async () => {
    const { h3Spy } = setupFloodMocks();
    render(<FloodSusceptibility />);

    await waitFor(() => {
      expect(screen.getByText(/NOT Flood Probability/i)).toBeInTheDocument();
      expect(screen.getByText('Ward 108')).toBeInTheDocument();
      expect(screen.getByText('0.8400')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Spatial Aggregation Level/i), {
      target: { value: 'h3_res7' },
    });

    await waitFor(() => {
      expect(h3Spy).toHaveBeenCalledWith(7, expect.any(Object));
      expect(screen.getByText('H3 873cc1a00ffffff')).toBeInTheDocument();
    });
  });

  it('renders error banner when overview API fails', async () => {
    vi.spyOn(urbanPulseApi, 'getFloodOverview').mockRejectedValue(new Error('Flood API down'));
    vi.spyOn(urbanPulseApi, 'getFloodDistribution').mockRejectedValue(new Error('Flood API down'));
    vi.spyOn(urbanPulseApi, 'getFloodContributions').mockRejectedValue(new Error('Flood API down'));
    vi.spyOn(urbanPulseApi, 'getFloodMethodology').mockRejectedValue(new Error('Flood API down'));

    render(<FloodSusceptibility />);

    await waitFor(() => {
      expect(screen.getByText('Flood API down')).toBeInTheDocument();
    });
  });
});
