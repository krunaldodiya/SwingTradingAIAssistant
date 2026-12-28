import { fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, test, vi } from 'vitest';
import BacktestDetail from '../pages/BacktestDetail';
import Backtests from '../pages/Backtests';
import Intelligence from '../pages/Intelligence';
import Monitoring from '../pages/Monitoring';
import Paper from '../pages/Paper';
import Portfolio from '../pages/Portfolio';
import type {
  BacktestReport,
  BaseProps,
  IntelligenceResult,
  JobRecord,
  MonitoringResult,
  PaperReport,
  PortfolioResult,
  QualificationGate,
} from '../lib';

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
    'aria-label': ariaLabel,
  }: {
    href: string;
    children: React.ReactNode;
    className?: string;
    'aria-label'?: string;
  }) => (
    <a href={href} className={className} aria-label={ariaLabel}>
      {children}
    </a>
  ),
}));

const base: BaseProps = {
  csrfToken: 'csrf-7def',
  currentUser: 'owner',
  assetVersion: '1',
};

type FetchResult = { status: number; json: () => Promise<unknown> };
type FetchMock = (url: string, init?: RequestInit) => Promise<FetchResult>;

function fetchResponse(status: number, data: unknown): Promise<FetchResult> {
  return Promise.resolve({ status, json: async () => data });
}

function requestBody(
  mock: ReturnType<typeof vi.fn<FetchMock>>,
  index: number,
): unknown {
  const call = mock.mock.calls[index];
  expect(call).toBeDefined();
  return JSON.parse(String(call?.[1]?.body));
}

function portfolioResult(): PortfolioResult {
  return {
    status: 'AVAILABLE',
    reason: null,
    portfolio: {
      schema: 'portfolio-snapshot@v1',
      classification: 'SANITIZED_SYNTHETIC_FIXTURE',
      as_of: '2026-12-28T05:00:00.000000Z',
      disclosure: 'Read-only synthetic portfolio snapshot.',
      evidence_gate: {
        phase: 'PHASE_1',
        issue: '#561',
        status: 'VERIFIED',
        label: 'Phase 1 (#561) evidence gate verified',
        reason_code: 'PHASE1_EVIDENCE_GATE_VERIFIED',
        checked_at: '2026-12-28T04:55:00.000000Z',
        details: ['Synthetic fixture gate passed.'],
      },
      strategy_holdings: [
        {
          symbol: 'NORTHSTAR',
          isin: 'INE000A01001',
          allocation: 'CORE_MOMENTUM',
          quantity: 12,
          quantity_status: 'VERIFIED',
          avg_cost_inr: 1180.5,
          market_value_inr: 15456,
          unrealized_pnl_inr: 1290,
          weight_percent: 42.5,
          gate_status: 'VERIFIED',
          blockers: [],
        },
        {
          symbol: 'ORBITPHARM',
          isin: 'INE000C01025',
          allocation: 'SATELLITE',
          quantity: null,
          quantity_status: 'WITHHELD',
          avg_cost_inr: null,
          market_value_inr: null,
          unrealized_pnl_inr: null,
          weight_percent: null,
          gate_status: 'BLOCKED',
          blockers: ['PHASE1_GATE_BLOCKED', 'QUANTITY_WITHHELD'],
        },
      ],
      external_holdings: [
        {
          symbol: 'SUNPEAK',
          lot_id: 'EXT-LOT-01',
          ownership: 'EXTERNAL',
          managed_by: 'EXTERNAL',
          action: 'HOLD_EXTERNAL',
          status: 'EXTERNAL_MANAGED',
          quantity: 8,
          quantity_status: 'VERIFIED',
          avg_cost_inr: 540.25,
          market_value_inr: 4680,
          unrealized_pnl_inr: 358,
          note: 'External/manual holding retained read-only.',
          blockers: [],
        },
        {
          symbol: 'BLUEHARBOR',
          lot_id: 'EXT-LOT-02',
          ownership: 'EXTERNAL',
          managed_by: 'EXTERNAL',
          action: 'HOLD_EXTERNAL',
          status: 'EXTERNAL_MANAGED',
          quantity: null,
          quantity_status: 'WITHHELD',
          avg_cost_inr: null,
          market_value_inr: null,
          unrealized_pnl_inr: null,
          note: 'Quantity withheld.',
          blockers: ['EXTERNAL_QUANTITY_WITHHELD'],
        },
      ],
      commitments: [
        {
          kind: 'GTT',
          ref_id: 'GTT-SYN-001',
          symbol: 'NORTHSTAR',
          side: 'SELL',
          quantity: 4,
          quantity_status: 'VERIFIED',
          status: 'ACTIVE',
          managed_by: 'STRATEGY',
          note: 'Synthetic protective GTT rule — display only.',
        },
      ],
      stock_blockers: [
        {
          symbol: 'ORBITPHARM',
          scope: 'STRATEGY',
          severity: 'BLOCKER',
          reason_code: 'PHASE1_GATE_BLOCKED',
          detail: 'Phase 1 evidence gate blocks this row.',
        },
      ],
      withheld_quantities: [
        {
          symbol: 'ORBITPHARM',
          scope: 'STRATEGY',
          reason_code: 'QUANTITY_WITHHELD',
          detail: 'No verified strategy quantity.',
          quantity: null,
        },
      ],
    },
  };
}

