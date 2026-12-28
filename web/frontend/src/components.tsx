import { Head, Link, router } from '@inertiajs/react';
import { Fragment } from 'react';
import type { FormEvent, ReactNode } from 'react';
import {
  displayValue,
  formatCount,
  formatInstant,
  formatMonthLabel,
  formatSessionDate,
  type BaseProps,
  type CoverageMonthEvidence,
  type JsonRecord,
  type PublicFailure,
  type SessionView,
} from './lib';

export type WorkspaceSection =
  | 'latest'
  | 'sessions'
  | 'reports'
  | 'compare'
  | 'watchlists'
  | 'status'
  | 'company'
  | 'coverage'
  | 'query'
  | 'jobs'
  | 'portfolio'
  | 'backtests'
  | 'paper'
  | 'intelligence'
  | 'monitoring';

export function IdentityRail() {
  return (
    <aside className="identity-rail" aria-label="Workspace identity">
      <span className="identity-rail-mark" aria-hidden="true">
        S
      </span>
      <span className="identity-rail-text">Retained research · read only</span>
    </aside>
  );
}

export function BrandMark() {
  return (
    <div className="brand-mark" aria-label="Swing research desk">
      <svg viewBox="0 0 74 44" role="img" aria-label="Three market signal traces">
        <title>Signal traces</title>
        <line x1="4" y1="34" x2="70" y2="34" className="signal-baseline" />
        <polyline
          points="4,27 16,25 21,15 29,19 35,11 44,20 51,9 59,14 70,6"
          className="signal-line signal-primary"
        />
        <polyline
          points="4,36 17,34 26,30 34,32 43,25 53,29 61,24 70,27"
          className="signal-line signal-secondary"
        />
      </svg>
      <span className="brand-word">Swing Desk</span>
    </div>
  );
}

function submitLogout(event: FormEvent<HTMLFormElement>) {
  event.preventDefault();
  const form = event.currentTarget;
  router.clearHistory();
  window.history.replaceState(null, '', '/login');
  form.submit();
}

export function LogoutButton({ csrfToken }: { csrfToken: string }) {
  return (
    <form method="post" action="/logout" onSubmit={submitLogout} className="logout-form">
      <input type="hidden" name="csrfmiddlewaretoken" value={csrfToken} />
      <button type="submit" className="button button-quiet">
        Sign out
      </button>
    </form>
  );
}

export function PageHead({ title }: { title: string }) {
  return <Head title={`${title} · Swing Desk`} />;
}

export function Missing({ label = 'Unavailable' }: { label?: string }) {
  const reason = 'Not provided in the retained engine output';
  return (
    <span className="unavailable" title={reason} aria-label={`${label}: ${reason}`}>
      <span>{label}</span>
      <span className="unavailable-reason"> · not retained</span>
    </span>
  );
}

export function Value({ value }: { value: unknown }) {
  if (value === null || value === undefined) {
    return <Missing />;
  }
  if (Array.isArray(value) || typeof value === 'object') {
    return <NestedValue value={value} />;
  }
  const text = displayValue(value);
  if (text === null) {
    return <Missing />;
  }
  return <span>{text}</span>;
}

export function NestedValue({ value }: { value: unknown }) {
  if (value === null || value === undefined) {
    return <Missing />;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) {
      return <Missing />;
    }
    return (
      <ul className="evidence-list">
        {value.map((item, index) => (
          <li key={index}>
            <Value value={item} />
          </li>
        ))}
      </ul>
    );
  }
  if (typeof value === 'object') {
    const entries = Object.entries(value as JsonRecord);
    if (entries.length === 0) {
      return <Missing />;
    }
    return (
      <dl className="nested-dl">
        {entries.map(([key, item]) => (
          <div key={key}>
            <dt>{key.replaceAll('_', ' ')}</dt>
            <dd>
              <Value value={item} />
            </dd>
          </div>
        ))}
      </dl>
    );
  }
  const text = displayValue(value);
  return text === null ? <Missing /> : <span>{text}</span>;
}

