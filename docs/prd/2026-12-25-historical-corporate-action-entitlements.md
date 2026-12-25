# Phase 2.5 historical corporate-action, entitlement and terminal-event evidence ledger

25 December 2026 IST · Status: planned (PRD only; no implementation yet)

Governing context: [delivery roadmap](../roadmap.md) Phase 2.5, [long-horizon swing research PRD](2026-12-15-long-horizon-swing-research-prd.md), [historical feasibility audit](../../research/rotation_challenger/HISTORICAL_DATA_FEASIBILITY_AUDIT_2026-12-21.md), released [Phase 2.3b notice recovery](2026-12-25-historical-membership-notice-recovery.md), and released [Phase 2.4 identity and succession ledger](2026-12-25-historical-security-identity-succession.md). Owner direction: complete Phase 2 without changing the baseline or adopting external references blindly; external videos/posts/blogs/websites are inspiration only and only equity-swing-relevant concepts may be considered.

## Decision and observable outcome

Phase 2.4 delivered deterministic identity/succession reconciliation, but the 2010–2026 backtest remains blocked by incomplete corporate-action entitlements, delistings/suspension/terminal proceeds, authoritative calendars and historical sector/industry series. A read-only probe of the retained official NSE annual corporate-action snapshots found **75 digest-valid snapshot files for 2013–2026** (`160,144` raw event rows, `30,354` distinct full-field events; `28,924` EQ events; `30,323` symbol/ISIN/ex-date/subject groups with `19` differing-series/term groups; `14` same-series term-conflict groups; zero non-null `caBroadcastDate` publication timestamps; zero delisting/suspension/terminal-proceeds subjects; ex-dates `2013-01-03..2026-12-30`; no 2012 snapshot in the data root). The existing provider adapter parses only split/bonus factors with a coarse regex, misses legitimate variants and can treat non-equity bonus instruments as equity factors; it does not admit dividend, rights, buyback, restructuring, delisting or terminal-proceeds accounting.

Build and verify a deterministic, read-only **historical corporate-action, entitlement and terminal-event evidence ledger** that:

1. Validates every retained annual NSE corporate-action snapshot file by filename SHA-256, year, schema, field types, dates and duplicate/conflict structure without modifying the data root.
2. Deduplicates identical events across snapshots while preserving all source snapshot references, and quarantines same-series term conflicts rather than choosing a snapshot.
3. Classifies every unique event into explicit evidence categories and admits only conflict-free, unambiguous NSE equity split/bonus **retrospective unit-factor evidence** with exact rational price factors and share multipliers; labels every row as retrospective snapshot evidence with `decision_time_proven=false`.
4. Preserves original subjects, dates, series, symbols, ISINs and source references for dividend/distribution, rights, buyback, meeting, restructuring and unsupported events while explicitly reporting that their entitlement/accounting is not admitted.
5. Scans all retained events for delisting/suspension/terminal markers and reports terminal proceeds as unavailable; never infers terminal value from last raw prices or silence in the snapshot.
6. Emits deterministic sanitized public artifacts and a gap report. This is evidence reconciliation only; no backtest, strategy, baseline, policy, data-acquisition, network or promotion change.

## Scope and preserved limits

In scope:

- New read-only research utility `research/rotation_challenger/historical_corporate_action_evidence.py` (explicit CLI; no network) with synthetic tests in `tests/historical_evaluation/test_historical_corporate_action_evidence.py`.
- Validation of retained `corporate-actions/source=nse/year=YYYY/<sha256>.json` snapshots in the data root (currently 75 files, 2013–2026), plus read-only gap reporting for pre-2013 actions and terminal/delisting coverage.
- Deterministic public artifacts under `research/rotation_challenger/`: `historical_corporate_action_evidence_2026-12-25.json`, `historical_corporate_action_evidence_2026-12-25.csv`, `historical_corporate_action_unit_factors_2026-12-25.csv`, `historical_corporate_action_gaps_2026-12-25.json`; update this PRD/roadmap/long-horizon PRD/findings ledger with real verification.
- One docs/implementation PR flow from `main` with the same governance as Phase 2.4.

Out of scope / unchanged:

