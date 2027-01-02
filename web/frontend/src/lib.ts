export type JsonRecord = Record<string, unknown>;

export type BaseProps = {
  csrfToken: string;
  currentUser: string;
  assetVersion: string;
};

export type SnapshotResult<T> = {
  status: 'AVAILABLE' | 'UNAVAILABLE';
  reason: string | null;
  report: T | null;
};

export type PublicFailure = {
  code: string;
  run_failure_code: string | null;
  historical_fetch_code: string | null;
  failure_category: string | null;
  validation_reason: string | null;
  months: string[];
};

export type CoverageMonthEvidence = {
  month: string;
  coverage_state: string;
  actual_from_ts: string | null;
  actual_to_ts: string | null;
  row_count: number | null;
  checksum_sha256: string | null;
  candle_schema_version: number | null;
  validation_policy_version: string | null;
  schedule_digest_sha256: string | null;
  failure_category: string | null;
  validation_reason: string | null;
  data_cutoff: string | null;
  session_complete: boolean | null;
};

export type CoverageRequest = {
  segment: string;
  symbol: string;
  from_date: string;
  to_date: string;
};

export type CoveragePayload = {
  request: CoverageRequest;
  overall_state: string;
  planned_count: number;
  verified_count: number;
  provisional_count: number;
  missing_count: number;
  insufficient_count: number;
  stale_count: number;
  corrupt_count: number;
  schedule_unproven_count: number;
  months: CoverageMonthEvidence[];
};

export type CoverageReport = {
  contract_version: 'v1';
  command: 'coverage';
  status: string;
  failure: PublicFailure | null;
  provider_attempt_count: number;
  payload: CoveragePayload | null;
};

export type QueryField = 'ts' | 'open' | 'high' | 'low' | 'close' | 'volume';

export type QueryRequest = {
  segment: string;
  symbol: string;
  from_date: string;
  to_date: string;
  timeframe: string;
  fields: QueryField[];
  max_rows: number;
};

export type QueryRow = Partial<Record<QueryField, string | number | null>>;

export type QueryPayload = {
  request: QueryRequest;
  calculation_version?: string;
  adjustment_state?: string;
  bucket_minutes?: number;
  row_count: number;
  months: CoverageMonthEvidence[];
  rows: QueryRow[];
};

export type QueryReport = {
  contract_version: 'v1';
  command: 'query';
  status: string;
  failure: PublicFailure | null;
  provider_attempt_count: number;
  payload: QueryPayload | null;
};

export type JobOperationKey =
  | 'coverage_refresh'
  | 'bounded_scan'
  | 'custom_research'
  | 'bounded_download'
  | 'backtest_run';

export type JobAuditEvent = {
  id: string;
  event_type: string;
  actor: string | null;
  details: JsonRecord;
  created_at: string;
};

export type JobRecord = {
  id: string;
  operation: JobOperationKey | string;
  operation_label: string;
  status: 'QUEUED' | 'RUNNING' | 'COMPLETED' | 'FAILED' | 'CANCELLED' | string;
  parameters: JsonRecord;
  idempotency_key: string;
  impact_preview: JsonRecord;
  provider_impact: boolean;
  confirmation_required: boolean;
  confirmed_at: string | null;
  progress_percent: number;
  progress_message: string;
  cancel_requested: boolean;
  attempt_count: number;
  worker_id: string;
  lease_expires_at: string | null;
  result_summary: JsonRecord;
  error_code: string;
  error_message: string;
  execution_mode: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string;
  audit_events?: JobAuditEvent[];
};

export type JobReference = {
  id: string;
  operation: string;
  status: string;
  progress_percent: number;
  provider_impact: boolean;
  execution_mode: string;
  created_at: string;
};

export type JobOperationMeta = {
  key: JobOperationKey | string;
  label: string;
  provider_impact: boolean;
  confirmation_required: boolean;
  description: string;
  profiles: string[];
  timeframes: string[];
  backtest_profiles?: string[];
  max_backtest_profiles?: number | null;
  cash_presets?: number[];
  cash_bounds?: { min: number; max: number } | null;
  date_bounds?: {
    min_date: string;
    max_date: string;
    max_span_days: number;
  } | null;
  cost_bps_min?: number | null;
  cost_bps_max?: number | null;
  execution_mode: string;
};

