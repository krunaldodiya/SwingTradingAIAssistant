import { Link, usePage } from '@inertiajs/react';
import {
  CoverageMonthTable,
  DefinitionGrid,
  FailureNotice,
  IdentityRail,
  Missing,
  PageHead,
  StatusPill,
  WorkspaceMasthead,
  stateTone,
} from '../components';
import {
  formatCount,
  formatInstant,
  formatPrice,
  formatSessionDate,
  formatVolume,
  type BaseProps,
  type QueryField,
  type QueryReport,
  type QueryRow,
  type SnapshotResult,
} from '../lib';

type QueryProps = BaseProps & {
  query: SnapshotResult<QueryReport>;
};

const FIELD_LABELS: Record<QueryField, string> = {
  ts: 'Timestamp',
  open: 'Open (₹)',
  high: 'High (₹)',
  low: 'Low (₹)',
  close: 'Close (₹)',
  volume: 'Volume',
};

function renderCell(field: QueryField, row: QueryRow) {
  const value = row[field];
  if (field === 'ts') {
    if (typeof value !== 'string' || !value) {
      return <Missing label="Timestamp unavailable" />;
    }
    const ist = formatInstant(value, 'IST');
    const utc = formatInstant(value, 'UTC');
    if (!ist) {
      return <Missing label="Timestamp unavailable" />;
    }
    return (
      <>
        <time dateTime={value} title={value}>
          {ist}
        </time>
        {utc ? (
          <span className="subline">
            <time dateTime={value} title={value}>
              {utc}
            </time>
          </span>
        ) : null}
      </>
    );
  }
  if (field === 'volume') {
    const formatted = formatVolume(value);
    return formatted ?? <Missing label="Volume unavailable" />;
  }
  const formatted = formatPrice(value);
  return formatted ?? <Missing label="Price unavailable" />;
}

