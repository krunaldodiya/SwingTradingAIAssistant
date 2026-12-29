import { Link, usePage } from '@inertiajs/react';
import { useRef, useState } from 'react';
import type { FormEvent } from 'react';
import {
  BackLink,
  DefinitionGrid,
  IdentityRail,
  PageHead,
  StatusPill,
  WorkspaceMasthead,
} from '../components';
import {
  apiErrorText,
  formatCount,
  formatTimestampPair,
  jobHref,
  jobStatusTone,
  postJson,
  type BaseProps,
  type JobApiError,
  type JobOperationMeta,
  type JobPreviewResponse,
  type JobRecord,
  type JobReference,
} from '../lib';

type JobsProps = BaseProps & {
  jobs: JobRecord[];
  truncated: boolean;
  operations: JobOperationMeta[];
};

type CreateResponse = {
  status: string;
  reason: null;
  job: JobRecord;
};

function TimestampPair({ value }: { value: string | null | undefined }) {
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

function ErrorText({ value }: { value: unknown }) {
  if (value === null || value === undefined || value === '') {
    return <span>Unavailable</span>;
  }
  if (Array.isArray(value)) {
    return <span>{value.map((item) => String(item)).join(', ')}</span>;
  }
  if (typeof value === 'object') {
    return <span>{JSON.stringify(value)}</span>;
  }
  return <span>{String(value)}</span>;
}

function buildParameters(
  operationKey: string,
  fields: {
    profile: string;
    symbol: string;
    fromDate: string;
    toDate: string;
    timeframe: string;
    backtestProfiles: string[];
    startingCash: string;
    costBps: string;
  },
): Record<string, unknown> {
  if (operationKey === 'bounded_scan') {
    return {
      profile: fields.profile,
      from_date: fields.fromDate,
      to_date: fields.toDate,
    };
  }
  if (operationKey === 'custom_research') {
    return {
      symbol: fields.symbol,
      from_date: fields.fromDate,
      to_date: fields.toDate,
      timeframe: fields.timeframe,
    };
  }
  if (operationKey === 'bounded_download') {
    return {
      symbol: fields.symbol,
      from_date: fields.fromDate,
      to_date: fields.toDate,
    };
  }
  if (operationKey === 'backtest_run') {
    return {
      profiles: fields.backtestProfiles,
      from_date: fields.fromDate,
      to_date: fields.toDate,
      starting_cash_inr: Number(fields.startingCash),
      cost_bps: Number(fields.costBps),
    };
  }
  return {};
}

export default function Jobs() {
  const { props } = usePage<JobsProps>();
  const { jobs: initialJobs, truncated, operations, ...base } = props;
  const [jobs, setJobs] = useState<JobRecord[]>(initialJobs);
  const initialOperation = operations[0]?.key ?? 'coverage_refresh';
  const [operationKey, setOperationKey] = useState<string>(initialOperation);
  const initialMeta = operations.find((item) => item.key === initialOperation);
  const [profile, setProfile] = useState<string>(
    initialMeta?.profiles[0] ?? 'NIFTY_100',
  );
  const [symbol, setSymbol] = useState('');
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [timeframe, setTimeframe] = useState<string>('1d');
  const initialBacktestMeta = operations.find((item) => item.key === 'backtest_run');
  const initialBacktestProfiles = (initialBacktestMeta?.backtest_profiles ?? []).filter(
    (value) => !value.toLowerCase().includes('v5'),
  );
  const [backtestProfiles, setBacktestProfiles] = useState<string[]>(
    initialBacktestProfiles.length ? [initialBacktestProfiles[0]] : ['BASELINE_R4'],
  );
  const [startingCash, setStartingCash] = useState<string>(
    String(initialBacktestMeta?.cash_presets?.[0] ?? 1000000),
  );
  const [costBps, setCostBps] = useState<string>('25');
  const [preview, setPreview] = useState<JobPreviewResponse | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [createLoading, setCreateLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [createError, setCreateError] = useState<string | null>(null);
  const [conflictJob, setConflictJob] = useState<JobReference | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [createdJobId, setCreatedJobId] = useState<string | null>(null);
  const previewGenerationRef = useRef(0);

  const selectedOperation =
    operations.find((item) => item.key === operationKey) ?? operations[0];

  function handleOperationChange(nextKey: string) {
    setOperationKey(nextKey);
    const meta = operations.find((item) => item.key === nextKey);
    if (meta?.profiles.length && !meta.profiles.includes(profile)) {
      setProfile(meta.profiles[0]);
    }
    if (meta?.timeframes.length && !meta.timeframes.includes(timeframe)) {
      setTimeframe(meta.timeframes.includes('1d') ? '1d' : meta.timeframes[0]);
    }
    const availableBacktestProfiles = (meta?.backtest_profiles ?? []).filter(
      (value) => !value.toLowerCase().includes('v5'),
    );
    if (availableBacktestProfiles.length) {
      const maxProfiles = meta?.max_backtest_profiles ?? 4;
      const kept = backtestProfiles
        .filter((value) => availableBacktestProfiles.includes(value))
        .slice(0, maxProfiles);
      setBacktestProfiles(
        kept.length > 0 ? kept : [availableBacktestProfiles[0]],
      );
    }
    if (meta?.cash_bounds) {
      const currentCash = Number(startingCash);
      if (
        !Number.isSafeInteger(currentCash) ||
        currentCash < meta.cash_bounds.min ||
        currentCash > meta.cash_bounds.max
      ) {
        setStartingCash(String(meta.cash_presets?.[0] ?? 1000000));
      }
    }
    clearPreviewState();
  }

  function clearPreviewState() {
    previewGenerationRef.current += 1;
    setPreview(null);
    setConfirmed(false);
    setPreviewLoading(false);
    setPreviewError(null);
    setCreateError(null);
    setConflictJob(null);
    setNotice(null);
    setCreatedJobId(null);
  }

  function updateField(setter: (value: string) => void, value: string) {
    setter(value);
    clearPreviewState();
  }

  function toggleBacktestProfile(value: string) {
    const maxProfiles = selectedOperation?.max_backtest_profiles ?? 4;
    if (backtestProfiles.includes(value)) {
      if (backtestProfiles.length <= 1) {
        return;
      }
      setBacktestProfiles(backtestProfiles.filter((item) => item !== value));
      clearPreviewState();
      return;
    }
    if (backtestProfiles.length >= maxProfiles) {
      return;
    }
    setBacktestProfiles([...backtestProfiles, value]);
    clearPreviewState();
  }

  async function handlePreview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const requestGeneration = previewGenerationRef.current + 1;
    previewGenerationRef.current = requestGeneration;
    const parameters = buildParameters(operationKey, {
      profile,
      symbol,
      fromDate,
      toDate,
      timeframe,
      backtestProfiles,
      startingCash,
      costBps,
    });
    setPreview(null);
    setConfirmed(false);
    setPreviewLoading(true);
    setPreviewError(null);
    setCreateError(null);
    setConflictJob(null);
    setNotice(null);
    setCreatedJobId(null);
    try {
      const result = await postJson<JobPreviewResponse>(
        '/api/jobs/preview',
        base.csrfToken,
        { operation: operationKey, parameters },
      );
      if (requestGeneration !== previewGenerationRef.current) {
        return;
      }
      if (result.status === 200 && result.data && 'impact_preview' in result.data) {
        setPreview(result.data as JobPreviewResponse);
      } else {
        setPreviewError(apiErrorText(result.data, 'Preview request failed.'));
      }
    } catch {
      if (requestGeneration !== previewGenerationRef.current) {
        return;
      }
      setPreviewError('Preview request failed. Check your connection and try again.');
    } finally {
      if (requestGeneration === previewGenerationRef.current) {
        setPreviewLoading(false);
      }
    }
  }

  async function handleCreate() {
    if (!preview) {
      return;
    }
    if (preview.requires_confirmation && !confirmed) {
      setCreateError('Confirm the provider-impact notice before queueing this job.');
      return;
    }
    setCreateLoading(true);
    setCreateError(null);
    setConflictJob(null);
    setNotice(null);
    const payload: Record<string, unknown> = {
      operation: preview.operation,
      parameters: preview.parameters,
      confirm_provider_impact: preview.requires_confirmation ? confirmed : false,
    };
    if (preview.requires_confirmation && preview.confirmation_token) {
      payload.confirmation_token = preview.confirmation_token;
    }
    try {
      const result = await postJson<CreateResponse>(
        '/api/jobs',
        base.csrfToken,
        payload,
      );
      if (
        (result.status === 201 || result.status === 200) &&
        result.data &&
        'job' in result.data
      ) {
        const created = (result.data as CreateResponse).job;
        setJobs((current) => [
          created,
          ...current.filter((job) => job.id !== created.id),
        ]);
        setPreview(null);
        setConfirmed(false);
        setNotice('Job queued. Provider effects remain sandboxed fixture only.');
        setCreatedJobId(created.id);
      } else if (result.status === 409) {
        const error = result.data as JobApiError | null;
        setConflictJob(error?.existing_job ?? null);
        setCreateError(apiErrorText(result.data, 'Duplicate job request rejected.'));
      } else {
        setCreateError(apiErrorText(result.data, 'Queue request failed.'));
      }
    } catch {
      setCreateError('Queue request failed. Check your connection and try again.');
    } finally {
      setCreateLoading(false);
    }
  }

  const activeCount = jobs.filter(
    (job) => job.status === 'QUEUED' || job.status === 'RUNNING',
  ).length;
  const completedCount = jobs.filter((job) => job.status === 'COMPLETED').length;
  const failedCount = jobs.filter((job) => job.status === 'FAILED').length;
  const cancelledCount = jobs.filter((job) => job.status === 'CANCELLED').length;
  const previewImpact = preview?.impact_preview ?? {};
  const boundedScope = preview?.parameters ?? {};
  const duplicateDisabled = Boolean(preview?.duplicate);

  return (
    <>
      <PageHead title="Research jobs" />
      <IdentityRail />
      <a className="skip-link" href="#jobs-main">
        Skip to jobs
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title="Research jobs"
          kicker="Bounded operations · explicit confirmation"
          active="jobs"
          base={base}
          subtitle="Allowlisted coverage, scan, research and download jobs with impact preview, provider-impact confirmation, duplicate protection and a complete audit trail. Execution is SANDBOXED_FIXTURE only — no live provider, broker or order action."
        />
        <main className="workspace-main" id="jobs-main" tabIndex={-1}>
          <section className="workspace-summary-strip" aria-label="Job summary">
            <div>
              <span className="timestamp-label">Total jobs</span>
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
              <span className="timestamp-label">Failed / cancelled</span>
              <strong>{failedCount + cancelledCount}</strong>
            </div>
          </section>

          <section className="workspace-section" aria-label="Queue a bounded operation">
            <div className="group-heading">
              <div>
                <h2>Queue a bounded operation</h2>
                <p>
                  Preview validates bounds and reports duplicate status first.
                  Provider-impact operations require explicit confirmation.
                </p>
              </div>
              <span className="group-count">SANDBOXED_FIXTURE</span>
            </div>

            <form className="jobs-form" onSubmit={handlePreview}>
              <div className="field">
                <label htmlFor="job-operation">Operation</label>
                <select
                  id="job-operation"
                  value={operationKey}
                  onChange={(event) => handleOperationChange(event.target.value)}
                >
                  {operations.map((operation) => (
                    <option key={operation.key} value={operation.key}>
                      {operation.label}
                    </option>
                  ))}
                </select>
              </div>

              {operationKey === 'bounded_scan' ? (
                <div className="field">
                  <label htmlFor="job-profile">Scan profile</label>
                  <select
                    id="job-profile"
                    value={profile}
                    onChange={(event) => updateField(setProfile, event.target.value)}
                  >
                    {(selectedOperation?.profiles ?? []).map((value) => (
                      <option key={value} value={value}>
                        {value}
                      </option>
                    ))}
                  </select>
                </div>
              ) : null}

              {operationKey === 'backtest_run' ? (
                <>
                  <fieldset className="field profile-picker">
                    <legend>Backtest profiles</legend>
                    <p className="subline">
                      Select 1 to {selectedOperation?.max_backtest_profiles ?? 4}{' '}
                      registered profiles. V5 is excluded.
                    </p>
                    <div className="checkbox-grid">
                      {(selectedOperation?.backtest_profiles ?? [])
                        .filter((value) => !value.toLowerCase().includes('v5'))
                        .map((value) => (
                        <label key={value} className="confirm-check profile-check">
                          <input
                            type="checkbox"
                            checked={backtestProfiles.includes(value)}
                            onChange={() => toggleBacktestProfile(value)}
                          />
                          <span>{value}</span>
                        </label>
                      ))}
                    </div>
                  </fieldset>
                  <div className="field">
                    <label htmlFor="job-starting-cash">Starting cash (₹)</label>
                    <input
                      id="job-starting-cash"
                      name="starting_cash_inr"
                      type="number"
                      min={selectedOperation?.cash_bounds?.min ?? 50000}
                      max={selectedOperation?.cash_bounds?.max ?? 100000000}
                      step={1}
                      value={startingCash}
                      onChange={(event) =>
                        updateField(setStartingCash, event.target.value)
                      }
                    />
                    <fieldset className="preset-buttons">
                      <legend className="sr-only">Starting cash presets</legend>
                      {(selectedOperation?.cash_presets ?? []).map((value) => (
                        <button
                          key={value}
                          type="button"
                          className={`button button-quiet preset-button${
                            Number(startingCash) === value ? ' is-active' : ''
                          }`}
                          aria-pressed={Number(startingCash) === value}
                          onClick={() =>
                            updateField(setStartingCash, String(value))
                          }
                        >
                          ₹{formatCount(value) ?? value}
                        </button>
                      ))}
                    </fieldset>
                  </div>
                  <div className="field">
                    <label htmlFor="job-cost-bps">Round-trip cost (bps)</label>
                    <input
                      id="job-cost-bps"
                      name="cost_bps"
                      type="number"
                      min={selectedOperation?.cost_bps_min ?? 0}
                      max={selectedOperation?.cost_bps_max ?? 500}
                      step={1}
                      value={costBps}
                      onChange={(event) =>
                        updateField(setCostBps, event.target.value)
                      }
                    />
                  </div>
                </>
              ) : null}

              {operationKey === 'custom_research' ||
              operationKey === 'bounded_download' ? (
                <div className="field">
                  <label htmlFor="job-symbol">NSE_EQ symbol</label>
                  <input
                    id="job-symbol"
                    name="symbol"
                    type="text"
                    maxLength={32}
                    value={symbol}
                    onChange={(event) => updateField(setSymbol, event.target.value)}
                    placeholder="Enter symbol"
                    autoComplete="off"
                  />
                </div>
              ) : null}

              {operationKey !== 'coverage_refresh' ? (
                <>
                  <div className="field">
                    <label htmlFor="job-from-date">From date</label>
                    <input
                      id="job-from-date"
                      name="from_date"
                      type="date"
                      value={fromDate}
                      onChange={(event) =>
                        updateField(setFromDate, event.target.value)
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="job-to-date">To date</label>
                    <input
                      id="job-to-date"
                      name="to_date"
                      type="date"
                      value={toDate}
                      onChange={(event) => updateField(setToDate, event.target.value)}
                    />
                  </div>
                </>
              ) : null}

              {operationKey === 'custom_research' ? (
                <div className="field">
                  <label htmlFor="job-timeframe">Timeframe</label>
                  <select
                    id="job-timeframe"
                    value={timeframe}
                    onChange={(event) =>
                      updateField(setTimeframe, event.target.value)
                    }
                  >
                    {(selectedOperation?.timeframes ?? []).map((value) => (
                      <option key={value} value={value}>
                        {value}
                      </option>
                    ))}
                  </select>
                </div>
              ) : null}

              <div className="jobs-form-action">
                <button
                  type="submit"
                  className="button button-primary"
                  disabled={previewLoading || createLoading}
                >
                  {previewLoading ? 'Building preview…' : 'Preview impact'}
                </button>
              </div>
            </form>
            <p className="jobs-operation-note">
              {selectedOperation?.description ?? 'Choose an allowlisted operation.'}
            </p>

            {previewError ? (
              <p className="form-error" role="alert">
                {previewError}
              </p>
            ) : null}
            {createError ? (
              <p className="form-error" role="alert">
                {createError}
                {conflictJob ? (
                  <>
                    {' '}
                    Existing job:{' '}
                    <Link href={jobHref(conflictJob.id)} className="text-link">
                      {conflictJob.id.slice(0, 8)} · {conflictJob.status}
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
                    <Link href={jobHref(createdJobId)} className="text-link">
                      Open job {createdJobId.slice(0, 8)}
                    </Link>
                  </>
                ) : null}
              </output>
            ) : null}

            {preview ? (
              <section className="impact-preview" aria-label="Impact preview">
                <div className="group-heading">
                  <div>
                    <h3>Impact preview</h3>
                    <p>{String(previewImpact.summary ?? 'Preview ready.')}</p>
                  </div>
                  <StatusPill tone={preview.provider_impact ? 'pending' : 'pass'}>
                    {preview.provider_impact ? 'Provider impact required' : 'No provider impact'}
                  </StatusPill>
                </div>
                <div className="impact-preview-meta">
                  <span>
                    Execution mode{' '}
                    <span className="mode-badge">{preview.execution_mode}</span>
                  </span>
                  <span>
                    Duplicate:{' '}
                    {preview.duplicate ? (
                      <strong>Existing job found</strong>
                    ) : (
                      <strong>No duplicate</strong>
                    )}
                  </span>
                  <span>
                    Confirmation:{' '}
                    <strong>
                      {preview.requires_confirmation ? 'Required' : 'Not required'}
                    </strong>
                  </span>
                </div>
                {preview.duplicate && preview.existing_job ? (
                  <output className="duplicate-note">
                    Identical request already has job{' '}
                    <Link href={jobHref(preview.existing_job.id)} className="text-link">
                      {preview.existing_job.id.slice(0, 8)} · {preview.existing_job.status}
                    </Link>
                    . A second job will not be started.
                  </output>
                ) : null}
                <DefinitionGrid
                  entries={[
                    ['Idempotency key', preview.idempotency_key],
                    ['Provider effect', previewImpact.provider_effect ?? null],
                    ['Live provider calls', previewImpact.live_provider_calls ?? 0],
                  ]}
                />
                {Object.keys(boundedScope).length > 0 ? (
                  <dl className="preview-scope">
                    {Object.entries(boundedScope).map(([key, value]) => (
                      <div key={key}>
                        <dt>{key.replaceAll('_', ' ')}</dt>
                        <dd>
                          <ErrorText value={value} />
                        </dd>
                      </div>
                    ))}
                  </dl>
                ) : (
                  <p className="empty-note">This operation takes no request parameters.</p>
                )}
                {preview.requires_confirmation ? (
                  <>
                    <label className="confirm-check" htmlFor="confirm-provider-impact">
                      <input
                        id="confirm-provider-impact"
                        type="checkbox"
                        checked={confirmed}
                        onChange={(event) => setConfirmed(event.target.checked)}
                      />
                      <span>
                        I confirm this provider-impact operation request. The web
                        executor remains SANDBOXED_FIXTURE and performs no live
                        provider HTTP call, broker action, order or GTT change.
                      </span>
                    </label>
                    {preview.confirmation_expires_at ? (
                      <p className="subline">
                        Confirmation token expires{' '}
                        <time dateTime={preview.confirmation_expires_at}>
                          {formatTimestampPair(preview.confirmation_expires_at).ist ??
                            preview.confirmation_expires_at}
                        </time>
                      </p>
                    ) : null}
                  </>
                ) : null}
                <div className="inline-actions">
                  <button
                    type="button"
                    className="button button-primary"
                    onClick={handleCreate}
                    disabled={
                      createLoading ||
                      duplicateDisabled ||
                      (preview.requires_confirmation && !confirmed)
                    }
                  >
                    {createLoading
                      ? 'Queueing job…'
                      : preview.requires_confirmation
                        ? 'Confirm and queue job'
                        : 'Queue job'}
                  </button>
                  {duplicateDisabled ? (
                    <span className="subline">
                      Queueing disabled for this duplicate; open the existing job instead.
                    </span>
                  ) : null}
                </div>
              </section>
            ) : null}
          </section>

          <section className="shortlist-group" aria-label="Your research jobs">
            <div className="group-heading">
              <div>
                <h2>Your jobs</h2>
                <p>
                  Owner-scoped job records ordered newest first. Progress and audit
                  events update as the internal worker executes.
                </p>
              </div>
              <span className="group-count">
                {jobs.length} job{jobs.length === 1 ? '' : 's'}
                {truncated ? ' · truncated' : ''}
              </span>
            </div>
            {truncated ? (
              <p className="fixture-banner" role="note">
                Older job records were omitted from this list view; the API list
                reports the same bounded limit.
              </p>
            ) : null}
            {jobs.length === 0 ? (
              <p className="empty-note">
                No research jobs have been queued yet. Preview an allowlisted
                operation above to inspect its impact first.
              </p>
            ) : (
              // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
              <section className="table-scroll" aria-label="Research jobs table" tabIndex={0}>
                <table className="shortlist-table jobs-table">
                  <caption className="sr-only">Owner-scoped research jobs</caption>
                  <thead>
                    <tr>
                      <th scope="col">Job</th>
                      <th scope="col">Status</th>
                      <th scope="col" className="num">
                        Progress
                      </th>
                      <th scope="col">Provider impact</th>
                      <th scope="col">Execution mode</th>
                      <th scope="col">Created</th>
                      <th scope="col">Open</th>
                    </tr>
                  </thead>
                  <tbody>
                    {jobs.map((job) => (
                      <tr key={job.id}>
                        <td>
                          <Link
                            href={jobHref(job.id)}
                            className="symbol-link"
                            aria-label={`Open job ${job.id}`}
                          >
                            {job.id.slice(0, 8)}
                          </Link>
                          <span className="subline">{job.operation_label}</span>
                        </td>
                        <td>
                          <StatusPill tone={jobStatusTone(job.status)}>
                            {job.status}
                          </StatusPill>
                          {job.cancel_requested &&
                          job.status !== 'CANCELLED' ? (
                            <span className="subline">Cancellation requested</span>
                          ) : null}
                        </td>
                        <td className="num">
                          <span>{job.progress_percent}%</span>
                          <span className="subline">
                            {job.progress_message || 'Awaiting worker'}
                          </span>
                        </td>
                        <td>
                          <StatusPill tone={job.provider_impact ? 'pending' : 'pass'}>
                            {job.provider_impact ? 'Required' : 'None'}
                          </StatusPill>
                        </td>
                        <td>
                          <span className="mode-badge">{job.execution_mode}</span>
                        </td>
                        <td>
                          <TimestampPair value={job.created_at} />
                        </td>
                        <td>
                          <Link href={jobHref(job.id)} className="text-link">
                            Details
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            )}
          </section>
          <div className="detail-topbar jobs-footer">
            <BackLink href="/coverage/">Coverage snapshots</BackLink>
            <Link href="/query/" className="text-link">
              Query snapshots
            </Link>
          </div>
        </main>
      </div>
    </>
  );
}
