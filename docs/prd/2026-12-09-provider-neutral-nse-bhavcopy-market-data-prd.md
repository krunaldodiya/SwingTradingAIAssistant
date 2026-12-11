# PRD: Provider-Neutral Daily Market Data and Official NSE Bhavcopy Cutover

Status: **Phase 1 delivered — full Nifty 200 parity PASS; Phase 2 in progress**
Date: 2026-12-09
Execution: autonomous under the goal brief; routine work does not require per-step owner approval. Phase 1 and Phase 2 are pre-authorized within this scope.
Base Revision: `c75be123` (`main`, post-PR #503)
Owner: Repository Owner (`krunaldodiya`)
Tracking Issue: [#504](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/504)
Scope: Replace the paid BharatStock daily-price dependency with an official NSE bhavcopy adapter behind a provider-neutral daily market-data boundary. Preserve raw OHLCV, split/bonus `adjusted_close` and `adjustment_factor`, identity continuity, existing evidence, reports, and research contracts. No strategy change, no live pre-open execution check, no order placement, and no new paid data vendor.
Governing Policy: [`docs/mandatory-agent-instructions.md`](../mandatory-agent-instructions.md) and [`docs/architecture-freeze-v1.md`](../architecture-freeze-v1.md).
Builds On:
- [`docs/plans/22-provider-neutral-adjusted-daily-close-contract.md`](../plans/22-provider-neutral-adjusted-daily-close-contract.md)
- [`docs/plans/33-efficient-continuous-nifty100-capture-contract.md`](../plans/33-efficient-continuous-nifty100-capture-contract.md)
- [`docs/plans/81-g09-decision-opportunity-grading.md`](../plans/81-g09-decision-opportunity-grading.md)
- [`docs/prd/download-decoupling-prd.md`](download-decoupling-prd.md)
- [`docs/prd/2026-12-08-multi-year-daily-downloader-and-hybrid-eval-prd.md`](2026-12-08-multi-year-daily-downloader-and-hybrid-eval-prd.md)

---

## 1. Problem Statement

### 1.1 Paid dependency with a narrow data role

The repository uses exactly two BharatStock REST endpoints:

| Endpoint | Purpose |
|---|---|
| `GET /v1/stocks/{isin}?exchange=NSE` | Resolve and validate ISIN, exchange, and symbol identity |
| `GET /v1/stocks/{isin}/prices?exchange=NSE&from=…&to=…&page=…&page_size=1000` | Paginated daily OHLCV |

Those calls are used by the multi-year downloader, the daily capture preflight, the scan/research path, and several handoff models. The paid subscription exists to obtain exchange end-of-day OHLCV that NSE publishes directly.

### 1.2 Provider-specific coupling

The provider-neutral `DailyCandleProvider` boundary already exists, but the live path does not consistently use it:

- `equity_data_downloader/core.py` hardcodes `BharatStockClient` and the BharatStock endpoint.
- `bharatstock_capture.py`, `adjusted_daily/service_v3.py`, `swing_analysis.py`, `stock_eligibility_v3.py`, `agent_cohort_context.py`, and `current_stock_research_v2.py` import BharatStock-specific clients and value types.
- `scripts/backfill_daily_ohlcv.py` can build `bharatstock` and `upstox` providers, but the daily scan and the multi-year store are still BharatStock-first.
- `walkforward_eval.py` can read `provider=bharatstock` and `provider=upstox`, but no Upstox daily store exists.

This coupling is the real blocker to switching providers cheaply.

### 1.3 Identity continuity is not free

A seven-session parity sample from 2023–2026 found **zero OHLCV mismatches** between the retained BharatStock store and official NSE bhavcopy for every overlapping row. However, ISINs are not stable across the window:

| Symbol | 2023 bhavcopy ISIN | Current ISIN |
|---|---|---|
| KOTAKBANK | `INE237A01028` | `INE237A01036` |
| BAJFINANCE | `INE296A01024` | `INE296A01032` |
| HAL | `INE066F01012` | `INE066F01020` |
| VBL | `INE200M01013` | `INE200M01039` (after two changes) |
| SHRIRAMFIN | `INE721A01013` | `INE721A01047` |

Sixteen of seventeen sampled Nifty 200 names changed ISIN during the window. Symbol renames also exist, for example `IIFLWAM` → `360ONE`.

BharatStock currently hides this by returning a security's full history under its current ISIN. A naive NSE bhavcopy join on the current ISIN would silently drop those members. That is a survivorship and selection defect, not an acceptable data gap.

### 1.4 Why the official source is the right target

- NSE bhavcopy is the original source BharatStock itself cites for prices.
- It is free and requires no API key.
- It contains ISIN, symbol, series, OHLC, and volume.
- It provides stronger provenance: the exact official file can be retained.
- It reduces the daily request count from roughly 400–800 provider calls to about one file per session.

### 1.5 Why not simply switch to Upstox

Upstox is a valid free broker API and an adapter already exists. It is not the chosen primary for this cutover because:

- its daily adapter produces a split/bonus-adjusted series, while the current reports use source-reported raw prices;
- it needs an OAuth token, retained instrument snapshots, and retained corporate-action evidence;
- switching today would change the historical basis before parity is established.

The provider-neutral design keeps Upstox available as a later fallback without making it the default.

### 1.6 Adjusted close is a live dependency, not an unused field

The paid subscription is not only for raw candles. The G09 decision-opportunity
grader uses `adjusted_close` from the retained capture revision:

- when every used row has `adjusted_close`, it uses that value and the implied
  factor `adjusted_close / close` for the high, so a split or bonus inside the
  window cannot create a false touch or a false reversal;
- when no used row has `adjusted_close`, it falls back to `SOURCE_REPORTED` raw
  prices;
- a mix of adjusted and unadjusted rows fails with
  `MIXED_ADJUSTMENT_EVIDENCE`.

The walk-forward evaluator currently uses raw `close`, not `adjusted_close`.
That is a separate basis and must not be changed silently.

The official NSE corporate-actions API reproduces the observed BharatStock
split/bonus factors for the sampled ISIN-changed names:

| Symbol | NSE events after 2023-01-02 | Derived factor | BharatStock factor |
|---|---|---:|---:|
| VBL | Face value 10→5, then 5→2 | 0.20 | 0.20 |
| KOTAKBANK | Face value 5→1 | 0.20 | 0.20 |
| BAJFINANCE | Bonus 4:1 + face value 2→1 | 0.10 | 0.10 |
| HAL | Face value 10→5 | 0.50 | 0.50 |
| SHRIRAMFIN | Face value 10→2 | 0.20 | 0.20 |

A raw-only NSE adapter would therefore degrade G09 from `ADJUSTED` to
`SOURCE_REPORTED`. The NSE adapter must include the corporate-action adjustment
layer to be a true replacement.

### 1.7 The reference raw series is not consistently raw

A live sample of 20 Nifty 200 names across 12 sessions (240 bars) compared the
new NSE adapter with the retained BharatStock store:

| Check | Result |
|---|---|
| Adjusted close matches | **240 / 240** |
| Exact raw OHLCV matches | 238 / 240 |
| Explained reference scaling | 2 / 240 |
| Unexplained raw mismatches | **0** |
| Errors / missing reference rows | 0 |

The two exceptions are both KOTAKBANK around its 5:1 face-value split. On one
row the reference volume is inverse-scaled while its factor is `0.2`; on
another row the reference OHLC and volume are already split-scaled while its
reported factor is `1.0`. The NSE adapter reports raw exchange OHLCV and a
consistent computed `adjusted_close`.

Implication: BharatStock's `close` and volume are not a single raw basis across
all rows, and its factor is not reliable on every recent row. The adjusted close
is the stable economic comparison. The parity gate must classify these
reference-side scalings explicitly; they are not NSE defects.

The walk-forward evaluator currently uses raw `close`. Because the reference raw
series is inconsistent, a cutover may change the evaluator's raw inputs for
split-affected names. A baseline-vs-new comparison is mandatory. Moving the
evaluator to a consistent adjusted basis is a separate, versioned decision and
is not silently included in this phase.

### 1.8 Full Phase 1 parity result

The full Nifty 200 parity run completed on 2026-12-09:

| Check | Result |
|---|---:|
| Universe | 200 Nifty 200 symbols |
| Reference rows | 184,902 |
| Candidate rows | 186,044 |
| Matched | 184,902 |
| Missing in candidate | **0** |
| Raw mismatches | **0** |
| Reference-scaled raw/volume fields | 50 |
| Adjusted closes compared | 184,902 |
| Adjusted mismatches | **0** |
| Reference missing adjustments | 559 |
| Candidate-only rows | 1,142 |

**Status: PASS** for the Nifty 200 target universe.

The reference store contains 497 symbols. Its extra 297 symbols contribute
7,425 rows outside the Nifty 200 target; they are excluded from this parity
report and are not a candidate defect. The 559 reference missing adjustments
are CONCOR and TECHM rows where the reference factor is `1.0` but a later
bonus/split explains the candidate adjustment. The 1,142 candidate-only rows
are BE-series or special-session coverage that the reference lacks.

The retained report is
`nse-bhavcopy-parity-phase1.json` and the summary is
`nse-bhavcopy-parity-phase1.md` in the private comparison library.

---

## 2. Goals and Non-Goals

### 2.1 Goals

1. Make the daily market-data boundary genuinely provider-neutral. Consumers depend on one service contract, never on a provider-specific client or value type.
2. Add an official NSE bhavcopy adapter that acquires NSE `EQ` daily OHLCV for 2023–2026 and beyond.
3. Resolve identity continuity across ISIN changes and symbol renames with retained evidence, and fail closed when identity is ambiguous.
4. Preserve exact raw OHLCV parity with the retained BharatStock store for the existing evaluation window.
5. Preserve split/bonus `adjusted_close` and `adjustment_factor` from official NSE corporate actions, with `as_of`-versioned evidence.
6. Keep the G09 `ADJUSTED` basis and the evaluator's existing raw basis separate; never mix them in one store or one calculation.
7. Retain raw source bytes, corporate-action evidence, digests, URLs, retrieval times, provider, price basis, volume basis, and adjustment basis.
8. Cut the multi-year store, evaluator, and reports over to `provider=nse-bhavcopy`.
9. Migrate the daily capture, scan, and research consumers to the neutral service.
10. Adopt a single automated after-close research timer at 16:45 IST with a 17:30 IST research target and an explicit readiness check.
11. Remove the paid BharatStock requirement, then retire its adapter and secret.

### 2.2 Non-Goals

- No change to strategy logic, signal rules, scoring, thresholds, risk policy, or portfolio construction.
- No fabricated bars, sessions, ISINs, symbols, corporate actions, or membership snapshots.
- No silent provider fallback or mixing of providers, price bases, or adjustment bases.
- No deletion or relabelling of existing BharatStock, Upstox, or Yahoo evidence.
- No new paid data vendor.
- No broker order placement, live trading, or financial advice.
- No attempt to evade NSE access controls, rate limits, or terms.
- No dividend, rights, demerger, or total-return adjustment. Split/bonus adjustment is required and is not optional.
- No live pre-open execution check.
- No change to the evaluator's raw basis in Phase 1. A separate versioned adjusted comparison may follow.
- No timer or schedule change in Phase 1. The single 16:45/17:30 research timer is Phase 2.

---

## 3. Architecture

### 3.1 Layering

```text
Consumers
  equity_data_downloader
  backfill / capture scripts
  walkforward_eval / reports
  scan / research / handoff services
        |
        v
Provider-neutral daily market-data service
  DailyMarketDataService (protocol)
  DailyHistory envelope
  DailyProviderBar (neutral bar)
        |
        v
Adapters
  nse-bhavcopy   (new primary)
  bharatstock    (existing, retained until Phase 3)
  upstox         (existing, optional fallback)
        |
        v
Retained evidence
  raw source bytes + digest + URL + retrieved_at
  parsed Parquet store under provider=<id>
```

The service must not import strategy, portfolio, or provider-specific modules. Adapters must not import consumers.

### 3.2 Neutral service contract

The existing `DailyCandleProvider` protocol remains the bar-level seam. Add a provenance envelope so callers no longer need provider-specific history types:

```python
@dataclass(frozen=True, slots=True)
class DailyHistory:
    provider_id: str
    source: str
    price_basis: str
    volume_basis: str
    adjustment_basis: str
    as_of: date
    instrument: CanonicalEquityInstrument
    bars: tuple[DailyProviderBar, ...]
    retrieved_at: datetime
    source_digests: tuple[str, ...]
    request_count: int
    identity_evidence_sha256: str | None
    corporate_action_evidence_sha256: str | None


class DailyMarketDataService(Protocol):
    service_id: str

    def history(
        self,
        instrument: CanonicalEquityInstrument,
        start: date,
        end: date,
        *,
        expected_sessions: tuple[date, ...] | None = None,
    ) -> DailyHistory: ...
```

Implementation rules:

- `DailyProviderBar` is the only bar type passed to consumers.
- Provider-specific types (`BharatStockHistory`, `BharatStockDailyPrice`) must not cross the service boundary.
- A compatibility adapter may translate existing BharatStock values during migration, but it must live inside the BharatStock adapter.
- Callers select a provider by stable ID through the registry or configuration.
- No caller branches on a provider ID for business logic.
- `adjusted_close` and `adjustment_factor` are present on every bar when
  corporate-action evidence is available. Raw `open/high/low/close` remain the
  source-reported exchange values. The two bases are stored separately.

### 3.3 Provider selection

Extend the existing registry:

```text
daily_candle_provider.py
  provider_id: "nse-bhavcopy" | "bharatstock" | "upstox"
```

Configuration precedence:

1. explicit `--provider` flag;
2. environment variable (`SWING_DAILY_PROVIDER`);
3. approved default.

The default flips to `nse-bhavcopy` only after the parity gate in section 9 passes. BharatStock remains selectable until Phase 3.

### 3.4 Consumer migration

Phase 1 (multi-year evidence path):

- `equity_data_downloader/core.py`
- `scripts/backfill_daily_ohlcv.py`
- `walkforward_eval.py`
- monthly report generation

Phase 2 (live path):

- `bharatstock_capture.py`
- `adjusted_daily/service_v3.py` successor
- `swing_analysis.py`
- `stock_eligibility_v3.py`
- `agent_cohort_context.py`
- `current_stock_research_v2.py`

Phase 2 requires a versioned successor to the BharatStock-specific V3 handoff. The existing V3 evidence keeps its original labels and identities.

---

## 4. Official NSE Source Contract

### 4.1 Files

| Period | URL pattern | Format |
|---|---|---|
| 2023-01-01 to 2023-12-31 | `https://nsearchives.nseindia.com/content/historical/EQUITIES/{YYYY}/{MMM}/cm{DD}{MMM}{YYYY}bhav.csv.zip` | Legacy CSV inside ZIP |
| 2024-01-01 onward | `https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{YYYYMMDD}_F_0000.csv.zip` | UDiFF CSV inside ZIP |
| Identity master | `https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv` | Current symbol ↔ ISIN master |
| Trading calendar | `https://www.nseindia.in/api/holiday-master?type=trading` | JSON holiday master |
| Corporate actions | `https://www.nseindia.in/api/corporates-corporateActions?index=equities&from_date=…&to_date=…` | JSON, required split/bonus adjustment evidence |

The adapter must treat URLs, formats, and availability as versioned source profiles. A format change fails closed with a typed error; it does not guess.

### 4.2 Parsing rules

Legacy format:

- require `SERIES` in `{"EQ", "BE"}`;
- require non-empty `ISIN`, `SYMBOL`, `OPEN`, `HIGH`, `LOW`, `CLOSE`, `TOTTRDQTY`;
- `TIMESTAMP` must match the requested session.

UDiFF format:

- require `SctySrs` in `{"EQ", "BE"}` and `FinInstrmTp == "STK"`;
- require non-empty `ISIN`, `TckrSymb`, `OpnPric`, `HghPric`, `LwPric`, `ClsPric`, `TtlTradgVol`;
- `TradDt` must match the requested session.

Both:

- parse decimals exactly, never through binary float;
- require `low <= min(open, close)` and `max(open, close) <= high`;
- require positive prices and non-negative integral volume;
- reject duplicate `(isin, session)` rows;
- reject rows whose session differs from the requested session;
- preserve the source ISIN and source symbol on every bar.

### 4.3 Publication timing

NSE publishes bhavcopy after the market close. The adapter must:

- return `SOURCE_NOT_PUBLISHED` when the file is absent or incomplete;
- retry only inside a bounded, caller-owned window;
- never substitute the previous session or another provider;
- record the observed publication time.

The 16:45 IST capture preflight and the 17:30 IST research runner must treat a
missing file as a readiness failure, not as a reason to use stale data.

The session fallback iterates every calendar date, not only weekdays, because
NSE occasionally holds special weekend sessions. A 404 identifies a non-trading
day; it is not a reason to skip an entire weekday range.

### 4.4 Access discipline

- one bounded request per session file;
- explicit `User-Agent`;
- no redirects to unrelated hosts;
- bounded body size before decompression;
- no parallel hammering;
- typed shared-failure stop on authentication, authorization, or rate-limit responses;
- no attempt to bypass NSE protections.

### 4.5 Corporate-action derivation

The adapter fetches official NSE corporate actions for the requested window and
retains the exact response evidence. It derives the split/bonus adjustment as
follows:

- filter to the requested symbol or ISIN and `series == "EQ"`;
- recognize face-value splits/sub-divisions and bonus events;
- combine multiple events on the same ex-date;
- ignore dividends, rights, demergers, and other event types;
- for a session, multiply the factors of every recognized event whose ex-date
  is strictly after that session and on or before the recorded `as_of` date;
- `adjusted_close = close * factor`; retain the factor separately;
- fail closed on an unknown event type, an unparsable ratio, or an unexplained
  adjusted/raw splice.

The adjustment is `as_of`-versioned. A later corporate action or NSE correction
creates a new evidence revision; it never silently rewrites an earlier run.

### 4.6 Availability and scheduling

The NSE UDiFF file is observed at **16:33 IST** (`Last-Modified` 11:03:02 UTC)
across sampled 2025–2026 sessions. The daily automation target is:

- 16:45 IST: one research timer starts the capture preflight;
- 16:45–17:30 IST: download, validate, retain, and write the capture receipt;
- 17:30 IST: research starts if the receipt is complete;
- if capture is still active at 17:30, wait a bounded window and then fail
  closed; no stale substitution;
- no fixed 20:30 wait and no separate post-market research timer.

Other required inputs (Upstox quotes, circuit limits, event evidence, calendar,
universe snapshot) share the same readiness gate. Research starts at the maximum
of their availability. The pre-market brief remains on demand; its timer is
removed or disabled in Phase 2. A later NSE correction is a new revision.

---

## 5. Identity Continuity

### 5.1 Evidence graph

As each daily file is ingested, record every observed `(symbol, isin, session)` tuple. Build a retained identity graph:

- nodes: `ISIN:<isin>` and `SYMBOL:<symbol>`;
- edge: `ISIN:<isin> — SYMBOL:<symbol>` for every observed daily row;
- connected components represent one security's observed identity history;
- every edge retains the source file digest and session.

This handles both observed cases:

- ISIN change with the same symbol (for example KOTAKBANK);
- symbol rename with the same ISIN (for example IIFLWAM → 360ONE).

### 5.2 Resolution order

For a canonical instrument and a requested session, resolve in this order:

1. exact source ISIN match for that session;
2. exact source symbol match for that session;
3. alias component match, when exactly one row exists in the component for that session;
4. otherwise fail with `IDENTITY_UNRESOLVED` or `IDENTITY_AMBIGUOUS`.

No fuzzy matching. No guessing. No silent omission.

### 5.3 Series handling

An NSE equity security may temporarily trade in the `BE` trade-to-trade
series. `BE` is valid equity price evidence and is admitted, with the source
series recorded separately. The adapter must:

- admit `EQ` and `BE`;
- reject `BZ` and other series with `SERIES_UNAVAILABLE`;
- fail only the dependent member/session, not the whole cohort;
- never substitute another series silently.

### 5.4 Current identity master

`EQUITY_L.csv` is used to validate the current canonical identity, not to rewrite historical ISINs. Historical rows keep the ISIN printed by the source file.

---

## 6. Storage and Provenance

### 6.1 Raw source store

Retain the exact downloaded bytes under the private storage root:

```text
<root>/bhavcopy-raw/
  source=nse-cm/
  format=legacy|udiff/
  session=YYYY-MM-DD/
    <sha256>.zip
    <sha256>.json
```

The sidecar records:

- source URL;
- HTTP status;
- retrieved_at in UTC;
- byte length and SHA-256;
- format profile and parser version;
- session;
- outcome.

Raw files are private and never committed to the public repository.

### 6.2 Parsed store

Write the neutral Parquet dataset under:

```text
<root>/adjusted_daily/provider=nse-bhavcopy/req=<request_sha256>/data.parquet
```

Schema extends the existing v1 columns with:

- `source_isin`;
- `source_symbol`;
- `source_series`;
- `source_adjusted_close`;
- `source_adjustment_factor`;
- `as_of`;
- `corporate_action_evidence_sha256`;
- `identity_evidence_sha256`;
- `source_profile`.

Request identity binds:

- provider ID and adapter version;
- ordered canonical instrument set;
- start and end sessions;
- source profile;
- price basis and volume basis;
- identity resolver version.

Existing `provider=bharatstock` and `provider=upstox` stores remain immutable.

### 6.3 Price and adjustment basis

- Raw analytical columns: `NSE_BHAVCOPY_SOURCE_REPORTED_OHLC`.
- Volume: `NSE_BHAVCOPY_SOURCE_REPORTED_VOLUME`.
- Split/bonus adjustment: `SPLIT_AND_BONUS_ADJUSTED`, with `adjusted_close` and
  `adjustment_factor` derived from official NSE corporate actions as of the
  recorded `as_of`.
- The walk-forward evaluator keeps reading raw `close`.
- The G09 grader keeps selecting `ADJUSTED` when `adjusted_close` exists.
- Raw and adjusted values are stored separately; no consumer may mix them in one
  calculation or one price series.

---

## 7. Functional Requirements

| ID | Requirement |
|---|---|
| FR1 | The daily market-data service is provider-neutral; consumers import no provider-specific client or value type. |
| FR2 | `nse-bhavcopy` is a registered adapter implementing the neutral contract. |
| FR3 | Both legacy and UDiFF formats are supported and versioned. |
| FR4 | Every bar preserves the source ISIN, source symbol, source series, and source digest. |
| FR5 | Identity continuity resolves ISIN changes and symbol renames from retained evidence. |
| FR6 | Unresolved, ambiguous, non-EQ, missing, or malformed rows fail explicitly and never fabricate data. |
| FR7 | Raw source bytes and sidecars are retained under the private storage root. |
| FR8 | The multi-year downloader can select `nse-bhavcopy` without changing its public API. |
| FR9 | `walkforward_eval.py` accepts `--provider nse-bhavcopy` and reads the new store. |
| FR10 | The monthly reports retain the required Month → Starting equity → Ending equity → Portfolio return format. |
| FR11 | The daily capture/scan/research path uses the neutral service; the BharatStock key is not required. |
| FR12 | The default provider flips only after the parity gate passes. |
| FR13 | BharatStock remains available as a non-default adapter until Phase 3, then is retired. |
| FR14 | No provider fallback mixes providers, price bases, or adjustment bases. |
| FR15 | Split/bonus `adjusted_close` and `adjustment_factor` are derived from official NSE corporate actions and retained with `as_of` evidence. |
| FR16 | The G09 grader keeps its `ADJUSTED` basis; the evaluator keeps its explicit raw basis; mixed evidence fails closed. |
| FR17 | Corporate-action evidence is versioned by `as_of`; later events or corrections create a new revision. |
| FR18 | Phase 2 adopts one research timer at 16:45 IST with a 17:30 IST research target and a readiness receipt. **2026-12-11 amendment:** the read-only pre-market projection timer is active at 08:30 IST; it does not capture or scan. |
| FR19 | No live pre-open execution check is added. |

---

## 8. Failure Semantics

| Condition | Outcome |
|---|---|
| Session file not published | `SOURCE_NOT_PUBLISHED`; bounded retry; no stale substitution |
| HTTP 401/403 | Shared `AUTHORIZATION` stop; no retry loop |
| HTTP 429 | Shared `RATE_LIMITED` stop; checkpoint and resume later |
| HTTP 5xx or timeout | Bounded retry; then `SOURCE_UNAVAILABLE` |
| Malformed ZIP/CSV | `SOURCE_INVALID`; retain bytes; fail the session |
| Missing ISIN or price | `ROW_INVALID`; fail that security/session |
| Duplicate ISIN/session | `DUPLICATE_SESSION`; fail the session |
| Non-EQ series | `SERIES_UNAVAILABLE`; fail that member/session |
| Identity ambiguous | `IDENTITY_AMBIGUOUS`; fail that member/session |
| Identity unresolved | `IDENTITY_UNRESOLVED`; fail that member/session |
| Missing expected session | `SESSION_MISSING`; fail that member only |
| Store write conflict | `PERSISTENCE_CONFLICT`; no overwrite |
| Corporate-action evidence unavailable | `CORPORATE_ACTION_UNAVAILABLE`; fail the adjusted fields, not the raw bar |
| Corporate-action event unparsable | `CORPORATE_ACTION_EVENT_INVALID`; fail closed |
| Adjustment splice unexplained | `UNVERIFIED_SPLICE`; fail that member |
| Adjustment basis mixed | `MIXED_ADJUSTMENT_EVIDENCE`; fail that calculation |

No failure may be converted into a synthetic bar or a different provider's value.

---

## 9. Cutover and Parity Gate

### 9.1 Pre-cutover

1. Build the neutral service and NSE adapter.
2. Ingest 2023–2026 into a separate `provider=nse-bhavcopy` store.
3. Run the parity harness against `provider=bharatstock`:
   - match by canonical identity and session;
   - compare open, high, low, close, and volume exactly;
   - compare `adjusted_close` and `adjustment_factor` for every row with
     corporate-action evidence;
   - report matched, mismatched, missing-in-NSE, missing-in-BharatStock, and
     identity-only differences;
   - require zero unexplained raw or adjusted mismatches;
   - require every identity-only difference to be explained by the alias graph.
4. Run the G09 grader and require the `ADJUSTED` basis, not a silent fallback.
5. Re-run the evaluator and monthly report generation on the new store.
6. Compare baseline vs new results before changing the default.

Raw parity passes when every differing row is classified as
`REFERENCE_RAW_SCALED`: the adjusted close matches and the reference/candidate
ratio equals the split/bonus factor for price fields or its inverse for volume.
An unexplained raw mismatch is a blocker. Adjusted-close parity is the economic
authority and must be exact.

No cutover is allowed on a raw-only parity pass. Both raw and adjusted parity
must pass, and the G09 basis must be preserved. Because the reference raw series
is inconsistent, the evaluator baseline must be rerun before cutover and any
result change must be explained. Moving the evaluator to an adjusted basis is a
separate versioned decision.

### 9.2 Cutover

Cutover proceeds automatically after both raw and adjusted parity pass and the
required repository, review, and hosted gates pass. No separate owner approval
is required for the in-scope cutover.

- Flip the default provider to `nse-bhavcopy`.
- Keep BharatStock selectable for one release as a rollback path.
- Remove `BHARATSTOCK_API_KEY` from the required runtime configuration.
- Cancel the paid subscription only after the live path no longer requires it.

### 9.3 Rollback

Rollback is a configuration change back to `provider=bharatstock`. Existing BharatStock parquet and session-cache data remain untouched. No destructive migration is allowed.

---

## 10. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| NSE blocks automated access | Bounded requests, explicit UA, no evasion, typed failure, manual retry window |
| NSE changes URLs or formats | Versioned source profiles, fail closed, parser fixtures, raw-byte retention |
| ISIN changes silently drop members | Identity graph, explicit parity report, fail-closed ambiguity |
| Symbol renames break joins | Alias graph plus retained source symbol |
| Non-EQ series | Explicit `SERIES_UNAVAILABLE`, no substitution |
| Missing session | Member-local failure, no fill |
| Publication delay | `SOURCE_NOT_PUBLISHED`, bounded wait, no stale substitution |
| Raw vs adjusted basis confusion | Separate price/adjustment basis labels; no mixed store |
| NSE terms or redistribution | Private raw storage, no raw data in the public repository |
| Accidental coupling | Import-boundary tests; no provider types in consumers |
| Report drift | Parity gate and baseline comparison before cutover |
| Corporate-action coverage or parsing gap | Retain exact events; allowlist split/bonus; fail closed on unknown; parity against BharatStock factors |
| Adjustment `as_of` drift | Version by `as_of`; new revision on later events; never overwrite |
| Raw evaluator limitation | Keep the raw basis explicit; plan a separate versioned adjusted comparison |
| G09 basis regression | Test `ADJUSTED` vs `SOURCE_REPORTED` and mixed-evidence failure |
| Reference raw/volume scaling | Classify `REFERENCE_RAW_SCALED`; adjusted close is the economic gate; rerun the baseline |
| Evaluator raw-basis drift | Compare baseline vs new; keep an adjusted-basis move as a separate versioned decision |

---

## 11. Acceptance Criteria and Test Matrix

### 11.1 Unit tests

- Legacy parser: valid row, filter, exact decimals, session mismatch, malformed fields.
- UDiFF parser: valid row, filter, exact decimals, session mismatch, malformed fields.
- OHLC envelope rejection.
- Duplicate `(isin, session)` rejection.
- Missing ISIN, symbol, or volume rejection.
- ZIP and CSV size bounds.
- Typed failure categories.

### 11.2 Identity tests

- ISIN change with stable symbol.
- Symbol rename with stable ISIN.
- Multiple changes in one component.
- Ambiguous component row.
- Unresolved identity.
- Non-EQ series.
- Current master mismatch.

### 11.3 Provenance tests

- Raw bytes and sidecar digest match.
- Source URL, retrieval time, and parser version retained.
- Request identity changes when provider, range, instruments, or source profile change.
- Re-read returns the same bars and evidence.

### 11.4 Corporate-action tests

- Bonus ratio, face-value split, and combined same-ex-date events.
- Dividend/rights/demerger ignored, not guessed.
- Unknown event type fails closed.
- `adjusted_close = close * factor`.
- Factor changes when `as_of` moves past a later event.
- Adjusted parity against BharatStock for the sampled ISIN-changed names.

### 11.5 G09 basis tests

- `ADJUSTED` when `adjusted_close` is present.
- `SOURCE_REPORTED` when it is absent.
- Mixed evidence fails with `MIXED_ADJUSTMENT_EVIDENCE`.
- A split/bonus-shaped window does not create a false touch or reversal.

### 11.6 Scheduling tests

- Capture starts at 16:45; research target is 17:30.
- Research waits for a complete capture receipt.
- Missing/stale data does not substitute.
- The pre-market projection timer is active at 08:30 IST; it is a read-only projection of the latest completed after-close pass. Post-market remains the primary research view.

### 11.7 Parity and end-to-end

- 2023–2026 parity report with zero unexplained raw OHLCV mismatches after
  `REFERENCE_RAW_SCALED` classification.
- 2023–2026 parity report with zero unexplained `adjusted_close`/factor mismatches.
- The 20-name × 12-session Phase 1 sample reproduces **240/240 adjusted closes**,
  238 exact raw bars, 2 explained reference scalings, and 0 errors.
- Full-cohort coverage report with no silent omissions.
- Backfill → Parquet → evaluator → monthly reports.
- Report folder format unchanged.
- G09 keeps the `ADJUSTED` basis on the new store.
- No `BHARATSTOCK_API_KEY` required in the new path.
- Provider switch to `bharatstock` still works during the rollback window.

### 11.8 Repository gates

- Focused tests and coverage.
- Ruff and pyright.
- Full repository gates.
- Independent functional/domain review.
- Independent security/privacy/provenance review.
- Hosted CI and required security checks.
- Exact-candidate review with clean worktree.

---

## 12. Phasing

### Phase 0 — Governance and Step 0 freeze

- This PRD.
- Issue #504.
- Step 0: PRD updated with adjusted-close, corporate-action, identity, schedule, and non-goal boundaries.
- Phase 1 approved and frozen on 2026-12-09.
- Implementation runs autonomously under the goal brief.

### Phase 1 — Multi-year evidence path (delivered — parity passed)

**In scope**

- Neutral service contract and provenance envelope.
- NSE bhavcopy adapter for legacy and UDiFF formats.
- Identity graph for ISIN changes and symbol renames.
- Corporate-action `adjusted_close` and `adjustment_factor`.
- Raw-byte and corporate-action evidence retention.
- Downloader and backfill wiring.
- Evaluator support for `provider=nse-bhavcopy`.
- Raw and adjusted parity harness and 2023–2026 parity report.

**Out of scope**

- Live scan/capture/research migration.
- Default provider flip and cutover.
- BharatStock removal.
- Evaluator basis change.
- Timer/schedule changes.
- Live pre-open execution check.

### Phase 2 — Live path and single research timer (in progress)

- Capture, scan, research, and handoff consumers move to the neutral service.
- Versioned successor to the BharatStock-specific V3 handoff.
- Daily preflight uses the NSE adapter.
- Single research timer: capture 16:45, research target 17:30, readiness check.
- Remove/disable the pre-market timer; post-market becomes the primary view.
- BharatStock key removed from required configuration.
- Timer and workflow docs updated; the canonical 20:00 rule is superseded.

### Phase 3 — Retirement

- BharatStock becomes non-default and then retired.
- Remove unused client, endpoint configuration, secret, and tests.
- Keep historical evidence readers and original labels.
- Cancel the paid subscription.

Upstox remains an optional adapter behind the same service boundary. It is not required for Phase 1 or Phase 2.

---

## 13. Open Questions

The following are resolved for Phase 1:

1. Phase 1 is the multi-year evidence path; live migration is Phase 2.
2. Raw bhavcopy files are retained for the full evaluated window under private storage.
3. The NSE adapter is NSE-only; no BSE bhavcopy.
4. Split/bonus adjusted close is required for G09; the evaluator keeps raw close in Phase 1; a separate versioned adjusted comparison may follow.
5. BharatStock remains a non-default adapter for one release, then retires.

Remaining before or during implementation:

6. Unusual corporate actions such as consolidation, demerger, or rights are ignored or fail closed unless separately approved.
7. The exact 16:45/17:30 times are validated by measured capture duration before the timer change ships.

---

## 14. Definition of Done

- The provider-neutral service is the only daily market-data dependency for the multi-year path and the live path.
- The NSE bhavcopy adapter passes the parity gate with zero unexplained raw OHLCV mismatches.
- The adapter also passes `adjusted_close`/`adjustment_factor` parity with zero unexplained differences.
- Identity continuity is evidence-backed and fails closed.
- Raw source bytes, corporate-action evidence, and provenance are retained and `as_of`-versioned.
- G09 keeps its `ADJUSTED` basis; the evaluator keeps its explicit raw basis.
- Reports regenerate with the required format.
- Phase 2 runs one research timer at 16:45 with a 17:30 research target and a readiness check.
- No live pre-open execution check is added.
- BharatStock is removed from the required runtime path and the paid subscription is no longer needed.
- All repository, review, and hosted gates pass on the exact candidate.