function jobRecord(overrides: Partial<JobRecord> = {}): JobRecord {
  return {
    id: '11111111-2222-4333-8444-555555555555',
    operation: 'backtest_run',
    operation_label: 'Backtest run',
    status: 'COMPLETED',
    parameters: {
      profile: 'NIFTY_500',
      from_date: '2026-01-01',
      to_date: '2026-12-31',
      starting_cash_inr: 1000000,
      cost_bps: 25,
    },
    idempotency_key: 'a'.repeat(64),
    impact_preview: {},
    provider_impact: false,
    confirmation_required: false,
    confirmed_at: null,
    progress_percent: 100,
    progress_message: 'Completed',
    cancel_requested: false,
    attempt_count: 1,
    worker_id: 'worker-backtest',
    lease_expires_at: null,
    result_summary: { fixture_label: 'SANDBOXED_FIXTURE_REPLAY' },
    error_code: '',
    error_message: '',
    execution_mode: 'SANDBOXED_FIXTURE',
    created_at: '2026-12-28T05:30:00.000000Z',
    started_at: '2026-12-28T05:30:01.000000Z',
    finished_at: '2026-12-28T05:30:03.000000Z',
    updated_at: '2026-12-28T05:30:03.000000Z',
    audit_events: [],
    ...overrides,
  };
}

