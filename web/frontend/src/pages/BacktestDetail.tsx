import { Link, usePage } from '@inertiajs/react';
import { useState } from 'react';
import {
  BackLink,
  DefinitionGrid,
  IdentityRail,
  Missing,
  PageHead,
  StatusPill,
  WorkspaceMasthead,
} from '../components';
import {
  apiErrorText,
  formatCount,
  formatInr,
  formatPercent,
  formatRatio,
  formatTimestampPair,
  jobStatusTone,
  postJson,
  valueTone,
  type BacktestEquityPoint,
  type BacktestPerformanceReport,
  type BacktestReportReference,
  type BaseProps,
  type JobRecord,
} from '../lib';

type BacktestDetailProps = BaseProps & {
  job: JobRecord | null;
  reports: BacktestPerformanceReport[];
  legacyReport?: {
    schema: string;
    report_id: string;
    profile: string;
    profile_version: string;
    classification: string;
    research_label: string;
    supported_history: string;
    disclosure: string;
    metrics: Record<string, number | null>;
    trades: Array<{
      trade_id: string;
      symbol: string;
      entry_date: string;
      exit_date: string;
      net_pnl_inr: number | null;
      holding_days: number;
    }>;
  } | null;
  reportRefs: BacktestReportReference[];
  reportReason: string | null;
};

type CancelResponse = {
  status: string;
  job: JobRecord;
};

type MetricKind =
  | 'signed-percent'
  | 'percent'
  | 'inr'
  | 'ratio'
  | 'count'
  | 'days'
  | 'date';

type MetricRow = {
  key: string;
  label: string;
  value: number | string | null;
  kind: MetricKind;
  reason: string | null;
};

function pair(value: string | null | undefined): string | null {
  const formatted = formatTimestampPair(value);
  if (!formatted.ist) {
    return null;
  }
  return formatted.utc ? `${formatted.ist} · ${formatted.utc}` : formatted.ist;
}

function unavailableReason(
  report: BacktestPerformanceReport,
  key: string,
  fallback = 'NOT_AVAILABLE',
): string {
  const reasons =
    report.unavailable?.[key] ??
    report.unavailable?.[`metrics.${key}`] ??
    report.unavailable?.[`benchmark_relative.${key}`];
  if (reasons && reasons.length > 0) {
    return reasons.join(', ');
  }
  return fallback;
}

function MetricValue({
  kind,
  value,
  reason,
}: {
  kind: MetricKind;
  value: number | string | null;
  reason?: string | null;
}) {
  if (value === null || value === undefined || value === '') {
    return (
      <span
        className="unavailable"
        title={reason ?? 'Metric unavailable'}
        aria-label={`Metric unavailable${reason ? `: ${reason}` : ''}`}
      >
        <span>Metric unavailable</span>
        {reason ? <span className="unavailable-reason"> · {reason}</span> : null}
      </span>
    );
  }
  if (typeof value === 'string') {
    return <span>{value}</span>;
  }
  if (kind === 'signed-percent') {
    const tone = valueTone(value);
    return (
      <span className={`metric-value metric-${tone}`}>
        {formatPercent(value, true)}
        <span className="subline">
          {value > 0 ? 'Gain' : value < 0 ? 'Loss' : 'Flat'}
        </span>
      </span>
    );
  }
  if (kind === 'percent') {
    return <span>{formatPercent(value)}</span>;
  }
  if (kind === 'inr') {
    return <span>{formatInr(value)}</span>;
  }
  if (kind === 'ratio') {
    return <span>{formatRatio(value)}</span>;
  }
  if (kind === 'days') {
    return <span>{formatCount(value) ?? value} days</span>;
  }
  return <span>{formatCount(value) ?? value}</span>;
}

