import { render, screen, within } from '@testing-library/react';
import { describe, expect, test, vi } from 'vitest';
import Coverage from '../pages/Coverage';
import Query from '../pages/Query';
import type {
  BaseProps,
  CoverageMonthEvidence,
  CoverageReport,
  QueryReport,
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
    'aria-current': ariaCurrent,
  }: {
    href: string;
    children: React.ReactNode;
    className?: string;
    'aria-current'?: 'page' | undefined;
  }) => (
    <a href={href} className={className} aria-current={ariaCurrent}>
      {children}
    </a>
  ),
}));

const base: BaseProps = {
  csrfToken: 'csrf-7c1',
  currentUser: 'owner',
  assetVersion: '1',
};

function verifiedMonth(month: string, rows: number): CoverageMonthEvidence {
  return {
    month,
    coverage_state: 'VERIFIED',
    actual_from_ts: `${month}-01T03:45:00.000000Z`,
    actual_to_ts: `${month}-28T09:59:00.000000Z`,
    row_count: rows,
    checksum_sha256: 'a'.repeat(64),
    candle_schema_version: 3,
    validation_policy_version: `nse-equity-month@v1+sessions-sha256:${'b'.repeat(64)}`,
    schedule_digest_sha256: 'b'.repeat(64),
    failure_category: null,
    validation_reason: 'NONE',
    data_cutoff: null,
    session_complete: null,
  };
}

function provisionalMonth(month: string, rows: number): CoverageMonthEvidence {
  return {
    month,
    coverage_state: 'PROVISIONAL',
    actual_from_ts: `${month}-01T03:45:00.000000Z`,
    actual_to_ts: `${month}-24T09:59:00.000000Z`,
    row_count: rows,
    checksum_sha256: 'c'.repeat(64),
    candle_schema_version: 3,
    validation_policy_version: null,
    schedule_digest_sha256: 'b'.repeat(64),
    failure_category: null,
    validation_reason: null,
    data_cutoff: `${month}-24T09:59:00.000000Z`,
    session_complete: true,
  };
}

function missingMonth(month: string): CoverageMonthEvidence {
  return {
    month,
    coverage_state: 'MISSING',
    actual_from_ts: null,
    actual_to_ts: null,
    row_count: null,
    checksum_sha256: null,
    candle_schema_version: null,
    validation_policy_version: null,
    schedule_digest_sha256: null,
    failure_category: null,
    validation_reason: null,
    data_cutoff: null,
    session_complete: null,
  };
}

function coverageReport(): CoverageReport {
  return {
    contract_version: 'v1',
    command: 'coverage',
    status: 'SUCCEEDED',
    failure: null,
    provider_attempt_count: 0,
    payload: {
      request: {
        segment: 'NSE_EQ',
        symbol: 'NORTHSTAR',
        from_date: '2026-10-01',
        to_date: '2026-12-24',
      },
      overall_state: 'PROVISIONAL',
      planned_count: 3,
      verified_count: 2,
      provisional_count: 1,
      missing_count: 0,
      insufficient_count: 0,
      stale_count: 0,
      corrupt_count: 0,
      schedule_unproven_count: 0,
      months: [
        verifiedMonth('2026-10', 7500),
        verifiedMonth('2026-11', 7200),
        provisionalMonth('2026-12', 5100),
      ],
    },
  };
}

function queryReport(): QueryReport {
  return {
    contract_version: 'v1',
    command: 'query',
    status: 'SUCCEEDED',
    failure: null,
    provider_attempt_count: 0,
    payload: {
      request: {
        segment: 'NSE_EQ',
        symbol: 'NORTHSTAR',
        from_date: '2026-12-22',
        to_date: '2026-12-24',
        timeframe: '1d',
        fields: ['ts', 'open', 'high', 'low', 'close', 'volume'],
        max_rows: 10,
      },
      calculation_version: 'nse-session-ohlcv@v1',
      adjustment_state: 'raw',
      row_count: 3,
      months: [provisionalMonth('2026-12', 5100)],
      rows: [
        {
          ts: '2026-12-22T03:45:00.000000Z',
          open: 1280.0,
          high: 1292.5,
          low: 1275.0,
          close: 1288.0,
          volume: 1430000,
        },
        {
          ts: '2026-12-23T03:45:00.000000Z',
          open: 1288.5,
          high: 1298.0,
          low: 1282.0,
          close: 1294.5,
          volume: 1610000,
        },
        {
          ts: '2026-12-24T03:45:00.000000Z',
          open: 1295.0,
          high: 1304.0,
          low: 1289.5,
          close: 1300.5,
          volume: 1525000,
        },
      ],
    },
  };
}

