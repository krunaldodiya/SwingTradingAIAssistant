# Phase 2.3a official archived membership capture recovery

25 December 2026 IST · Status: scoped implementation candidate

Governing context: [delivery roadmap](../roadmap.md) Phase 2.3, [long-horizon research PRD](2026-12-15-long-horizon-swing-research-prd.md), [historical feasibility audit](../../research/rotation_challenger/HISTORICAL_DATA_FEASIBILITY_AUDIT_2026-12-21.md), and the released [Phase 2.2 membership evidence ledger](2026-12-24-historical-membership-evidence-ledger.md). Owner resumed Phase 2 on 25 December 2026.

## Decision and observable outcome

Phase 2.2 proved only 7 of 2,960 baseline sessions for Nifty 500 and 0 for Nifty 200 from retained evidence. Bounded public discovery found additional official Wayback constituent CSV captures missed by the earlier URL/port allowlist: Nifty 500 from 2010 onward, and Nifty 200 from 2017 onward.

Implement and verify:

1. A bounded, explicit, read-only official capture recovery utility for **Nifty 500** and **Nifty 200** official constituent CSV snapshots from allowed Nifty Indices/NSE origins via public Wayback CDX/replay, retaining raw bytes and verified receipts in a new data-root subtree without modifying existing Phase 2.2 directories.
2. Extension of the deterministic membership evidence ledger to admit those recovered captures for **both indexes** and to classify an explicit observed-session grid from **2011-06-22 through 2026-12-14**, including direct and anchored-chain proof per index, pre-open capture exclusion, effective-notice reflection and strict third-party-only limits.
3. Real retained recovery + ledger verification and a sanitized gap report showing how much membership proof improved and what remains for Phase 2.3b (pre-2015 announcements/effective-date notices and remaining 2015–2026 gaps).

This is roster/capture recovery, not a backtest or promotion. The 2015–2026 baseline, strategy/profile/policy, prices, actions, calendars, sectors, portfolio and broker behavior remain unchanged. No authoritative historical trading calendar is claimed; the real observed-session input is explicitly provisional. No paid provider is used.

## Scope and preserved limits

In scope:

- New `research/rotation_challenger/historical_membership_recovery.py` (network recovery only behind an explicit command; synthetic tests inject the transport; no network on import/ledger/tests).
- Extend `research/rotation_challenger/historical_membership_ledger.py` and `tests/historical_evaluation/test_historical_membership_ledger.py`; add `tests/historical_evaluation/test_historical_membership_recovery.py`; coordinator-owned docs/artifacts only.
- New data-root directory `universe_snapshots/official-membership-captures-v2/{nifty500,nifty200}/` with raw captures and receipts; existing `official-nifty500-archive` and other data-root files stay untouched.
- Sanitized summary artifacts under `research/rotation_challenger/` for the 25 December 2026 real verification.

Out of scope / unchanged:

- No change to existing Phase 2.2 capture directories, frozen baseline artifacts, strategy/profile/policy, prices, actions, calendars, sectors, paper/live/broker/orders or paid providers.
- No claim that 2010–2014 announcements/effective-date sequences are recovered yet; that is Phase 2.3b after this capture inventory is frozen. The 25 December 2026 scan uses retained observed Bhavcopy dates 2011-06-22..2014-12-31 plus the frozen 2,960-session 2015–2026 grid as a provisional observed-session input, not an authoritative exchange calendar; 2010 capture bytes are validated/retained but 2010 has no retained-root session grid here.
- No promotion of third-party/current/static snapshots, assumed lags, pre-open session captures or unreconciled intervals.

## Required recovery contract

### 1. Allowlisted official origins

Normalize candidate URLs to lower-case host, http/https only, drop default ports 80/443, strip no path segments, reject userinfo/query/fragment/other hosts, and compare against the exact index-specific official sources:

- **Nifty 500:** hosts `niftyindices.com`/`www.niftyindices.com`, path `/IndexConstituent/ind_nifty500list.csv`; hosts `nseindia.com`/`www.nseindia.com`/`archives.nseindia.com`/`nsearchives.nseindia.com`, paths `/content/indices/ind_cnx500list.csv` and `/content/indices/ind_nifty500list.csv`.
- **Nifty 200:** hosts `niftyindices.com`/`www.niftyindices.com`, path `/IndexConstituent/ind_nifty200list.csv`; hosts `nseindia.com`/`www.nseindia.com`/`archives.nseindia.com`/`nsearchives.nseindia.com`, path `/content/indices/ind_nifty200list.csv`.

### 2. Bounded CDX discovery and replay

- Explicit CLI command (e.g. `recover --data-root ... --index nifty500 --index nifty200 --as-of 2026-12-25 --output-json ...`) is the sole network opt-in; ledger/tests remain network-free. Use the existing approved NSE HTTP transport/User-Agent with strict request/body/timeout bounds, or an injectable equivalent for synthetic tests.
- For each allowed index-specific origin, query the public Wayback CDX API over a bounded date window (`2009-01-01` through explicit `--as-of`), HTTP 200 only, digest-collapsed, bounded row limit. Parse and validate row timestamp (14 digits UTC), original URL allowlist, base32 CDX SHA-1 digest and bounded columns; reject malformed rows or unexpected hosts/indexes. Deduplicate candidates across URL/port/scheme variants by capture timestamp + CDX digest, preferring a deterministic normalized official original.
- Skip candidates already retained in existing Phase 2.2 archive receipts or v2 receipts with matching capture timestamp + CDX digest (idempotent recovery; never overwrite/rewrite old captures). Bounds: max candidates/replays per run (e.g. 100 per index), max replay body 1 MB compressed/uncompressed, timeout, max total responses. No bulk crawling, no full-site mirroring, no credentials/cookies.
- For each candidate replay `https://web.archive.org/web/<stamp>id_/<official_locator>`: require HTTP 200, Memento-Datetime equal to capture stamp UTC, response bytes matching CDX SHA-1 base32 and SHA-256 receipt, bounded gzip decode when gzip magic is present, and validated official legacy/current CSV roster.
- Summaries are sanitized counts/dates/digests only; no raw constituents, absolute paths, cookies or credentials. Failed candidates are reported as sanitized counts/reasons, never stored as valid receipts. No data-root mutation before full validation; write receipt + raw bytes atomically under v2 only after validation; conflicts with an existing identical filename/different content fail closed.

