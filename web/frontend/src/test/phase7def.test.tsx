import { fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, test, vi } from 'vitest';
import BacktestDetail from '../pages/BacktestDetail';
import Backtests from '../pages/Backtests';
import Intelligence from '../pages/Intelligence';
import Monitoring from '../pages/Monitoring';
import Paper from '../pages/Paper';
import Portfolio from '../pages/Portfolio';
import type {
  BacktestPerformanceReport,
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
      profiles: ['BASELINE_R4', 'NOVOL25_RETAIN'],
      from_date: '2026-01-01',
      to_date: '2026-12-31',
      starting_cash_inr: 1250000,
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

const ENGINE_BENCHMARK_FIELDS = [
  'benchmark_total_return_pct',
  'matched_strategy_total_return_pct',
  'benchmark_cagr_pct',
  'matched_strategy_cagr_pct',
  'excess_total_return_pp',
  'excess_cagr_pp',
  'paired_return_count',
  'alpha_annualized_pct',
  'beta',
  'alpha_t_stat',
  'r_squared',
  'tracking_error_annualized_pct',
  'information_ratio',
  'up_capture_pct',
  'down_capture_pct',
  'up_capture_days',
  'down_capture_days',
  'static_exposure_matched_passive_return_pct',
  'excess_vs_static_exposure_matched_pp',
] as const;

function unavailableBenchmarkRelative(): BacktestPerformanceReport['benchmark_relative'] {
  return {
    status: 'UNAVAILABLE',
    reason: 'BENCHMARK_UNAVAILABLE',
    metadata: null,
    benchmark_total_return_pct: null,
    matched_strategy_total_return_pct: null,
    benchmark_cagr_pct: null,
    matched_strategy_cagr_pct: null,
    excess_total_return_pp: null,
    excess_cagr_pp: null,
    paired_return_count: null,
    alpha_annualized_pct: null,
    beta: null,
    alpha_t_stat: null,
    r_squared: null,
    tracking_error_annualized_pct: null,
    information_ratio: null,
    up_capture_pct: null,
    down_capture_pct: null,
    up_capture_days: null,
    down_capture_days: null,
    static_exposure_matched_passive_return_pct: null,
    excess_vs_static_exposure_matched_pp: null,
  };
}

function availableBenchmarkRelative(): BacktestPerformanceReport['benchmark_relative'] {
  return {
    status: 'AVAILABLE',
    reason: null,
    metadata: {
      benchmark_id: 'NIFTY_500_TRI',
      source: 'synthetic test fixture',
      sha256: 'b'.repeat(64),
      basis: 'TOTAL_RETURN',
      portfolio_basis: 'PRICE_RETURN_EXCLUDING_CASH_DIVIDENDS',
    },
    benchmark_total_return_pct: 8.5,
    matched_strategy_total_return_pct: 10.0,
    benchmark_cagr_pct: 6.1,
    matched_strategy_cagr_pct: 7.2,
    excess_total_return_pp: 1.5,
    excess_cagr_pp: 1.1,
    paired_return_count: 47,
    alpha_annualized_pct: 1.23,
    beta: 0.91,
    alpha_t_stat: 1.7,
    r_squared: 0.82,
    tracking_error_annualized_pct: 4.2,
    information_ratio: 0.55,
    up_capture_pct: 104.0,
    down_capture_pct: 96.0,
    up_capture_days: 25,
    down_capture_days: 22,
    static_exposure_matched_passive_return_pct: 6.4,
    excess_vs_static_exposure_matched_pp: 3.6,
  };
}

function unavailableBenchmarkReasons(): Record<string, string[]> {
  return Object.fromEntries(
    ENGINE_BENCHMARK_FIELDS.map((field) => [
      `benchmark_relative.${field}`,
      ['BENCHMARK_UNAVAILABLE'],
    ]),
  );
}

function backtestReport(
  profile = 'BASELINE_R4',
  overrides: Partial<BacktestPerformanceReport> = {},
): BacktestPerformanceReport {
  const reportId = `BT-PERF-SYN-${profile.replaceAll('_', '-')}`;
  return {
    schema: 'backtest-performance@v1',
    scope: 'ACCOUNT',
    status: 'COMPLETE',
    report_id: reportId,
    classification: 'SANITIZED_SYNTHETIC_FIXTURE',
    synthetic: true,
    generated_at: '2026-12-28T05:10:00.000000Z',
    engine_revision: 'SANDBOXED_FIXTURE_NO_ENGINE@v1',
    profile,
    profile_version: `${profile.toLowerCase()}@v1`,
    research_label: 'Sandboxed synthetic fixture replay — not live engine output',
    supported_history: 'Retained synthetic fixture window only',
    calendar: 'NSE_RETAINED_SYNTHETIC_CALENDAR',
    actual_sessions: 24,
    indicator_warmup_sessions: 5,
    starting_cash_inr: 1000000,
    cost_bps: 25,
    accounting_policy: 'FIFO_RAW_PRICE_SYNTHETIC_FIXTURE',
    input_fingerprints: [{ name: 'prices', sha256: 'a'.repeat(64) }],
    provenance: {
      metric_contract_version: 'backtest-performance@v1',
      day_count_convention: 'synthetic fixture day count',
      periodicity: 'SESSION',
      periods_per_year: 252,
      requested_window: ['2025-01-01', '2026-12-31'],
      effective_window: ['2025-01-15', '2026-12-31'],
      starting_capital_inr: 1000000,
      evaluation_sessions: 24,
      first_evaluated_date: '2026-11-02',
      last_evaluated_date: '2026-12-24',
      partial_period: true,
      risk_free: {
        rf_annual_pct: 0,
        rf_basis: 'ZERO_RATE',
        basis: 'scalar_annual_rate_converted_to_daily',
      },
      risk_free_note: null,
      benchmark: null,
      benchmark_unavailable_reason: 'BENCHMARK_UNAVAILABLE',
      trade_unit_definition: 'synthetic closed trade',
      legacy_compatibility: 'additive canonical block',
      missing_mark_session_count: 0,
      missing_mark_reason: null,
      data_fingerprint: {
        basis: 'CANONICAL_CONTRACT_INPUTS_SHA256',
        sha256: 'c'.repeat(64),
      },
    },
    metrics: {
      starting_capital_inr: 1000000,
      ending_capital_inr: 1036500,
      net_profit_inr: 36500,
      total_return_pct: 3.65,
      cagr_pct: 42.1,
      partial_period: true,
      evaluation_sessions: 24,
      calendar_days_inclusive: 54,
      max_drawdown_pct: -4.5,
      max_drawdown_inr: -45000,
      drawdown_peak_date: '2026-11-06',
      drawdown_trough_date: '2026-11-20',
      drawdown_peak_is_initial_capital: false,
      drawdown_recovered: false,
      drawdown_recovery_date: null,
      drawdown_peak_to_trough_sessions: 10,
      drawdown_trough_to_recovery_sessions: null,
      drawdown_peak_to_recovery_sessions: null,
      top_drawdown_episodes: [
        {
          depth_pct: -4.5,
          peak_date: '2026-11-06',
          trough_date: '2026-11-20',
          recovery_date: null,
          peak_is_initial_capital: false,
          recovered: false,
          peak_to_trough_sessions: 10,
          trough_to_recovery_sessions: null,
          peak_to_recovery_sessions: null,
        },
      ],
      annualized_volatility_pct: 12.4,
      ulcer_index_pct: 1.8,
      worst_day_return_pct: -1.9,
      worst_month_return_pct: -1.59,
      cvar_95_daily_pct: -1.4,
      sharpe_ratio: 1.12,
      sortino_ratio: 1.58,
      calmar_ratio: 9.35,
      longest_losing_streak_days: 2,
      longest_losing_streak_months: 1,
      sessions_with_exposure: 24,
      time_in_market_pct: 100,
      mean_exposure_pct: 62.5,
      median_exposure_pct: 61.8,
      minimum_exposure_pct: 59.0,
      maximum_exposure_pct: 64.0,
      mean_idle_cash_pct: 37.5,
      fees_inr: 78.5,
      turnover_inr: 84500,
      open_positions: 1,
      fills: 4,
      closed_trades: 2,
      winning_trades: 1,
      losing_trades: 1,
      breakeven_trades: 0,
      win_rate_pct: 66.67,
      average_winning_trade_inr: 1121.5,
      average_losing_trade_inr: -382.5,
      median_winning_trade_inr: 1121.5,
      median_losing_trade_inr: -382.5,
      payoff_ratio: 2.93,
      profit_factor: 1.84,
      largest_winning_trade_inr: 1121.5,
      largest_losing_trade_inr: -382.5,
      expectancy_per_trade_inr: 712.25,
      average_winning_trade_r: 1.4,
      average_losing_trade_r: -0.5,
      median_winning_trade_r: 1.4,
      median_losing_trade_r: -0.5,
      payoff_ratio_r: 2.8,
      profit_factor_r: 2.5,
      largest_winning_trade_r: 1.4,
      largest_losing_trade_r: -0.5,
      expectancy_r: 0.45,
      total_net_r: 0.9,
      max_drawdown_r: -0.4,
      net_r_to_max_drawdown_r: 2.25,
      longest_losing_streak_trades: 1,
      longest_winning_streak_trades: 1,
      average_holding_sessions: 8,
      median_holding_sessions: 8,
    },
    unavailable: {
      ...unavailableBenchmarkReasons(),
      drawdown_recovery_date: ['DRAWDOWN_UNRECOVERED'],
      drawdown_trough_to_recovery_sessions: ['DRAWDOWN_UNRECOVERED'],
      drawdown_peak_to_recovery_sessions: ['DRAWDOWN_UNRECOVERED'],
    },
    series: {
      starting_capital_inr: 1000000,
      basis: 'CLOSE_MARK_TO_MARKET',
      session_dates: ['2026-11-02', '2026-11-20', '2026-12-24'],
      nav_inr: [1000000, 955000, 1036500],
      invested_inr: [620000, 590000, 640000],
      cash_inr: [380000, 365000, 396500],
      exposure_pct: [62, 61.8, 61.7],
      drawdown_pct: [0, -4.5, 0],
    },
    monthly_drawdowns: [
      {
        month: '2026-11',
        peak_date: '2026-11-02',
        trough_date: '2026-11-20',
        recovery_date: null,
        peak_to_trough_drawdown_pct: -4.5,
        end_of_month_drawdown_pct: -1.59,
        partial: true,
        evaluated_sessions: 2,
      },
      {
        month: '2026-12',
        peak_date: '2026-12-04',
        trough_date: '2026-12-18',
        recovery_date: '2026-12-24',
        peak_to_trough_drawdown_pct: -0.73,
        end_of_month_drawdown_pct: 0,
        partial: false,
        evaluated_sessions: 1,
      },
    ],
    benchmark_relative: unavailableBenchmarkRelative(),
    benchmark_unavailable_reason: 'BENCHMARK_UNAVAILABLE',
    period_returns: {
      monthly_returns: [
        {
          period: '2026-11',
          start_date: '2026-11-02',
          end_date: '2026-11-30',
          sessions: 10,
          return_pct: 2.25,
          partial_period: true,
        },
        {
          period: '2026-12',
          start_date: '2026-12-01',
          end_date: '2026-12-24',
          sessions: 8,
          return_pct: 3.65,
          partial_period: true,
        },
      ],
      annual_returns: [
        {
          period: '2026',
          start_date: '2026-11-02',
          end_date: '2026-12-24',
          sessions: 18,
          return_pct: 3.65,
          partial_period: true,
        },
      ],
    },
    regime_breakdown: [
      { regime: 'TRENDING_UP', sessions: 10, net_return_percent: 2.8, trades: 1 },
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
    ...overrides,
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

  test('backtests page validates simulator inputs and submits multi-profile custom-capital request', async () => {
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
          job: jobRecord({
            id: '88888888-9999-4aaa-8bbb-cccccccccccc',
            status: 'QUEUED',
            progress_percent: 0,
            parameters: {
              profiles: ['BASELINE_R4', 'NOVOL25_RETAIN'],
              from_date: '2026-01-01',
              to_date: '2026-12-31',
              starting_cash_inr: 2500000,
              cost_bps: 30,
            },
          }),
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
        profiles: ['BASELINE_R4', 'NOVOL25_RETAIN', 'GATE_RANK_NOVOL_PLUS_RETAIN'],
        max_profiles: 2,
        cash_presets: [1000000, 2500000],
        cash_bounds: { min: 50000, max: 100000000 },
        date_bounds: {
          min_date: '2000-01-01',
          max_date: '2035-12-31',
          max_span_days: 5479,
        },
        cost_bps_min: 0,
        cost_bps_max: 500,
        default_profile: 'BASELINE_R4',
        default_profiles: ['BASELINE_R4'],
        default_cash_inr: 1000000,
        default_cost_bps: 25,
        execution_mode: 'SANDBOXED_FIXTURE',
        local_engine: {
          from_date: '2015-01-01',
          to_date: '2026-12-14',
          starting_cash_inr: 1000000,
          cost_bps: [25, 50],
          profiles: ['BASELINE_R4', 'GATE_RANK_NOVOL_PLUS_RETAIN', 'NOVOL25_RETAIN'],
        },
      },
    };
    render(<Backtests />);
    expect(screen.getByRole('heading', { name: 'Backtests' })).toBeInTheDocument();
    expect(screen.getByText(/SANDBOXED_FIXTURE replay only/)).toBeInTheDocument();
    expect(screen.getAllByText('SANDBOXED_FIXTURE').length).toBeGreaterThan(0);
    expect(screen.queryByLabelText('swing-growth-v5')).not.toBeInTheDocument();
    expect(screen.queryByText(/swing-growth-v5/i)).not.toBeInTheDocument();

    // Validation: date ordering, capital bounds and profile max.
    fireEvent.change(screen.getByLabelText('From date'), {
      target: { value: '2026-12-31' },
    });
    fireEvent.change(screen.getByLabelText('To date'), {
      target: { value: '2026-01-01' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Run backtest' }));
    expect(
      await screen.findByText('From date must be before To date.'),
    ).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText('To date'), {
      target: { value: '2026-12-31' },
    });
    fireEvent.change(screen.getByLabelText('From date'), {
      target: { value: '2026-01-01' },
    });
    fireEvent.change(screen.getByLabelText('Starting capital (₹)'), {
      target: { value: '49999' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Run backtest' }));
    expect(
      await screen.findByText(/Starting capital must be a whole INR amount/),
    ).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: '₹25,00,000' }));
    expect(screen.getByLabelText('Starting capital (₹)')).toHaveValue(2500000);
    fireEvent.click(screen.getByLabelText('NOVOL25_RETAIN'));
    fireEvent.click(screen.getByLabelText('GATE_RANK_NOVOL_PLUS_RETAIN'));
    expect(
      await screen.findByText('Select at most 2 profiles.'),
    ).toBeInTheDocument();
    expect(screen.getByLabelText('GATE_RANK_NOVOL_PLUS_RETAIN')).not.toBeChecked();
    fireEvent.change(screen.getByLabelText('Round-trip cost (bps)'), {
      target: { value: '30' },
    });

    fireEvent.click(screen.getByRole('button', { name: 'Run backtest' }));
    expect(
      await screen.findByText(/Backtest job queued\. Execution remains SANDBOXED_FIXTURE/),
    ).toBeInTheDocument();
    const expectedParameters = {
      profiles: ['BASELINE_R4', 'NOVOL25_RETAIN'],
      from_date: '2026-01-01',
      to_date: '2026-12-31',
      starting_cash_inr: 2500000,
      cost_bps: 30,
    };
    expect(requestBody(fetchMock, 0)).toEqual({
      operation: 'backtest_run',
      parameters: expectedParameters,
    });
    expect(requestBody(fetchMock, 1)).toEqual({
      operation: 'backtest_run',
      parameters: expectedParameters,
    });
    expect(
      screen.getByRole('link', { name: 'Open backtest 88888888' }),
    ).toHaveAttribute('href', '/backtests/88888888-9999-4aaa-8bbb-cccccccccccc/');
    expect(screen.getByRole('region', { name: 'Backtest jobs table' })).toHaveTextContent(
      'BASELINE_R4, NOVOL25_RETAIN',
    );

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

  test('backtests page shows LOCAL_ENGINE domain, disabled profiles and actionable validation', () => {
    state.props = {
      ...base,
      jobs: [],
      truncated: false,
      retainedStatus: 'AVAILABLE',
      retainedReason: null,
      options: {
        profiles: [
          'BASELINE_R4',
          'GATE_RANK_NOVOL_PLUS_RETAIN',
          'NOVOL25_RETAIN',
          'NOVOL15_CLENOW10_BREADTH42_CAP30',
        ],
        max_profiles: 4,
        cash_presets: [1000000, 2500000],
        cash_bounds: { min: 50000, max: 100000000 },
        date_bounds: {
          min_date: '2000-01-01',
          max_date: '2035-12-31',
          max_span_days: 5479,
        },
        cost_bps_min: 0,
        cost_bps_max: 500,
        default_profile: 'BASELINE_R4',
        default_profiles: ['BASELINE_R4'],
        default_cash_inr: 1000000,
        default_cost_bps: 25,
        execution_mode: 'LOCAL_ENGINE',
        local_engine_enabled: true,
        local_engine_wired: true,
        local_engine: {
          from_date: '2015-01-01',
          to_date: '2026-12-14',
          starting_cash_inr: 1000000,
          cost_bps: [25, 50],
          profiles: ['BASELINE_R4', 'GATE_RANK_NOVOL_PLUS_RETAIN', 'NOVOL25_RETAIN'],
        },
      },
    };
    render(<Backtests />);
    expect(screen.getAllByText('LOCAL_ENGINE').length).toBeGreaterThan(0);
    expect(
      screen.getByText(/LOCAL_ENGINE is selected: validated historical replays run/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        /NOVOL25_RETAIN \(GATE_RANK_NOVOL_PLUS_RETAIN\) is shadow-tracked research with promotion: none, not a promoted default\./,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/LOCAL_ENGINE_NOT_WIRED/)).not.toBeInTheDocument();
    expect(screen.queryByText(/SANDBOXED_FIXTURE replay only/)).not.toBeInTheDocument();
    expect(
      screen.getByRole('checkbox', { name: /NOVOL15_CLENOW10_BREADTH42_CAP30/ }),
    ).toBeDisabled();
    expect(screen.getAllByText('Not available in LOCAL_ENGINE').length).toBe(1);
    expect(screen.getByRole('button', { name: '₹25,00,000' })).toBeDisabled();
    expect(screen.getByLabelText('Starting capital (₹)')).toHaveAttribute('min', '1000000');
    expect(screen.getByLabelText('Starting capital (₹)')).toHaveAttribute('max', '1000000');
    expect(screen.getByLabelText('Round-trip cost (bps)')).toHaveAttribute('min', '25');
    expect(screen.getByLabelText('Round-trip cost (bps)')).toHaveAttribute('max', '50');
    expect(
      screen.getByText(/Supported LOCAL_ENGINE cost presets: 25 or 50 bps/),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('From date'), {
      target: { value: '2024-01-01' },
    });
    fireEvent.change(screen.getByLabelText('To date'), {
      target: { value: '2026-12-14' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Run backtest' }));
    expect(
      screen.getByText(
        'LOCAL_ENGINE supports From date 2015-01-01 and To date 2026-12-14 only.',
      ),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('From date'), {
      target: { value: '2015-01-01' },
    });
    fireEvent.change(screen.getByLabelText('Starting capital (₹)'), {
      target: { value: '2500000' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Run backtest' }));
    expect(screen.getByRole('alert')).toHaveTextContent(
      'LOCAL_ENGINE supports starting capital ₹10,00,000.00 only.',
    );

    fireEvent.change(screen.getByLabelText('Starting capital (₹)'), {
      target: { value: '1000000' },
    });
    fireEvent.change(screen.getByLabelText('Round-trip cost (bps)'), {
      target: { value: '30' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Run backtest' }));
    expect(
      screen.getByText('LOCAL_ENGINE supports round-trip cost presets 25 or 50 bps.'),
    ).toBeInTheDocument();
  });

  test('backtest detail renders canonical metrics, monthly drawdowns, profile switching, null reasons and searchable ledger', () => {
    const baseline = backtestReport('BASELINE_R4', {
      trades: [
        ...backtestReport('BASELINE_R4').trades,
      ],
    });
    const novol = backtestReport('NOVOL25_RETAIN', {
      metrics: {
        ...backtestReport('NOVOL25_RETAIN').metrics,
        profit_factor: null,
        expectancy_per_trade_inr: null,
        win_rate_pct: null,
      },
      unavailable: {
        ...unavailableBenchmarkReasons(),
        profit_factor: ['NO_CLOSED_TRADES'],
        expectancy_per_trade_inr: ['NO_CLOSED_TRADES'],
        win_rate_pct: ['NO_CLOSED_TRADES'],
      },
      trades: [],
    });
    state.props = {
      ...base,
      job: jobRecord(),
      reports: [baseline, novol],
      reportRefs: [
        {
          profile: 'BASELINE_R4',
          report_id: baseline.report_id,
          status: 'COMPLETE',
          synthetic: true,
        },
        {
          profile: 'NOVOL25_RETAIN',
          report_id: novol.report_id,
          status: 'COMPLETE',
          synthetic: true,
        },
      ],
      reportReason: null,
    };
    render(<BacktestDetail />);
    expect(screen.getByText(/SANDBOXED_FIXTURE_REPLAY/)).toBeInTheDocument();
    expect(screen.getByText(/synthetic: true/i)).toBeInTheDocument();
    expect(screen.getAllByText('SANDBOXED_FIXTURE').length).toBeGreaterThan(0);
    expect(screen.getByRole('heading', { name: 'Profile comparison' })).toBeInTheDocument();
    expect(
      screen.getByRole('region', { name: 'Profile comparison summary' }),
    ).toHaveTextContent('NOVOL25_RETAIN');
    expect(screen.getByRole('tab', { name: 'BASELINE_R4' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    expect(screen.getByRole('heading', { name: 'BASELINE_R4 report' })).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: 'Export BASELINE_R4 trades CSV' }),
    ).toHaveAttribute(
      'href',
      '/exports/backtest/11111111-2222-4333-8444-555555555555/?profile=BASELINE_R4',
    );
    expect(screen.getAllByText('+3.65%').length).toBeGreaterThan(0);
    expect(screen.getAllByText('+42.10%').length).toBeGreaterThan(0);

    const metrics = screen.getByRole('region', {
      name: 'Canonical performance metrics table',
    });
    expect(within(metrics).getByText('Net CAGR')).toBeInTheDocument();
    expect(within(metrics).getByText('Alpha (annualized)')).toBeInTheDocument();
    expect(within(metrics).getByText('Beta')).toBeInTheDocument();
    expect(within(metrics).getAllByText(/BENCHMARK_UNAVAILABLE/).length).toBeGreaterThan(0);
    const recoveryRow = within(metrics).getByText('Recovery sessions').closest('tr');
    expect(recoveryRow?.textContent).toContain('Metric unavailable');
    expect(recoveryRow?.textContent).toContain('DRAWDOWN_UNRECOVERED');
    expect(recoveryRow?.textContent).not.toMatch(/\b0\b/);

    const drawdowns = screen.getByRole('region', { name: 'Monthly drawdowns table' });
    expect(drawdowns).toHaveTextContent('2026-11');
    expect(drawdowns).toHaveTextContent('2026-12');
    expect(drawdowns).toHaveTextContent('-4.50%');
    expect(within(drawdowns).getAllByText('Partial').length).toBe(1);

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
    expect(monthly).toHaveTextContent('2026-11-02');
    expect(monthly).toHaveTextContent('+2.25%');
    const annual = screen.getByRole('region', { name: 'Annual returns' });
    expect(annual).toHaveTextContent('2026-12-24');
    expect(annual).toHaveTextContent('+3.65%');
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

    fireEvent.click(screen.getByRole('tab', { name: 'NOVOL25_RETAIN' }));
    expect(screen.getByRole('heading', { name: 'NOVOL25_RETAIN report' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'NOVOL25_RETAIN' })).toHaveAttribute(
      'aria-selected',
      'true',
    );
    expect(
      screen.getByRole('link', { name: 'Export NOVOL25_RETAIN trades CSV' }),
    ).toHaveAttribute(
      'href',
      '/exports/backtest/11111111-2222-4333-8444-555555555555/?profile=NOVOL25_RETAIN',
    );
    const novolMetrics = screen.getByRole('region', {
      name: 'Canonical performance metrics table',
    });
    const profitFactorRow = within(novolMetrics)
      .getByText('Profit factor')
      .closest('tr');
    expect(profitFactorRow?.textContent).toContain('Metric unavailable');
    expect(profitFactorRow?.textContent).toContain('NO_CLOSED_TRADES');
    expect(profitFactorRow?.textContent).not.toMatch(/\b0\b/);
    expect(screen.getByText('No closed trades retained in this report.')).toBeInTheDocument();
  });

  test('backtest detail renders available canonical benchmark fields', () => {
    const report = backtestReport('BASELINE_R4', {
      benchmark_relative: availableBenchmarkRelative(),
      benchmark_unavailable_reason: null,
      unavailable: {
        drawdown_recovery_date: ['DRAWDOWN_UNRECOVERED'],
        drawdown_trough_to_recovery_sessions: ['DRAWDOWN_UNRECOVERED'],
        drawdown_peak_to_recovery_sessions: ['DRAWDOWN_UNRECOVERED'],
      },
    });
    state.props = {
      ...base,
      job: jobRecord(),
      reports: [report],
      reportRefs: [
        {
          profile: 'BASELINE_R4',
          report_id: report.report_id,
          status: 'COMPLETE',
          synthetic: true,
        },
      ],
      reportReason: null,
    };
    render(<BacktestDetail />);
    const metrics = screen.getByRole('region', {
      name: 'Canonical performance metrics table',
    });
    expect(within(metrics).getByText('+1.23%')).toBeInTheDocument();
    expect(within(metrics).getByText('0.91')).toBeInTheDocument();
    expect(within(metrics).getByText('0.82')).toBeInTheDocument();
    expect(within(metrics).getByText('+1.10%')).toBeInTheDocument();
    expect(within(metrics).getByText('4.20%')).toBeInTheDocument();
    expect(within(metrics).queryByText(/BENCHMARK_UNAVAILABLE/)).not.toBeInTheDocument();
  });

  test('backtest detail handles unavailable, pending and cancelled states', () => {
    state.props = {
      ...base,
      job: null,
      reports: [],
      reportRefs: [],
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
      reports: [],
      reportRefs: [],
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

  test('backtest detail preserves unavailable partial_period classification', () => {
    const nullPeriodReport = backtestReport('BASELINE_R4', {
      report_id: 'rpt-null-period',
    });
    nullPeriodReport.metrics.partial_period = null;
    nullPeriodReport.unavailable = {
      ...nullPeriodReport.unavailable,
      partial_period: ['NO_DAILY_SERIES'],
    };
    state.props = {
      ...base,
      job: jobRecord({ status: 'SUCCEEDED' }),
      reports: [nullPeriodReport],
      reportRefs: [],
      reportReason: null,
    };
    const { unmount } = render(<BacktestDetail />);
    expect(
      screen.getByText('Period unavailable (NO_DAILY_SERIES)'),
    ).toBeInTheDocument();
    expect(screen.queryByText('Complete period')).not.toBeInTheDocument();
    unmount();

    const completeReport = backtestReport('BASELINE_R4', {
      report_id: 'rpt-complete-period',
    });
    completeReport.metrics.partial_period = false;
    state.props = {
      ...base,
      job: jobRecord({ status: 'SUCCEEDED' }),
      reports: [completeReport],
      reportRefs: [],
      reportReason: null,
    };
    render(<BacktestDetail />);
    expect(screen.getByText('Complete period')).toBeInTheDocument();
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
