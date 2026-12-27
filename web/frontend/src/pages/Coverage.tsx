import { Link, usePage } from '@inertiajs/react';
import {
  CoverageMonthTable,
  DefinitionGrid,
  FailureNotice,
  IdentityRail,
  PageHead,
  StatusPill,
  WorkspaceMasthead,
  stateTone,
} from '../components';
import {
  formatCount,
  formatSessionDate,
  type BaseProps,
  type CoverageReport,
  type SnapshotResult,
} from '../lib';

type CoverageProps = BaseProps & {
  coverage: SnapshotResult<CoverageReport>;
};

export default function Coverage() {
  const { props } = usePage<CoverageProps>();
  const { coverage, ...base } = props;
  const report = coverage.report;
  const payload = report?.payload ?? null;
  const exceptions = payload
    ? payload.missing_count +
      payload.insufficient_count +
      payload.stale_count +
      payload.corrupt_count +
      payload.schedule_unproven_count
    : null;

  return (
    <>
      <PageHead title="Coverage" />
      <IdentityRail />
      <a className="skip-link" href="#coverage-main">
        Skip to coverage
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title="Coverage"
          kicker="Retained coverage evidence"
          active="coverage"
          base={base}
          subtitle="Month-by-month retained coverage evidence from one read-only snapshot. Missing months stay explicit and are never filled from a newer file or with zeros."
        />
        <main className="workspace-main" id="coverage-main" tabIndex={-1}>
          {coverage.status !== 'AVAILABLE' || !report ? (
            <section className="snapshot-state" aria-labelledby="coverage-unavailable">
              <div className="group-heading">
                <div>
                  <h2 id="coverage-unavailable">Coverage snapshot unavailable</h2>
                  <p>
                    The retained coverage snapshot could not be validated, so no
                    coverage values are displayed and no provider request was made.
                  </p>
                </div>
                <StatusPill tone="fail">UNAVAILABLE</StatusPill>
              </div>
              <p className="empty-note">
                Reason code:{' '}
                <code data-testid="coverage-reason">
                  {coverage.reason ?? 'NO_RETAINED_COVERAGE'}
                </code>
              </p>
            </section>
          ) : (
            <>
              <div className="detail-topbar">
                <span className="subline data-provenance">
                  Read-only JSON snapshot · {report.contract_version} report envelope
                </span>
                <div className="inline-actions">
                  <Link href="/query/" className="text-link">
                    Open retained query
                  </Link>
                  <a href="/api/coverage" className="text-link">
                    Coverage JSON
                  </a>
                </div>
              </div>

              {report.failure ? (
                <FailureNotice status={report.status} failure={report.failure} />
              ) : null}
              {payload?.overall_state === 'PROVISIONAL' ? (
                <p className="snapshot-note" role="note">
                  This snapshot includes provisional month evidence. Provisional
                  months are not closed-month verified.
                </p>
              ) : null}

              {payload ? (
                <>
                  <section className="workspace-summary-strip" aria-label="Coverage summary">
                    <div>
                      <span className="timestamp-label">Planned months</span>
                      <strong>{displayCount(payload.planned_count)}</strong>
                    </div>
                    <div>
                      <span className="timestamp-label">Verified</span>
                      <strong>{displayCount(payload.verified_count)}</strong>
                    </div>
                    <div>
                      <span className="timestamp-label">Provisional</span>
                      <strong>{displayCount(payload.provisional_count)}</strong>
                    </div>
                    <div>
                      <span className="timestamp-label">Exceptions</span>
                      <strong>{displayCount(exceptions)}</strong>
                    </div>
                  </section>

                  <section className="workspace-section" aria-label="Retained coverage request">
                    <div className="group-heading">
                      <div>
                        <h2>Retained request</h2>
                        <p>
                          Validated against the public request allowlist and matched
                          exactly to this snapshot.
                        </p>
                      </div>
                      <StatusPill tone={stateTone(payload.overall_state)}>
                        {payload.overall_state}
                      </StatusPill>
                    </div>
                    <DefinitionGrid
                      entries={[
                        ['Segment', payload.request.segment],
                        ['Symbol', payload.request.symbol],
                        [
                          'From date',
                          formatSessionDate(payload.request.from_date),
                        ],
                        ['To date', formatSessionDate(payload.request.to_date)],
                        ['Report status', report.status],
                        ['Provider attempts', report.provider_attempt_count],
                        ['Command', report.command],
                        ['Contract version', report.contract_version],
                      ]}
                    />
                  </section>

                  <section className="shortlist-group" aria-label="Month coverage evidence">
                    <div className="group-heading">
                      <div>
                        <h2>Month evidence</h2>
                        <p>
                          Each month is shown exactly as retained. Missing fields are
                          marked unavailable beside the affected month.
                        </p>
                      </div>
                      <span className="group-count">
                        {payload.months.length} month
                        {payload.months.length === 1 ? '' : 's'}
                      </span>
                    </div>
                    <CoverageMonthTable
                      months={payload.months}
                      label="Coverage month evidence table"
                    />
                  </section>
                </>
              ) : (
                <section className="snapshot-state" aria-label="Coverage payload unavailable">
                  <p className="empty-note">
                    This retained report has no coverage payload. The report status is{' '}
                    {report.status}
                    {report.failure ? ` (${report.failure.code})` : ''}.
                  </p>
                </section>
              )}
            </>
          )}
        </main>
      </div>
    </>
  );
}

function displayCount(value: number | null): string {
  const formatted = formatCount(value);
  return formatted ?? 'Unavailable';
}
