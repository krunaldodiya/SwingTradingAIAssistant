# Phase 2.4 historical security identity and succession evidence ledger

25 December 2026 IST · Status: planned (PRD only; no implementation yet)

Governing context: [delivery roadmap](../roadmap.md) Phase 2.4, [long-horizon swing research PRD](2026-12-15-long-horizon-swing-research-prd.md), [historical feasibility audit](../../research/rotation_challenger/HISTORICAL_DATA_FEASIBILITY_AUDIT_2026-12-21.md), and released [Phase 2.3b notice recovery](2026-12-25-historical-membership-notice-recovery.md). Owner direction: complete Phase 2 without changing the baseline or adopting external references blindly; external videos/posts/blogs/websites are inspiration only and only equity-swing-relevant concepts may be considered.

## Decision and observable outcome

Phase 2.3b recovered official notice rows, including a 554-row pre-2015 extraction with 24 unresolved-symbol rows and a 2,174-row combined notice ledger, but explicitly left security identity and succession reconciliation to Phase 2.4. The retained root also contains official Bhavcopy observations from 2011-06-22 onward, dated official constituent captures and explicit official corporate-action evidence, while company names and ISINs are spread inconsistently across sources and eras.

Build and verify a deterministic, read-only **historical security identity and succession evidence ledger** that:

1. Validates and reads retained official identity sources without modifying the data root.
2. Builds dated symbol/ISIN/company-name observations and interval/transition evidence, distinguishing official observations from retrospective inference.
3. Resolves only the pre-2015 notice symbol gaps that have a unique normalized official company-name match, recording the evidence date and retrospective status; unresolved/ambiguous names stay unknown.
4. Records explicit official succession/ISIN-change evidence (starting with the retained Dixon issuer record-date filing and exchange ISIN circular) without inferring economic succession from ticker changes, price gaps or later-only provider data.
5. Emits deterministic sanitized public summary/transition artifacts and a gap report. This is evidence reconciliation only; no backtest, strategy, baseline, policy, data-acquisition or promotion change.

## Scope and preserved limits

In scope:

- New read-only research utility `research/rotation_challenger/historical_security_identity.py` (explicit CLI; no network) with synthetic tests in `tests/historical_evaluation/test_historical_security_identity.py`.
- Validation of retained raw Bhavcopy (`bhavcopy-raw/source=nse-cm/format=legacy` and `format=udiff`, 2011-06-22..2026-12-24 in the retained root), official constituent captures/rosters (v2, archived, same-session) and official notices/pre-2015 extraction, plus the retained official Dixon successor PDFs/receipts.
- Deterministic public artifacts under `research/rotation_challenger/`: sanitized identity/succession summary JSON, transition/resolution CSV, and gap summary; update this PRD/roadmap/long-horizon PRD with real verification.
- One docs/implementation PR flow from `main` with same governance as Phase 2.3b.

Out of scope / unchanged:

- No broker/order/GTT/paper/live action, credentials, private account data, paid provider, network call, or data-root mutation.
- No changes to existing Phase 2.2/2.3a/2.3b artifacts, notice ledger, membership ledger, baseline prices/costs, strategy/profile/policy, governance workflows or lockfiles.
- No claim of point-in-time identity proof where evidence is later-observed/retrospective; no symbol/ISIN guess, current-list backfill, ticker-reuse assumption or economic succession inference from price/name similarity alone.
- No corporate-action entitlement accounting, delisting proceeds, authoritative calendar or sector history implementation; those remain Phase 2.5–2.6.
- No external-reference adoption; only verified official evidence enters this ledger.

## Required evidence contract

### 1. Inputs and validation

- Explicit CLI `build --data-root <root> --output-json <file> [--output-csv <file>] [--output-gaps <file>]`; outputs must be outside the data root and never overwrite inputs; read-only access, no network.
- **Bhavcopy:** enumerate `bhavcopy-raw/source=nse-cm/format=legacy/session=YYYY-MM-DD/*.zip` and `format=udiff/session=YYYY-MM-DD/*.zip`, requiring strict sidecar JSON (`schema`, `session`, `format`, `sha256`, URL) and matching raw ZIP SHA-256; reject symlinks/tampered/duplicate/out-of-range sessions. Parse EQ/BE series rows only; legacy columns `SYMBOL,SERIES,...,ISIN` (optional blank ISIN; no company name), udiff columns including `TckrSymb`, `SctySrs`, `ISIN`, `FinInstrmNm`. Validate valid ISIN pattern and non-empty symbol. If pre-2011-06-22 or 2010 data is absent, report explicit `UNAVAILABLE_PRE_2011_06_22`; never infer from other sources.
- **Constituent captures/rosters:** read validated official v2/archived/same-session roster CSVs from explicit data-root paths, verifying receipt schema/hash/raw bytes and roster header `Company Name,Industry,Symbol,Series,ISIN Code`; use rows as dated official observations (at capture/effective date). Do not admit current/static snapshots or third-party rosters as official identity evidence. Monthly reports supply symbol-only coverage and are not used for company-name evidence unless a validated roster binding exists.
- **Notices:** read the released combined notice ledger and pre-2015 extraction only after validating their exact headers/dates/actions; do not mutate them or promote membership proof beyond the released ledger's states.
- **Explicit succession evidence:** validate the two retained official Dixon PDFs and their JSON receipts (`issuer-record-date-...json`, `mse-isin-circular-...json`) by source URL allowlist, SHA-256, PDF presence and bounded text extraction (`pdftotext -layout`); record exact old/new ISIN, symbol, ratio/effective dates and the circular's ex-date vs effective date wording without normalization that hides disagreement.

### 2. Identity observations and transitions