export type JobPreviewResponse = {
  status: 'OK';
  operation: string;
  operation_label: string;
  parameters: JsonRecord;
  idempotency_key: string;
  provider_impact: boolean;
  impact_preview: JsonRecord;
  duplicate: boolean;
  existing_job: JobReference | null;
  requires_confirmation: boolean;
  execution_mode: string;
  confirmation_token: string | null;
  confirmation_expires_at: string | null;
};

export type JobApiError = {
  status: string;
  reason: string;
  message?: string;
  existing_job?: JobReference;
  job?: JobRecord;
};

export async function postJson<T>(
  url: string,
  csrfToken: string,
  payload: unknown,
): Promise<{ status: number; data: T | JobApiError | null }> {
  const response = await fetch(url, {
    method: 'POST',
    credentials: 'same-origin',
    headers: {
      Accept: 'application/json',
      'Content-Type': 'application/json',
      'X-CSRFToken': csrfToken,
    },
    body: JSON.stringify(payload),
  });
  let data: unknown = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  return {
    status: response.status,
    data: data as T | JobApiError | null,
  };
}

export function apiErrorText(data: unknown, fallback: string): string {
  if (data && typeof data === 'object') {
    const record = data as Record<string, unknown>;
    const reason = typeof record.reason === 'string' ? record.reason : null;
    const message = typeof record.message === 'string' ? record.message : null;
    if (message && reason) {
      return `${message} (${reason})`;
    }
    if (message) {
      return message;
    }
    if (reason) {
      return reason;
    }
  }
  return fallback;
}

export type SessionView = {
  session_id: string;
  universe_type: string;
  classification: string;
  fixture: boolean;
  timestamps: {
    request_time_ist: string;
    request_time_iso: string;
    exchange_session: string;
    ranking_cutoff: string;
    price_time: string;
    source_fields: Record<string, string>;
  };
  regime: Record<string, unknown>;
  counts: Record<string, unknown>;
  candidates: ShortlistRow[];
  watchlist: ShortlistRow[];
  provenance: Record<string, unknown>;
};

export type ShortlistRow = {
  bucket: 'candidate' | 'watchlist';
  rank: number;
  symbol: string;
  isin: string | null;
  exchange: string | null;
  universe_tier: string | null;
  industry: string | null;
  price_inr: string | number | null;
  decision: string | null;
  safety_status: string | null;
  setup_event: string | null;
  setup_direction: string | null;
  event_session: string | null;
  excess_return: string | number | null;
  performance_score: string | number | null;
};

export function displayValue(value: unknown): string | null {
  if (value === null || value === undefined || value === '') {
    return null;
  }
  if (typeof value === 'string' || typeof value === 'number') {
    return String(value);
  }
  if (typeof value === 'boolean') {
    return value ? 'Yes' : 'No';
  }
  if (Array.isArray(value)) {
    if (value.length === 0) {
      return null;
    }
    return value.map((item) => displayValue(item) ?? 'Unavailable').join(', ');
  }
  return null;
}

export function formatSessionDate(isoDate: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate);
  if (!match) {
    return isoDate;
  }
  const date = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
  return new Intl.DateTimeFormat('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(date);
}

export function rowMatches(
  row: ShortlistRow,
  query: string,
  industry: string,
  setup = '',
): boolean {
  const needle = query.trim().toLowerCase();
  if (industry && (row.industry ?? '') !== industry) {
    return false;
  }
  if (setup && (row.setup_event ?? '') !== setup) {
    return false;
  }
  if (!needle) {
    return true;
  }
  return [
    row.symbol,
    row.industry,
    row.setup_event,
    row.decision,
    row.safety_status,
    row.excess_return,
    row.performance_score,
  ]
    .filter((value) => value !== null && value !== undefined)
    .some((value) => String(value).toLowerCase().includes(needle));
}

export function stockHref(sessionId: string, symbol: string): string {
  return `/session/${encodeURIComponent(sessionId)}/stocks/${encodeURIComponent(symbol)}/`;
}

export function sessionHref(sessionId: string): string {
  return `/session/${encodeURIComponent(sessionId)}/`;
}

export function reportsHref(sessionId: string): string {
  return `/session/${encodeURIComponent(sessionId)}/reports/`;
}

export function companyHref(symbol: string): string {
  return `/companies/${encodeURIComponent(symbol)}/`;
}

export function exportSessionHref(sessionId: string, format: 'csv' | 'json'): string {
  return `/exports/session/${encodeURIComponent(sessionId)}/?format=${format}`;
}

