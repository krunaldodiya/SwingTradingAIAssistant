# Broker statement ingestion, reconciliation, cost calibration and safe read-only trade-book capture

Date: 2027-01-01 IST
Status: **frozen implementation contract** for Issue [#661](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/661), PR A slice (Stages 2, 4 and safe read-only Stage 3 after-close capture).
Governing context: [Astra review remediation PRD §2.1](2026-12-29-astra-review-remediation-prd.md#21-target-and-gates), [beyond-16pct roadmap PRD item 10](2026-12-29-beyond-16pct-cagr-roadmap-prd.md) and the merged non-equity automatic-`EXTERNAL` rule from PR #660.

This PRD authorizes no strategy, default, cost-model default, broker-adapter, order, GTT, schedule, paid-data or live-trading change. Every report in this slice is read-only evidence with `requires_human_confirmation: true`, `ledger_mutated: false`, and `allocation: null` on every row. No output is ever applied to a private `ledger.json`.

## 1. Two-PR plan for Issue #661

Issue #661 is delivered in two focused PRs and stays open until **both** merge:

- **PR A (this slice, `Refs #661`):** shared bounded statement reader and exact paise utilities; offline Angel One Trades & Charges report importer (`.xlsx` and `.csv`) with brought-forward `(BF)` handling; offline Angel One Ledger statement importer (`.xlsx` and `.csv`); offline Angel One P&L summary importer (`.xlsx` and `.csv`); frozen contract-note schema validator for Stage 1/Stage 4; pure offline cross-source reconciliation and evidence-only cost calibration; safe read-only after-close TradeBook capture using only the already allowlisted `getTradeBook` GET.
- **PR B (follow-up):** Stage 1 read-only email contract-note retrieval (IMAP/Gmail, owner-local only, no cloud upload) plus local `pypdf` (or equivalent local-only) password-protected PDF parsing that emits exactly `broker-contract-note-report@v1` validated by `validate_contract_note_report`; Stage 4 integration tests over synthetic PDF/contract-note fixtures.

Issue #661 is closed **only after both PR A and PR B merge** with green hosted CI/OCI releases, independent functional and security/privacy reviews, and verified acceptance. PR A does not close #661 and does not implement email access, PDF parsing, Playwright portal downloads, or any provider/broker network call in tests.

## 2. Safety, privacy and invariants

- **Non-equity is always `EXTERNAL`.** Any fill that is not pure-equity cash-delivery (`NSE` + cash-delivery product/series) is classified `EXTERNAL`, `allocation: null`, `ownership_confirmation_required: false`, `managed_by: "EXTERNAL"`. This includes derivatives/F&O, intraday/MIS/carryforward, commodity, currency, bonds, mutual funds, and any non-NSE exchange.
- **Equity is never auto-allocated.** Equity cash-delivery rows are `EQUITY_CASH_DELIVERY`, `attribution: "UNATTRIBUTED_EQUITY"`, `allocation: null`, `ownership_confirmation_required: false`; the report-level `requires_human_confirmation: true` gates any later manual attribution. No report assigns a strategy allocation.
- **Ledger non-mutation.** Importers and reconciliation never open, write, lock or mutate any `ledger.json` (including a synthetic sentinel). Every report carries `ledger_mutated: false`, `auto_ledger_write_supported: false`, and reconciliation also carries `equity_allocation_assigned: false`.
- **Private output.** All file output uses `storage.atomic_write` (private `0700` parent, `mkstemp`, `fchmod(0o600)` before write, `flush`, `fsync`, `os.replace`, directory `fsync`, cleanup on failure). Immutable receipts use `overwrite=False` with an identical-bytes idempotence check; a different-bytes collision fails closed (`IO_ERROR`/`RECONCILIATION_MISMATCH`) and never clobbers. Explicit `--output <file>` reports allow replacement of that named file atomically; all created files are `0600`.
- **Input safety.** Input files must be regular, non-symlink files checked by `lstat`; symlinks are rejected. Output JSON is never written through symlinks.
- **Privacy.** Raw `client_code`, account numbers, PAN, client names, mobile, email and similar statement-header identifiers are never echoed in output JSON or errors; only `client_code_present: bool`, `client_code_redacted: true`, `redacted_header_fields: sorted list` and `raw_header_values_echoed: false` are emitted. Raw narration text is used only for deterministic `entry_kind` classification and is not echoed. Error codes and messages are fixed strings and never include file paths, raw cell text, narration, symbols, client codes, order IDs, trade IDs, or exception strings.
- **Closed error codes.** Statement/reconciliation code raises `PortfolioError(code, fixed_message)` with codes only from: `INVALID_ARGUMENT`, `UNSUPPORTED_SCHEMA`, `MALFORMED_RESPONSE`, `IO_ERROR`, `REGISTRY_PERMISSIONS`, `RECONCILIATION_MISMATCH`, `PROVIDER_UNAVAILABLE`, `CONFLICTING_FIELD_ALIAS`, `LEDGER_BALANCE_MISMATCH`. `CONFLICTING_FIELD_ALIAS` and `LEDGER_BALANCE_MISMATCH` are the two domain-specific codes required by this contract. No URL-embedded username/password credential literals appear in source, tests, docs or commit messages.
- **Module CLI error contract.** Module `main()` prints `{"status":"ERROR","code":<code>,"message":<fixed>}` to stderr and exits `2` for `INVALID_ARGUMENT`, `UNSUPPORTED_SCHEMA`, `MALFORMED_RESPONSE`, `IO_ERROR`, `REGISTRY_PERMISSIONS`; other `PortfolioError` codes exit `1`; `OSError` prints fixed `IO_ERROR` JSON and exits `2`; any other exception prints fixed `INTERNAL_ERROR` JSON and exits `2`. No traceback or path reaches stderr. The installed `portfolio` CLI keeps its existing error JSON shape and adds `CONFLICTING_FIELD_ALIAS` and `LEDGER_BALANCE_MISMATCH` to `_INVALID_CODES` (exit `2`).

## 3. Shared reader, bounds and exact arithmetic (`statement_common.py`)

### 3.1 Bounds and formats

| Bound | Value |
|---|---|
| XLSX input bytes | `<= 16_000_000` |
| CSV input bytes | `<= 52_428_800` (50 MiB) |
| Per-ZIP-member uncompressed bytes (`ZipInfo.file_size` and read cap) | `<= 67_108_864` (64 MiB) |
| Total uncompressed bytes in ZIP | `<= 268_435_456` (256 MiB) |
| ZIP entries | `<= 256` |
| XLSX rows per sheet | `<= 50_000` |
| CSV rows | `<= 100_000` |
| Columns per row | `<= 200` |
| Shared strings | `<= 100_000` |
| Raw cell text length | `<= 4_096` |
| Sanitized text field length | `<= 300`; identifiers `<= 256` |
| Exact decimal digits | `<= 40`; `abs(exponent) <= 18` |
| Absolute paise amount | `<= 10**18` |

- **XLSX:** pure-stdlib bounded reader returning ordered `{sheet_name: rows}`. XML payloads are rejected before parsing when they contain `<!DOCTYPE` or `<!ENTITY` (case-insensitive) and parsed with `ElementTree.fromstring` marked `# noqa: S314` (no DTD/entities). Workbook `xl/workbook.xml` `workbookPr@date1904` values `"1"`/`"true"` (case-insensitive) are rejected with `PortfolioError("UNSUPPORTED_SCHEMA", "date1904 workbooks are not supported")`; 1900 serial dates are never reinterpreted as 1904. Date-only Excel serial parsing keeps the 1900 system with Excel's leap-year bug (`1899-12-31` epoch for serials `<= 59`, `1899-12-30` for serials `> 59`), rejects serial `60` and serials above `2_958_465`, and never invents an intraday time.
- **CSV:** decoded `utf-8-sig` with strict quoting (`csv.reader(..., strict=True)`); malformed quoting, invalid UTF-8, NUL, duplicate canonical header names, or rows wider than the header with non-empty extra cells fail closed. Rows shorter than the header are padded with empty trailing cells; fully blank rows are ignored by importers. Leading/trailing cell whitespace is stripped; header matching normalizes case and collapses runs of non-alphanumeric characters to one space (e.g. `Voucher No.` == `Voucher No`).
- **Header aliases:** a field may match several alias columns in the same row; whenever two or more alias columns are present for one field, their stripped per-row values must be equal or the row fails with `CONFLICTING_FIELD_ALIAS`. Missing required fields fail with `UNSUPPORTED_SCHEMA`. Duplicate canonical header names fail with `UNSUPPORTED_SCHEMA`.
- **Text:** cells are stripped; control characters `< 32` and `127` are rejected; over-length text is rejected. Field parsers never echo raw cell text in errors.

### 3.2 Exact paise and quantity arithmetic

No `Decimal * 100` rounding under context precision is allowed. `parse_paise_exact`, `parse_signed_paise_exact` and `parse_quantity_exact` use `Decimal(text).as_tuple()` `(sign, digits, exponent)` integer arithmetic:

- blank is `0` only where `allow_blank=True` is explicit; otherwise fail;
- NaN/Infinity and scientific notation (`e`/`E`) are rejected;
- `len(digits) <= 40` and `abs(exponent) <= 18` are enforced before scaling;
- paise scaling is exact: for `shift = exponent + 2 >= 0`, `paise_abs = coefficient * 10**shift`; for `shift < 0`, `coefficient` must be exactly divisible by `10**(-shift)`, otherwise non-2-decimal paise precision fails (`MALFORMED_RESPONSE`);
- sign is applied only when signed parsing is allowed; magnitudes are bounded by `10**18`;
- quantities must be exact integral values (positive unless `allow_zero=True`), with the same digits/exponent bounds, rejecting fractional/NaN/Infinity/scientific forms.

Supported date text forms: `YYYY-MM-DD`, `DD-MM-YYYY`, `DD/MM/YYYY`, and Excel 1900 serial numeric text in `.xlsx` cells. `parse_iso_aware_datetime` requires an ISO-8601 date, time and explicit timezone (`Z` or offset); naive datetimes are rejected. `parse_iso_date_strict` requires `YYYY-MM-DD`.

## 4. Stage 2 importers

Common output conventions: every report includes deterministic canonical JSON (`json.dumps(..., indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n"`), `schema`, `source_format` (`"xlsx"`/`"csv"`), `source: {format, sha256, receipt, bytes}`, `source_receipt`, `requires_human_confirmation: true`, and `ledger_mutated: false`. Receipts use a fixed prefix plus the SHA-256 of the original statement bytes. All rows carry `allocation: null`, `ownership_confirmation_required: false`, `managed_by: "EXTERNAL"` only for `EXTERNAL` rows, and `attribution: "UNATTRIBUTED_EQUITY"` for equity rows.

### 4.1 Trades and Charges report (`angel_one_trades_xlsx.py`)

- Schema `angel-one-trades-report@v1`; receipt prefix `angel-one-trades-report-sha256:`; entry points `parse_trades_report(payload, source_format)`, `parse_angel_one_trades_xlsx(payload)` (compat), `load_trades_report(path, fmt=None)` dispatching on `.xlsx`/`.csv` suffix or explicit format. Other suffixes fail `UNSUPPORTED_SCHEMA`.
- Supports multi-row preamble XLSX sheets (scanning sheets for the table header) and CSV with either preamble rows or a direct header row. Required core columns (16 canonical names + 2 price-side/ID groups = 18): `Scrip/Contract`, `Buy/Sell`, `Buy Price`, `Sell Price`, `Quantity`, `Brokerage`, `STT`, `Sebi Tax`, `Exchange Turnover Charges`, `Stamp Duty`, `Other Charges`, `IPFT Charges`, `Order Type`, `Segment`, `Exchange`, `Order ID`, `Trade ID`, `Date`. A GST source is required as one or more of `GST`, `CGST`, `SGST`, `IGST`; all present GST columns are summed into `gst_paise`. `REQUIRED_COLUMNS` retains the 19-column compatibility tuple including `GST`.
- Header preamble summary reports `header_row_count`, `table_title` (`TradeBook And Charges` or `Trades and Charges`), redacted sensitive fields, `client_code_present`, `from_date`, `to_date`, never raw header values.
- Row rules: side `BUY`/`SELL`; exact paise prices (blank allowed as zero during parsing; executed side price must be `> 0`); exact integral quantity; zero-quantity rows are charge-split rows requiring an Order ID, no Trade ID and positive fees; executed rows require both Order ID and Trade ID; duplicate Trade ID inside one report fails `MALFORMED_RESPONSE`; rows sharing an Order ID must agree on scrip/side/segment/exchange/classification/session/order type or fail `MALFORMED_RESPONSE`.
- **Emitted JSON row `product` and `order_type` fields.** Every emitted `trades` row and every emitted `orders` row always carries string fields `"product"` and `"order_type"` (never omitted, never null). `"product"` is the exact sanitized product string passed to `classify_trade_row` from all present `Product` alias cells: `""` when no Product alias column is present, and `""` when the column is present but the cell is blank; otherwise the stripped/sanitized cell text (for example `CNC`, `MIS`, `NRML`, `MTF` or `XX_UNKNOWN`). `"order_type"` is the exact sanitized `Order Type` string passed to `classify_trade_row`, `""` when the column is absent or blank. These fields preserve the importer's classification inputs so reconciliation can recompute and verify `classification` without defaulting missing keys.
- Fee mapping per fill (exact integer paise):

| Canonical output | Source components |
|---|---|
| `brokerage_paise` | Brokerage |
| `stt_paise` | STT |
| `gst_paise` | sum of present `GST`, `CGST`, `SGST`, `IGST` |
| `stamp_paise` | Stamp Duty |
| `sebi_exchange_paise` | Sebi Tax + Exchange Turnover Charges |
| `other_paise` | Other Charges + IPFT Charges |
| `total_fee_paise` | sum of the six canonical fields |
| `notional_paise` | `quantity * price_paise` |
| `net_cash_effect_paise` | `-(notional+fee)` BUY, `+(notional-fee)` SELL |

`fee_breakdown_paise` keeps the 8 raw component keys (`brokerage_paise`, `stt_paise`, `gst_paise` total, `sebi_tax_paise`, `exchange_turnover_charges_paise`, `stamp_duty_paise`, `other_charges_paise`, `ipft_charges_paise`). Each executed trade and order also exposes `fee_scope: "PER_FILL"`, `fees_complete: true`, `fee_components_complete: true`, `total_fees_paise` (alias of `total_fee_paise`), `gross_paise` (alias of `notional_paise`), `net_cash_paise` (alias of `net_cash_effect_paise`), and `settlement_date: null` (source has no settlement-date column; never guessed). Zero-quantity charge-split rows roll onto their Order ID: single-fill orders take the exact split (`EXACT_SINGLE_FILL_ORDER`), multi-fill orders allocate each component by quantity with deterministic largest-remainder (`PROPORTIONAL_BY_QUANTITY_LARGEST_REMAINDER`) and the order net cash identity is verified exactly.
- **Brought-forward `(BF)` rows.** A row is a brought-forward balance row only when all of these hold: `Order ID` empty, `Trade ID` empty, every fee component exactly `0`, row classification is `EXTERNAL` (non-equity/non-cash-delivery segment or non-NSE exchange), and the stripped `Scrip/Contract` label ends with `(BF)` case-insensitively. Such rows go to top-level `brought_forward_rows` with `classification: "EXTERNAL"`, `allocation: null`, `ownership_confirmation_required: false`, `is_fill: false`, parsed scrip/side/segment/exchange/session/quantity/price and zero fees, and are excluded from `trades`, `orders`, `split_charge_rows` and every notional/fee/trade-count total (`summary.brought_forward_row_count` only). Any other row missing Order ID or Trade ID still fails closed: `(BF)` with non-zero fees, equity `(BF)`, non-`(BF)` missing IDs, or `(BF)` with either ID present all fail.
- `build_historical_fill_reconciliation_feed(report)` emits `schema: "angel-one-trades-history-reconciliation-feed@v1"` with rows carrying `source_receipt`, `source_sha256`, canonical fee fields, `fee_scope: "PER_FILL"`, `fees_complete: true`, `fee_components_complete: true`, `classification`, `attribution`, `allocation: null`, `ownership_confirmation_required: false`, `reported_at: null`, `timestamp_precision: "DATE_ONLY"`, `session_source: "STATEMENT_DATE_CELL"`, `statement_reconciled: false`, `ledger_mutation_allowed: false`, and top-level `requires_human_confirmation: true`, `mutates_ledger: false`, `statement_only: true`.

### 4.2 Ledger statement (`angel_one_ledger_statement.py`)

- Schema `angel-one-ledger-statement@v1`; receipt prefix `angel-one-ledger-statement-sha256:`. Frozen column aliases:
  - `date` (required): `Date`, `Posting Date`, `Voucher Date`, `Trans Date`, `Transaction Date`
  - `narration` (required, used only for classification, never echoed): `Narration`, `Description`, `Particulars`, `Remarks`
  - `voucher` (optional): `Voucher No`, `Voucher No.`, `Reference`, `Reference No`, `Ref No`, `Ref No.`
  - `debit` (required, non-negative paise, blank = 0): `Debit`, `Debit (Dr)`, `Dr`, `Debit Amount`
  - `credit` (required, non-negative paise, blank = 0): `Credit`, `Credit (Cr)`, `Cr`, `Credit Amount`
  - `balance` (required, signed paise): `Balance`, `Closing Balance`, `Balance (Cr/Dr)`. Plain signed numbers (`-123.45` = debit balance, `1234.56` = credit balance) are supported; optional trailing `Dr`/`Cr` suffix (whitespace optional, case-insensitive) sets sign explicitly (`Cr` positive, `Dr` negative) and the numeric magnitude must be non-negative.
- Header row is located by required aliases; rows before it are redacted metadata summary; rows after it: fully blank rows ignored, every non-blank row must be a valid ledger entry (no skipped totals/titles). Negative debit/credit cells fail `MALFORMED_RESPONSE`; a row with both `debit_paise > 0` and `credit_paise > 0` fails `MALFORMED_RESPONSE` (single-sided entries; both zero allowed).
- **Running balance:** dates must be monotonically non-decreasing or non-increasing in presented order (otherwise `MALFORMED_RESPONSE`). If dates are non-decreasing (including all-equal), order is kept and `balance[i] == balance[i-1] + credit[i] - debit[i]` must hold for every `i >= 1`. If dates are non-increasing with at least one strict decrease and no adjacent equal dates, the rows are reversed deterministically to chronological order and the same forward identity must hold. If dates are non-increasing with adjacent equal dates, no reversal is guessed: the forward identity must hold in the presented order (`statement_date_order: "DESCENDING_EQUAL_DATES_PRESENTED"`), otherwise `LEDGER_BALANCE_MISMATCH`. Any identity failure is `LEDGER_BALANCE_MISMATCH`. Chronological output labels are `"ASCENDING_OR_EQUAL_PRESENTED"` and `"DESCENDING_REVERSED"`.
- `opening_balance_before_first_row_paise = first.balance - (first.credit - first.debit)`, `closing_balance_paise = last.balance`, and `closing - opening == sum(credit - debit)` are verified (`LEDGER_BALANCE_MISMATCH`).
- `entry_kind` precedence (uppercase narration, whitespace-collapsed): (1) contains `AMC` or `ANNUAL MAINTENANCE` → `AMC_CHARGE`; (2) contains `DP CHARGE`, `DP CHRG`, or `DP ` → `DP_CHARGE`; (3) contains `INTEREST` → `INTEREST`; (4) contains any of `NEFT`, `RTGS`, `IMPS`, `UPI`, `BANK`, `TRANSFER`, `DEPOSIT`, `WITHDRAW`, `FUND` → `FUNDS_DEPOSIT` when `credit > 0 and debit == 0`, `FUNDS_WITHDRAWAL` when `debit > 0 and credit == 0`, else falls through; (5) contains `BROKERAGE`, `STT`, `TAX` or `GST` → `BROKERAGE_OR_TRADING_CHARGE`; (6) contains `DIVIDEND` → `DIVIDEND_OR_CORPORATE`; (7) otherwise `OTHER_LEDGER_ENTRY`.
- Every entry: `entry_scope: "ACCOUNT_CASH_LEDGER"`, `is_fill: false`, `allocation: null`, `ownership_confirmation_required: false`, `debit_paise`, `credit_paise`, `balance_paise`, `session`, `voucher_ref` (null if absent), `entry_kind`. Totals in `summary`: `row_count`, `total_debit_paise`, `total_credit_paise`, `net_cash_flow_paise`, `opening_balance_before_first_row_paise`, `closing_balance_paise`, `statement_date_order`, `entry_kind_counts`, plus redacted header summary and limitations. Never treated as fills.

### 4.3 P&L summary (`angel_one_pnl_statement.py`)

- Schema `angel-one-pnl-summary@v1`; receipt prefix `angel-one-pnl-summary-sha256:`. Aliases:
  - `segment` (required): `Segment`, `Segment Name`, `Product`
  - `realized_pnl_paise` (signed): `Realized P&L`, `Realised P&L`, `Realized PnL`
  - `unrealized_pnl_paise` (signed): `Unrealized P&L`, `Unrealised P&L`, `Unrealized PnL`
  - `net_pnl_paise` (signed): `Net P&L`, `Net PnL`, `Net Realized P&L`
  - `total_charges_paise` (non-negative): `Total Charges`, `Charges`, `Total Tax & Charges`, `Brokerage & Charges`
  - `turnover_paise` (non-negative): `Turnover`, `Gross Turnover`
- Require `Segment` plus at least one recognized metric column; present metric cells must be non-blank exact paise. Unknown non-empty table header columns fail `UNSUPPORTED_SCHEMA` unless the explicit `--allow-extra-columns` flag is set (then unknown columns are ignored but duplicate headers/conflicts still fail). Missing columns are represented as `null` in rows (never zero); an explicit `0.00` is `0`.
- Segment row classification: tokenized uppercase `EQUITY`, `NSE`, `CASH`, `CAPITAL` → `EQUITY_SUMMARY_UNATTRIBUTED`; any other non-blank segment → `EXTERNAL`; blank segment → `UNSUPPORTED_SCHEMA`. Every row has `allocation: null`, `ownership_confirmation_required: false`, `summary_only: true`, `is_fill: false`, `segment_label`, classification, and the five metric keys (`int | null`).
- Outputs: `segment_rows` list, `equity_segment_count`, `external_segment_count`, `summary` with redacted header summary, `row_count`, counts and limitations.

### 4.4 Contract-note schema `broker-contract-note-report@v1`

PR B must produce exactly this schema; PR A freezes and validates it via `validate_contract_note_report(doc)` in `statement_reconciliation.py` (strict exact key sets, types and ranges; `PortfolioError` on any violation; returns a clean validated copy):

```
{
  "schema": "broker-contract-note-report@v1",
  "source_type": "contract_note",
  "source_sha256": "<64 lowercase hex>",
  "source_format": "pdf",
  "statement_session": "YYYY-MM-DD",
  "account_label": "<safe label: ^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$>",
  "fills": [
    {
      "broker_order_id": "<str|null>",
      "broker_trade_id": "<str|null>",
      "session": "YYYY-MM-DD",
      "isin": "<12-char ISIN|null>",
      "symbol": "<uppercase token>",
      "segment": "<str>",
      "series_or_product": "<str>",
      "side": "BUY|SELL",
      "quantity": "<int > 0>",
      "price_paise": "<int > 0>",
      "trade_timestamp_ist": "<ISO-8601 +05:30 timestamp|null>",
      "date_only": "<bool>",
      "classification": "EXTERNAL|EQUITY_CASH_DELIVERY",
      "allocation": null
    }
  ],
  "charges": {
    "fee_scope": "SESSION_TOTAL",
    "brokerage_paise": "<int >= 0>",
    "stt_paise": "<int >= 0>",
    "gst_paise": "<int >= 0>",
    "stamp_paise": "<int >= 0>",
    "sebi_exchange_paise": "<int >= 0>",
    "dp_paise": "<int >= 0>",
    "other_paise": "<int >= 0>",
    "total_fee_paise": "<int >= 0>",
    "fees_complete": "<bool>"
  },
  "parser_version": "<safe token 1-32 chars>",
  "no_cloud_upload": true
}
```

Validation rules: exact key sets at every object level; strict `int` (never `bool`) and `str` checks; empty ID strings rejected (use `null`); `date_only: true` requires `trade_timestamp_ist: null`; `date_only: false` requires a timezone-aware `+05:30` timestamp whose IST date equals `session`; `classification == "EXTERNAL"` is mandatory whenever segment/series is not an equity delivery combination, and `allocation` must be `null` everywhere; `fee_scope == "SESSION_TOTAL"`; when `fees_complete` is true, `total_fee_paise == sum(brokerage, stt, gst, stamp, sebi_exchange, dp, other)`, and when false `total_fee_paise >= sum(components)`; `schema`, `source_type`, `source_format` and `no_cloud_upload` are fixed literals. Any violation raises `UNSUPPORTED_SCHEMA` (shape/key set) or `MALFORMED_RESPONSE` (value/type/range). Raw values never appear in error messages.

## 5. Stage 4 reconciliation and cost calibration (`statement_reconciliation.py`)

### 5.1 Normalized fill and privacy

- `NormalizedFill` (frozen dataclass): `fill_key_id` (`source_type:artifact_index:row_index`), `source_type` (`smartapi|trades_report|contract_note`), `source_sha256`, `session` (`YYYY-MM-DD|null`), `session_unknown` (bool), `broker_order_id` (`str|null`; `""`/`"0"` normalize to null), `broker_trade_id` (`str|null`), `symbol` (uppercase stripped), `isin` (`str|null`), `exchange` (uppercase; empty string for contract-note fills which carry no exchange), `segment_or_product` (uppercase), `is_external`, `classification` (`EXTERNAL|EQUITY_CASH_DELIVERY`), `side` (`BUY|SELL`), `quantity` (`int>0`), `price_paise` (`int>0`), `notional_paise` (`quantity*price_paise`), `trade_timestamp_ist` (`str|null`), `precision` (`INTRADAY|DATE_ONLY`), `fee_total_paise` (`int|null`), `fee_components` (`dict|null` of the six canonical components), `fee_components_complete` (bool), `fee_scope` (`PER_FILL|null`), `settlement_date` (`YYYY-MM-DD|null`).
- **Missing fees are never zero.** SmartAPI rows have `fee_total_paise = null`, `fee_components = null`, `fee_scope = null`. Contract-note fills have per-fill fees `null` because contract-note charges are session-level (`SESSION_TOTAL`). Only Trades report rows carry `PER_FILL`, complete, itemized fees.
- **SmartAPI normalization** accepts the real `portfolio trades --output json` top-level `records` shape, the `tradebook-close-capture@v1` top-level `rows` shape, and `section_body`/`tradebook_snapshot` wrappers holding `records` or `rows`. Rows validate `trade_id`, `order_id`, `symbol`, `exchange`, `product_type`, `side`, `quantity`, `price`, `reported_at`. Quantity/price JSON numbers are converted exactly to integer quantity/paise (rejecting non-integral, negative/zero, non-finite or out-of-bound values). `reported_at` is parsed only when it is a full ISO-8601 timezone-aware timestamp: its IST date becomes `session`, normalized `+05:30` becomes `trade_timestamp_ist`, `precision = "INTRADAY"`. Anything else (null, time-only, naive, malformed) leaves `session = null`, `trade_timestamp_ist = null`, `precision = "DATE_ONLY"`, `session_unknown = true`; no session is invented. `exchange`/`product_type` classify via `is_non_equity_external(exchange, product)`: external when exchange token is not `NSE` or product token is not in `{CNC, EQ, DELIVERY, CASH}` (blank product is external); `isin` and `settlement_date` are null.
- **Trades report normalization** validates schema, embedded source digest/receipt, rows, exact paise/quantities, `PER_FILL` complete itemized fees and total identity, upstream `classification` (an upstream `EXTERNAL` always makes `is_external = true`), date-only session, `settlement_date` (null unless present as valid ISO date), and `classification`/`is_external` consistency. `isin` is null.
- **Contract note normalization** validates with `validate_contract_note_report`; fills use `classification`/`is_external` from the fill, fees per fill null, `exchange = ""`, `segment_or_product = series_or_product or segment`, session from fill; per-session charges retained separately.
- **Ledger report inputs** are validated (schema `angel-one-ledger-statement@v1`, digest/receipt consistency) and listed in `source_digests` as `source_type: "ledger_report"`; they contribute no fills and never alter fill reconciliation.

### 5.2 Input dedupe and within-source integrity

- Input artifacts are identified by `(source_type, source_sha256)`: Trades/Ledger/Contract-note artifacts use their embedded original statement digest; SmartAPI JSON artifacts use the SHA-256 of canonical JSON of the parsed document. Duplicate `(source_type, source_sha256)` inputs are skipped and counted in `duplicate_input_artifacts_ignored`. Accepted artifacts are sorted by `(source_type, source_sha256)` before normalization.
- Inside one artifact, byte-identical canonical normalized rows are collapsed and counted in `duplicate_identical_rows_collapsed`. If two rows in the same artifact share a non-null `broker_trade_id` with different canonical content, fail closed with `PortfolioError("RECONCILIATION_MISMATCH", "conflicting duplicate trade id")`.
- `source_digests` is the sorted list of `{source_type, source_sha256}` for accepted distinct inputs.

### 5.3 Cross-source matching

Matches are built one-to-one across distinct `source_type`s only (never two rows from the same `source_type`). Deterministic greedy tiers over unmatched fills:

1. **Tier 1:** exact `(session, broker_trade_id)` when both non-null. All unmatched fills sharing the key with distinct source types are grouped (one per source type, smallest `fill_key_id` first); additional candidates in a source type leave it unmatched and mark the group `ambiguous_multiplicity = true`. Symbol/side/order-id differences are retained and flagged, never dropped.
2. **Tier 2:** exact `(session, broker_order_id, side, quantity, price_paise, symbol)` when `broker_order_id` is non-null. Same deterministic grouping rule; more than one identical candidate in a source bucket pairs the smallest `fill_key_id` and marks the group `ambiguous_multiplicity = true` (`AMBIGUOUS_MATCH`).
3. **Tier 3:** exact `(session, symbol, side, quantity, price_paise)` only when both fills have `broker_order_id = null` and compatible ISIN (if both non-null they must be equal). Only mutual unique one-to-one candidates are clean matches. Any non-unique competition produces a deterministic smallest-`fill_key_id` pair marked `ambiguous_multiplicity = true` / `AMBIGUOUS_MATCH`; remaining competitors stay unmatched single-source. Matching uses key-indexed dictionaries (linear in rows within each key), no full cross product.

### 5.4 Matched groups, mismatches and status

Each matched group contains members (one per source type) and reports: deterministic `group_id` (`"grp-" + sha256(canonical sorted fill_key_ids)[:16]`), `session`, `symbol`, `side`, `quantity`, `price_paise`, `notional_paise` (representative = smallest `fill_key_id` member), `is_external` (`true` iff ALL members external), `classification` (`EXTERNAL` when all external, otherwise representative; mixed classifications add `CLASSIFICATION_MISMATCH`), `allocation: null`, `ownership_confirmation_required: false`, `source_types` (sorted distinct, `>= 2`), `ambiguous_multiplicity`, `mismatch_flags` (sorted unique), `cross_source_verified` (`true` iff `len(source_types) >= 2`, `ambiguous_multiplicity` false and `mismatch_flags` empty), `members` (each normalized member with canonical fields, fees, classification, allocation null, ownership false), and fee fields:
- `fees_available`: `true` iff at least one `PER_FILL` member fee total exists AND all `PER_FILL` fee-bearing members agree on total and components; missing fee sources are ignored, never treated as zero.
- `fee_total_paise`, `fee_components`, `fee_source` (`"trades_report"` or `"MULTIPLE_MATCHING_SOURCES"`), `fee_scope` (`"PER_FILL"` when available else null), `fee_components_complete` (`true` iff available and all fee-bearing members carry complete components). Disagreement sets fee fields to null and flags `FEE_TOTAL_MISMATCH` (plus `FEE_ONE_PAISA_MISMATCH` when `abs(max-min) == 1`) and per-component flags `BROKERAGE_MISMATCH`, `STT_MISMATCH`, `GST_MISMATCH`, `STAMP_MISMATCH`, `SEBI_EXCHANGE_MISMATCH`, `OTHER_FEE_MISMATCH`, each with `*_ONE_PAISA_MISMATCH` suffix when the difference is one paise.

Field mismatches compare only fields present in at least two members: `PRICE_PAISA_MISMATCH` (+ `PRICE_ONE_PAISA_MISMATCH` if diff 1), `QUANTITY_MISMATCH` (+ `QUANTITY_ONE_SHARE_MISMATCH` if diff 1), `SIDE_MISMATCH`, `SYMBOL_MISMATCH`, `SESSION_MISMATCH`, `ORDER_ID_MISMATCH` (only non-null order IDs), `ISIN_MISMATCH` (only non-null), `SETTLEMENT_DATE_MISMATCH` (only non-null), `CLASSIFICATION_MISMATCH`; ambiguous groups add `AMBIGUOUS_MATCH`. Fee components are compared only between `PER_FILL` blocks with non-null components; `SESSION_TOTAL` contract-note charges are never compared per fill.

Unmatched fills become `single_source_groups` entries with `reason: "ABSENT_IN_OTHER_PROVIDED_SOURCES"`, `present_in_source_types: [source_type]`, full normalized fields, `allocation: null`, `ownership_confirmation_required: false`, fee fields (null if missing, never zero). No cause is guessed.

**Session fee totals (`SESSION_TOTAL`):** for each contract-note session, compare the contract note's session total fees against the sum of deduplicated canonical `PER_FILL` trade-report fees for the same session across deduplicated Trades report inputs. Rows are deduplicated by `(session, broker_trade_id)` when non-null else the canonical fill tuple; overlapping reports with conflicting rows for the same key flag `TRADES_REPORT_OVERLAP_CONFLICT` and exclude the session. Multiple distinct contract notes for one session: identical charges count once (never summed); differing charges flag `CONTRACT_NOTE_REVISION_CONFLICT` and exclude the session from comparison. Comparison runs only when a Trades report covers the session (`range_from <= session <= range_to` from the report preamble; if no range metadata exists, at least one row with that session is accepted as coverage), all considered fills have complete `PER_FILL` fees, contract-note `fees_complete` is true, and there is no conflict. Each entry reports `session`, `contract_note_count`, `contract_note_total_fee_paise`, `contract_note_fees_complete`, `contract_note_revision_conflict`, `trades_report_fill_count`, `trades_report_sum_fee_paise`, `trades_report_coverage`, `difference_paise`, `compared`, `matched_zero_diff`, `scope_note: "ACCOUNT_SESSION_TOTAL_ALL_SEGMENTS"`. Non-zero differences flag `SESSION_FEE_TOTAL_MISMATCH` (+ `SESSION_FEE_ONE_PAISA_MISMATCH` if abs diff 1); non-comparable contract-note sessions flag `INSUFFICIENT_FEE_COMPARISON`; revision conflicts flag `CONTRACT_NOTE_REVISION_CONFLICT`.

**Status:**
- `INSUFFICIENT_SOURCES` iff fewer than two distinct `source_type`s are present in accepted inputs OR total deduped normalized fills is zero.
- `MISMATCH_FOUND` if any group has any mismatch flag or is not `cross_source_verified`, any single-source group exists, any `mismatches` entry exists, or any contract-note session fee entry is not `compared` with `matched_zero_diff: true`.
- `RECONCILED` only when not insufficient, total fills `> 0`, every fill belongs to a cross-source-verified group, every provided comparable contract-note session fee entry is compared with zero difference, and no mismatch flags/singles/conflict entries exist. Contract notes supplied without a comparable session fee total can never be `RECONCILED`.

Output always includes `schema: "statement-reconciliation-report@v1"`, `requires_human_confirmation: true`, `ledger_mutated: false`, `auto_ledger_write_supported: false`, `equity_allocation_assigned: false`, `account_label` (validated safe label or null), `source_digests`, `duplicate_input_artifacts_ignored`, `counts`, `non_equity_external_count` (deduped normalized input fills marked `is_external`), `matched_groups`, `single_source_groups`, `session_fee_totals`, `mismatches`, `mismatch_summary`, `equity_cost_calibration`, `non_equity_cost_diagnostic`, `cost_model_validation`. Before returning, the implementation walks every group/member/single and raises `RuntimeError` if any record has non-null `allocation` or if any `EXTERNAL`/`is_external` record has `allocation is not None` or `ownership_confirmation_required is not False`.

### 5.5 Evidence-only cost calibration

`calibrate_verified_costs(matched_groups)` selects equity calibration groups only when `not is_external`, `classification == "EQUITY_CASH_DELIVERY"`, `cross_source_verified is true`, `fees_available is true`, `fee_scope == "PER_FILL"`, and `fee_components_complete is true`. Exact formulas:

- `aggregate_fee_bps_on_turnover = round(float(Fraction(total_fee_paise * 10000, total_notional_paise)), 6)`
- `aggregate_fee_bps_ratio_exact = f"{f.numerator}/{f.denominator}"` of the reduced `Fraction(total_fee_paise * 10000, total_notional_paise)`
- buy/sell side bps use the same formula over groups with that side; `null` if that side has no sample.
- per-session bps uses each session's grouped fee/notional ratio; distribution `{count, min, p25, p50, p75, max}` uses sorted values and linear interpolation at position `(n - 1) * q` for `q in {0, .25, .5, .75, 1}`, rounded to 6 decimals.
- zero selected groups returns `status: "INSUFFICIENT_VERIFIED_FEE_SAMPLES"` with all metrics/ratios `null` (never `0.0` bps), `sample_groups: 0`, `distinct_sessions: 0`, and `excluded_unverified_or_missing_fee_groups` populated.
- `excluded_unverified_or_missing_fee_groups` counts non-external matched groups failing selection. `non_equity_cost_diagnostic` applies the same selection to `is_external` groups only and is labelled `scope_note: "NON_EQUITY_DIAGNOSTIC_NEVER_MIXED_INTO_EQUITY_CALIBRATION"`.
- `cost_model_validation` compares the equity aggregate bps to documented reference points `20.13` and `34.06` bps on turnover from `docs/prd/2026-12-29-astra-review-remediation-prd.md` §2.1 (`BASELINE_R4` fee/gross traded value), records `delta_vs_20_13_bps`/`delta_vs_34_06_bps` (or null without samples), lists modeled labels `[25, 50]` with the note `25/50 labels are delivery-tariff and stress arms, not guaranteed flat per-side bps`, and fixes `research_cost_defaults_changed: false`, `promotion: "none"`. No file under `research/rotation_challenger/` (including `precommitted.py` or `delivery_costs.py`) is edited.

CLI: module `python -m swing_trading_ai_assistant.portfolio.statement_reconciliation` and portfolio subcommand `reconcile-statements`, with repeatable `--trades-report`, `--ledger-report`, `--contract-note-report`, `--smartapi-trades-json`, optional `--output-dir` (immutable `0600` canonical JSON via `atomic_write(overwrite=False)` named `reconciliation-<content_sha256[:16]>.json`, identical repeat idempotent, differing collision fails `IO_ERROR`), and optional `--account-label`. Default outputs canonical JSON to stdout; no paths are printed or embedded.

## 6. Safe read-only Stage 3 after-close TradeBook capture (`tradebook_capture.py`)

- Uses only the existing allowlisted `getTradeBook` GET through `_open_client` in `portfolio.cli`; `angel_one.py` and `ALLOWED_URLS` are not modified. `estimateCharges()` is **not** allowlisted (optional in #661 and uses POST request bodies near the order surface); the strict read-only capability guard stays untouched. Playwright portal download is **not** implemented: #661 permits it only after applicable Angel One terms/automation permission is confirmed, which remains an explicit owner/external permission gate for #661 closeout and is not bypassed.
- `capture_after_close_tradebook(*, client, storage_root, expected_session, clock, account_label=None)`:
  1. `clock()` must return a timezone-aware datetime; convert to IST. Require `expected_session.weekday() < 5` and `now_ist.date() == expected_session` and `time(15, 30) <= now_ist.time() < time(23, 59, 59)`; otherwise fail `PortfolioError("INVALID_ARGUMENT", "capture is outside the after-close session window")` (weekend session fails `INVALID_ARGUMENT` "expected session must be a weekday"). No holidays are guessed.
  2. Call only `client.trades()` (no order, GTT, holdings or mutation calls). Snapshot must expose a tuple of `TradeRecord` rows.
  3. For every row, `reported_at` must be a full ISO-8601 timezone-aware timestamp whose IST date equals `expected_session`; null, time-only, naive or malformed values and cross-session dates fail closed with `PortfolioError("MALFORMED_RESPONSE", "captured trade book does not bind expected session")` and write no file.
  4. `rows` uses the exact `payloads.section_records(Section.TRADES, snapshot)` (`trade_record`) row shape shared with `portfolio trades --output json`; a parallel `row_classifications` list aligned by index carries `trade_id`, `order_id`, `classification` (`EXTERNAL` via `is_non_equity_external(exchange, product_type)` else `EQUITY_CASH_DELIVERY`), `allocation: null`, `ownership_confirmation_required: false`, `managed_by: "EXTERNAL"` for external else null, `attribution: "UNATTRIBUTED_EQUITY"` for equity.
  5. Receipt `schema: "tradebook-close-capture@v1"` contains `expected_session`, `window: "AFTER_CLOSE_IST_1530_2359"`, `account_label`, `rows`, `row_classifications`, `row_count`, `external_row_count`, `semantic_sha256 = sha256(canonical_json({expected_session, rows, row_classifications}))`, `requires_human_confirmation: true`, `ledger_mutated: false`, `auto_ledger_write_supported: false`, `equity_allocation_assigned: false`, `broker_read_only: true`. It contains no wall-clock timestamp and no client code.
  6. Persist via `atomic_write` into `<validated storage_root>/tradebook-close-captures/tradebook-close-<expected_session>-<semantic_sha256[:16]>.json` with `overwrite=False`. If the target already exists: verify private directory/file permissions, return the decoded receipt unchanged when existing bytes equal intended canonical bytes (idempotent repeat), otherwise raise `PortfolioError("IO_ERROR", "conflicting capture receipt")` (never clobber).
- Installed CLI: `portfolio capture-tradebook-close --storage-root PATH --account ALIAS --session YYYY-MM-DD`, reusing `_open_client` and the existing clock style; prints the canonical receipt JSON to stdout. Standalone module CLI supports offline `--expected-session YYYY-MM-DD --from-records-json PATH` conversion (no broker connection) and follows the module CLI error contract.

## 7. Overlap note for #638 Track 4

PR A plus PR B deliver read-only broker statement/charge capture and paisa-exact reconciliation with explicit human confirmation, `allocation: null` everywhere, and the non-equity automatic-`EXTERNAL` rule. Once both merge, this is cited as Track 4 capability evidence for #638. Real broker credentials and real owner statements remain owner-local read-only operations and are never used in CI, tests or public logs.

## 8. Adversarial verification matrix (synthetic fixtures only)

| Area | Required adversarial cases |
|---|---|
| Exact paise | `0.01` = 1 paise; `-1234.56` signed = -123456; `1.005` and `0.0100000000000000000000000001` and `0.0100000000000000000000000000001` rejected; NaN/Inf/scientific/negative-unsigned rejected; quantity fractional/negative rejected; bound `10**18+1` rejected |
| XLSX/CSV bounds | Empty input, non-bytes, >16 MB XLSX/ >50 MiB CSV (bound/limit+1), >256 ZIP entries, >64 MiB member, >256 MiB declared total, >50 000 XLSX rows, >100 000 CSV rows, malformed XML/CSV quotes, invalid UTF-8, DTD/ENTITY declaration, malformed cell ref, row/column index > bound, shared string index out of range, cell text > bound, column count `200+1` |
| Header safety | Missing required columns, duplicate canonical header, duplicate alias columns with equal values accepted, conflicting alias values fail `CONFLICTING_FIELD_ALIAS`, missing table header, `date1904="1"` and `"true"` rejected, `date1904="0"` accepted |
| Dates | ISO/`DD-MM-YYYY`/`DD/MM/YYYY`, Excel serial 1/59/60/61/2_958_465/2_958_466, serial 0, fractional serial date-only, invalid dates, naive/time-only timestamps rejected or session-unknown |
| Trades rollup | Multi-fill largest-remainder allocation exact, zero-qty split row orphans/duplicates/missing ID fail, duplicate Trade ID, order row conflict, missing side price, wrong side/segment/exchange, non-equity EXTERNAL with null allocation, equity attribution, privacy canary absent from JSON/stderr, `(BF)` futures row excluded from all totals, `(BF)` non-zero fees/equity/non-BF/missing-one-ID fail closed, GST/CGST/SGST/IGST sum, raw fee breakdown sum equals canonical total |
| Atomic output | Created report mode `0600` under umask `022` and `000`; simulated replace/write failure leaves no target and no `.portfolio-*` temp; immutable receipt identical repeat is idempotent and different bytes fail closed without clobber |
| Ledger | Both chronological and reverse-chronological chains; equal-date presented rule; off-by-one-paisa balance chain fails `LEDGER_BALANCE_MISMATCH`; both debit+credit row rejected; blank debit/credit = 0; `Dr`/`Cr` suffix and plain signed balances; opening/closing identity mismatch; non-monotonic dates rejected; every `entry_kind` precedence and fall-through; alias conflict; client-code canary redacted; ledger never fills and allocation null |
| P&L | Equity token classification vs external; blank segment fails `UNSUPPORTED_SCHEMA`; unknown extra column rejected by default and ignored with explicit flag; alias conflict; negative P&L accepted; negative charges/turnover rejected; missing metric column -> null vs explicit `0.00` -> 0; privacy canary |
| Contract note | Exact key sets; bad schema/literals; invalid sha/date/ISIN/symbol/side/price/quantity; date_only/timestamp mismatch; non-equity labeled equity rejected; missing/extra keys; charges sum mismatch when complete, lower total when incomplete, scope must be `SESSION_TOTAL`; `allocation` non-null rejected |
| Reconciliation | Duplicate identical input files ignored; duplicate identical rows collapsed; conflicting duplicate trade ID in one file fails `RECONCILIATION_MISMATCH`; Tier 1/2/3 happy paths; Tier 2/3 ambiguity flags `AMBIGUOUS_MATCH` and not verified; one-to-one never same source type; one-paisa price/quantity/fee flags; quantity/share and fee component mismatch flags; mixed classification flag; missing SmartAPI fee null never 0; SmartAPI-only group `fees_available=false`; contract-note `SESSION_TOTAL` never compared per fill; session fee exact match vs one-paisa/nonzero mismatch; revision conflict excludes session; overlapping trades report deduped; contract note without comparable trades session never `RECONCILED`; unmatched reason factual; `INSUFFICIENT_SOURCES`; `RECONCILED` restriction; invariant walker; sentinel `ledger.json` unchanged |
| Cost calibration | Exact aggregate bps float and reduced fraction string; buy/sell side bps; per-session quantile interpolation; zero samples -> all metrics null; external diagnostic separated; reference deltas 20.13/34.06; `research_cost_defaults_changed=false`; `promotion="none"` |
| TradeBook capture | Pre-15:30 reject, 15:30 include, 23:59:58 include, 23:59:59 reject, cross-day reject, weekend reject, naive clock reject; row IST date mismatch and missing/time-only/naive `reported_at` reject with zero file; success writes `0600`, idempotent repeat equal bytes, conflicting bytes fail `IO_ERROR`; non-equity `EXTERNAL` and equity row classifications; fake client only `trades()` accessed; module offline CLI and `portfolio capture-tradebook-close` via monkeypatched client |
| Privacy/non-mutation | No client code/name/PAN/account/email canary in any report JSON or stderr; no path in errors; sentinel private `ledger.json` untouched by every importer and reconciliation; no URL-embedded credential literal; no `.github/workflows` or schedule changes |

## 9. Review clarifications (2027-01-01)

These clarifications make explicit rules already implied by §§2–6. They do not weaken any safety, non-equity, ownership, privacy, bounds or invariant rule.

1. **Thousands comma grammar.** `parse_paise_exact`, `parse_signed_paise_exact` and `parse_quantity_exact` accept optional thousands commas only in the integer part: Western grouping `[0-9]{1,3}(,[0-9]{3})+` or Indian grouping `[0-9]{1,2}(,[0-9]{2})+,[0-9]{3}`. Commas are never allowed in the fractional part, and malformed comma placement (for example `1,23`, `1,2.34`, `1,2345`, `12,34`, `,123`, `123,`, `1,,234`, `1,2`, `1,2.0`, `1.2,34` or `-1,23`) fails `MALFORMED_RESPONSE`. Comma-free digits behave unchanged; sign handling remains governed by the existing signed/unsigned rules applied before grouping validation.
2. **`Order Type` external tokens.** `classify_trade_row` tokenizes uppercase `Order Type` on non-alphanumeric runs. Any whole token in `{MIS, INTRADAY, NRML, MTF, BO, CO, CARRY, CARRYFORWARD}` (and the existing `FUTURE`, `FUTURES`, `OPTION`, `OPTIONS` derivative tokens matched as whole tokens) classifies the row `EXTERNAL` even when `Product` is blank or `CNC`. Matching is whole-token or full uppercase string only, so `LIMIT` and `MARKET` never match.
3. **Brought-forward `(BF)` identity.** Restating §4.1: a `(BF)`-suffixed row must have both `Order ID` and `Trade ID` empty, every fee zero and an `EXTERNAL` classification. `(BF)` with either ID present or both IDs present fails closed with `MALFORMED_RESPONSE`, and no trade, order or notional amount is produced.
4. **Exchange comparison in matched groups.** `_group_mismatch_flags` compares the normalized `exchange` token across group members and adds `EXCHANGE_MISMATCH` when non-empty exchanges differ. Raw `segment_or_product` strings are not compared directly across sources because source vocabularies differ (`CAPITAL` versus `CNC`); `classification` and `is_external` are already compared.
5. **`ledger_report` is not a fill source.** `ledger_report` remains in accepted inputs and `source_digests`, but it is excluded from the fill-bearing `source_type` set that decides `INSUFFICIENT_SOURCES`. Trades report alone and Trades report plus Ledger report both yield `INSUFFICIENT_SOURCES`; `ledger_report` never counts as a fill counterparty source.
6. **Multi-sheet discovery.** The multi-sheet XLSX Ledger and P&L importers try a subsequent sheet only when the current sheet lacks the required table header (a header-discovery failure). Once a sheet's header matches, any row, balance, unknown-column or alias-conflict validation error propagates immediately and fails closed; it never falls back to another sheet.
7. **Required non-empty fields and clock type.** Contract-note fills require non-empty `series_or_product` in `broker-contract-note-report@v1`; PR B must emit it (falling back to the `segment` label only when mapping series/product). SmartAPI `product_type` must be non-empty and a blank value fails closed with `MALFORMED_RESPONSE`. `tradebook_capture` rejects a non-`datetime` `clock()` return with `PortfolioError("INVALID_ARGUMENT", "clock must return a timezone-aware datetime")`.
8. **Contract-note fill bound.** `validate_contract_note_report` enforces `len(fills) <= 20_000`; `20_000` is accepted and `20_001` fails closed.
9. **Trades product alias and JSON classification consistency.** All present Trades `Product` alias columns (product/product type/delivery/trade type) are compared with the §3.1 stripped per-row equality rule and conflicting values fail `CONFLICTING_FIELD_ALIAS` (never first-column-wins, including blank versus non-blank). Every emitted Trades report JSON `trades` row and `orders` row always carries string `"product"` and `"order_type"` fields per §4.1. Reconciliation requires every input Trades report JSON `trades` row to have both `"product"` and `"order_type"` keys present with `type(value) is str`; a missing key or non-string value fails closed with `MALFORMED_RESPONSE` (missing keys are never defaulted to `""`). Explicitly empty strings `"product": ""` (no Product column or blank cell) and `"order_type": ""` (absent/blank `Order Type`) are valid required strings. An optional `"product_type"` key, if present, must be a string equal to `"product"`; a non-string or unequal value fails closed with `MALFORMED_RESPONSE`. Reconciliation validates every Trades report JSON row's `classification` against `classify_trade_row` computed from that row's `exchange`, `segment`, required `product` and required `order_type` fields, and rejects an inconsistent `is_external` boolean when present; any mismatch raises `MALFORMED_RESPONSE` with the fixed message `trade classification is inconsistent` rather than trusting the JSON label. This two-way strict equality closes genuine `Product=MIS`/`NRML`/`MTF`/`XX_UNKNOWN` round-trips as `EXTERNAL` and rejects forged rows with deleted `product`/`order_type` keys or tampered `classification`/`is_external`.
10. **Digest and cell-length hardening.** Immutable report writers validate the report `sha256` against `^[0-9a-f]{64}$` before constructing shortened `[:16]` filenames. CSV raw cell text is bounded at `4_096` characters like XLSX cells, rejecting `4_097` with `MALFORMED_RESPONSE` before row processing.
