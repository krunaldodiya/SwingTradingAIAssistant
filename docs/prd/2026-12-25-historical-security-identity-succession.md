# Phase 2.4 historical security identity and succession evidence ledger

25 December 2026 IST · Status: implementation and real verification recorded (pre-review corrected candidate)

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
- Deterministic public artifacts under `research/rotation_challenger/`: `historical_security_identity_2026-12-25.json`, `historical_security_identity_transitions_2026-12-25.csv`, `historical_security_identity_pre2015_resolutions_2026-12-25.csv`, `historical_security_identity_gaps_2026-12-25.json`; update this PRD/roadmap/long-horizon PRD with real verification.
- One docs/implementation PR flow from `main` with same governance as Phase 2.3b.

Out of scope / unchanged:

- No broker/order/GTT/paper/live action, credentials, private account data, paid provider, network call, or data-root mutation.
- No changes to existing Phase 2.2/2.3a/2.3b artifacts, notice ledger, membership ledger, baseline prices/costs, strategy/profile/policy, governance workflows or lockfiles.
- No claim of point-in-time identity proof where evidence is later-observed/retrospective; no symbol/ISIN guess, current-list backfill, ticker-reuse assumption or economic succession inference from price/name similarity alone.
- No corporate-action entitlement accounting, delisting proceeds, authoritative calendar or sector history implementation; those remain Phase 2.5–2.6.
- No external-reference adoption; only verified official evidence enters this ledger.

## Required evidence contract

### 1. Inputs and validation

- Explicit CLI `build --data-root <root> --output-json <file> [--output-transitions <file>] [--output-resolutions <file>] [--output-gaps <file>]`; outputs must be outside the data root and never overwrite inputs; read-only access, no network.
- **Bhavcopy:** enumerate `bhavcopy-raw/source=nse-cm/format=legacy/session=YYYY-MM-DD/*.zip` and `format=udiff/session=YYYY-MM-DD/*.zip`, requiring strict sidecar JSON (`schema`, `session`, `format`, `sha256`, URL) and matching raw ZIP SHA-256; reject symlinks/tampered/duplicate/out-of-range sessions. Parse EQ/BE series rows only; legacy columns `SYMBOL,SERIES,...,ISIN` (optional blank ISIN; no company name), udiff columns including `TckrSymb`, `SctySrs`, `ISIN`, `FinInstrmNm`. Validate valid ISIN pattern and non-empty symbol. If pre-2011-06-22 or 2010 data is absent, report explicit `UNAVAILABLE_PRE_2011_06_22`; never infer from other sources.
- **Constituent captures/rosters:** read validated official v2/archived/same-session roster CSVs from explicit data-root paths, reusing the released capture validators (v2 preamble/raw `.raw` receipt schema/hash/date; archived receipt variants without a `schema` key; same-session base64 CSV JSON) and roster header `Company Name,Industry,Symbol,Series,ISIN Code`; use rows as dated official observations (at capture/effective date). Do not admit current/static snapshots or third-party rosters as official identity evidence. Retained monthly report JSON receipts are validated symbol-only coverage and are not used for company-name evidence in this milestone (monthly PDFs are not used for identity names).
- **Notices:** read the released combined notice ledger and pre-2015 extraction only after validating their exact headers/dates/actions; do not mutate them or promote membership proof beyond the released ledger's states.
- **Explicit succession evidence:** validate the two retained official Dixon PDFs and their JSON receipts (`issuer-record-date-...json`, `mse-isin-circular-...json`) by source URL allowlist, SHA-256, PDF presence and bounded text extraction (`pdftotext -layout`); record exact old/new ISIN, symbol, ratio/effective dates and the circular's ex-date vs effective date wording without normalization that hides disagreement.

### 2. Identity observations and transitions

