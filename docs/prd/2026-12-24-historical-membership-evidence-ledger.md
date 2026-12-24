# Phase 2.2 historical membership evidence ledger

24 December 2026 IST · Status: scoped implementation candidate

Governing context: [delivery roadmap](../roadmap.md) Phase 2.2–2.3, [long-horizon research PRD](2026-12-15-long-horizon-swing-research-prd.md), and the [historical data feasibility audit](../../research/rotation_challenger/HISTORICAL_DATA_FEASIBILITY_AUDIT_2026-12-21.md). Owner direction after Phase 1 closeout: start Phase 2.

## Decision and observable outcome

Build and verify a deterministic, read-only membership evidence ledger that classifies **every scored session** for both **Nifty 500** and **Nifty 200** against retained official and third-party evidence. The ledger may label a session `PROVEN_DECISION_TIME` only when admissible official evidence proves the printed index symbol membership by the session decision cutoff (15:30 IST). All other sessions remain explicitly retrospective, third-party-only or unknown. It must never promote a current snapshot, an assumed publication lag, a third-party roster or an incomplete notice chain into proof.

The immediate output is an exact, reproducible coverage verdict and gap inventory for the frozen 2015-01-01 through 2026-12-14 baseline session grid. This milestone does **not** acquire new external membership data, fill 2010–2014 rosters or change any strategy, policy, score or baseline; those recovery actions remain Phase 2.3 under a separate bounded evidence step.

## Scope and non-goals

In scope:

- Reusable research utility `research/rotation_challenger/historical_membership_ledger.py` with deterministic synthetic tests in `tests/historical_evaluation/test_historical_membership_ledger.py`.
- Validation of the committed membership notice ledger, retained official dated monthly reports, retained official archived/daily constituent captures, and retained third-party historical Nifty 200 snapshots.
- Per-session classification and machine-readable summary for `nifty500` and `nifty200` over an explicit ordered unique scored-session input.
- Sanitized real retained-evidence verification record and roadmap/long-horizon PRD progress update.

Out of scope and preserved unchanged:

- No external network requests, downloads, paid providers, browser/broker/account access, credentials or order/ledger writes.
- No changes to frozen 2015–2026 baseline inputs, prices, corporate-action/entitlement rules, calendars, sectors, strategy/profile/policy, portfolios, tests of existing code, or the static current-industry and exploratory labels.
- No security identity/succession, ISIN mapping or entitlement resolution beyond validating the bytes of official rosters; those belong to Phase 2.4–2.6.
- No claim that symbol membership equals ISIN membership through ticker changes; proof in this milestone is symbol-level index membership only.
- No 2010–2014 roster recovery or missing-month backfill in this PR; its exact remaining gaps are an output for Phase 2.3.

## Required evidence contract

### 1. Scored sessions

- `--sessions` supplies a CSV with a `session` column (or one ISO date per line) covering the requested scoring grid.
- Dates must be strict ISO calendar dates, strictly increasing, unique, nonempty and not after the ledger's explicit CLI `--as-of` date if supplied; no date fabrication or weekend normalization.
- Real verification uses the frozen baseline grid of **2,960 unique sessions** from 2015-01-01 through 2026-12-14 (including 2024-03-02 special session and excluding unadmitted 2020-07-13), extracted without modification from retained baseline evidence to a temporary input outside the data root.
- Output must report both indexes for every supplied session: exactly `2 × session_count` session-state rows. Missing/extra rows or silently skipped sessions fail the run.

### 2. Membership notice ledger

- Input default: `research/rotation_challenger/historical_membership_notices.csv` (exact header `index,published,effective,state_change,symbol,source,source_text_line`).
- Validate every row strictly: index in `{nifty200,nifty500}`; ISO `published` and `effective` dates with `published < effective`; valid uppercase symbol; state change in `{add,remove,cancel_add,cancel_remove}`; source is an official NiftyIndices press-release PDF URL (`https://(www.)?niftyindices.com/Press_Release/<file>.pdf`, matching existing admitted sources); text line numeric when present.
- Reject malformed rows, unknown columns/duplicate headers, nonfinite/malformed values and conflicting same-key revisions. Identical duplicate rows may be counted and deterministically collapsed only if they carry identical fields; same-day conflicting add/remove or cancel revisions must fail closed.
- Resolve notices for a `(index, symbol, effective, base_action)` key by latest `published` row; a later `cancel_*` cancels the base action. A cancellation without a matching base action is invalid. For a scored session/date, only resolved actions with `published < effective <= session date` may be applied; no publication-time assumption beyond the recorded date.
- The notice ledger is an input evidence index, not proof by itself. It can establish changes only inside an interval bounded by validated official rosters/checkpoints.