function backtestReport(): BacktestReport {
  return {
    schema: 'backtest-report@v1',
    classification: 'SANITIZED_SYNTHETIC_FIXTURE',
    report_id: 'BT-SYN-2026-001',
    generated_at: '2026-12-28T05:10:00.000000Z',
    engine_revision: 'SANDBOXED_FIXTURE_NO_ENGINE@v1',
    profile: 'NIFTY_500',
    profile_version: 'rank-first-r4@v1',
    research_label: 'Sandboxed synthetic fixture replay',
    supported_history: 'Retained synthetic fixture window only',
    calendar: 'NSE_RETAINED_SYNTHETIC_CALENDAR',
    actual_sessions: 24,
    indicator_warmup_sessions: 5,
    starting_cash_inr: 1000000,
    cost_bps: 25,
    accounting_policy: 'FIFO_RAW_PRICE_SYNTHETIC_FIXTURE',
    input_fingerprints: [{ name: 'prices', sha256: 'a'.repeat(64) }],
    metrics: {
      net_return_percent: 3.65,
      cagr_percent: 42.1,
      win_rate_percent: 66.67,
      trade_count: 3,
      winning_trades: 2,
      losing_trades: 1,
      profit_factor: 1.84,
      max_winning_streak: 2,
      max_losing_streak: 1,
      max_drawdown_percent: -4.5,
      recovery_days: null,
      fees_inr: 120.75,
      turnover_inr: 84500,
      invested_capital_inr: 1000000,
      benchmark_return_percent: 1.85,
    },
    equity_curve: [
      { date: '2026-11-02', equity_inr: 1000000, drawdown_percent: 0 },
      { date: '2026-12-24', equity_inr: 1036500, drawdown_percent: -0.12 },
    ],
    monthly_returns: [
      { period: '2026-11', return_percent: 2.25, partial: true },
      { period: '2026-12', return_percent: null, partial: true },
    ],
    annual_returns: [{ period: '2026', return_percent: 3.65, partial: true }],
    regime_breakdown: [
      { regime: 'TRENDING_UP', sessions: 10, net_return_percent: 2.8, trades: 2 },
    ],
    trades: [
      {
        trade_id: 'T-SYN-001',
        position_id: 'POS-SYN-001',
        symbol: 'NORTHSTAR',
        entry_date: '2026-11-03',
        exit_date: '2026-11-18',
        entry_price_inr: 1210,
        exit_price_inr: 1268.5,
        quantity: 20,
        fees_inr: 48.5,
        net_pnl_inr: 1121.5,
        holding_days: 11,
        entry_reason: 'Leadership breakout above range.',
        exit_reason: 'Target reached.',
        entry_fill_ref: 'FILL-SYN-001A',
        exit_fill_ref: 'FILL-SYN-001B',
      },
      {
        trade_id: 'T-SYN-002',
        position_id: 'POS-SYN-002',
        symbol: 'CANOPYLAB',
        entry_date: '2026-11-20',
        exit_date: '2026-11-27',
        entry_price_inr: 830,
        exit_price_inr: 806.5,
        quantity: 15,
        fees_inr: 30,
        net_pnl_inr: -382.5,
        holding_days: 5,
        entry_reason: 'Tight base breakout.',
        exit_reason: 'Stop breach.',
        entry_fill_ref: 'FILL-SYN-002A',
        exit_fill_ref: 'FILL-SYN-002B',
      },
    ],
    open_positions: [
      {
        symbol: 'ORBITPHARM',
        entry_date: '2026-12-18',
        quantity: 10,
        entry_price_inr: 742,
        market_price_inr: null,
        unrealized_pnl_inr: null,
        holding_days: 4,
        entry_reason: 'Synthetic open position.',
      },
    ],
    unfilled_signals: [
      {
        signal_id: 'SIG-SYN-001',
        symbol: 'URBANGRID',
        signal_date: '2026-12-19',
        reason: 'Blocked by synthetic gate.',
      },
    ],
    disclosure: 'Retained sandboxed synthetic backtest fixture.',
  };
}

function paperReport(): PaperReport {
  return {
    schema: 'paper-report@v1',
    classification: 'SANITIZED_SYNTHETIC_FIXTURE',
    report_id: 'PAPER-SYN-2026-001',
    generated_at: '2026-12-28T05:15:00.000000Z',
    as_of: '2026-12-24T10:00:00.000000Z',
    promotion_status: 'NONE',
    disclosure: 'Separate shadow-tracker paper report.',
    profiles: [
      {
        profile: 'BASELINE_R4',
        profile_version: 'baseline-r4@v1',
        promotion: 'NONE',
        status: 'SHADOW_TRACKING',
        sessions: 24,
        last_observation_at: '2026-12-24T10:00:00.000000Z',
        metrics: {
          net_return_percent: 1.25,
          cagr_percent: 18.5,
          max_drawdown_percent: -2.4,
          trade_count: 2,
          open_positions: 1,
        },
        notes: 'Shadow observations only.',
      },
      {
        profile: 'NOVOL15_CLENOW10_BREADTH42_CAP30',
        profile_version: 'novol15-cap30@v1',
        promotion: 'NONE',
        status: 'SHADOW_TRACKING',
        sessions: 24,
        last_observation_at: '2026-12-24T10:00:00.000000Z',
        metrics: {
          net_return_percent: null,
          cagr_percent: null,
          max_drawdown_percent: -1.9,
          trade_count: 1,
          open_positions: 1,
        },
        notes: 'Missing metrics stay unavailable.',
      },
    ],
  };
}