export function redirectOnAuthFailure(
  status: number,
  navigate: (url: string) => void,
): boolean {
  if (status === 401) {
    navigate('/login');
    return true;
  }
  return false;
}

export function revalidateHistoryNavigation(
  event: Event,
  reload: () => void,
): void {
  event.stopImmediatePropagation();
  reload();
}

export function formatMonthLabel(month: string): string {
  const match = /^(\d{4})-(\d{2})$/.exec(month);
  if (!match) {
    return month;
  }
  const year = Number(match[1]);
  const monthIndex = Number(match[2]) - 1;
  if (monthIndex < 0 || monthIndex > 11) {
    return month;
  }
  const date = new Date(Date.UTC(year, monthIndex, 1));
  return new Intl.DateTimeFormat('en-IN', {
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(date);
}

export function formatInstant(
  instant: string | null | undefined,
  zone: 'IST' | 'UTC',
): string | null {
  if (!instant) {
    return null;
  }
  const micros = /^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})\.(\d{6})Z$/.exec(instant);
  const parsed = new Date(micros ? `${micros[1]}.${micros[2].slice(0, 3)}Z` : instant);
  if (Number.isNaN(parsed.getTime())) {
    return null;
  }
  const formatter = new Intl.DateTimeFormat('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone: zone === 'IST' ? 'Asia/Kolkata' : 'UTC',
  });
  return `${formatter.format(parsed)} ${zone}`;
}

export function formatPrice(value: unknown): string | null {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return null;
  }
  return new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value);
}

export function formatVolume(value: unknown): string | null {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return null;
  }
  return new Intl.NumberFormat('en-IN', {
    maximumFractionDigits: 0,
  }).format(value);
}

export function formatCount(value: unknown): string | null {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return null;
  }
  return new Intl.NumberFormat('en-IN', {
    maximumFractionDigits: 0,
  }).format(value);
}

export function jobHref(jobId: string): string {
  return `/jobs/${encodeURIComponent(jobId)}/`;
}

export function jobStatusTone(status: string): string {
  if (status === 'COMPLETED') {
    return 'pass';
  }
  if (status === 'QUEUED' || status === 'RUNNING') {
    return 'pending';
  }
  if (status === 'FAILED' || status === 'CANCELLED') {
    return 'fail';
  }
  return 'other';
}

export function auditEventTone(eventType: string): string {
  if (eventType === 'COMPLETED') {
    return 'pass';
  }
  if (
    eventType === 'FAILED' ||
    eventType === 'DUPLICATE_REJECTED' ||
    eventType === 'CANCELLED'
  ) {
    return 'fail';
  }
  if (
    eventType === 'PREVIEWED' ||
    eventType === 'QUEUED' ||
    eventType === 'STARTED' ||
    eventType === 'CANCEL_REQUESTED' ||
    eventType === 'RECOVERED'
  ) {
    return 'pending';
  }
  return 'other';
}

export function formatTimestampPair(
  value: string | null | undefined,
): { ist: string | null; utc: string | null } {
  return {
    ist: formatInstant(value, 'IST'),
    utc: formatInstant(value, 'UTC'),
  };
}

export function formatInr(value: unknown): string | null {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return null;
  }
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value);
}

export function formatPercent(value: unknown, signed = false): string | null {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return null;
  }
  const formatted = new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value);
  if (signed && value > 0) {
    return `+${formatted}%`;
  }
  return `${formatted}%`;
}

export function formatRatio(value: unknown): string | null {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return null;
  }
  return new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value);
}

export function valueTone(value: unknown): 'positive' | 'negative' | 'neutral' {
  if (typeof value !== 'number' || !Number.isFinite(value) || value === 0) {
    return 'neutral';
  }
  return value > 0 ? 'positive' : 'negative';
}

export type PortfolioEvidenceGate = {
  phase: string;
  issue: string;
  status: string;
  label: string;
  reason_code: string;
  checked_at: string;
  details: string[];
};

export type PortfolioStrategyHolding = {
  symbol: string;
  isin: string;
  allocation: string;
  quantity: number | null;
  quantity_status: string;
  avg_cost_inr: number | null;
  market_value_inr: number | null;
  unrealized_pnl_inr: number | null;
  weight_percent: number | null;
  gate_status: string;
  blockers: string[];
};