export default function Query() {
  const { props } = usePage<QueryProps>();
  const { query, ...base } = props;
  const report = query.report;
  const payload = report?.payload ?? null;
  const hasProvisionalMonth = Boolean(
    payload?.months.some((month) => month.coverage_state === 'PROVISIONAL'),
  );

  return (
    <>
      <PageHead title="Query" />
      <IdentityRail />
      <a className="skip-link" href="#query-main">
        Skip to query
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title="Query"
          kicker="Retained query snapshot"
          active="query"
          base={base}
          subtitle="One retained public query report shown in engine order. Missing values stay explicit, selected fields are never expanded, and no provider request is made."
        />
        <main className="workspace-main" id="query-main" tabIndex={-1}>
          {query.status !== 'AVAILABLE' || !report ? (
            <section className="snapshot-state" aria-labelledby="query-unavailable">
              <div className="group-heading">
                <div>
                  <h2 id="query-unavailable">Query snapshot unavailable</h2>
                  <p>
                    The retained query snapshot could not be validated, so no rows
                    are displayed and no provider request was made.
                  </p>
                </div>
                <StatusPill tone="fail">UNAVAILABLE</StatusPill>
              </div>
              <p className="empty-note">
                Reason code:{' '}
                <code data-testid="query-reason">
                  {query.reason ?? 'NO_RETAINED_QUERY'}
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
                  <Link href="/coverage/" className="text-link">
                    Open retained coverage
                  </Link>
                  <a href="/api/query" className="text-link">
                    Query JSON
                  </a>
                </div>
              </div>

              {report.failure ? (
                <FailureNotice status={report.status} failure={report.failure} />
              ) : null}
              {hasProvisionalMonth ? (
                <p className="snapshot-note" role="note">
                  Month evidence includes provisional coverage. Rows retain that
                  provenance and are not presented as closed-month verified.
                </p>
              ) : null}

              {payload ? (
                <>
                  <section className="workspace-summary-strip" aria-label="Query summary">
                    <div>
                      <span className="timestamp-label">Rows returned</span>
                      <strong>{formatCount(payload.row_count) ?? 'Unavailable'}</strong>
                    </div>
                    <div>
                      <span className="timestamp-label">Max rows</span>
                      <strong>
                        {formatCount(payload.request.max_rows) ?? 'Unavailable'}
                      </strong>
                    </div>
                    <div>
                      <span className="timestamp-label">Timeframe</span>
                      <strong>{payload.request.timeframe}</strong>
                    </div>
                    <div>
                      <span className="timestamp-label">Touched months</span>
                      <strong>{payload.months.length}</strong>
                    </div>
                  </section>

                  <section className="workspace-section" aria-label="Retained query request">
                    <div className="group-heading">
                      <div>
                        <h2>Retained request</h2>
                        <p>
                          Bounded request fields validated against the public query
                          allowlist before this snapshot was accepted.
                        </p>
                      </div>
                      <StatusPill tone={stateTone(report.status)}>
                        {report.status}
                      </StatusPill>
                    </div>
                    <DefinitionGrid
                      entries={[
                        ['Segment', payload.request.segment],
                        ['Symbol', payload.request.symbol],
                        ['From date', formatSessionDate(payload.request.from_date)],
                        ['To date', formatSessionDate(payload.request.to_date)],
                        ['Timeframe', payload.request.timeframe],
                        ['Fields', payload.request.fields.join(', ')],
                        ['Max rows', payload.request.max_rows],
                        ['Rows returned', payload.row_count],
                        ['Calculation version', payload.calculation_version ?? null],
                        ['Adjustment state', payload.adjustment_state ?? null],
                        ...(payload.bucket_minutes !== undefined
                          ? [['Bucket minutes', payload.bucket_minutes] as [string, unknown]]
                          : []),
                        ['Provider attempts', report.provider_attempt_count],
                        ['Report status', report.status],
                        ['Command', report.command],
                        ['Contract version', report.contract_version],
                      ]}
                    />
                  </section>

                  <section className="shortlist-group" aria-label="Retained query rows">
                    <div className="group-heading">
                      <div>
                        <h2>Retained rows</h2>
                        <p>
                          Rows appear in engine order with only the requested fields.
                          Prices and volume are formatted for reading, never recalculated.
                        </p>
                      </div>
                      <span className="group-count">
                        {payload.rows.length} row
                        {payload.rows.length === 1 ? '' : 's'}
                      </span>
                    </div>
                    {payload.rows.length === 0 ? (
                      <p className="empty-note">
                        No rows were returned for this retained query. Month evidence
                        below explains the retained coverage state.
                      </p>
                    ) : (
                      // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                      <section className="table-scroll" aria-label="Retained query rows table" tabIndex={0}>
                        <table className="shortlist-table query-table">
                          <caption className="sr-only">
                            Retained query rows in engine order
                          </caption>
                          <thead>
                            <tr>
                              {payload.request.fields.map((field) => (
                                <th
                                  key={field}
                                  scope="col"
                                  className={field === 'ts' ? undefined : 'num'}
                                >
                                  {FIELD_LABELS[field]}
                                </th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {payload.rows.map((row, index) => (
                              <tr key={`${index}-${String(row.ts ?? 'row')}`}>
                                {payload.request.fields.map((field) => (
                                  <td
                                    key={field}
                                    className={field === 'ts' ? undefined : 'num'}
                                  >
                                    {renderCell(field, row)}
                                  </td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </section>
                    )}
                  </section>

                  <section
                    className="shortlist-group"
                    aria-label="Query month coverage evidence"
                  >
                    <div className="group-heading">
                      <div>
                        <h2>Month evidence</h2>
                        <p>
                          Coverage provenance carried by this query payload. Uncovered
                          months never produce rows or zero-filled bars.
                        </p>
                      </div>
                      <span className="group-count">
                        {payload.months.length} month
                        {payload.months.length === 1 ? '' : 's'}
                      </span>
                    </div>
                    <CoverageMonthTable
                      months={payload.months}
                      label="Query month evidence table"
                    />
                  </section>
                </>
              ) : (
                <section className="snapshot-state" aria-label="Query payload unavailable">
                  <p className="empty-note">
                    This retained report has no query payload. The report status is{' '}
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
