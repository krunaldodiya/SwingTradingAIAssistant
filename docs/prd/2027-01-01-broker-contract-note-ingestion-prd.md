# Stage 1 contract-note email ingestion and local PDF parsing

Date: 2027-01-01 IST
Status: **frozen implementation contract** for Issue [#661](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/661), PR B slice (Stage 1 read-only email contract-note ingestion, local password-protected PDF parsing, Stage 4 integration and #661 closure record).
Governing context: [broker statement reconciliation PRD §1–§2, §4.4, §5](2027-01-01-broker-statement-reconciliation-prd.md), [Astra review remediation PRD §2.1](2026-12-29-astra-review-remediation-prd.md#21-target-and-gates), and the merged non-equity automatic-`EXTERNAL` rule from PR #660.

This PRD authorizes no strategy, default, cost-model default, broker-adapter, order, GTT, schedule, paid-data or live-trading change. Every output in this slice is read-only evidence with `requires_human_confirmation: true`, `ledger_mutated: false`, `allocation: null` on every fill, `no_cloud_upload: true` on every contract-note report, and `research_cost_defaults_changed: false` in reconciliation cost evidence. No output is ever applied to a private `ledger.json`.

## 1. PR B scope freeze under Issue #661

PR B delivers the Stage 1 remainder on top of PR A (`ed9222491da8ef1f520fae999b06379ed6073787`, merged via PR #677):

1. **Read-only email IMAP ingestion** (`contract_note_ingestion.py`): IMAP over TLS only (`imaplib.IMAP4_SSL`), default TLS certificate/hostname verification (`ssl.create_default_context()`), fixed port `993`, timeout `30.0`, `readonly=True` mailbox select (`EXAMINE`), bounded `UID SEARCH FROM <allowed-domain> SINCE ... BEFORE ...` over `1..7` days around an explicit session date and at most four exact allowed sender domains, `UID FETCH <uid> (BODY.PEEK[])` only (never `\Seen`-setting fetch), `max_messages`/unique-PDF bounds, raw message/PDF/MIME byte and part caps, exact sender-domain membership check, `%PDF-` magic checks, and cross-message/cross-run PDF SHA-256 deduplication.
2. **Offline local modes** (`contract_note_ingestion.py`): `--offline-pdf PATH` (repeatable) and `--offline-eml PATH` (repeatable) with zero network access, sharing one deterministic MIME/PDF pipeline and dedupe state with the IMAP path.
3. **Local password-protected PDF parsing** (`angel_one_contract_note_pdf.py`): `pypdf[crypto]` added to runtime `dependencies` (`pypdf[crypto]>=6.0,<7`; the `crypto` extra adds `cryptography>=3.1` so both RC4 and AES PDFs decrypt locally), pure-Python local reading in memory, zero cloud upload, password supplied only from a named environment variable (`--password-env`, default `ANGELONE_CONTRACT_NOTE_PASSWORD`) and never from a CLI flag, stored, echoed, logged, or persisted. `cryptography` installs from a prebuilt manylinux binary wheel with hashes recorded in `uv.lock`; no local Rust or OpenSSL compilation is required on standard CPython 3.11 Linux x86_64 (`python:3.11.16-slim-bookworm` x86_64 is glibc manylinux-compatible and the wheel bundles OpenSSL). The PDF module imports no network modules by construction and performs no network calls.
4. **Frozen producer contract**: emits exactly `broker-contract-note-report@v1` and calls `validate_contract_note_report` before returning, so every emitted report is accepted unchanged by PR A's validator. `validate_contract_note_report` itself is unchanged.
5. **Stage 4 integration** (additive): `extract_contract_notes_from_ingestion(doc)` validates `broker-contract-note-ingestion@v1`; `reconcile_statement_sources(..., contract_note_ingestion_documents=())` adds an optional keyword-only parameter at the end; `run_statement_reconciliation(..., contract_note_ingestion_paths=())`; both the `statement_reconciliation` module CLI and the installed `portfolio reconcile-statements` CLI accept repeatable `--contract-note-ingestion PATH`. Existing callers and matching logic are unchanged. Validated report lists are combined into the existing `contract_note_reports` argument before PR A's existing `(source_type, source_sha256)` dedupe, so passing the same report through `--contract-note-report` and `--contract-note-ingestion` dedupes as one artifact.
6. **No forbidden surface changes**: no `.github/workflows/` changes, no `angel_one.py`/`ALLOWED_URLS` changes, no `storage.py` changes, no strategy/cost-default changes, no real email accounts, real statements, broker credentials, private `ledger.json`, or IMAP/email/network traffic in tests. Tests use synthetic fixtures and injected/fake transports plus a scripted in-process `imaplib` wire test with an autouse socket guard that blocks real socket connections.

## 2. Shared frozen constants and exact validator contracts

From `statement_common.py` and `statement_reconciliation.py` (read-only for this slice):

- `validate_account_label(value)`: `value` must be a `str` matching `^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$`; otherwise `PortfolioError("INVALID_ARGUMENT", "account label is invalid")`.
- `_PARSER_VERSION_PATTERN`: `^[A-Za-z0-9._-]{1,32}$`.
- `_SYMBOL_PATTERN`: `^[A-Z0-9][A-Z0-9._-]{0,63}$`.
- `_ISIN_PATTERN`: `^[A-Z]{2}[A-Z0-9]{9}[0-9]$` (PDF grammar emits `isin: null`; no ISIN column is parsed in `angel-one-contract-note-text@v1`).
- `classify_statement_fill(segment, series_or_product)` lives in `statement_common.py` and returns `EQUITY_CASH_DELIVERY` only when `tokenize_label(segment)` is in `{CAPITAL, DELIVERY, EQUITY, CASH, EQ, NSEEQ}` and `tokenize_label(series_or_product)` is in `{DELIVERY, CNC, CASH, EQ, EQUITY, NORMAL, Y, YES}`; otherwise `EXTERNAL`.
- Closed `PortfolioError` codes: only `statement_common.ERROR_CODES` (`INVALID_ARGUMENT`, `UNSUPPORTED_SCHEMA`, `MALFORMED_RESPONSE`, `IO_ERROR`, `REGISTRY_PERMISSIONS`, `RECONCILIATION_MISMATCH`, `PROVIDER_UNAVAILABLE`, `CONFLICTING_FIELD_ALIAS`, `LEDGER_BALANCE_MISMATCH`). PR B adds no new error code.
- Frozen defaults chosen by this slice:
  - `DEFAULT_ACCOUNT_LABEL = "CONTRACT_NOTE"` (matches the account-label pattern).
  - `CONTRACT_NOTE_PDF_PARSER_VERSION = "contract-note-pdf-v1"` (19 chars, matches `_PARSER_VERSION_PATTERN`; alias `CONTRACT_NOTE_PARSER_VERSION` equal to it).
  - `CONTRACT_NOTE_PDF_SCHEMA = "broker-contract-note-report@v1"`.
  - `CONTRACT_NOTE_TEXT_GRAMMAR = "angel-one-contract-note-text@v1"`.
  - `CONTRACT_NOTE_INGESTION_SCHEMA = "broker-contract-note-ingestion@v1"`.
- Secret environment variable name pattern: `^[A-Z][A-Z0-9_]{0,63}$`; invalid names raise `PortfolioError("INVALID_ARGUMENT", "environment variable name is invalid")`. Empty environment values are treated as absent (`None`).

## 3. Local password-protected PDF parser (`angel_one_contract_note_pdf.py`)

### 3.1 Bounds and input validation

| Bound | Value |
|---|---|
| `MAX_PDF_BYTES` | `16 * 1024 * 1024` (16 MiB), inclusive |
| Minimum PDF bytes | `16` |
| `MAX_PDF_PAGES` | `200`, inclusive |
| `MAX_EXTRACTED_TEXT_CHARS` | `4_000_000` cumulative across pages |
| `MAX_PDF_LINES` | `20_000` cumulative across pages |
| `MAX_CONTRACT_NOTE_FILLS` | `20_000`, inclusive |

`extract_pdf_text(pdf_bytes, *, password=None) -> tuple[list[str], bool]` rules:

- `pdf_bytes` must be strict `bytes` (`type(pdf_bytes) is bytes`); otherwise `PortfolioError("MALFORMED_RESPONSE", "contract note pdf input is invalid")`.
- Empty or fewer than 16 bytes: `PortfolioError("MALFORMED_RESPONSE", "contract note pdf input is invalid")`.
- Larger than `MAX_PDF_BYTES`: `PortfolioError("MALFORMED_RESPONSE", "contract note pdf input exceeds the safe size bound")`.
- Header must be exact at byte 0: `pdf_bytes[:5] == b"%PDF-"`; otherwise `PortfolioError("MALFORMED_RESPONSE", "contract note pdf header is invalid")`. No leading-whitespace scan is accepted.
- Reading uses `pypdf.PdfReader(io.BytesIO(pdf_bytes), strict=False)` inside a fixed-message guard; any read failure raises `PortfolioError("MALFORMED_RESPONSE", "contract note pdf could not be read")` from `None` (raw exception text is never chained or exposed).
- If `reader.is_encrypted`:
  - Missing, empty, or non-string password: `PortfolioError("INVALID_ARGUMENT", "contract note password is required")`.
  - Decryption attempt `reader.decrypt(password)` inside a guard; any exception, falsy result (`0`/`NOT_DECRYPTED`), or failure accessing `len(reader.pages)` after decrypt raises `PortfolioError("MALFORMED_RESPONSE", "contract note pdf decryption failed")` from `None`. The locked `pypdf[crypto]` extra installs `cryptography>=3.1`, so RC4 and AES PDFs both decrypt locally through the same `PdfReader.decrypt` call; backend crypto errors are caught by the same guard and never exposed. The local password reference is set to `None` in a `finally` block; the password is never stored, logged, or returned.
- Page count `1..MAX_PDF_PAGES`: outside that range raises `PortfolioError("UNSUPPORTED_SCHEMA", "contract note pdf page count is unsupported")`.
- Text extraction calls `page.extract_text()` per page under a guard; any exception or non-string result raises `PortfolioError("MALFORMED_RESPONSE", "contract note pdf text extraction failed")` from `None`. Cumulative character count above `MAX_EXTRACTED_TEXT_CHARS` raises `PortfolioError("MALFORMED_RESPONSE", "contract note pdf text exceeds the safe bound")`; cumulative `splitlines()` count above `MAX_PDF_LINES` raises `PortfolioError("MALFORMED_RESPONSE", "contract note pdf text exceeds the line bound")`.
- Returns `(page_texts, was_encrypted)` in page order. `pypdf` logger output is temporarily raised to CRITICAL and restored so malformed PDFs never emit library warnings to stderr.
- The module imports only standard-library non-network modules plus `pypdf` and local project modules (`errors`, `statement_common`, `statement_reconciliation`); an AST test asserts zero imports of `socket`, `urllib`, `http`, `requests`, `httplib`, `ftplib`, `smtplib`, `imaplib`, `subprocess`, or similar network/process modules. `no_cloud_upload` is structural.

### 3.2 Frozen PDF text grammar `angel-one-contract-note-text@v1`

Text extraction: for each page in order, take `page.extract_text()` and split with `str.splitlines()`. Each line is stripped of leading/trailing spaces/tabs; blank lines are ignored. Line order is preserved across pages. Trade row dates and header dates accept these four exact date token forms (case-insensitive for month names):

```
DATE_TOKEN = (?:[0-9]{2}-[0-9]{2}-[0-9]{4}|[0-9]{2}/[0-9]{2}/[0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{2}-[A-Za-z]{3}-[0-9]{4})
```

Month abbreviations are mapped explicitly and case-insensitively: `Jan, Feb, Mar, Apr, May, Jun, Jul, Aug, Sep, Oct, Nov, Dec`. Invalid calendar dates fail closed with `PortfolioError("MALFORMED_RESPONSE", "contract note date is invalid")`.

#### 3.2.1 Section state machine and header

The document is parsed in order as: preamble → trade section → charge section. Exact line regexes (applied to stripped lines):

- Header date line (case-insensitive):
  `^(?:Trade\s+Date|Contract\s+Date)\s*:\s*(?P<date>DATE_TOKEN)\s*$`
- Trade section marker (case-insensitive): `^(?:TRADES|TRADE\s+DETAILS)$`
- Charge section marker (case-insensitive): `^(?:CHARGES|CHARGES\s+SUMMARY|CHARGE\s+DETAILS)$`

Rules:

- Preamble lines that are not header date lines or the trade section marker are ignored and never echoed. This includes any client code, PAN, name, account, or e-mail-like canary lines; no raw preamble text enters output, errors, logs, or reports.
- Every header date line encountered in the preamble is parsed; duplicate identical dates are allowed; two differing parsed header dates fail closed with `PortfolioError("MALFORMED_RESPONSE", "contract note dates conflict")` (first date is never picked).
- At EOF: a missing trade section marker raises `PortfolioError("MALFORMED_RESPONSE", "contract note trade section is missing")`; a trade section without a charge section marker raises `PortfolioError("MALFORMED_RESPONSE", "contract note charge section is missing")`; no header date raises `PortfolioError("MALFORMED_RESPONSE", "contract note trade date is missing")`.
- Error precedence: section-structure errors first, then header-date errors, then trade-row errors in line order, then charge-line errors in line order, then final `validate_contract_note_report` validation.
- Inside the trade section (after the trade marker, before the charge marker), every non-blank stripped line MUST match one of the two anchored trade-row regexes below; any unrecognized non-blank line (including a malformed line containing `BUY`/`SELL`/`B`/`S` or a repeated section marker) fails closed with `PortfolioError("MALFORMED_RESPONSE", "contract note trade row is malformed")`. Trade lines are never silently skipped.
- Inside the charge section (after the charge marker through EOF), every non-blank stripped line MUST match the anchored charge-line regex below and resolve to a recognized charge label; any unrecognized non-blank line fails closed with `PortfolioError("MALFORMED_RESPONSE", "unrecognized contract note charge line")`. Charge lines are never silently skipped.

#### 3.2.2 Trade row grammar

Token patterns (regex fragments):

```
ID_TOKEN       = (?:-|[A-Za-z0-9][A-Za-z0-9._-]{0,127})
TIME_TOKEN     = (?:-|[0-9]{2}:[0-9]{2}:[0-9]{2})
SYMBOL_TOKEN   = [A-Za-z0-9][A-Za-z0-9._-]{0,63}
CODE_TOKEN     = [A-Za-z0-9][A-Za-z0-9_-]{0,63}
SIDE_TOKEN     = (?:BUY|SELL|B|S)
QTY_TOKEN      = [0-9]+
PRICE_TOKEN    = [0-9][0-9,]*(?:\.[0-9]+)?
EXCHANGE_TOKEN = [A-Za-z0-9][A-Za-z0-9_-]{0,31}
```

Exactly 11 columns in this exact order: `date`, `trade_id`, `order_id`, `time`, `symbol`, `segment`, `series`, `side`, `quantity`, `price`, `exchange`. Two accepted anchored line forms (case-insensitive where letters appear):

- Pipe-separated (`|` with optional surrounding spaces):
  `^(?P<date>-|DATE_TOKEN)\s*\|\s*(?P<trade_id>ID_TOKEN)\s*\|\s*(?P<order_id>ID_TOKEN)\s*\|\s*(?P<time>TIME_TOKEN)\s*\|\s*(?P<symbol>SYMBOL_TOKEN)\s*\|\s*(?P<segment>CODE_TOKEN)\s*\|\s*(?P<series>CODE_TOKEN)\s*\|\s*(?P<side>SIDE_TOKEN)\s*\|\s*(?P<quantity>QTY_TOKEN)\s*\|\s*(?P<price>PRICE_TOKEN)\s*\|\s*(?P<exchange>EXCHANGE_TOKEN)\s*$`
- Multi-space-separated (two or more spaces or tabs between every adjacent pair of columns, same 11 columns and same named groups, no pipe):
  the identical 11 groups joined by `[ \t]{2,}`.

Field normalization and fail-closed rules:

- `date`: `-` means use `statement_session` from the header. A date token must parse to a date equal to `statement_session`; any mismatch raises `PortfolioError("MALFORMED_RESPONSE", "contract note row date conflicts with session")`.
- `trade_id` / `order_id`: `-` maps to `None` (absent token, never the literal string `"-"`); any other token is preserved and must satisfy the validator identifier rules (`<=128` chars, no control characters, non-empty).
- `time`: `-` yields `date_only: true` and `trade_timestamp_ist: null`. `HH:MM:SS` is validated with `datetime.time.fromisoformat` (invalid clock time raises `"contract note trade time is invalid"`) and yields `date_only: false` and `trade_timestamp_ist = f"{statement_session}T{HH:MM:SS}+05:30"`.
- `symbol`: uppercase; if it ends with `-EQ`, strip exactly that 3-character suffix; the result must be non-empty and match `^[A-Z0-9][A-Z0-9._-]{0,63}$`; otherwise `PortfolioError("MALFORMED_RESPONSE", "contract note symbol is invalid")`.
- `segment` / `series`: uppercase token (`<=64` chars, no whitespace); `series_or_product` is emitted non-empty from `series` (fallback to `segment` only if series is blank, which the regex forbids, so `series` is always emitted).
- `side`: uppercase; `B` → `BUY`, `S` → `SELL`, `BUY`/`SELL` unchanged.
- `quantity`: exact positive integer via `parse_quantity_exact` (`0`, negative, fractional, malformed fail `MALFORMED_RESPONSE`).
- `price`: exact non-negative paise via `parse_paise_exact` and must be `>= 1` paise; sub-paise text (for example `100.005`), zero, commas malformed, or non-finite forms fail `MALFORMED_RESPONSE` (`"contract note price is invalid"` for `<= 0`).
- `exchange`: uppercase token; parsed and validated only (the frozen report fill schema has no exchange key). Classification gate: `classification = classify_statement_fill(segment, series)`; if that result is not `EQUITY_CASH_DELIVERY` or `tokenize_label(exchange) != "NSE"`, force `classification = "EXTERNAL"`. `allocation` is always `null`. Because the validator only requires equity classification to be consistent with `classify_statement_fill`, forcing `EXTERNAL` for non-NSE/non-equity always validates and enforces the standing non-equity automatic-`EXTERNAL` rule.
- Fills are emitted in PDF order without deduplication. More than `MAX_CONTRACT_NOTE_FILLS` rows fails closed `MALFORMED_RESPONSE` (`"contract note fills exceed the safe bound"`). The report-level final `validate_contract_note_report` call also enforces the bound and duplicate conflicting trade IDs are left to Stage 4's within-artifact collapser/conflict check.

#### 3.2.3 Charge section grammar

Charge line regex (case-insensitive; one label and one amount per line):

```
^(?P<label>[A-Za-z][A-Za-z /&.-]{0,63}?)(?:\s*\|\s*|\s*:\s*|[ \t]{2,})\s*(?:Rs\.?\s*)?(?P<amount>[0-9][0-9,]*(?:\.[0-9]+)?)\s*$
```

- Labels are stripped, internal whitespace collapsed to one space, and uppercased. Amounts are exact non-negative paise via `parse_paise_exact` (`Rs`/`Rs.` prefix allowed; negative text fails the anchored line regex and is therefore an unrecognized charge line).
- Recognized normalized labels and buckets:
  - `BROKERAGE` → `brokerage_paise`.
  - `STT`, `SECURITIES TRANSACTION TAX` → `stt_paise`.
  - `CGST`, `SGST`, `IGST` → GST leaf sum; `GST`, `GOODS AND SERVICES TAX` → GST total.
  - `STAMP DUTY`, `STAMP CHARGES` → `stamp_paise`.
  - `SEBI`, `SEBI FEES`, `SEBI CHARGES`, `SEBI TURNOVER FEE`, `EXCHANGE`, `EXCHANGE CHARGES`, `EXCHANGE TRANSACTION CHARGES`, `TRANSACTION CHARGES`, `TURNOVER CHARGES`, `EXCHANGE TURNOVER CHARGES` → `sebi_exchange_paise` (sum of the distinct present labels).
  - `DP`, `DP CHARGES`, `DEPOSITORY CHARGES` → `dp_paise` (absent = `0`; contract notes normally bill DP via the ledger).
  - `IPFT`, `IPFT CHARGES`, `INVESTOR PROTECTION`, `INVESTOR PROTECTION FUND`, `OTHER`, `OTHER CHARGES`, `OTHER FEES` → `other_paise` (sum of the distinct present labels).
  - `TOTAL`, `TOTAL CHARGES`, `TOTAL TAXES AND CHARGES`, `TOTAL FEES` → explicit total charge line.
- Any unrecognized label raises `PortfolioError("MALFORMED_RESPONSE", "unrecognized contract note charge line")`.
- Each normalized label may appear at most once; a repeated label raises `PortfolioError("MALFORMED_RESPONSE", "duplicate contract note charge line")`.
- Single-valued buckets (`brokerage_paise`, `stt_paise`, `stamp_paise`, `dp_paise`, explicit total, GST total) accept at most one line across all their aliases; a second alias line raises `PortfolioError("MALFORMED_RESPONSE", "duplicate contract note charge line")`.
- GST: when any of `CGST`/`SGST`/`IGST` lines is present, `gst_paise` is their sum; if a `GST` total line is also present it must equal that leaf sum or fail closed with `PortfolioError("MALFORMED_RESPONSE", "contract note GST breakdown conflicts")`; the total is never double-counted. When no leaf line is present, `gst_paise` is the `GST` total line if present, else `0`.
- Explicit total rule: if an explicit total line is present, it must equal the exact sum of the seven component paise values; a one-paise discrepancy fails closed with `PortfolioError("MALFORMED_RESPONSE", "contract note charges do not reconcile")`, and then `fees_complete: true`, `total_fee_paise` = explicit total. If no explicit total line is present, `fees_complete: false` and `total_fee_paise` = exact sum of the seven components, so the validator's `total >= sum(components)` invariant always holds and Stage 4 conservatively reports `INSUFFICIENT_FEE_COMPARISON` for that session rather than comparing an incomplete total. All seven component values are non-negative integers; absent components are `0`.

#### 3.2.4 Output assembly and privacy

`parse_contract_note_pdf(pdf_bytes, *, password=None, account_label="CONTRACT_NOTE")`:

- `account_label` is validated up front with `validate_account_label(account_label)` (`INVALID_ARGUMENT` on bad label) and is the only source of the emitted `account_label`; it is never extracted from PDF text.
- `source_sha256 = sha256_hex(pdf_bytes)` is computed on the original PDF bytes before any decryption.
- The report uses exact `_CONTRACT_NOTE_TOP_KEYS`, `_CONTRACT_NOTE_FILL_KEYS`, and `_CONTRACT_NOTE_CHARGE_KEYS` with `schema`, `source_type: "contract_note"`, `source_format: "pdf"`, `statement_session`, validated `account_label`, fills, charges (`fee_scope: "SESSION_TOTAL"`), `parser_version: "contract-note-pdf-v1"`, and `no_cloud_upload: true`.
- Before returning, the producer calls `validate_contract_note_report(report)` and returns its clean validated copy unchanged in value.
- Output, errors, CLI stdout/stderr contain no client code, PAN, account holder name, e-mail address, subject, attachment filename, file path, password, or raw PDF text. Error codes and messages are fixed strings from the closed set; no exception text is chained or echoed.

`load_contract_note_pdf(path, *, password=None, account_label="CONTRACT_NOTE")` reads the path via `statement_common.read_regular_file(path, max_bytes=MAX_PDF_BYTES)` (regular non-symlink input only; missing file `IO_ERROR`; symlink `INVALID_ARGUMENT`; oversize `MALFORMED_RESPONSE`) and calls `parse_contract_note_pdf`.

### 3.3 PDF module CLI

- `python -m swing_trading_ai_assistant.portfolio.angel_one_contract_note_pdf` (and `if __name__ == "__main__": raise SystemExit(main())`): `--input PATH` (required), `--password-env ENV` (default `ANGELONE_CONTRACT_NOTE_PASSWORD`), `--account-label LABEL` (default `CONTRACT_NOTE`), `--output FILE` (optional). There is no `--password` flag; passing one fails argument parsing with `INVALID_ARGUMENT` and exit `2`.
- Password lookup: `os.environ.get(env_name)`; empty string treated as `None`; never printed or logged. Environment variable names are validated against `^[A-Z][A-Z0-9_]{0,63}$`.
- Output: with `--output FILE`, write canonical JSON via `statement_common.write_private_json` (atomic `0600` file, private `0700` parent, existing named file replaceable); without `--output`, print canonical JSON to stdout. Uses the shared module CLI error contract (`execute_cli`: fixed error JSON on stderr, exit `2` for `INVALID_ARGUMENT`/`UNSUPPORTED_SCHEMA`/`MALFORMED_RESPONSE`/`IO_ERROR`/`REGISTRY_PERMISSIONS`, `1` for other `PortfolioError` codes; no traceback or path on stderr).

## 4. Contract-note email ingestion (`contract_note_ingestion.py`)

### 4.1 Schema, constants and counters

Output schema `broker-contract-note-ingestion@v1` with exact keys:

`schema`, `mode` (`offline_pdf|offline_eml|offline_mixed|imap_read_only`), `allowed_sender_domains` (sorted validated list), `expected_session` (ISO date or null), `account_label`, `messages_scanned`, `duplicate_messages_skipped`, `pdf_attachments_seen`, `unique_pdfs`, `duplicate_pdfs_skipped`, `non_pdf_attachments_ignored`, `out_of_session_pdfs_skipped`, `parsed_count`, `failed_count`, `skipped_messages_by_reason` (fixed keys `NO_PDF_ATTACHMENT`, `SENDER_DOMAIN_NOT_ALLOWED` always present with integer counts), `failure_reason_counts` (sorted closed `PortfolioError` code → integer count, only observed codes), `status`, `reports` (validated `broker-contract-note-report@v1` objects sorted deterministically by `(statement_session, source_sha256)`), `requires_human_confirmation: true`, `ledger_mutated: false`, `no_cloud_upload: true`.

Bounds and constants:

| Constant | Value |
|---|---|
| `MAX_RAW_MESSAGE_BYTES` | `30 * 1024 * 1024` (30 MiB), inclusive |
| `MAX_PDF_ATTACHMENT_BYTES` | `MAX_PDF_BYTES` (16 MiB) |
| `MAX_MIME_PARTS` | `50`, inclusive |
| `MAX_ATTACHMENTS_PER_MESSAGE` | `10`, inclusive |
| `MAX_MESSAGES_CAP` | `100` |
| `DEFAULT_MAX_MESSAGES` | `20` |
| `MAX_SEARCH_DAYS` | `7` |
| `MAX_ALLOWED_SENDER_DOMAINS` | `4` |
| `DEFAULT_ALLOWED_SENDER_DOMAINS` | `("angelbroking.com", "angelone.in")` |
| `max_pdfs` (offline/API bound) | `1..MAX_MESSAGES_CAP` (`100`), default `DEFAULT_MAX_MESSAGES` (`20`) |

Counter semantics:

- `messages_scanned`: every raw message blob presented (including duplicates and sender-rejected messages).
- `duplicate_messages_skipped`: raw message blobs whose SHA-256 was already seen in this run; skipped before MIME processing (their attachments are not scanned or counted).
- `skipped_messages_by_reason["SENDER_DOMAIN_NOT_ALLOWED"]`: messages with missing/invalid `From` address or a domain outside the exact allowed set (suffix or substring spoofing rejected).
- `skipped_messages_by_reason["NO_PDF_ATTACHMENT"]`: allowed messages with zero PDF attachment candidates.
- `pdf_attachments_seen`: every PDF candidate attachment encountered in accepted messages plus every direct `--offline-pdf` input bytes payload.
- `unique_pdfs`: distinct PDF payload digests admitted to parsing (including payloads that later fail format/parse/decrypt checks). Payload decode failures with no bytes increment `failed_count` without incrementing `unique_pdfs`.
- `duplicate_pdfs_skipped`: payload candidates whose PDF SHA-256 was already seen in this run (across messages, direct inputs, and combined modes); duplicates are not parsed again and do not count against `max_pdfs`.
- `non_pdf_attachments_ignored`: non-PDF parts carrying a filename (attachments) in accepted messages.
- `out_of_session_pdfs_skipped`: parsed PDFs whose `statement_session` differs from an explicit `expected_session`; they are excluded from `reports` and not counted in `parsed_count` or `failed_count`.
- `parsed_count`: accepted reports in `reports`; `failed_count`: sum of `failure_reason_counts` (per-PDF isolation after payload bytes exist, or payload decode failure).
- Status precedence: (1) `pdf_attachments_seen == 0` → `NO_CONTRACT_NOTES_FOUND`; (2) else if `parsed_count == 0` → `FAILED`; (3) else if `failed_count == 0` → `COMPLETE`; (4) else `PARTIAL_FAILURE`. Out-of-session skips are policy skips surfaced by `out_of_session_pdfs_skipped`; a batch with only out-of-session PDFs is `FAILED` with exit `1` and zero failures.

### 4.2 MIME, sender and PDF rules

- Each message must be strict `bytes` (`MALFORMED_RESPONSE` "contract note message is invalid"); length `<= MAX_RAW_MESSAGE_BYTES` or fail closed `MALFORMED_RESPONSE` "contract note message exceeds the safe size bound".
- Parse via `email.message_from_bytes(raw, policy=email.policy.default)` under a fixed-message guard (`MALFORMED_RESPONSE` "contract note message is malformed").
- Sender: take `From` header, `email.utils.parseaddr(str(header))[1]`; require `local@domain`; lowercase domain, validate against `^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$` and length `<=100`; require exact membership in the validated allowed-domain set (never substring/suffix). Allowed domains are stripped/lowercased, validated by the same domain regex, deduplicated, sorted, and restricted to `1..4` entries (`INVALID_ARGUMENT` otherwise). Sender address, display name, subject, Message-ID, and attachment filenames are never emitted.
- `msg.walk()` must yield `<= MAX_MIME_PARTS` parts or fail closed `MALFORMED_RESPONSE` "contract note message exceeds part limit".
- Leaf parts with a filename or content type `application/pdf` count toward `MAX_ATTACHMENTS_PER_MESSAGE`; exceeding 10 fails closed `MALFORMED_RESPONSE` "contract note message exceeds attachment limit". A part is a PDF candidate when `get_content_type() == "application/pdf"` or filename (case-insensitive) ends with `.pdf`. Non-PDF leaf parts with a filename increment `non_pdf_attachments_ignored`.
- PDF payload extraction uses `part.get_payload(decode=True)`; decode exceptions or non-bytes/empty payload record a per-PDF failure with fixed code `MALFORMED_RESPONSE` and continue other PDFs. Payload bytes are hashed with SHA-256 for cross-message/cross-run dedupe; the parser's own `%PDF-` header, size, structure, grammar, decrypt, and validation checks run through `parse_contract_note_pdf` and any `PortfolioError` is isolated as one failed PDF keyed by its closed `code` (`failure_reason_counts`), never exposing exception text, path, or PDF content.
- Unique PDF limit: before admitting a new digest, if `max_pdfs` unique PDFs were already admitted, fail closed `PortfolioError("MALFORMED_RESPONSE", "PDF attachment limit exceeded")` (never silently truncate). Duplicates skipped do not trigger the limit. `max_pdfs` must be a strict `int` in `1..MAX_MESSAGES_CAP` (`INVALID_ARGUMENT` "max pdfs is invalid").
- Direct offline PDFs: `--offline-pdf PATH` reads each regular non-symlink file through `read_regular_file(path, max_bytes=MAX_PDF_BYTES)` (missing `IO_ERROR`, symlink `INVALID_ARGUMENT`, oversize `MALFORMED_RESPONSE`), then feeds bytes into the same direct/attachment pipeline (direct inputs increment `pdf_attachments_seen` and reject non-bytes in API calls with `MALFORMED_RESPONSE`). `--offline-eml PATH` reads each regular file via `read_regular_file(path, max_bytes=MAX_RAW_MESSAGE_BYTES)` and feeds messages into the MIME pipeline. Offline modes perform zero network access.
- Public entry points: `ingest_contract_notes_from_messages(message_bytes_list, *, password=None, allowed_sender_domains=DEFAULT_ALLOWED_SENDER_DOMAINS, expected_session=None, account_label="CONTRACT_NOTE", max_pdfs=DEFAULT_MAX_MESSAGES, mode="offline_eml")`, `ingest_contract_note_pdfs(pdf_bytes_list, *, password=None, expected_session=None, account_label="CONTRACT_NOTE", max_pdfs=DEFAULT_MAX_MESSAGES)`, and `ingest_contract_notes_offline(pdf_paths=(), eml_paths=(), ...)`. `password` is `None` or empty → treated as absent; non-string → `INVALID_ARGUMENT` "contract note password is invalid". `expected_session` must be a `datetime.date` but not `datetime.datetime` (`INVALID_ARGUMENT` "expected session is invalid"). `account_label` is validated via `validate_account_label`. All outputs are deterministic canonical-JSON-safe dicts containing only fixed strings, counts, dates, hashes, validated reports, and the safe account label.

### 4.3 Read-only IMAP rules

Injectable protocol `ImapSession` with `login(user, password)`, `select(mailbox="INBOX", readonly=False)`, `uid(command, *args)`, and `logout()`; tests inject pure-Python fakes. Real transport factory `_default_imap_factory(host)` constructs only:

```
imaplib.IMAP4_SSL(host, port=993, ssl_context=ssl.create_default_context(), timeout=30.0)
```

Plaintext `imaplib.IMAP4`, custom ports, disabled certificate verification, or unverified TLS are never constructed. `host` matches `^[a-z0-9][a-z0-9.-]{0,252}\.[a-z]{2,}$` (lowercase; default `imap.gmail.com`), otherwise `INVALID_ARGUMENT` "IMAP host is invalid". `email_user` is a non-empty `str` `<=254` chars with no whitespace, control characters, double-quote, or backslash (`INVALID_ARGUMENT` "email user is invalid"). `email_password` is a non-empty `str` `<=1024` chars with no control characters (`INVALID_ARGUMENT` "email password is invalid"; never echoed). `search_days` is a strict `int` (not `bool`) in `1..7` (`INVALID_ARGUMENT` "search days is invalid"); `max_messages` is a strict `int` (not `bool`) in `1..100` (`INVALID_ARGUMENT` "max messages is invalid"); `session` must be a `date` but not `datetime` (`INVALID_ARGUMENT` "session must be a date").

`fetch_and_parse_contract_notes_imap(*, email_user, email_password, session, host="imap.gmail.com", password=None, allowed_sender_domains=DEFAULT_ALLOWED_SENDER_DOMAINS, search_days=2, max_messages=DEFAULT_MAX_MESSAGES, imap_client=None, allow_network=False, account_label="CONTRACT_NOTE")`:

1. Validate all arguments and the contract-note `account_label` before any connection. If `imap_client is None`, require `allow_network is True` or fail closed `PortfolioError("INVALID_ARGUMENT", "network opt-in is required for IMAP ingestion")` before constructing a transport; then construct via `_default_imap_factory(host)` inside a fixed-message guard (`PROVIDER_UNAVAILABLE` "IMAP connection failed"). An injected `imap_client` is explicit caller dependency injection (used by tests and local transports) and does not require `allow_network`; the CLI never injects one, so `portfolio ingest-contract-notes --imap` and the module CLI require `--allow-network`.
2. Use only `login`, `select("INBOX", readonly=True)`, `uid("SEARCH", ...)`, `uid("FETCH", ...)`, and `logout` on the client; never `close`, `store`, `expunge`, `copy`, `append`, `search`, `fetch`, or `select` with `readonly=False`. `readonly=True` makes stdlib `imaplib` send `EXAMINE INBOX`. Non-`"OK"` or malformed statuses raise fixed `PROVIDER_UNAVAILABLE` messages (`"IMAP login failed"`, `"IMAP mailbox select failed"`, `"IMAP search failed"`, `"IMAP fetch failed"`); raw provider exceptions are suppressed with `from None`.
3. Search window: `since = session - timedelta(days=search_days)`, `before = session + timedelta(days=1)`; format dates with an explicit English month tuple (`Jan`..`Dec`) as `DD-Mon-YYYY` (locale-independent). For each allowed domain in sorted order (at most 4 searches), call `client.uid("SEARCH", None, "FROM", f'"{domain}"', "SINCE", f'"{since_text}"', "BEFORE", f'"{before_text}"')`; domains were regex-validated and contain no quotes/spaces.
4. Search response parsing accepts `data` as `None`, `[None]`, or a list/tuple of `bytes` (empty allowed); any other shape raises `MALFORMED_RESPONSE` "IMAP search response is malformed". Bytes chunks are joined, split on whitespace, and every token must match `^[0-9]{1,12}$`; any non-numeric token raises `MALFORMED_RESPONSE` "IMAP search response is malformed" before any fetch. UIDs are deduplicated and sorted ascending as integers.
5. If unique UID count exceeds `max_messages`, raise `MALFORMED_RESPONSE` "IMAP search result exceeds message limit" before any fetch (never silently truncate). If zero UIDs, return an empty `imap_read_only` ingestion result with `messages_scanned=0`, `status="NO_CONTRACT_NOTES_FOUND"`.
6. For each UID in ascending order, call `client.uid("FETCH", str(uid), "(BODY.PEEK[])")` (never `BODY[]`, `RFC822`, or any flag-changing command). Response must be `"OK"` with exactly one bytes literal in the standard `imaplib` tuple form `[(b"... BODY[] {n}", raw_bytes), ...]`; bare trailing bytes (such as `b")"`) are ignored, missing/empty/multiple/non-tuple payload shapes raise `MALFORMED_RESPONSE` "IMAP fetch response is malformed"; raw bytes empty raises the same malformed error. Collect all fetched raw messages in UID order and pass them once to `ingest_contract_notes_from_messages(..., expected_session=session, max_pdfs=MAX_MESSAGES_CAP, mode="imap_read_only")` so cross-message PDF dedupe applies to the whole batch.
7. A `finally` block performs best-effort `logout()` inside `try/except Exception: pass` (no `close()`), including on failure or empty search; logout failure never suppresses the primary error/result.

### 4.4 Immutable report store

`store_contract_note_reports(reports, store_dir) -> list[str]` validates every report with `validate_contract_note_report`, derives the content-addressed name `contract-note-<source_sha256>.json` from the validated 64-hex digest, and persists via `statement_common.write_immutable_receipt(report, store_dir, filename, conflict_code="IO_ERROR", conflict_message="conflicting stored contract note")`. Behavior:

- Missing `store_dir` is created as private `0700`; the written file is private `0600` (atomic temp file, `fchmod(0o600)`, `fsync`, replace).
- Existing target must be a regular non-symlink `0600` file owned by the current user; symlink/non-regular/wrong-mode raises `REGISTRY_PERMISSIONS` without following the symlink or altering any victim.
- Existing regular private file with identical canonical bytes is an idempotent hit: not rewritten, inode and mtime unchanged.
- Existing regular private file with different bytes raises `IO_ERROR` "conflicting stored contract note" without clobbering.
- No `ledger.json` is opened, written, locked, or referenced. Returns filenames in input report order.

### 4.5 Ingestion CLI and shared action helper

Public `execute_contract_note_ingestion(...)` centralizes CLI argument resolution and execution for both module and installed CLIs:

- Inputs/options: `imap` flag, `--offline-pdf PATH` (repeatable), `--offline-eml PATH` (repeatable), `--imap-host` (default `imap.gmail.com`), `--email-user` or `--email-user-env` (at most one; required for IMAP; env value non-empty or `INVALID_ARGUMENT` "email user is required"; both → `INVALID_ARGUMENT` "email user options conflict"), `--email-password-env` (default `ANGELONE_EMAIL_PASSWORD`; env value required for IMAP; missing/empty → `INVALID_ARGUMENT` "email password is required"), `--password-env` (default `ANGELONE_CONTRACT_NOTE_PASSWORD`; PDF password; missing/empty → absent), `--session YYYY-MM-DD` (required for IMAP; optional expected-session filter for offline; invalid format → `INVALID_ARGUMENT` "session must be YYYY-MM-DD"), repeatable `--allowed-sender-domain` (omitted → default domains; provided list validated by ingestion), `--search-days` (default `2`, validated `1..7`), `--max-messages` (default `20`, validated `1..100`), `--max-pdfs` (default `20`, validated `1..100`), `--account-label` (default `CONTRACT_NOTE`), `--allow-network` flag (network opt-in only for IMAP transport construction), `--store-dir PATH` (optional immutable per-report store), `--output FILE` (optional private `0600` result JSON via `write_private_json`).
- Mode rules: `--imap` and any offline input are mutually exclusive (`INVALID_ARGUMENT` "conflicting ingestion modes"); neither present raises `INVALID_ARGUMENT` "offline input is required"; `--imap` without `--session` raises `INVALID_ARGUMENT` "session is required for IMAP ingestion". Offline modes never resolve email env vars or construct any network client; `--allow-network` is harmless/ignored offline.
- Store/write/stdout: if `--store-dir`, call `store_contract_note_reports(result["reports"], store_dir)`. If `--output`, write canonical result JSON via `write_private_json(result, output)` (existing named file replaceable; `0600` output; no stdout); otherwise print canonical JSON to stdout. Results never embed paths, e-mail values, passwords, subjects, or attachment filenames.
- Exit codes: `0` only when `status == "COMPLETE"`; `1` for `PARTIAL_FAILURE`, `FAILED`, or `NO_CONTRACT_NOTES_FOUND`; `2` for argument/structural `PortfolioError` codes mapped by the shared module CLI contract (`INVALID_ARGUMENT`, `UNSUPPORTED_SCHEMA`, `MALFORMED_RESPONSE`, `IO_ERROR`, `REGISTRY_PERMISSIONS`); other `PortfolioError` codes such as `PROVIDER_UNAVAILABLE` exit `1` with fixed error JSON. Installed `portfolio` CLI error JSON uses its existing `{"status":"error","error_code":...,"message":...}` shape and maps all closed codes in `_INVALID_CODES` to exit `2` (existing behavior); result-status exit `0/1` is identical.

## 5. Stage 4 integration and CLI surface

- `statement_reconciliation.CONTRACT_NOTE_INGESTION_SCHEMA = "broker-contract-note-ingestion@v1"` (imported by `contract_note_ingestion.py` as the single source).
- Public `extract_contract_notes_from_ingestion(doc)`: requires a mapping with `schema == CONTRACT_NOTE_INGESTION_SCHEMA` (else `UNSUPPORTED_SCHEMA` "unsupported contract note ingestion schema"), `reports` list (else `MALFORMED_RESPONSE` "contract note ingestion reports are invalid"), validates every item with `validate_contract_note_report`, and when `parsed_count` is present requires a strict integer equal to `len(reports)` (else `MALFORMED_RESPONSE` "contract note ingestion count is invalid"). Returns the validated report list. Invalid items propagate validator `PortfolioError` unchanged.
- `reconcile_statement_sources(..., contract_note_ingestion_documents=())`: keyword-only parameter appended at the end; validates each supplied document with `extract_contract_notes_from_ingestion` and appends its reports to the existing `contract_note_reports` processing path before PR A's unchanged artifact collection/dedupe/matching. Existing callers and `validate_contract_note_report` are untouched.
- `run_statement_reconciliation(..., contract_note_ingestion_paths=())`: reads each JSON path with `read_json_object` and passes documents to `contract_note_ingestion_documents`.
- Module CLI `statement_reconciliation` and `portfolio reconcile-statements` add repeatable `--contract-note-ingestion PATH`. A report supplied both as `--contract-note-report` and through `--contract-note-ingestion` dedupes once by `(source_type, source_sha256)`; `source_digests` contains one entry; reconciliation status/counts match direct report supplying for the same reports.
- Installed `portfolio` CLI adds:
  - `parse-contract-note-pdf --input PATH [--password-env ENV] [--account-label LABEL] [--output FILE]` — same read-only behavior and output convention as the PDF module CLI (`--output` writes `0600` file and no stdout; otherwise canonical JSON stdout); errors use installed error JSON and exit `2` for `_INVALID_CODES`.
  - `ingest-contract-notes` with the flags in §4.5, sharing `add_contract_note_ingestion_arguments` and `execute_contract_note_ingestion` with the module CLI; result-status exit codes are `0` for `COMPLETE` and `1` for the non-complete statuses; `PortfolioError` exits via installed error JSON (`2` for `_INVALID_CODES` else `1`); no stdout when `--output` is given.
- `statement_reconciliation` module CLI keeps `execute_cli` module error exit mapping.

## 6. Tests and verification contract (synthetic only)

- New tests: `tests/portfolio/test_angel_one_contract_note_pdf.py`, `tests/portfolio/test_contract_note_ingestion.py`, `tests/portfolio/test_contract_note_ingestion_store_and_stage4.py`, plus synthetic-only helper module `tests/portfolio/contract_note_test_helpers.py`.
- Real PDFs are built in tests with `pypdf` generic operators and encrypted at runtime with `pypdf` using the locked `pypdf[crypto]` extra (`cryptography` present in the test environment). Tests deterministically exercise `RC4-128`, `RC4-40`, `AES-128` and `AES-256` encrypt→decrypt→parse local round-trips, plus unencrypted PDFs and wrong/missing-password failure cases; AES round-trips are asserted for every listed algorithm and never skipped. Decryption itself is delegated to `pypdf.PdfReader.decrypt` and the parser never hard-codes an encryption algorithm.
- Real MIME `.eml` bytes are built with `email.message.EmailMessage`; IMAP tests use injected `FakeImap` (which raises on any forbidden attribute access) and a real `imaplib.IMAP4` subclass over a scripted in-process socket to assert the outgoing wire bytes contain `EXAMINE`, `UID SEARCH`, `UID FETCH ... (BODY.PEEK[])`, `LOGOUT`, and never contain `SELECT`, `STORE`, `EXPUNGE`, `CLOSE`, `BODY[]` (non-peek), or `RFC822`.
- Every new test module installs an autouse socket guard patching `socket.socket.connect`, `socket.socket.connect_ex`, and `socket.create_connection` to raise `AssertionError`, so zero real network connections are possible in tests.
- Real `python -m` subprocess tests cover both new module CLIs (`--help`, invalid flag fixed JSON, missing input redacted, valid synthetic invocation); encrypted-PDF environment password tests pass the password only via environment variable and assert the literal never appears in subprocess argv.
- Required adversarial coverage: PDF bounds/limit+1 (bytes/pages/chars/lines/fills via bounded monkeypatch or synthetic fixtures), bad magic/truncated/corrupt PDFs, wrong password on both `RC4-128` and `AES-128` encrypted PDFs, missing password on `AES-128`, decrypt failure, `RC4-128`/`RC4-40`/`AES-128`/`AES-256` encryption support (including end-to-end `AES-128` MIME ingestion and Stage 4 reconciliation), all four date formats and conflicts, row-date mismatch, malformed trade lines inside section, zero/fractional/sub-paise quantity/price, duplicate/negative/unrecognized/mismatched charge lines, GST leaf/total cross-check, absent total `fees_complete=false`, fill count bound, account-label validation, privacy canaries (client code, PAN-shaped non-PAN canary, holder name, subject, filename, password) absent from `json.dumps` output/stdout/stderr; MIME part/attachment/raw-message bounds, sender spoofing (suffix and substring), duplicate message/PDF hashes, out-of-session filter, corrupt/encrypted PDF per-PDF isolation, `max_pdfs` fail-closed, status/exit mapping, store idempotence/inode/mtime and symlink/conflict safety, sentinel `ledger.json` untouched, Stage 4 end-to-end PDF→ingestion→reconciliation (including an `AES-128` encrypted PDF variant, RECONCILED, one-paise fee mismatch flags, unmatched fill mismatch, non-equity EXTERNAL excluded from equity calibration), `--contract-note-ingestion` on both CLIs, duplicate report dedupe across report and ingestion inputs.
- Verification gates: `pytest tests/portfolio`, `tests/test_sprint3_release_readiness.py`, `tests/market_data/test_current_cohort.py`, affected packaging/release tests; branch coverage >=90% on new and changed modules; strict pyright `0 errors, 0 warnings, 0 informations` on `src`; ruff format/check; vulture `src --min-confidence 80`; `uvx --from uv==0.9.24 uv lock --check`, `uv sync --extra dev --frozen` compatibility under pinned uv `0.9.24`, and `uv export --locked --no-dev --format requirements-txt --no-emit-project --no-header --no-annotate`; privacy/PAN/Basic-Auth/secret scans; `git diff --check`; clean worktree with `.venv` removed.

## 7. Stage 3 and Issue #661 closure record

Honest boundary record for the coordinator after PR B merges, releases, and receives independent functional and security/privacy reviews:

- **Stage 2 (offline statement importers)**: delivered on `main` via PR #677 (`ed9222491da8ef1f520fae999b06379ed6073787`).
- **Stage 3 (safe read-only after-close TradeBook capture)**: delivered on `main` via PR #677. Optional `estimateCharges()` is intentionally **not** allowlisted: #661 marks it optional, it uses POST request bodies adjacent to the order surface, and the strict read-only capability guard remains unchanged. Playwright portal statement download is **not** implemented: #661 permits it only after confirming Angel One's applicable terms/automation permissions, which is an external owner/terms permission gate that cannot be bypassed; not implementing it is an honest residual boundary, not a silent drop.
- **Stage 1 (read-only email contract-note ingestion and local password-protected PDF parsing)**: delivered by PR B with code and synthetic RC4/AES encrypted-PDF, MIME and IMAP wire tests verified in hosted CI. Real mailbox access and real password-protected PDF execution remain owner-local CLI runs with owner-supplied environment credentials; they are never run in CI, tests, or public logs.
- **Stage 4 (reconciliation and evidence-only cost calibration)**: delivered on `main` via PR #677, with PR B's additive contract-note ingestion integration (`--contract-note-ingestion`, `contract_note_ingestion_documents`). Real-statement cost calibration runs locally on owner-private statements and emits evidence-only `cost_model_validation` with `research_cost_defaults_changed: false`; private statements are never committed and defaults are never auto-changed.
- **Recommendation**: once PR B merges with green hosted CI/OCI release and independent functional/domain and security/privacy reviews, all non-optional #661 deliverables are present under these documented boundaries. The coordinator can close #661 with this closure record (including the external Angel One terms/automation permission gate for optional Playwright portal download and the optional non-allowlisted `estimateCharges()` rationale), or retain #661 open only if the owner explicitly requires Playwright portal download or `estimateCharges()` as a mandatory scope expansion outside the current frozen contract.