- Canonical observation record: `{source_kind: bhavcopy_legacy|bhavcopy_udiff|official_roster, session_or_effective_date, symbol, series, isin|null, company_name|null, source_digest}`. Normalize company names only for matching (casefold, strip punctuation/whitespace, expand/collapse Ltd/Limited/&/and deterministically) while preserving the original text in evidence.
- Build per-ISIN observed symbol/name intervals and per-symbol observed ISIN intervals over retained sessions/dates. Report:
  - unique ISINs, symbols and normalized company names; sessions/dates covered; rows with missing ISIN/name/series;
  - **ISIN→multiple symbols** transitions with first/last dates and counts;
  - **symbol→multiple ISINs** transitions with dates and overlap/conflict flags (overlapping different ISINs for same symbol/session are conflicts, not clean handoffs);
  - **name→multiple symbols/ISINs** from official dated roster names and udiff Bhavcopy `FinInstrmNm` names only; ambiguous names remain flagged;
  - transitions separated by observed date gaps; never fill missing dates/identities with later or current values.
- Identity observations do not by themselves prove economic succession, index membership or point-in-time availability; summary observations and observed transition/conflict rows carry the `OBSERVED_OFFICIAL_IDENTITY` label, while the dedicated explicit succession link is separately labeled `EXPLICIT_OFFICIAL_SUCCESSION`.

### 3. Pre-2015 notice symbol resolution

- For each unresolved-symbol row in `historical_membership_notices_pre2015.csv` (24 rows: 2010 8, 2011 16), normalize the notice `company_name` and match against official dated roster and udiff Bhavcopy company names with date/evidence constraints. A resolution is allowed only when exactly one unique ISIN/symbol matches the normalized name and no newer/conflicting official observation contradicts it.
- Record `resolution=RESOLVED_OFFICIAL_NAME_MATCH_RETROSPECTIVE` with matched symbol/ISIN, evidence date/digest, and explicit `decision_time_proven=false` (because retained raw Bhavcopy starts 2011-06-22 and later roster evidence is retrospective); unmatched or ambiguous rows remain `UNRESOLVED_SYMBOL`/`AMBIGUOUS_NAME_MATCH` with counts and reason. Never guess from current lists, ticker reuse, partial names or later company renames without explicit official alias evidence.
- Original pre-2015 extraction and release artifacts remain unchanged; emit a separate resolution ledger/CSV keyed by original row identity.

### 4. Explicit succession evidence

- For the retained Dixon evidence, verify and emit a structured link: symbol `DIXON`, predecessor ISIN `INE935N01012` → successor ISIN `INE935N01020`, reason `FACE_VALUE_SPLIT_1_TO_5`, record date/issuer filing date `2021-03-19`/`2021-03-08`, exchange circular date `2021-03-16`, ex-date `2021-03-18`, effective date `2021-03-19`, source digests. Preserve exact source wording if effective/ex-date fields differ; never silently resolve conflicting dates.
- Support only explicit official documented evidence for further links; every other transition (including demerger placeholder symbols and symbol reuse) is reported as `SUCCESSION_UNRESOLVED` unless a verified official source states predecessor/successor terms. No inferred link from price history, name similarity or provider metadata.

### 5. Conflicts, precedence and outputs

- Precedence for a given dated observation: official roster (contains name+ISIN+symbol) > udiff Bhavcopy (name+ISIN+symbol) > legacy Bhavcopy (symbol+ISIN, no name). Conflicting official observations at the same date are explicit `CONFLICT` rows/counts; never pick silently. Conflict rows preserve sorted unique original company-name strings, and pair display names select the highest-precedence source kind and join sorted originals at that kind. Retain all source digests.
- JSON summary is deterministic sorted-key LF-terminated schema `historical-security-identity@v1` containing: input digests/coverage, observation/transition counts, `evidence_label` (`OBSERVED_OFFICIAL_IDENTITY`) and `by_evidence_label` counts, conflict counts, pre-2015 resolution counts by year/status, succession links, gap reasons, and artifact digests. CSV contains only public identity transition/resolution rows (symbols/ISINs/company names/dates/source digests/`evidence_label`) — no full daily roster dumps, no absolute/private paths, credentials or wall-clock timestamps. CLI stdout prints only sanitized status/counts; failures sanitized; deterministic repeated runs byte-identical when inputs unchanged.

## Tests-first and acceptance

