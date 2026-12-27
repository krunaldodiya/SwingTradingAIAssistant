import { Link, usePage } from '@inertiajs/react';
import { IdentityRail, PageHead, WorkspaceMasthead } from '../components';
import type { BaseProps } from '../lib';

type WatchlistSummary = {
  id: number;
  name: string;
  notes: string;
  item_count: number;
  created_at: string;
  updated_at: string;
};

type WatchlistsProps = BaseProps & {
  watchlists: WatchlistSummary[];
  error: string | null;
};

export default function Watchlists() {
  const { props } = usePage<WatchlistsProps>();
  const { watchlists, error, ...base } = props;

  return (
    <>
      <PageHead title="Watchlists" />
      <IdentityRail />
      <a className="skip-link" href="#watchlists-main">
        Skip to watchlists
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title="Watchlists"
          kicker="Owner-isolated research notes"
          active="watchlists"
          base={base}
          subtitle="Stored strictly in PostgreSQL per authenticated owner. Retained scan files are never modified."
        />
        <main className="workspace-main" id="watchlists-main" tabIndex={-1}>
          <section className="workspace-section" aria-label="Create watchlist">
            <div className="group-heading">
              <h2>Create watchlist</h2>
            </div>
            {error ? (
              <p className="form-error" role="alert">
                {error}
              </p>
            ) : null}
            <form method="post" action="/watchlists/" className="inline-form">
              <input type="hidden" name="csrfmiddlewaretoken" value={base.csrfToken} />
              <div className="field">
                <label htmlFor="watchlist-name">Name</label>
                <input
                  id="watchlist-name"
                  name="name"
                  type="text"
                  maxLength={80}
                  required
                  placeholder="Core momentum leaders"
                />
              </div>
              <div className="field field-grow">
                <label htmlFor="watchlist-notes">Notes (optional)</label>
                <input
                  id="watchlist-notes"
                  name="notes"
                  type="text"
                  maxLength={500}
                  placeholder="Focus criteria or thesis reminder"
                />
              </div>
              <button type="submit" className="button button-primary">
                Create watchlist
              </button>
            </form>
          </section>

          <section className="shortlist-group" aria-label="Your watchlists">
            <div className="group-heading">
              <h2>Your watchlists</h2>
              <span className="group-count">{watchlists.length} lists</span>
            </div>
            {watchlists.length === 0 ? (
              <p className="empty-note">You have not created any watchlists yet.</p>
            ) : (
              <table className="shortlist-table">
                <thead>
                  <tr>
                    <th scope="col">Name</th>
                    <th scope="col">Notes</th>
                    <th scope="col" className="num">
                      Symbols
                    </th>
                    <th scope="col">Export</th>
                  </tr>
                </thead>
                <tbody>
                  {watchlists.map((wl) => (
                    <tr key={wl.id}>
                      <td>
                        <Link href={`/watchlists/${wl.id}/`} className="symbol-link">
                          {wl.name}
                        </Link>
                      </td>
                      <td>{wl.notes || '—'}</td>
                      <td className="num">{wl.item_count}</td>
                      <td>
                        <div className="inline-actions">
                          <a
                            href={`/exports/watchlist/${wl.id}/?format=csv`}
                            className="text-link"
                            aria-label={`Export ${wl.name} as CSV`}
                          >
                            CSV
                          </a>
                          <a
                            href={`/exports/watchlist/${wl.id}/?format=json`}
                            className="text-link"
                            aria-label={`Export ${wl.name} as JSON`}
                          >
                            JSON
                          </a>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        </main>
      </div>
    </>
  );
}
