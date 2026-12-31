import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { urbanPulseApi } from '../api/client';
import { UrbanAssistant } from '../pages/UrbanAssistant';
import type {
  AssistantCapabilitiesResponse,
  AssistantDocsSearchResponse,
  AssistantQueryResponse,
  AssistantStatusResponse,
} from '../types/assistant';

vi.mock('recharts', async () => {
  const actual = await vi.importActual<typeof import('recharts')>('recharts');
  return {
    ...actual,
    ResponsiveContainer: ({ children }: { children: React.ReactNode }) => (
      <div style={{ width: 600, height: 140 }}>{children}</div>
    ),
  };
});

const MOCK_STATUS: AssistantStatusResponse = {
  status: 'READY',
  requested_provider: 'deterministic',
  active_model: 'deterministic-template-v1',
  external_llm_enabled: false,
  provider_available: true,
  fallback_provider: 'deterministic',
  embeddings_available: false,
  docs_index_chunks: 1568,
  registered_tools: 14,
  supported_cities: ['kolkata', 'nyc', 'la'],
  max_concurrent_requests: 8,
  request_timeout_seconds: 25,
  tool_timeout_seconds: 10,
};

const MOCK_CAPS: AssistantCapabilitiesResponse = {
  supported_tools: [
    {
      tool_name: 'flood_susceptibility',
      description: 'Kolkata flood susceptibility index',
      domain: 'flood',
      city_scope: ['kolkata'],
      provenance_badges: ['RULE_BASED_INDEX'],
      read_only: true,
    },
  ],
  capabilities: [
    {
      domain: 'flood_susceptibility',
      city_scope: ['kolkata'],
      support_tier: 'LIMITED',
      example_query: 'Show Kolkata ward 45 flood susceptibility score',
      notes: 'Static rule-based index.',
    },
    {
      domain: 'accident_hotspots_and_kolkata_ridership',
      city_scope: ['kolkata'],
      support_tier: 'BLOCKED',
      example_query: 'List top 10 road accident hotspots in Kolkata',
      notes: 'Zero crash records.',
    },
  ],
  refusal_codes: ['NO_KOLKATA_RIDERSHIP', 'BLOCKED_ACCIDENT_HOTSPOTS'],
  raw_sql_allowed: false,
};

const MOCK_FLOOD_RESPONSE: AssistantQueryResponse = {
  request_id: 'req_1',
  trace_id: 'rt_1',
  status: 'ANSWERED_WITH_CAVEATS',
  intent: 'ANALYTICAL',
  action: 'EXECUTE_TOOLS',
  verbosity: 'concise',
  refusal_code: null,
  city_scope: ['kolkata'],
  domain: 'flood',
  answer:
    '**Kolkata** (static rule-based index):\n- Ward 45: score 0.2519 (MODERATE), not a calibrated flood probability.',
  epistemic_labels: ['static rule-based index (not probability)'],
  provenance_badges: ['RULE_BASED_INDEX'],
  units: { susceptibility_score: '0-1 relative index' },
  time_periods: ['layer_type: static_terrain_index'],
  citations: [
    {
      citation_id: 1,
      source_type: 'STATIC_INDEX',
      source_id: 'kolkata_flood_susceptibility_wards',
      title: 'Tool: flood_susceptibility',
      section: null,
      excerpt: null,
      provenance_badges: ['RULE_BASED_INDEX'],
      ui_route: '/flood',
    },
  ],
  conflicts: [],
  limitations: ['Relative terrain susceptibility index only (is_flood_probability=False).'],
  missing_notes: [],
  suggested_followups: ['Show flood susceptibility factors for that ward'],
  ui_routes: ['/flood'],
  tool_traces: [
    {
      tool_name: 'flood_susceptibility',
      status: 'OK',
      duration_ms: 42.5,
      approved_views: ['kolkata_flood_susceptibility_wards'],
      model_version: 'm5_rule_based_index',
      error_code: null,
    },
  ],
  context_state: {
    active_city: 'kolkata',
    active_domain: 'flood',
    active_ward_id: '45',
    active_station_complex_id: null,
    active_sensor_id: null,
    active_pollutant: null,
    active_horizon_hours: null,
    active_horizon_minutes: null,
  },
  provider_meta: {
    requested_provider: 'deterministic',
    executed_provider: 'deterministic',
    model_name: 'deterministic-template-v1',
    llm_used: false,
    fallback_used: false,
    fallback_reason: null,
    validator_passed: true,
    validation_violations: [],
  },
  validation: {
    passed: true,
    ungrounded_numbers: [],
    forbidden_claims: [],
    missing_attributions: [],
  },
  duration_ms: 48.2,
};

