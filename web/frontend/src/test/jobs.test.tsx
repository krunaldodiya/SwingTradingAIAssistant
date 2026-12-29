import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';
import JobDetail from '../pages/JobDetail';
import Jobs from '../pages/Jobs';
import type {
  BaseProps,
  JobAuditEvent,
  JobOperationMeta,
  JobPreviewResponse,
  JobRecord,
} from '../lib';

const state = vi.hoisted(() => ({
  props: {} as Record<string, unknown>,
  clearHistory: vi.fn<() => void>(),
}));

vi.mock('@inertiajs/react', () => ({
  usePage: () => ({ props: state.props }),
  router: { clearHistory: state.clearHistory },
  Head: () => null,
  Link: ({
    href,
    children,
    className,
    'aria-label': ariaLabel,
  }: {
    href: string;
    children: React.ReactNode;
    className?: string;
    'aria-label'?: string;
  }) => (
    <a href={href} className={className} aria-label={ariaLabel}>
      {children}
    </a>
  ),
}));

const base: BaseProps = {
  csrfToken: 'csrf-7c2',
  currentUser: 'owner',
  assetVersion: '1',
};

const operations: JobOperationMeta[] = [
  {
    key: 'coverage_refresh',
    label: 'Coverage refresh',
    provider_impact: false,
    confirmation_required: false,
    description: 'Inspect the retained coverage snapshot read-only.',
    profiles: [],
    timeframes: [],
    execution_mode: 'SANDBOXED_FIXTURE',
  },
  {
    key: 'bounded_scan',
    label: 'Bounded scan',
    provider_impact: true,
    confirmation_required: true,
    description: 'Allowlisted universe profile over a bounded date window.',
    profiles: ['NIFTY_50', 'NIFTY_NEXT_50', 'NIFTY_100', 'NIFTY_200'],
    timeframes: [],
    execution_mode: 'SANDBOXED_FIXTURE',
  },
  {
    key: 'custom_research',
    label: 'Custom research',
    provider_impact: true,
    confirmation_required: true,
    description: 'Allowlisted NSE_EQ symbol research.',
    profiles: [],
    timeframes: ['1m', '3m', '5m', '15m', '30m', '1h', '1d'],
    execution_mode: 'SANDBOXED_FIXTURE',
  },
  {
    key: 'bounded_download',
    label: 'Bounded download',
    provider_impact: true,
    confirmation_required: true,
    description: 'Allowlisted NSE_EQ symbol download.',
    profiles: [],
    timeframes: [],
    execution_mode: 'SANDBOXED_FIXTURE',
  },
];

const auditEvent = (
  event_type: string,
  overrides: Partial<JobAuditEvent> = {},
): JobAuditEvent => ({
  id: `${event_type}-${Math.random()}`,
  event_type,
  actor: event_type === 'STARTED' || event_type === 'PROGRESS' ? null : 'owner',
  details: {},
  created_at: '2026-12-28T05:30:00.000000Z',
  ...overrides,
});

function jobRecord(overrides: Partial<JobRecord> = {}): JobRecord {
  return {
    id: '11111111-2222-4333-8444-555555555555',
    operation: 'coverage_refresh',
    operation_label: 'Coverage refresh',
    status: 'QUEUED',
    parameters: {},
    idempotency_key: 'a'.repeat(64),
    impact_preview: {
      summary: 'Reads the retained coverage snapshot only.',
      provider_impact: false,
      execution_mode: 'SANDBOXED_FIXTURE',
      live_provider_calls: 0,
      provider_effect: 'none_retained_snapshot_read_only',
    },
    provider_impact: false,
    confirmation_required: false,
    confirmed_at: null,
    progress_percent: 0,
    progress_message: '',
    cancel_requested: false,
    attempt_count: 0,
    worker_id: '',
    lease_expires_at: null,
    result_summary: {},
    error_code: '',
    error_message: '',
    execution_mode: 'SANDBOXED_FIXTURE',
    created_at: '2026-12-28T05:30:00.000000Z',
    started_at: null,
    finished_at: null,
    updated_at: '2026-12-28T05:30:00.000000Z',
    audit_events: [],
    ...overrides,
  };
}