export type PortfolioExternalHolding = {
  symbol: string;
  lot_id: string;
  ownership: string;
  managed_by: string;
  action: string;
  status: string;
  quantity: number | null;
  quantity_status: string;
  avg_cost_inr: number | null;
  market_value_inr: number | null;
  unrealized_pnl_inr: number | null;
  note: string;
  blockers: string[];
};

export type PortfolioCommitment = {
  kind: string;
  ref_id: string;
  symbol: string;
  side: string;
  quantity: number | null;
  quantity_status: string;
  status: string;
  managed_by: string;
  note: string;
};

export type PortfolioBlocker = {
  symbol: string;
  scope: string;
  severity: string;
  reason_code: string;
  detail: string;
};

export type PortfolioWithheld = {
  symbol: string;
  scope: string;
  reason_code: string;
  detail: string;
  quantity: null;
};

export type PortfolioSnapshot = {
  schema: string;
  classification: string;
  as_of: string;
  disclosure: string;
  evidence_gate: PortfolioEvidenceGate;
  strategy_holdings: PortfolioStrategyHolding[];
  external_holdings: PortfolioExternalHolding[];
  commitments: PortfolioCommitment[];
  stock_blockers: PortfolioBlocker[];
  withheld_quantities: PortfolioWithheld[];
};

export type PortfolioResult = {
  status: 'AVAILABLE' | 'UNAVAILABLE';
  reason: string | null;
  portfolio: PortfolioSnapshot | null;
};

export type BacktestDrawdownEpisode = {
  depth_pct: number;
  peak_date: string;
  trough_date: string;
  recovery_date: string | null;
  peak_is_initial_capital: boolean;
  recovered: boolean;
  peak_to_trough_sessions: number;
  trough_to_recovery_sessions: number | null;
  peak_to_recovery_sessions: number | null;
};

export type BacktestMetrics = {
  starting_capital_inr: number | null;
  ending_capital_inr: number | null;
  net_profit_inr: number | null;
  total_return_pct: number | null;
  cagr_pct: number | null;
  partial_period: boolean | null;
  evaluation_sessions: number | null;
  calendar_days_inclusive: number | null;
  max_drawdown_pct: number | null;
  max_drawdown_inr: number | null;
  drawdown_peak_date: string | null;
  drawdown_trough_date: string | null;
  drawdown_peak_is_initial_capital: boolean | null;
  drawdown_recovered: boolean | null;
  drawdown_recovery_date: string | null;
  drawdown_peak_to_trough_sessions: number | null;
  drawdown_trough_to_recovery_sessions: number | null;
  drawdown_peak_to_recovery_sessions: number | null;
  top_drawdown_episodes: BacktestDrawdownEpisode[] | null;
  annualized_volatility_pct: number | null;
  ulcer_index_pct: number | null;
  worst_day_return_pct: number | null;
  worst_month_return_pct: number | null;
  cvar_95_daily_pct: number | null;
  sharpe_ratio: number | null;
  sortino_ratio: number | null;
  calmar_ratio: number | null;
  longest_losing_streak_days: number | null;
  longest_losing_streak_months: number | null;
  sessions_with_exposure: number | null;
  time_in_market_pct: number | null;
  mean_exposure_pct: number | null;
  median_exposure_pct: number | null;
  minimum_exposure_pct: number | null;
  maximum_exposure_pct: number | null;
  mean_idle_cash_pct: number | null;
  fees_inr: number | null;
  turnover_inr: number | null;
  open_positions: number | null;
  fills: number | null;
  closed_trades: number | null;
  winning_trades: number | null;
  losing_trades: number | null;
  breakeven_trades: number | null;
  win_rate_pct: number | null;
  average_winning_trade_inr: number | null;
  average_losing_trade_inr: number | null;
  median_winning_trade_inr: number | null;
  median_losing_trade_inr: number | null;
  payoff_ratio: number | null;
  profit_factor: number | null;
  largest_winning_trade_inr: number | null;
  largest_losing_trade_inr: number | null;
  expectancy_per_trade_inr: number | null;
  average_winning_trade_r: number | null;
  average_losing_trade_r: number | null;
  median_winning_trade_r: number | null;
  median_losing_trade_r: number | null;
  payoff_ratio_r: number | null;
  profit_factor_r: number | null;
  largest_winning_trade_r: number | null;
  largest_losing_trade_r: number | null;
  expectancy_r: number | null;
  total_net_r: number | null;
  max_drawdown_r: number | null;
  net_r_to_max_drawdown_r: number | null;
  longest_losing_streak_trades: number | null;
  longest_winning_streak_trades: number | null;
  average_holding_sessions: number | null;
  median_holding_sessions: number | null;
};

