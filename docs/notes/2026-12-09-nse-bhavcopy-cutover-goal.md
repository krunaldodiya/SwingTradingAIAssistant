# Goal brief: provider-neutral NSE bhavcopy cutover

Status: **Paused by owner 2026-12-10 — Phase 1 complete; resume Phase 2 Slice 2A**
Date: 2026-12-09
Governing Issue: [#504](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/504)
Governing PRD (draft): [`docs/prd/2026-12-09-provider-neutral-nse-bhavcopy-market-data-prd.md`](../prd/2026-12-09-provider-neutral-nse-bhavcopy-market-data-prd.md)
Owner: Repository Owner (`krunaldodiya`)
Branch: `feat/nse-bhavcopy-provider`

> This file is an execution brief, not a new authority. The governing sources are
> Issue #504, the PRD, `docs/mandatory-agent-instructions.md`, and the referenced
> architecture/plan contracts. If this brief conflicts with a governing source,
> the governing source wins and the conflict must be surfaced.

## Short goal prompt

Use this when the goal field is character-limited:

```text
Read and execute docs/notes/2026-12-09-nse-bhavcopy-cutover-goal.md.
Work continuously through Phase 1 and Phase 2.
Do not stop for routine approvals, edits, tests, bounded downloads, commits,
pushes, or PR updates. Pause only for a hard blocker named in the autonomy
contract.
```

## Approval and current progress

- Owner approved Phase 1 and the autonomous workflow on 2026-12-09.
- Phase 1 and Phase 2 are pre-authorized within the PRD scope.
- Step 0 is complete: the PRD is updated and Phase 1 is frozen.
- PR #505 is the docs/code PR on `feat/nse-bhavcopy-provider`.
- Implementation is continuing on the same branch.
- Do not repeat Step 0 when resuming the goal.

## Resume checkpoint 2026-12-10

Paused by owner. Phase 1 is complete and parity-passed. Phase 2 has a plan in draft PR #507 but no runtime code yet.

Resume at **Phase 2 Slice 2A: NSE capture profile and bounded capture client**. See [`2026-12-10-nse-bhavcopy-resume-handoff.md`](2026-12-10-nse-bhavcopy-resume-handoff.md).

Do not compare BharatStock with NSE bhavcopy inside the refactor comparison; the provider migration has its own parity report. Do not start the unrelated institutional-risk PRD.

## Autonomy contract (owner direction 2026-12-09)

The goal must run continuously and must not stop for routine approval or
permission prompts.

**Pre-authorized work**

- Read, edit, test, lint, type-check, commit, push to the feature branch, and
  update the PR.
- Bounded public NSE bhavcopy and corporate-action downloads, local caching, and
  parity runs.
- Add or update tests, docs, scripts, adapters, and registry wiring inside the
  frozen scope.
- Diagnose failures, repair them, and rerun checks.
- Merge the feature PR after all required gates pass, when the host permits it.
- Proceed to Phase 2 after Phase 1 parity passes.

**Do not ask for approval for the above.**

**Hard blockers that still pause**

- Missing credentials, tokens, or host permissions the agent cannot grant
  itself.
- Destructive or irreversible actions outside the additive scope.
- NSE/provider policy refusal, an authentication wall, or a persistent rate
  limit.
- Required evidence unavailable. Never fabricate it.
- A genuine product ambiguity that current evidence cannot resolve.
- A host-enforced merge or release approval the agent cannot perform.

A failed check is not a blocker: diagnose, fix, rerun. A missing independent
review blocks only the merge claim; continue other authorized work.

## Objective

Replace the paid BharatStock daily-price dependency with an official NSE bhavcopy
adapter behind a provider-neutral daily market-data boundary, while preserving:

- raw OHLCV parity;
- split/bonus `adjusted_close` and `adjustment_factor` used by the G09 grader;
- identity continuity across ISIN changes and symbol renames;
- immutable provenance and existing evidence;
- the existing research, report, and portfolio contracts.

The adapter must be swappable. No consumer may import a provider-specific client
or value type.

## Current state

- PR #503 merged as `c75be123bb596e96df657670b0da33d445d2c15c`.
- #502 and #490 are closed.
- BharatStock currently supplies two endpoints: identity and paginated daily OHLCV.
- NSE UDiFF bhavcopy is observed at 16:33 IST.
- Raw OHLCV parity with BharatStock is verified on seven sessions across 2023–2026.
- NSE corporate actions reproduce BharatStock's split/bonus factors for VBL,
  KOTAKBANK, BAJFINANCE, HAL, and SHRIRAMFIN.
- The walk-forward evaluator uses raw close. The G09 decision-opportunity grader
  uses `adjusted_close`. Both behaviours must be preserved.
- Existing `provider=bharatstock` and `provider=upstox` stores are immutable.
- Live Phase 1 sample: 20 names × 12 sessions = 240 bars. Adjusted closes match
  240/240; raw bars match 238/240 with 2 explained reference scalings; zero
  unexplained mismatches; 16 provider requests.
- Full Phase 1 Nifty 200 parity: **PASS**. 184,902 / 184,902 reference rows
  matched; 0 missing; 0 unexplained raw; 0 unexplained adjusted; 50
  reference-scaled fields; 559 reference missing adjustments; 1,142
  candidate-only BE/special-session rows.
- The reference BharatStock raw/volume is provider-scaled on some rows. NSE raw
  is consistent. Adjusted close is the economic parity gate. The evaluator's
  raw-basis decision remains separate.
- Phase 2 is in progress: live path migration and the single research timer.

## Step 0 — complete

The PRD was updated with official NSE raw OHLCV, corporate-action adjusted
close, identity continuity, raw/adjusted parity, the provider-neutral service,
the 16:45/17:30 research target, and the live pre-open non-goal. Phase 1 is
frozen and owner-approved.

Do not repeat Step 0. Proceed autonomously with the Phase 1 checklist.

## Phase 1 scope — multi-year evidence path

### Provider-neutral boundary

- Add a `DailyHistory` provenance envelope and a provider-neutral service
  contract.
- `DailyProviderBar` remains the only bar type passed to consumers.
- Provider-specific types (`BharatStockHistory`, `BharatStockDailyPrice`) must not
  cross the service boundary.
- A compatibility adapter may translate BharatStock values during migration, but
  it must live inside the BharatStock adapter.
- Callers select a provider by stable ID through the registry or configuration.
- No caller branches on a provider ID for business logic.

### NSE bhavcopy adapter

Support both formats:

- 2023: `https://nsearchives.nseindia.com/content/historical/EQUITIES/{YYYY}/{MMM}/cm{DD}{MMM}{YYYY}bhav.csv.zip`
- 2024+: `https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{YYYYMMDD}_F_0000.csv.zip`

Rules:

- filter `SERIES == "EQ"` (legacy) or `SctySrs == "EQ"` and
  `FinInstrmTp == "STK"` (UDiFF);
- require non-empty ISIN, symbol, OHLC, and volume;
- validate the session date, OHLC envelope, positive prices, integral
  non-negative volume, and duplicate `(isin, session)` rows;
- retain the source ISIN, symbol, and series on every bar;
- retain raw ZIP/CSV bytes, SHA-256, source URL, `retrieved_at`, format profile,
  and parser version;
- reject malformed, incomplete, or unpublished files with typed errors.

Access discipline:

- one bounded request per session file;
- explicit User-Agent;
- no redirects to unrelated hosts;
- bounded body size before decompression;
- no parallel hammering;
- typed shared-failure stop on authentication, authorization, or rate limit;
- no attempt to bypass NSE protections.

### Identity continuity

Build a retained evidence graph from daily observations:

- nodes: `ISIN:<isin>` and `SYMBOL:<symbol>`;
- edge: `ISIN:<isin> — SYMBOL:<symbol>` for every observed daily row;
- connected components represent one security's observed identity history;
- every edge retains the source file digest and session.

Resolution order for a canonical instrument and session:

1. exact source ISIN;
2. exact source symbol;
3. unique alias-component match;
4. otherwise fail with `IDENTITY_UNRESOLVED` or `IDENTITY_AMBIGUOUS`.

No fuzzy matching. No silent omission. A non-EQ series is
`SERIES_UNAVAILABLE`, never substituted.

### Corporate-action adjustment

Use official NSE corporate actions:

- `https://www.nseindia.in/api/corporates-corporateActions?index=equities&from_date=...&to_date=...`

Rules:

- handle split/face-value sub-division and bonus events;
- combine multiple events on the same ex-date;
- compute backward `adjusted_close` and `adjustment_factor` relative to the
  recorded `as_of` date;
- ignore dividends, rights, and demergers, matching BharatStock's defined basis;
- fail closed on unknown event types, missing evidence, or unexplained splices;
- retain event evidence, dates, subjects, and source identity;
- a later corporate action or NSE correction creates a new revision, never a
  silent overwrite.

### Wiring

- `equity_data_downloader` selects the neutral provider instead of hardcoding
  BharatStock.
- The backfill CLI supports `nse-bhavcopy`.
- `walkforward_eval` accepts `provider=nse-bhavcopy` and reads the new store.
- The monthly report format stays exactly:
  Month → Starting equity → Ending equity → Portfolio return.
- The G09 grader keeps its `ADJUSTED` basis when `adjusted_close` exists, and
  fails closed on mixed adjustment evidence.

### Storage

- Raw source: `<root>/bhavcopy-raw/source=nse-cm/...`, private, no raw data in the
  public repository.
- Parsed store: `<root>/adjusted_daily/provider=nse-bhavcopy/req=<sha>/data.parquet`.
- Request identity binds provider, adapter version, ordered instrument set,
  start/end sessions, source profile, price basis, volume basis, and identity
  resolver version.
- Existing provider stores remain untouched.

### Parity harness

Compare 2023–2026 NSE data against the retained BharatStock store:

- raw OHLCV exact match for every overlapping row;
- `adjusted_close` and `adjustment_factor` parity;
- no silent drops;
- every identity-only difference explained by the alias graph;
- every price or factor difference explained or treated as a blocker.

Do not cut over, remove BharatStock, or change the default provider until the
parity gate passes and the owner approves.

## Non-goals

- No strategy, threshold, scoring, or signal changes.
- No live pre-open execution check.
- No paid data vendor.
- No fabricated bars, ISINs, symbols, sessions, snapshots, or corporate actions.
- No provider fallback mixing raw/adjusted or different bases.
- No broker order placement.
- No changes to #503/#490 evidence.

## Pause conditions

Only the hard blockers in the autonomy contract pause the goal. Routine work,
parity failures, cutover inside the approved scope, and PR updates do not.

## Verification

- Focused tests for both bhavcopy formats, identity, corporate actions,
  provenance, malformed data, bounds, and provider switching.
- Ruff, format, pyright, and applicable full pytest/coverage.
- Full repository gates and independent functional plus
  security/provenance review before merge.
- Report exact commands and results. Never claim an unrun gate passed.

## Reporting

At each phase, report:

- changed files and exact branch/commit;
- evidence and commands actually run;
- blockers, limitations, and residual risks;
- the next safe step.

Use plain language. State limitations explicitly.