function previewResponse(
  overrides: Partial<JobPreviewResponse> = {},
): JobPreviewResponse {
  return {
    status: 'OK',
    operation: 'bounded_scan',
    operation_label: 'Bounded scan',
    parameters: {
      profile: 'NIFTY_100',
      from_date: '2026-10-01',
      to_date: '2026-12-24',
    },
    idempotency_key: 'b'.repeat(64),
    provider_impact: true,
    impact_preview: {
      summary: 'Confirmation required; sandboxed fixture executor only.',
      provider_impact: true,
      provider_effect: 'confirmation_required_sandboxed_fixture_only',
      execution_mode: 'SANDBOXED_FIXTURE',
      live_provider_calls: 0,
      confirmation_required: true,
    },
    duplicate: false,
    existing_job: null,
    requires_confirmation: true,
    execution_mode: 'SANDBOXED_FIXTURE',
    confirmation_token: 'signed-token-value',
    confirmation_expires_at: '2026-12-28T05:40:00.000000Z',
    ...overrides,
  };
}

type FetchResult = { status: number; json: () => Promise<unknown> };
type FetchMock = (url: string, init?: RequestInit) => Promise<FetchResult>;

function fetchResponse(status: number, data: unknown): Promise<FetchResult> {
  return Promise.resolve({
    status,
    json: async () => data,
  });
}

function requestBody(
  fetchMock: ReturnType<typeof vi.fn<FetchMock>>,
  index: number,
): unknown {
  const call = fetchMock.mock.calls[index];
  expect(call).toBeDefined();
  const init = call?.[1];
  expect(typeof init?.body).toBe('string');
  return JSON.parse(String(init?.body));
}

