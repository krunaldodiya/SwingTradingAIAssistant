import { usePage } from '@inertiajs/react';
import { IdentityRail, Missing, PageHead, StatusPill, WorkspaceMasthead } from '../components';
import {
  formatTimestampPair,
  type BaseProps,
  type IntelligenceResult,
  type QualificationGate,
} from '../lib';

type IntelligenceProps = BaseProps & {
  intelligence: IntelligenceResult;
};

const CAPABILITY_LABELS: Record<string, string> = {
  events_news_conditions: 'Events, news & conditions',
  regime_signal_decay_monitoring: 'Regime & signal-decay monitoring',
  general_research: 'General research',
};

function capabilityLabel(capability: string): string {
  return CAPABILITY_LABELS[capability] ?? capability;
}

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

export function GatesTable({ gates }: { gates: QualificationGate[] }) {
  return (
    <>
      {gates.length === 0 ? (
        <p className="empty-note">No qualification gates were retained.</p>
      ) : (
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        <section className="table-scroll" aria-label="Qualification gates table" tabIndex={0}>
          <table className="shortlist-table gates-table">
            <caption className="sr-only">Capability qualification gates</caption>
            <thead>
              <tr>
                <th scope="col">Capability</th>
                <th scope="col">Qualification</th>
                <th scope="col">Status</th>
                <th scope="col">Reason</th>
                <th scope="col">Detail</th>
              </tr>
            </thead>
            <tbody>
              {gates.map((gate) => (
                <tr key={gate.capability}>
                  <td>
                    <strong>{capabilityLabel(gate.capability)}</strong>
                    <span className="subline">{gate.capability}</span>
                  </td>
                  <td>{gate.qualification}</td>
                  <td>
                    <StatusPill tone={gate.status === 'QUALIFIED' ? 'pass' : 'fail'}>
                      {gate.status}
                    </StatusPill>
                  </td>
                  <td>
                    <code>{gate.reason_code}</code>
                    <span className="subline">{gate.label}</span>
                  </td>
                  <td>{gate.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </>
  );
}

export function SeverityPill({ severity }: { severity: string }) {
  const tone =
    severity === 'CRITICAL' || severity === 'WARNING'
      ? 'fail'
      : severity === 'INFO'
        ? 'pending'
        : 'other';
  return <StatusPill tone={tone}>{severity}</StatusPill>;
}

export default function Intelligence() {
  const { props } = usePage<IntelligenceProps>();
  const { intelligence: result, ...base } = props;
  const snapshot = result.snapshot;
  const gates = result.gates ?? snapshot?.gates ?? [];
  const withheld = snapshot?.withheld_counts;
  const withheldTotal =
    (withheld?.evidence ?? 0) +
    (withheld?.alternative_explanations ?? 0) +
    (withheld?.alerts ?? 0);

  return (
    <>
      <PageHead title="Intelligence" />
      <IdentityRail />
      <a className="skip-link" href="#intelligence-main">
        Skip to intelligence
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title="Intelligence"
          kicker="Qualified evidence & alerts · read only"
          active="intelligence"
          base={base}
          subtitle="Dated evidence, alternative explanations and alerts are shown ONLY when qualified. Unqualified events/news/conditions (#571) and regime/signal-decay monitoring (#567) remain explicitly UNAVAILABLE by default. No promotion actions exist in this UI."
        />
        <main className="workspace-main" id="intelligence-main" tabIndex={-1}>
          <section className="workspace-section" aria-label="Qualification gates">
            <div className="group-heading">
              <div>
                <h2>Qualification gates</h2>
                <p>
                  Phase 4–5 qualification gates control every intelligence section.
                  Unavailable gates suppress content even if an unqualified item is
                  present in a snapshot.
                </p>
              </div>
              <span className="group-count">{gates.length} gates</span>
            </div>
            <GatesTable gates={gates} />
          </section>

          {result.status !== 'AVAILABLE' || !snapshot ? (
            <section className="snapshot-state" aria-labelledby="intelligence-unavailable">
              <div className="group-heading">
                <div>
                  <h2 id="intelligence-unavailable">Intelligence snapshot unavailable</h2>
                  <p>
                    No qualified intelligence snapshot is available. Unqualified
                    capabilities stay explicitly unavailable and no evidence, alerts or
                    monitoring claims are fabricated.
                  </p>
                </div>
                <StatusPill tone="fail">UNAVAILABLE</StatusPill>
              </div>
              <p className="empty-note">
                Reason code:{' '}
                <code data-testid="intelligence-reason">
                  {result.reason ?? 'NO_RETAINED_INTELLIGENCE'}
                </code>
              </p>
            </section>
          ) : (
            <>
              <div className="detail-topbar">
                <span className="subline data-provenance">
                  Qualified snapshot · {snapshot.classification} · as of{' '}
                  <TimestampCell value={snapshot.as_of} />
                </span>
                <a href="/api/intelligence" className="text-link">
                  Intelligence JSON
                </a>
              </div>
              {snapshot.classification === 'SANITIZED_SYNTHETIC_FIXTURE' ? (
                <p className="fixture-banner" role="note">
                  Sanitized synthetic intelligence fixture for interface verification —
                  not live news, events, conditions or advice.
                </p>
              ) : null}
              {withheldTotal > 0 ? (
                <p className="snapshot-note" role="note">
                  {withheldTotal} unqualified or gate-blocked item
                  {withheldTotal === 1 ? '' : 's'} withheld from display
                  {withheld
                    ? ` (evidence ${withheld.evidence ?? 0}, explanations ${
                        withheld.alternative_explanations ?? 0
                      }, alerts ${withheld.alerts ?? 0})`
                    : ''}
                  .
                </p>
              ) : null}

              <section className="shortlist-group" aria-label="Dated evidence">
                <div className="group-heading">
                  <div>
                    <h2>Dated evidence</h2>
                    <p>Only qualified, dated retained evidence is listed.</p>
                  </div>
                  <span className="group-count">
                    {snapshot.evidence.length} item
                    {snapshot.evidence.length === 1 ? '' : 's'}
                  </span>
                </div>
                {snapshot.evidence.length === 0 ? (
                  <p className="empty-note">
                    No qualified dated evidence is available.
                  </p>
                ) : (
                  // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                  <section className="table-scroll" aria-label="Dated evidence table" tabIndex={0}>
                    <table className="shortlist-table evidence-table">
                      <caption className="sr-only">Qualified dated evidence</caption>
                      <thead>
                        <tr>
                          <th scope="col">Evidence</th>
                          <th scope="col">Capability</th>
                          <th scope="col">Observed</th>
                          <th scope="col">Source</th>
                          <th scope="col">Summary</th>
                        </tr>
                      </thead>
                      <tbody>
                        {snapshot.evidence.map((item) => (
                          <tr key={item.id}>
                            <td>
                              <strong>{item.title}</strong>
                              <span className="subline">{item.id}</span>
                            </td>
                            <td>{capabilityLabel(item.capability)}</td>
                            <td>
                              <TimestampCell value={item.observed_at} />
                            </td>
                            <td>{item.source_label}</td>
                            <td>{item.summary}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </section>
                )}
              </section>

              <section className="shortlist-group" aria-label="Alternative explanations">
                <div className="group-heading">
                  <div>
                    <h2>Alternative explanations</h2>
                    <p>
                      Qualified alternative interpretations tied to retained evidence
                      references; no single narrative is presented as certain.
                    </p>
                  </div>
                  <span className="group-count">
                    {snapshot.alternative_explanations.length} item
                    {snapshot.alternative_explanations.length === 1 ? '' : 's'}
                  </span>
                </div>
                {snapshot.alternative_explanations.length === 0 ? (
                  <p className="empty-note">
                    No qualified alternative explanations are available.
                  </p>
                ) : (
                  // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                  <section className="table-scroll" aria-label="Alternative explanations table" tabIndex={0}>
                    <table className="shortlist-table compact-table">
                      <thead>
                        <tr>
                          <th scope="col">Topic</th>
                          <th scope="col">Capability</th>
                          <th scope="col">Explanation</th>
                          <th scope="col">Evidence refs</th>
                        </tr>
                      </thead>
                      <tbody>
                        {snapshot.alternative_explanations.map((item) => (
                          <tr key={item.id}>
                            <td>
                              <strong>{item.topic}</strong>
                              <span className="subline">{item.id}</span>
                            </td>
                            <td>{capabilityLabel(item.capability)}</td>
                            <td>{item.explanation}</td>
                            <td>{item.evidence_refs.join(', ') || 'None'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </section>
                )}
              </section>

              <section className="shortlist-group" aria-label="Intelligence alerts">
                <div className="group-heading">
                  <div>
                    <h2>Alerts</h2>
                    <p>Only qualified alerts are displayed; no alert-action controls exist.</p>
                  </div>
                  <span className="group-count">
                    {snapshot.alerts.length} alert
                    {snapshot.alerts.length === 1 ? '' : 's'}
                  </span>
                </div>
                {snapshot.alerts.length === 0 ? (
                  <p className="empty-note">No qualified alerts are available.</p>
                ) : (
                  // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                  <section className="table-scroll" aria-label="Intelligence alerts table" tabIndex={0}>
                    <table className="shortlist-table compact-table">
                      <thead>
                        <tr>
                          <th scope="col">Severity</th>
                          <th scope="col">Alert</th>
                          <th scope="col">Capability</th>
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
                            <td>{capabilityLabel(alert.capability ?? '')}</td>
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
