import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { urbanPulseApi } from '../api/client';
import { AccidentIntelligence } from '../pages/AccidentIntelligence';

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

function setupAccidentsMocks() {
  vi.spyOn(urbanPulseApi, 'getAccidentsOverview').mockResolvedValue({
    city_id: 'kolkata',
    city_label: 'Kolkata, West Bengal, India',
    modelling_case: 'CASE_C_INSUFFICIENT_DATA',
    availability_status: 'UNAVAILABLE',
    accidents_available: false,
    roads_available: false,
    supervised_ml_feasible: false,
    observation_count: 0,
    ward_count: 141,
    h3_res7_count: 195,
    h3_res8_count: 1365,
    missing_inputs: [{ input: 'historical_road_accidents', status: 'UNAVAILABLE', reason: '0 rows' }],
    disclaimer: 'Kolkata has 0 geocoded accident records and 0 OSM road-network rows.',
  });

  vi.spyOn(urbanPulseApi, 'getAccidentsCoverage').mockResolvedValue({
    city_id: 'kolkata',
    ward_count: 141,
    total_area_km2: 186.573,
    h3_res7_count: 195,
    h3_res8_count: 1365,
    coverage_diagnostics_pct: {
      'Spatial Boundaries (141 Wards / 1,365 H3)': 100,
      '2024 Weather Context (ERA5 8,784h)': 100,
      'OSM Road Network (kolkata_roads)': 0,
      'Geocoded Accident Labels': 0,
    },
    boundary_crs: 'EPSG:4326',
    metric_crs: 'EPSG:32645',
  });

  vi.spyOn(urbanPulseApi, 'getAccidentsHotspots').mockResolvedValue({
    modelling_case: 'CASE_C_INSUFFICIENT_DATA',
    output_type: 'UNAVAILABLE_INSUFFICIENT_DATA',
    accidents_available: false,
    roads_available: false,
    statistical_significance_status: 'UNAVAILABLE',
    fdr_bh_applied: false,
    summary: { status: 'UNAVAILABLE' },
    note: 'Historical hotspots are UNAVAILABLE because 0 Kolkata accident records exist.',
  });

  vi.spyOn(urbanPulseApi, 'getAccidentsRoadNetwork').mockResolvedValue({
    availability_status: 'UNAVAILABLE',
    roads_available: false,
    wards_with_roads: 0,
    h3_res7_with_roads: 0,
    h3_res8_with_roads: 0,
    recommended_source: 'Geofabrik Eastern Zone India',
    note: 'kolkata_roads has 0 rows.',
  });

  vi.spyOn(urbanPulseApi, 'getAccidentsTemporal').mockResolvedValue({
    availability_status: 'UNAVAILABLE',
    sample_size: 0,
    by_hour_local: {},
    by_day_of_week: {},
    by_month: {},
    limitation: 'Zero historical accident observations exist.',
  });

  vi.spyOn(urbanPulseApi, 'getAccidentsRelationships').mockResolvedValue({
    weather_context_status: 'AVAILABLE_CONTEXT_ONLY',
    weather_sample_size: 8784,
    weather_spatial_resolution: 'Single ~25 km ERA5 grid point',
    annual_wet_hours: 1836,
    annual_heavy_rain_hours_ge10mm: 32,
    monthly_weather_hazard: [{ month: '2024-07', hours: 744, wet_hours: 410, heavy_rain_hours_ge10mm: 10, high_wind_hours_ge25kmh: 2 }],
    traffic_relationship_status: 'UNAVAILABLE',
    traffic_limitation: 'M3 METR-LA excluded.',
    weather_limitation: 'Weather hazard context only.',
  });

  vi.spyOn(urbanPulseApi, 'getAccidentsMethodology').mockResolvedValue({
    modelling_case: 'CASE_C_INSUFFICIENT_DATA',
    supervised_ml_feasible: false,
    reason: 'Kolkata has 0 geocoded accident records and 0 OSM road-network rows.',
    required_data_to_unlock: ['Geocoded crash records', 'Geofabrik OSM road network'],
    excluded_datasets: { metr_la: 'Los Angeles 2012 benchmark' },
    distinction_note: 'Historical hotspots are strictly distinct from relative road-risk exposure.',
    null_semantics_verified: true,
  });

  vi.spyOn(urbanPulseApi, 'getAccidentsWards').mockResolvedValue({
    type: 'FeatureCollection',
    level: 'wards',
    availability_status: 'UNAVAILABLE',
    pagination: { total: 141, offset: 0, limit: 150, returned: 1 },
    features: [
      {
        type: 'Feature',
        geometry: { type: 'Polygon', coordinates: [[[88.35, 22.56], [88.36, 22.56], [88.36, 22.57], [88.35, 22.56]]] },
        properties: {
          ward_id: '046',
          area_km2: 1.25,
          road_data_available: false,
          road_length_km: null,
          intersection_count: null,
          accident_data_available: false,
          accident_count: null,
          hotspot_z_score: null,
          relative_road_risk_index: null,
          era5_2024_wet_hours_gt0mm: 1836,
        },
      },
    ],
  });

  vi.spyOn(urbanPulseApi, 'getAccidentsH3').mockResolvedValue({
    type: 'FeatureCollection',
    level: 'h3_res7',
    availability_status: 'UNAVAILABLE',
    pagination: { total: 195, offset: 0, limit: 1400, returned: 1 },
    features: [
      {
        type: 'Feature',
        geometry: { type: 'Polygon', coordinates: [[[88.35, 22.56], [88.36, 22.56], [88.36, 22.57], [88.35, 22.56]]] },
        properties: {
          h3_index: '873cc22a3ffffff',
          cell_area_km2: 5.16,
          road_data_available: false,
          road_length_km: null,
          intersection_count: null,
          accident_data_available: false,
          accident_count: null,
        },
      },
    ],
  });
}

describe('AccidentIntelligence page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders honest CASE_C_INSUFFICIENT_DATA banner, NULL semantics, and switches map layers', async () => {
    setupAccidentsMocks();
    render(<AccidentIntelligence />);

    await waitFor(() => {
      expect(screen.getByText(/Kolkata Road Accident Intelligence — CASE_C_INSUFFICIENT_DATA/i)).toBeInTheDocument();
      expect(screen.getByText('KMC Ward 046')).toBeInTheDocument();
    });

    expect(screen.getAllByText('Unavailable (NULL)').length).toBeGreaterThanOrEqual(3);

    fireEvent.click(screen.getByRole('button', { name: 'H3 Res 7 (195)' }));
    await waitFor(() => {
      expect(urbanPulseApi.getAccidentsH3).toHaveBeenCalledWith(7, expect.any(Object));
      expect(screen.getByText('H3 Cell 873cc22a3ffffff')).toBeInTheDocument();
    });
  });

  it('renders error state when overview endpoint fails', async () => {
    vi.spyOn(urbanPulseApi, 'getAccidentsOverview').mockRejectedValue(new Error('Network offline'));
    render(<AccidentIntelligence />);

    await waitFor(() => {
      expect(screen.getByText('Road Accident Intelligence Unavailable')).toBeInTheDocument();
    });
    expect(screen.getByText('Network offline')).toBeInTheDocument();
  });
});
