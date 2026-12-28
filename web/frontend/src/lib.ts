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

export type JobOperationKey =
  | 'coverage_refresh'
  | 'bounded_scan'
  | 'custom_research'
  | 'bounded_download';

export type JobAuditEvent = {
  id: string;
  event_type: string;
  actor: string | null;
  details: JsonRecord;
  created_at: string;
};

export type JobRecord = {
  id: string;
  operation: JobOperationKey | string;
  operation_label: string;
  status: 'QUEUED' | 'RUNNING' | 'COMPLETED' | 'FAILED' | 'CANCELLED' | string;
  parameters: JsonRecord;
  idempotency_key: string;
  impact_preview: JsonRecord;
  provider_impact: boolean;
  confirmation_required: boolean;
  confirmed_at: string | null;
  progress_percent: number;
  progress_message: string;
  cancel_requested: boolean;
  attempt_count: number;
  worker_id: string;
  lease_expires_at: string | null;
  result_summary: JsonRecord;
  error_code: string;
  error_message: string;
  execution_mode: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string;
  audit_events?: JobAuditEvent[];
};

export type JobReference = {
  id: string;
  operation: string;
  status: string;
  progress_percent: number;
  provider_impact: boolean;
  execution_mode: string;
  created_at: string;
};

export type JobOperationMeta = {
  key: JobOperationKey | string;
  label: string;
  provider_impact: boolean;
  confirmation_required: boolean;
  description: string;
  profiles: string[];
  timeframes: string[];
  execution_mode: string;
};

export type JobPreviewResponse = {
  status: 'OK';
  operation: string;
  operation_label: string;
  parameters: JsonRecord;
  idempotency_key: string;
  provider_impact: boolean;
  impact_preview: JsonRecord;
  duplicate: boolean;
  existing_job: JobReference | null;
  requires_confirmation: boolean;
  execution_mode: string;
  confirmation_token: string | null;
  confirmation_expires_at: string | null;
};

export type JobApiError = {
  status: string;
  reason: string;
  message?: string;
  existing_job?: JobReference;
  job?: JobRecord;
};

export async function postJson<T>(
  url: string,
  csrfToken: string,
  payload: unknown,
): Promise<{ status: number; data: T | JobApiError | null }> {
  const response = await fetch(url, {
    method: 'POST',
    credentials: 'same-origin',
    headers: {
      Accept: 'application/json',
      'Content-Type': 'application/json',
      'X-CSRFToken': csrfToken,
    },
    body: JSON.stringify(payload),
  });
  let data: unknown = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  return {
    status: response.status,
    data: data as T | JobApiError | null,
  };
}

export function apiErrorText(data: unknown, fallback: string): string {
  if (data && typeof data === 'object') {
    const record = data as Record<string, unknown>;
    const reason = typeof record.reason === 'string' ? record.reason : null;
    const message = typeof record.message === 'string' ? record.message : null;
    if (message && reason) {
      return `${message} (${reason})`;
    }
    if (message) {
      return message;
    }
    if (reason) {
      return reason;
    }
  }
  return fallback;
}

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

export function jobHref(jobId: string): string {
  return `/jobs/${encodeURIComponent(jobId)}/`;
}

export function jobStatusTone(status: string): string {
  if (status === 'COMPLETED') {
    return 'pass';
  }
  if (status === 'QUEUED' || status === 'RUNNING') {
    return 'pending';
  }
  if (status === 'FAILED' || status === 'CANCELLED') {
    return 'fail';
  }
  return 'other';
}

export function auditEventTone(eventType: string): string {
  if (eventType === 'COMPLETED') {
    return 'pass';
  }
  if (
    eventType === 'FAILED' ||
    eventType === 'DUPLICATE_REJECTED' ||
    eventType === 'CANCELLED'
  ) {
    return 'fail';
  }
  if (
    eventType === 'PREVIEWED' ||
    eventType === 'QUEUED' ||
    eventType === 'STARTED' ||
    eventType === 'CANCEL_REQUESTED' ||
    eventType === 'RECOVERED'
  ) {
    return 'pending';
  }
  return 'other';
}

export function formatTimestampPair(
  value: string | null | undefined,
): { ist: string | null; utc: string | null } {
  return {
    ist: formatInstant(value, 'IST'),
    utc: formatInstant(value, 'UTC'),
  };
}
