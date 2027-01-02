import { Link, usePage } from '@inertiajs/react';
import { useState } from 'react';
import type { FormEvent } from 'react';
import { IdentityRail, PageHead, StatusPill, WorkspaceMasthead } from '../components';
import {
  apiErrorText,
  formatCount,
  formatInr,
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

type BacktestParameters = {
  profiles: string[];
  from_date: string;
  to_date: string;
  starting_cash_inr: number;
  cost_bps: number;
};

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

function jobProfileList(job: JobRecord): string[] {
  const raw = job.parameters.profiles;
  if (!Array.isArray(raw)) {
    return [];
  }
  return raw.filter((value): value is string => typeof value === 'string');
}

function parseWholeNumber(value: string): number | null {
  const trimmed = value.trim();
  if (!/^[0-9]+$/.test(trimmed)) {
    return null;
  }
  const parsed = Number(trimmed);
  return Number.isSafeInteger(parsed) ? parsed : null;
}

function dateMillis(value: string): number | null {
  if (!/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(value)) {
    return null;
  }
  const parsed = Date.parse(`${value}T00:00:00Z`);
  if (!Number.isFinite(parsed)) {
    return null;
  }
  return parsed;
}

export default function Backtests() {
  const { props } = usePage<BacktestsProps>();
  const { jobs: initialJobs, truncated, options, retainedStatus, retainedReason, ...base } =
    props;
  const maxProfiles = options.max_profiles || 4;
  const executionMode = options.execution_mode || 'SANDBOXED_FIXTURE';
  const localEngineSelected = executionMode === 'LOCAL_ENGINE';
  const localEngineBounds = options.local_engine;
  const availableProfiles = options.profiles.filter(
    (value) => !value.toLowerCase().includes('v5'),
  );
  const localEngineProfiles = localEngineBounds?.profiles ?? availableProfiles;
  const selectableProfiles = localEngineSelected
    ? availableProfiles.filter((value) => localEngineProfiles.includes(value))
    : availableProfiles;
  const initialProfiles = (
    options.default_profiles?.length
      ? options.default_profiles
      : [options.default_profile]
  )
    .filter((value) => selectableProfiles.includes(value))
    .slice(0, maxProfiles);
  const [jobs, setJobs] = useState<JobRecord[]>(initialJobs);
  const [selectedProfiles, setSelectedProfiles] = useState<string[]>(
    initialProfiles.length > 0
      ? initialProfiles
      : [selectableProfiles[0]].filter(Boolean),
  );
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [startingCash, setStartingCash] = useState(String(options.default_cash_inr));
  const [costBps, setCostBps] = useState(String(options.default_cost_bps));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [createdJobId, setCreatedJobId] = useState<string | null>(null);
  const [duplicateJob, setDuplicateJob] = useState<JobReference | null>(null);

  function clearMessages() {
    setError(null);
    setNotice(null);
    setCreatedJobId(null);
    setDuplicateJob(null);
  }

  function toggleProfile(value: string) {
    clearMessages();
    if (localEngineSelected && !localEngineProfiles.includes(value)) {
      return;
    }
    if (selectedProfiles.includes(value)) {
      if (selectedProfiles.length <= 1) {
        setError('Select at least one profile.');
        return;
      }
      setSelectedProfiles(selectedProfiles.filter((item) => item !== value));
      return;
    }
    if (selectedProfiles.length >= maxProfiles) {
      setError(`Select at most ${maxProfiles} profiles.`);
      return;
    }
    setSelectedProfiles([...selectedProfiles, value]);
  }

  function selectPresetCash(value: number) {
    if (
      localEngineSelected &&
      localEngineBounds &&
      value !== localEngineBounds.starting_cash_inr
    ) {
      return;
    }
    clearMessages();
    setStartingCash(String(value));
  }

  function validateParameters(): { parameters: BacktestParameters | null; message: string | null } {
    if (selectedProfiles.length < 1) {
      return { parameters: null, message: 'Select at least one profile.' };
    }
    if (selectedProfiles.length > maxProfiles) {
      return {
        parameters: null,
        message: `Select at most ${maxProfiles} profiles.`,
      };
    }
    if (selectedProfiles.some((value) => !availableProfiles.includes(value))) {
      return {
        parameters: null,
        message: 'One or more selected profiles are not available in this simulator.',
      };
    }
    if (
      localEngineSelected &&
      selectedProfiles.some((value) => !localEngineProfiles.includes(value))
    ) {
      return {
        parameters: null,
        message: 'One or more selected profiles are not supported in LOCAL_ENGINE mode.',
      };
    }
    const fromMs = dateMillis(fromDate);
    const toMs = dateMillis(toDate);
    if (fromMs === null || toMs === null) {
      return {
        parameters: null,
        message: 'Enter both From and To dates as ISO dates (YYYY-MM-DD).',
      };
    }
    const minMs = dateMillis(options.date_bounds.min_date);
    const maxMs = dateMillis(options.date_bounds.max_date);
    if ((minMs !== null && fromMs < minMs) || (maxMs !== null && toMs > maxMs)) {
      return {
        parameters: null,
        message: `Dates must be between ${options.date_bounds.min_date} and ${options.date_bounds.max_date}.`,
      };
    }
    if (fromMs >= toMs) {
      return { parameters: null, message: 'From date must be before To date.' };
    }
    const spanDays = Math.round((toMs - fromMs) / 86_400_000);
    if (spanDays > options.date_bounds.max_span_days) {
      return {
        parameters: null,
        message: `Date range exceeds the bounded ${options.date_bounds.max_span_days}-day span.`,
      };
    }
    if (
      localEngineSelected &&
      localEngineBounds &&
      (fromDate !== localEngineBounds.from_date || toDate !== localEngineBounds.to_date)
    ) {
      return {
        parameters: null,
        message: `LOCAL_ENGINE supports From date ${localEngineBounds.from_date} and To date ${localEngineBounds.to_date} only.`,
      };
    }
    const cash = parseWholeNumber(startingCash);
    if (
      cash === null ||
      cash < options.cash_bounds.min ||
      cash > options.cash_bounds.max
    ) {
      return {
        parameters: null,
        message: `Starting capital must be a whole INR amount between ${formatInr(options.cash_bounds.min) ?? options.cash_bounds.min} and ${formatInr(options.cash_bounds.max) ?? options.cash_bounds.max}.`,
      };
    }
    if (
      localEngineSelected &&
      localEngineBounds &&
      cash !== localEngineBounds.starting_cash_inr
    ) {
      return {
        parameters: null,
        message: `LOCAL_ENGINE supports starting capital ${formatInr(localEngineBounds.starting_cash_inr) ?? localEngineBounds.starting_cash_inr} only.`,
      };
    }
    const cost = parseWholeNumber(costBps);
    if (
      cost === null ||
      cost < options.cost_bps_min ||
      cost > options.cost_bps_max
    ) {
      return {
        parameters: null,
        message: `Round-trip cost must be a whole number between ${options.cost_bps_min} and ${options.cost_bps_max} bps.`,
      };
    }
    if (
      localEngineSelected &&
      localEngineBounds &&
      !localEngineBounds.cost_bps.includes(cost)
    ) {
      return {
        parameters: null,
        message: `LOCAL_ENGINE supports round-trip cost presets ${localEngineBounds.cost_bps.join(' or ')} bps.`,
      };
    }
    return {
      parameters: {
        profiles: selectedProfiles,
        from_date: fromDate,
        to_date: toDate,
        starting_cash_inr: cash,
        cost_bps: cost,
      },
      message: null,
    };
  }

  async function handleRun(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    setCreatedJobId(null);
    setDuplicateJob(null);
    const validation = validateParameters();
    if (validation.parameters === null) {
      setError(validation.message ?? 'Backtest request validation failed.');
      return;
    }
    const parameters = validation.parameters;
    setBusy(true);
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
        setNotice(
          localEngineSelected
            ? `Backtest job queued. Execution mode is ${preview.execution_mode || executionMode}; no fixture fallback.`
            : `Backtest job queued. Execution remains ${preview.execution_mode || executionMode} replay only.`,
        );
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
          subtitle={
            localEngineSelected
              ? 'Queue a bounded local engine historical replay on the verified local corrected Nifty 500 panel. LOCAL_ENGINE runs in an isolated local worker, returns canonical backtest-performance@v1 engine reports, and never falls back to fixture output or provider activity.'
              : 'Queue a bounded multi-profile backtest through the CSRF and duplicate-protected job API, then compare immutable canonical backtest-performance@v1 reports. This web slice replays a retained SANDBOXED_FIXTURE only — it never pretends live engine execution or provider activity.'
          }
        />
        <main className="workspace-main" id="backtests-main" tabIndex={-1}>
          {retainedStatus !== 'AVAILABLE' ? (
            <p className="fixture-banner" role="note">
              Retained backtest fixture unavailable ({retainedReason ?? 'NO_RETAINED_BACKTEST_REPORT'}). New
              backtest jobs fail closed until an evaluation snapshot is available.
            </p>
          ) : localEngineSelected ? (
            <p className="fixture-banner" role="note">
              LOCAL_ENGINE is selected: validated historical replays run in an isolated local
              engine worker and return canonical backtest-performance@v1 engine reports with no
              fixture fallback and no provider or broker activity. NOVOL25_RETAIN
              (GATE_RANK_NOVOL_PLUS_RETAIN) is shadow-tracked research with promotion: none,
              not a promoted default. Supported here: profiles{' '}
              {localEngineProfiles.join(', ')} (NOVOL25_RETAIN resolves to
              GATE_RANK_NOVOL_PLUS_RETAIN), window{' '}
              {localEngineBounds?.from_date ?? '2015-01-01'} to{' '}
              {localEngineBounds?.to_date ?? '2026-12-14'}, starting capital{' '}
              {formatInr(localEngineBounds?.starting_cash_inr) ?? '₹10,00,000.00'}, round-trip
              cost presets {(localEngineBounds?.cost_bps ?? [25, 50]).join(' or ')} bps.
              Unsupported profiles stay disabled and are rejected explicitly.
            </p>
          ) : (
            <p className="snapshot-note" role="note">
              Retained canonical backtest-performance@v1 snapshot available — execution is
              SANDBOXED_FIXTURE replay only, not live engine output.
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
              <strong className="summary-mode">{executionMode}</strong>
            </div>
          </section>

          <section className="workspace-section" aria-label="Run a backtest">
            <div className="group-heading">
              <div>
                <h2>Run a bounded multi-profile backtest</h2>
                <p>
                  {localEngineSelected
                    ? 'LOCAL_ENGINE runs the isolated local engine over the verified local panel with the supported profiles, window, starting capital and cost presets below. Duplicate identical requests are rejected.'
                    : 'Inclusive ISO dates with a bounded span, one or more registered profiles excluding V5, custom bounded initial capital or ₹10L/₹25L presets, and bounded round-trip cost. Duplicate identical requests are rejected.'}
                </p>
              </div>
              <span className="mode-badge">{executionMode}</span>
            </div>
            <form className="jobs-form" onSubmit={handleRun} noValidate>
              <fieldset className="field profile-picker">
                <legend>Profiles</legend>
                <p className="subline">
                  Select 1 to {maxProfiles}{' '}
                  {localEngineSelected
                    ? 'LOCAL_ENGINE-supported profiles'
                    : 'registered profiles'}{' '}
                  ({selectedProfiles.length} selected). V5 is excluded.
                  {localEngineSelected ? ' Unsupported profiles are disabled in LOCAL_ENGINE mode.' : ''}
                </p>
                <div className="checkbox-grid">
                  {availableProfiles.map((value) => {
                    const checked = selectedProfiles.includes(value);
                    const disabled =
                      localEngineSelected && !localEngineProfiles.includes(value);
                    return (
                      <label key={value} className="confirm-check profile-check">
                        <input
                          type="checkbox"
                          checked={checked}
                          disabled={disabled}
                          onChange={() => toggleProfile(value)}
                        />
                        <span>{value}</span>
                        {disabled ? (
                          <span className="subline">Not available in LOCAL_ENGINE</span>
                        ) : null}
                      </label>
                    );
                  })}
                </div>
              </fieldset>
              <div className="field">
                <label htmlFor="backtest-from-date">From date</label>
                <input
                  id="backtest-from-date"
                  name="from_date"
                  type="date"
                  min={
                    localEngineSelected && localEngineBounds
                      ? localEngineBounds.from_date
                      : options.date_bounds.min_date
                  }
                  max={
                    localEngineSelected && localEngineBounds
                      ? localEngineBounds.to_date
                      : options.date_bounds.max_date
                  }
                  value={fromDate}
                  onChange={(event) => {
                    clearMessages();
                    setFromDate(event.target.value);
                  }}
                />
              </div>
              <div className="field">
                <label htmlFor="backtest-to-date">To date</label>
                <input
                  id="backtest-to-date"
                  name="to_date"
                  type="date"
                  min={
                    localEngineSelected && localEngineBounds
                      ? localEngineBounds.from_date
                      : options.date_bounds.min_date
                  }
                  max={
                    localEngineSelected && localEngineBounds
                      ? localEngineBounds.to_date
                      : options.date_bounds.max_date
                  }
                  value={toDate}
                  onChange={(event) => {
                    clearMessages();
                    setToDate(event.target.value);
                  }}
                />
              </div>
              <div className="field">
                <label htmlFor="backtest-starting-cash">Starting capital (₹)</label>
                <input
                  id="backtest-starting-cash"
                  name="starting_cash_inr"
                  type="number"
                  min={
                    localEngineSelected && localEngineBounds
                      ? localEngineBounds.starting_cash_inr
                      : options.cash_bounds.min
                  }
                  max={
                    localEngineSelected && localEngineBounds
                      ? localEngineBounds.starting_cash_inr
                      : options.cash_bounds.max
                  }
                  step={1}
                  value={startingCash}
                  onChange={(event) => {
                    clearMessages();
                    setStartingCash(event.target.value);
                  }}
                />
                <fieldset className="preset-buttons">
                  <legend className="sr-only">Starting capital presets</legend>
                  {options.cash_presets.map((value) => (
                    <button
                      key={value}
                      type="button"
                      className={`button button-quiet preset-button${
                        Number(startingCash) === value ? ' is-active' : ''
                      }`}
                      aria-pressed={Number(startingCash) === value}
                      disabled={
                        localEngineSelected &&
                        !!localEngineBounds &&
                        value !== localEngineBounds.starting_cash_inr
                      }
                      onClick={() => selectPresetCash(value)}
                    >
                      ₹{formatCount(value) ?? value}
                    </button>
                  ))}
                </fieldset>
                <span className="subline">
                  {localEngineSelected && localEngineBounds
                    ? `LOCAL_ENGINE supports starting capital ${formatInr(localEngineBounds.starting_cash_inr) ?? localEngineBounds.starting_cash_inr} only.`
                    : `Allowed: ${formatInr(options.cash_bounds.min) ?? options.cash_bounds.min} to ${formatInr(options.cash_bounds.max) ?? options.cash_bounds.max}`}
                </span>
              </div>
              <div className="field">
                <label htmlFor="backtest-cost-bps">Round-trip cost (bps)</label>
                <input
                  id="backtest-cost-bps"
                  name="cost_bps"
                  type="number"
                  min={
                    localEngineSelected && localEngineBounds
                      ? Math.min(...localEngineBounds.cost_bps)
                      : options.cost_bps_min
                  }
                  max={
                    localEngineSelected && localEngineBounds
                      ? Math.max(...localEngineBounds.cost_bps)
                      : options.cost_bps_max
                  }
                  step={1}
                  value={costBps}
                  onChange={(event) => {
                    clearMessages();
                    setCostBps(event.target.value);
                  }}
                />
                {localEngineSelected && localEngineBounds ? (
                  <span className="subline">
                    Supported LOCAL_ENGINE cost presets:{' '}
                    {localEngineBounds.cost_bps.join(' or ')} bps
                  </span>
                ) : null}
              </div>
              <div className="jobs-form-action">
                <button type="submit" className="button button-primary" disabled={busy}>
                  {busy ? 'Queueing backtest…' : 'Run backtest'}
                </button>
              </div>
            </form>
            <p className="jobs-operation-note">
              Default profiles {options.default_profiles?.join(', ') || options.default_profile}{' '}
              · V5 excluded ·{' '}
              {localEngineSelected
                ? 'LOCAL_ENGINE runs the isolated local engine worker over the verified local panel and returns engine-owned canonical reports · no fixture fallback · no inherited holdings · no live provider or broker connection.'
                : 'bounded 15-year history and custom capital · no inherited holdings · fixture reports replay retained synthetic values and never recalculate metrics in the browser · no live provider or broker connection.'}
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
                  progress or reopen the immutable canonical reports after completion.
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
                      <th scope="col">Profiles / window</th>
                      <th scope="col" className="num">
                        Starting capital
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
                    {jobs.map((job) => {
                      const profiles = jobProfileList(job);
                      return (
                        <tr key={job.id}>
                          <td>
                            <Link
                              href={`/backtests/${job.id}/`}
                              className="symbol-link"
                              aria-label={`Open backtest job ${job.id}`}
                            >
                              {job.id.slice(0, 8)}
                            </Link>
                            <span className="subline">{job.execution_mode}</span>
                          </td>
                          <td>
                            <strong>
                              {profiles.length > 0 ? profiles.join(', ') : 'Unavailable'}
                            </strong>
                            <span className="subline">
                              {String(job.parameters.from_date ?? 'Unavailable')} to{' '}
                              {String(job.parameters.to_date ?? 'Unavailable')}
                            </span>
                          </td>
                          <td className="num">
                            {formatInr(job.parameters.starting_cash_inr) ?? 'Unavailable'}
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
                      );
                    })}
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