- No broker/order/GTT/paper/live action, credentials, private account data, paid provider, network call, external recovery/download or data-root mutation.
- No legacy-cache ingestion, 2004–2012 action recovery, or publication-time reconstruction in this milestone; those remain explicit gaps for later bounded recovery.
- No changes to existing Phase 2.2/2.3a/2.3b/2.4 artifacts, membership/identity ledgers, baseline prices/costs, adjusted daily series, strategy/profile/policy, governance workflows or lockfiles.
- No admitted accounting/booking of cash dividends, distributions, rights, buybacks, merger/demerger/scheme terms, capital reductions or non-equity instruments; preserve them as evidence-only or unresolved categories.
- No fabricated delisting/suspension events or terminal proceeds; no using last raw close, missing archive dates or current status to infer terminal value.
- No authoritative calendar or sector/industry series reconciliation; those remain Phase 2.6.

## Required evidence contract

### 1. Inputs and validation

- Explicit CLI `build --data-root <root> --output-json <file> [--output-actions <file>] [--output-factors <file>] [--output-gaps <file>]`; outputs must be outside the data root and never overwrite inputs; read-only access, no network.
- Discover `corporate-actions/source=nse/year=YYYY/<sha256>.json`; require the action source directory and at least one year snapshot; reject symlinks, non-regular files, unknown files/directories, invalid year directories, missing/duplicate snapshot paths or unrecognised filenames. Require every file basename to be 64 lowercase hex matching the SHA-256 of its raw bytes, bounded file size/event count, UTF-8 JSON array.
- Each snapshot event must be an object with the exact allowed 14 keys: `bcEndDate`, `bcStartDate`, `caBroadcastDate`, `comp`, `exDate`, `faceVal`, `ind`, `isin`, `ndEndDate`, `ndStartDate`, `recDate`, `series`, `subject`, `symbol`. Required non-empty strings: `comp`, `exDate`, `series`, `subject`, `symbol`, with `symbol`/`series` validated by strict symbol/series patterns. `exDate` must parse as `%d-%b-%Y` and its year must equal the `year=YYYY` directory. Optional date fields `recDate`, `bcStartDate`, `bcEndDate`, `ndStartDate`, `ndEndDate` must be `-` or valid `%d-%b-%Y`. `faceVal` must be null or a finite positive decimal string when present. `isin` must be a valid ISIN pattern or `-`/blank, normalized to unavailable while retaining the original bytes/text; any other non-empty malformed ISIN fails closed. `caBroadcastDate` must be null (or a strictly validated ISO-8601 instant if future data supplies one) and counts are reported; current retained snapshots have zero publication timestamps.
- Collapse byte/field-identical events across all snapshot files into one canonical event with a deterministic `event_sha256` over canonical sorted-key JSON fields (original strings preserved); retain all contributing source snapshots via deterministic manifest indices. Report raw row count, canonical event count, per-year file/event counts and source manifest digests.
- Group canonical events by same-series key `(normalized_isin_or_missing, symbol, ex_date, series, subject)`. More than one distinct canonical event for one key is an explicit `CONFLICT_QUARANTINED` group: retain every variant with original field values and source snapshot references, assign deterministic conflict group id, and never select a winning snapshot. Multi-series groups sharing `(isin, symbol, ex_date, subject)` across different series are reported as `MULTI_SERIES_IDENTITY_GROUP` counts, not term conflicts.

### 2. Classification, unit factors and conflicts