export function DefinitionGrid({
  entries,
  emptyLabel = 'No fields were provided by the retained engine output.',
}: {
  entries: Array<[string, unknown]>;
  emptyLabel?: string;
}) {
  if (entries.length === 0) {
    return <p className="empty-note">{emptyLabel}</p>;
  }
  return (
    <dl className="definition-grid">
      {entries.map(([label, value]) => (
        <div key={label}>
          <dt>{label.replaceAll('_', ' ')}</dt>
          <dd>
            <Value value={value} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function StatusPill({ tone, children }: { tone: string; children: ReactNode }) {
  return <span className={`status-pill status-${tone}`}>{children}</span>;
}

export function WorkspaceNav({
  active,
  sessionId,
}: {
  active: WorkspaceSection;
  sessionId?: string;
}) {
  const items: Array<{ key: WorkspaceSection; label: string; href: string }> = [
    { key: 'latest', label: 'Latest', href: '/' },
    { key: 'sessions', label: 'Sessions', href: '/sessions/' },
    { key: 'compare', label: 'Compare', href: '/compare/' },
    { key: 'coverage', label: 'Coverage', href: '/coverage/' },
    { key: 'query', label: 'Query', href: '/query/' },
    { key: 'jobs', label: 'Jobs', href: '/jobs/' },
    { key: 'portfolio', label: 'Portfolio', href: '/portfolio/' },
    { key: 'backtests', label: 'Backtests', href: '/backtests/' },
    { key: 'paper', label: 'Paper', href: '/paper/' },
    { key: 'intelligence', label: 'Intelligence', href: '/intelligence/' },
    { key: 'monitoring', label: 'Monitoring', href: '/monitoring/' },
    { key: 'watchlists', label: 'Watchlists', href: '/watchlists/' },
    { key: 'status', label: 'Status', href: '/status/' },
  ];
  if (sessionId) {
    items.splice(2, 0, {
      key: 'reports',
      label: 'Reports',
      href: `/session/${encodeURIComponent(sessionId)}/reports/`,
    });
  }
  return (
    <nav className="workspace-nav" aria-label="Workspace navigation">
      <ul>
        {items.map((item) => (
          <li key={item.key}>
            <Link
              href={item.href}
              className={active === item.key ? 'workspace-nav-link is-active' : 'workspace-nav-link'}
              aria-current={active === item.key ? 'page' : undefined}
            >
              {item.label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

export function WorkspaceMasthead({
  title,
  kicker,
  active,
  base,
  sessionId,
  subtitle,
}: {
  title: string;
  kicker: string;
  active: WorkspaceSection;
  base: BaseProps;
  sessionId?: string;
  subtitle?: string;
}) {
  return (
    <header className="session-hero">
      <div className="hero-rule">
        <BrandMark />
        <span>Read-only workspace</span>
        <span>Retained research</span>
      </div>
      <div className="hero-main">
        <div>
          <p className="hero-kicker">{kicker}</p>
          <h1>
            <span className="hero-title">{title}</span>
          </h1>
          {subtitle ? <p className="workspace-subtitle">{subtitle}</p> : null}
        </div>
        <div className="hero-account">
          <span>{base.currentUser}</span>
          <LogoutButton csrfToken={base.csrfToken} />
        </div>
      </div>
      <WorkspaceNav active={active} sessionId={sessionId} />
    </header>
  );
}

export function SessionMasthead({
  session,
  base,
}: {
  session: SessionView;
  base: BaseProps;
}) {
  const deploymentLabel = session.fixture ? 'Sanitized fixture' : 'Retained research';
  return (
    <header className="session-hero">
      <div className="hero-rule">
        <BrandMark />
        <span>{deploymentLabel}</span>
        <span>{session.universe_type}</span>
        <span>{session.session_id}</span>
      </div>
      <div className="hero-main">
        <div>
          <p className="hero-kicker">Retained session · {session.timestamps.request_time_ist}</p>
          <h1>
            <span className="hero-date">{formatSessionDate(session.timestamps.exchange_session)}</span>
            <span className="hero-title">After the close</span>
          </h1>
        </div>
        <div className="hero-account">
          <span>{base.currentUser}</span>
          <LogoutButton csrfToken={base.csrfToken} />
        </div>
      </div>
      <WorkspaceNav active="latest" sessionId={session.session_id} />
      {session.fixture ? (
        <p className="fixture-banner" role="note">
          Sanitized synthetic fixture for interface verification — not live market research or advice.
        </p>
      ) : null}
    </header>
  );
}

export function TimestampStrip({ session }: { session: SessionView }) {
  const facts = [
    ['Request time', session.timestamps.request_time_ist, 'scan.scan_timestamp'],
    ['Exchange session', session.timestamps.exchange_session, 'decision session'],
    ['Ranking cutoff', session.timestamps.ranking_cutoff, 'decision session close'],
    ['Price time', session.timestamps.price_time, 'decision session close'],
  ];
  return (
    <section className="timestamp-strip" aria-label="Session timing">
      {facts.map(([label, value, source]) => (
        <div key={label}>
          <span className="timestamp-label">{label}</span>
          <strong>{value}</strong>
          <span className="timestamp-source">{source}</span>
        </div>
      ))}
    </section>
  );
}

export function SessionBrief({ session }: { session: SessionView }) {
  const counts = session.counts;
  return (
    <section className="session-brief" aria-label="Session brief">
      <div className="brief-regime">
        <p className="eyebrow">Market regime</p>
        <h2>{displayValue(session.regime.label) ?? 'Unavailable'}</h2>
        <p className="brief-sub">
          {displayValue(session.regime.breadth_regime) ?? 'Unavailable'} ·{' '}
          {displayValue(session.regime.benchmark_median_return_20d) ?? 'Unavailable'} median 20D
        </p>
        <p className="brief-sub">
          Eligible {displayValue(counts.eligible_count) ?? 'Unavailable'} · Ineligible{' '}
          {displayValue(counts.ineligible_count) ?? 'Unavailable'} · Unknown{' '}
          {displayValue(counts.unknown_count) ?? 'Unavailable'}
        </p>
      </div>
      <dl className="brief-counts">
        <div>
          <dt>Scanned</dt>
          <dd>{displayValue(counts.total_stocks_scanned) ?? 'Unavailable'}</dd>
        </div>
        <div>
          <dt>Candidates</dt>
          <dd>{displayValue(counts.candidate_count) ?? 'Unavailable'}</dd>
        </div>
        <div>
          <dt>Watchlist</dt>
          <dd>{displayValue(counts.watchlist_count) ?? 'Unavailable'}</dd>
        </div>
        <div>
          <dt>Other rows</dt>
          <dd>{displayValue(counts.other_stock_count) ?? 'Unavailable'}</dd>
        </div>
      </dl>
    </section>
  );
}

export function ProvenancePanel({ session }: { session: SessionView }) {
  const provenance = session.provenance;
  const evidence = (provenance.universe_evidence ?? {}) as JsonRecord;
  const universeSources = Array.isArray(evidence.sources)
    ? evidence.sources.filter(
        (item): item is JsonRecord => Boolean(item) && typeof item === 'object',
      )
    : [];
  const windowStart = displayValue(evidence.window_start);
  const windowEnd = displayValue(evidence.window_end);
  const windowLabel =
    windowStart || windowEnd
      ? `${windowStart ?? 'Unavailable'} to ${windowEnd ?? 'Unavailable'}`
      : null;
  return (
    <aside className="provenance-panel" aria-label="Provenance">
      <p className="eyebrow">Provenance</p>
      <h2>What this page trusts</h2>
      <dl className="provenance-list">
        <div>
          <dt>Classification</dt>
          <dd>{session.classification}</dd>
        </div>
        <div>
          <dt>Retained file</dt>
          <dd>{displayValue(provenance.retained_file) ?? 'Unavailable'}</dd>
        </div>
        <div>
          <dt>Envelope schema</dt>
          <dd>{displayValue(provenance.source_envelope_schema) ?? 'Unavailable'}</dd>
        </div>
        <div>
          <dt>Scan schema</dt>
          <dd>{displayValue(provenance.source_scan_schema) ?? 'Unavailable'}</dd>
        </div>
        <div>
          <dt>Universe</dt>
          <dd>{displayValue(evidence.universe) ?? session.universe_type}</dd>
        </div>
        <div>
          <dt>Universe retrieved</dt>
          <dd>{displayValue(evidence.retrieved_at) ?? 'Unavailable'}</dd>
        </div>
        {windowLabel ? (
          <div>
            <dt>Universe window</dt>
            <dd>{windowLabel}</dd>
          </div>
        ) : null}
        {universeSources.length === 0 ? (
          <>
            <div>
              <dt>Universe source</dt>
              <dd>Unavailable</dd>
            </div>
            <div>
              <dt>Universe digest</dt>
              <dd className="hash">Unavailable</dd>
            </div>
          </>
        ) : (
          universeSources.map((source) => {
            const name = displayValue(source.name) ?? 'universe';
            return (
              <Fragment key={name}>
                <div>
                  <dt>Universe source ({name})</dt>
                  <dd>{displayValue(source.source_url) ?? 'Unavailable'}</dd>
                </div>
                <div>
                  <dt>Universe digest ({name})</dt>
                  <dd className="hash">
                    {displayValue(source.source_sha256) ?? 'Unavailable'}
                  </dd>
                </div>
              </Fragment>
            );
          })
        )}
        <div>
          <dt>Session record digest</dt>
          <dd className="hash">
            {displayValue(evidence.same_session_record_sha256) ?? 'Unavailable'}
          </dd>
        </div>
        <div>
          <dt>Decision-evidence handle</dt>
          <dd className="hash">
            {displayValue(provenance.decision_evidence_handle) ?? 'Unavailable'}
          </dd>
        </div>
        <div>
          <dt>Result identity</dt>
          <dd className="hash">
            {displayValue(provenance.result_identity_sha256) ?? 'Unavailable'}
          </dd>
        </div>
        <div>
          <dt>Runtime identity</dt>
          <dd className="hash">
            {displayValue(provenance.runtime_code_identity_sha256) ?? 'Unavailable'}
          </dd>
        </div>
        <div>
          <dt>Loader status</dt>
          <dd>{displayValue(provenance.loader_status) ?? 'Unavailable'}</dd>
        </div>
        <div>
          <dt>Storage-root hash</dt>
          <dd>{provenance.storage_root_hash_omitted ? 'Omitted from browser' : 'Not present'}</dd>
        </div>
      </dl>
      <p className="provenance-note">
        This browser displays retained engine values only. It does not fetch quotes, sample providers, or calculate
        rankings, prices, risk or advice.
      </p>
    </aside>
  );
}

export function BackLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link href={href} className="back-link">
      <span aria-hidden="true">←</span> {children}
    </Link>
  );
}

export function stateTone(state: string): string {
  if (state === 'VERIFIED' || state === 'SUCCEEDED') {
    return 'pass';
  }
  if (state === 'PROVISIONAL' || state === 'PARTIAL' || state === 'INSUFFICIENT_EVIDENCE') {
    return 'pending';
  }
  return 'fail';
}

export function FailureNotice({
  status,
  failure,
}: {
  status: string;
  failure: PublicFailure;
}) {
  const details = [
    ['Run failure', failure.run_failure_code],
    ['Historical fetch', failure.historical_fetch_code],
    ['Failure category', failure.failure_category],
    ['Validation reason', failure.validation_reason],
  ].filter((entry): entry is [string, string] => entry[1] !== null);
  return (
    <section className="data-alert" aria-label="Report failure details">
      <div>
        <span className="timestamp-label">Report status</span>
        <strong>{status}</strong>
      </div>
      <div>
        <span className="timestamp-label">Failure code</span>
        <strong role="alert">{failure.code}</strong>
      </div>
      {failure.months.length > 0 ? (
        <div>
          <span className="timestamp-label">Affected months</span>
          <strong>{failure.months.join(', ')}</strong>
        </div>
      ) : null}
      {details.length > 0 ? (
        <dl className="data-alert-details">
          {details.map(([label, value]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </section>
  );
}

export function CoverageMonthTable({
  months,
  label,
}: {
  months: CoverageMonthEvidence[];
  label: string;
}) {
  if (months.length === 0) {
    return <p className="empty-note">No month evidence was retained for this report.</p>;
  }
  return (
    // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
    <section className="table-scroll" aria-label={label} tabIndex={0}>
      <table className="shortlist-table coverage-table">
        <caption className="sr-only">{label}</caption>
        <thead>
          <tr>
            <th scope="col">Month</th>
            <th scope="col">State</th>
            <th scope="col" className="num">
              Rows
            </th>
            <th scope="col">Actual window (UTC)</th>
            <th scope="col">Checksum</th>
            <th scope="col">Policy and schedule</th>
            <th scope="col">Validation</th>
          </tr>
        </thead>
        <tbody>
          {months.map((month) => (
            <tr key={month.month}>
              <td>
                <strong>{formatMonthLabel(month.month)}</strong>
                <span className="subline">{month.month}</span>
              </td>
              <td>
                <StatusPill tone={stateTone(month.coverage_state)}>
                  {month.coverage_state}
                </StatusPill>
                {month.session_complete !== null ? (
                  <span className="subline">
                    {month.session_complete ? 'Session complete' : 'Session open'}
                  </span>
                ) : null}
              </td>
              <td className="num">
                {formatCount(month.row_count) ?? <Missing label="Rows unavailable" />}
              </td>
              <td>
                {month.actual_from_ts && month.actual_to_ts ? (
                  <>
                    <span className="instant-pair">
                      <time dateTime={month.actual_from_ts} title={month.actual_from_ts}>
                        {formatInstant(month.actual_from_ts, 'UTC') ?? month.actual_from_ts}
                      </time>
                      <span>to</span>
                      <time dateTime={month.actual_to_ts} title={month.actual_to_ts}>
                        {formatInstant(month.actual_to_ts, 'UTC') ?? month.actual_to_ts}
                      </time>
                    </span>
                    {month.data_cutoff ? (
                      <span className="subline">
                        Cutoff{' '}
                        <time dateTime={month.data_cutoff} title={month.data_cutoff}>
                          {formatInstant(month.data_cutoff, 'UTC') ?? month.data_cutoff}
                        </time>
                      </span>
                    ) : null}
                  </>
                ) : (
                  <Missing label="Actual window unavailable" />
                )}
              </td>
              <td>
                {month.checksum_sha256 ? (
                  <span className="digest" title={month.checksum_sha256}>
                    {month.checksum_sha256}
                  </span>
                ) : (
                  <Missing label="Checksum unavailable" />
                )}
              </td>
              <td>
                {month.validation_policy_version ? (
                  <span className="digest" title={month.validation_policy_version}>
                    {month.validation_policy_version}
                  </span>
                ) : month.coverage_state === 'PROVISIONAL' ? (
                  <span className="subline">Pending closed-month validation</span>
                ) : (
                  <Missing label="Policy unavailable" />
                )}
                {month.schedule_digest_sha256 ? (
                  <span className="subline digest" title={month.schedule_digest_sha256}>
                    Schedule {month.schedule_digest_sha256}
                  </span>
                ) : (
                  <span className="subline">
                    <Missing label="Schedule unavailable" />
                  </span>
                )}
              </td>
              <td>
                {month.validation_reason ? (
                  <span>{month.validation_reason}</span>
                ) : month.coverage_state === 'PROVISIONAL' ? (
                  <span className="subline">Provisional; not closed-month validated</span>
                ) : (
                  <Missing label="Validation reason unavailable" />
                )}
                {month.failure_category ? (
                  <span className="subline">{month.failure_category}</span>
                ) : month.coverage_state !== 'VERIFIED' &&
                  month.coverage_state !== 'PROVISIONAL' ? (
                  <span className="subline">No failure category retained</span>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
