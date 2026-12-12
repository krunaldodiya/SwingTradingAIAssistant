# Plan 96: Phase 1A Long-Term Sample Probe — 10-Company Filing Shapes

Status: **PROPOSED 2026-12-12 — awaiting owner approval. No probe execution
before approval.** Tracking Issue:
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