- Tests-first synthetic RED/GREEN logs retained in private cache. Cover legacy/udiff parsing, sidecar/hash/tamper/symlink rejection, blank ISIN, series filtering, duplicate/overlapping symbols/ISINs, name normalization, trusted roster capture validation, official notice row inputs, unique/ambiguous/unmatched pre-2015 resolution with retrospective labels, Dixon evidence validation/text mismatch/tamper, conflict precedence, deterministic JSON/CSV/gaps, output containment/sanitized errors, input immutability.
- Local checks: focused new tests; full `tests/historical_evaluation`; coordinator full `tests/portfolio`; repo-wide ruff format/check, vulture, local Pyright (host Node + project Python), `git diff --check`, modes `0644`.
- Real read-only run on retained data root: record sanitized counts (sessions/ISINs/symbols, transitions, conflicts, pre-2015 resolved/unresolved of 24, Dixon link verified, gaps/hashes), repeat determinism, no absolute/private paths/raw roster dumps, and update this PRD/roadmap/long-horizon PRD. No baseline/strategy/policy/backtest change.

## Delivery gates

- One code PR from `main`; coordinator docs/artifacts only; DeepSeek V4.1 `#max` writer implements tests-first code/tests; two fresh independent DeepSeek V4.1 `#max` reviewers (functional/domain and security/privacy/provenance) review the exact clean candidate; batch corrections; mark ready once after both `APPROVE`; single hosted Quality CI, exact-tree merge/main CI, private OCI verification, closeout. `#561` and G09 `#332` stay OPEN/`In Progress`; PR `#577` untouched; no closing keywords near `#561`.
- Preserve all existing data-root and Phase 2.2/2.3a/2.3b artifacts; no baseline, strategy, policy, paper/live/broker, provider or workflow change.

## Implementation and real verification record (pre-review corrected candidate)