function gatesFixture(qualified = false): QualificationGate[] {
  return [
    {
      capability: 'events_news_conditions',
      qualification: '#571',
      status: qualified ? 'QUALIFIED' : 'UNAVAILABLE',
      reason_code: qualified ? 'PHASE5_QUALIFIED' : 'PHASE5_QUALIFICATION_UNAVAILABLE',
      label: 'Events, news and conditions (#571)',
      detail: 'Synthetic gate detail.',
    },
    {
      capability: 'regime_signal_decay_monitoring',
      qualification: '#567',
      status: 'UNAVAILABLE',
      reason_code: 'PHASE5_QUALIFICATION_UNAVAILABLE',
      label: 'Regime and signal-decay monitoring (#567)',
      detail: 'Monitoring unavailable by default.',
    },
  ];
}

function intelligenceResult(qualified = false): IntelligenceResult {
  const gates = gatesFixture(qualified);
  return {
    status: 'AVAILABLE',
    reason: null,
    gates,
    snapshot: {
      schema: 'intelligence-snapshot@v1',
      classification: 'SANITIZED_SYNTHETIC_FIXTURE',
      as_of: '2026-12-28T05:20:00.000000Z',
      disclosure: 'Qualified intelligence is read-only.',
      gates,
      evidence: qualified
        ? [
            {
              id: 'EV-1',
              capability: 'events_news_conditions',
              title: 'Qualified synthetic evidence',
              summary: 'Dated evidence qualified for display.',
              observed_at: '2026-12-28T05:00:00.000000Z',
              source_label: 'Sanitized fixture',
              qualified: true,
            },
          ]
        : [],
      alternative_explanations: qualified
        ? [
            {
              id: 'ALT-1',
              capability: 'events_news_conditions',
              topic: 'Alternative explanation',
              explanation: 'Consider an alternative explanation.',
              evidence_refs: ['EV-1'],
              qualified: true,
            },
          ]
        : [],
      alerts: qualified
        ? [
            {
              id: 'AL-1',
              severity: 'WARNING',
              title: 'Qualified alert',
              detail: 'Dated alert detail.',
              observed_at: '2026-12-28T05:00:00.000000Z',
              capability: 'events_news_conditions',
              qualified: true,
            },
          ]
        : [],
      withheld_counts: { evidence: 0, alternative_explanations: 0, alerts: 0 },
    },
  };
}

function monitoringResult(qualified = false): MonitoringResult {
  const gate: QualificationGate = {
    capability: 'regime_signal_decay_monitoring',
    qualification: '#567',
    status: qualified ? 'QUALIFIED' : 'UNAVAILABLE',
    reason_code: qualified ? 'PHASE5_QUALIFIED' : 'PHASE5_QUALIFICATION_UNAVAILABLE',
    label: 'Regime and signal-decay monitoring (#567)',
    detail: 'Monitoring status.',
  };
  return {
    status: 'AVAILABLE',
    reason: null,
    gates: [gate],
    snapshot: {
      schema: 'monitoring-snapshot@v1',
      classification: 'SANITIZED_SYNTHETIC_FIXTURE',
      as_of: '2026-12-28T05:25:00.000000Z',
      disclosure: 'Read-only monitoring snapshot.',
      gate,
      statuses: qualified
        ? [
            {
              id: 'MON-1',
              name: 'Signal decay desk check',
              status: 'WARNING',
              observed_at: '2026-12-28T05:00:00.000000Z',
              detail: 'Qualified monitoring status.',
              qualified: true,
            },
          ]
        : [],
      alerts: qualified
        ? [
            {
              id: 'MAL-1',
              severity: 'INFO',
              title: 'Qualified monitoring alert',
              detail: 'Monitoring alert detail.',
              observed_at: '2026-12-28T05:00:00.000000Z',
              qualified: true,
            },
          ]
        : [],
      withheld_counts: { statuses: 0, alerts: 0 },
    },
  };
}