### 3. Official Nifty 500 roster evidence

Read only from explicit `--data-root` paths; never mutate the data root.

- **Monthly dated reports** (`universe_snapshots/official-nifty500-monthly/YYYY-MM.json` plus linked digest-named PDFs):
  - Validate receipt schema/month/source URL/hash fields and `pdf_sha256` file bytes.
  - Re-parse admitted PDFs with the installed `pdftotext -layout` parser (or a strict tested equivalent) and confirm report date belongs to the requested month, 495–510 unique valid symbols, 495–510 matching weights and 97–103% total weight. Wrapped-row PDFs recovered from earlier invalid receipts must also pass independent column-coordinate verification (same method as existing wrapped-report verification), not merely trust modified receipt fields.
  - A valid report proves the printed roster only on its `report_as_of` date **retrospectively**; publication timing is not proven, so it yields `OFFICIAL_RETROSPECTIVE_ONLY`, never `PROVEN_DECISION_TIME`.
  - Receipts whose status is `archive_without_nifty500_report`, `http_404` or equivalent absence are recorded as missing-month gaps, not failures. A claimed `full_dated_report` (or PDF-bearing wrapped report) with bad digest/schema/parse must fail the run closed.
- **Official constituent captures** (`universe_snapshots/official-nifty500-archive/2*.json` plus raw bytes, and official same-session `universe_snapshots/same-session-nifty500/*.json`):
  - For archived captures: verify body SHA-256, CDX SHA-1 digest, Memento timestamp agreement, bounded gzip/text decode, exact official NSE/NiftyIndices constituent CSV identity, full unique symbol/ISIN rows (495–510, valid ISIN/series) and timezone-aware `captured_at`.
  - For same-session snapshots: verify `same-session-nifty500-source@v1` schema, official NSE constituent URL, base64 CSV SHA-256, `session` and timezone-aware `retrieved_at`, and the same full unique symbol/ISIN roster checks.
  - Convert capture timestamps to IST. A capture at or before 15:30 IST on a scored session date proves that session directly (`SAME_SESSION_OFFICIAL_CAPTURE_BY_CUTOFF`). A capture at another time/date is first decision-visible from the first scored session strictly after its local capture date; after-close capture does not prove that same session.
  - Identical duplicate capture receipts may be collapsed only when content digest, roster and timestamp agree; conflicting/duplicate timestamps or malformed official captures fail closed.
- **Anchored notice-chain proof:** sort validated official captures by local capture time. For each consecutive pair (anchor A, checkpoint B):
  - A must be visible by the first scored session in the candidate interval; B is a later official roster used only to reconcile completeness.
  - Starting from A's captured symbol set, apply all resolved notices for Nifty 500 with `A.local_date < effective <= target session date` (and `published < effective`). Every applied action must actually change the set (no add of an existing member or remove of an absent member; no unresolved same-symbol/same-effective add/remove conflict). Compute the set at B's local date and require exact equality with B's captured symbol set.
  - If exact reconciliation succeeds, every scored session from A's first visible session through the session strictly before B's local date is `PROVEN_DECISION_TIME` with reason `OFFICIAL_ANCHOR_RECONCILED_NOTICE_CHAIN`, bounded by A and B digests. If reconciliation fails (missing/extra/unexplained changes, cancellations, malformed transitions), no session in that interval is promoted by the chain; keep whatever direct proof applies.
  - Intervals not bracketed by consecutive official captures are never promoted by extension; a later unmatched capture cannot prove an earlier gap.

### 4. Nifty 200 evidence and non-official snapshots

- Validate retained third-party snapshots (`universe_snapshots/point-in-time/*.json`, schema `nifty-point-in-time-universe@v1`): filename/effective dates, `effective_from <= effective_to`, timezone-aware retrieval, third-party source identity, exact 200 unique valid symbols. Overlapping conflicting snapshots fail closed.
- Third-party snapshots yield at most `THIRD_PARTY_ONLY` on sessions within their effective window; they are never official proof or a fallback anchor.
- Nifty 200 may use official notices only as change evidence; without a validated official opening anchor and reconciliation checkpoint, notice rows cannot prove membership. The official `nifty-universe-v3.json` window snapshot is not a decision-time single-session capture and is not admitted as proof; report it as excluded evidence if counted.
- Current/static snapshots (`nifty500-current.json`, `nifty-universe-v3.json`, `historical-nifty100-nifty500.json`) are never backdated to 2015–2026 sessions.