- **Base and commits.** Base `main` `5f5bc95a76d7cf7a852c82684ca17f793c7a72dd` (Phase 2.4 PRD merge). Initial tests commit `e980bef0`; production utility commit `6b1605ee`; initial docs/artifacts commit `50285d07`; one batched correction round after independent functional review: tests commit `e7fb911b`, production commit `6989357f`; final coordinator docs/artifacts commit follows. Only the new utility/tests, four public evidence artifacts and coordinator docs changed; no baseline, strategy, policy, prices, actions, calendars, sectors, broker or data-root existing-file change occurred.
- **Tests-first evidence.** Initial focused RED `p24-identity-red.log` failed on import before implementation; GREEN `p24-identity-green.log`: **144 passed**. Correction round RED `p24-identity-corr-red.log`: **8 failed, 143 passed**; GREEN `p24-identity-corr-green.log`: **151 passed**. Full `tests/historical_evaluation`: **1,107 passed**; coordinator full `tests/portfolio`: **3,694 passed**; repo-wide `ruff format --check .`, `ruff check --no-cache .`, `vulture src --min-confidence 80` and module vulture, Pyright (project config; module full check with host Node + project Python), `git diff --check` and modes `0644` clean.
- **Real read-only run (deterministic; 54.07 s / ~75.6 MB max RSS; second run 54.83 s).** Parsed **3,845 Bhavcopy sessions** (`2011-06-22..2023-12-29` legacy 3,104; `2024-01-01..2026-12-24` udiff 741), **6,857,384 rows** (`legacy 5,067,601`, `udiff 1,789,783`) and validated **39 official roster captures** (17 v2, 14 archived, 8 same-session; 16,530 roster observations). Total identity observations **6,873,914**; unique **4,550 ISINs**, **4,446 symbols**, **3,844 normalized company names**; **0** missing/invalid ISIN; legacy 5,067,601 rows lack company name. Monthly receipts validated: 172 (94 full dated symbol-only, 58 archive-without report, 20 invalid); **0** used for identity/name evidence. Summary `observations.evidence_label` is `OBSERVED_OFFICIAL_IDENTITY`; 4,289 observed/conflict transition rows carry that label and the one dedicated explicit link row is labeled `EXPLICIT_OFFICIAL_SUCCESSION` (`by_evidence_label`).
- **Pre-2015 resolution (554 rows validated; 24 originally unresolved: 2010 8, 2011 16).** **13** resolved as `RESOLVED_OFFICIAL_NAME_MATCH_RETROSPECTIVE` (2010:5, 2011:8; all `decision_time_proven=false`), **2** `AMBIGUOUS_NAME_MATCH` (`JK Tyre & Industries Ltd.`, `Zydus Wellness Ltd.`), **9** `UNRESOLVED_SYMBOL`. Evidence dates/digests retained per row; original notice/extraction artifacts unchanged.
- **Transitions, conflicts and correction round.** **4,290** rows: 543 `ISIN_MULTIPLE_SYMBOLS` (468 clusters), 647 `SYMBOL_MULTIPLE_ISINS` (600 clusters), 176 `NAME_MULTIPLE_SYMBOLS` (157 names), 467 `NAME_MULTIPLE_ISINS` (424 names), 1 `ISIN_SYMBOL_CONFLICT` (`DCB|DCBBANK` sharing `INE503A01015` on 2014-01-22), 2,455 same-date `COMPANY_NAME_CONFLICT` (roster legal names vs udiff abbreviated names), and 1 dedicated explicit Dixon succession row. Identity conflicts total **2,456** (2,455 source name-wording differences + 1 ISIN/symbol overlap); no symbol/different-ISIN conflict. Conflict rows retain sorted unique original company-name strings (e.g. DCB/DCBBANK includes `Development Credit Bank Ltd`; AADHARHFC includes both `AADHAR HOUSING FINANCE L` and `Aadhar Housing Finance Ltd.`), nullable/blank/invalid ISIN inputs are total-order safe, and pair display names use roster > udiff precedence (DIXON shows the roster legal name `Dixon Technologies (India) Ltd.` rather than the udiff short name). `by_succession_status`: **3** `EXPLICIT_OFFICIAL_SUCCESSION` rows (dedicated link plus DIXON `SYMBOL_MULTIPLE_ISINS` and `NAME_MULTIPLE_ISINS`) and **4,287** `SUCCESSION_UNRESOLVED` rows (including 2,456 conflict rows; 17 DIXON same-date name-wording conflicts; 4,270 non-DIXON rows). No other economic succession is inferred.
- **Explicit succession verified from both retained official documents/receipts.** `DIXON` `INE935N01012 -> INE935N01020`, `FACE_VALUE_SPLIT_1_TO_5`, issuer filing `2021-03-08`, record date `2021-03-19`, exchange circular `2021-03-16`, ex-date `2021-03-18`, w.e.f. `2021-03-19`; exact source wording/digests retained. Gaps (`8` reasons): `UNAVAILABLE_PRE_2011_06_22` (1), `COMPANY_NAME_UNAVAILABLE` (5,067,601), `PRE2015_AMBIGUOUS_NAME_MATCH` (2), `PRE2015_UNRESOLVED_SYMBOL` (9), `IDENTITY_CONFLICT_COMPANY_NAME_CONFLICT` (2,455), `IDENTITY_CONFLICT_ISIN_SYMBOL_CONFLICT` (1), `SUCCESSION_UNRESOLVED` (4,287), and `MONTHLY_REPORT_SYMBOL_ONLY_NOT_USED_FOR_IDENTITY` (94).
- **Public artifacts (all deterministic byte-identical on repeat).** Summary JSON `historical_security_identity_2026-12-25.json` SHA-256 `1e3aa6223a90ae4525be31d6565e02c11423e272b0cf1ebb693c38496432995d` (9,491 bytes); transitions CSV SHA-256 `e7238622b2e32cc6a453ca4bdae53560f036db870559eda14405411710928432` (2,126,458 bytes; retains original conflict text); pre-2015 resolutions CSV SHA-256 `e523a2e3b5a00b56c6f95f20ae0c241bc177838a6b3cbe2e93e1f1ff9ff76971` (7,815 bytes); gaps JSON SHA-256 `31e54c9b31a38c4620d9f18bdac288581e6e8fea8fea8e3ca45fdc09bd98dfa1` (20,819 bytes). No absolute/private paths, credentials, raw daily roster dumps, CRLF or wall-clock timestamps; inputs unchanged (notice hashes match released values). No baseline/strategy/policy/backtest/promotion change; 2010–2026 backtest remains blocked pending Phase 2.5–2.9.
- **Final review/CI/OCI release receipt** remains to be appended after independent exact-candidate review, single hosted Quality CI, exact-tree merge/main CI and private OCI verification.
