import { usePage } from '@inertiajs/react';
import {
  IdentityRail,
  NestedValue,
  PageHead,
  StatusPill,
  WorkspaceMasthead,
} from '../components';
import type { BaseProps, JsonRecord } from '../lib';

type StatusProps = BaseProps & {
  archiveSummary: {
    total: number;
    available: number;
    unavailable: number;
    truncated: boolean;
    gaps: Array<{ session_id: string; reason: string | null }>;
  };
  timerStatus: {
    status: 'AVAILABLE' | 'UNAVAILABLE';
    reason: string | null;
    message: string | null;
    data: JsonRecord | null;
  };
};

export default function Status() {
  const { props } = usePage<StatusProps>();
  const { archiveSummary, timerStatus, ...base } = props;

  return (
    <>
      <PageHead title="Workspace status" />
      <IdentityRail />
      <a className="skip-link" href="#status-main">
        Skip to status
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title="Workspace status"
          kicker="Read-only diagnostics"
          active="status"
          base={base}
          subtitle="Reports retained archive health and optional timer status snapshots without invoking systemctl or modifying jobs."
        />
        <main className="workspace-main" id="status-main" tabIndex={-1}>
          <section className="workspace-summary-strip" aria-label="Archive health">
            <div>
              <span className="timestamp-label">Total indexed</span>
              <strong>{archiveSummary.total}</strong>
            </div>
            <div>
              <span className="timestamp-label">Available</span>
              <strong>{archiveSummary.available}</strong>
            </div>
            <div>
              <span className="timestamp-label">Unavailable gaps</span>
              <strong>{archiveSummary.unavailable}</strong>
            </div>
            <div>
              <span className="timestamp-label">Timer snapshot</span>
              <strong>{timerStatus.status}</strong>
            </div>
          </section>

          <section className="workspace-section" aria-label="Timer snapshot">
            <div className="group-heading">
              <h2>Timer status snapshot</h2>
              <StatusPill tone={timerStatus.status === 'AVAILABLE' ? 'pass' : 'pending'}>
                {timerStatus.status}
              </StatusPill>
            </div>
            {timerStatus.status === 'AVAILABLE' && timerStatus.data ? (
              <div className="report-card">
                <NestedValue value={timerStatus.data} />
              </div>
            ) : (
              <p className="empty-note">
                {timerStatus.message ?? 'Timer snapshot unavailable.'} (
                {timerStatus.reason ?? 'TIMER_STATUS_UNAVAILABLE'})
              </p>
            )}
          </section>

          <section className="shortlist-group" aria-label="Archive gaps">
            <div className="group-heading">
              <h2>Retained archive gaps</h2>
              <span className="group-count">{archiveSummary.gaps.length} gaps</span>
            </div>
            {archiveSummary.gaps.length === 0 ? (
              <p className="empty-note">No malformed or unreadable session files detected.</p>
            ) : (
              <table className="shortlist-table">
                <thead>
                  <tr>
                    <th scope="col">Session ID</th>
                    <th scope="col">Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {archiveSummary.gaps.map((gap) => (
                    <tr key={gap.session_id}>
                      <td>{gap.session_id}</td>
                      <td>{gap.reason ?? 'UNAVAILABLE_RETAINED_SESSION'}</td>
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
