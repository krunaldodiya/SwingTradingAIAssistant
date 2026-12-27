import { usePage } from '@inertiajs/react';
import { BrandMark, IdentityRail, LogoutButton, PageHead } from '../components';
import type { BaseProps } from '../lib';

type UnavailableProps = BaseProps & {
  reason: string;
  sessionId: string | null;
};

const MESSAGES: Record<string, string> = {
  NO_RETAINED_SESSION:
    'No approved retained research session was found in the configured read-only research folder.',
  MALFORMED_RETAINED_SESSION:
    'The newest retained session file is malformed or unreadable. It was not replaced with an older session.',
  UNSUPPORTED_SESSION_SCHEMA:
    'The newest retained session uses an unsupported schema. No older session was substituted.',
  INCOMPLETE_RETAINED_SESSION:
    'The newest retained session is missing required decision-session or scan fields. No fallback session was used.',
  UNAVAILABLE_RETAINED_SESSION:
    'The retained session could not be read from the approved read-only research folder.',
  SESSION_NOT_FOUND: 'That retained session id does not exist in the approved research folder.',
};

export default function Unavailable() {
  const { props } = usePage<UnavailableProps>();
  const message = MESSAGES[props.reason] ?? 'The retained research session is unavailable.';
  return (
    <>
      <PageHead title="Session unavailable" />
      <IdentityRail />
      <main className="state-shell">
        <header className="state-topbar">
          <BrandMark />
          <div className="detail-top-actions">
            <span className="account-label">{props.currentUser}</span>
            <LogoutButton csrfToken={props.csrfToken} />
          </div>
        </header>
        <section className="state-panel" role="alert">
          <p className="eyebrow">Retained session unavailable</p>
          <h1>The desk stayed honest.</h1>
          <p>{message}</p>
          <p className="reason-code" data-testid="reason-code">
            {props.reason}
          </p>
          {props.sessionId ? <p className="state-meta">Session: {props.sessionId}</p> : null}
          <a className="button button-primary" href="/">
            Check the latest session again
          </a>
        </section>
      </main>
    </>
  );
}
