import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, test, vi } from 'vitest';
import { LogoutButton } from '../components';
import { redirectOnAuthFailure, revalidateHistoryNavigation } from '../lib';
import Login from '../pages/Login';
import Session from '../pages/Session';
import StockDetail from '../pages/StockDetail';
import Unavailable from '../pages/Unavailable';
import StockUnavailable from '../pages/StockUnavailable';
import type { BaseProps, SessionView } from '../lib';

const state = vi.hoisted(() => ({
  props: {} as Record<string, unknown>,
  clearHistory: vi.fn<() => void>(),
}));

vi.mock('@inertiajs/react', () => ({
  usePage: () => ({ props: state.props }),
  router: { clearHistory: state.clearHistory },
  Head: () => null,
  Link: ({
    href,
    children,
    className,
  }: {
    href: string;
    children: React.ReactNode;
    className?: string;
  }) => (
    <a href={href} className={className}>
      {children}
    </a>
  ),
}));

const base: BaseProps = {
  csrfToken: 'csrf-fixture',
  currentUser: 'owner',
  assetVersion: '1',
};

const session: SessionView = {
  session_id: 'scan-2026-12-24',
  universe_type: 'NIFTY_500',
  classification: 'SANITIZED_SYNTHETIC_FIXTURE',
  fixture: true,
  timestamps: {
    request_time_ist: '24 Dec 2026, 16:46 IST',
    request_time_iso: '2026-12-24T16:46:24+05:30',
    exchange_session: '2026-12-24',
    ranking_cutoff: '2026-12-24 session close',
    price_time: '2026-12-24 session close',
    source_fields: {},
  },
  regime: {
    label: 'RANGE_OR_TRANSITION',
    breadth_regime: 'NEUTRAL_ROTATION',
    benchmark_median_return_20d: '+2.75%',
  },
  counts: {
    total_stocks_scanned: 12,
    candidate_count: 4,
    eligible_count: 4,
    ineligible_count: 4,
    unknown_count: 4,
    watchlist_count: 4,
    other_stock_count: 8,
  },
  candidates: [
    {
      bucket: 'candidate',
      rank: 1,
      symbol: 'NORTHSTAR',
      isin: 'INE000A01001',
      exchange: 'NSE',
      universe_tier: 'NIFTY_500',
      industry: 'Technology',
      price_inr: '1,284.50',
      decision: 'RESEARCH_CANDIDATE',
      safety_status: 'ELIGIBLE',
      setup_event: 'LEADERSHIP_BREAKOUT',
      setup_direction: 'LONG',
      event_session: '2026-12-23',
      excess_return: '+18.4%',
      performance_score: null,
    },
    {
      bucket: 'candidate',
      rank: 2,
      symbol: 'CANOPYLAB',
      isin: 'INE000B01018',
      exchange: 'NSE',
      universe_tier: 'NIFTY_500',
      industry: 'Healthcare',
      price_inr: '842.10',
      decision: 'RESEARCH_CANDIDATE',
      safety_status: 'ELIGIBLE',
      setup_event: 'TIGHT_BASE_BREAKOUT',
      setup_direction: 'LONG',
      event_session: '2026-12-23',
      excess_return: '+12.7%',
      performance_score: null,
    },
  ],
  watchlist: [
    {
      bucket: 'watchlist',
      rank: 1,
      symbol: 'NORTHSTAR',
      isin: 'INE000A01001',
      exchange: null,
      universe_tier: 'NIFTY_500',
      industry: 'Technology',
      price_inr: '1,284.50',
      decision: 'PROVISIONAL_RESEARCH',
      safety_status: null,
      setup_event: 'STANDARD_LEADER',
      setup_direction: null,
      event_session: null,
      excess_return: '+18.4%',
      performance_score: '+61.40%',
    },
  ],
  provenance: {
    source_envelope_schema: 'scan-decision-evidence-envelope@v1',
    source_scan_schema: 'swing-trade-scan@v3',
    evidence_classification: 'SANITIZED_SYNTHETIC_FIXTURE',
    fixture: true,
    retained_file: 'scan-2026-12-24.json',
    result_identity_sha256: 'e'.repeat(64),
    runtime_code_identity_sha256: 'd'.repeat(64),
    storage_root_hash_omitted: true,
    loader_status: 'LOADED_READ_ONLY',
    decision_evidence_handle: 'a'.repeat(64),
    universe_evidence: {
      universe: 'NIFTY_500',
      retrieved_at: '2026-12-24T11:15:13.763105+00:00',
      window_start: null,
      window_end: null,
      same_session_record_sha256: 'c'.repeat(64),
      sources: [
        {
          name: 'nifty500',
          source_url: 'https://fixture.invalid/nifty500-universe.csv',
          source_sha256: 'b'.repeat(64),
        },
      ],
    },
  },
};

