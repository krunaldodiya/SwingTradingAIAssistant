import { usePage } from '@inertiajs/react';
import { IdentityRail, Missing, PageHead, StatusPill, WorkspaceMasthead } from '../components';
import { formatTimestampPair, type BaseProps, type MonitoringResult } from '../lib';
import { GatesTable, SeverityPill } from './Intelligence';

type MonitoringProps = BaseProps & {
  monitoring: MonitoringResult;
};

function TimestampCell({ value }: { value: string | null | undefined }) {
  const pair = formatTimestampPair(value);
  if (!pair.ist) {
    return <Missing label="Timestamp unavailable" />;
  }
  return (
    <>
      <time dateTime={value ?? undefined} title={value ?? undefined}>
        {pair.ist}
      </time>
      {pair.utc ? (
        <span className="subline">
          <time dateTime={value ?? undefined} title={value ?? undefined}>
            {pair.utc}
          </time>
        </span>
      ) : null}
    </>
  );
}

function monitoringTone(status: string): string {
  if (status === 'OK') {
    return 'pass';
  }
  if (status === 'WARNING') {
    return 'pending';
  }
  return 'fail';
}

export default function Monitoring() {
  const { props } = usePage<MonitoringProps>();
  const { monitoring: result, ...base } = props;
  const snapshot = result.snapshot;
  const gates = result.gates ?? (snapshot ? [snapshot.gate] : []);
  const withheld = snapshot?.withheld_counts;
  const withheldTotal = (withheld?.statuses ?? 0) + (withheld?.alerts ?? 0);

  return (
    <>
      <PageHead title="Monitoring" />
      <IdentityRail />
      <a className="skip-link" href="#monitoring-main">
        Skip to monitoring
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title="Monitoring"
          kicker="Regime & signal-decay monitoring · qualification gated"
          active="monitoring"
          base={base}
          subtitle="Monitoring statuses and alerts are displayed only when the #567 regime/signal-decay qualification gate is satisfied. The gate stays explicitly UNAVAILABLE by default. No promotion, trading or alert-action controls exist."
        />
        <main className="workspace-main" id="monitoring-main" tabIndex={-1}>
          <section className="workspace-section" aria-label="Monitoring qualification gate">
            <div className="group-heading">
              <div>
                <h2>Monitoring qualification gate</h2>
                <p>
                  Regime and signal-decay monitoring (#567) is gated independently;
                  unqualified monitoring statuses and alerts are withheld.
                </p>
              </div>
              <span className="group-count">{gates.length} gate</span>
            </div>
            <GatesTable gates={gates} />
          </section>

          {result.status !== 'AVAILABLE' || !snapshot ? (
            <section className="snapshot-state" aria-labelledby="monitoring-unavailable">
              <div className="group-heading">
                <div>
                  <h2 id="monitoring-unavailable">Monitoring snapshot unavailable</h2>
                  <p>
                    No qualified monitoring snapshot is available. The #567 gate stays
                    explicitly unavailable and no monitoring status is fabricated.
                  </p>
                </div>
                <StatusPill tone="fail">UNAVAILABLE</StatusPill>
              </div>
              <p className="empty-note">
                Reason code:{' '}
                <code data-testid="monitoring-reason">
                  {result.reason ?? 'NO_RETAINED_MONITORING'}
                </code>
              </p>
            </section>
          ) : (
            <>
              <div className="detail-topbar">
                <span className="subline data-provenance">
                  Monitoring snapshot · {snapshot.classification} · as of{' '}
                  <TimestampCell value={snapshot.as_of} />
                </span>
                <a href="/api/monitoring" className="text-link">
                  Monitoring JSON
                </a>
              </div>
              {snapshot.classification === 'SANITIZED_SYNTHETIC_FIXTURE' ? (
                <p className="fixture-banner" role="note">
                  Sanitized synthetic monitoring fixture for interface verification —
                  not live regime monitoring or advice.
                </p>
              ) : null}
              {withheldTotal > 0 ? (
                <p className="snapshot-note" role="note">
                  {withheldTotal} unqualified or gate-blocked monitoring item
                  {withheldTotal === 1 ? '' : 's'} withheld from display.
                </p>
              ) : null}

              <section className="shortlist-group" aria-label="Monitoring statuses">
                <div className="group-heading">
                  <div>
                    <h2>Monitoring statuses</h2>
                    <p>
                      Statuses are shown only when both the #567 gate and the row are
                      qualified.
                    </p>
                  </div>
                  <span className="group-count">
                    {snapshot.statuses.length} status
                    {snapshot.statuses.length === 1 ? '' : 'es'}
                  </span>
                </div>
                {snapshot.statuses.length === 0 ? (
                  <p className="empty-note">
                    No qualified monitoring statuses are available.
                  </p>
                ) : (
                  // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                  <section className="table-scroll" aria-label="Monitoring statuses table" tabIndex={0}>
                    <table className="shortlist-table monitoring-table">
                      <caption className="sr-only">Qualified monitoring statuses</caption>
                      <thead>
                        <tr>
                          <th scope="col">Monitor</th>
                          <th scope="col">Status</th>
                          <th scope="col">Observed</th>
                          <th scope="col">Detail</th>
                        </tr>
                      </thead>
                      <tbody>
                        {snapshot.statuses.map((status) => (
                          <tr key={status.id}>
                            <td>
                              <strong>{status.name}</strong>
                              <span className="subline">{status.id}</span>
                            </td>
                            <td>
                              <StatusPill tone={monitoringTone(status.status)}>
                                {status.status}
                              </StatusPill>
                            </td>
                            <td>
                              <TimestampCell value={status.observed_at} />
                            </td>
                            <td>{status.detail}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </section>
                )}
              </section>

              <section className="shortlist-group" aria-label="Monitoring alerts">
                <div className="group-heading">
                  <div>
                    <h2>Monitoring alerts</h2>
                    <p>Qualified alerts only; no promotion or alert-action controls.</p>
                  </div>
                  <span className="group-count">
                    {snapshot.alerts.length} alert
                    {snapshot.alerts.length === 1 ? '' : 's'}
                  </span>
                </div>
                {snapshot.alerts.length === 0 ? (
                  <p className="empty-note">No qualified monitoring alerts are available.</p>
                ) : (
                  // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                  <section className="table-scroll" aria-label="Monitoring alerts table" tabIndex={0}>
                    <table className="shortlist-table compact-table">
                      <thead>
                        <tr>
                          <th scope="col">Severity</th>
                          <th scope="col">Alert</th>
                          <th scope="col">Observed</th>
                          <th scope="col">Detail</th>
                        </tr>
                      </thead>
                      <tbody>
                        {snapshot.alerts.map((alert) => (
                          <tr key={alert.id}>
                            <td>
                              <SeverityPill severity={alert.severity} />
                            </td>
                            <td>
                              <strong>{alert.title}</strong>
                              <span className="subline">{alert.id}</span>
                            </td>
                            <td>
                              <TimestampCell value={alert.observed_at} />
                            </td>
                            <td>{alert.detail}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </section>
                )}
              </section>

              <p className="snapshot-note" role="note">
                {snapshot.disclosure}
              </p>
            </>
          )}
        </main>
      </div>
    </>
  );
}
