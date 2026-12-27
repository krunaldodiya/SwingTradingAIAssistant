import { Link, usePage } from '@inertiajs/react';
import { useMemo, useState } from 'react';
import {
  IdentityRail,
  Missing,
  PageHead,
  ProvenancePanel,
  SessionBrief,
  SessionMasthead,
  TimestampStrip,
} from '../components';
import {
  displayValue,
  rowMatches,
  stockHref,
  type BaseProps,
  type SessionView,
  type ShortlistRow,
} from '../lib';

type SessionProps = BaseProps & { session: SessionView };

function ShortlistTable({
  title,
  description,
  rows,
  sessionId,
  groupTestId,
}: {
  title: string;
  description: string;
  rows: ShortlistRow[];
  sessionId: string;
  groupTestId: string;
}) {
  return (
    <section className="shortlist-group" data-testid={groupTestId}>
      <div className="group-heading">
        <div>
          <h2>{title}</h2>
          <p>{description}</p>
        </div>
        <span className="group-count">{rows.length} rows</span>
      </div>
      {rows.length === 0 ? (
        <p className="empty-note">No matching rows in this retained group. Adjust the search or filters.</p>
      ) : (
        // Scrollable table regions are focusable so keyboard users can pan wide columns.
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        <section className="table-scroll" aria-label={`${title} table`} tabIndex={0}>
          <table className="shortlist-table">
            <caption className="sr-only">{title} in retained engine order</caption>
            <thead>
              <tr>
                <th scope="col">Rank</th>
                <th scope="col">Symbol</th>
                <th scope="col">Industry</th>
                <th scope="col" className="num">
                  Price (₹)
                </th>
                <th scope="col">Setup / mode</th>
                <th scope="col" className="num">
                  Excess 20D
                </th>
                <th scope="col">Decision / score</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const isin = displayValue(row.isin);
                const decision = displayValue(row.decision);
                return (
                  <tr key={`${row.bucket}-${row.rank}-${row.symbol}`}>
                    <td className="rank-cell">{row.rank}</td>
                    <td>
                      <Link href={stockHref(sessionId, row.symbol)} className="symbol-link">
                        {row.symbol}
                      </Link>
                      <span className="subline">{isin ?? 'ISIN unavailable'}</span>
                    </td>
                    <td>{displayValue(row.industry) ?? <Missing />}</td>
                    <td className="num">{displayValue(row.price_inr) ?? <Missing />}</td>
                    <td>
                      <span className="setup-name">
                        {displayValue(row.setup_event) ?? <Missing />}
                      </span>
                      <span className="subline">{decision ?? 'Decision unavailable'}</span>
                    </td>
                    <td className="num">{displayValue(row.excess_return) ?? <Missing />}</td>
                    <td>
                      {displayValue(row.performance_score) ??
                        displayValue(row.safety_status) ??
                        decision ??
                        <Missing />}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      )}
    </section>
  );
}

export default function Session() {
  const { props } = usePage<SessionProps>();
  const { session, ...base } = props;
  const [query, setQuery] = useState('');
  const [industry, setIndustry] = useState('');
  const [setup, setSetup] = useState('');
  const industries = useMemo(
    () =>
      Array.from(
        new Set(
          [...session.candidates, ...session.watchlist]
            .map((row) => row.industry)
            .filter((value): value is string => Boolean(value)),
        ),
      ).toSorted((left, right) => left.localeCompare(right)),
    [session],
  );
  const setups = useMemo(
    () =>
      Array.from(
        new Set(
          [...session.candidates, ...session.watchlist]
            .map((row) => row.setup_event)
            .filter((value): value is string => Boolean(value)),
        ),
      ).toSorted((left, right) => left.localeCompare(right)),
    [session],
  );
  const filteredCandidates = session.candidates.filter((row) =>
    rowMatches(row, query, industry, setup),
  );
  const filteredWatchlist = session.watchlist.filter((row) =>
    rowMatches(row, query, industry, setup),
  );
  return (
    <>
      <PageHead title={`${session.session_id} shortlist`} />
      <IdentityRail />
      <a className="skip-link" href="#shortlist-main">
        Skip to shortlist
      </a>
      <div className="desk-shell">
        <SessionMasthead session={session} base={base} />
        <TimestampStrip session={session} />
        <div className="desk-grid">
          <main className="desk-main" id="shortlist-main" tabIndex={-1}>
            <SessionBrief session={session} />
            <section className="filter-bar" aria-label="Filter shortlist">
              <div className="field">
                <label htmlFor="shortlist-search">Search shortlist</label>
                <input
                  id="shortlist-search"
                  type="search"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="Symbol, setup or status"
                />
              </div>
              <div className="field">
                <label htmlFor="shortlist-industry">Industry</label>
                <select
                  id="shortlist-industry"
                  value={industry}
                  onChange={(event) => setIndustry(event.target.value)}
                >
                  <option value="">All industries</option>
                  {industries.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="shortlist-setup">Setup / mode</label>
                <select
                  id="shortlist-setup"
                  value={setup}
                  onChange={(event) => setSetup(event.target.value)}
                >
                  <option value="">All setups and modes</option>
                  {setups.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
              </div>
              <p className="filter-note" aria-live="polite">
                Showing {filteredCandidates.length} of {session.candidates.length} candidates and{' '}
                {filteredWatchlist.length} of {session.watchlist.length} watchlist rows. Original ranks
                are preserved.
              </p>
            </section>
            <div className="session-actions">
              <Link href={`/session/${encodeURIComponent(session.session_id)}/reports/`} className="button button-quiet">
                View reports
              </Link>
              <a
                href={`/exports/session/${encodeURIComponent(session.session_id)}/?format=csv`}
                className="button button-quiet"
              >
                Export CSV
              </a>
              <a
                href={`/exports/session/${encodeURIComponent(session.session_id)}/?format=json`}
                className="button button-quiet"
              >
                Export JSON
              </a>
            </div>
            <ShortlistTable
              title="Confirmed research candidates"
              description="Engine-ordered research candidates; decision and safety states are printed as recorded."
              rows={filteredCandidates}
              sessionId={session.session_id}
              groupTestId="candidate-group"
            />
            <ShortlistTable
              title="Leadership watchlist"
              description="Provisional leaders ranked by the retained engine. Watchlist rank is not a trade instruction."
              rows={filteredWatchlist}
              sessionId={session.session_id}
              groupTestId="watchlist-group"
            />
          </main>
          <ProvenancePanel session={session} />
        </div>
      </div>
    </>
  );
}
