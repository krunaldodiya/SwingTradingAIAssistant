import { Link, usePage } from '@inertiajs/react';
import { IdentityRail, Missing, PageHead, StatusPill, WorkspaceMasthead } from '../components';
import { companyHref, displayValue, stockHref, type BaseProps } from '../lib';

type ArchiveItem = {
  session_id: string;
  status: 'AVAILABLE' | 'UNAVAILABLE';
  decision_session?: string | null;
};

type CompareRow = {
  symbol: string;
  group: string;
  old_group?: string;
  old_rank: number | null;
  new_rank: number | null;
  rank_delta: number | null;
  industry: string | null;
  price_inr: string | number | null;
  old_price_inr?: string | number | null;
  setup_tier: string | null;
  decision: string | null;
  change: string;
};

type CompareProps = BaseProps & {
  archive: { sessions: ArchiveItem[] };
  sessionA: string;
  sessionB: string;
  error: string | null;
  comparison: {
    session_a: { session_id: string; decision_session: string | null; classification: string };
    session_b: { session_id: string; decision_session: string | null; classification: string };
    counts: { entered: number; dropped: number; moved: number; unchanged: number };
    entered: CompareRow[];
    dropped: CompareRow[];
    moved: CompareRow[];
    unchanged: CompareRow[];
  } | null;
};

function CompareTable({
  title,
  rows,
  targetSessionId,
}: {
  title: string;
  rows: CompareRow[];
  targetSessionId: string;
}) {
  return (
    <section className="shortlist-group">
      <div className="group-heading">
        <h2>{title}</h2>
        <span className="group-count">{rows.length} rows</span>
      </div>
      {rows.length === 0 ? (
        <p className="empty-note">None in this transition bucket.</p>
      ) : (
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        <section className="table-scroll" aria-label={`${title} table`} tabIndex={0}>
          <table className="shortlist-table">
            <thead>
              <tr>
                <th scope="col">Symbol</th>
                <th scope="col">Group</th>
                <th scope="col" className="num">
                  Prior rank
                </th>
                <th scope="col" className="num">
                  New rank
                </th>
                <th scope="col" className="num">
                  Delta
                </th>
                <th scope="col">Industry</th>
                <th scope="col" className="num">
                  Price (₹)
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={`${title}-${row.group}-${row.symbol}`}>
                  <td>
                    <Link href={stockHref(targetSessionId, row.symbol)} className="symbol-link">
                      {row.symbol}
                    </Link>
                    <span className="subline">
                      <Link href={companyHref(row.symbol)} className="text-link">
                        History
                      </Link>
                    </span>
                  </td>
                  <td>
                    <StatusPill tone={row.group === 'candidate' ? 'pass' : 'pending'}>
                      {row.old_group && row.old_group !== row.group
                        ? `${row.old_group} → ${row.group}`
                        : row.group}
                    </StatusPill>
                  </td>
                  <td className="num">{row.old_rank !== null ? row.old_rank : '—'}</td>
                  <td className="num">{row.new_rank !== null ? row.new_rank : '—'}</td>
                  <td className="num">
                    {row.rank_delta === null
                      ? '—'
                      : row.rank_delta > 0
                        ? `+${row.rank_delta}`
                        : String(row.rank_delta)}
                  </td>
                  <td>{displayValue(row.industry) ?? <Missing />}</td>
                  <td className="num">{displayValue(row.price_inr) ?? <Missing />}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </section>
  );
}

export default function Compare() {
  const { props } = usePage<CompareProps>();
  const { archive, sessionA, sessionB, comparison, error, ...base } = props;
  const available = archive.sessions.filter((item) => item.status === 'AVAILABLE');

  return (
    <>
      <PageHead title="Compare sessions" />
      <IdentityRail />
      <a className="skip-link" href="#compare-main">
        Skip to comparison
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title="Compare sessions"
          kicker="Side-by-side shortlist diff"
          active="compare"
          base={base}
          subtitle="Tracks entries, exits, rank moves and cross-group transitions using original retained ranks."
        />
        <main className="workspace-main" id="compare-main" tabIndex={-1}>
          <form method="get" action="/compare/" className="compare-controls">
            <div className="field">
              <label htmlFor="compare-a">Prior session (A)</label>
              <select id="compare-a" name="a" defaultValue={sessionA}>
                {available.map((item) => (
                  <option key={item.session_id} value={item.session_id}>
                    {item.session_id}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="compare-b">Newer session (B)</label>
              <select id="compare-b" name="b" defaultValue={sessionB}>
                {available.map((item) => (
                  <option key={item.session_id} value={item.session_id}>
                    {item.session_id}
                  </option>
                ))}
              </select>
            </div>
            <button type="submit" className="button button-primary">
              Compare
            </button>
          </form>

          {error ? (
            <p className="empty-note">Comparison unavailable ({error}).</p>
          ) : comparison ? (
            <>
              <section className="workspace-summary-strip" aria-label="Diff summary">
                <div>
                  <span className="timestamp-label">Entered</span>
                  <strong>{comparison.counts.entered}</strong>
                </div>
                <div>
                  <span className="timestamp-label">Dropped</span>
                  <strong>{comparison.counts.dropped}</strong>
                </div>
                <div>
                  <span className="timestamp-label">Moved</span>
                  <strong>{comparison.counts.moved}</strong>
                </div>
                <div>
                  <span className="timestamp-label">Unchanged</span>
                  <strong>{comparison.counts.unchanged}</strong>
                </div>
              </section>
              <CompareTable
                title="Entered"
                rows={comparison.entered}
                targetSessionId={comparison.session_b.session_id}
              />
              <CompareTable
                title="Moved / changed group"
                rows={comparison.moved}
                targetSessionId={comparison.session_b.session_id}
              />
              <CompareTable
                title="Dropped"
                rows={comparison.dropped}
                targetSessionId={comparison.session_a.session_id}
              />
              <CompareTable
                title="Unchanged"
                rows={comparison.unchanged}
                targetSessionId={comparison.session_b.session_id}
              />
            </>
          ) : null}
        </main>
      </div>
    </>
  );
}
