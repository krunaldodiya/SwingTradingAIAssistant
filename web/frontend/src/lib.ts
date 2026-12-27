export type JsonRecord = Record<string, unknown>;

export type BaseProps = {
  csrfToken: string;
  currentUser: string;
  assetVersion: string;
};

export type SessionView = {
  session_id: string;
  universe_type: string;
  classification: string;
  fixture: boolean;
  timestamps: {
    request_time_ist: string;
    request_time_iso: string;
    exchange_session: string;
    ranking_cutoff: string;
    price_time: string;
    source_fields: Record<string, string>;
  };
  regime: Record<string, unknown>;
  counts: Record<string, unknown>;
  candidates: ShortlistRow[];
  watchlist: ShortlistRow[];
  provenance: Record<string, unknown>;
};

export type ShortlistRow = {
  bucket: 'candidate' | 'watchlist';
  rank: number;
  symbol: string;
  isin: string | null;
  exchange: string | null;
  universe_tier: string | null;
  industry: string | null;
  price_inr: string | number | null;
  decision: string | null;
  safety_status: string | null;
  setup_event: string | null;
  setup_direction: string | null;
  event_session: string | null;
  excess_return: string | number | null;
  performance_score: string | number | null;
};

export function displayValue(value: unknown): string | null {
  if (value === null || value === undefined || value === '') {
    return null;
  }
  if (typeof value === 'string' || typeof value === 'number') {
    return String(value);
  }
  if (typeof value === 'boolean') {
    return value ? 'Yes' : 'No';
  }
  if (Array.isArray(value)) {
    if (value.length === 0) {
      return null;
    }
    return value.map((item) => displayValue(item) ?? 'Unavailable').join(', ');
  }
  return null;
}

export function formatSessionDate(isoDate: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate);
  if (!match) {
    return isoDate;
  }
  const date = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
  return new Intl.DateTimeFormat('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(date);
}

export function rowMatches(
  row: ShortlistRow,
  query: string,
  industry: string,
  setup = '',
): boolean {
  const needle = query.trim().toLowerCase();
  if (industry && (row.industry ?? '') !== industry) {
    return false;
  }
  if (setup && (row.setup_event ?? '') !== setup) {
    return false;
  }
  if (!needle) {
    return true;
  }
  return [
    row.symbol,
    row.industry,
    row.setup_event,
    row.decision,
    row.safety_status,
    row.excess_return,
    row.performance_score,
  ]
    .filter((value) => value !== null && value !== undefined)
    .some((value) => String(value).toLowerCase().includes(needle));
}

export function stockHref(sessionId: string, symbol: string): string {
  return `/session/${encodeURIComponent(sessionId)}/stocks/${encodeURIComponent(symbol)}/`;
}

export function sessionHref(sessionId: string): string {
  return `/session/${encodeURIComponent(sessionId)}/`;
}

export function reportsHref(sessionId: string): string {
  return `/session/${encodeURIComponent(sessionId)}/reports/`;
}

export function companyHref(symbol: string): string {
  return `/companies/${encodeURIComponent(symbol)}/`;
}

export function exportSessionHref(sessionId: string, format: 'csv' | 'json'): string {
  return `/exports/session/${encodeURIComponent(sessionId)}/?format=${format}`;
}

export function redirectOnAuthFailure(
  status: number,
  navigate: (url: string) => void,
): boolean {
  if (status === 401) {
    navigate('/login');
    return true;
  }
  return false;
}

export function revalidateHistoryNavigation(
  event: Event,
  reload: () => void,
): void {
  event.stopImmediatePropagation();
  reload();
}