function LineChart({
  title,
  points,
  valueKey,
  formatValue,
}: {
  title: string;
  points: BacktestEquityPoint[];
  valueKey: 'equity_inr' | 'drawdown_percent';
  formatValue: (value: number) => string | null;
}) {
  if (points.length === 0) {
    return <p className="empty-note">No chart series retained for {title}.</p>;
  }
  const width = 720;
  const height = 240;
  const left = 46;
  const right = 18;
  const top = 20;
  const bottom = 28;
  const values = points.map((point) => point[valueKey]);
  let minValue = Math.min(...values);
  let maxValue = Math.max(...values);
  if (minValue === maxValue) {
    minValue -= 1;
    maxValue += 1;
  }
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;
  const xFor = (index: number) =>
    points.length === 1
      ? left + plotWidth / 2
      : left + (index / (points.length - 1)) * plotWidth;
  const yFor = (value: number) =>
    top + ((maxValue - value) / (maxValue - minValue)) * plotHeight;
  const polyline = points
    .map((point, index) => `${xFor(index).toFixed(1)},${yFor(point[valueKey]).toFixed(1)}`)
    .join(' ');
  const ticks = [maxValue, (maxValue + minValue) / 2, minValue];

  return (
    <figure className="chart-figure">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={`${title} chart`}
        className="chart-svg"
      >
        <title>{title}</title>
        <desc>
          Line chart of {title} from {points[0].date} to {points[points.length - 1].date}.
          Accessible tabular data follows below the chart.
        </desc>
        {ticks.map((tick) => (
          <g key={tick}>
            <line
              x1={left}
              x2={width - right}
              y1={yFor(tick)}
              y2={yFor(tick)}
              className="chart-grid-line"
            />
            <text x={left - 8} y={yFor(tick) + 4} textAnchor="end" className="chart-axis-text">
              {formatValue(tick) ?? tick.toFixed(2)}
            </text>
          </g>
        ))}
        <line
          x1={left}
          x2={left}
          y1={top}
          y2={height - bottom}
          className="chart-axis-line"
        />
        <line
          x1={left}
          x2={width - right}
          y1={height - bottom}
          y2={height - bottom}
          className="chart-axis-line"
        />
        <polyline points={polyline} className={`chart-line chart-line-${valueKey}`} />
        {points.map((point, index) => (
          <circle
            key={`${point.date}-${index}`}
            cx={xFor(index)}
            cy={yFor(point[valueKey])}
            r={2.5}
            className="chart-point"
          >
            <title>
              {point.date}: {formatValue(point[valueKey]) ?? point[valueKey]}
            </title>
          </circle>
        ))}
        <text x={left} y={height - 8} className="chart-axis-text">
          {points[0].date}
        </text>
        <text
          x={width - right}
          y={height - 8}
          textAnchor="end"
          className="chart-axis-text"
        >
          {points[points.length - 1].date}
        </text>
      </svg>
      <figcaption className="chart-caption">{title}</figcaption>
      <details className="chart-data">
        <summary>Accessible data table: {title}</summary>
        <table className="shortlist-table compact-table">
          <caption className="sr-only">{title} data table</caption>
          <thead>
            <tr>
              <th scope="col">Date</th>
              <th scope="col" className="num">
                Value
              </th>
            </tr>
          </thead>
          <tbody>
            {points.map((point, index) => (
              <tr key={`${point.date}-${index}`}>
                <td>{point.date}</td>
                <td className="num">
                  {formatValue(point[valueKey]) ?? point[valueKey]}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}

function metricRows(report: BacktestPerformanceReport): MetricRow[] {
  const metrics = report.metrics;
  const benchmark = report.benchmark_relative;
  const benchmarkFallback =
    report.benchmark_unavailable_reason ??
    benchmark.reason ??
    'BENCHMARK_UNAVAILABLE';
  const metricReason = (key: string, fallback = 'NOT_AVAILABLE') =>
    unavailableReason(report, key, fallback);
  const benchmarkReason = (key: string) =>
    benchmark.status === 'AVAILABLE'
      ? unavailableReason(report, key, 'NOT_AVAILABLE')
      : unavailableReason(report, key, benchmarkFallback);
  return [
    { key: 'starting_capital_inr', label: 'Starting capital', value: metrics.starting_capital_inr, kind: 'inr', reason: null },
    { key: 'ending_capital_inr', label: 'Ending capital', value: metrics.ending_capital_inr, kind: 'inr', reason: metricReason('ending_capital_inr') },
    { key: 'net_profit_inr', label: 'Net profit', value: metrics.net_profit_inr, kind: 'inr', reason: metricReason('net_profit_inr') },
    { key: 'total_return_pct', label: 'Total return', value: metrics.total_return_pct, kind: 'signed-percent', reason: metricReason('total_return_pct') },
    { key: 'cagr_pct', label: 'Net CAGR', value: metrics.cagr_pct, kind: 'signed-percent', reason: metricReason('cagr_pct') },
    { key: 'evaluation_sessions', label: 'Evaluation sessions', value: metrics.evaluation_sessions, kind: 'count', reason: null },
    { key: 'max_drawdown_pct', label: 'Max drawdown', value: metrics.max_drawdown_pct, kind: 'signed-percent', reason: metricReason('max_drawdown_pct') },
    { key: 'max_drawdown_inr', label: 'Max drawdown amount', value: metrics.max_drawdown_inr, kind: 'inr', reason: metricReason('max_drawdown_inr') },
    { key: 'drawdown_peak_date', label: 'Drawdown peak date', value: metrics.drawdown_peak_date, kind: 'date', reason: metricReason('drawdown_peak_date') },
    { key: 'drawdown_trough_date', label: 'Drawdown trough date', value: metrics.drawdown_trough_date, kind: 'date', reason: metricReason('drawdown_trough_date') },
    { key: 'drawdown_recovery_date', label: 'Drawdown recovery date', value: metrics.drawdown_recovery_date, kind: 'date', reason: metricReason('drawdown_recovery_date', 'DRAWDOWN_UNRECOVERED') },
    { key: 'drawdown_peak_to_recovery_sessions', label: 'Recovery sessions', value: metrics.drawdown_peak_to_recovery_sessions, kind: 'count', reason: metricReason('drawdown_peak_to_recovery_sessions', 'DRAWDOWN_UNRECOVERED') },
    { key: 'win_rate_pct', label: 'Win rate', value: metrics.win_rate_pct, kind: 'percent', reason: metricReason('win_rate_pct') },
    { key: 'profit_factor', label: 'Profit factor', value: metrics.profit_factor, kind: 'ratio', reason: metricReason('profit_factor') },
    { key: 'expectancy_per_trade_inr', label: 'Expectancy per trade', value: metrics.expectancy_per_trade_inr, kind: 'inr', reason: metricReason('expectancy_per_trade_inr') },
    { key: 'closed_trades', label: 'Closed trades', value: metrics.closed_trades, kind: 'count', reason: metricReason('closed_trades') },
    { key: 'winning_trades', label: 'Winning trades', value: metrics.winning_trades, kind: 'count', reason: metricReason('winning_trades') },
    { key: 'losing_trades', label: 'Losing trades', value: metrics.losing_trades, kind: 'count', reason: metricReason('losing_trades') },
    { key: 'breakeven_trades', label: 'Breakeven trades', value: metrics.breakeven_trades, kind: 'count', reason: metricReason('breakeven_trades') },
    { key: 'open_positions', label: 'Open positions', value: metrics.open_positions, kind: 'count', reason: metricReason('open_positions') },
    { key: 'calmar_ratio', label: 'Calmar', value: metrics.calmar_ratio, kind: 'ratio', reason: metricReason('calmar_ratio') },
    { key: 'sharpe_ratio', label: 'Sharpe', value: metrics.sharpe_ratio, kind: 'ratio', reason: metricReason('sharpe_ratio') },
    { key: 'sortino_ratio', label: 'Sortino', value: metrics.sortino_ratio, kind: 'ratio', reason: metricReason('sortino_ratio') },
    { key: 'turnover_inr', label: 'Turnover', value: metrics.turnover_inr, kind: 'inr', reason: metricReason('turnover_inr') },
    { key: 'fees_inr', label: 'Fees', value: metrics.fees_inr, kind: 'inr', reason: metricReason('fees_inr') },
    { key: 'mean_exposure_pct', label: 'Mean exposure', value: metrics.mean_exposure_pct, kind: 'percent', reason: metricReason('mean_exposure_pct') },
    { key: 'median_exposure_pct', label: 'Median exposure', value: metrics.median_exposure_pct, kind: 'percent', reason: metricReason('median_exposure_pct') },
    { key: 'minimum_exposure_pct', label: 'Minimum exposure', value: metrics.minimum_exposure_pct, kind: 'percent', reason: metricReason('minimum_exposure_pct') },
    { key: 'maximum_exposure_pct', label: 'Maximum exposure', value: metrics.maximum_exposure_pct, kind: 'percent', reason: metricReason('maximum_exposure_pct') },
    { key: 'time_in_market_pct', label: 'Time in market', value: metrics.time_in_market_pct, kind: 'percent', reason: metricReason('time_in_market_pct') },
    {
      key: 'alpha_annualized_pct',
      label: 'Alpha (annualized)',
      value: benchmark.status === 'AVAILABLE' ? benchmark.alpha_annualized_pct : null,
      kind: 'signed-percent',
      reason: benchmarkReason('alpha_annualized_pct'),
    },
    {
      key: 'beta',
      label: 'Beta',
      value: benchmark.status === 'AVAILABLE' ? benchmark.beta : null,
      kind: 'ratio',
      reason: benchmarkReason('beta'),
    },
    {
      key: 'r_squared',
      label: 'R-squared',
      value: benchmark.status === 'AVAILABLE' ? benchmark.r_squared : null,
      kind: 'ratio',
      reason: benchmarkReason('r_squared'),
    },
    {
      key: 'excess_cagr_pp',
      label: 'Excess CAGR (pp)',
      value: benchmark.status === 'AVAILABLE' ? benchmark.excess_cagr_pp : null,
      kind: 'signed-percent',
      reason: benchmarkReason('excess_cagr_pp'),
    },
    {
      key: 'tracking_error_annualized_pct',
      label: 'Tracking error (annualized)',
      value:
        benchmark.status === 'AVAILABLE'
          ? benchmark.tracking_error_annualized_pct
          : null,
      kind: 'percent',
      reason: benchmarkReason('tracking_error_annualized_pct'),
    },
  ];
}

export default function BacktestDetail() {
  const { props } = usePage<BacktestDetailProps>();
  const { job: initialJob, reports, legacyReport = null, reportReason, ...base } = props;
  const [job, setJob] = useState<JobRecord | null>(initialJob);
  const [selectedProfile, setSelectedProfile] = useState(
    reports[0]?.profile ?? '',
  );
  const [search, setSearch] = useState('');
  const [cancelLoading, setCancelLoading] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  if (!job) {
    return (
      <>
        <PageHead title="Backtest unavailable" />
        <IdentityRail />
        <a className="skip-link" href="#backtest-main">
          Skip to backtest
        </a>
        <div className="desk-shell">
          <WorkspaceMasthead
            title="Backtest unavailable"
            kicker="Backtests"
            active="backtests"
            base={base}
            subtitle="This backtest reference is not available to the signed-in owner."
          />
          <main className="workspace-main" id="backtest-main" tabIndex={-1}>
            <div className="detail-topbar">
              <BackLink href="/backtests/">Return to backtests</BackLink>
            </div>
            <section className="snapshot-state" aria-labelledby="backtest-unavailable">
              <div className="group-heading">
                <div>
                  <h2 id="backtest-unavailable">Backtest unavailable</h2>
                  <p>
                    No backtest job or report is shown. Backtest jobs are owner-scoped
                    and unknown or other-owner references return not found.
                  </p>
                </div>
                <StatusPill tone="fail">UNAVAILABLE</StatusPill>
              </div>
              <p className="empty-note">
                Reason code:{' '}
                <code data-testid="backtest-reason">
                  {reportReason ?? 'JOB_NOT_FOUND'}
                </code>
              </p>
            </section>
          </main>
        </div>
      </>
    );
  }

  const selectedReport =
    reports.find((report) => report.profile === selectedProfile) ??
    reports[0] ??
    null;
  const canCancel =
    (job.status === 'QUEUED' || job.status === 'RUNNING') && !job.cancel_requested;

  async function handleCancel() {
    if (!job) {
      return;
    }
    setCancelLoading(true);
    setActionError(null);
    setActionNotice(null);
    try {
      const result = await postJson<CancelResponse>(
        `/api/jobs/${encodeURIComponent(job.id)}/cancel`,
        base.csrfToken,
        {},
      );
      if (
        (result.status === 200 || result.status === 202) &&
        result.data &&
        'job' in result.data
      ) {
        const payload = result.data as CancelResponse;
        setJob(payload.job);
        setActionNotice(
          payload.status === 'CANCELLED'
            ? 'Backtest job cancelled.'
            : 'Cancellation requested for the backtest job.',
        );
      } else {
        setActionError(apiErrorText(result.data, 'Could not cancel backtest job.'));
      }
    } catch {
      setActionError('Cancel request failed. Check your connection and try again.');
    } finally {
      setCancelLoading(false);
    }
  }

  if (!selectedReport && legacyReport) {
    return (
      <>
        <PageHead title={`Backtest ${job.id.slice(0, 8)}`} />
        <IdentityRail />
        <a className="skip-link" href="#backtest-main">
          Skip to backtest
        </a>
        <div className="desk-shell">
          <WorkspaceMasthead
            title={`Backtest ${job.id.slice(0, 8)}`}
            kicker="Legacy evaluation report · backtest-report@v1"
            active="backtests"
            base={base}
            subtitle="Retained legacy backtest report preserved read-only without fabricating canonical performance fields."
          />
          <main className="workspace-main" id="backtest-main" tabIndex={-1}>
            <div className="detail-topbar">
              <BackLink href="/backtests/">Return to backtests</BackLink>
              <a
                className="action-link"
                href={`/exports/backtest/${encodeURIComponent(job.id)}/?profile=${encodeURIComponent(legacyReport.profile)}`}
              >
                Export CSV ({legacyReport.profile})
              </a>
            </div>
            <section className="snapshot-state" aria-labelledby="legacy-report-heading">
              <div className="group-heading">
                <div>
                  <h2 id="legacy-report-heading">
                    {legacyReport.profile} · {legacyReport.profile_version}
                  </h2>
                  <p>{legacyReport.research_label}</p>
                </div>
                <StatusPill tone="info">{legacyReport.schema}</StatusPill>
              </div>
              <DefinitionGrid
                entries={[
                  ['Report ID', legacyReport.report_id],
                  ['Classification', legacyReport.classification],
                  ['Supported history', legacyReport.supported_history],
                  ['Net return', formatPercent(legacyReport.metrics.net_return_percent ?? null)],
                  ['CAGR', formatPercent(legacyReport.metrics.cagr_percent ?? null)],
                  ['Max drawdown', formatPercent(legacyReport.metrics.max_drawdown_percent ?? null)],
                  ['Win rate', formatPercent(legacyReport.metrics.win_rate_percent ?? null)],
                  ['Profit factor', formatRatio(legacyReport.metrics.profit_factor ?? null)],
                  ['Trades', formatCount(legacyReport.metrics.trade_count ?? null)],
                  ['Fees (₹)', formatInr(legacyReport.metrics.fees_inr ?? null)],
                  ['Turnover (₹)', formatInr(legacyReport.metrics.turnover_inr ?? null)],
                ]}
              />
              <p className="snapshot-note" role="note">
                {legacyReport.disclosure}
              </p>
            </section>
          </main>
        </div>
      </>
    );
  }

  if (!selectedReport) {
    return (
      <>
        <PageHead title={`Backtest ${job.id.slice(0, 8)}`} />
        <IdentityRail />
        <a className="skip-link" href="#backtest-main">
          Skip to backtest
        </a>
        <div className="desk-shell">
          <WorkspaceMasthead
            title={`Backtest ${job.id.slice(0, 8)}`}
            kicker="Immutable evaluation report · canonical performance"
            active="backtests"
            base={base}
            subtitle="Multi-profile backtest job progress and immutable canonical report availability."
          />
          <main className="workspace-main" id="backtest-main" tabIndex={-1}>
            <div className="detail-topbar">
              <BackLink href="/backtests/">Return to backtests</BackLink>
              <div className="inline-actions">
                <Link href={`/backtests/${job.id}/`} className="button button-quiet">
                  Refresh status
                </Link>
                {canCancel ? (
                  <button
                    type="button"
                    className="button button-quiet button-danger"
                    onClick={handleCancel}
                    disabled={cancelLoading}
                  >
                    {cancelLoading ? 'Cancelling…' : 'Cancel job'}
                  </button>
                ) : null}
              </div>
            </div>
            {actionError ? (
              <p className="form-error" role="alert">
                {actionError}
              </p>
            ) : null}
            {actionNotice ? (
              <output className="snapshot-note">{actionNotice}</output>
            ) : null}
            <section className="snapshot-state" aria-labelledby="backtest-pending">
              <div className="group-heading">
                <div>
                  <h2 id="backtest-pending">
                    {job.status === 'COMPLETED'
                      ? 'Immutable report unavailable'
                      : 'Backtest report pending'}
                  </h2>
                  <p>
                    {job.status === 'COMPLETED'
                      ? 'The job completed but its stored immutable canonical report could not be validated; no partial or stale report is shown.'
                      : 'Reports become available after the internal worker completes this sandboxed fixture job. Refresh status to re-open the job.'}
                  </p>
                </div>
                <StatusPill tone={jobStatusTone(job.status)}>{job.status}</StatusPill>
              </div>
              <progress
                className="progress-track"
                aria-label="Backtest job progress"
                max={100}
                value={Math.max(0, Math.min(100, job.progress_percent))}
              />
              <p className="empty-note">
                {job.error_code
                  ? `Job error ${job.error_code}: ${job.error_message}`
                  : job.progress_message || 'Awaiting worker progress.'}
              </p>
              {reportReason ? (
                <p className="empty-note">
                  Report reason code: <code>{reportReason}</code>
                </p>
              ) : null}
            </section>
          </main>
        </div>
      </>
    );
  }

  const needle = search.trim().toLowerCase();
  const filteredTrades = selectedReport.trades.filter((trade) => {
    if (!needle) {
      return true;
    }
    return [
      trade.trade_id,
      trade.symbol,
      trade.entry_date,
      trade.exit_date,
      trade.entry_reason,
      trade.exit_reason,
      trade.position_id,
    ]
      .join(' ')
      .toLowerCase()
      .includes(needle);
  });
  const equityPoints: BacktestEquityPoint[] = selectedReport.series
    ? selectedReport.series.session_dates.map((date, index) => ({
        date,
        equity_inr: selectedReport.series?.nav_inr[index] ?? 0,
        drawdown_percent: selectedReport.series?.drawdown_pct[index] ?? 0,
      }))
    : [];
  const monthlyReturns = selectedReport.period_returns.monthly_returns;
  const annualReturns = selectedReport.period_returns.annual_returns;
  const effectiveWindow = Array.isArray(selectedReport.provenance.effective_window)
    ? selectedReport.provenance.effective_window.join(' to ')
    : 'Unavailable';
  const reportRequestedWindow = Array.isArray(selectedReport.provenance.requested_window)
    ? selectedReport.provenance.requested_window.join(' to ')
    : 'Unavailable';
  const requestedProfiles = Array.isArray(job.parameters.profiles)
    ? job.parameters.profiles.join(', ')
    : 'Unavailable';
  const requestedWindow = `${String(job.parameters.from_date ?? 'Unavailable')} to ${String(job.parameters.to_date ?? 'Unavailable')}`;
  const requestedCapital =
    formatInr(job.parameters.starting_cash_inr) ??
    String(job.parameters.starting_cash_inr ?? 'Unavailable');
  const requestedCost = `${String(job.parameters.cost_bps ?? 'Unavailable')} bps`;
  const metadataEntries: Array<[string, unknown]> = [
    ['Report ID', selectedReport.report_id],
    ['Schema', selectedReport.schema],
    ['Classification', selectedReport.classification],
    ['Synthetic', String(selectedReport.synthetic)],
    ['Fixture mode', selectedReport.research_label],
    ['Profile', `${selectedReport.profile} · ${selectedReport.profile_version}`],
    ['Generated', pair(selectedReport.generated_at)],
    ['Engine revision', selectedReport.engine_revision],
    ['Supported history', selectedReport.supported_history],
    ['Calendar', selectedReport.calendar],
    ['Actual sessions', selectedReport.actual_sessions],
    ['Indicator warm-up sessions', selectedReport.indicator_warmup_sessions],
    ['Requested profiles', requestedProfiles],
    ['Requested date window', requestedWindow],
    ['Requested starting capital', requestedCapital],
    ['Requested round-trip cost', requestedCost],
    ['No inherited holdings', 'Sandboxed synthetic starting capital only'],
    ['Report provenance requested window', reportRequestedWindow],
    ['Report basis window', effectiveWindow],
    ['Report starting capital', formatInr(selectedReport.starting_cash_inr)],
    ['Cost', `${selectedReport.cost_bps} bps`],
    ['Accounting policy', selectedReport.accounting_policy],
    [
      'Input fingerprints',
      selectedReport.input_fingerprints.map((item) => `${item.name}: ${item.sha256}`),
    ],
  ];
  const rows = metricRows(selectedReport);
  const exportHref = `/exports/backtest/${job.id}/?profile=${encodeURIComponent(selectedReport.profile)}`;

  return (
    <>
      <PageHead title={`Backtest ${job.id.slice(0, 8)}`} />
      <IdentityRail />
      <a className="skip-link" href="#backtest-main">
        Skip to backtest
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title={`Backtest ${job.id.slice(0, 8)}`}
          kicker="Immutable canonical evaluation reports · sandboxed fixture"
          active="backtests"
          base={base}
          subtitle="Compare canonical backtest-performance@v1 reports across the requested profiles with explicit null reasons, monthly drawdowns, charts, partial-period markers and profile-aware formula-safe CSV export. No live engine, provider or broker call occurs."
        />
        <main className="workspace-main" id="backtest-main" tabIndex={-1}>
          <div className="detail-topbar">
            <BackLink href="/backtests/">Return to backtests</BackLink>
            <div className="inline-actions">
              <Link href={`/backtests/${job.id}/`} className="button button-quiet">
                Refresh status
              </Link>
              <a href={exportHref} className="button button-quiet">
                Export {selectedReport.profile} trades CSV
              </a>
              {canCancel ? (
                <button
                  type="button"
                  className="button button-quiet button-danger"
                  onClick={handleCancel}
                  disabled={cancelLoading}
                >
                  {cancelLoading ? 'Cancelling…' : 'Cancel job'}
                </button>
              ) : null}
            </div>
          </div>

          {actionError ? (
            <p className="form-error" role="alert">
              {actionError}
            </p>
          ) : null}
          {actionNotice ? (
            <output className="snapshot-note">{actionNotice}</output>
          ) : null}

          <p className="fixture-banner" role="note">
            SANDBOXED_FIXTURE_REPLAY · {selectedReport.classification} · synthetic:{' '}
            {String(selectedReport.synthetic)} — retained fixture reports are not live
            engine execution and are not combined with paper or walk-forward results.
          </p>
          <div className="detail-topbar">
            <span className="subline data-provenance">
              Immutable job reports · job {job.id} · {reports.length} profile
              {reports.length === 1 ? '' : 's'} · status{' '}
              <StatusPill tone={jobStatusTone(job.status)}>{job.status}</StatusPill>
            </span>
            <span className="mode-badge">{job.execution_mode}</span>
          </div>

          <section className="shortlist-group" aria-label="Profile comparison">
            <div className="group-heading">
              <div>
                <h2>Profile comparison</h2>
                <p>
                  Matching-window reports for the requested profiles; select a tab to
                  inspect its full canonical report and export its trade ledger.
                </p>
              </div>
              <span className="group-count">{reports.length} profiles</span>
            </div>
            <div className="profile-tabs" role="tablist" aria-label="Profile comparison tabs">
              {reports.map((report) => (
                <button
                  key={report.profile}
                  type="button"
                  role="tab"
                  aria-selected={report.profile === selectedReport.profile}
                  className={`profile-tab${
                    report.profile === selectedReport.profile ? ' is-active' : ''
                  }`}
                  onClick={() => {
                    setSelectedProfile(report.profile);
                    setSearch('');
                  }}
                >
                  {report.profile}
                </button>
              ))}
            </div>
            {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
            <section className="table-scroll" aria-label="Profile comparison summary" tabIndex={0}>
              <table className="shortlist-table compact-table">
                <caption className="sr-only">Profile comparison summary</caption>
                <thead>
                  <tr>
                    <th scope="col">Profile</th>
                    <th scope="col" className="num">CAGR</th>
                    <th scope="col" className="num">Total return</th>
                    <th scope="col" className="num">Max drawdown</th>
                    <th scope="col" className="num">Recovery sessions</th>
                    <th scope="col" className="num">Win rate</th>
                    <th scope="col" className="num">Profit factor</th>
                    <th scope="col" className="num">Sharpe</th>
                    <th scope="col" className="num">Sortino</th>
                    <th scope="col" className="num">Calmar</th>
                  </tr>
                </thead>
                <tbody>
                  {reports.map((report) => (
                    <tr key={report.profile}>
                      <td>
                        <strong>{report.profile}</strong>
                        <span className="subline">{report.report_id}</span>
                      </td>
                      <td className="num">
                        <MetricValue kind="signed-percent" value={report.metrics.cagr_pct} />
                      </td>
                      <td className="num">
                        <MetricValue kind="signed-percent" value={report.metrics.total_return_pct} />
                      </td>
                      <td className="num">
                        <MetricValue kind="signed-percent" value={report.metrics.max_drawdown_pct} />
                      </td>
                      <td className="num">
                        <MetricValue kind="count" value={report.metrics.drawdown_peak_to_recovery_sessions} />
                      </td>
                      <td className="num">
                        <MetricValue kind="percent" value={report.metrics.win_rate_pct} />
                      </td>
                      <td className="num">
                        <MetricValue kind="ratio" value={report.metrics.profit_factor} />
                      </td>
                      <td className="num">
                        <MetricValue kind="ratio" value={report.metrics.sharpe_ratio} />
                      </td>
                      <td className="num">
                        <MetricValue kind="ratio" value={report.metrics.sortino_ratio} />
                      </td>
                      <td className="num">
                        <MetricValue kind="ratio" value={report.metrics.calmar_ratio} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          </section>

          <section className="workspace-section" aria-label="Selected profile report">
            <div className="group-heading">
              <div>
                <h2>{selectedReport.profile} report</h2>
                <p>
                  Selected immutable canonical `backtest-performance@v1` report for{' '}
                  {selectedReport.report_id}.
                </p>
              </div>
              <span className="group-count">{selectedReport.status}</span>
            </div>

            <section className="workspace-section" aria-label="Report provenance">
              <div className="group-heading">
                <div>
                  <h2>Report provenance</h2>
                  <p>
                    Bound engine/profile labels, input fingerprints, calendar,
                    sessions, capital and cost assumptions.
                  </p>
                </div>
              </div>
              <DefinitionGrid entries={metadataEntries} />
            </section>

            <section className="shortlist-group" aria-label="Canonical performance metrics">
              <div className="group-heading">
                <div>
                  <h2>Canonical performance metrics</h2>
                  <p>
                    Engine-owned metrics only. Null values remain explicitly unavailable
                    with their machine-readable reason and are never rendered as zero.
                  </p>
                </div>
                <span className="group-count">
                  {selectedReport.metrics.partial_period === true
                    ? 'Partial period'
                    : selectedReport.metrics.partial_period === false
                      ? 'Complete period'
                      : `Period unavailable (${unavailableReason(selectedReport, 'partial_period')})`}
                </span>
              </div>
              {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
              <section className="table-scroll" aria-label="Canonical performance metrics table" tabIndex={0}>
                <table className="shortlist-table compact-table">
                  <caption className="sr-only">Canonical performance metrics</caption>
                  <thead>
                    <tr>
                      <th scope="col">Metric</th>
                      <th scope="col" className="num">
                        Value
                      </th>
                      <th scope="col">Unavailable reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row) => (
                      <tr key={row.key}>
                        <th scope="row">{row.label}</th>
                        <td className="num">
                          <MetricValue kind={row.kind} value={row.value} reason={row.reason} />
                        </td>
                        <td>{row.value === null ? row.reason ?? 'NOT_AVAILABLE' : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            </section>

            <section className="shortlist-group" aria-label="Monthly drawdowns">
              <div className="group-heading">
                <div>
                  <h2>Monthly drawdowns</h2>
                  <p>
                    Engine-owned monthly peak-to-trough and end-of-month drawdown table;
                    values are never recalculated in the browser.
                  </p>
                </div>
                <span className="group-count">
                  {selectedReport.monthly_drawdowns.length} months
                </span>
              </div>
              {selectedReport.monthly_drawdowns.length === 0 ? (
                <p className="empty-note">No monthly drawdowns retained.</p>
              ) : (
                // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                <section className="table-scroll" aria-label="Monthly drawdowns table" tabIndex={0}>
                  <table className="shortlist-table compact-table">
                    <caption className="sr-only">Monthly drawdowns</caption>
                    <thead>
                      <tr>
                        <th scope="col">Month</th>
                        <th scope="col">Peak date</th>
                        <th scope="col">Trough date</th>
                        <th scope="col">Recovery date</th>
                        <th scope="col" className="num">
                          Peak-to-trough
                        </th>
                        <th scope="col" className="num">
                          End of month
                        </th>
                        <th scope="col" className="num">
                          Sessions
                        </th>
                        <th scope="col">Period</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedReport.monthly_drawdowns.map((row) => (
                        <tr key={row.month}>
                          <td>{row.month}</td>
                          <td>
                            {row.peak_date ?? <Missing label="Peak date unavailable" />}
                          </td>
                          <td>
                            {row.trough_date ?? <Missing label="Trough date unavailable" />}
                          </td>
                          <td>
                            {row.recovery_date ?? (
                              <Missing label="Recovery date unavailable" />
                            )}
                          </td>
                          <td className="num">
                            <span className={`metric-${valueTone(row.peak_to_trough_drawdown_pct)}`}>
                              {formatPercent(row.peak_to_trough_drawdown_pct)}
                            </span>
                          </td>
                          <td className="num">
                            <span className={`metric-${valueTone(row.end_of_month_drawdown_pct)}`}>
                              {formatPercent(row.end_of_month_drawdown_pct)}
                            </span>
                          </td>
                          <td className="num">{row.evaluated_sessions}</td>
                          <td>
                            {row.partial ? (
                              <StatusPill tone="pending">Partial</StatusPill>
                            ) : (
                              <StatusPill tone="pass">Complete</StatusPill>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </section>
              )}
            </section>

            <section
              className="shortlist-group"
              aria-label="Equity and drawdown charts"
            >
              <div className="group-heading">
                <div>
                  <h2>Equity and drawdown</h2>
                  <p>
                    Charts visualize the engine-owned canonical series only;
                    accessible data tables are included below each chart.
                  </p>
                </div>
                <span className="group-count">{equityPoints.length} points</span>
              </div>
              <div className="chart-grid">
                <LineChart
                  title="Equity curve (₹)"
                  points={equityPoints}
                  valueKey="equity_inr"
                  formatValue={(value) => formatInr(value)}
                />
                <LineChart
                  title="Drawdown (%)"
                  points={equityPoints}
                  valueKey="drawdown_percent"
                  formatValue={(value) => formatPercent(value)}
                />
              </div>
            </section>

            <section className="workspace-split">
              <section className="shortlist-group" aria-label="Monthly returns">
                <div className="group-heading">
                  <h2>Monthly returns</h2>
                  <span className="group-count">{monthlyReturns.length} rows</span>
                </div>
                {monthlyReturns.length === 0 ? (
                  <p className="empty-note">No monthly returns retained.</p>
                ) : (
                  // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                  <section className="table-scroll" aria-label="Monthly returns table" tabIndex={0}>
                    <table className="shortlist-table compact-table">
                      <thead>
                        <tr>
                          <th scope="col">Month</th>
                          <th scope="col">Start</th>
                          <th scope="col">End</th>
                          <th scope="col" className="num">
                            Sessions
                          </th>
                          <th scope="col" className="num">
                            Return
                          </th>
                          <th scope="col">Period status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {monthlyReturns.map((row) => (
                          <tr key={row.period}>
                            <td>{row.period}</td>
                            <td>{row.start_date}</td>
                            <td>{row.end_date}</td>
                            <td className="num">{row.sessions}</td>
                            <td className="num">
                              <span className={`metric-${valueTone(row.return_pct)}`}>
                                {formatPercent(row.return_pct, true)}
                              </span>
                            </td>
                            <td>
                              {row.partial_period ? (
                                <StatusPill tone="pending">Partial</StatusPill>
                              ) : (
                                <StatusPill tone="pass">Complete</StatusPill>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </section>
                )}
              </section>
              <section className="shortlist-group" aria-label="Annual returns">
                <div className="group-heading">
                  <h2>Annual returns</h2>
                  <span className="group-count">{annualReturns.length} rows</span>
                </div>
                {annualReturns.length === 0 ? (
                  <p className="empty-note">No annual returns retained.</p>
                ) : (
                  // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                  <section className="table-scroll" aria-label="Annual returns table" tabIndex={0}>
                    <table className="shortlist-table compact-table">
                      <thead>
                        <tr>
                          <th scope="col">Year</th>
                          <th scope="col">Start</th>
                          <th scope="col">End</th>
                          <th scope="col" className="num">
                            Sessions
                          </th>
                          <th scope="col" className="num">
                            Return
                          </th>
                          <th scope="col">Period status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {annualReturns.map((row) => (
                          <tr key={row.period}>
                            <td>{row.period}</td>
                            <td>{row.start_date}</td>
                            <td>{row.end_date}</td>
                            <td className="num">{row.sessions}</td>
                            <td className="num">
                              <span className={`metric-${valueTone(row.return_pct)}`}>
                                {formatPercent(row.return_pct, true)}
                              </span>
                            </td>
                            <td>
                              {row.partial_period ? (
                                <StatusPill tone="pending">Partial</StatusPill>
                              ) : (
                                <StatusPill tone="pass">Complete</StatusPill>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </section>
                )}
              </section>
            </section>

            <section className="shortlist-group" aria-label="Regime breakdown">
              <div className="group-heading">
                <h2>Regime breakdown</h2>
                <span className="group-count">
                  {selectedReport.regime_breakdown.length} regimes
                </span>
              </div>
              {selectedReport.regime_breakdown.length === 0 ? (
                <p className="empty-note">No regime breakdown retained.</p>
              ) : (
                // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                <section className="table-scroll" aria-label="Regime breakdown table" tabIndex={0}>
                  <table className="shortlist-table compact-table">
                    <thead>
                      <tr>
                        <th scope="col">Regime</th>
                        <th scope="col" className="num">
                          Sessions
                        </th>
                        <th scope="col" className="num">
                          Net return
                        </th>
                        <th scope="col" className="num">
                          Trades
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedReport.regime_breakdown.map((row) => (
                        <tr key={row.regime}>
                          <td>{row.regime}</td>
                          <td className="num">
                            {formatCount(row.sessions) ?? row.sessions}
                          </td>
                          <td className="num">
                            {row.net_return_percent !== null ? (
                              <span className={`metric-${valueTone(row.net_return_percent)}`}>
                                {formatPercent(row.net_return_percent, true)}
                              </span>
                            ) : (
                              <Missing label="Return unavailable" />
                            )}
                          </td>
                          <td className="num">{formatCount(row.trades) ?? row.trades}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </section>
              )}
            </section>

            <section className="shortlist-group" aria-label="Trade ledger">
              <div className="group-heading">
                <div>
                  <h2>Trade ledger</h2>
                  <p>
                    Closed trades for {selectedReport.profile} in retained order. Search
                    filters rows without renumbering or recalculating values.
                  </p>
                </div>
                <span className="group-count">
                  {selectedReport.trades.length} closed trade
                  {selectedReport.trades.length === 1 ? '' : 's'}
                </span>
              </div>
              <div className="field ledger-search">
                <label htmlFor="trade-search">Search trade ledger</label>
                <input
                  id="trade-search"
                  type="search"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Symbol, date, reason or trade ID"
                />
              </div>
              {selectedReport.trades.length === 0 ? (
                <p className="empty-note">No closed trades retained in this report.</p>
              ) : filteredTrades.length === 0 ? (
                <p className="empty-note">No trades match the current search.</p>
              ) : (
                <>
                  <p className="subline">
                    Showing {filteredTrades.length} of {selectedReport.trades.length} trades
                  </p>
                  {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
                  <section className="table-scroll" aria-label="Trade ledger table" tabIndex={0}>
                    <table className="shortlist-table trades-table">
                      <caption className="sr-only">Closed trade ledger</caption>
                      <thead>
                        <tr>
                          <th scope="col">Trade / symbol</th>
                          <th scope="col">Entry / exit</th>
                          <th scope="col" className="num">
                            Entry price (₹)
                          </th>
                          <th scope="col" className="num">
                            Exit price (₹)
                          </th>
                          <th scope="col" className="num">
                            Qty
                          </th>
                          <th scope="col" className="num">
                            Fees (₹)
                          </th>
                          <th scope="col" className="num">
                            Net P&amp;L (₹)
                          </th>
                          <th scope="col" className="num">
                            Holding days
                          </th>
                          <th scope="col">Entry / exit reason</th>
                        </tr>
                      </thead>
                      <tbody>
                        {filteredTrades.map((trade) => (
                          <tr key={trade.trade_id}>
                            <td>
                              <strong>{trade.symbol}</strong>
                              <span className="subline">{trade.trade_id}</span>
                              <span className="subline">
                                {trade.position_id} · fills {trade.entry_fill_ref} /{' '}
                                {trade.exit_fill_ref}
                              </span>
                            </td>
                            <td>
                              {trade.entry_date}
                              <span className="subline">{trade.exit_date}</span>
                            </td>
                            <td className="num">
                              {formatInr(trade.entry_price_inr) ?? <Missing />}
                            </td>
                            <td className="num">
                              {formatInr(trade.exit_price_inr) ?? <Missing />}
                            </td>
                            <td className="num">
                              {formatCount(trade.quantity) ?? trade.quantity}
                            </td>
                            <td className="num">
                              {formatInr(trade.fees_inr) ?? <Missing />}
                            </td>
                            <td className="num">
                              <span className={`metric-${valueTone(trade.net_pnl_inr)}`}>
                                {formatInr(trade.net_pnl_inr)}
                                <span className="subline">
                                  {trade.net_pnl_inr > 0
                                    ? 'Gain'
                                    : trade.net_pnl_inr < 0
                                      ? 'Loss'
                                      : 'Flat'}
                                </span>
                              </span>
                            </td>
                            <td className="num">
                              {formatCount(trade.holding_days) ?? trade.holding_days}
                            </td>
                            <td>
                              {trade.entry_reason}
                              <span className="subline">{trade.exit_reason}</span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </section>
                </>
              )}
            </section>

            <section className="workspace-split">
              <div className="shortlist-group" aria-label="Open positions">
                <div className="group-heading">
                  <h2>Open positions</h2>
                  <span className="group-count">
                    {selectedReport.open_positions.length} rows
                  </span>
                </div>
                {selectedReport.open_positions.length === 0 ? (
                  <p className="empty-note">No open positions retained.</p>
                ) : (
                  // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                  <section className="table-scroll" aria-label="Open positions table" tabIndex={0}>
                    <table className="shortlist-table compact-table">
                      <thead>
                        <tr>
                          <th scope="col">Symbol</th>
                          <th scope="col" className="num">
                            Qty
                          </th>
                          <th scope="col" className="num">
                            Entry price (₹)
                          </th>
                          <th scope="col" className="num">
                            Market price (₹)
                          </th>
                          <th scope="col" className="num">
                            Unrealized P&amp;L (₹)
                          </th>
                          <th scope="col" className="num">
                            Days
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {selectedReport.open_positions.map((position) => (
                          <tr key={position.symbol}>
                            <td>
                              <strong>{position.symbol}</strong>
                              <span className="subline">
                                {position.entry_date} · {position.entry_reason}
                              </span>
                            </td>
                            <td className="num">
                              {formatCount(position.quantity) ?? position.quantity}
                            </td>
                            <td className="num">
                              {formatInr(position.entry_price_inr) ?? (
                                <Missing label="Entry price unavailable" />
                              )}
                            </td>
                            <td className="num">
                              {formatInr(position.market_price_inr) ?? (
                                <Missing label="Market price unavailable" />
                              )}
                            </td>
                            <td className="num">
                              {position.unrealized_pnl_inr !== null ? (
                                <span
                                  className={`metric-${valueTone(position.unrealized_pnl_inr)}`}
                                >
                                  {formatInr(position.unrealized_pnl_inr)}
                                </span>
                              ) : (
                                <Missing label="Unrealized P&L unavailable" />
                              )}
                            </td>
                            <td className="num">{position.holding_days}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </section>
                )}
              </div>
              <div className="shortlist-group" aria-label="Unfilled signals">
                <div className="group-heading">
                  <h2>Unfilled signals</h2>
                  <span className="group-count">
                    {selectedReport.unfilled_signals.length} rows
                  </span>
                </div>
                {selectedReport.unfilled_signals.length === 0 ? (
                  <p className="empty-note">No unfilled signals retained.</p>
                ) : (
                  // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                  <section className="table-scroll" aria-label="Unfilled signals table" tabIndex={0}>
                    <table className="shortlist-table compact-table">
                      <thead>
                        <tr>
                          <th scope="col">Signal</th>
                          <th scope="col">Date</th>
                          <th scope="col">Reason</th>
                        </tr>
                      </thead>
                      <tbody>
                        {selectedReport.unfilled_signals.map((signal) => (
                          <tr key={signal.signal_id}>
                            <td>
                              <strong>{signal.symbol}</strong>
                              <span className="subline">{signal.signal_id}</span>
                            </td>
                            <td>{signal.signal_date}</td>
                            <td>{signal.reason}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </section>
                )}
              </div>
            </section>

            <p className="snapshot-note" role="note">
              {selectedReport.disclosure}
            </p>
          </section>
        </main>
      </div>
    </>
  );
}