### 3. v2 receipt and CSV contract

- Receipt schema `official-membership-capture@v1`, exact keys: `schema`, `index`, `original`, `archived_url`, `captured_at`, `cdx_sha1_base32`, `memento_datetime`, `body_sha256`, `raw_filename`, `official_constituents`. Validate index/path/schema, timezone-aware capture equality with Memento, 64-hex body hash, base32 digest, official allowlisted original/archive URL, raw file bounded/read-only, gzip bounded, and exact row count match.
- Roster parser accepts optional UTF-8 BOM, CRLF/LF, at most 4 leading blank/title rows before the exact header `Company Name,Industry,Symbol,Series,ISIN Code` (title may only be blank or one ASCII `Constituents list of ...` line naming the matching S&P CNX 500/CNX 500/NIFTY 500 or NIFTY 200 index alias), ignores trailing completely blank rows, and rejects interior blank/malformed rows, extra columns or unknown content.
- Require unique valid uppercase symbols and valid unique ISINs, nonempty company/industry, series in `{EQ,BE,RR}`, and index-specific roster size bounds: Nifty 500 495–510 rows; Nifty 200 195–210 rows (retained official captures contain 201 rows). No symbol/ISIN mutation, no current-list substitution.

### 4. Ledger extension and classification

- Keep the existing v1 Phase 2.2 artifact/contract untouched as historical evidence; the updated ledger schema is `historical-membership-ledger@v2` and adds v2 capture directories for both indexes while still validating legacy Phase 2.2 Nifty 500 captures and same-session Nifty 500 captures.
- Admit official captures at or after **2010-01-01** and classify explicit sessions from 2011-06-22 onward (v1 sessions/validation otherwise preserved). Pre-2015 dates are no longer dropped; 2010 capture bytes remain validated and may serve as an anchor only if exact chain/checkpoint reconciliation succeeds.
- Generalize direct/retrospective/anchored-chain proof per index (`nifty500`, `nifty200`), using that index's active notices and captures:
  - Direct proof only for proof-admissible same-session capture 09:15–15:30 IST reflecting all active notices effective that local date.
  - Pre-open session-date captures (<09:15) remain excluded/ambiguous; after-close and non-session captures can anchor/reconcile subsequent sessions.
  - Adjacent proof-admissible official captures per index are reconciled with that index's resolved notices (`anchor.local_date < effective <= checkpoint.local_date`), rejecting add-existing/remove-absent/same-symbol-effective conflicts and requiring exact checkpoint set equality. No partial/unmatched extension.
  - Monthly dated reports remain `OFFICIAL_RETROSPECTIVE_ONLY` on exact report date; third-party Nifty 200 snapshots remain `THIRD_PARTY_ONLY` only; static/current/excluded evidence never admitted.
- Output includes per-index/per-year state counts, proof segments, capture validation/exclusion counts, recovery-capture digests, monthly gaps, expected complete months and `all_sessions_proven`; deterministic sorted JSON/optional per-session CSV; no absolute paths, wall-clock timestamps, raw constituents or credentials. CLI exit semantics/sanitization and data-root immutability preserved.

## Tests-first and acceptance

- Tests-first RED/GREEN logs retained in private cache. Synthetic tests only for recovery (fake transport/CDX/replay rows; no network/private data): host/port/scheme allowlist and lookalikes; bounds/malformed CDX; dedupe/idempotence including existing old captures; replay Memento/digest/body/gzip/status failures; legacy preamble/trailing blanks/CRLF/BOM/title/size/duplicate/ISIN/series rejection; atomic write/conflict; sanitized summary; recovery leaves non-target dirs untouched.
- Ledger tests cover v2 receipt validation/index mismatch, both-index direct and chain proof, notices/cancellations per index, pre-open exclusion both indexes, pre-2015 capture/session admission, monthly/third-party/static precedence, output/CLI determinism and sanitization; existing 172 tests remain valid (updated only for v2 schema/expanded scope without weakening).
- Local checks: focused recovery + ledger tests, full `tests/historical_evaluation`, coordinator full `tests/portfolio`, repo-wide ruff format/check, vulture, pyright (host Node), diff check, modes 0644.
- Real verification (coordinator): run bounded recovery once against retained data root (new v2 subtree only), then run ledger read-only twice on the provisional 2011-06-22..2026-12-14 observed-session grid plus frozen baseline; verify deterministic identical output, digest/segment/count consistency, zero private/absolute paths and record sanitized summary JSON/MD in PRD/roadmap. Report exact recovered/validated count, proof counts by index/year and remaining Phase 2.3b gaps; no backtest or promotion.

## Delivery gates

- One code PR from main; coordinator docs only; DeepSeek V4.1 `#max` writer; two fresh independent DeepSeek V4.1 `#max` reviewers (functional/domain and security/privacy/provenance) exact clean candidate; draft PR with GitGuardian green; batch findings into one correction round where needed; mark ready once after both `APPROVE`; single hosted Quality CI, exact-tree merge/main CI, private OCI verification, closeouts. #561 stays OPEN / `In Progress`; no closing keywords near it.
