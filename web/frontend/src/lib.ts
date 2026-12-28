export type JsonRecord = Record<string, unknown>;

export type BaseProps = {
  csrfToken: string;
  currentUser: string;
  assetVersion: string;
};

export type SnapshotResult<T> = {
  status: 'AVAILABLE' | 'UNAVAILABLE';
  reason: string | null;
  report: T | null;
};

export type PublicFailure = {
  code: string;
  run_failure_code: string | null;
  historical_fetch_code: string | null;
  failure_category: string | null;
  validation_reason: string | null;
  months: string[];
};

export type CoverageMonthEvidence = {
  month: string;
  coverage_state: string;
  actual_from_ts: string | null;
  actual_to_ts: string | null;
  row_count: number | null;
  checksum_sha256: string | null;
  candle_schema_version: number | null;
  validation_policy_version: string | null;
  schedule_digest_sha256: string | null;
  failure_category: string | null;
  validation_reason: string | null;
  data_cutoff: string | null;
  session_complete: boolean | null;
};

export type CoverageRequest = {
  segment: string;
  symbol: string;
  from_date: string;
  to_date: string;
};

export type CoveragePayload = {
  request: CoverageRequest;
  overall_state: string;
  planned_count: number;
  verified_count: number;
  provisional_count: number;
  missing_count: number;
  insufficient_count: number;
  stale_count: number;
  corrupt_count: number;
  schedule_unproven_count: number;
  months: CoverageMonthEvidence[];
};

export type CoverageReport = {
  contract_version: 'v1';
  command: 'coverage';
  status: string;
  failure: PublicFailure | null;
  provider_attempt_count: number;
  payload: CoveragePayload | null;
};

export type QueryField = 'ts' | 'open' | 'high' | 'low' | 'close' | 'volume';

export type QueryRequest = {
  segment: string;
  symbol: string;
  from_date: string;
  to_date: string;
  timeframe: string;
  fields: QueryField[];
  max_rows: number;
};

export type QueryRow = Partial<Record<QueryField, string | number | null>>;

export type QueryPayload = {
  request: QueryRequest;
  calculation_version?: string;
  adjustment_state?: string;
  bucket_minutes?: number;
  row_count: number;
  months: CoverageMonthEvidence[];
  rows: QueryRow[];
};

export type QueryReport = {
  contract_version: 'v1';
  command: 'query';
  status: string;
  failure: PublicFailure | null;
  provider_attempt_count: number;
  payload: QueryPayload | null;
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

export function formatMonthLabel(month: string): string {
  const match = /^(\d{4})-(\d{2})$/.exec(month);
  if (!match) {
    return month;
  }
  const year = Number(match[1]);
  const monthIndex = Number(match[2]) - 1;
  if (monthIndex < 0 || monthIndex > 11) {
    return month;
  }
  const date = new Date(Date.UTC(year, monthIndex, 1));
  return new Intl.DateTimeFormat('en-IN', {
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(date);
}

export function formatInstant(
  instant: string | null | undefined,
  zone: 'IST' | 'UTC',
): string | null {
  if (!instant) {
    return null;
  }
  const micros = /^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})\.(\d{6})Z$/.exec(instant);
  const parsed = new Date(micros ? `${micros[1]}.${micros[2].slice(0, 3)}Z` : instant);
  if (Number.isNaN(parsed.getTime())) {
    return null;
  }
  const formatter = new Intl.DateTimeFormat('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone: zone === 'IST' ? 'Asia/Kolkata' : 'UTC',
  });
  return `${formatter.format(parsed)} ${zone}`;
}

export function formatPrice(value: unknown): string | null {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return null;
  }
  return new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value);
}

export function formatVolume(value: unknown): string | null {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return null;
  }
  return new Intl.NumberFormat('en-IN', {
    maximumFractionDigits: 0,
  }).format(value);
}

export function formatCount(value: unknown): string | null {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    return null;
  }
  return new Intl.NumberFormat('en-IN', {
    maximumFractionDigits: 0,
  }).format(value);
}
