import { Link, usePage } from '@inertiajs/react';
import { IdentityRail, Missing, PageHead, StatusPill, WorkspaceMasthead } from '../components';
import {
  displayValue,
  formatSessionDate,
  reportsHref,
  sessionHref,
  type BaseProps,
} from '../lib';

type ArchiveEntry = {
  session_id: string;
  status: 'AVAILABLE' | 'UNAVAILABLE';
  reason: string | null;
  decision_session?: string | null;
  request_time_ist?: string | null;
  universe_type?: string | null;
  classification?: string | null;
  fixture?: boolean;
  regime?: string | null;
  candidate_count?: number;
  watchlist_count?: number;
  total_stocks_scanned?: number;
  has_reports?: boolean;
};

type SessionsProps = BaseProps & {
  archive: {
    status: 'AVAILABLE' | 'UNAVAILABLE';
    reason: string | null;
    sessions: ArchiveEntry[];
    truncated: boolean;
  };
};

export default function Sessions() {
  const { props } = usePage<SessionsProps>();
  const { archive, ...base } = props;
  const availableCount = archive.sessions.filter((entry) => entry.status === 'AVAILABLE').length;
  const gapCount = archive.sessions.length - availableCount;

  return (
    <>
      <PageHead title="Session archive" />
      <IdentityRail />
      <a className="skip-link" href="#sessions-main">
        Skip to archive
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title="Session archive"
          kicker="Retained daily snapshots · newest first"
          active="sessions"
          base={base}
          subtitle="Every retained scan file is indexed directly from read-only storage; malformed or unreadable files remain visible as gaps."
        />
        <main className="workspace-main" id="sessions-main" tabIndex={-1}>
          <section className="workspace-summary-strip" aria-label="Archive counts">
            <div>
              <span className="timestamp-label">Indexed files</span>
              <strong>{archive.sessions.length}</strong>
            </div>
            <div>
              <span className="timestamp-label">Available</span>
              <strong>{availableCount}</strong>
            </div>
            <div>
              <span className="timestamp-label">Unavailable gaps</span>
              <strong>{gapCount}</strong>
            </div>
            <div>
              <span className="timestamp-label">Listing limit</span>
              <strong>{archive.truncated ? 'Truncated' : 'Complete'}</strong>
            </div>
          </section>

          {archive.sessions.length === 0 ? (
            <p className="empty-note">
              No retained sessions are available ({archive.reason ?? 'NO_RETAINED_SESSION'}).
            </p>
          ) : (
            // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
            <section className="table-scroll" aria-label="Retained sessions table" tabIndex={0}>
              <table className="shortlist-table">
                <caption className="sr-only">Retained sessions in reverse chronological order</caption>
                <thead>
                  <tr>
                    <th scope="col">Session</th>
                    <th scope="col">Exchange date</th>
                    <th scope="col">Status / regime</th>
                    <th scope="col" className="num">
                      Scanned
                    </th>
                    <th scope="col" className="num">
                      Candidates
                    </th>
                    <th scope="col" className="num">
                      Watchlist
                    </th>
                    <th scope="col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {archive.sessions.map((entry) => (
                    <tr key={entry.session_id}>
                      <td>
                        {entry.status === 'AVAILABLE' ? (
                          <Link href={sessionHref(entry.session_id)} className="symbol-link">
                            {entry.session_id}
                          </Link>
                        ) : (
                          <span className="session-gap-id">{entry.session_id}</span>
                        )}
                        <span className="subline">
                          {entry.fixture
                            ? 'Sanitized fixture'
                            : (displayValue(entry.classification) ?? 'Retained file')}
                        </span>
                      </td>
                      <td>
                        {entry.decision_session ? (
                          formatSessionDate(entry.decision_session)
                        ) : (
                          <Missing label="Unavailable" />
                        )}
                        <span className="subline">
                          {displayValue(entry.request_time_ist) ?? 'Request time unavailable'}
                        </span>
                      </td>
                      <td>
                        {entry.status === 'AVAILABLE' ? (
                          <>
                            <StatusPill tone="pass">AVAILABLE</StatusPill>
                            <span className="subline">
                              {displayValue(entry.regime) ?? 'Regime unavailable'}
                            </span>
                          </>
                        ) : (
                          <>
                            <StatusPill tone="fail">GAP</StatusPill>
                            <span className="subline">
                              {displayValue(entry.reason) ?? 'UNAVAILABLE_RETAINED_SESSION'}
                            </span>
                          </>
                        )}
                      </td>
                      <td className="num">{displayValue(entry.total_stocks_scanned) ?? <Missing />}</td>
                      <td className="num">{displayValue(entry.candidate_count) ?? <Missing />}</td>
                      <td className="num">{displayValue(entry.watchlist_count) ?? <Missing />}</td>
                      <td>
                        {entry.status === 'AVAILABLE' ? (
                          <div className="inline-actions">
                            <Link href={sessionHref(entry.session_id)} className="text-link">
                              Open
                            </Link>
                            {entry.has_reports ? (
                              <Link href={reportsHref(entry.session_id)} className="text-link">
                                Reports
                              </Link>
                            ) : null}
                            <a
                              href={`/exports/session/${encodeURIComponent(entry.session_id)}/?format=csv`}
                              className="text-link"
                            >
                              CSV
                            </a>
                          </div>
                        ) : (
                          <Missing label="No preview" />
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          )}
        </main>
      </div>
    </>
  );
}
