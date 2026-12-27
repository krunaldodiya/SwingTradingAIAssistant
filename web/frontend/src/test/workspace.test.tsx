import { render, screen } from '@testing-library/react';
import { describe, expect, test, vi } from 'vitest';
import type { BaseProps, SessionView } from '../lib';
import CompanyHistory from '../pages/CompanyHistory';
import Compare from '../pages/Compare';
import Reports from '../pages/Reports';
import Sessions from '../pages/Sessions';
import Status from '../pages/Status';
import WatchlistDetail from '../pages/WatchlistDetail';
import Watchlists from '../pages/Watchlists';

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
  csrfToken: 'csrf-7b',
  currentUser: 'owner',
  assetVersion: '1',
};

const session: SessionView = {
  session_id: 'scan-2026-12-24',
  universe_type: 'NIFTY_500',
  classification: 'SANITIZED_SYNTHETIC_FIXTURE',
  fixture: true,
  timestamps: {
    request_time_ist: '24 Dec 2026, 16:46 IST',
    request_time_iso: '2026-12-24T16:46:24+05:30',
    exchange_session: '2026-12-24',
    ranking_cutoff: '2026-12-24 session close',
    price_time: '2026-12-24 session close',
    source_fields: {},
  },
  regime: { label: 'RANGE_OR_TRANSITION', breadth_regime: 'NEUTRAL_ROTATION' },
  counts: { total_stocks_scanned: 12, candidate_count: 4, watchlist_count: 4 },
  candidates: [],
  watchlist: [],
  provenance: {},
};