export type BacktestEquityPoint = {
  date: string;
  equity_inr: number;
  drawdown_percent: number;
};

export type BacktestPeriodicReturn = {
  period: string;
  start_date: string;
  end_date: string;
  sessions: number;
  return_pct: number;
  partial_period: boolean;
};

export type BacktestRegimeRow = {
  regime: string;
  sessions: number;
  net_return_percent: number | null;
  trades: number;
};

export type BacktestTrade = {
  trade_id: string;
  position_id: string;
  symbol: string;
  entry_date: string;
  exit_date: string;
  entry_price_inr: number;
  exit_price_inr: number;
  quantity: number;
  fees_inr: number;
  net_pnl_inr: number;
  holding_days: number;
  entry_reason: string;
  exit_reason: string;
  entry_fill_ref: string;
  exit_fill_ref: string;
};

export type BacktestOpenPosition = {
  symbol: string;
  entry_date: string;
  quantity: number;
  entry_price_inr: number;
  market_price_inr: number | null;
  unrealized_pnl_inr: number | null;
  holding_days: number;
  entry_reason: string;
};

export type BacktestUnfilledSignal = {
  signal_id: string;
  symbol: string;
  signal_date: string;
  reason: string;
};

export type MonthlyDrawdownRow = {
  month: string;
  peak_date: string | null;
  trough_date: string | null;
  recovery_date: string | null;
  peak_to_trough_drawdown_pct: number;
  end_of_month_drawdown_pct: number;
  partial: boolean;
  evaluated_sessions: number;
};

export type BacktestBenchmarkRelative = {
  status: 'AVAILABLE' | 'UNAVAILABLE';
  reason: string | null;
  metadata: JsonRecord | null;
  benchmark_total_return_pct: number | null;
  matched_strategy_total_return_pct: number | null;
  benchmark_cagr_pct: number | null;
  matched_strategy_cagr_pct: number | null;
  excess_total_return_pp: number | null;
  excess_cagr_pp: number | null;
  paired_return_count: number | null;
  alpha_annualized_pct: number | null;
  beta: number | null;
  alpha_t_stat: number | null;
  r_squared: number | null;
  tracking_error_annualized_pct: number | null;
  information_ratio: number | null;
  up_capture_pct: number | null;
  down_capture_pct: number | null;
  up_capture_days: number | null;
  down_capture_days: number | null;
  static_exposure_matched_passive_return_pct: number | null;
  excess_vs_static_exposure_matched_pp: number | null;
};

export type BacktestPerformanceSeries = {
  starting_capital_inr: number;
  basis: string;
  session_dates: string[];
  nav_inr: number[];
  invested_inr: number[];
  cash_inr: number[];
  exposure_pct: number[];
  drawdown_pct: number[];
};

export type BacktestPerformanceReport = {
  schema: 'backtest-performance@v1' | string;
  scope: string;
  status: string;
  report_id: string;
  classification: string;
  synthetic: boolean;
  generated_at: string;
  engine_revision: string;
  profile: string;
  profile_version: string;
  research_label: string;
  supported_history: string;
  calendar: string;
  actual_sessions: number;
  indicator_warmup_sessions: number;
  starting_cash_inr: number;
  cost_bps: number;
  accounting_policy: string;
  input_fingerprints: Array<{ name: string; sha256: string }>;
  provenance: JsonRecord;
  metrics: BacktestMetrics;
  unavailable: Record<string, string[]>;
  series: BacktestPerformanceSeries | null;
  monthly_drawdowns: MonthlyDrawdownRow[];
  benchmark_relative: BacktestBenchmarkRelative;
  benchmark_unavailable_reason: string | null;
  period_returns: {
    monthly_returns: BacktestPeriodicReturn[];
    annual_returns: BacktestPeriodicReturn[];
  };
  regime_breakdown: BacktestRegimeRow[];
  trades: BacktestTrade[];
  open_positions: BacktestOpenPosition[];
  unfilled_signals: BacktestUnfilledSignal[];
  disclosure: string;
};