describe('Phase 7A pages', () => {
  beforeEach(() => {
    state.clearHistory.mockClear();
  });

  test('login shows generic error, CSRF and no protected session data', () => {
    state.props = {
      ...base,
      currentUser: '',
      identifier: 'owner',
      next: '/session/scan-2026-12-24/',
      errors: ['Sign-in failed. Check your details and try again.'],
      appName: 'Swing Research Desk',
    };
    const { container } = render(<Login />);
    expect(screen.getByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Sign-in failed');
    expect(container.querySelector('input[name="csrfmiddlewaretoken"]')).toHaveValue('csrf-fixture');
    expect(container.querySelector('input[name="next"]')).toHaveValue('/session/scan-2026-12-24/');
    expect(screen.queryByText('NORTHSTAR')).not.toBeInTheDocument();
  });

  test('session renders timestamps, fixture label, provenance and shortlist', () => {
    state.props = { ...base, session };
    render(<Session />);
    expect(screen.getByRole('heading', { name: /24 Dec 2026/ })).toBeInTheDocument();
    expect(screen.getByText(/Sanitized synthetic fixture/)).toBeInTheDocument();
    expect(screen.getAllByText('24 Dec 2026, 16:46 IST').length).toBeGreaterThan(0);
    expect(screen.getAllByText('2026-12-24 session close').length).toBeGreaterThan(0);
    expect(screen.getByRole('link', { name: 'Skip to shortlist' })).toHaveAttribute('href', '#shortlist-main');
    expect(screen.getByRole('main')).toHaveAttribute('id', 'shortlist-main');
    expect(screen.getByRole('region', { name: 'Confirmed research candidates table' })).toHaveAttribute('tabindex', '0');
    expect(screen.getByRole('heading', { name: 'Confirmed research candidates' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Leadership watchlist' })).toBeInTheDocument();
    expect(screen.getAllByText('NORTHSTAR').length).toBeGreaterThan(0);
    expect(screen.getByText('Omitted from browser')).toBeInTheDocument();
    expect(screen.getByText('LOADED_READ_ONLY')).toBeInTheDocument();
    expect(screen.getByText('a'.repeat(64))).toBeInTheDocument();
    expect(screen.getByText('2026-12-24T11:15:13.763105+00:00')).toBeInTheDocument();
    expect(screen.getByText('Universe source (nifty500)')).toBeInTheDocument();
    expect(screen.getByText('https://fixture.invalid/nifty500-universe.csv')).toBeInTheDocument();
    expect(screen.getByText('b'.repeat(64))).toBeInTheDocument();
    expect(screen.getByText(/Eligible 4/)).toBeInTheDocument();
    expect(screen.queryByText('storage_root_sha256')).not.toBeInTheDocument();
  });

  test('multi-source universe provenance preserves both retained source pairs', () => {
    const multiSource = {
      ...session,
      universe_type: 'NIFTY_200',
      provenance: {
        ...session.provenance,
        universe_evidence: {
          universe: 'NIFTY_200',
          retrieved_at: '2026-12-24T11:15:13+00:00',
          window_start: '2025-01-01',
          window_end: '2026-12-24',
          same_session_record_sha256: null,
          sources: [
            {
              name: 'nifty100',
              source_url: 'https://fixture.invalid/nifty100.csv',
              source_sha256: '1'.repeat(64),
            },
            {
              name: 'nifty200',
              source_url: 'https://fixture.invalid/nifty200.csv',
              source_sha256: '2'.repeat(64),
            },
          ],
        },
      },
    };
    state.props = { ...base, session: multiSource };
    render(<Session />);
    expect(screen.getByText('Universe source (nifty100)')).toBeInTheDocument();
    expect(screen.getByText('https://fixture.invalid/nifty100.csv')).toBeInTheDocument();
    expect(screen.getByText('Universe source (nifty200)')).toBeInTheDocument();
    expect(screen.getByText('https://fixture.invalid/nifty200.csv')).toBeInTheDocument();
    expect(screen.getByText('1'.repeat(64))).toBeInTheDocument();
    expect(screen.getByText('2'.repeat(64))).toBeInTheDocument();
    expect(screen.getByText('Universe window')).toBeInTheDocument();
    expect(screen.getByText('2025-01-01 to 2026-12-24')).toBeInTheDocument();
  });

  test('shortlist search filters without renumbering original ranks', () => {
    state.props = { ...base, session };
    render(<Session />);
    fireEvent.change(screen.getByLabelText('Search shortlist'), { target: { value: 'CANOPY' } });
    const candidateGroup = screen.getByTestId('candidate-group');
    expect(candidateGroup).toHaveTextContent('CANOPYLAB');
    expect(candidateGroup).toHaveTextContent('2');
    expect(candidateGroup).not.toHaveTextContent('NORTHSTAR');
    expect(screen.getByTestId('watchlist-group')).toHaveTextContent(
      'No matching rows in this retained group',
    );
    expect(screen.getByText(/Showing 1 of 2 candidates and 0 of 1 watchlist rows/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Search shortlist'), { target: { value: '' } });
    fireEvent.change(screen.getByLabelText('Industry'), { target: { value: 'Healthcare' } });
    expect(screen.getByTestId('candidate-group')).toHaveTextContent('CANOPYLAB');
    expect(screen.getByTestId('candidate-group')).not.toHaveTextContent('NORTHSTAR');
    fireEvent.change(screen.getByLabelText('Industry'), { target: { value: '' } });
    fireEvent.change(screen.getByLabelText('Setup / mode'), { target: { value: 'LEADERSHIP_BREAKOUT' } });
    expect(screen.getByTestId('candidate-group')).toHaveTextContent('NORTHSTAR');
    expect(screen.getByTestId('candidate-group')).not.toHaveTextContent('CANOPYLAB');
    expect(screen.getByTestId('candidate-group')).toHaveTextContent('1');
  });

  test('logout clears Inertia history before native POST and auth failures navigate to login', () => {
    const replaceState = vi.spyOn(window.history, 'replaceState');
    const { container } = render(<LogoutButton csrfToken="csrf-fixture" />);
    const form = container.querySelector('form') as HTMLFormElement;
    const submit = vi.fn<() => void>();
    form.submit = submit;
    fireEvent.submit(form);
    expect(state.clearHistory).toHaveBeenCalledTimes(1);
    expect(replaceState).toHaveBeenCalledWith(null, '', '/login');
    expect(submit).toHaveBeenCalledTimes(1);
    const navigate = vi.fn<(url: string) => void>();
    expect(redirectOnAuthFailure(401, navigate)).toBe(true);
    expect(navigate).toHaveBeenCalledWith('/login');
    navigate.mockClear();
    expect(redirectOnAuthFailure(500, navigate)).toBe(false);
    expect(navigate).not.toHaveBeenCalled();
    const popstate = new Event('popstate');
    const stopPropagation = vi.spyOn(popstate, 'stopImmediatePropagation');
    const reload = vi.fn<() => void>();
    revalidateHistoryNavigation(popstate, reload);
    expect(stopPropagation).toHaveBeenCalledTimes(1);
    expect(reload).toHaveBeenCalledTimes(1);
    replaceState.mockRestore();
  });

  test('stock detail displays candidate, ledgers and watchlist evidence with honest unavailable values', () => {
    state.props = {
      ...base,
      session,
      stock: {
        symbol: 'NORTHSTAR',
        candidate: {
          symbol: 'NORTHSTAR',
          decision: 'RESEARCH_CANDIDATE',
          isin: 'INE000A01001',
          exchange: 'NSE',
          universe_tier: 'NIFTY_500',
          summary: {
            industry: 'Technology',
            setup_event: 'LEADERSHIP_BREAKOUT',
            setup_direction: 'LONG',
            event_session: '2026-12-23',
            age_completed_sessions: 2,
            current_price_inr: '1,284.50',
            broken_high_level_inr: '1,264.00',
            supporting_stop_reference_inr: '1,272.10',
            risk_per_share_inr: '12.40',
            invalidation_condition: 'Close below 1,264.00 before the fixture target resolves.',
            relative_strength: { excess_return: '+18.4%', relative_strength: 'STRONG' },
            volume_analysis: { rvol: '1.86' },
            price_action_quality: { quality: 'DECISIVE_BODY' },
            breakout_distance: { state: 'EXTENDED' },
            sector_participation: { industry_name: 'Technology' },
          },
          safety_eligibility: {
            status: 'ELIGIBLE',
            explanation_ledger: [
              {
                rule_id: 'CANONICAL_NSE_EQUITY_IDENTITY',
                outcome: 'PASS',
                reason_code: 'EXACT_IDENTITY',
                explanation: 'Fixture identity check.',
                evidence_references: ['fixture-identity'],
                derived_measurements: { source: 'sanitized_fixture' },
              },
            ],
          },
          policy_decision: {
            decision_code: 'RESEARCH_CANDIDATE',
            disposition: 'RESEARCH_CANDIDATE',
            analytical_scope: 'sanitized_fixture_only',
            schema: 'signal-decision-policy@v3',
            limitations: ['Fixture only.'],
            explanation_ledger: [
              {
                rule_id: 'SETUP_DIRECTION_LONG',
                outcome: 'PASS',
                reason_code: 'FIXTURE_LONG_SETUP',
                explanation: 'Fixture displays long setup.',
              },
            ],
          },
          optional_context: { first_inclusion_close_relation: 'ABOVE' },
          ai_guidance: { allowed_claims: ['Fixture.'], forbidden_claims: ['Advice.'] },
        },
        watchlist: {
          rank: 1,
          mode: 'PROVISIONAL_RESEARCH',
          setup_tier: 'STANDARD_LEADER',
          regime_actionability: 'WEAK_REGIME_BLOCK',
          trend_actionable: false,
          universe_tier: 'NIFTY_500',
          performance_score: '+61.40%',
          excess_return_20d: '+18.4%',
          excess_return_60d: '+32.8%',
          current_price_inr: '1,284.50',
          prior_20d_high_inr: '1,284.50',
          prior_60d_high_inr: '1,284.50',
          range20_inr: '18.20',
          range_bounded_stop_inr: '1207.43',
          extension_range_units: '0.46',
          close_location_value: '0.84',
          volume_ratio_20d: '1.86',
          contraction_ratio_5d: '1.22',
          breakout_horizons: ['20D', '60D'],
        },
      },
    };
    render(<StockDetail />);
    expect(screen.getByRole('heading', { name: 'NORTHSTAR' })).toBeInTheDocument();
    expect(screen.getAllByText('LEADERSHIP_BREAKOUT').length).toBeGreaterThan(0);
    expect(screen.getByText('CANONICAL_NSE_EQUITY_IDENTITY')).toBeInTheDocument();
    expect(screen.getByText('SETUP_DIRECTION_LONG')).toBeInTheDocument();
    expect(screen.getByText('Watchlist rank 1')).toBeInTheDocument();
    expect(screen.getByText('Prior 20D high (₹)')).toBeInTheDocument();
    expect(screen.getByText('Extension range units')).toBeInTheDocument();
    expect(screen.getAllByText('STANDARD_LEADER').length).toBeGreaterThan(0);
    expect(screen.getAllByText('No').length).toBeGreaterThan(0);
    expect(screen.getAllByText('STRONG').length).toBeGreaterThan(0);
  });

  test('unavailable pages expose reason codes and recovery paths', () => {
    state.props = {
      ...base,
      reason: 'MALFORMED_RETAINED_SESSION',
      sessionId: 'scan-2026-12-24',
    };
    const { container } = render(<Unavailable />);
    expect(screen.getByTestId('reason-code')).toHaveTextContent('MALFORMED_RETAINED_SESSION');
    expect(container.textContent).toContain('not replaced with an older session');
    state.props = {
      ...base,
      sessionId: 'scan-2026-12-24',
      symbol: 'NOPE',
      reason: 'STOCK_NOT_FOUND',
      session,
    };
    render(<StockUnavailable />);
    expect(screen.getByRole('heading', { name: 'NOPE' })).toBeInTheDocument();
    expect(screen.getByText(/Return to the retained session/)).toBeInTheDocument();
  });

  test('missing fields are explicit Unavailable and other-stock detail names its evidence gap', () => {
    state.props = {
      ...base,
      session,
      stock: {
        symbol: 'ORBITPHARM',
        other: {
          symbol: 'ORBITPHARM',
          decision: 'INELIGIBLE',
          safety_status: 'INELIGIBLE',
          failed_rule: 'LOW_PRICE_AND_CIRCUIT_DISTANCE',
          industry: null,
          current_price_inr: null,
        },
      },
    };
    const { container } = render(<StockDetail />);
    expect(screen.getByText(/Full candidate summary/)).toBeInTheDocument();
    expect(screen.getAllByText('Unavailable').length).toBeGreaterThan(0);
    const marked = container.querySelector('.unavailable');
    expect(marked).toHaveAttribute('title', 'Not provided in the retained engine output');
    expect(marked).toHaveTextContent('not retained');
    expect(screen.queryByText('0')).not.toBeInTheDocument();
  });
});