describe('UrbanAssistant (M10.10)', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(urbanPulseApi, 'getAssistantStatus').mockResolvedValue(MOCK_STATUS);
    vi.spyOn(urbanPulseApi, 'getAssistantCapabilities').mockResolvedValue(MOCK_CAPS);
  });

  it('loads runtime status, honest provider badge, and no-raw-SQL governance badge', async () => {
    render(<UrbanAssistant />);
    await waitFor(() => {
      expect(screen.getByText('READY')).toBeInTheDocument();
    });
    expect(screen.getByText('Deterministic Grounded')).toBeInTheDocument();
    expect(screen.getByText('14 Tools')).toBeInTheDocument();
    expect(screen.getByText('1,568 Chunks')).toBeInTheDocument();
    expect(screen.getByText('No Raw SQL')).toBeInTheDocument();
  });

  it('submits grounded query via Enter, shows traces, citations, epistemic badge, and deep link', async () => {
    const onNavigate = vi.fn();
    const querySpy = vi
      .spyOn(urbanPulseApi, 'postAssistantQuery')
      .mockResolvedValue(MOCK_FLOOD_RESPONSE);

    render(<UrbanAssistant onNavigate={onNavigate} />);
    await waitFor(() => {
      expect(screen.getByText('READY')).toBeInTheDocument();
    });

    const input = screen.getByLabelText('Ask UrbanPulse AI');
    fireEvent.change(input, { target: { value: 'Show Kolkata ward 45 flood susceptibility score' } });
    fireEvent.keyDown(input, { key: 'Enter', shiftKey: false });

    await waitFor(() => {
      expect(screen.getByText(/0\.2519/)).toBeInTheDocument();
    });
    expect(querySpy).toHaveBeenCalledTimes(1);
    expect(screen.getByText('Static Rule-Based Index')).toBeInTheDocument();
    expect(screen.getByText('Tool Activity (1 verified read-only call)')).toBeInTheDocument();
    expect(screen.getByText('Source Citations (1)')).toBeInTheDocument();
    expect(screen.getByText('ward: 45')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Open \/flood/i }));
    expect(onNavigate).toHaveBeenCalledWith('flood');
  });

  it('supports Detailed verbosity toggle and passes context_state on follow-up', async () => {
    const querySpy = vi
      .spyOn(urbanPulseApi, 'postAssistantQuery')
      .mockResolvedValueOnce(MOCK_FLOOD_RESPONSE)
      .mockResolvedValueOnce({
        ...MOCK_FLOOD_RESPONSE,
        request_id: 'req_2',
        verbosity: 'detailed',
      });

    render(<UrbanAssistant />);
    await waitFor(() => {
      expect(screen.getByText('READY')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'Detailed' }));
    const input = screen.getByLabelText('Ask UrbanPulse AI');
    fireEvent.change(input, { target: { value: 'Show Kolkata ward 45 flood susceptibility score' } });
    fireEvent.click(screen.getByRole('button', { name: /Submit Query/i }));

    await waitFor(() => {
      expect(screen.getByText('Show flood susceptibility factors for that ward')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText('Show flood susceptibility factors for that ward'));
    await waitFor(() => {
      expect(querySpy).toHaveBeenCalledTimes(2);
    });
    expect(querySpy.mock.calls[0][0].verbosity).toBe('detailed');
    expect(querySpy.mock.calls[1][0].context_state?.active_ward_id).toBe('45');
    expect(querySpy.mock.calls[1][0].history.length).toBe(2);
  });

  it('renders REFUSED_OUT_OF_SCOPE, PARTIAL_DATA conflicts, and UNAVAILABLE states honestly', async () => {
    const refused: AssistantQueryResponse = {
      ...MOCK_FLOOD_RESPONSE,
      request_id: 'req_ref',
      status: 'REFUSED_OUT_OF_SCOPE',
      intent: 'UNSUPPORTED',
      action: 'REFUSE',
      refusal_code: 'NO_KOLKATA_RIDERSHIP',
      answer: 'Kolkata has zero observed ridership.',
      provenance_badges: ['UNAVAILABLE'],
      citations: [],
      tool_traces: [],
      ui_routes: [],
      suggested_followups: [],
    };
    const partial: AssistantQueryResponse = {
      ...MOCK_FLOOD_RESPONSE,
      request_id: 'req_part',
      status: 'PARTIAL_DATA',
      conflicts: [
        {
          topic: 'Source divergence',
          sources: ['cams', 'openaq'],
          summary: 'OpenAQ station differs from coarse CAMS.',
          severity: 'WARNING',
        },
      ],
      missing_notes: ['air_quality_analytics (TIMEOUT): Timed out.'],
      tool_traces: [],
      citations: [],
      ui_routes: [],
      suggested_followups: [],
    };

    vi.spyOn(urbanPulseApi, 'postAssistantQuery')
      .mockResolvedValueOnce(refused)
      .mockResolvedValueOnce(partial);

    render(<UrbanAssistant />);
    await waitFor(() => {
      expect(screen.getByText('READY')).toBeInTheDocument();
    });

    const input = screen.getByLabelText('Ask UrbanPulse AI');
    fireEvent.change(input, { target: { value: 'Predict Kolkata metro ridership' } });
    fireEvent.click(screen.getByRole('button', { name: /Submit Query/i }));
    await waitFor(() => {
      expect(screen.getByText('REFUSED_OUT_OF_SCOPE')).toBeInTheDocument();
    });

    fireEvent.change(input, { target: { value: 'Compare OpenAQ and CAMS' } });
    fireEvent.click(screen.getByRole('button', { name: /Submit Query/i }));
    await waitFor(() => {
      expect(screen.getByText('PARTIAL_DATA')).toBeInTheDocument();
    });
    expect(screen.getByText('Source Differences / Conflicts')).toBeInTheDocument();
    expect(screen.getByText('Incomplete or Unavailable Evidence')).toBeInTheDocument();
  });

  it('surfaces backend error states cleanly on init and query failure', async () => {
    vi.spyOn(urbanPulseApi, 'getAssistantStatus').mockRejectedValue(new Error('Backend offline'));
    vi.spyOn(urbanPulseApi, 'postAssistantQuery').mockRejectedValue(new Error('HTTP 503 Unavailable'));

    render(<UrbanAssistant />);
    await waitFor(() => {
      expect(screen.getByText('Backend offline')).toBeInTheDocument();
    });

    const input = screen.getByLabelText('Ask UrbanPulse AI');
    fireEvent.change(input, { target: { value: 'List datasets' } });
    fireEvent.click(screen.getByRole('button', { name: /Submit Query/i }));
    await waitFor(() => {
      expect(screen.getByText('HTTP 503 Unavailable')).toBeInTheDocument();
    });
  });

  it('executes direct documentation passage search with module filter and empty state', async () => {
    const okDocs: AssistantDocsSearchResponse = {
      request_id: 'req_d1',
      query: 'DST gap',
      status: 'OK',
      executed_strategy: 'hybrid_lexical_rerank',
      retrieval_mode: 'lexical_only',
      embeddings_available: false,
      fallback_used: false,
      warning: null,
      total_index_chunks: 1568,
      returned_hits: 1,
      duration_ms: 6.2,
      hits: [
        {
          rank: 1,
          score: 0.712,
          score_components: { tfidf: 0.65 },
          chunk_id: 'docs/M7_2_DST_RESOLUTION.md::c000',
          doc_id: 'doc_1',
          source_path: 'docs/M7_2_DST_RESOLUTION.md',
          source_type: 'MARKDOWN_DOC',
          doc_type: 'guide',
          module: 'M7',
          city_scope: 'platform',
          title: 'DST Resolution',
          heading_breadcrumb: 'M7.2 > DST',
          version: 'sha256:abc',
          content_sha256: 'abc',
          chunk_sha256: 'def',
          fresh_clone_reproducible: true,
          char_count: 120,
          text: 'Upstream NYC MTA and ERA5 collapse 2026-11-01T05:00Z.',
          excerpt: 'Upstream NYC MTA and ERA5 collapse 2026-11-01T05:00Z.',
        },
      ],
    };
    const emptyDocs: AssistantDocsSearchResponse = {
      ...okDocs,
      status: 'NO_RESULTS',
      returned_hits: 0,
      hits: [],
    };
    const spy = vi
      .spyOn(urbanPulseApi, 'postAssistantDocsSearch')
      .mockResolvedValueOnce(okDocs)
      .mockResolvedValueOnce(emptyDocs);

    render(<UrbanAssistant />);
    await waitFor(() => {
      expect(screen.getByText('READY')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('Search documentation passages'), {
      target: { value: 'DST gap' },
    });
    fireEvent.change(screen.getByLabelText('Filter by module'), { target: { value: 'M7' } });
    fireEvent.click(screen.getByRole('button', { name: 'Search Docs' }));

    await waitFor(() => {
      expect(screen.getByText('docs/M7_2_DST_RESOLUTION.md')).toBeInTheDocument();
    });
    expect(spy.mock.calls[0][0].module).toBe('M7');

    fireEvent.click(screen.getByRole('button', { name: 'Search Docs' }));
    await waitFor(() => {
      expect(screen.getByText('No matching documentation passages found.')).toBeInTheDocument();
    });
  });
});