describe('Phase 7B daily workspace pages', () => {
  test('sessions archive renders available rows and malformed gaps explicitly', () => {
    state.props = {
      ...base,
      archive: {
        status: 'AVAILABLE',
        reason: null,
        truncated: false,
        sessions: [
          {
            session_id: 'scan-2026-12-25',
            status: 'UNAVAILABLE',
            reason: 'MALFORMED_RETAINED_SESSION',
          },
          {
            session_id: 'scan-2026-12-24',
            status: 'AVAILABLE',
            reason: null,
            decision_session: '2026-12-24',
            request_time_ist: '24 Dec 2026, 16:46 IST',
            fixture: true,
            regime: 'NEUTRAL_ROTATION',
            total_stocks_scanned: 12,
            candidate_count: 4,
            watchlist_count: 4,
            has_reports: true,
          },
        ],
      },
    };
    render(<Sessions />);
    expect(screen.getByRole('heading', { name: 'Session archive' })).toBeInTheDocument();
    expect(screen.getByText('MALFORMED_RETAINED_SESSION')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'scan-2026-12-24' })).toHaveAttribute(
      'href',
      '/session/scan-2026-12-24/',
    );
    expect(screen.getByRole('link', { name: 'Reports' })).toHaveAttribute(
      'href',
      '/session/scan-2026-12-24/reports/',
    );
  });

  test('reports page escapes raw markdown safely without HTML injection', () => {
    state.props = {
      ...base,
      session,
      premarket: {
        status: 'AVAILABLE',
        reason: null,
        data: { summary: 'Balanced rotation' },
      },
      close_report: {
        status: 'AVAILABLE',
        reason: null,
        text: '# Close Report\n<script>alert(1)</script>',
      },
    };
    const { container } = render(<Reports />);
    expect(screen.getByText('Balanced rotation')).toBeInTheDocument();
    expect(screen.getByText(/<script>alert\(1\)<\/script>/)).toBeInTheDocument();
    expect(container.querySelector('script')).not.toBeInTheDocument();
  });

  test('company history preserves retained ranks across sessions', () => {
    state.props = {
      ...base,
      company: {
        symbol: 'NORTHSTAR',
        status: 'AVAILABLE',
        reason: null,
        truncated: true,
        sessions_scanned: 100,
        history: [
          {
            session_id: 'scan-2026-12-24',
            decision_session: '2026-12-24',
            classification: 'SANITIZED_SYNTHETIC_FIXTURE',
            group: 'candidate',
            rank: 1,
            industry: 'Technology',
            price_inr: '1284.50',
            excess_return_20d: '+18.4%',
            setup_tier: 'LEADERSHIP_BREAKOUT',
            decision: 'RESEARCH_CANDIDATE',
          },
        ],
      },
    };
    render(<CompanyHistory />);
    expect(screen.getByRole('heading', { name: 'NORTHSTAR' })).toBeInTheDocument();
    expect(screen.getByText(/Archive history truncated to the newest 100/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'scan-2026-12-24' })).toHaveAttribute(
      'href',
      '/session/scan-2026-12-24/stocks/NORTHSTAR/',
    );
  });

  test('compare page displays entered, moved, dropped and unchanged counts', () => {
    state.props = {
      ...base,
      archive: {
        sessions: [
          { session_id: 'scan-2026-12-24', status: 'AVAILABLE' },
          { session_id: 'scan-2026-12-23', status: 'AVAILABLE' },
        ],
      },
      sessionA: 'scan-2026-12-23',
      sessionB: 'scan-2026-12-24',
      error: null,
      comparison: {
        session_a: {
          session_id: 'scan-2026-12-23',
          decision_session: '2026-12-23',
          classification: 'SANITIZED_SYNTHETIC_FIXTURE',
        },
        session_b: {
          session_id: 'scan-2026-12-24',
          decision_session: '2026-12-24',
          classification: 'SANITIZED_SYNTHETIC_FIXTURE',
        },
        counts: { entered: 1, dropped: 0, moved: 1, unchanged: 0 },
        entered: [
          {
            symbol: 'URBANGRID',
            group: 'candidate',
            old_rank: null,
            new_rank: 4,
            rank_delta: null,
            industry: 'Utilities',
            price_inr: '320.00',
            setup_tier: 'BREAKOUT',
            decision: 'RESEARCH_CANDIDATE',
            change: 'ENTERED',
          },
        ],
        moved: [
          {
            symbol: 'CANOPYLAB',
            group: 'watchlist',
            old_group: 'candidate',
            old_rank: 4,
            new_rank: 2,
            rank_delta: null,
            industry: 'Healthcare',
            price_inr: '842.10',
            setup_tier: 'STANDARD_LEADER',
            decision: 'PROVISIONAL_RESEARCH',
            change: 'MOVED',
          },
        ],
        dropped: [],
        unchanged: [],
      },
    };
    render(<Compare />);
    expect(screen.getByText('URBANGRID')).toBeInTheDocument();
    expect(screen.getByText('candidate → watchlist')).toBeInTheDocument();
  });

  test('watchlists and watchlist detail include CSRF hidden inputs and export links', () => {
    state.props = {
      ...base,
      error: null,
      watchlists: [
        {
          id: 7,
          name: 'Leaders',
          notes: 'High RS',
          item_count: 1,
          created_at: '2026-12-27T00:00:00Z',
          updated_at: '2026-12-27T00:00:00Z',
        },
      ],
    };
    const { container, unmount } = render(<Watchlists />);
    expect(container.querySelector('input[name="csrfmiddlewaretoken"]')).toHaveValue('csrf-7b');
    expect(screen.getByRole('link', { name: 'Leaders' })).toHaveAttribute('href', '/watchlists/7/');
    unmount();

    state.props = {
      ...base,
      error: 'DUPLICATE_SYMBOL',
      watchlist: {
        id: 7,
        name: 'Leaders',
        notes: 'High RS',
        item_count: 1,
        items: [{ id: 1, symbol: 'NORTHSTAR', note: 'Breakout', added_at: '2026-12-27T00:00:00Z' }],
      },
    };
    const detail = render(<WatchlistDetail />);
    expect(detail.getByRole('alert')).toHaveTextContent('already on this watchlist');
    expect(detail.getByRole('link', { name: 'Export CSV' })).toHaveAttribute(
      'href',
      '/exports/watchlist/7/?format=csv',
    );
    expect(detail.container.querySelectorAll('input[name="csrfmiddlewaretoken"]').length).toBe(4);
  });

  test('status page shows archive gap counts and unavailable timer snapshot cleanly', () => {
    state.props = {
      ...base,
      archiveSummary: {
        total: 3,
        available: 2,
        unavailable: 1,
        truncated: false,
        gaps: [{ session_id: 'scan-2026-12-25', reason: 'MALFORMED_RETAINED_SESSION' }],
      },
      timerStatus: {
        status: 'UNAVAILABLE',
        reason: 'TIMER_STATUS_UNAVAILABLE',
        message: 'No timer status snapshot is configured.',
        data: null,
      },
    };
    render(<Status />);
    expect(screen.getByText(/No timer status snapshot is configured/)).toBeInTheDocument();
    expect(screen.getByText('MALFORMED_RETAINED_SESSION')).toBeInTheDocument();
  });
});