describe('Phase 7C-2 research jobs pages', () => {
  beforeEach(() => {
    state.clearHistory.mockClear();
    state.props = { ...base, jobs: [], truncated: false, operations };
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  test('jobs page renders summary, job rows and empty state', () => {
    const queued = jobRecord();
    const running = jobRecord({
      id: '22222222-3333-4444-8555-666666666666',
      operation: 'bounded_scan',
      operation_label: 'Bounded scan',
      status: 'RUNNING',
      provider_impact: true,
      progress_percent: 55,
      progress_message: 'Running deterministic sandbox scan fixture',
      attempt_count: 1,
      worker_id: 'worker-abc',
      parameters: {
        segment: 'NSE_EQ',
        symbol: 'NORTHSTAR',
      },
      confirmed_at: '2026-12-28T05:29:00.000000Z',
    });
    state.props = {
      ...base,
      jobs: [running, queued],
      truncated: false,
      operations,
    };
    render(<Jobs />);
    expect(screen.getByRole('heading', { name: 'Research jobs' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Jobs' })).toHaveAttribute(
      'href',
      '/jobs/',
    );
    const summary = screen.getByRole('region', { name: 'Job summary' });
    expect(within(summary).getAllByText('2').length).toBe(2);
    expect(within(summary).getAllByText('0').length).toBe(2);
    const table = screen.getByRole('region', { name: 'Research jobs table' });
    expect(within(table).getByText('RUNNING')).toBeInTheDocument();
    expect(within(table).getByText('QUEUED')).toBeInTheDocument();
    expect(within(table).getByText('55%')).toBeInTheDocument();
    expect(
      within(table).getByText('Running deterministic sandbox scan fixture'),
    ).toBeInTheDocument();
    expect(within(table).getAllByText('SANDBOXED_FIXTURE').length).toBe(2);
    expect(within(table).getByText('Required')).toBeInTheDocument();
    expect(within(table).getByText('None')).toBeInTheDocument();
    expect(within(table).getAllByText(/28 Dec 2026/).length).toBeGreaterThan(0);
    expect(within(table).getAllByText(/05:30 UTC/).length).toBeGreaterThan(0);
    expect(
      within(table).getByRole('link', { name: /Open job 22222222/ }),
    ).toHaveAttribute('href', '/jobs/22222222-3333-4444-8555-666666666666/');
  });

  test('empty and truncated jobs states are explicit', () => {
    state.props = { ...base, jobs: [], truncated: true, operations };
    render(<Jobs />);
    expect(
      screen.getByText(/No research jobs have been queued yet/),
    ).toBeInTheDocument();
    expect(screen.getByText(/Older job records were omitted/)).toBeInTheDocument();
    expect(
      screen.queryByRole('region', { name: 'Research jobs table' }),
    ).not.toBeInTheDocument();
  });

  test('provider-impact preview requires confirmation and queues with token', async () => {
    const fetchMock = vi
      .fn<FetchMock>()
      .mockReturnValueOnce(fetchResponse(200, previewResponse()))
      .mockReturnValueOnce(
        fetchResponse(201, {
          status: 'QUEUED',
          reason: null,
          job: jobRecord({
            id: '33333333-4444-4555-8666-777777777777',
            operation: 'bounded_scan',
            operation_label: 'Bounded scan',
            provider_impact: true,
            confirmation_required: true,
            parameters: {
              profile: 'NIFTY_100',
              from_date: '2026-10-01',
              to_date: '2026-12-24',
            },
            confirmed_at: '2026-12-28T05:30:05.000000Z',
          }),
        }),
      );
    vi.stubGlobal('fetch', fetchMock);
    render(<Jobs />);
    fireEvent.change(screen.getByLabelText('Operation'), {
      target: { value: 'bounded_scan' },
    });
    fireEvent.change(screen.getByLabelText('From date'), {
      target: { value: '2026-10-01' },
    });
    fireEvent.change(screen.getByLabelText('To date'), {
      target: { value: '2026-12-24' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Preview impact' }));
    expect(await screen.findByRole('heading', { name: 'Impact preview' })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/jobs/preview',
      expect.objectContaining({
        method: 'POST',
        headers: expect.objectContaining({ 'X-CSRFToken': 'csrf-7c2' }),
      }),
    );
    expect(requestBody(fetchMock, 0)).toEqual({
      operation: 'bounded_scan',
      parameters: {
        profile: 'NIFTY_100',
        from_date: '2026-10-01',
        to_date: '2026-12-24',
      },
    });
    expect(screen.getByText('Provider impact required')).toBeInTheDocument();
    expect(screen.getByText('No duplicate')).toBeInTheDocument();
    const confirmButton = screen.getByRole('button', {
      name: 'Confirm and queue job',
    });
    expect(confirmButton).toBeDisabled();
    fireEvent.click(screen.getByLabelText(/I confirm this provider-impact/));
    expect(confirmButton).toBeEnabled();
    fireEvent.click(confirmButton);
    expect(
      await screen.findByText(/Job queued\. Provider effects remain sandboxed fixture only\./),
    ).toBeInTheDocument();
    expect(fetchMock.mock.calls[1]?.[0]).toBe('/api/jobs');
    expect(requestBody(fetchMock, 1)).toEqual({
      operation: 'bounded_scan',
      parameters: {
        profile: 'NIFTY_100',
        from_date: '2026-10-01',
        to_date: '2026-12-24',
      },
      confirm_provider_impact: true,
      confirmation_token: 'signed-token-value',
    });
    expect(
      await screen.findByRole('link', { name: 'Open job 33333333' }),
    ).toBeInTheDocument();
    expect(screen.getAllByText('Bounded scan').length).toBeGreaterThan(0);
  });

  test('non-provider preview queues without confirmation token', async () => {
    const fetchMock = vi
      .fn<FetchMock>()
      .mockReturnValueOnce(
        fetchResponse(
          200,
          previewResponse({
            operation: 'coverage_refresh',
            operation_label: 'Coverage refresh',
            parameters: {},
            provider_impact: false,
            requires_confirmation: false,
            confirmation_token: null,
            confirmation_expires_at: null,
            impact_preview: {
              summary: 'Reads the retained coverage snapshot only.',
              provider_impact: false,
              execution_mode: 'SANDBOXED_FIXTURE',
              live_provider_calls: 0,
              provider_effect: 'none_retained_snapshot_read_only',
            },
          }),
        ),
      )
      .mockReturnValueOnce(
        fetchResponse(201, {
          status: 'QUEUED',
          job: jobRecord(),
        }),
      );
    vi.stubGlobal('fetch', fetchMock);
    render(<Jobs />);
    fireEvent.click(screen.getByRole('button', { name: 'Preview impact' }));
    expect(await screen.findByText('No provider impact')).toBeInTheDocument();
    expect(screen.getByText('No duplicate')).toBeInTheDocument();
    expect(
      screen.queryByLabelText(/I confirm this provider-impact/),
    ).not.toBeInTheDocument();
    const queueButton = screen.getByRole('button', { name: 'Queue job' });
    expect(queueButton).toBeEnabled();
    fireEvent.click(queueButton);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    const body = requestBody(fetchMock, 1);
    expect(body).toEqual({
      operation: 'coverage_refresh',
      parameters: {},
      confirm_provider_impact: false,
    });
    expect(body).not.toHaveProperty('confirmation_token');
  });

  test('duplicate preview shows existing link and disables queueing', async () => {
    const existing = {
      id: '44444444-5555-4666-8777-888888888888',
      operation: 'bounded_scan',
      status: 'QUEUED',
      progress_percent: 0,
      provider_impact: true,
      execution_mode: 'SANDBOXED_FIXTURE',
      created_at: '2026-12-28T05:30:00.000000Z',
    };
    const fetchMock = vi.fn<FetchMock>().mockReturnValueOnce(
      fetchResponse(
        200,
        previewResponse({ duplicate: true, existing_job: existing }),
      ),
    );
    vi.stubGlobal('fetch', fetchMock);
    render(<Jobs />);
    fireEvent.click(screen.getByRole('button', { name: 'Preview impact' }));
    expect(await screen.findByText('Existing job found')).toBeInTheDocument();
    const existingLink = await screen.findByRole('link', {
      name: /44444444 · QUEUED/,
    });
    expect(existingLink).toHaveAttribute(
      'href',
      '/jobs/44444444-5555-4666-8777-888888888888/',
    );
    expect(screen.getByRole('button', { name: 'Confirm and queue job' })).toBeDisabled();
    expect(
      screen.getByText(/Queueing disabled for this duplicate/),
    ).toBeInTheDocument();
  });

  test('preview and queue errors render safe server messages', async () => {
    const fetchMock = vi
      .fn<FetchMock>()
      .mockReturnValueOnce(
        fetchResponse(400, {
          status: 'REJECTED',
          reason: 'INVALID_SYMBOL',
          message: 'Invalid NSE equity symbol.',
        }),
      );
    vi.stubGlobal('fetch', fetchMock);
    render(<Jobs />);
    fireEvent.click(screen.getByRole('button', { name: 'Preview impact' }));
    expect(
      await screen.findByText(/Invalid NSE equity symbol\. \(INVALID_SYMBOL\)/),
    ).toBeInTheDocument();
    fetchMock.mockReturnValueOnce(
      fetchResponse(
        200,
        previewResponse({
          operation: 'bounded_download',
          operation_label: 'Bounded download',
          parameters: {},
          provider_impact: false,
          requires_confirmation: false,
          confirmation_token: null,
          confirmation_expires_at: null,
        }),
      ),
    );
    fireEvent.change(screen.getByLabelText('Operation'), {
      target: { value: 'bounded_download' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Preview impact' }));
    await screen.findByRole('heading', { name: 'Impact preview' });
    fetchMock.mockReturnValueOnce(
      fetchResponse(503, {
        status: 'UNAVAILABLE',
        reason: 'QUEUE_UNAVAILABLE',
        message: 'Job queue is unavailable; no job was queued.',
      }),
    );
    fireEvent.click(screen.getByRole('button', { name: 'Queue job' }));
    expect(
      await screen.findByText(
        /Job queue is unavailable; no job was queued\. \(QUEUE_UNAVAILABLE\)/,
      ),
    ).toBeInTheDocument();
  });

  test('job detail shows progress, badges, timestamps, result and audit trail', () => {
    const events = [
      auditEvent('PREVIEWED', { details: { provider_impact: true } }),
      auditEvent('QUEUED'),
      auditEvent('STARTED', { actor: null, details: { attempt: 1 } }),
      auditEvent('PROGRESS', {
        actor: null,
        details: { percent: 55, message: 'Running fixture' },
      }),
    ];
    const job = jobRecord({
      id: '55555555-6666-4777-8888-999999999999',
      operation: 'bounded_scan',
      operation_label: 'Bounded scan',
      status: 'RUNNING',
      provider_impact: true,
      confirmation_required: true,
      confirmed_at: '2026-12-28T05:29:00.000000Z',
      progress_percent: 55,
      progress_message: 'Running fixture',
      attempt_count: 1,
      worker_id: 'worker-1',
      lease_expires_at: '2026-12-28T05:31:00.000000Z',
      parameters: {
        profile: 'NIFTY_100',
        from_date: '2026-10-01',
        to_date: '2026-12-24',
        symbol: 'ABCDEFGHIJKLMNOPQRSTUVWXYZ012345',
      },
      result_summary: { fixture_label: 'SANDBOXED_FIXTURE_ONLY' },
      started_at: '2026-12-28T05:30:01.000000Z',
      audit_events: events,
    });
    state.props = { ...base, job, reason: null };
    render(<JobDetail />);
    expect(screen.getByRole('heading', { name: 'Job 55555555' })).toBeInTheDocument();
    const progressbar = screen.getByRole('progressbar', { name: 'Job progress' });
    expect(progressbar).toHaveAttribute('max', '100');
    expect(progressbar).toHaveProperty('value', 55);
    expect(screen.getAllByText('SANDBOXED_FIXTURE').length).toBeGreaterThan(0);
    expect(
      screen.getByText(/Sandboxed fixture execution only\. No live provider HTTP call/),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/28 Dec 2026/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/05:30 UTC/).length).toBeGreaterThan(0);
    expect(screen.getByText('ABCDEFGHIJKLMNOPQRSTUVWXYZ012345')).toBeInTheDocument();
    expect(screen.getByText('SANDBOXED_FIXTURE_ONLY')).toBeInTheDocument();
    const timeline = screen.getByRole('region', { name: 'Job audit trail' });
    expect(within(timeline).getByText('PREVIEWED')).toBeInTheDocument();
    expect(within(timeline).getByText('PROGRESS')).toBeInTheDocument();
    expect(within(timeline).getAllByText('worker').length).toBeGreaterThan(0);
    expect(screen.getByRole('button', { name: 'Cancel job' })).toBeEnabled();
    expect(screen.queryByText(/Job unavailable/)).not.toBeInTheDocument();
  });

  test('cancelling a running job updates state and audit trail', async () => {
    const initial = jobRecord({
      id: '66666666-7777-4888-8999-aaaaaaaaaaaa',
      status: 'RUNNING',
      progress_percent: 55,
      progress_message: 'Running fixture',
      attempt_count: 1,
      worker_id: 'worker-1',
      started_at: '2026-12-28T05:30:01.000000Z',
      audit_events: [
        auditEvent('PREVIEWED'),
        auditEvent('QUEUED'),
        auditEvent('STARTED', { actor: null }),
        auditEvent('PROGRESS', { actor: null, details: { percent: 55 } }),
      ],
    });
    const cancelled = {
      ...initial,
      status: 'CANCELLED',
      cancel_requested: true,
      progress_message: 'Cancelled',
      finished_at: '2026-12-28T05:31:00.000000Z',
      audit_events: [
        ...(initial.audit_events ?? []),
        auditEvent('CANCEL_REQUESTED'),
        auditEvent('CANCELLED', { actor: null }),
      ],
    };
    const fetchMock = vi.fn<FetchMock>().mockReturnValueOnce(
      fetchResponse(200, {
        status: 'CANCELLED',
        reason: null,
        job: cancelled,
      }),
    );
    vi.stubGlobal('fetch', fetchMock);
    state.props = { ...base, job: initial, reason: null };
    render(<JobDetail />);
    fireEvent.click(screen.getByRole('button', { name: 'Cancel job' }));
    expect(await screen.findByText('Job cancelled.')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/jobs/66666666-7777-4888-8999-aaaaaaaaaaaa/cancel',
      expect.objectContaining({
        method: 'POST',
        headers: expect.objectContaining({ 'X-CSRFToken': 'csrf-7c2' }),
      }),
    );
    expect(screen.queryByRole('button', { name: 'Cancel job' })).not.toBeInTheDocument();
    expect(screen.getAllByText('CANCELLED').length).toBeGreaterThan(0);
    const timeline = screen.getByRole('region', { name: 'Job audit trail' });
    expect(within(timeline).getByText('CANCEL_REQUESTED')).toBeInTheDocument();
    expect(within(timeline).getByText('CANCELLED')).toBeInTheDocument();
  });

  test('failed job detail shows sanitized error and unavailable result state', () => {
    const job = jobRecord({
      status: 'FAILED',
      provider_impact: true,
      error_code: 'EXECUTION_FAILED',
      error_message: 'Sandboxed job execution failed.',
      progress_percent: 20,
      progress_message: 'Failed',
      finished_at: '2026-12-28T05:31:00.000000Z',
      audit_events: [
        auditEvent('PREVIEWED'),
        auditEvent('QUEUED'),
        auditEvent('STARTED', { actor: null }),
        auditEvent('FAILED', { actor: null, details: { error_code: 'EXECUTION_FAILED' } }),
      ],
    });
    state.props = { ...base, job, reason: null };
    render(<JobDetail />);
    expect(screen.getAllByText('EXECUTION_FAILED').length).toBeGreaterThan(0);
    expect(screen.getByText('Sandboxed job execution failed.')).toBeInTheDocument();
    expect(
      screen.getByText(/No result summary has been recorded/),
    ).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Cancel job' })).not.toBeInTheDocument();
  });

  test('job detail unavailable state exposes reason without job data', () => {
    state.props = { ...base, job: null, reason: 'JOB_NOT_FOUND' };
    render(<JobDetail />);
    expect(
      screen.getByRole('heading', { name: 'Job unavailable', level: 2 }),
    ).toBeInTheDocument();
    expect(screen.getByTestId('job-reason')).toHaveTextContent('JOB_NOT_FOUND');
    expect(screen.getByRole('link', { name: /Return to jobs/ })).toHaveAttribute(
      'href',
      '/jobs/',
    );
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
  });

  test('backtest_run builder sends canonical profiles list and custom starting cash', async () => {
    const backtestMeta: JobOperationMeta = {
      key: 'backtest_run',
      label: 'Backtest run',
      provider_impact: false,
      confirmation_required: false,
      description: 'Bounded retained sandboxed fixture backtest replay.',
      profiles: [],
      timeframes: [],
      backtest_profiles: ['BASELINE_R4', 'NOVOL25_RETAIN', 'GATE_RANK_NOVOL_PLUS_RETAIN'],
      max_backtest_profiles: 4,
      cash_presets: [1000000, 2500000],
      cash_bounds: { min: 50000, max: 100000000 },
      date_bounds: {
        min_date: '2000-01-01',
        max_date: '2035-12-31',
        max_span_days: 5479,
      },
      cost_bps_min: 0,
      cost_bps_max: 500,
      execution_mode: 'SANDBOXED_FIXTURE',
    };
    const params = {
      profiles: ['BASELINE_R4', 'NOVOL25_RETAIN'],
      from_date: '2026-01-01',
      to_date: '2026-12-31',
      starting_cash_inr: 1500000,
      cost_bps: 25,
    };
    const fetchMock = vi.fn<FetchMock>().mockReturnValueOnce(
      fetchResponse(
        200,
        previewResponse({
          operation: 'backtest_run',
          operation_label: 'Backtest run',
          parameters: params,
          provider_impact: false,
          requires_confirmation: false,
          confirmation_token: null,
          confirmation_expires_at: null,
          impact_preview: {
            summary: 'Sandboxed fixture replay; no live engine.',
            provider_impact: false,
            provider_effect: 'none_sandboxed_fixture_replay',
            execution_mode: 'SANDBOXED_FIXTURE',
            live_provider_calls: 0,
            confirmation_required: false,
          },
        }),
      ),
    );
    vi.stubGlobal('fetch', fetchMock);
    state.props = {
      ...base,
      jobs: [],
      truncated: false,
      operations: [...operations, backtestMeta],
    };
    render(<Jobs />);
    fireEvent.change(screen.getByLabelText('Operation'), {
      target: { value: 'backtest_run' },
    });
    expect(screen.getByLabelText('BASELINE_R4')).toBeChecked();
    expect(screen.queryByLabelText('swing-growth-v5')).not.toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('NOVOL25_RETAIN'));
    fireEvent.change(screen.getByLabelText('Starting cash (₹)'), {
      target: { value: '1500000' },
    });
    fireEvent.change(screen.getByLabelText('From date'), {
      target: { value: '2026-01-01' },
    });
    fireEvent.change(screen.getByLabelText('To date'), {
      target: { value: '2026-12-31' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Preview impact' }));
    expect(
      await screen.findByRole('heading', { name: 'Impact preview' }),
    ).toBeInTheDocument();
    expect(requestBody(fetchMock, 0)).toEqual({
      operation: 'backtest_run',
      parameters: params,
    });
  });

  test('stale preview response is discarded after request fields change', async () => {
    let resolvePreview: ((value: FetchResult) => void) | undefined;
    const fetchMock = vi.fn<FetchMock>().mockImplementation(
      () =>
        new Promise<FetchResult>((resolve) => {
          resolvePreview = resolve;
        }),
    );
    vi.stubGlobal('fetch', fetchMock);
    render(<Jobs />);

    fireEvent.click(screen.getByRole('button', { name: 'Preview impact' }));
    fireEvent.change(screen.getByLabelText('Operation'), {
      target: { value: 'bounded_scan' },
    });
    resolvePreview?.({
      status: 200,
      json: async () =>
        previewResponse({
          operation: 'coverage_refresh',
          parameters: {},
          requires_confirmation: false,
          confirmation_token: null,
        }),
    });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByText('Impact preview')).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'Queue job' }),
    ).not.toBeInTheDocument();
  });
});