export type BacktestReportReference = {
  profile: string;
  report_id: string;
  status: string;
  synthetic: boolean;
};

export type BacktestRunResult = {
  execution_mode: string;
  live_engine_execution: boolean;
  live_provider_effect: boolean;
  provider_requests: number;
  operation: string;
  fixture_label: string;
  report_schema: string;
  requested_parameters: JsonRecord;
  reports: BacktestPerformanceReport[];
  summary: string;
};

export type BacktestDetailApiResponse = {
  status: 'AVAILABLE' | 'UNAVAILABLE';
  reason: string | null;
  schema?: string;
  job?: JobRecord;
  reports: BacktestPerformanceReport[];
  reportRefs: BacktestReportReference[];
  execution_mode?: string;
};

export type ReportResult<T> = {
  status: 'AVAILABLE' | 'UNAVAILABLE';
  reason: string | null;
  report: T | null;
};

export type BacktestCashBounds = {
  min: number;
  max: number;
};

export type BacktestDateBounds = {
  min_date: string;
  max_date: string;
  max_span_days: number;
};

export type BacktestLocalEngineOptions = {
  from_date: string;
  to_date: string;
  starting_cash_inr: number;
  cost_bps: number[];
  profiles: string[];
};

export type BacktestFormOptions = {
  profiles: string[];
  max_profiles: number;
  cash_presets: number[];
  cash_bounds: BacktestCashBounds;
  date_bounds: BacktestDateBounds;
  cost_bps_min: number;
  cost_bps_max: number;
  default_profile: string;
  default_profiles: string[];
  default_cash_inr: number;
  default_cost_bps: number;
  execution_mode: string;
  local_engine_enabled?: boolean;
  local_engine_wired?: boolean;
  local_engine?: BacktestLocalEngineOptions;
};

export type PaperMetrics = {
  net_return_percent: number | null;
  cagr_percent: number | null;
  max_drawdown_percent: number | null;
  trade_count: number | null;
  open_positions: number | null;
};

export type PaperProfile = {
  profile: string;
  profile_version: string;
  promotion: string;
  status: string;
  sessions: number;
  last_observation_at: string | null;
  metrics: PaperMetrics;
  notes: string;
};

export type PaperReport = {
  schema: string;
  classification: string;
  report_id: string;
  generated_at: string;
  as_of: string;
  promotion_status: string;
  disclosure: string;
  profiles: PaperProfile[];
};

export type QualificationGate = {
  capability: string;
  qualification: string;
  status: string;
  reason_code: string;
  label: string;
  detail: string;
};

export type IntelligenceEvidence = {
  id: string;
  capability: string;
  title: string;
  summary: string;
  observed_at: string;
  source_label: string;
  qualified: boolean;
};

export type IntelligenceExplanation = {
  id: string;
  capability: string;
  topic: string;
  explanation: string;
  evidence_refs: string[];
  qualified: boolean;
};

export type IntelligenceAlert = {
  id: string;
  severity: string;
  title: string;
  detail: string;
  observed_at: string;
  qualified: boolean;
  capability?: string;
};

export type WithheldCounts = {
  evidence?: number;
  alternative_explanations?: number;
  alerts?: number;
  statuses?: number;
};

export type IntelligenceSnapshot = {
  schema: string;
  classification: string;
  as_of: string;
  disclosure: string;
  gates: QualificationGate[];
  evidence: IntelligenceEvidence[];
  alternative_explanations: IntelligenceExplanation[];
  alerts: IntelligenceAlert[];
  withheld_counts: WithheldCounts;
};

export type IntelligenceResult = {
  status: 'AVAILABLE' | 'UNAVAILABLE';
  reason: string | null;
  snapshot: IntelligenceSnapshot | null;
  gates: QualificationGate[];
};

export type MonitoringStatus = {
  id: string;
  name: string;
  status: string;
  observed_at: string;
  detail: string;
  qualified: boolean;
};

export type MonitoringSnapshot = {
  schema: string;
  classification: string;
  as_of: string;
  disclosure: string;
  gate: QualificationGate;
  statuses: MonitoringStatus[];
  alerts: IntelligenceAlert[];
  withheld_counts: WithheldCounts;
};

export type MonitoringResult = {
  status: 'AVAILABLE' | 'UNAVAILABLE';
  reason: string | null;
  snapshot: MonitoringSnapshot | null;
  gates: QualificationGate[];
};
