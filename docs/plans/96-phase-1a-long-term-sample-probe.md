# Plan 96: Phase 1A Long-Term Sample Probe — 10-Company Filing Shapes

Status: **APPROVED 2026-12-12 by owner; probe executed 2026-12-12 —
findings recorded below (§ Probe execution findings).** Store implementation
still gated on owner sign-off of these findings. Tracking Issue:
[#534](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/534).
Base: `main` @ `869bbb8`. Risk tier: **R3** (data-foundation contracts;
dual independent review still applied to implementation slices).
Governing: long-term PRD `docs/prd/2026-12-11-long-term-investment-segment-prd.md`
§3 (Phase 1A) and §9; swing/fundamentals decoupling (Plan 95) is merged —
this plan adds no swing input and must not create one.

## Plain summary for the owner (read this first)

Before we build the big cupboard for company reports, we test only 10 sample
companies. We bring their official reports (the papers every company must
send to the stock exchange) and study them slowly: Are they clean? Are they
all the same shape? Banks look different from factories. Some pages come
every quarter, some only twice a year. One sample company changed its old
report later — we check how that looks.

We write down what we find. You approve the findings. Only then do we build
the big storage. This task collects **no** investment screens, gives **no**
buy/sell advice, and builds **no** website page. It only answers one
question honestly: “What do real company reports actually look like, so we
build the storage correctly the first time?”

## Outcome

A probe findings report + sample inventory that freezes the Phase 1A input
contracts empirically:

- exact NSE financial-results payload shapes per issuer type;
- where each filing stream’s exchange broadcast/announcement datetime lives;
- verified Reg 33 cadence per sample (which statements exist per period);
- standalone vs consolidated availability pattern across history;
- period-end/duration handling incl. one non-March fiscal year;
- one historical restatement case, end to end;
- BFSI format differences (bank / NBFC / insurer) enumerated, not assumed.

No production ingestion code or store schema is built in this slice.

## Scope

### In scope

- 10 purposely varied mainboard `EQ` issuers (table below), official NSE
  financial-results disclosures only (XBRL/JSON as served on exchange
  results pages). BSE dual-listing reconciliation is a later extension.
- Read-only probe acquisition into a scratch/evidence area following the
  repo’s existing storage-lease and retention conventions; raw payloads are
  retained byte-exact with digests. Nothing is parsed into production models
  in this slice.
- Findings report answering the probe checklist (§ Probe checklist) with
  per-sample evidence (present / absent / varies), plus substitution log if
  a proposed sample’s filings are unavailable.
- A fixture plan for the follow-on implementation slice: which minimal
  recorded-shape fixtures (credential-free, provenance-tagged) will be
  committed under `tests/fixtures/` so later tests need zero live network.

### Out of scope

- PIT store schema/implementation, parsers, loaders (follow-on slice after
  sign-off, tests-first).
- Reg 31 shareholding/pledge store, TRI series, BFSI taxonomy build
  (Phase 1B). This probe only *notes* BFSI format differences.
- Corporate-action ingestion build (Phase 1A remainder; probe may note
  adjustment-relevant action types encountered, nothing more).
- Screens, valuations, backtests, paper portfolios, UI/API/MCP surfaces.
- Any swing-segment change (Plan 95 boundary stays test-enforced).

## Sample selection (proposed; substitution rule applies)

Selection goal is shape discovery, not investment merit. Names below are
proposed candidates; at probe start each is confirmed against live official
filings (suggested shape present, history sufficient). Unavailable candidate
is swapped for a same-type substitute and the swap + reason recorded in the
findings report. Final sample is frozen in the findings report.

| # | Type to cover | Proposed candidate | What it must teach us |
|---|---|---|---|
| 1 | Basic manufacturer | Tata Steel | Standard non-financial shape |
| 2 | Consumer goods | Asian Paints | Standard consumer shape |
| 3 | Mid-size consumer | Dabur India | Smaller mainboard issuer shape |
| 4 | Private bank | HDFC Bank | Banking Regulation Act formats |
| 5 | NBFC (lender, not a bank) | Bajaj Finance | Ind AS Div III formats |
| 6 | Insurer | HDFC Life Insurance | Insurance formats |
| 7 | Large group (many children) | Reliance Industries | Consolidated depth; segment presence |
| 8 | Pharma / exporter | Sun Pharmaceutical | Export-heavy issuer shape |
| 9 | Non-March fiscal year | Confirmed at probe start (Dec-FY issuer) | period_end/duration alignment, never assuming 31 Mar |
| 10 | Historical restatement case | Confirmed at probe start (issuer with a later revised comparative filing) | Versioning: original vs restated payloads coexisting |

## Probe checklist

For every sample, evidence (not assumption) for:

1. **Payload shape:** endpoint/source used, payload format, raw retention +
   digest verified; fields for identity (symbol/ISIN), period end,
   period duration (months), units (₹ lakh/crore), basis
   (standalone/consolidated) present or absent.
2. **Announcement time:** exact field carrying exchange broadcast datetime
   per stream; timezone handling; usable-only-at/after rule testable from it.
3. **Reg 33 cadence:** Q1/Q3 = P&L only; Q2/H1 = P&L + balance sheet + 6M
   cash flow; Q4/FY = audited P&L + balance sheet + 12M cash flow; Q4 P&L
   residual (`FY − 9M`) behaviour — confirmed or contradicted per sample.
4. **H1 cash-flow parseability verdict:** clean enough across samples to
   support `TTM CFO = FY_prev − H1_prev + H1_curr`, or FY-annual-only must be
   frozen instead. This verdict gates Phase 2 cash-realism definitions.
5. **Basis pattern:** is consistently-available consolidated history present
   across each sample’s trailing window? Any mid-history basis switches?
   (TTM mixing stays prohibited regardless: `BASIS_MISMATCH`.)
6. **Restatement case (#10):** original vs revised payloads both retrievable,
   differing fields enumerated, announcement times distinct.
7. **BFSI differences:** revenue/EBITDA/interest/debt semantics that cannot
   share non-financial screens; fields each BFSI type actually publishes.
8. **Corporate-action touchpoints:** splits/bonuses/issued-capital fields
   visible in results payloads vs requiring the disclosures stream (feeds
   the Phase 1A corporate-actions slice design; no build here).

## Acceptance evidence

- Findings report covers all 10 rows × checklist items 1–8 with
  present/absent/varies evidence and sample inventory (filing ids,
  periods pulled, announcement times seen).
- H1 cash-flow verdict (item 4) stated explicitly with per-sample evidence.
- Substitution log complete (every swap + reason) or explicitly empty.
- No production code, schema, or fixture commits in this slice; probe
  scratch handling follows existing lease/retention conventions and temp
  hygiene (no `/tmp` data root, cleanup after evidence capture).
- Owner sign-off recorded on Issue #534 before the follow-on store slice
  is planned. Independent review of the findings report (exact bytes).

## Risks and truthful gaps

- Exchange payload formats change without notice → probe records exact
  shapes/digests seen; follow-on parsers must fail closed (typed
  insufficient evidence) on shape drift.
- A proposed candidate may lack clean history (recent listing, missing
  consolidated series) → substitution rule above; gaps are findings, not
  failures to hide.
- 10 samples cannot prove universality → findings freeze v1 input contracts
  with explicit “unknown issuer shapes remain possible” residual; Phase 1A
  store slice keeps fail-closed parsing and fixture coverage for surprises.
- Live acquisition is network-dependent and rate/format sensitive → probe
  execution slice follows the repo’s provider discipline; no live calls in
  later unit tests (recorded fixtures only).

## Verification

- This plan slice (docs only): `git diff --check` clean; independent review
  of exact bytes; merged via PR only.
- Probe execution (follow-on slice, after owner approval): findings report
  checklist satisfied per § Acceptance evidence; acquisition commands and
  raw-payload digests recorded in the report; dual independent review.

## Follow-on (not this slice)

1. Phase 1A store slice: PIT financial-results store + corporate actions,
   tests-first (causality/restatement fixtures from this probe), under its
   own plan/commit sequence.
2. Phase 1B slices: Reg 31 store, TRI series, BFSI taxonomy.
3. Web-layer consumption only after a versioned engine contract exists
   (this repo’s OpenSpec change `high-upside-candidate-screen` stays gated
   behind Phases 2/3A/4).

## Probe execution findings (2026-12-12)

Method (evidence, not assumption): official NSE endpoints only, engine
User-Agent identification, raw bytes retained in the cache evidence area
with a sha256 manifest (194 fetches: 18 list payloads + 176 XBRL attempts,
1 HTTP 404 — see dead-link note). No production code was written.

### Endpoint behaviour discovered

- `GET www.nseindia.com/api/corporates-financial-results?index=equities&symbol=<SYM>&period=Quarterly|Annual`
  is the per-company list endpoint. **`symbol=` is required** — the
  commonly documented `sym=` parameter is silently ignored and returns a
  market-wide list (~3,816 records for one quarter). Probe acquisition must
  use `symbol=` and must assert returned symbols match the requested symbol
  (fail-closed).
- Each list record carries: `symbol`, `isin`, `companyName`, `fromDate`,
  `toDate`, `financialYear`, `relatingTo` (First/Second/Third/Fourth
  Quarter or Annual), `consolidated` (`Consolidated` / `Non-Consolidated`),
  `audited` (`Audited` / `Un-Audited`), `bank` flag (`N` / `B` bank / `F`
  finance in the market-wide sample), `broadCastDate`
  (`DD-Mon-YYYY HH:MM:SS`, the announcement timestamp), `filingDate`,
  `exchdisstime`, `seqNumber`, and `xbrl` (raw XBRL URL on
  `nsearchives.nseindia.in`).
- XBRL payloads fetch successfully from the archives host with the engine
  User-Agent. Taxonomy is `in-bse-fin` (2020-03-31) for all samples checked.

### Sample inventory (acquired)

| Symbol | Quarterly records | Annual records | XBRL selected | Notes |
|---|---|---|---|---|
| TATASTEEL | 156 | 42 | 22 | both bases every period |
| ASIANPAINT | 164 | 41 | 22 | both bases every period |
| DABUR | 168 | 42 | 22 | both bases every period |
| HDFCBANK | 103 | 34 | 22 | `bank=B` on all records |
| BAJFINANCE | 110 | 30 | 22 | NBFC; cadence tags like non-financial |
| HDFCLIFE | **0** | **0** | 0 | absent from results endpoint — see gap below |
| RELIANCE | 130 | 39 | 22 | both bases every period |
| SUNPHARMA | 163 | 37 | 22 | same-day revision pair — see below |
| PGHH | 84 | 21 | 21 (+1 dead link) | non-March FY — see below |

Selection per company: latest 8 quarterly periods × 2 bases + latest
Second-Quarter consolidated + latest 3 annual periods × 2 bases.
List depth is long (quarterly lists reach back ~20 years, both bases).

### Cadence verdict (XBRL tag evidence, consolidated latest per type)

Non-BFSI samples checked (TATASTEEL, ASIANPAINT, DABUR, BAJFINANCE*, RELIANCE, SUNPHARMA):

- **Q1 & Q3:** profit-and-loss tags only (`RevenueFromOperations`, EPS,
  segment assets/liabilities). No cash-flow statement tags, no
  balance-sheet totals. Matches Reg 33 (P&L only).
- **Q2 (half-year):** P&L **plus** cash-flow tags (`CashFlowsFromUsedInOperatingActivities`)
  **plus** balance-sheet tags (`EquityAndLiabilities`, `Assets`, `Borrowings*`)
  in 6/6 checked samples.
- **Q4 & Annual:** P&L + cash flow + balance sheet, `Audited` — 6/6.

**H1 cash-flow verdict: PRESENT (provisional pass).** Half-yearly cash-flow
XBRL exists and is tag-detectable in every non-bank sample checked, so
`TTM CFO = FY_prev − H1_prev + H1_curr` is not ruled out. Remaining store-
slice work (not probe scope): verify XBRL contexts/durations prove the Q2
cash-flow values are 6-month cumulative (not quarter-only), per sample.

\* BAJFINANCE shows the same coarse tag cadence; its field *semantics*
(loan book as operations) still require the separate BFSI contract (PRD §4).

### BFSI differences found

- **HDFCBANK (bank):** no `RevenueFromOperations` tag in any checked period;
  cash-flow tags present even in Q1/Q3 (bank format differs fundamentally);
  balance-sheet totals use different tags than non-financial samples.
  Confirms: banks must never share non-financial screens (`NOT_APPLICABLE_BFSI`).
- **HDFCLIFE (insurer): GAP.** Zero records on the financial-results
  endpoint (both periods). Its results are submitted via the announcements
  stream as PDF attachments (e.g. Board-Meeting-Outcome PDFs on
  `nsearchives`, confirmed Oct/Jul/Apr 2026 examples via
  `corporate-announcements?symbol=HDFCLIFE`). Insurance acquisition is a
  **different shape** (announcements + PDF/XBRL-insurer taxonomy) and needs
  its own mini-probe decision in the store slice — not silently swapped out.

### Non-March fiscal year (PGHH, sample #9 as executed)

Procter & Gamble Hygiene (PGHH) was used instead of a December-FY issuer:
its annual periods are **Jul–Jun** (e.g. 01-Jul-2023 → 30-Jun-2024), with a
transitional stub `01-Jul-2024 → 31-Mar-2025` when its year-end moved to
March. Lesson frozen: key everything by exact `fromDate`/`toDate` +
`financialYear` as published — never assume 31 March. (A December-FY
issuer remains unprobed; the Jul–Mar transitional stub already proves the alignment
machinery needed.)

### Restatement / revision evidence (sample #10 as executed)

- **SUNPHARMA same-day revision pair:** quarter 01-Apr-2024 → 30-Jun-2024,
  Consolidated filed twice on 02-Aug-2024 — seq 1178622 at 17:31:22 and
  seq 1178777 at 18:23:01, identical `params`. Two distinct XBRL payloads
  for one period/basis: the store must version by (`seqNumber`,
  `broadCastDate`) and never overwrite.
- Older duplicate period keys (2015–16) appear in most quarterly lists
  (Ind-AS-transition era comparative restatements); same versioning rule.

### Basis and timestamp notes

- Both bases present for every acquired period/sample; record field is
  `consolidated` (`Consolidated` / `Non-Consolidated` = standalone).
  Store slice must still enforce no-mixing (`BASIS_MISMATCH`).
- `broadCastDate` format `DD-Mon-YYYY HH:MM:SS` (exchange local time);
  `filingDate` (minute precision) and `exchdisstime` also present. Store
  slice freezes timezone + parsing; usability rule = `broadCastDate`.
- One dead XBRL link: PGHH Non-Consolidated 01-Jul-2018 → 30-Jun-2019
  returned HTTP 404. Acquisition must record per-file failures (typed
  unavailable), never fabricate a payload.

### Sign-off gate

Owner sign-off on these findings is required before the Phase 1A store
slice is planned (PIT store + corporate actions, tests-first, recorded-
shape fixtures from this probe, zero live network in tests). Open items
carried into that slice: H1 duration-context verification, insurer
acquisition path decision, Dec-FY issuer coverage, `symbol=` fail-closed
assertion, dead-link handling.