- Canonical observation record: `{source_kind: bhavcopy_legacy|bhavcopy_udiff|official_roster, session_or_effective_date, symbol, series, isin|null, company_name|null, source_digest}`. Normalize company names only for matching (casefold, strip punctuation/whitespace, expand/collapse Ltd/Limited/&/and deterministically) while preserving the original text in evidence.
- Build per-ISIN observed symbol/name intervals and per-symbol observed ISIN intervals over retained sessions/dates. Report:
  - unique ISINs, symbols and normalized company names; sessions/dates covered; rows with missing ISIN/name/series;
  - **ISIN→multiple symbols** transitions with first/last dates and counts;
  - **symbol→multiple ISINs** transitions with dates and overlap/conflict flags (overlapping different ISINs for same symbol/session are conflicts, not clean handoffs);
  - **name→multiple symbols/ISINs** only where official rosters supply dated names; ambiguous names remain flagged;
  - transitions separated by observed date gaps; never fill missing dates/identities with later or current values.
- Identity observations do not by themselves prove economic succession, index membership or point-in-time availability; labels must say `OBSERVED_OFFICIAL_IDENTITY` only.

### 3. Pre-2015 notice symbol resolution

- For each unresolved-symbol row in `historical_membership_notices_pre2015.csv` (24 rows: 2010 8, 2011 16), normalize the notice `company_name` and match against official roster company names (validated dated captures/rosters) with date/evidence constraints. A resolution is allowed only when exactly one unique ISIN/symbol matches the normalized name and no newer/conflicting official roster observation contradicts it.
- Record `resolution=RESOLVED_OFFICIAL_NAME_MATCH_RETROSPECTIVE` with matched symbol/ISIN, evidence date/digest, and explicit `decision_time_proven=false` (because retained raw Bhavcopy starts 2011-06-22 and later roster evidence is retrospective); unmatched or ambiguous rows remain `UNRESOLVED_SYMBOL`/`AMBIGUOUS_NAME_MATCH` with counts and reason. Never guess from current lists, ticker reuse, partial names or later company renames without explicit official alias evidence.
- Original pre-2015 extraction and release artifacts remain unchanged; emit a separate resolution ledger/CSV keyed by original row identity.

### 4. Explicit succession evidence

- For the retained Dixon evidence, verify and emit a structured link: symbol `DIXON`, predecessor ISIN `INE935N01012` → successor ISIN `INE935N01020`, reason `FACE_VALUE_SPLIT_1_TO_5`, record date/issuer filing date `2021-03-19`/`2021-03-08`, exchange circular date `2021-03-16`, ex-date `2021-03-18`, effective date `2021-03-19`, source digests. Preserve exact source wording if effective/ex-date fields differ; never silently resolve conflicting dates.
- Support only explicit official documented evidence for further links; every other transition (including demerger placeholder symbols and symbol reuse) is reported as `SUCCESSION_UNRESOLVED` unless a verified official source states predecessor/successor terms. No inferred link from price history, name similarity or provider metadata.

### 5. Conflicts, precedence and outputs

- Precedence for a given dated observation: official roster (contains name+ISIN+symbol) > udiff Bhavcopy (name+ISIN+symbol) > legacy Bhavcopy (symbol+ISIN, no name). Conflicting official observations at the same date are explicit `CONFLICT` rows/counts; never pick silently. Retain all source digests.
- JSON summary is deterministic sorted-key LF-terminated schema `historical-security-identity@v1` containing: input digests/coverage, observation/transition counts, conflict counts, pre-2015 resolution counts by year/status, succession links, gap reasons, and artifact digests. CSV contains only public identity transition/resolution rows (symbols/ISINs/company names/dates/source digests) — no full daily roster dumps, no absolute/private paths, credentials or wall-clock timestamps. CLI stdout prints only sanitized status/counts; failures sanitized; deterministic repeated runs byte-identical when inputs unchanged.

## Tests-first and acceptance

- Tests-first synthetic RED/GREEN logs retained in private cache. Cover legacy/udiff parsing, sidecar/hash/tamper/symlink rejection, blank ISIN, series filtering, duplicate/overlapping symbols/ISINs, name normalization, trusted roster capture validation, official notice row inputs, unique/ambiguous/unmatched pre-2015 resolution with retrospective labels, Dixon evidence validation/text mismatch/tamper, conflict precedence, deterministic JSON/CSV/gaps, output containment/sanitized errors, input immutability.
- Local checks: focused new tests; full `tests/historical_evaluation`; coordinator full `tests/portfolio`; repo-wide ruff format/check, vulture, local Pyright (host Node + project Python), `git diff --check`, modes `0644`.
- Real read-only run on retained data root: record sanitized counts (sessions/ISINs/symbols, transitions, conflicts, pre-2015 resolved/unresolved of 24, Dixon link verified, gaps/hashes), repeat determinism, no absolute/private paths/raw roster dumps, and update this PRD/roadmap/long-horizon PRD. No baseline/strategy/policy/backtest change.

## Delivery gates

- One code PR from `main`; coordinator docs/artifacts only; DeepSeek V4.1 `#max` writer implements tests-first code/tests; two fresh independent DeepSeek V4.1 `#max` reviewers (functional/domain and security/privacy/provenance) review the exact clean candidate; batch corrections; mark ready once after both `APPROVE`; single hosted Quality CI, exact-tree merge/main CI, private OCI verification, closeout. `#561` and G09 `#332` stay OPEN/`In Progress`; PR `#577` untouched; no closing keywords near `#561`.
- Preserve all existing data-root and Phase 2.2/2.3a/2.3b artifacts; no baseline, strategy, policy, paper/live/broker, provider or workflow change.
