import { Link, usePage } from '@inertiajs/react';
import {
  BackLink,
  IdentityRail,
  Missing,
  PageHead,
  StatusPill,
  WorkspaceMasthead,
} from '../components';
import { displayValue, formatSessionDate, stockHref, type BaseProps } from '../lib';

type HistoryEntry = {
  session_id: string;
  decision_session: string | null;
  classification: string | null;
  group: string;
  rank: number | null;
  industry: string | null;
  price_inr: string | number | null;
  excess_return_20d: string | number | null;
  setup_tier: string | null;
  decision: string | null;
};

type CompanyHistoryProps = BaseProps & {
  company: {
    symbol: string;
    status: 'AVAILABLE' | 'UNAVAILABLE';
    reason: string | null;
    unavailable_sessions?: number;
    sessions_scanned?: number;
    truncated?: boolean;
    history: HistoryEntry[];
  };
};

export default function CompanyHistory() {
  const { props } = usePage<CompanyHistoryProps>();
  const { company, ...base } = props;

  return (
    <>
      <PageHead title={`${company.symbol} history`} />
      <IdentityRail />
      <a className="skip-link" href="#company-main">
        Skip to history
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title={company.symbol}
          kicker="Cross-session appearance history"
          active="company"
          base={base}
          subtitle="Original ranks preserved from each retained scan; missing sessions are never imputed."
        />
        <main className="workspace-main" id="company-main" tabIndex={-1}>
          <div className="detail-topbar">
            <BackLink href="/sessions/">Return to session archive</BackLink>
            {company.unavailable_sessions ? (
              <span className="subline">
                {company.unavailable_sessions} unavailable session file(s) skipped
              </span>
            ) : null}
          </div>

          {company.truncated ? (
            <p className="fixture-banner" role="note">
              Archive history truncated to the newest {company.sessions_scanned ?? 100} retained
              session file(s); older appearances were not searched.
            </p>
          ) : null}

          {company.status !== 'AVAILABLE' || company.history.length === 0 ? (
            <p className="empty-note">
              No retained appearances found for {company.symbol} (
              {company.reason ?? 'COMPANY_NOT_FOUND_IN_RETAINED_SESSIONS'}).
              {company.truncated ? ' Search covered only the newest retained sessions.' : ''}
            </p>
          ) : (
            // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
            <section className="table-scroll" aria-label="Company appearance history" tabIndex={0}>
              <table className="shortlist-table">
                <caption className="sr-only">
                  Sessions containing {company.symbol} in reverse chronological order
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Session</th>
                    <th scope="col">Exchange date</th>
                    <th scope="col">Group</th>
                    <th scope="col" className="num">
                      Rank
                    </th>
                    <th scope="col">Industry</th>
                    <th scope="col" className="num">
                      Price (₹)
                    </th>
                    <th scope="col" className="num">
                      Excess 20D
                    </th>
                    <th scope="col">Decision / setup</th>
                  </tr>
                </thead>
                <tbody>
                  {company.history.map((entry) => (
                    <tr key={`${entry.session_id}-${entry.group}`}>
                      <td>
                        <Link
                          href={stockHref(entry.session_id, company.symbol)}
                          className="symbol-link"
                        >
                          {entry.session_id}
                        </Link>
                      </td>
                      <td>
                        {entry.decision_session ? (
                          formatSessionDate(entry.decision_session)
                        ) : (
                          <Missing />
                        )}
                      </td>
                      <td>
                        <StatusPill
                          tone={
                            entry.group === 'candidate'
                              ? 'pass'
                              : entry.group === 'watchlist'
                                ? 'pending'
                                : 'fail'
                          }
                        >
                          {entry.group}
                        </StatusPill>
                      </td>
                      <td className="num">{entry.rank !== null ? entry.rank : <Missing />}</td>
                      <td>{displayValue(entry.industry) ?? <Missing />}</td>
                      <td className="num">{displayValue(entry.price_inr) ?? <Missing />}</td>
                      <td className="num">{displayValue(entry.excess_return_20d) ?? <Missing />}</td>
                      <td>
                        <span>{displayValue(entry.decision) ?? <Missing />}</span>
                        <span className="subline">
                          {displayValue(entry.setup_tier) ?? 'Setup unavailable'}
                        </span>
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
