# Phase 2.3b official membership notice recovery

25 December 2026 IST · Status: scoped implementation candidate

Governing context: [delivery roadmap](../roadmap.md) Phase 2.3, [long-horizon research PRD](2026-12-15-long-horizon-swing-research-prd.md), [historical feasibility audit](../../research/rotation_challenger/HISTORICAL_DATA_FEASIBILITY_AUDIT_2026-12-21.md), and the released [Phase 2.3a capture recovery](2026-12-25-historical-membership-capture-recovery.md). Owner directed completion of Phase 2 on 25 December 2026.

## Decision and observable outcome

Phase 2.3a recovered official constituent snapshots and extended the membership evidence ledger through the provisional observed grid from 2011-06-22, but it left only 9 Nifty 500 decision-time-proven sessions, 80 missing complete monthly-report months, and no recovered pre-2015 notice transitions. The official NiftyIndices press-release index is publicly accessible and exposes a complete dated list of official releases back to 1998, including the 2010–2014 index-change notices and later event/review notices absent from the retained 31-PDF notice ledger.

Implement and verify a bounded official notice recovery and extraction utility that:

1. Discovers official press-release entries from the public NiftyIndices press-release page, filters them to an explicit bounded date range, downloads validated official PDF releases into a new data-root subtree with digest-bound receipts, and never modifies existing capture/notice evidence.
2. Deterministically extracts Nifty 500/CNX 500 and Nifty 200/CNX 200 membership-change notices (adds, removals, revised/cancelled actions, effective dates and symbols where stated or uniquely resolved from official retained rosters) from the retained PDFs with fail-closed parsing.
3. Produces (a) a recovered pre-2015 extraction artifact preserving recovered 2010–2014 announcement/effective-date evidence for Phase 2.4 identity reconciliation, and (b) a combined notice ledger adding complete recovered 2015–2026 notices to the existing ledger without altering the existing CSV.
4. Verifies the real corpus and reruns the read-only membership ledger to measure proof/coverage changes, report unresolved pre-2015 identity/succession gaps and remaining membership gaps, and make no strategy, baseline, policy or promotion change.

This is evidence recovery only. It does not run a backtest, fabricate symbols/dates, admit current/static rosters, or use paid providers.

## Scope and preserved limits

In scope:

- New `research/rotation_challenger/historical_membership_notice_recovery.py` (explicit network opt-in CLI only; tests inject transport/text extraction).
- New `tests/historical_evaluation/test_historical_membership_notice_recovery.py`.
- New data-root subtree `universe_snapshots/official-membership-notices-v1/` for retained official release PDFs and receipts. All existing Phase 2.2/2.3a data-root directories remain untouched.
- Generated public evidence artifacts under `research/rotation_challenger/`: combined notice ledger, pre-2015 extraction CSV, and sanitized recovery summary JSON.
- Coordinator updates to this PRD, roadmap, long-horizon revision history, and a sanitized post-recovery ledger summary JSON.
- Read-only `historical_membership_ledger.py` invocation with the combined notice ledger; no required ledger schema change unless an observed validation issue requires a tests-first correction.

Out of scope / unchanged:

- No change to existing `historical_membership_notices.csv`, existing Phase 2.2/2.3a artifacts, capture directories, frozen strategy/baseline/prices/actions/calendars/sectors, portfolio/paper/live/broker paths, workflows, lockfiles, dependencies or paid providers.
- No claim that pre-2015 company-name/symbol identities, renames or successors are resolved in this milestone; unresolved pre-2015 rows are preserved in the pre-2015 extraction artifact and explicitly counted, not silently mutated or admitted as symbol proof.
- No claim that recovered notice release dates prove publication time before the effective date beyond the official press-release date printed/listed by NiftyIndices; notice proof remains bounded by the ledger's official capture anchors/checkpoints.
- No investment conclusion, ranking change or profile promotion.

## Required recovery contract

### 1. Official discovery and bounds

