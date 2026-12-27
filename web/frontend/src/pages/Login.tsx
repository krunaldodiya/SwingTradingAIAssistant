import { usePage } from '@inertiajs/react';
import { BrandMark, PageHead } from '../components';
import type { BaseProps } from '../lib';

type LoginProps = BaseProps & {
  identifier: string;
  next: string;
  errors: string[];
  appName: string;
};

export default function Login() {
  const { props } = usePage<LoginProps>();
  return (
    <>
      <PageHead title="Sign in" />
      <main className="login-shell">
        <section className="login-brand" aria-label="Research desk identity">
          <BrandMark />
          <div className="login-brand-copy">
            <p className="eyebrow">Private research workspace</p>
            <h1>After the close, before the open.</h1>
            <p>
              A quiet desk for the evidence behind the shortlist: what changed, what the engine recorded, and what it
              could not verify.
            </p>
          </div>
          <div className="login-signal-art" aria-hidden="true">
            <span />
            <span />
            <span />
            <span />
            <span />
          </div>
        </section>
        <section className="login-panel" aria-label="Sign in">
          <div className="login-panel-inner">
            <p className="eyebrow">{props.appName}</p>
            <h2>Sign in</h2>
            <p className="login-help">
              Use your owner username or email. This workspace is private; there is no public signup.
            </p>
            {props.errors.length > 0 ? (
              <div className="form-error" role="alert">
                {props.errors.map((error) => (
                  <p key={error}>{error}</p>
                ))}
              </div>
            ) : null}
            <form method="post" action="/login" className="login-form">
              <input type="hidden" name="csrfmiddlewaretoken" value={props.csrfToken} />
              <input type="hidden" name="next" value={props.next} />
              <label htmlFor="identifier">Username or email</label>
              <input
                id="identifier"
                name="identifier"
                type="text"
                autoComplete="username"
                autoCapitalize="none"
                required
                defaultValue={props.identifier}
              />
              <label htmlFor="password">Password</label>
              <input
                id="password"
                name="password"
                type="password"
                autoComplete="current-password"
                required
              />
              <button type="submit" className="button button-primary">
                Enter the research desk
              </button>
            </form>
            <p className="login-footnote">
              Read-only retained research session. No live quotes, provider calls, orders or advice.
            </p>
          </div>
        </section>
      </main>
    </>
  );
}
