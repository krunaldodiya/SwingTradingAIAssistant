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
  type BacktestReport,
  type BaseProps,
  type JobRecord,
} from '../lib';

type BacktestDetailProps = BaseProps & {
  job: JobRecord | null;
  report: BacktestReport | null;
  reportReason: string | null;
};

type CancelResponse = {
  status: string;
  job: JobRecord;
};

function pair(value: string | null | undefined): string | null {
  const formatted = formatTimestampPair(value);
  if (!formatted.ist) {
    return null;
  }
  return formatted.utc ? `${formatted.ist} · ${formatted.utc}` : formatted.ist;
}

function MetricValue({
  kind,
  value,
}: {
  kind: 'signed-percent' | 'percent' | 'inr' | 'ratio' | 'count' | 'days';
  value: number | null;
}) {
  if (value === null) {
    return <Missing label="Metric unavailable" />;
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

export default function BacktestDetail() {
  const { props } = usePage<BacktestDetailProps>();
  const { job: initialJob, report, reportReason, ...base } = props;
  const [job, setJob] = useState<JobRecord | null>(initialJob);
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

  const canCancel =
    (job.status === 'QUEUED' || job.status === 'RUNNING') && !job.cancel_requested;
  const needle = search.trim().toLowerCase();
  const filteredTrades = report
    ? report.trades.filter((trade) => {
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
      })
    : [];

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

  const metadataEntries: Array<[string, unknown]> = report
    ? [
        ['Report ID', report.report_id],
        ['Classification', report.classification],
        ['Fixture mode', report.research_label],
        ['Profile', `${report.profile} · ${report.profile_version}`],
        ['Generated', pair(report.generated_at)],
        ['Engine revision', report.engine_revision],
        ['Supported history', report.supported_history],
        ['Calendar', report.calendar],
        ['Actual sessions', report.actual_sessions],
        ['Indicator warm-up sessions', report.indicator_warmup_sessions],
        ['Starting cash', formatInr(report.starting_cash_inr)],
        ['Cost', `${report.cost_bps} bps`],
        ['Accounting policy', report.accounting_policy],
        [
          'Input fingerprints',
          report.input_fingerprints.map((item) => `${item.name}: ${item.sha256}`),
        ],
      ]
    : [];

  const metricRows: Array<{
    label: string;
    value: number | null;
    kind: 'signed-percent' | 'percent' | 'inr' | 'ratio' | 'count' | 'days';
  }> = report
    ? [
        { label: 'Net return', value: report.metrics.net_return_percent, kind: 'signed-percent' },
        { label: 'CAGR', value: report.metrics.cagr_percent, kind: 'signed-percent' },
        { label: 'Win rate', value: report.metrics.win_rate_percent, kind: 'percent' },
        { label: 'Trade count', value: report.metrics.trade_count, kind: 'count' },
        { label: 'Winning trades', value: report.metrics.winning_trades, kind: 'count' },
        { label: 'Losing trades', value: report.metrics.losing_trades, kind: 'count' },
        { label: 'Profit factor', value: report.metrics.profit_factor, kind: 'ratio' },
        { label: 'Max winning streak', value: report.metrics.max_winning_streak, kind: 'count' },
        { label: 'Max losing streak', value: report.metrics.max_losing_streak, kind: 'count' },
        { label: 'Max drawdown', value: report.metrics.max_drawdown_percent, kind: 'signed-percent' },
        { label: 'Recovery time', value: report.metrics.recovery_days, kind: 'days' },
        { label: 'Fees', value: report.metrics.fees_inr, kind: 'inr' },
        { label: 'Turnover', value: report.metrics.turnover_inr, kind: 'inr' },
        { label: 'Invested capital', value: report.metrics.invested_capital_inr, kind: 'inr' },
        { label: 'Benchmark return', value: report.metrics.benchmark_return_percent, kind: 'signed-percent' },
      ]
    : [];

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
          kicker="Immutable evaluation report · sandboxed fixture"
          active="backtests"
          base={base}
          subtitle="Retained sandboxed fixture replay with explicit execution mode, bounded request parameters, headline metrics, charts, period returns, regime breakdown and formula-safe trade ledger export. No live engine, provider or broker call occurs."
        />
        <main className="workspace-main" id="backtest-main" tabIndex={-1}>
          <div className="detail-topbar">
            <BackLink href="/backtests/">Return to backtests</BackLink>
            <div className="inline-actions">
              <Link href={`/backtests/${job.id}/`} className="button button-quiet">
                Refresh status
              </Link>
              {report ? (
                <a
                  href={`/exports/backtest/${job.id}/`}
                  className="button button-quiet"
                >
                  Export trades CSV
                </a>
              ) : null}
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

          {report ? (
            <>
              <p className="fixture-banner" role="note">
                SANDBOXED_FIXTURE_REPLAY · {report.classification} — this report is a
                retained synthetic fixture replay, not live engine execution and not
                combined with paper or walk-forward results.
              </p>
              <div className="detail-topbar">
                <span className="subline data-provenance">
                  Immutable job report · job {job.id} · status{' '}
                  <StatusPill tone={jobStatusTone(job.status)}>{job.status}</StatusPill>
                </span>
                <span className="mode-badge">SANDBOXED_FIXTURE</span>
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

              <section className="shortlist-group" aria-label="Headline metrics">
                <div className="group-heading">
                  <div>
                    <h2>Headline metrics</h2>
                    <p>
                      Missing metrics remain explicitly unavailable and are never
                      rendered as zero.
                    </p>
                  </div>
                  <span className="group-count">Reported values only</span>
                </div>
                <dl className="metric-ledger">
                  {metricRows.map((metric) => (
                    <div key={metric.label}>
                      <dt>{metric.label}</dt>
                      <dd>
                        <MetricValue kind={metric.kind} value={metric.value} />
                      </dd>
                    </div>
                  ))}
                </dl>
              </section>

              <section className="shortlist-group" aria-label="Equity and drawdown charts">
                <div className="group-heading">
                  <div>
                    <h2>Equity and drawdown</h2>
                    <p>
                      Charts visualize retained report series only; accessible data
                      tables are included below each chart.
                    </p>
                  </div>
                  <span className="group-count">{report.equity_curve.length} points</span>
                </div>
                <div className="chart-grid">
                  <LineChart
                    title="Equity curve (₹)"
                    points={report.equity_curve}
                    valueKey="equity_inr"
                    formatValue={(value) => formatInr(value)}
                  />
                  <LineChart
                    title="Drawdown (%)"
                    points={report.equity_curve}
                    valueKey="drawdown_percent"
                    formatValue={(value) => formatPercent(value)}
                  />
                </div>
              </section>

              <section className="workspace-split">
                <section className="shortlist-group" aria-label="Monthly returns">
                  <div className="group-heading">
                    <h2>Monthly returns</h2>
                    <span className="group-count">{report.monthly_returns.length} rows</span>
                  </div>
                  {report.monthly_returns.length === 0 ? (
                    <p className="empty-note">No monthly returns retained.</p>
                  ) : (
                    // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                    <section className="table-scroll" aria-label="Monthly returns table" tabIndex={0}>
                      <table className="shortlist-table compact-table">
                        <thead>
                          <tr>
                            <th scope="col">Month</th>
                            <th scope="col" className="num">
                              Return
                            </th>
                            <th scope="col">Period status</th>
                          </tr>
                        </thead>
                        <tbody>
                          {report.monthly_returns.map((row) => (
                            <tr key={row.period}>
                              <td>{row.period}</td>
                              <td className="num">
                                {row.return_percent !== null ? (
                                  <span className={`metric-${valueTone(row.return_percent)}`}>
                                    {formatPercent(row.return_percent, true)}
                                  </span>
                                ) : (
                                  <Missing label="Return unavailable" />
                                )}
                              </td>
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
                <section className="shortlist-group" aria-label="Annual returns">
                  <div className="group-heading">
                    <h2>Annual returns</h2>
                    <span className="group-count">{report.annual_returns.length} rows</span>
                  </div>
                  {report.annual_returns.length === 0 ? (
                    <p className="empty-note">No annual returns retained.</p>
                  ) : (
                    // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                    <section className="table-scroll" aria-label="Annual returns table" tabIndex={0}>
                      <table className="shortlist-table compact-table">
                        <thead>
                          <tr>
                            <th scope="col">Year</th>
                            <th scope="col" className="num">
                              Return
                            </th>
                            <th scope="col">Period status</th>
                          </tr>
                        </thead>
                        <tbody>
                          {report.annual_returns.map((row) => (
                            <tr key={row.period}>
                              <td>{row.period}</td>
                              <td className="num">
                                {row.return_percent !== null ? (
                                  <span className={`metric-${valueTone(row.return_percent)}`}>
                                    {formatPercent(row.return_percent, true)}
                                  </span>
                                ) : (
                                  <Missing label="Return unavailable" />
                                )}
                              </td>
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
              </section>

              <section className="shortlist-group" aria-label="Regime breakdown">
                <div className="group-heading">
                  <h2>Regime breakdown</h2>
                  <span className="group-count">{report.regime_breakdown.length} regimes</span>
                </div>
                {report.regime_breakdown.length === 0 ? (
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
                        {report.regime_breakdown.map((row) => (
                          <tr key={row.regime}>
                            <td>{row.regime}</td>
                            <td className="num">{formatCount(row.sessions) ?? row.sessions}</td>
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
                      Closed trades in retained order. Search filters rows without
                      renumbering or recalculating values.
                    </p>
                  </div>
                  <span className="group-count">
                    {report.trades.length} closed trade{report.trades.length === 1 ? '' : 's'}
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
                {report.trades.length === 0 ? (
                  <p className="empty-note">No closed trades retained in this report.</p>
                ) : filteredTrades.length === 0 ? (
                  <p className="empty-note">No trades match the current search.</p>
                ) : (
                  <>
                    <p className="subline">
                      Showing {filteredTrades.length} of {report.trades.length} trades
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
                                  {trade.position_id} · fills {trade.entry_fill_ref} / {trade.exit_fill_ref}
                                </span>
                              </td>
                              <td>
                                {trade.entry_date}
                                <span className="subline">{trade.exit_date}</span>
                              </td>
                              <td className="num">{formatInr(trade.entry_price_inr) ?? <Missing />}</td>
                              <td className="num">{formatInr(trade.exit_price_inr) ?? <Missing />}</td>
                              <td className="num">{formatCount(trade.quantity) ?? trade.quantity}</td>
                              <td className="num">{formatInr(trade.fees_inr) ?? <Missing />}</td>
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
                    <span className="group-count">{report.open_positions.length} rows</span>
                  </div>
                  {report.open_positions.length === 0 ? (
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
                          {report.open_positions.map((position) => (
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
                    <span className="group-count">{report.unfilled_signals.length} rows</span>
                  </div>
                  {report.unfilled_signals.length === 0 ? (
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
                          {report.unfilled_signals.map((signal) => (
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
                {report.disclosure}
              </p>
            </>
          ) : (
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
                      ? 'The job completed but its stored immutable report could not be validated; no partial or stale report is shown.'
                      : 'The report becomes available after the internal worker completes this sandboxed fixture job. Refresh status to re-open the job.'}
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
          )}
        </main>
      </div>
    </>
  );
}
