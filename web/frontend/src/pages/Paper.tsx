import { usePage } from '@inertiajs/react';
import {
  DefinitionGrid,
  IdentityRail,
  Missing,
  PageHead,
  StatusPill,
  WorkspaceMasthead,
} from '../components';
import {
  formatCount,
  formatPercent,
  formatTimestampPair,
  valueTone,
  type BaseProps,
  type PaperReport,
  type ReportResult,
} from '../lib';

type PaperProps = BaseProps & {
  paper: ReportResult<PaperReport>;
};

function timestampLabel(value: string | null | undefined): string | null {
  const pair = formatTimestampPair(value);
  if (!pair.ist) {
    return null;
  }
  return pair.utc ? `${pair.ist} · ${pair.utc}` : pair.ist;
}

function PaperMetric({
  value,
  kind,
}: {
  value: number | null;
  kind: 'signed-percent' | 'count';
}) {
  if (value === null) {
    return <Missing label="Metric unavailable" />;
  }
  if (kind === 'count') {
    return <span>{formatCount(value) ?? value}</span>;
  }
  return (
    <span className={`metric-${valueTone(value)}`}>
      {formatPercent(value, true)}
      <span className="subline">
        {value > 0 ? 'Gain' : value < 0 ? 'Loss' : 'Flat'}
      </span>
    </span>
  );
}

export default function Paper() {
  const { props } = usePage<PaperProps>();
  const { paper: result, ...base } = props;
  const report = result.report;

  return (
    <>
      <PageHead title="Paper reports" />
      <IdentityRail />
      <a className="skip-link" href="#paper-main">
        Skip to paper reports
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title="Paper reports"
          kicker="Shadow tracking · separate from backtests"
          active="paper"
          base={base}
          subtitle="Shadow-tracker profiles are displayed separately from backtests and walk-forward reports. They are not live account results, are never blended with backtest returns, and no profile is promoted from this UI."
        />
        <main className="workspace-main" id="paper-main" tabIndex={-1}>
          <section className="paper-separation" aria-label="Paper separation notice">
            <div className="group-heading">
              <div>
                <p className="eyebrow">Separate report family</p>
                <h2>Paper / shadow observation only</h2>
                <p>
                  Paper observations remain distinct from backtest and walk-forward
                  reports. Promotion is disabled in this browser; no order, GTT or
                  live execution capability is present.
                </p>
              </div>
              <div className="inline-actions">
                <StatusPill tone="pending">SEPARATE FROM BACKTEST</StatusPill>
                <StatusPill tone="other">PROMOTION: NONE</StatusPill>
              </div>
            </div>
          </section>

          {result.status !== 'AVAILABLE' || !report ? (
            <section className="snapshot-state" aria-labelledby="paper-unavailable">
              <div className="group-heading">
                <div>
                  <h2 id="paper-unavailable">Paper report unavailable</h2>
                  <p>
                    The retained paper snapshot could not be validated. No shadow
                    metrics are displayed and no live account was queried.
                  </p>
                </div>
                <StatusPill tone="fail">UNAVAILABLE</StatusPill>
              </div>
              <p className="empty-note">
                Reason code:{' '}
                <code data-testid="paper-reason">
                  {result.reason ?? 'NO_RETAINED_PAPER_REPORT'}
                </code>
              </p>
            </section>
          ) : (
            <>
              <div className="detail-topbar">
                <span className="subline data-provenance">
                  Shadow paper snapshot · {report.classification} · as of{' '}
                  {timestampLabel(report.as_of) ?? report.as_of}
                </span>
                <a href="/api/paper" className="text-link">
                  Paper JSON
                </a>
              </div>
              {report.classification === 'SANITIZED_SYNTHETIC_FIXTURE' ? (
                <p className="fixture-banner" role="note">
                  Sanitized synthetic paper fixture for interface verification — not
                  live paper-account evidence, not a backtest and not investment advice.
                </p>
              ) : null}

              <section className="workspace-section" aria-label="Paper report metadata">
                <div className="group-heading">
                  <div>
                    <h2>Shadow report metadata</h2>
                    <p>
                      Profile promotion remains none; paper results are never combined
                      with backtest or walk-forward metrics.
                    </p>
                  </div>
                  <StatusPill tone="fail">PROMOTION: {report.promotion_status}</StatusPill>
                </div>
                <DefinitionGrid
                  entries={[
                    ['Report ID', report.report_id],
                    ['Generated', timestampLabel(report.generated_at)],
                    ['As of', timestampLabel(report.as_of)],
                    ['Promotion status', report.promotion_status],
                    ['Classification', report.classification],
                  ]}
                />
              </section>

              <section className="shortlist-group" aria-label="Shadow tracker profiles">
                <div className="group-heading">
                  <div>
                    <h2>Shadow-tracker profiles</h2>
                    <p>
                      Separate paper observations per profile; missing metrics stay
                      explicitly unavailable and are never zero-filled.
                    </p>
                  </div>
                  <span className="group-count">
                    {report.profiles.length} profile{report.profiles.length === 1 ? '' : 's'}
                  </span>
                </div>
                {report.profiles.length === 0 ? (
                  <p className="empty-note">No paper profiles retained.</p>
                ) : (
                  // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                  <section className="table-scroll" aria-label="Paper shadow tracker table" tabIndex={0}>
                    <table className="shortlist-table paper-table">
                      <caption className="sr-only">Shadow-tracker paper profiles</caption>
                      <thead>
                        <tr>
                          <th scope="col">Profile</th>
                          <th scope="col">Status / promotion</th>
                          <th scope="col" className="num">
                            Sessions
                          </th>
                          <th scope="col">Last observation</th>
                          <th scope="col" className="num">
                            Net return
                          </th>
                          <th scope="col" className="num">
                            CAGR
                          </th>
                          <th scope="col" className="num">
                            Max drawdown
                          </th>
                          <th scope="col" className="num">
                            Trades
                          </th>
                          <th scope="col" className="num">
                            Open positions
                          </th>
                          <th scope="col">Notes</th>
                        </tr>
                      </thead>
                      <tbody>
                        {report.profiles.map((profile) => (
                          <tr key={profile.profile}>
                            <td>
                              <strong>{profile.profile}</strong>
                              <span className="subline">{profile.profile_version}</span>
                            </td>
                            <td>
                              <StatusPill tone="pending">{profile.status}</StatusPill>
                              <span className="subline">Promotion: {profile.promotion}</span>
                            </td>
                            <td className="num">
                              {formatCount(profile.sessions) ?? <Missing />}
                            </td>
                            <td>
                              {profile.last_observation_at
                                ? timestampLabel(profile.last_observation_at)
                                : <Missing label="Observation unavailable" />}
                            </td>
                            <td className="num">
                              <PaperMetric
                                kind="signed-percent"
                                value={profile.metrics.net_return_percent}
                              />
                            </td>
                            <td className="num">
                              <PaperMetric
                                kind="signed-percent"
                                value={profile.metrics.cagr_percent}
                              />
                            </td>
                            <td className="num">
                              <PaperMetric
                                kind="signed-percent"
                                value={profile.metrics.max_drawdown_percent}
                              />
                            </td>
                            <td className="num">
                              <PaperMetric kind="count" value={profile.metrics.trade_count} />
                            </td>
                            <td className="num">
                              <PaperMetric kind="count" value={profile.metrics.open_positions} />
                            </td>
                            <td>{profile.notes}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </section>
                )}
              </section>

              <p className="snapshot-note" role="note">
                {report.disclosure}
              </p>
            </>
          )}
        </main>
      </div>
    </>
  );
}
