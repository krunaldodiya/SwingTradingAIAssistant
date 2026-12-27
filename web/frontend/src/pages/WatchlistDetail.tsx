import { Link, usePage } from '@inertiajs/react';
import { BackLink, IdentityRail, PageHead, WorkspaceMasthead } from '../components';
import { companyHref, type BaseProps } from '../lib';

type WatchlistItemRow = {
  id: number;
  symbol: string;
  note: string;
  added_at: string;
};

type WatchlistDetailProps = BaseProps & {
  watchlist: {
    id: number;
    name: string;
    notes: string;
    item_count: number;
    items: WatchlistItemRow[];
  };
  error: string | null;
};

const ERROR_LABELS: Record<string, string> = {
  INVALID_SYMBOL: 'Enter a valid uppercase NSE symbol (letters, digits, dot, hyphen or underscore).',
  DUPLICATE_SYMBOL: 'That symbol is already on this watchlist.',
};

export default function WatchlistDetail() {
  const { props } = usePage<WatchlistDetailProps>();
  const { watchlist, error, ...base } = props;

  return (
    <>
      <PageHead title={watchlist.name} />
      <IdentityRail />
      <a className="skip-link" href="#watchlist-detail-main">
        Skip to watchlist
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title={watchlist.name}
          kicker="Personal research watchlist"
          active="watchlists"
          base={base}
          subtitle={watchlist.notes || 'Owner-isolated symbol list with formula-safe CSV/JSON export.'}
        />
        <main className="workspace-main" id="watchlist-detail-main" tabIndex={-1}>
          <div className="detail-topbar">
            <BackLink href="/watchlists/">Return to watchlists</BackLink>
            <div className="inline-actions">
              <a
                href={`/exports/watchlist/${watchlist.id}/?format=csv`}
                className="button button-quiet"
              >
                Export CSV
              </a>
              <a
                href={`/exports/watchlist/${watchlist.id}/?format=json`}
                className="button button-quiet"
              >
                Export JSON
              </a>
              <form method="post" action={`/watchlists/${watchlist.id}/delete/`}>
                <input type="hidden" name="csrfmiddlewaretoken" value={base.csrfToken} />
                <button type="submit" className="button button-quiet button-danger">
                  Delete watchlist
                </button>
              </form>
            </div>
          </div>

          <section className="workspace-section" aria-label="Add symbol">
            <div className="group-heading">
              <h2>Add symbol</h2>
            </div>
            {error ? (
              <p className="form-error" role="alert">
                {ERROR_LABELS[error] ?? error}
              </p>
            ) : null}
            <form
              method="post"
              action={`/watchlists/${watchlist.id}/items/`}
              className="inline-form"
            >
              <input type="hidden" name="csrfmiddlewaretoken" value={base.csrfToken} />
              <div className="field">
                <label htmlFor="item-symbol">Symbol</label>
                <input
                  id="item-symbol"
                  name="symbol"
                  type="text"
                  maxLength={32}
                  required
                  placeholder="Enter symbol"
                />
              </div>
              <div className="field field-grow">
                <label htmlFor="item-note">Note (optional)</label>
                <input
                  id="item-note"
                  name="note"
                  type="text"
                  maxLength={240}
                  placeholder="Reason to watch"
                />
              </div>
              <button type="submit" className="button button-primary">
                Add symbol
              </button>
            </form>
          </section>

          <section className="shortlist-group" aria-label="Symbols">
            <div className="group-heading">
              <h2>Tracked symbols</h2>
              <span className="group-count">{watchlist.items.length} symbols</span>
            </div>
            {watchlist.items.length === 0 ? (
              <p className="empty-note">No symbols added yet.</p>
            ) : (
              <table className="shortlist-table">
                <thead>
                  <tr>
                    <th scope="col">Symbol</th>
                    <th scope="col">Note</th>
                    <th scope="col">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {watchlist.items.map((item) => (
                    <tr key={item.id}>
                      <td>
                        <Link href={companyHref(item.symbol)} className="symbol-link">
                          {item.symbol}
                        </Link>
                      </td>
                      <td>{item.note || '—'}</td>
                      <td>
                        <form
                          method="post"
                          action={`/watchlists/${watchlist.id}/items/${encodeURIComponent(item.symbol)}/delete/`}
                        >
                          <input type="hidden" name="csrfmiddlewaretoken" value={base.csrfToken} />
                          <button
                            type="submit"
                            className="button button-quiet"
                            aria-label={`Remove ${item.symbol}`}
                          >
                            Remove
                          </button>
                        </form>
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
