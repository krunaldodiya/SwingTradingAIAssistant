import { usePage } from '@inertiajs/react';
import { BackLink, BrandMark, IdentityRail, LogoutButton, PageHead } from '../components';
import type { BaseProps, SessionView } from '../lib';

type StockUnavailableProps = BaseProps & {
  sessionId: string;
  symbol: string;
  reason: string;
  session: SessionView;
};

export default function StockUnavailable() {
  const { props } = usePage<StockUnavailableProps>();
  return (
    <>
      <PageHead title="Stock unavailable" />
      <IdentityRail />
      <main className="state-shell">
        <header className="state-topbar">
          <BrandMark />
          <div className="detail-top-actions">
            <BackLink href={`/session/${props.sessionId}/`}>Back to shortlist</BackLink>
            <span className="account-label">{props.currentUser}</span>
            <LogoutButton csrfToken={props.csrfToken} />
          </div>
        </header>
        <section className="state-panel" role="alert">
          <p className="eyebrow">Stock detail unavailable</p>
          <h1>{props.symbol}</h1>
          <p>
            This symbol was not present in the retained shortlist, watchlist or other-stock rows for session{' '}
            {props.sessionId}.
          </p>
          <p className="reason-code">{props.reason}</p>
          <BackLink href={`/session/${props.sessionId}/`}>Return to the retained session</BackLink>
        </section>
      </main>
    </>
  );
}