- The explicit network CLI command is `recover` on `historical_membership_notice_recovery`; import, ledger and tests are network-free. Use the existing approved HTTP transport with explicit `User-Agent`, no credentials/cookies, strict timeout (30 s), response byte bounds and total request bounds.
- Fetch only `https://www.niftyindices.com/press-release` (HTTPS, exact host/path, no query/fragment/userinfo, bounded HTML size e.g. 8 MB). Parse each press-item date/title/link entry with an HTML parser, not fragile regex over arbitrary remote text.
- Validate entry dates (`Mon D, YYYY` as displayed, converted to ISO date), require at least one entry, reject malformed duplicate/conflicting entries, and accept only links resolving to `https://www.niftyindices.com/Press_Release/<safe-filename>.pdf` (`.pdf` suffix, no query/fragment/userinfo/encoded traversal, allowlisted filename characters). Skip non-PDF links deterministically and count them.
- CLI accepts required `--data-root`, `--as-of` and `--output-json`; optional `--from-date` (default `2010-01-01`), `--to-date` (default `--as-of`), `--max-downloads` (positive bounded batch, default e.g. 200), `--output-ledger`, `--output-pre2015`, and an explicit `--user-agent`/transport injection only for tests. Reject `from > to`, future dates beyond `--as-of`, output inside data root or overwriting inputs.
- Select releases with `from-date <= published <= to-date` (and never after `--as-of`). Entries already retained with valid receipt/raw are skipped idempotently; at most `max-downloads` missing PDFs are fetched per run. Output must report counts: selected, already retained, fetched, remaining, failed by sanitized reason.

### 2. Retained release PDFs and receipts

- For each selected release, fetch the exact official HTTPS PDF URL; require HTTP 200, final/request URL equal to the official URL, `%PDF-` file signature, nonempty bounded body (max e.g. 4 MB), and SHA-256. Non-PDF/error responses (e.g., current official 404 HTML pages) are failures with sanitized reason counters, never stored as valid releases and never aborting unrelated valid releases; if a parsed target-index notice later depends on a failed release, the summary reports the gap explicitly.
- Store raw bytes as `<body_sha256>.pdf` and a deterministic receipt JSON in the new subtree (e.g., `raw/` and `receipts/`), exclusively/atomically. Receipt schema `official-membership-notice-release@v1` with exact keys: `schema`, `published`, `source_url`, `body_sha256`, `byte_count`, `raw_filename` (and optional deterministic provenance keys if required). Validate digest/byte count/published date/URL/schema/raw file on every run; never overwrite a conflicting receipt/raw; refuse symlinks/directories escaping the new subtree; no absolute paths in outputs.
- No other data-root path is read for membership captures except read-only official roster lookup for symbol resolution (§4). Never mutate existing data.

### 3. PDF text extraction and target notice parsing

- Extract text with the installed `pdftotext -layout` (bounded timeout/output; UTF-8) from retained PDFs. A PDF with unavailable/empty text is reported as `TEXT_UNAVAILABLE` and cannot supply proof rows. Tests may inject deterministic text extraction; production uses the installed tool.
- Recognize target index aliases case-insensitively: Nifty 500 = `S&P CNX 500`, `CNX 500`, `NIFTY 500` (with optional `Index`); Nifty 200 = `S&P CNX 200`, `CNX 200`, `NIFTY 200` (with optional `Index`). Reject/ignore other indices including `CNX 500 Shariah`, `CNX 500 Equal Weight`, etc.
- Parse both (a) numbered/lettered target-index sections in multi-index releases and (b) single-target-index prose notices that have no separate index heading. Page breaks, repeated report headers/footers and `(PTO)` markers must not drop or split an active section. Do not parse methodology/licensing/screening/launch prose as membership changes.
- Detect inclusion/exclusion tables and row variants: singular/plural company/security phrasing, rows with company name only or company name + symbol, optional per-row `Effective Date` column, two dates in one release, and company names wrapped across lines. Skip table headers (`Sr. No.`, `Company Name`, `Symbol`, `Effective Date`) and page footers. Extract a valid uppercase symbol when the table states it; never infer from a title or current list.
- Effective date: use row-level date where stated; otherwise the release's explicit effective date (`effective from/on`, `w.e.f.`, `become effective`), including month-name dates. Require a real ISO effective date with `published < effective`; fail closed on missing/unparseable/ambiguous effective dates for target rows.
- Revision/cancellation handling: when a release explicitly references/revises an earlier release's effective date or cancels an action (e.g., 7 Nov 2013 changes rescheduled by 13 Nov 2013; later cancellation releases), emit cancellation rows (`cancel_add`/`cancel_remove`) for the earlier affected actions at the original effective date, published on the revision date, plus revised actions at their new effective date. Preserve existing notice-ledger cancellation semantics.
- Any release containing a target index change heading/table that cannot be parsed completely (malformed/ambiguous row/date/symbol section) is recorded as a parse failure with sanitized reason counts; never emit partial target rows from a failed section.

