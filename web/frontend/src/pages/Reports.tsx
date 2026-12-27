import { usePage } from '@inertiajs/react';
import {
  BackLink,
  IdentityRail,
  NestedValue,
  PageHead,
  StatusPill,
  WorkspaceMasthead,
} from '../components';
import {
  exportSessionHref,
  formatSessionDate,
  sessionHref,
  type BaseProps,
  type JsonRecord,
  type SessionView,
} from '../lib';

type ReportBlock<T> = {
  status: 'AVAILABLE' | 'UNAVAILABLE';
  reason: string | null;
} & T;

type ReportsProps = BaseProps & {
  session: SessionView;
  premarket: ReportBlock<{ data: JsonRecord | null }>;
  close_report: ReportBlock<{ text: string | null }>;
};

export default function Reports() {
  const { props } = usePage<ReportsProps>();
  const { session, premarket, close_report, ...base } = props;

  return (
    <>
      <PageHead title={`${session.session_id} reports`} />
      <IdentityRail />
      <a className="skip-link" href="#reports-main">
        Skip to reports
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title="Session reports"
          kicker={`${session.session_id} · ${formatSessionDate(session.timestamps.exchange_session)}`}
          active="reports"
          sessionId={session.session_id}
          base={base}
          subtitle="Sanitized premarket brief and close report rendered strictly as escaped text."
        />
        <main className="workspace-main" id="reports-main" tabIndex={-1}>
          <div className="detail-topbar">
            <BackLink href={sessionHref(session.session_id)}>Return to shortlist</BackLink>
            <div className="inline-actions">
              <a href={exportSessionHref(session.session_id, 'csv')} className="button button-quiet">
                Export CSV
              </a>
              <a href={exportSessionHref(session.session_id, 'json')} className="button button-quiet">
                Export JSON
              </a>
            </div>
          </div>

          <div className="workspace-split">
            <section className="workspace-section" aria-label="Premarket brief">
              <div className="group-heading">
                <div>
                  <h2>Premarket brief</h2>
                  <p>Structured JSON brief with sensitive keys and host paths stripped.</p>
                </div>
                <StatusPill tone={premarket.status === 'AVAILABLE' ? 'pass' : 'pending'}>
                  {premarket.status}
                </StatusPill>
              </div>
              {premarket.status === 'AVAILABLE' && premarket.data ? (
                <div className="report-card">
                  <NestedValue value={premarket.data} />
                </div>
              ) : (
                <p className="empty-note">
                  Premarket brief unavailable ({premarket.reason ?? 'NO_PREMARKET_REPORT'}).
                </p>
              )}
            </section>

            <section className="workspace-section" aria-label="Close report">
              <div className="group-heading">
                <div>
                  <h2>Close report</h2>
                  <p>Retained Markdown rendered safely as plain escaped text.</p>
                </div>
                <StatusPill tone={close_report.status === 'AVAILABLE' ? 'pass' : 'pending'}>
                  {close_report.status}
                </StatusPill>
              </div>
              {close_report.status === 'AVAILABLE' && close_report.text !== null ? (
                <pre className="report-pre">{close_report.text}</pre>
              ) : (
                <p className="empty-note">
                  Close report unavailable ({close_report.reason ?? 'NO_CLOSE_REPORT'}).
                </p>
              )}
            </section>
          </div>
        </main>
      </div>
    </>
  );
}