describe('Phase 7D/7E/7F pages', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  test('portfolio separates verified strategy, external, commitments, blockers and withheld nulls', () => {
    state.props = { ...base, portfolio: portfolioResult() };
    render(<Portfolio />);
    expect(screen.getByRole('heading', { name: 'Portfolio' })).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Phase 1 (#561) evidence gate verified' }),
    ).toBeInTheDocument();
    expect(screen.getByText(/No order submission, GTT edit or live broker call/)).toBeInTheDocument();
    const strategy = screen.getByRole('region', {
      name: 'Verified strategy holdings table',
    });
    expect(within(strategy).getByText('NORTHSTAR')).toBeInTheDocument();
    expect(within(strategy).getAllByText('Withheld').length).toBeGreaterThan(0);
    expect(within(strategy).getByText(/not zero-filled/)).toBeInTheDocument();
    const strategyRow = within(strategy).getByText('ORBITPHARM').closest('tr');
    expect(strategyRow).not.toBeNull();
    expect(strategyRow?.textContent).not.toMatch(/\b0\b/);
    const external = screen.getByRole('region', {
      name: 'External and manual holdings table',
    });
    expect(within(external).getByText('SUNPEAK')).toBeInTheDocument();
    expect(within(external).getAllByText('Withheld').length).toBeGreaterThan(0);
    expect(
      screen.getByRole('heading', { name: 'External / manual holdings (distinct, read-only)' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('heading', { name: 'Commitments & GTTs (read-only)' }),
    ).toBeInTheDocument();
    expect(screen.getByText('GTT-SYN-001')).toBeInTheDocument();
    expect(screen.getByText('PHASE1_GATE_BLOCKED')).toBeInTheDocument();
  });

  test('portfolio unavailable state exposes reason without fabricated values', () => {
    state.props = {
      ...base,
      portfolio: {
        status: 'UNAVAILABLE',
        reason: 'MALFORMED_PORTFOLIO_SNAPSHOT',
        portfolio: null,
      },
    };
    render(<Portfolio />);
    expect(screen.getByTestId('portfolio-reason')).toHaveTextContent(
      'MALFORMED_PORTFOLIO_SNAPSHOT',
    );
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(screen.queryByText('0')).not.toBeInTheDocument();
  });

  test('backtests page submits bounded backtest via preview/create and rejects duplicate', async () => {
    const existing = {
      id: '77777777-8888-4999-8aaa-bbbbbbbbbbbb',
      operation: 'backtest_run',
      status: 'QUEUED',
      progress_percent: 0,
      provider_impact: false,
      execution_mode: 'SANDBOXED_FIXTURE',
      created_at: '2026-12-28T05:30:00.000000Z',
    };
    const fetchMock = vi
      .fn<FetchMock>()
      .mockReturnValueOnce(
        fetchResponse(200, {
          status: 'OK',
          operation: 'backtest_run',
          operation_label: 'Backtest run',
          parameters: {},
          idempotency_key: 'c'.repeat(64),
          provider_impact: false,
          impact_preview: { summary: 'Sandbox replay' },
          duplicate: false,
          existing_job: null,
          requires_confirmation: false,
          execution_mode: 'SANDBOXED_FIXTURE',
          confirmation_token: null,
          confirmation_expires_at: null,
        }),
      )
      .mockReturnValueOnce(
        fetchResponse(201, {
          status: 'QUEUED',
          reason: null,
          job: jobRecord({ id: '88888888-9999-4aaa-8bbb-cccccccccccc', status: 'QUEUED', progress_percent: 0 }),
        }),
      )
      .mockReturnValueOnce(
        fetchResponse(200, {
          status: 'OK',
          operation: 'backtest_run',
          operation_label: 'Backtest run',
          parameters: {},
          idempotency_key: 'c'.repeat(64),
          provider_impact: false,
          impact_preview: { summary: 'Sandbox replay' },
          duplicate: true,
          existing_job: existing,
          requires_confirmation: false,
          execution_mode: 'SANDBOXED_FIXTURE',
          confirmation_token: null,
          confirmation_expires_at: null,
        }),
      );
    vi.stubGlobal('fetch', fetchMock);
    state.props = {
      ...base,
      jobs: [],
      truncated: false,
      retainedStatus: 'AVAILABLE',
      retainedReason: null,
      options: {
        profiles: ['NIFTY_500', 'RANK_FIRST_R4'],
        cash_presets: [1000000, 2500000],
        cost_bps_min: 0,
        cost_bps_max: 500,
        default_profile: 'NIFTY_500',
        default_cash_inr: 1000000,
        default_cost_bps: 25,
        execution_mode: 'SANDBOXED_FIXTURE',
      },
    };
    render(<Backtests />);
    expect(screen.getByRole('heading', { name: 'Backtests' })).toBeInTheDocument();
    expect(screen.getByText(/SANDBOXED_FIXTURE replay only/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('From date'), {
      target: { value: '2026-01-01' },
    });
    fireEvent.change(screen.getByLabelText('To date'), {
      target: { value: '2026-12-31' },
    });
    fireEvent.change(screen.getByLabelText('Starting cash preset'), {
      target: { value: '2500000' },
    });
    fireEvent.change(screen.getByLabelText('Round-trip cost (bps)'), {
      target: { value: '30' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Run backtest' }));
    expect(
      await screen.findByText(/Backtest job queued\. Execution remains SANDBOXED_FIXTURE/),
    ).toBeInTheDocument();
    expect(requestBody(fetchMock, 0)).toEqual({
      operation: 'backtest_run',
      parameters: {
        profile: 'NIFTY_500',
        from_date: '2026-01-01',
        to_date: '2026-12-31',
        starting_cash_inr: 2500000,
        cost_bps: 30,
      },
    });
    expect(requestBody(fetchMock, 1)).toEqual({
      operation: 'backtest_run',
      parameters: {
        profile: 'NIFTY_500',
        from_date: '2026-01-01',
        to_date: '2026-12-31',
        starting_cash_inr: 2500000,
        cost_bps: 30,
      },
    });
    expect(
      screen.getByRole('link', { name: 'Open backtest 88888888' }),
    ).toHaveAttribute('href', '/backtests/88888888-9999-4aaa-8bbb-cccccccccccc/');
    expect(screen.getByRole('region', { name: 'Backtest jobs table' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Run backtest' }));
    expect(
      await screen.findByText(/An identical backtest request already exists\./),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /77777777 · QUEUED/ })).toHaveAttribute(
      'href',
      '/jobs/77777777-8888-4999-8aaa-bbbbbbbbbbbb/',
    );
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  test('backtest detail renders metrics, charts with table alternatives, partial periods and searchable ledger', () => {
    state.props = {
      ...base,
      job: jobRecord(),
      report: backtestReport(),
      reportReason: null,
    };
    render(<BacktestDetail />);
    expect(screen.getByText(/SANDBOXED_FIXTURE_REPLAY/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Export trades CSV' })).toHaveAttribute(
      'href',
      '/exports/backtest/11111111-2222-4333-8444-555555555555/',
    );
    expect(screen.getAllByText('+3.65%').length).toBeGreaterThan(0);
    expect(screen.getAllByText('Gain').length).toBeGreaterThan(0);
    const recovery = screen.getByText('Recovery time').parentElement;
    expect(recovery?.textContent).toContain('Metric unavailable');
    expect(recovery?.textContent).not.toMatch(/\b0\b/);
    expect(
      screen.getByRole('img', { name: 'Equity curve (₹) chart' }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('img', { name: 'Drawdown (%) chart' }),
    ).toBeInTheDocument();
    expect(
      screen.getByText('Accessible data table: Equity curve (₹)'),
    ).toBeInTheDocument();
    const monthly = screen.getByRole('region', { name: 'Monthly returns' });
    expect(within(monthly).getAllByText('Partial').length).toBe(2);
    expect(within(monthly).getByText('Return unavailable')).toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: 'Trade ledger table' }),
    ).toHaveTextContent('NORTHSTAR');
    fireEvent.change(screen.getByLabelText('Search trade ledger'), {
      target: { value: 'CANOPY' },
    });
    const ledger = screen.getByRole('region', { name: 'Trade ledger table' });
    expect(ledger).toHaveTextContent('CANOPYLAB');
    expect(ledger).not.toHaveTextContent('NORTHSTAR');
    expect(screen.getByText('Showing 1 of 2 trades')).toBeInTheDocument();
    expect(screen.getByText('Market price unavailable')).toBeInTheDocument();
    expect(screen.getByText('Unrealized P&L unavailable')).toBeInTheDocument();
  });

  test('backtest detail handles unavailable, pending and cancelled states', () => {
    state.props = {
      ...base,
      job: null,
      report: null,
      reportReason: 'JOB_NOT_FOUND',
    };
    const { unmount } = render(<BacktestDetail />);
    expect(screen.getByTestId('backtest-reason')).toHaveTextContent('JOB_NOT_FOUND');
    unmount();
    state.props = {
      ...base,
      job: jobRecord({
        status: 'RUNNING',
        progress_percent: 35,
        progress_message: 'Preparing profile and cost assumptions',
      }),
      report: null,
      reportReason: null,
    };
    render(<BacktestDetail />);
    expect(
      screen.getByRole('heading', { name: 'Backtest report pending' }),
    ).toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: 'Backtest job progress' })).toHaveProperty(
      'value',
      35,
    );
  });

  test('paper page is visibly separate from backtests and marks promotion none', () => {
    state.props = {
      ...base,
      paper: { status: 'AVAILABLE', reason: null, report: paperReport() },
    };
    render(<Paper />);
    expect(screen.getByRole('heading', { name: 'Paper reports' })).toBeInTheDocument();
    expect(screen.getByText('SEPARATE FROM BACKTEST')).toBeInTheDocument();
    expect(screen.getAllByText('PROMOTION: NONE').length).toBeGreaterThan(0);
    expect(
      screen.getByText(/Paper observations remain distinct from backtest and walk-forward/),
    ).toBeInTheDocument();
    const table = screen.getByRole('region', { name: 'Paper shadow tracker table' });
    expect(within(table).getByText('BASELINE_R4')).toBeInTheDocument();
    expect(
      within(table).getByText('NOVOL15_CLENOW10_BREADTH42_CAP30'),
    ).toBeInTheDocument();
    expect(within(table).getAllByText('Promotion: NONE').length).toBe(2);
    const nullRow = within(table)
      .getByText('NOVOL15_CLENOW10_BREADTH42_CAP30')
      .closest('tr');
    expect(nullRow?.textContent).toContain('Metric unavailable');
    expect(nullRow?.textContent).not.toMatch(/\b0\b/);
  });

  test('intelligence defaults to unavailable gates and hides unqualified content', () => {
    state.props = { ...base, intelligence: intelligenceResult(false) };
    render(<Intelligence />);
    expect(screen.getByRole('heading', { name: 'Intelligence' })).toBeInTheDocument();
    const gates = screen.getByRole('region', { name: 'Qualification gates table' });
    expect(within(gates).getByText('#571')).toBeInTheDocument();
    expect(within(gates).getByText('#567')).toBeInTheDocument();
    expect(within(gates).getAllByText('UNAVAILABLE').length).toBe(2);
    expect(within(gates).getAllByText('PHASE5_QUALIFICATION_UNAVAILABLE').length).toBe(2);
    expect(screen.getByText('No qualified dated evidence is available.')).toBeInTheDocument();
    expect(screen.getByText('No qualified alternative explanations are available.')).toBeInTheDocument();
    expect(screen.getByText('No qualified alerts are available.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /promot/i })).not.toBeInTheDocument();
  });

  test('intelligence displays qualified evidence, explanations and alerts', () => {
    state.props = { ...base, intelligence: intelligenceResult(true) };
    render(<Intelligence />);
    expect(screen.getByText('Qualified synthetic evidence')).toBeInTheDocument();
    expect(screen.getByText('Alternative explanation')).toBeInTheDocument();
    expect(screen.getByText('Qualified alert')).toBeInTheDocument();
    expect(screen.getByText('QUALIFIED')).toBeInTheDocument();
    expect(screen.getByText('UNAVAILABLE')).toBeInTheDocument();
    expect(screen.getByText(/No promotion actions exist/)).toBeInTheDocument();
  });

  test('monitoring defaults to unavailable #567 gate and shows qualified statuses only when qualified', () => {
    state.props = { ...base, monitoring: monitoringResult(false) };
    const { unmount } = render(<Monitoring />);
    expect(screen.getByRole('heading', { name: 'Monitoring' })).toBeInTheDocument();
    expect(screen.getAllByText('#567').length).toBeGreaterThan(0);
    expect(screen.getAllByText('UNAVAILABLE').length).toBeGreaterThan(0);
    expect(
      screen.getByText('No qualified monitoring statuses are available.'),
    ).toBeInTheDocument();
    expect(
      screen.getByText('No qualified monitoring alerts are available.'),
    ).toBeInTheDocument();
    unmount();
    state.props = { ...base, monitoring: monitoringResult(true) };
    render(<Monitoring />);
    expect(screen.getByText('Signal decay desk check')).toBeInTheDocument();
    expect(screen.getByText('Qualified monitoring alert')).toBeInTheDocument();
    expect(screen.getByText('WARNING')).toBeInTheDocument();
  });

  test('unavailable intelligence and monitoring snapshots keep default gates and reason codes', () => {
    const gates = gatesFixture(false);
    state.props = {
      ...base,
      intelligence: {
        status: 'UNAVAILABLE',
        reason: 'MALFORMED_INTELLIGENCE_SNAPSHOT',
        snapshot: null,
        gates,
      },
    };
    const { unmount } = render(<Intelligence />);
    expect(screen.getByTestId('intelligence-reason')).toHaveTextContent(
      'MALFORMED_INTELLIGENCE_SNAPSHOT',
    );
    const unavailableGates = screen.getByRole('region', {
      name: 'Qualification gates table',
    });
    expect(within(unavailableGates).getAllByText('UNAVAILABLE').length).toBe(2);
    unmount();
    state.props = {
      ...base,
      monitoring: {
        status: 'UNAVAILABLE',
        reason: 'NO_RETAINED_MONITORING',
        snapshot: null,
        gates: [gates[1]],
      },
    };
    render(<Monitoring />);
    expect(screen.getByTestId('monitoring-reason')).toHaveTextContent(
      'NO_RETAINED_MONITORING',
    );
    expect(screen.getAllByText('UNAVAILABLE').length).toBeGreaterThan(0);
    expect(screen.getByRole('link', { name: 'Monitoring' })).toHaveAttribute(
      'href',
      '/monitoring/',
    );
    expect(screen.getByRole('link', { name: 'Backtests' })).toHaveAttribute(
      'href',
      '/backtests/',
    );
    expect(screen.getByRole('link', { name: 'Portfolio' })).toHaveAttribute(
      'href',
      '/portfolio/',
    );
    expect(screen.getByRole('link', { name: 'Paper' })).toHaveAttribute(
      'href',
      '/paper/',
    );
    expect(screen.getByRole('link', { name: 'Intelligence' })).toHaveAttribute(
      'href',
      '/intelligence/',
    );
  });
});
