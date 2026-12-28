import { Link, usePage } from '@inertiajs/react';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { IdentityRail, PageHead, StatusPill, WorkspaceMasthead } from '../components';
import {
  apiErrorText,
  formatCount,
  formatTimestampPair,
  jobHref,
  jobStatusTone,
  postJson,
  type BacktestFormOptions,
  type BaseProps,
  type JobApiError,
  type JobPreviewResponse,
  type JobRecord,
  type JobReference,
} from '../lib';

type BacktestsProps = BaseProps & {
  jobs: JobRecord[];
  truncated: boolean;
  options: BacktestFormOptions;
  retainedStatus: string;
  retainedReason: string | null;
};

type CreateResponse = {
  status: string;
  reason: null;
  job: JobRecord;
};

function cashLabel(value: number): string {
  const lakh = value / 100_000;
  return `₹${formatCount(value) ?? value} (₹${lakh}L)`;
}

function TimestampCell({ value }: { value: string | null | undefined }) {
  const pair = formatTimestampPair(value);
  if (!pair.ist) {
    return <span className="subline">Unavailable</span>;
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

export default function Backtests() {
  const { props } = usePage<BacktestsProps>();
  const { jobs: initialJobs, truncated, options, retainedStatus, retainedReason, ...base } =
    props;
  const [jobs, setJobs] = useState<JobRecord[]>(initialJobs);
  const [profile, setProfile] = useState(options.default_profile);
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [startingCash, setStartingCash] = useState(String(options.default_cash_inr));
  const [costBps, setCostBps] = useState(String(options.default_cost_bps));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [createdJobId, setCreatedJobId] = useState<string | null>(null);
  const [duplicateJob, setDuplicateJob] = useState<JobReference | null>(null);

  async function handleRun(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    setCreatedJobId(null);
    setDuplicateJob(null);
    const parameters = {
      profile,
      from_date: fromDate,
      to_date: toDate,
      starting_cash_inr: Number(startingCash),
      cost_bps: Number(costBps),
    };
    try {
      const previewResult = await postJson<JobPreviewResponse>(
        '/api/jobs/preview',
        base.csrfToken,
        { operation: 'backtest_run', parameters },
      );
      if (
        previewResult.status !== 200 ||
        !previewResult.data ||
        !('impact_preview' in previewResult.data)
      ) {
        setError(apiErrorText(previewResult.data, 'Backtest preview failed.'));
        return;
      }
      const preview = previewResult.data as JobPreviewResponse;
      if (preview.duplicate && preview.existing_job) {
        setDuplicateJob(preview.existing_job);
        setError('An identical backtest request already exists.');
        return;
      }
      const createResult = await postJson<CreateResponse>(
        '/api/jobs',
        base.csrfToken,
        { operation: 'backtest_run', parameters },
      );
      if (
        (createResult.status === 200 || createResult.status === 201) &&
        createResult.data &&
        'job' in createResult.data
      ) {
        const created = (createResult.data as CreateResponse).job;
        setJobs((current) => [
          created,
          ...current.filter((item) => item.id !== created.id),
        ]);
        setNotice('Backtest job queued. Execution remains SANDBOXED_FIXTURE replay only.');
        setCreatedJobId(created.id);
      } else if (createResult.status === 409) {
        const conflict = createResult.data as JobApiError | null;
        setDuplicateJob(conflict?.existing_job ?? null);
        setError(apiErrorText(createResult.data, 'Duplicate backtest request rejected.'));
      } else {
        setError(apiErrorText(createResult.data, 'Backtest job could not be queued.'));
      }
    } catch {
      setError('Backtest request failed. Check your connection and try again.');
    } finally {
      setBusy(false);
    }
  }

  const activeCount = jobs.filter(
    (job) => job.status === 'QUEUED' || job.status === 'RUNNING',
  ).length;
  const completedCount = jobs.filter((job) => job.status === 'COMPLETED').length;

  return (
    <>
      <PageHead title="Backtests" />
      <IdentityRail />
      <a className="skip-link" href="#backtests-main">
        Skip to backtests
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title="Backtests"
          kicker="Reproducible historical evaluation"
          active="backtests"
          base={base}
          subtitle="Queue a bounded backtest through the CSRF and duplicate-protected job API, then inspect the immutable retained report. This web slice replays a retained SANDBOXED_FIXTURE only — it never pretends live engine execution or provider activity."
        />
        <main className="workspace-main" id="backtests-main" tabIndex={-1}>
          {retainedStatus !== 'AVAILABLE' ? (
            <p className="fixture-banner" role="note">
              Retained backtest fixture unavailable ({retainedReason ?? 'NO_RETAINED_BACKTEST_REPORT'}). New
              backtest jobs fail closed until an evaluation snapshot is available.
            </p>
          ) : (
            <p className="snapshot-note" role="note">
              Retained evaluation snapshot available — execution is SANDBOXED_FIXTURE
              replay only, not live engine output.
            </p>
          )}

          <section className="workspace-summary-strip" aria-label="Backtest summary">
            <div>
              <span className="timestamp-label">Backtest jobs</span>
              <strong>{jobs.length}</strong>
            </div>
            <div>
              <span className="timestamp-label">Active</span>
              <strong>{activeCount}</strong>
            </div>
            <div>
              <span className="timestamp-label">Completed</span>
              <strong>{completedCount}</strong>
            </div>
            <div>
              <span className="timestamp-label">Execution mode</span>
              <strong className="summary-mode">SANDBOXED_FIXTURE</strong>
            </div>
          </section>

          <section className="workspace-section" aria-label="Run a backtest">
            <div className="group-heading">
              <div>
                <h2>Run a bounded backtest</h2>
                <p>
                  Inclusive exchange dates, registered profile excluding V5, ₹10L or
                  ₹25L preset and bounded round-trip cost. Duplicate identical
                  requests are rejected.
                </p>
              </div>
              <span className="group-count">{options.execution_mode}</span>
            </div>
            <form className="jobs-form" onSubmit={handleRun}>
              <div className="field">
                <label htmlFor="backtest-profile">Registered profile</label>
                <select
                  id="backtest-profile"
                  value={profile}
                  onChange={(event) => setProfile(event.target.value)}
                >
                  {options.profiles.map((value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="backtest-from-date">From date</label>
                <input
                  id="backtest-from-date"
                  name="from_date"
                  type="date"
                  value={fromDate}
                  onChange={(event) => setFromDate(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="backtest-to-date">To date</label>
                <input
                  id="backtest-to-date"
                  name="to_date"
                  type="date"
                  value={toDate}
                  onChange={(event) => setToDate(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="backtest-starting-cash">Starting cash preset</label>
                <select
                  id="backtest-starting-cash"
                  value={startingCash}
                  onChange={(event) => setStartingCash(event.target.value)}
                >
                  {options.cash_presets.map((value) => (
                    <option key={value} value={String(value)}>
                      {cashLabel(value)}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="backtest-cost-bps">Round-trip cost (bps)</label>
                <input
                  id="backtest-cost-bps"
                  name="cost_bps"
                  type="number"
                  min={options.cost_bps_min}
                  max={options.cost_bps_max}
                  step={1}
                  value={costBps}
                  onChange={(event) => setCostBps(event.target.value)}
                />
              </div>
              <div className="jobs-form-action">
                <button type="submit" className="button button-primary" disabled={busy}>
                  {busy ? 'Queueing backtest…' : 'Run backtest'}
                </button>
              </div>
            </form>
            <p className="jobs-operation-note">
              Default profile NIFTY_500 · V5 excluded · bounded 15-year history ·
              no live provider or broker connection.
            </p>
            {error ? (
              <p className="form-error" role="alert">
                {error}
                {duplicateJob ? (
                  <>
                    {' '}
                    Existing job:{' '}
                    <Link href={jobHref(duplicateJob.id)} className="text-link">
                      {duplicateJob.id.slice(0, 8)} · {duplicateJob.status}
                    </Link>
                  </>
                ) : null}
              </p>
            ) : null}
            {notice ? (
              <output className="snapshot-note">
                {notice}
                {createdJobId ? (
                  <>
                    {' '}
                    <Link href={`/backtests/${createdJobId}/`} className="text-link">
                      Open backtest {createdJobId.slice(0, 8)}
                    </Link>
                  </>
                ) : null}
              </output>
            ) : null}
          </section>

          <section className="shortlist-group" aria-label="Backtest jobs">
            <div className="group-heading">
              <div>
                <h2>Backtest jobs</h2>
                <p>
                  Owner-scoped backtest queue records; refresh a detail page to follow
                  progress or reopen the immutable report after completion.
                </p>
              </div>
              <span className="group-count">
                {jobs.length} job{jobs.length === 1 ? '' : 's'}
                {truncated ? ' · truncated' : ''}
              </span>
            </div>
            {truncated ? (
              <p className="fixture-banner" role="note">
                Older backtest jobs were omitted from this list view.
              </p>
            ) : null}
            {jobs.length === 0 ? (
              <p className="empty-note">
                No backtest jobs have been queued yet. Submit a bounded request above.
              </p>
            ) : (
              // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
              <section className="table-scroll" aria-label="Backtest jobs table" tabIndex={0}>
                <table className="shortlist-table backtests-table">
                  <caption className="sr-only">Owner-scoped backtest jobs</caption>
                  <thead>
                    <tr>
                      <th scope="col">Job</th>
                      <th scope="col">Profile / window</th>
                      <th scope="col" className="num">
                        Starting cash
                      </th>
                      <th scope="col" className="num">
                        Cost
                      </th>
                      <th scope="col">Status</th>
                      <th scope="col" className="num">
                        Progress
                      </th>
                      <th scope="col">Created</th>
                      <th scope="col">Open</th>
                    </tr>
                  </thead>
                  <tbody>
                    {jobs.map((job) => (
                      <tr key={job.id}>
                        <td>
                          <Link
                            href={`/backtests/${job.id}/`}
                            className="symbol-link"
                            aria-label={`Open backtest job ${job.id}`}
                          >
                            {job.id.slice(0, 8)}
                          </Link>
                          <span className="subline">SANDBOXED_FIXTURE</span>
                        </td>
                        <td>
                          <strong>{String(job.parameters.profile ?? 'Unavailable')}</strong>
                          <span className="subline">
                            {String(job.parameters.from_date ?? 'Unavailable')} to{' '}
                            {String(job.parameters.to_date ?? 'Unavailable')}
                          </span>
                        </td>
                        <td className="num">
                          {formatCount(job.parameters.starting_cash_inr) ?? 'Unavailable'}
                        </td>
                        <td className="num">
                          {job.parameters.cost_bps !== undefined
                            ? `${String(job.parameters.cost_bps)} bps`
                            : 'Unavailable'}
                        </td>
                        <td>
                          <StatusPill tone={jobStatusTone(job.status)}>
                            {job.status}
                          </StatusPill>
                        </td>
                        <td className="num">
                          {job.progress_percent}%
                          <span className="subline">
                            {job.progress_message || 'Awaiting worker'}
                          </span>
                        </td>
                        <td>
                          <TimestampCell value={job.created_at} />
                        </td>
                        <td>
                          <Link href={`/backtests/${job.id}/`} className="text-link">
                            Report
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            )}
          </section>
        </main>
      </div>
    </>
  );
}