describe('Phase 7C-1 coverage and query snapshot pages', () => {
  test('coverage page is table-first with retained counts, months and provenance', () => {
    const report = coverageReport();
    state.props = {
      ...base,
      coverage: { status: 'AVAILABLE', reason: null, report },
    };
    render(<Coverage />);
    expect(screen.getByRole('heading', { name: 'Coverage', level: 1 })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Coverage' })).toHaveAttribute(
      'href',
      '/coverage/',
    );
    expect(screen.getByRole('link', { name: 'Query' })).toHaveAttribute('href', '/query/');
    expect(screen.getByText('NORTHSTAR')).toBeInTheDocument();
    expect(screen.getByText(/includes provisional month evidence/)).toBeInTheDocument();
    const table = screen.getByRole('region', { name: 'Coverage month evidence table' });
    expect(within(table).getByText('Oct 2026')).toBeInTheDocument();
    expect(within(table).getByText('7,500')).toBeInTheDocument();
    expect(within(table).getByText('PROVISIONAL')).toBeInTheDocument();
    expect(within(table).getByText('Session complete')).toBeInTheDocument();
    expect(within(table).getByText('Pending closed-month validation')).toBeInTheDocument();
    expect(within(table).getAllByText('VERIFIED').length).toBeGreaterThan(0);
  });

  test('coverage missing rows stay unavailable instead of zero-filled', () => {
    const report = coverageReport();
    if (!report.payload) {
      throw new Error('fixture payload required');
    }
    report.payload.months = [verifiedMonth('2026-10', 7500), missingMonth('2026-11')];
    report.payload.planned_count = 2;
    report.payload.verified_count = 1;
    report.payload.provisional_count = 0;
    report.payload.missing_count = 1;
    report.payload.overall_state = 'MISSING';
    report.payload.request.to_date = '2026-11-30';
    report.status = 'INSUFFICIENT_EVIDENCE';
    report.failure = {
      code: 'COVERAGE_INSUFFICIENT',
      run_failure_code: null,
      historical_fetch_code: null,
      failure_category: null,
      validation_reason: null,
      months: ['2026-11'],
    };
    state.props = {
      ...base,
      coverage: { status: 'AVAILABLE', reason: null, report },
    };
    render(<Coverage />);
    expect(screen.getByRole('alert')).toHaveTextContent('COVERAGE_INSUFFICIENT');
    expect(screen.getByText('Affected months')).toBeInTheDocument();
    const table = screen.getByRole('region', { name: 'Coverage month evidence table' });
    expect(within(table).getByText('Rows unavailable')).toBeInTheDocument();
    expect(within(table).getByText('Checksum unavailable')).toBeInTheDocument();
    expect(within(table).queryByText('0')).not.toBeInTheDocument();
  });

  test('coverage unavailable state exposes reason without values or tables', () => {
    state.props = {
      ...base,
      coverage: { status: 'UNAVAILABLE', reason: 'MALFORMED_COVERAGE_REPORT', report: null },
    };
    render(<Coverage />);
    expect(
      screen.getByRole('heading', { name: 'Coverage snapshot unavailable' }),
    ).toBeInTheDocument();
    expect(screen.getByTestId('coverage-reason')).toHaveTextContent(
      'MALFORMED_COVERAGE_REPORT',
    );
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(screen.queryByText('0')).not.toBeInTheDocument();
  });

  test('coverage long symbol text wraps without inventing data', () => {
    const report = coverageReport();
    if (!report.payload) {
      throw new Error('fixture payload required');
    }
    report.payload.request.symbol = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ012345';
    state.props = {
      ...base,
      coverage: { status: 'AVAILABLE', reason: null, report },
    };
    render(<Coverage />);
    expect(
      screen.getByText('ABCDEFGHIJKLMNOPQRSTUVWXYZ012345'),
    ).toBeInTheDocument();
  });

  test('query page renders requested fields, formatted values and month evidence', () => {
    state.props = {
      ...base,
      query: { status: 'AVAILABLE', reason: null, report: queryReport() },
    };
    render(<Query />);
    expect(screen.getByRole('heading', { name: 'Query', level: 1 })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Query' })).toHaveAttribute(
      'href',
      '/query/',
    );
    expect(screen.getByText('nse-session-ohlcv@v1')).toBeInTheDocument();
    expect(screen.getByText('raw')).toBeInTheDocument();
    const rows = screen.getByRole('region', { name: 'Retained query rows table' });
    expect(within(rows).getByRole('columnheader', { name: 'Open (₹)' })).toBeInTheDocument();
    expect(within(rows).getByText('1,280.00')).toBeInTheDocument();
    expect(within(rows).getByText('14,30,000')).toBeInTheDocument();
    expect(within(rows).getAllByText(/22 Dec 2026/).length).toBeGreaterThan(0);
    expect(within(rows).getAllByText(/03:45 UTC/).length).toBeGreaterThan(0);
    const months = screen.getByRole('region', { name: 'Query month evidence table' });
    expect(within(months).getByText('PROVISIONAL')).toBeInTheDocument();
    expect(screen.getByText(/Month evidence includes provisional coverage/)).toBeInTheDocument();
  });

  test('query respects requested field subset and shows unavailable cells explicitly', () => {
    const report = queryReport();
    if (!report.payload) {
      throw new Error('fixture payload required');
    }
    report.payload.request.fields = ['ts', 'close'];
    report.payload.rows = [
      { ts: '2026-12-24T03:45:00.000000Z', close: 1300.5 },
      { ts: '2026-12-23T03:45:00.000000Z', close: null },
    ];
    report.payload.row_count = 2;
    state.props = {
      ...base,
      query: { status: 'AVAILABLE', reason: null, report },
    };
    render(<Query />);
    const rows = screen.getByRole('region', { name: 'Retained query rows table' });
    expect(within(rows).getByRole('columnheader', { name: 'Timestamp' })).toBeInTheDocument();
    expect(within(rows).getByRole('columnheader', { name: 'Close (₹)' })).toBeInTheDocument();
    expect(
      within(rows).queryByRole('columnheader', { name: 'Open (₹)' }),
    ).not.toBeInTheDocument();
    expect(within(rows).getByText('Price unavailable')).toBeInTheDocument();
    expect(within(rows).queryByText('0')).not.toBeInTheDocument();
  });

  test('query empty rows and insufficient evidence explain the gap', () => {
    const report = queryReport();
    if (!report.payload) {
      throw new Error('fixture payload required');
    }
    report.payload.row_count = 0;
    report.payload.rows = [];
    report.payload.months = [missingMonth('2026-12')];
    report.status = 'INSUFFICIENT_EVIDENCE';
    report.failure = {
      code: 'COVERAGE_INSUFFICIENT',
      run_failure_code: null,
      historical_fetch_code: null,
      failure_category: null,
      validation_reason: null,
      months: ['2026-12'],
    };
    state.props = {
      ...base,
      query: { status: 'AVAILABLE', reason: null, report },
    };
    render(<Query />);
    expect(screen.getByRole('alert')).toHaveTextContent('COVERAGE_INSUFFICIENT');
    expect(
      screen.getByText(/No rows were returned for this retained query/),
    ).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Retained query rows table' })).not.toBeInTheDocument();
    const months = screen.getByRole('region', { name: 'Query month evidence table' });
    expect(within(months).getByText('MISSING')).toBeInTheDocument();
  });

  test('query unavailable state exposes its reason without rows', () => {
    state.props = {
      ...base,
      query: { status: 'UNAVAILABLE', reason: 'QUERY_NOT_RETAINED', report: null },
    };
    render(<Query />);
    expect(
      screen.getByRole('heading', { name: 'Query snapshot unavailable' }),
    ).toBeInTheDocument();
    expect(screen.getByTestId('query-reason')).toHaveTextContent('QUERY_NOT_RETAINED');
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
  });
});