- Equity scope is series `EQ` or `BE`. Other retained series (e.g. `GS`, `IV`, `RR`, `DR`, `H*`) remain in the action evidence CSV with category `NON_EQUITY_SERIES_OUT_OF_SCOPE`, source evidence and counts, and are excluded from unit-factor admission.
- For equity events, classify every canonical event deterministically:
  - **Equity split/sub-division:** parse strictly one unambiguous old/new face-value pair from supported `Face Value Split`/`Sub-Division` wording (including `From Rs X ... To Re/Rs Y` and `Face Value Split Rs X To Rs Y` variants), require finite positive values with new < old and no conflicting marker; price factor `new/old`, share multiplier `old/new`, exact reduced rational numerator/denominator strings. Require numeric `faceVal` equal to the parsed new face value; contradiction quarantines as `FACE_VALUE_CONTRADICTION`.
  - **Equity bonus:** parse strictly one unambiguous whole-number `bonus N:M` or `Bonus Issue N:M` ratio for common equity; price factor `M/(N+M)`, share multiplier `(N+M)/M`, exact reduced rationals; reject non-equity bonus variants (preference shares, debentures, NCRPS/bonds/units) and scheme-embedded bonus instruments as `UNSUPPORTED_NON_EQUITY_UNIT_ACTION`.
  - **Invalid/ambiguous unit-factor wording:** split/bonus-looking subjects with malformed, multiple, zero/negative, non-equity or unsupported terms are `INVALID_UNIT_FACTOR_TERMS`; consolidation/reverse split/capital reduction subjects are `UNSUPPORTED_CAPITAL_RECONSTRUCTION`.
  - **Conflict quarantine:** any event in a same-series conflict group is `CONFLICT_QUARANTINED` regardless of category and never appears in the admitted factor CSV.
  - **Admitted factor status:** only conflict-free, valid, consistent equity split/bonus events receive status `RETROSPECTIVE_UNIT_FACTOR_ADMITTED`, evidence label `RETROSPECTIVE_OFFICIAL_ACTION_SNAPSHOT`, `decision_time_proven=false`; no assertion of decision-time or publication-time proof.
- Non-factor equity categories (original subject/dates/fields preserved in the action CSV):
  - `CASH_DIVIDEND_OR_DISTRIBUTION` — evidence only (`ENTITLEMENT_NOT_ADMITTED_RETROSPECTIVE_ONLY`); no cash amount/withholding/ex-date accounting admission.
  - `RIGHTS_OFFER` — evidence only (`ENTITLEMENT_NOT_ADMITTED_TERMS_UNVERIFIED`).
  - `BUYBACK` — evidence only (`NO_MANDATORY_HOLDING_ENTITLEMENT`).
  - `RESTRUCTURING_SCHEME` (merger/demerger/amalgamation/scheme/arrangement) — `TERMS_AND_SUCCESSORS_UNRESOLVED`; no inferred successor or terms.
  - `CAPITAL_RECONSTRUCTION` (capital reduction/consolidation/unsupported capital change) — `UNSUPPORTED_TERMS`.
  - `MEETING_ONLY` (AGM/EGM/meeting/e-voting/postal ballot without dividend/other economic marker) — `NO_ECONOMIC_ENTITLEMENT`.
  - `TERMINAL_OR_SUSPENSION_EVENT` — any retained subject/company marker for delisting, suspension, struck off, winding up, liquidation or dissolution; `TERMINAL_PROCEEDS_UNAVAILABLE`, never fabricate proceeds.
  - `UNCLASSIFIED_ACTION` — `REQUIRES_REVIEW`; preserve original subject.
- All retained events are scanned for terminal/suspension markers using conservative whole-word patterns (avoid substring false positives). Report observed terminal event count, zero admitted terminal proceeds and explicit gap reasons `DELISTING_SUSPENSION_TERMINAL_EVIDENCE_UNAVAILABLE` and `LAST_PRICE_NOT_TERMINAL_PROCEEDS`.

### 3. Outputs, determinism and gaps