### 4. Symbol resolution and generated artifacts

- Symbol is required for standard notice-ledger rows. If a target row has no printed symbol (common in 2010–2011 releases), resolve only by a unique deterministic normalized company-name match against official retained roster captures (read-only, index-appropriate; no current/static/later-only substitution) or against another official retained notice row with the same normalized company name and an explicit symbol from the same effective transition. Ambiguity or no match → `UNRESOLVED_SYMBOL`; the row is preserved only in the pre-2015 extraction artifact with `symbol` blank, never guessed.
- `--output-ledger` (also copied to committed combined ledger): exact existing schema `index,published,effective,state_change,symbol,source,source_text_line` with existing ledger validation constraints. Combine the unchanged existing ledger rows with complete recovered **2015-01-01..to-date** rows; identical duplicates collapse deterministically; conflicts fail closed; sort deterministically; no partial/uncertain 2015+ release may be included as proof. Do not alter existing CSV bytes.
- `--output-pre2015`: separate extraction CSV for recovered **2010–2014** target rows with `index,published,effective,state_change,symbol,company_name,source,source_text_line,resolution` (symbol may be blank only with `UNRESOLVED_SYMBOL`), deterministic order, suitable for Phase 2.4 identity/succession reconciliation. Public official notice rows are permitted; never include full raw constituent lists.
- Sanitized recovery summary JSON: schema/version, input page/selection digest, selected/retained/fetched/remaining/failed counts, per-year/per-index target release counts, parsed change-row counts, resolved/unresolved symbol counts, parse/text failures by reason/year, generated artifact digests, and explicit `pre2015_proof_complete`/`2015_plus_complete` flags. No absolute paths, raw PDF bytes, raw constituent lists, credentials, or wall-clock timestamps. Deterministic repeated runs must be byte-identical when corpus/inputs unchanged.
- CLI stdout prints only sanitized counts/status; errors sanitized; output containment enforced. `recover` is the only network-capable code path. Read-only behavior for ledger/artifacts otherwise.

## Tests-first and acceptance

- Tests-first RED/GREEN logs retained under the private cache; synthetic tests only, no network/private data. Cover: discovery HTML valid/malformed/duplicates/non-PDF links/URL lookalikes/date bounds/as-of; max-download batching/idempotent skip/remaining; PDF magic/size/status/digest/conflict/atomic write/symlink containment; parser target aliases/multi-index sections/prose-only/page breaks/wrapped names/optional symbols/row dates/multiple dates/revision cancellation/cancellation rows/malformed row fail-closed/non-change prose ignored; unique name resolution/ambiguity/no-match; generated ledger exact schema/dedupe/conflict/determinism; pre-2015 extraction artifact; sanitized summary/CLI output/exit behavior; old data-root bytes untouched.
- Local checks: focused new tests; full `tests/historical_evaluation`; coordinator full `tests/portfolio`; repo-wide ruff format/check, vulture, pyright (host Node), `git diff --check`, modes `0644`.
- Real recovery (coordinator): fetch the bounded official releases for 2010-01-01..2026-12-14 in idempotent batches until remaining=0, parse all retained PDFs, copy generated public artifacts, rerun ledger v2 twice with the combined ledger on the 3,836-session grid, record deterministic hashes/counts/coverage deltas, unresolved pre-2015 identity gaps, remaining monthly/capture gaps and failures; no claim of all-session proof unless true.

## Delivery gates

- One code PR from main; coordinator docs/artifacts only; DeepSeek V4.1 `#max` writer implements tests-first code/tests; two fresh independent DeepSeek V4.1 `#max` reviewers (functional/domain and security/privacy/provenance) review exact clean candidate. Draft PR with GitGuardian green; batch findings into one correction round where needed; mark ready once after both `APPROVE`; single hosted Quality CI, exact-tree merge/main CI, private OCI verification, closeouts. Issue #561 stays OPEN / `In Progress`; retained PR #577 untouched; no closing keywords near #561.