### 5. Classification and precedence

For each `(index, session)`, exactly one proof state applies, in this precedence:

1. `PROVEN_DECISION_TIME` — direct same-session official capture by 15:30 IST, or a reconciled anchored notice-chain interval.
2. `OFFICIAL_RETROSPECTIVE_ONLY` — valid official dated monthly report exactly on that session date, or a valid official capture on that session date after the decision cutoff; never 2010–2014 material.
3. `THIRD_PARTY_ONLY` — validated third-party snapshot effective window only.
4. `UNKNOWN` — no admissible basis.

Every classification carries a fixed reason code and evidence digest/count metadata. No default/silent fallback; no partial/doubtful evidence may be labeled proven. `all_sessions_proven` is true only when both indexes have every session in state 1.

### 6. CLI, output and security

- CLI accepts `--data-root`, `--notice-ledger`, `--sessions`, required `--output-json`, optional `--output-csv` and optional `--as-of`; no network or broker imports/calls.
- JSON output is deterministic, sorted-key, LF-terminated and schema-versioned (`historical-membership-ledger@v1`): input digests (notice ledger/sessions/evidence manifest), session range/count, per-index and per-year state counts, proven segments, missing monthly report months, official capture counts, excluded/unsupported evidence counts and `all_sessions_proven`. It must not contain absolute filesystem paths, private cache paths, raw constituent lists, current prices, credentials or wall-clock timestamps.
- Optional per-session CSV has one row per `(index, session)` with state, reason and evidence digest/segment identifiers only (no raw constituent symbols), deterministic order and trailing newline.
- Exit 0 only when all inputs validate and every requested session is classified; exit nonzero on malformed/tampered/contradictory evidence. Coverage gaps (`UNKNOWN`/retrospective/third-party) are data findings, not a successful-proof claim and not a crash. CLI stdout prints only sanitized counts/status; errors are sanitized.
- Read-only data-root access; output paths must be outside `--data-root` and may not overwrite any input.

## Tests-first and static acceptance

- Tests are synthetic-only and network-free/private-data-free; they must fail before production implementation and pass after (retain RED/GREEN logs in task cache).
- Focused tests cover: strict session input; notice parser schema/date/source/cancellation/duplicate/conflict/as-of/ordering; receipt and PDF digest/parse/wrapped-row validation; archived and same-session capture digest/gzip/CSV/ISIN/timestamp/boundary cases; 15:30 IST direct-proof boundaries; anchored chain exact match, each mismatch/unsafe-transition/cancellation/gap path, unmatched intervals and preceding-anchor extension refusal; monthly report retrospective-only and no current/third-party promotion; Nifty 200 third-party overlap/conflict/no-anchor; state precedence; deterministic JSON/CSV output; sanitized stdout/errors; input immutability; CLI exit behavior.
- Required local checks: focused tests; full `tests/historical_evaluation`; coordinator full `tests/portfolio` (and any existing affected readiness suite); repo-wide `ruff format --check .`, `ruff check --no-cache .`, `vulture src --min-confidence 80`, local `pyright` with host Node, `git diff --check`, modes `0644`.
- Real run on retained evidence (read-only, output in private cache): record digest, 2,960-session classification counts by index/year, proven segments (if any), exact gap reasons, and confirmation that real JSON/CSV is deterministic and contains no absolute paths/raw constituents. Update this PRD with a sanitized verification record after review/CI/OCI finalization.

## Delivery gates

- One code PR from main; coordinator writes docs only, DeepSeek V4.1 `#max` writer implements tests-first code. No closing keywords; do not close or reset #561 state.
- Two fresh independent DeepSeek V4.1 `#max` reviewers (functional/domain and security/privacy/provenance) review the exact clean candidate. Draft PR only (GitGuardian green; no heavy CI on draft). Batch findings into a bounded correction/re-review round where needed; mark ready once after both `APPROVE`.
- One hosted Quality CI on exact candidate; merge only if main unchanged; verify merge tree equals reviewed candidate; main CI exact-tree; private OCI publication/verification; post closeout and update roadmap/PRD. Phase 2.3 recovery must not begin in this PR.