- Summary JSON schema `historical-corporate-action-evidence@v1` (sorted keys, ASCII, LF-terminated) contains: schema/version/precedence labels, input source manifest (snapshot index, year, SHA-256, bytes, raw/unique counts), total/per-year coverage, series/category/status counts, conflict group/variant counts, multi-series group count, admitted unit-factor counts, publication-timestamp counts, terminal-marker scan counts, missing-ISIN/face-value gaps, and artifact SHA-256 digests. All rows carry retrospective evidence labels and `decision_time_proven=false`; no wall-clock timestamps or absolute/private paths.
- Action CSV contains one sorted row per canonical event across all series with public fields: canonical event SHA-256, ex-date, symbol, original/normalized ISIN availability, series, company, original subject, category, status, conflict flags/group id/variant count, unit-factor kind/rational numerators/denominators when applicable, record/book-closure/next-date fields, face value and original availability, sorted contributing snapshot indices, evidence label and `decision_time_proven=false`. No raw full snapshot copies, source filesystem paths, credentials or private data.
- Unit-factor CSV contains only `RETROSPECTIVE_UNIT_FACTOR_ADMITTED` conflict-free equity split/bonus rows with canonical event SHA-256, ex-date, symbol, ISIN, series, company, original subject, factor kind, old/new face values or bonus ratio, exact reduced price-factor and share-multiplier numerator/denominator, record date, sorted source snapshot indices, label `RETROSPECTIVE_OFFICIAL_UNIT_FACTOR` and `decision_time_proven=false`.
- Gaps JSON schema `historical-corporate-action-gaps@v1` contains explicit gap reasons and counts: `UNAVAILABLE_PRE_2013_CORPORATE_ACTIONS`, `RETROSPECTIVE_ONLY_NO_PUBLICATION_TIMESTAMPS`, `ACTION_TERM_CONFLICT_GROUPS`, `ACTION_TERM_CONFLICT_VARIANTS`, `DELISTING_SUSPENSION_TERMINAL_EVIDENCE_UNAVAILABLE`, `LAST_PRICE_NOT_TERMINAL_PROCEEDS`, `CASH_DIVIDEND_ENTITLEMENT_NOT_ADMITTED`, `RIGHTS_ENTITLEMENT_NOT_ADMITTED`, `RESTRUCTURING_TERMS_AND_SUCCESSORS_UNRESOLVED`, `CAPITAL_RECONSTRUCTION_UNSUPPORTED`, `INVALID_UNIT_FACTOR_TERMS`, `UNSUPPORTED_NON_EQUITY_UNIT_ACTION`, `FACE_VALUE_CONTRADICTION`, `MISSING_ISIN`, `UNCLASSIFIED_ACTION_REQUIRES_REVIEW`, plus observed terminal events list/count and conflict-group details (keys, variants, source indices, differing fields) and pre-2013/series coverage notes.
- Deterministic repeated runs must be byte-identical; CLI stdout prints only sanitized status/counts; failures sanitized; output containment/overwrite/symlink protections use the established atomic 0644 helpers. Modes `0644`, LF endings, no CRLF/tabs/absolute paths/credentials.

## Tests-first and acceptance

- Tests-first synthetic RED/GREEN logs retained in private cache. Cover snapshot hash/tamper/symlink/unexpected-file/missing-year/invalid-key/type/date/ISIN failures, duplicate identical events, same-series conflict quarantine (including factor events), multi-series non-conflict groups, split/bonus valid variants, malformed/non-equity/capital-reconstruction rejection, face-value contradiction, every non-factor category and status, terminal/suspension marker scanning and no-proceeds gap, publication-timestamp null/non-null handling, missing-ISIN handling, deterministic sorted JSON/CSV/gaps, source-index manifest provenance, output containment/sanitized errors/input immutability.
- Local checks: focused tests; full `tests/historical_evaluation`; coordinator full `tests/portfolio`; repo-wide ruff format/check, vulture src/module, local Pyright (host Node + project Python), `git diff --check`, modes `0644`.
- Real read-only run on `/home/krunaldodiya/SwingTradingAIAssistantData`: record sanitized counts (snapshot files/raw rows/canonical events by year/series, category/status counts, conflicts/groups/quarantined variants, admitted factors, missing ISIN/face value, publication timestamps, terminal scan, gaps), repeat determinism, artifact sizes/hashes, runtime/RSS and no leaks/raw roster/snapshot dumps; update PRD/roadmap/long-horizon/findings ledger. No baseline/strategy/policy/backtest change.

## Delivery gates

- One code PR from `main`; coordinator docs/artifacts only; DeepSeek V4.1 `#max` writer implements tests-first code/tests; two fresh independent DeepSeek V4.1 `#max` reviewers (functional/domain and security/privacy/provenance) review the exact clean candidate; batch corrections; mark ready once after both `APPROVE`; single hosted Quality CI, exact-tree merge/main CI, private OCI verification, closeout. `#561` and G09 `#332` stay OPEN/`In Progress`; PR `#577` untouched; no closing keywords near `#561`.
- Preserve all existing data-root and Phase 2.2/2.3a/2.3b/2.4 artifacts; no baseline, strategy, policy, paper/live/broker, provider or workflow change.
