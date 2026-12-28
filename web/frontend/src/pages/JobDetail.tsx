import { Link, usePage } from '@inertiajs/react';
import { useState } from 'react';
import {
  BackLink,
  DefinitionGrid,
  IdentityRail,
  NestedValue,
  PageHead,
  StatusPill,
  Value,
  WorkspaceMasthead,
} from '../components';
import {
  apiErrorText,
  auditEventTone,
  formatCount,
  formatTimestampPair,
  jobHref,
  jobStatusTone,
  postJson,
  type BaseProps,
  type JobAuditEvent,
  type JobRecord,
} from '../lib';

type JobDetailProps = BaseProps & {
  job: JobRecord | null;
  reason: string | null;
};

type CancelResponse = {
  status: string;
  reason: null;
  job: JobRecord;
};

function formatPairLabel(value: string | null | undefined): string | null {
  const pair = formatTimestampPair(value);
  if (!pair.ist) {
    return null;
  }
  return pair.utc ? `${pair.ist} · ${pair.utc}` : pair.ist;
}

function AuditEntry({ event }: { event: JobAuditEvent }) {
  const details = Object.entries(event.details ?? {});
  const pair = formatTimestampPair(event.created_at);
  return (
    <li>
      <div className="audit-event-head">
        <StatusPill tone={auditEventTone(event.event_type)}>
          {event.event_type}
        </StatusPill>
        <span className="audit-actor">{event.actor ?? 'worker'}</span>
      </div>
      <div className="audit-time">
        <time dateTime={event.created_at} title={event.created_at}>
          {pair.ist ?? event.created_at}
        </time>
        {pair.utc ? (
          <span className="subline">
            <time dateTime={event.created_at} title={event.created_at}>
              {pair.utc}
            </time>
          </span>
        ) : null}
      </div>
      {details.length > 0 ? (
        <dl className="audit-details">
          {details.map(([key, value]) => (
            <div key={key}>
              <dt>{key.replaceAll('_', ' ')}</dt>
              <dd>
                <Value value={value} />
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
    </li>
  );
}

export default function JobDetail() {
  const { props } = usePage<JobDetailProps>();
  const { job: initialJob, reason, ...base } = props;
  const [job, setJob] = useState<JobRecord | null>(initialJob);
  const [cancelLoading, setCancelLoading] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  if (!job) {
    return (
      <>
        <PageHead title="Job unavailable" />
        <IdentityRail />
        <a className="skip-link" href="#job-main">
          Skip to job
        </a>
        <div className="desk-shell">
          <WorkspaceMasthead
            title="Job unavailable"
            kicker="Research jobs"
            active="jobs"
            base={base}
            subtitle="This job reference is not available to the signed-in owner."
          />
          <main className="workspace-main" id="job-main" tabIndex={-1}>
            <div className="detail-topbar">
              <BackLink href="/jobs/">Return to jobs</BackLink>
            </div>
            <section className="snapshot-state" aria-labelledby="job-unavailable">
              <div className="group-heading">
                <div>
                  <h2 id="job-unavailable">Job unavailable</h2>
                  <p>
                    No job details are shown. Jobs are strictly isolated by owner
                    and unknown or other-owner references return not found.
                  </p>
                </div>
                <StatusPill tone="fail">UNAVAILABLE</StatusPill>
              </div>
              <p className="empty-note">
                Reason code:{' '}
                <code data-testid="job-reason">{reason ?? 'JOB_NOT_FOUND'}</code>
              </p>
            </section>
          </main>
        </div>
      </>
    );
  }

  const events = job.audit_events ?? [];
  const canCancel =
    (job.status === 'QUEUED' || job.status === 'RUNNING') && !job.cancel_requested;
  const parameterEntries = Object.entries(job.parameters ?? {});
  const requestEntries: Array<[string, unknown]> = [
    ['Operation', `${job.operation_label} (${job.operation})`],
    ['Job ID', job.id],
    ['Status', job.status],
    ['Provider impact', job.provider_impact ? 'Required' : 'None'],
    ['Execution mode', job.execution_mode],
    [
      'Confirmation',
      job.provider_impact
        ? job.confirmed_at
          ? formatPairLabel(job.confirmed_at)
          : 'Not confirmed'
        : 'Not required (no provider impact)',
    ],
    ['Idempotency key', job.idempotency_key],
    ['Progress', `${job.progress_percent}% · ${job.progress_message || 'No message'}`],
    ['Attempt count', job.attempt_count],
    ['Worker ID', job.worker_id || 'No worker assigned'],
    [
      'Lease expiry',
      job.lease_expires_at
        ? formatPairLabel(job.lease_expires_at)
        : 'No active lease',
    ],
    ['Created', formatPairLabel(job.created_at)],
    [
      'Started',
      job.started_at ? formatPairLabel(job.started_at) : 'Not started',
    ],
    [
      'Finished',
      job.finished_at ? formatPairLabel(job.finished_at) : 'Not finished',
    ],
    ['Updated', formatPairLabel(job.updated_at)],
  ];
  if (parameterEntries.length === 0) {
    requestEntries.push(['Parameters', 'None for this operation']);
  } else {
    for (const [key, value] of parameterEntries) {
      requestEntries.push([key, value]);
    }
  }
  const resultEntries = Object.keys(job.result_summary ?? {}).length > 0;
  const progressWidth = Math.max(0, Math.min(100, job.progress_percent));

  async function handleCancel() {
    if (!job) {
      return;
    }
    setCancelLoading(true);
    setActionError(null);
    setActionNotice(null);
    try {
      const result = await postJson<CancelResponse>(
        `/api/jobs/${encodeURIComponent(job.id)}/cancel`,
        base.csrfToken,
        {},
      );
      if (
        (result.status === 200 || result.status === 202) &&
        result.data &&
        'job' in result.data
      ) {
        const payload = result.data as CancelResponse;
        setJob(payload.job);
        setActionNotice(
          payload.status === 'CANCELLED'
            ? 'Job cancelled.'
            : 'Cancellation requested; the worker will stop cooperatively.',
        );
      } else {
        setActionError(apiErrorText(result.data, 'Could not cancel job.'));
      }
    } catch {
      setActionError('Cancel request failed. Check your connection and try again.');
    } finally {
      setCancelLoading(false);
    }
  }

  return (
    <>
      <PageHead title={`Job ${job.id.slice(0, 8)}`} />
      <IdentityRail />
      <a className="skip-link" href="#job-main">
        Skip to job
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title={`Job ${job.id.slice(0, 8)}`}
          kicker={`${job.operation_label} · ${job.operation}`}
          active="jobs"
          base={base}
          subtitle="Owner-scoped job lifecycle, bounded parameters, explicit provider-impact confirmation state, progress, result summary and audit trail."
        />
        <main className="workspace-main" id="job-main" tabIndex={-1}>
          <div className="detail-topbar">
            <BackLink href="/jobs/">Return to jobs</BackLink>
            <div className="inline-actions">
              <Link href={jobHref(job.id)} className="button button-quiet">
                Refresh status
              </Link>
              {canCancel ? (
                <button
                  type="button"
                  className="button button-quiet button-danger"
                  onClick={handleCancel}
                  disabled={cancelLoading}
                >
                  {cancelLoading ? 'Cancelling…' : 'Cancel job'}
                </button>
              ) : null}
            </div>
          </div>

          {actionError ? (
            <p className="form-error" role="alert">
              {actionError}
            </p>
          ) : null}
          {actionNotice ? (
            <output className="snapshot-note">{actionNotice}</output>
          ) : null}
          {job.error_code || job.error_message ? (
            <section className="data-alert" aria-label="Job failure">
              <div>
                <span className="timestamp-label">Error code</span>
                <strong>{job.error_code || 'UNCLASSIFIED_FAILURE'}</strong>
              </div>
              <div>
                <span className="timestamp-label">Sanitized error</span>
                <strong>{job.error_message || 'No safe error message retained.'}</strong>
              </div>
            </section>
          ) : null}

          <section className="workspace-summary-strip" aria-label="Job summary">
            <div>
              <span className="timestamp-label">Status</span>
              <strong>{job.status}</strong>
            </div>
            <div>
              <span className="timestamp-label">Progress</span>
              <strong>{formatCount(job.progress_percent) ?? '0'}%</strong>
            </div>
            <div>
              <span className="timestamp-label">Attempts</span>
              <strong>{job.attempt_count}</strong>
            </div>
            <div>
              <span className="timestamp-label">Provider impact</span>
              <strong>{job.provider_impact ? 'Required' : 'None'}</strong>
            </div>
          </section>

          <section className="progress-panel" aria-label="Job progress">
            <div className="group-heading">
              <div>
                <h2>Execution progress</h2>
                <p>{job.progress_message || 'No progress message retained yet.'}</p>
              </div>
              <StatusPill tone={jobStatusTone(job.status)}>{job.status}</StatusPill>
            </div>
            <progress
              className="progress-track"
              aria-label="Job progress"
              max={100}
              value={progressWidth}
            />
            <div className="progress-meta">
              <span>
                Execution mode{' '}
                <span className="mode-badge">{job.execution_mode}</span>
              </span>
              <span>Attempt {job.attempt_count}</span>
              {job.cancel_requested ? (
                <span className="cancel-note">Cancellation requested</span>
              ) : null}
            </div>
            {job.execution_mode === 'SANDBOXED_FIXTURE' ? (
              <p className="snapshot-note" role="note">
                Sandboxed fixture execution only. No live provider HTTP call,
                broker action, order or GTT change is performed.
              </p>
            ) : (
              <p className="snapshot-note" role="note">
                Execution mode {job.execution_mode} is not available for live
                provider work in this web app.
              </p>
            )}
          </section>

          <section className="workspace-section" aria-label="Job request">
            <div className="group-heading">
              <div>
                <h2>Job request</h2>
                <p>
                  Canonical allowlisted parameters and sanitized lifecycle state.
                  Timestamps show IST and UTC together.
                </p>
              </div>
            </div>
            <DefinitionGrid entries={requestEntries} />
          </section>

          <section className="shortlist-group" aria-label="Job result">
            <div className="group-heading">
              <div>
                <h2>Result summary</h2>
                <p>
                  Sanitized execution summary; values are never filled when the
                  worker has not completed.
                </p>
              </div>
              <span className="group-count">
                {resultEntries ? 'Recorded' : 'Not available yet'}
              </span>
            </div>
            {resultEntries ? (
              <div className="report-card">
                <NestedValue value={job.result_summary} />
              </div>
            ) : (
              <p className="empty-note">
                No result summary has been recorded for this job state.
              </p>
            )}
          </section>

          <section className="shortlist-group" aria-label="Job audit trail">
            <div className="group-heading">
              <div>
                <h2>Audit trail</h2>
                <p>
                  Append-only event trail for preview, queueing, duplicate
                  rejection, execution progress, cancellation and recovery.
                </p>
              </div>
              <span className="group-count">
                {events.length} event{events.length === 1 ? '' : 's'}
              </span>
            </div>
            {events.length === 0 ? (
              <p className="empty-note">No audit events were retained for this job.</p>
            ) : (
              <ol className="audit-timeline">
                {events.map((event) => (
                  <AuditEntry key={event.id} event={event} />
                ))}
              </ol>
            )}
          </section>
        </main>
      </div>
    </>
  );
}
