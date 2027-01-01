# Free-source coverage and feasibility closeout for #636

Date: 2027-01-01 IST
Status: **scoped documentation PRD with 2027-01-01 closeout addendum**;
governed by issue
[#636](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/636)
(Milestone A). The original local-only rule was satisfied until PR #666 merged
on 2027-01-01. The closeout addendum in §5 supersedes the original keep-open,
no-network and local-only wording while keeping strategy tests, backtests,
live/default changes, broker access, paid data, scheduler/service changes and
prospective-history claims prohibited.

Governing context:
[Beyond-16% CAGR roadmap PRD](2026-12-29-beyond-16pct-cagr-roadmap-prd.md#3-milestone-a-636--orthogonal-free-data-layer),
[Astra remediation PRD §3.4 DELIVERY-01](2026-12-29-astra-review-remediation-prd.md#delivery-01--dated-nse-delivery-percentage-surprise),
[G03 source admission Plan](../plans/68-g03-source-and-criteria-admission.md),
and the [mandatory agent instructions](../mandatory-agent-instructions.md).

## 1. Problem and existing-tool inventory

Existing merged components already implement the daily collector slice:

- `src/swing_trading_ai_assistant/market_data/orthogonal_evidence.py`: pure
  fail-closed parsers, receipt/record types, immutable content-addressed raw
  blobs (`raw/sha256=<digest>`) and provenance manifests under
  `manifests/<source>/<session>/<vintage>.json`.
- `src/swing_trading_ai_assistant/market_data/orthogonal_collectors.py`: the
  eight free-source adapters (`nse-sec-bhavdata-full`, `nse-mto-delivery`,
  `nse-announcements`, `nse-board-meetings`, `nse-india-vix`,
  `usd-inr-reference`, `brent-crude`, `nse-fii-dii-flows`), causal post-fetch
  clocks, cutoff/first-usable receipts, per-session coverage snapshots
  (`manifests/orthogonal-daily-coverage/<session>/SNAPSHOT.json` or a
  digest-suffixed snapshot slot), and non-dry-run persistence.
- `src/swing_trading_ai_assistant/market_data/public_coverage.py` is unrelated
  stored-candlestick coverage; it is not a free-source coverage report.

The practical gap is the cross-session, offline, reproducible coverage and
feasibility report required before any strategy pre-registration:
no command verifies retained orthogonal manifests/raw blobs, aggregates counts,
missing days, vintages, latencies and cutoff/first-usable status across all
eight inputs, distinguishes persisted artifacts from public issue receipts, or
records archive-depth/FRED limitations in one dated report. There is also no
committed dated report on `main`.

## 2. Frozen scope and evidence boundary

Add only an offline report reader/generator with sanitized fixtures and one
dated report for this repository state:

1. Read an explicit orthogonal storage root without network access, writes to
   that root, credentials, broker calls, or private account data.
2. Verify every discovered coverage manifest and referenced collected-source
   artifact: regular non-symlink files and directories along every referenced
   path component under root (including `raw/`), relative paths only, raw SHA-256
   matches, manifest schema/source/session/status/vintage match, and receipt
   invariants. Source URLs must match the strict canonical per-source/session
   allowlist from the collector code. Receipts must carry an explicit matching
   session and explicit collection timings (request start, response completion,
   observation, and collected first-usable) before constructor defaults could
   fill them. Artifact paths must follow writer layout, including digest-suffixed
   snapshot directories tied to the payload digest; receipt `byte_length` must
   equal the stored blob byte count; source manifest `fetched_at_ist` cannot be
   later than the receipt's claimed collection/use time (earlier immutable blob
   reuse remains valid); coverage snapshot observation must equal its latest
   included receipt observation. Corruption or malformed evidence fails closed
   with a sanitized error code.
3. Emit a deterministic JSON report (and deterministic Markdown rendering) that
   covers all eight sources even when a source has no receipt. The storage-root
   path is represented only by a caller-supplied safe label. Report JSON and
   Markdown must not echo arbitrary private paths or credential-bearing URLs
   from untrusted receipt or published-summary fields.
4. Accept an optional sanitized published-receipt summary input for facts
   published in GitHub issue comments, explicitly labelled
   `PUBLIC_ISSUE_COMMENT_SUMMARY_NOT_HASH_VERIFIED` and kept separate from
   hash-verified persisted coverage. Issue provenance links must use canonical
   public repository issue/comment URLs; notes and read-only descriptions must be
   safe public text without private paths or arbitrary URLs.
5. Report these per-source fields: status counts, row/byte totals, latest
   receipt, missing-day sessions/list, schema/error reason counts, flags,
   provisional/final/snapshot/unknown vintage counts, request-to-response
   latency where timestamps exist, first-usable times, stored cut-off eligibility
   counts, and timing-only eligibility at a report-supplied cutoff.
6. Record per-session coverage and session gaps only from observed receipt
   dates. Do not infer missing exchange sessions from weekdays without an
   official session calendar; state that gap analysis requires that calendar.
   Keep the latest-inventory view separate from the as-of vintage at the
   report-supplied cutoff; a later retry cannot overwrite an earlier receipt for
   cutoff evaluation and no later observation may leak back into an earlier
   cutoff. A delivery pair is usable under stored cutoffs only when both sources
   share one non-null stored cutoff, and the top-level and detail readiness gates
   must use the same usable delivery-pair count. Record the requested cutoff
   explicitly apart from each receipt's stored cutoff.
7. Record feasibility for each source separately: official free source role,
   archive-depth evidence or `UNKNOWN_NOT_PROBED`, prospective-only limits for
   snapshot APIs, NSE terms/no-bypass boundary, and FRED latest-vintage revision
   limits (FRED CSV exports do not provide ALFRED real-time vintage history;
   `source_published_at` is absent unless the CSV explicitly carries it). Public
   FRED records show only missing observation dates; they provide no evidence of
   when or whether a later publication occurred.
8. Separate **engineering readiness** (collector/persistence/report verified
   offline) from **data readiness** (`DELIVERY-01` gate not met until persisted
   prospective coverage reaches at least 95% usable candidate-day coverage in
   each half and at least 100 matched evenings per half). Public issue comments
   are context, not persisted coverage proof. Historical delivery backtests
   remain blocked while official archive depth is unknown/unprobed.
9. ~~Keep #636 open.~~ Superseded by the 2027-01-01 closeout addendum (§5):
   #636 closes on merged PR once hosted CI and independent functional and
   security/privacy/provenance reviews pass. Do not create a strategy test,
   backtest, capture run, service or scheduler change, provider adoption, paid
   account, or network bypass. `DELIVERY-01` remains `false`/`NOT_MET` and
   prospective multi-session accumulation remains tracked on #654 and #638.
10. ~~Commit locally only; no push or PR while #666 integration and independent
    review remain pending.~~ Superseded by the 2027-01-01 closeout addendum
    (§5): the prior local-only rule was satisfied until PR #666 merged on
    2027-01-01. This handoff still makes local-only commits; pushing, opening a
    PR, or merging remains the coordinator's gated action after independent
    review.

## 3. Planned files and acceptance checks

- New PRD (this document) committed first.
- New offline module
  `src/swing_trading_ai_assistant/market_data/orthogonal_coverage.py` with a
  small CLI (`python -m ...` or module `main`); `verify` and `coverage` modes
  perform no network calls; network access occurs only under explicit
  `probe --allow-network` opt-in.
- Sanitized tests under `tests/market_data/test_orthogonal_coverage.py` using
  synthetic bundles only: happy path all eight sources, missing root/empty
  store, partial bundle/missing source receipt, missing-day/unavailable and
  malformed receipts, vintage counts, cutoff boundary (`==` eligible, `+1µs`
  ineligible), stored cutoff distinction and common stored cutoff for delivery
  pairs, latest inventory vs as-of vintage at requested cutoff without
  lookahead, top-level/detail gate parity, duplicate/digest-suffixed coverage
  snapshots with writer-semantics suffix binding, tampered raw blob/manifest/
  artifact path/symlink-parent/byte-length/fetched-time/snapshot-observation
  fail-closed, explicit receipt session/timing validation, canonical source and
  public issue URL allowlists with safe JSON/Markdown output, deterministic
  output and CLI error codes.
- Dated sanitized report artifacts under `research/rotation_challenger/`:
  reproducible JSON and Markdown report plus the sanitized public-receipt summary
  input with GitHub comment provenance links.
- Runtime identity manifest updated only if the new module is bound there;
  existing collector/evidence bytes and manifests remain unchanged.
- Validation: pinned Python 3.11 focused tests, `ruff format --check`, `ruff
  check`, strict `pyright` for `src`, `git diff --check`, and a sanitized/private
  path scan of the diff.

## 4. Adversarial matrix and fail-closed dispositions

| Case | Required disposition |
|---|---|
| Evidence root missing/empty | Report zero persisted sessions/manifests, all eight source rows present, delivery gate not met; no fabricated evidence. |
| Tampered raw blob, manifest digest/source/session/status mismatch, symlink or path escape | Fail closed with a sanitized error code and nonzero CLI exit; never emit partial trusted coverage. |
| Partial bundle omits a source | Include the omitted source as missing receipt for that session; do not infer zero rows or collected status. |
| Non-collected receipt (`UNAVAILABLE`, `MALFORMED`, `BLOCKED_UPSTREAM`) | Preserve explicit status/reason/missing-day flag, `first_usable_at_ist=None`, not usable; persist counts in report. |
| Stored decision cutoff absent | Report cutoff eligibility `unevaluated`; do not claim decision usability from collection alone. |
| Partial delivery snapshots with different stored cutoffs | A stored-decision delivery pair is usable only when both receipts share one non-null stored cutoff and both are eligible at it. |
| Report cutoff supplied | Compute timing-only first-usable `<=` cutoff from the as-of vintage visible at that cutoff; record the requested cutoff explicitly and stored receipt cutoffs separately. |
| Later retry after earlier success | Preserve latest inventory separately; cutoff evaluation at the earlier time keeps the earlier success and does not look ahead to the retry. |
| Top-level and detail gates | Use the same usable delivery-pair count; many single-source sessions with no usable pairs remain insufficient. |
| Public issue comment summary mixed with persisted store | Keep separate evidence bases; only persisted verified receipts can satisfy the persisted coverage gate. |
| Archive depth has no probe evidence | Mark `UNKNOWN_NOT_PROBED`; block historical backtest claim and state prospective-only. |
| FRED missing observation date/vintage | State that public records show only missing dates with no evidence of later publication; state latest-vintage revision limitation and missing real-time vintage history. |
| Private path, account data, credentials, raw licensed payload | Never read or emit; fixtures are synthetic and public summary contains only already-public receipt fields with canonical public links and safe public text. |

## 5. Closeout addendum (2027-01-01)

PR #666 merged on 2027-01-01 (`origin/main` `5e2d8156`), so the original
local-only hold in §2 rules 9–10 is satisfied and superseded by this addendum.
This addendum freezes the remaining #636 closeout scope before any code change
or new live probe, and records the truthful status/disposition:

- **Issue #636 disposition on merged PR:** close #636 when this PR merges. The
  three issue #636 acceptance criteria (immutable dated content-addressed
  read-only collector artifacts outside Git with provenance/IST/missing-day
  flags; zero private account data or paid API spending with sanitized hosted
  CI fixtures; coverage and feasibility report updated and reviewed before any
  strategy test pre-registration) and roadmap §3 Milestone A criteria
  (delivery-% depth probe reporting actual free historical coverage before any
  backtest claim; each source has source/terms notes and an actual local
  coverage report or explicit `DEFERRED_DATA_GAP` / prospective-only status;
  as-of tests prove no future vintage leak and duplicate collection is
  idempotent; updated sanitized coverage/feasibility report committed; no
  strategy test pre-registered) are met by this PR once hosted CI and
  independent functional and security/privacy/provenance reviews pass.
- **Strategy and `DELIVERY-01` remain blocked:** strategy pre-registration stays
  strictly `false`, `data_ready=false`, and the `DELIVERY-01` gate stays
  `NOT_MET` with `INSUFFICIENT_PROSPECTIVE_HISTORY` because persisted verified
  prospective coverage has `0` sessions on this machine (the earlier
  2026-12-29 public issue receipts were non-persisted dry-runs). `DELIVERY-01`
  and prospective multi-session accumulation remain tracked on open issues #654
  and #638 as an external time/evidence gate and are NOT claimed complete by
  #636 closure.
- **Frozen scope for this closeout:** (a) a bounded read-only official
  archive-depth probe with offline unit tests; (b) `verify` and `as_of`
  capabilities on `orthogonal_coverage.py` keeping the existing report
  interface/tests working; (c) integration of the sanitized probe receipt into
  the coverage/feasibility report so measured archive findings replace
  `UNKNOWN_NOT_PROBED`; (d) source/terms notes for all eight sources (official
  public NSE/FRED documentation/terms/product URLs only); (e) idempotency and
  as-of non-leakage tests; (f) runtime identity manifest synchronization for the
  changed coverage module; and (g) local-only commits for this handoff. No
  strategy/backtest, broker access, paid API, scheduler/service, credentials,
  private paths, raw response bodies, or network bypass is permitted.
- **Frozen probe sample plan (21 network requests total; hard cap 24):**
  - `nse-sec-bhavdata-full`: sessions `2015-07-01`, `2018-01-02`,
    `2019-06-03`, `2019-09-02`, `2019-10-01`, `2019-11-01`, `2019-12-02`,
    `2020-03-02`, `2026-12-29` (9 requests).
  - `nse-mto-delivery`: sessions `2015-01-05`, `2015-07-01`, `2018-01-02`,
    `2020-03-02`, `2026-12-29` (5 requests).
  - `nse-india-vix`: sessions `2015-07-01`, `2020-03-02`, `2026-12-29`
    (3 requests).
  - `usd-inr-reference`: windows `2015-01-01..2015-01-16` and
    `2026-12-20..2026-12-31` (2 requests).
  - `brent-crude`: windows `2015-01-01..2015-01-16` and
    `2026-12-20..2026-12-31` (2 requests).
- **Probe rules:** official canonical URLs only (`nsearchives.nseindia.com`,
  `www.nseindia.com` snapshot/terms pages, `fred.stlouisfed.org/graph/fredgraph.csv`
  with `id` in `{DEXINUS, DCOILBRENTEU}` and optional strict `cosd`/`coed`
  dates); explicit `--allow-network` opt-in; no credentials, paid APIs,
  CAPTCHA/proxy/anti-bot bypass, or retry of 403/429/blocked endpoints; no
  cross-host redirect following (record 3xx honestly); timeout `<=20s`, byte cap
  `<=8 MiB`, polite spacing `>=1.0s`; parse in memory with the existing collector
  parsers; receipt stores only sanitized counts, statuses, digests and canonical
  URLs (`orthogonal-archive-depth-probe@v1`), never raw bodies/headers/private
  paths. Sparse samples are labelled
  `SPARSE_SAMPLES_NOT_CONTINUOUS_COVERAGE_PROOF`; pre-boundary gaps are reported
  as `between_last_404_sample_and_first_200_sample`, never an inferred exact
  date. `sec_bhavdata_full` full 2015–2026 historical backtest remains blocked
  (`PARTIAL_ARCHIVE_DEPTH_DEFERRED_DATA_GAP_PRE_BOUNDARY`); MTO archive depth is
  sampled availability with prospective cutoff/publication caveats and
  `t-1` late-feed rule; VIX archive availability requires session/calendar
  alignment; FRED archive rows are latest-vintage only with no ALFRED real-time
  vintages (`ARCHIVE_ROWS_AVAILABLE_LATEST_VINTAGE_ONLY_NO_ALFRED`, explicitly
  `DEFERRED_DATA_GAP`/prospective-only for causal historical backtests), and
  recent-window availability/missing status is computed from actual probe
  results, never hardcoded. Snapshot-only sources remain
  `PROSPECTIVE_SNAPSHOT_ONLY`/`DEFERRED_DATA_GAP` for historical as-published
  depth.
- **Additional closeout acceptance checks:** verified report regenerates
  byte-for-byte deterministically with explicit `--generated-at`; `verify`
  returns deterministic sanitized JSON with exit `0`/`1`/`2` for
  verified/failure/invalid-CLI; `as_of` returns `unavailable`/earlier state at a
  cutoff between an earlier failed receipt and a later retry and never leaks the
  later retry; exact cutoff visibility boundary (`==` visible, `+1µs` hidden);
  duplicate non-dry-run bundle collection is byte-identical/idempotent and
  verified; privacy scan of `git diff origin/main` and new files finds zero
  private paths, credentials, raw bodies or non-public URLs.

The 2027-01-01 closeout handoff makes local commits only. The coordinator owns
push, PR creation, hosted CI, independent review and merge; this addendum does
not itself authorize those external effects.
