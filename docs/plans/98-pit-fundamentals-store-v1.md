# Plan 98: PIT Fundamentals Parsed-Values Store v1 (Phase 1A Slice 2)

Status: **PROPOSED 2026-12-12 — awaiting owner approval. No store code
before approval.** Tracking Issue:
[#539](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/539).
Base: `main` @ `90d84d6` (Plan 97 fetch merged via PR #538).
Risk tier: **R3** (dual independent review; hosted CI).
Governing: long-term PRD §3/§9 Phase 1A; Plan 96 findings (merged);
Plan 97 fetch/retention contract. Plan 95 decoupling untouched.

## Plain summary for the owner (read this first)

Reports are now collected safely by the permanent command. This next task
**opens those report files and copies the numbers into neat tables**:
sales, profit, loans, cash — per company, per period, always with the
date the report was announced and which version it is. Tables stay
separate for standalone vs parent-plus-children numbers, and banks keep
their own separate shape. Think of warehouse shelves with labelled boxes:
find any company’s 5-year profit or loan history in seconds, later.

One careful check comes first: inside report files, the same number label
can carry both “this quarter only” and “six months together” values under
look-alike date tags. We prove how to tell them apart (by cross-checking
quarter sums) **before** trusting half-year cash numbers. Insurance
companies are not in the report-list system at all (different door) — that
gap stays honestly labelled, not hidden.

## Outcome

A tested parsed-values store v1 for financial-results XBRL:

- Every fetched filing version (keyed by `seqNumber` + `broadCastDate`)
  parsed into typed values with period, duration kind, basis, unit, and
  provenance (symbol, ISIN, source filing, announcement datetime).
- Storage mirrors the proven `adjusted_daily` pattern (DuckDB/Parquet
  partitions under the storage root; layout frozen below), queryable
  point-in-time (values usable only at/after announcement).
- A loader command (`fundamentals load`) that reads retained raw payloads
  from the Plan 97 fetch layout and writes parquet partitions + manifest,
  idempotently; re-running changes nothing.
- Fixture wealth from Plan 96 samples: context-disambiguation proof,
  revision-pair handling, cadence matrix as executable tests.

## Scope

### In scope

1. **Context-semantics verification (first, gating):** using cached probe
   XBRL (Tata Steel, Asian Paints et al.), prove how quarter-duration vs
   cumulative (half-year/full-year) values are distinguished when context
   periods look identical (Plan 96 observation: two `RevenueFromOperations`
   values under same-dated contexts, ratio ≈ cumulative). Verification
   method frozen in implementation tests: cross-file arithmetic
   (Q1 + Q2 quarter values vs Q2-file cumulative value) must hold for
   samples before cumulative cash-flow use is enabled. If it does not hold
   universally, cumulative extraction stays disabled (typed unavailable)
   and only quarter-duration + instant (balance-sheet) values store in v1.
2. **XBRL value extraction** for the `in-bse-fin` taxonomy subset needed by
   Phase 2 candidates (names frozen in implementation from probe fixtures):
   revenue, core operating profit components (separating Other Income /
   Exceptional Items), PAT, EPS fields present, balance-sheet totals
   (assets, equity, borrowings, cash), cash-flow operating total, segment
   revenue/assets where present. Unknown/absent tags → typed unavailable
   per field, never guessed.
3. **Cadence enforcement:** Q1/Q3 filings store P&L values only (balance
   sheet/cash flow absent by law — absence is typed, not zero); Q2 files
   store half-year balance sheet + cumulative cash flow (subject to (1));
   Q4/Annual store full-year audited values. Q4 residual behaviour
   (`FY − 9M`) used exactly as published, never recomputed silently.
4. **PIT versioning:** primary identity `(symbol, basis, fromDate, toDate,
   seqNumber)`; `broadCastDate` is the usability timestamp. Revision pairs
   (e.g. Sun Pharma 02-Aug-2024 seq 1178622 → 1178777) both retained;
   “latest version at time T” is a query rule, never an overwrite.
5. **Storage layout (proposed, frozen at approval):**
   `fundamentals/provider=nse-xbrl/symbol=<SYM>/basis=<consolidated|standalone>/data.parquet`
   mirroring `adjusted_daily/provider=<id>/req=<id>/data.parquet`, written
   via the existing leased-storage conventions after a read-only audit of
   `daily_candle_store.write_daily_candle_dataset` + lease APIs (task 0 of
   implementation). If lease integration proves disproportionate for v1,
   explicit `--out-root` retention (Plan 97 style) is the recorded fallback
   — decision recorded in the implementation PR, not silently assumed.
6. **Bank handling:** HDFC Bank taxonomy differences stored under the same
   layout with bank-flag provenance; bank values are *stored*, but no
   non-financial screen semantics attach (Phase 1B/2 BFSI contract later).
7. **Loader CLI:** `fundamentals load --symbol <SYM> --in-dir <fetch-out>
   --out-root <store-root>` (+ `--all-symbols` over a fetch dir), JSON
   summary on stdout, typed failures (exit 3 / token), entrypoint boundary
   unchanged. Fetch command untouched.

### Out of scope

- Corporate actions ingestion/adjustment build (next plan; this slice notes
  share-capital fields only where tags already present).
- Insurer acquisition/parsing (announcements-PDF path; separate mini-probe
  decision). HDFCLIFE-type symbols return typed unavailable in v1 loader.
- Ratios, screens, valuations, backtests, paper portfolios (Phases 2–4).
- Reg 31 shareholding/pledge, TRI series (Phase 1B).
- Live network in tests (recorded fixtures only); bulk backfill of all
  symbols (loader is per-symbol on-demand; bulk backfill is an operations
  decision after v1 proof, using the same command per symbol).

## Acceptance evidence

- Context-verification fixtures pass (cross-file arithmetic) **or**
  cumulative extraction provably disabled with typed unavailable — either
  outcome recorded honestly; no silent assumption.
- Tests-first evidence: RED→GREEN for extraction (tags/contexts/units),
  cadence matrix, revision-pair retention, basis separation, bank-gap
  typing, loader idempotency, symbol-mismatch/foreign-file rejection.
  Zero live network in tests; fixtures recorded-shape + provenance-tagged.
- Spot-check evidence: sampled stored values equal raw XBRL values for
  ≥3 companies × ≥2 period kinds (recorded in PR).
- Plan 95 guardrail green; ruff/pyright clean on touched files; manifest
  refreshes if new code is bound; dual independent review (R3); hosted CI
  green; merged via PR only.

## Risks and truthful gaps

- Context semantics may vary by filer/software version → fixtures span
  samples/years; ambiguous contexts fail closed per field.
- Units/sign conventions may drift by era (absolute INR observed in 2024
  samples; older filings to be fixture-checked) → unit stored per value;
  normalization only where fixture-proven.
- Insurer + Dec-FY coverage gaps remain (Plan 96) → typed unavailable,
  expansion only via approved follow-ups.
- Lease/storage machinery is intricate → reuse existing writer patterns
  read-only-audited first; reinventing storage is explicitly out of scope.
