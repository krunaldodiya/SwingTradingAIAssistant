# Beyond-16% CAGR roadmap — free-data layer, fast Polars engine, and asymmetric research

Date: 2026-12-29 IST
Status: **proposed roadmap PRD for owner review** — governed by open milestone issues #636 (Milestone A), #637 (Milestone B) and #638 (Milestone C). Docs-only; no engine, strategy, default, broker, order, GTT, schedule or live change is authorized by this PRD alone. Each milestone requires its own bounded implementation PR, exact-number parity/verification evidence, hosted CI, independent review and owner approval.

Governing context: [research findings ledger](../notes/2026-12-25-research-findings-ledger.md), [Issue #567 weakening monitor](../notes/2026-12-28-issue-567-weakening-monitor.md), [Issue #571 events/conditions feasibility](../notes/2026-12-29-issue-571-events-conditions-feasibility.md), [canonical backtest metrics PRD](2026-12-25-backtest-simulator-metrics-and-benchmark-analytics.md), [long-horizon swing research PRD](2026-12-15-long-horizon-swing-research-prd.md), [forward-paper shadow tracker PRD](2026-12-27-forward-paper-shadow-tracker.md) and [web application PRD](2026-12-23-swing-web-app.md).

## 1. Executive summary and honest reality check

### Current verified starting point

The current verified pure-equity CAGR leader is **`NOVOL25_RETAIN` / `GATE_RANK_NOVOL_PLUS_RETAIN`** on the corrected Nifty 500 Rotation-4 panel (`2015-01-01..2026-12-14`, `2,961` sessions, ₹`10,00,000`, 25/50 bps modeled round-trip costs). It remains **exploratory in-sample, `promotion: none`, shadow-tracked only**; it is not a live/default promotion and it does **not** satisfy the `<=25%` maximum-drawdown ceiling at either cost.

| Reference / contender | 25 bps CAGR / win / max DD / recovery | 50 bps CAGR / win / max DD / recovery | Evidence status |
|---|---|---|---|
| `NOVOL25_RETAIN` / `GATE_RANK_NOVOL_PLUS_RETAIN` | **16.18% / 46.74% / 26.07% / 413 sessions** | **14.21% / 44.93% / 27.34% / 426 sessions** | Verified pure-equity CAGR leader; exploratory in-sample, shadow-tracked (`promotion: none`); ex-2021 CAGR `10.49% / 8.79%`; fees `₹8.47L / ₹12.44L` |
| `BASELINE_R4` (frozen control) | 14.83% / 46.69% / 26.19% / 651 sessions | 12.43% / 44.71% / 28.80% / 700 sessions | Frozen formal control; not the current CAGR leader |
| `NOVOL15_CLENOW10_BREADTH42_CAP30` | 15.33% / — / **24.45%** / — | 13.57% / — / 25.33% / — | Leading defensive `<25%` pure-equity contender at 25 bps only; shadow-tracked; fails 25% ceiling at 50 bps without cash |
| Illustrative idle-cash proxy | `17.46%` at assumed 4% / `17.93%` at assumed 5.5% (25 bps) | — | **Illustrative only**; uses assumed idle-cash rates, not settled-cash evidence, not a bank/risk-free promise, and not promotion evidence |

The honest gap is large. Across the tested unlevered daily-OHLCV families, the realistic observed ceiling is roughly `15.5%–17.5%` net CAGR with `<=25%` drawdown using illustrative cash assumptions — not `25%+`. **`>25% CAGR` is an aspirational research target, not a promise, forecast or entitlement.** Reaching it would require genuinely new alpha inputs, broader/different point-in-time opportunity sets, or structural payoff asymmetry; it must never be manufactured by leverage, hindsight, survivorship, data leakage, cost understatement or relaxed gates.

### Standing guardrails for every milestone

1. **Non-leveraged, long-only cash-equity research:** no margin/leverage, no F&O/derivatives inside the cash-equity engine, no shorting mechanics, no US/FX/crypto transfer into Indian equity assumptions.
2. **No hindsight bias:** point-in-time membership, identity, corporate actions, industry labels and source publication/first-observed timestamps; never backfill missing history as if known then; preserve partial-year and reconstruction labels.
3. **Hard risk and robustness gates:** `25%` maximum-drawdown ceiling; `25/50 bps` after-cost stress; `±1.00 pp` practical-tie rule on unrounded percentage-point results; `2015–2020` vs `2021–2026*` halves, ex-2021 stability, `25%` ceiling and positive-year/exposure diagnostics; evaluator preserves the existing `95–100%` utilization objective without forcing investment.
4. **Shadow-first and human approval:** no live, default, scheduled-paper, broker, order or GTT change without a separate simulated comparison, forward-paper/shadow evidence, independent review and explicit owner approval. A well-supported rejection completes an experiment honestly; it is not a failure.
5. **Safety and data hygiene:** zero paid APIs/subscriptions without separate approval; zero private account/broker data in Git or public reports; all private data stays in the approved retained data root; existing frozen historical artifacts remain untouched.

## 2. Closed-out baseline and Do-Not-Repeat table

The 28 December 2026 research closeout and merged docs PRs **#630, #631, #632, #633, #634 and #635** consolidated the status ledger, rejected-arm evidence, G09 closure and the #567/#571 diagnostics. The related closed issues are **#332** (G09 final qualification closed COMPLETED; qualification **NOT PASSED** under frozen recipe v1, no decision-support promotion), **#560** (V5 closed `NOT_PLANNED`, never revisited while validation unresolved), **#567** (entry-type weakening completed, no predictive edge) and **#571** (events/conditions feasibility completed; available price-side families rejected, external event/macro/news families deferred as data gaps). **None of the following families should be re-run as “new” without a genuinely new, independently pre-registered hypothesis and new evidence.**

| Tested family / arms | Observed evidence | Do-not-repeat boundary |
|---|---|---|
| **E4 volume-confirmation gate** (Phase 1 scanner arm) | 20-session final-10 equal-evening mean net return worsened to `1.2266%` vs `1.4287%` baseline at 25 bps (`−0.2020 pp`) and `0.9555%` vs `1.1384%` at 50 bps; did not meet the predeclared promising screen; account arms failed/blocked. Volume is already used in baseline liquidity/safety controls. | Do not re-test raw-volume confirmation or re-label the same volume gate as new; delivery % (Milestone A/C) is a distinct dataset with a separate pre-registration. |
| **Hard VCP** (`vcp_tight_20d`, `vcp_stage2_vol`) and **soft VCP** (`SOFT_VCP_TOP20_RETAIN`, existing Clenow/VCP blends) | Hard VCP failed Plan 93 (2023–2026 survivorship-biased window: `+3.10% / −29.00% DD` and `−8.68% / −18.90% DD`); soft VCP `SOFT_VCP_TOP20_RETAIN` measured `15.40% / 13.43%` CAGR and `25.62% / 27.13%` DD with fees `₹8.21L / ₹12.02L` — above the 25% DD ceiling and not promoted; exact lowest-quartile BB-width breakout event study rejected inside `BB_SQUEEZE_20_120` (see next row). | Do not re-run hard/soft VCP or Clenow/VCP blend grids; any genuinely new compression variant needs a separate pre-registered hypothesis and fresh out-of-sample evidence. |
| **P3-SELECT-01 five soft top-20 tilts** (`BB_SQUEEZE_20_120`, `NEAR_52W_HIGH_252`, `FIP_SMOOTH_60`, `MOM_ACCEL_20_60`, `UD_VOL_RATIO_20`) | Exact `NOVOL25_RETAIN` parity; all rejected: `15.8463%/13.1570%`, `15.5131%/13.1993%`, `15.5465%/13.9937%`, `15.4149%/12.9443%`, `15.5196%/13.5472%` CAGR (25/50 bps) vs leader `16.1770%/14.2132%`; DD `26.01–27.84%`; BB squeeze matched-evening spreads `+0.10 / −0.78 / +0.08 pp` at 5/10/20d with sign-reversing halves. | Do not re-run these five tilts or the completed BB-width event study; no duplicate portfolio claim. |
| **Clenow standalone** (`CLENOW_90_TOP20_RETAIN`) | Rejected: `15.81%/13.46%` CAGR with `26.40%/27.63%` DD (worse than baseline DD); only tested blends already recorded as existing candidates/shadow profiles. | Do not rerun standalone Clenow or re-label existing blends as untested; any new blend needs fresh pre-registration and strict gates. |
| **Peer/group leadership** (P3-SERIES-01: `GROUP_LEAD_EW20_W15`, `GROUP_LEAD_EW60_W15`, `GROUP_LEAD_EW20_TOP5_BOOST`, `GROUP_EXCESS_W15`) | Best arm `GROUP_LEAD_EW20_TOP5_BOOST` `16.31%/13.96%` was a `+0.13 pp` practical tie at 25 bps and `−0.25 pp` CAGR/`+0.63 pp` worse DD at 50 bps; other arms `15.37–16.08%` at 25 bps; static Oct-2026 labels cover only `79.30%` of top-20 rows with valid ≥3-member groups. | Do not retest these peer/group variants; true sector claims require dated point-in-time labels; refill/size-by-exit-distance remains separate and untested only under a new independent pre-registration. |
| **MA trend overlays** (P3-REVELIO-01: `MA_200_CAP30`, `MA_STACK_50_150_200`, `MA_200_OR_B42_CAP30`) | All rejected: `14.99%/12.90%`, `12.81%/11.33%`, `13.91%/12.14%` CAGR at 25/50 bps; DD `26.50%/27.36%`, `23.34%/24.35%`, `25.58%/26.43%`; stack was below the 15% floor and regressed >1 pp CAGR; adding MA to B42 worsened CAGR/DD. | Do not retest these exact MA arms; any exposure-matched trend study needs a new independent hypothesis and causal index warm-up/OOS evidence. |
| **Smooth/probabilistic regime caps** (P3-SIMONS-02/B42) | `B42_STEP_CAP30` `15.33%/13.29%` (DD `24.65%/25.44%`), `SMOOTH_LINEAR_30_50` `15.47%/13.51%`, `SMOOTH_SIGMOID_42_S6` `14.88%/12.98%`, `SMOOTH_HYST_40_45_CAP30` `14.41%/12.74%`; all failed 50 bps DD and/or materiality; B42 does not clear 25% DD at 50 bps. | Do not rerun breadth-threshold/cap grids; wait for forward shadow evidence; hard 25% DD remains required. |
| **Stagnation time-stops** (P3-TIMESTOP-01; 10/15-session flat or <+2% arms) | All arms `12.41%–14.84%` (25 bps) and `9.54%–11.32%` (50 bps) CAGR, DD `27.82%–28.20%` / `31.36%–35.21%`, `1,930–2,998` forced exits; materially worse CAGR/DD/recovery/win/fees. | Do not retest stagnation time-stops or combine them as a new exit rule without a new independent hypothesis. |
| **Single-day CLV** (P3-REVELIO-02) | Small negative/reversing top-minus-bottom spreads (top-20 5/10/20d `−0.23/−0.35/−0.40 pp`; top-10 `−0.14/−0.35/−0.06 pp`), correlation only `0.460` with 5-day CLV; adds nothing beyond the existing blended 5-day CLV gate component; zero-range bars excluded and counted. | Do not rerun single-day CLV; retain only the already-tested blended 5-day component; any distinct variant needs a new pre-registered hypothesis. |
| **Entry-type weakening pauses** (#567) | `29,588` opportunities; monthly warning dates `38/18/7` at 25 bps and `50/20/21` at 50 bps; full warned-minus-nonwarned spreads `+0.224813 / +1.639291 / +2.104834 pp` (25 bps) and `−0.206518 / +1.643518 / +1.737632 pp` (50 bps); no surviving group; `REJECTED_NO_PREDICTIVE_EDGE`; no pause simulation run. | Do not retest monthly entry-type weakening pause/warning rules; no pause portfolio simulation authorized. |
| **`swing-growth-v5`** (#560) | Closed `NOT_PLANNED`; failed all Plan 100 validation bars; validation unresolved; V5 excluded from active profiles and this roadmap. | Do not revive or include V5 without a separate new PRD and resolved validation evidence. |
| **#571 own-stock 5/10/20d deterioration and static sector/breadth conditions** | Family A all rejected: 20d matched spreads `−0.408325 / −0.585460 / −0.199300 / −0.493954 pp` (all above `−1.00 pp`; tail/AE gaps negative). Static `sector_weak` full spread `−1.114335 pp` (CI `[-1.582285, -0.658677]`) failed both halves (`2015–2020 +0.483486 pp` vs `2021–2026* −2.670519 pp`) and ex-2021 `−0.657779 pp`, with retrospective static labels. `breadth<42%` control difference `+0.283116 pp`, random p `0.751244`. Family C corporate-action ex-date proximity `DEFERRED_DATA_GAP`. | Do not rerun `ret5/10/20` flags, static-label `sector_weak`, or `breadth<42%` as if new; delivery/point-in-time-labeled sector/event datasets are separate Milestone A/C tracks. |
| **Other closed families in the ledger** (top-6/top-8 concentration, top-30/40 retention, no-sector-cap, risk-vol targeting, pooled deployment, trim/loss exits, breadth/cadence grids, etc.) | All recorded in [research findings ledger](../notes/2026-12-25-research-findings-ledger.md) and merged docs PRs #630–#635 with rejection/candidate/shadow status; none authorizes a default change. | Do not re-run recorded rejected arms or relabel them as untested. Only a genuinely new hypothesis, registered before viewing results, may proceed under Milestone C. |

**Takeaway:** additional daily-OHLCV tweaks are at diminishing returns. The next phase is **new orthogonal data (A), much faster truthful evaluation (B), and disciplined new hypotheses plus execution hygiene (C)**.

## 3. Milestone A (#636) — Orthogonal free-data layer

### Goal

Close the highest-value `[DEFERRED_DATA_GAP]` blockers from #571 and the ledger using **strictly free official/public sources**, with immutable provenance, IST-aware timestamps, vintages and missing-day flags. No paid APIs, subscriptions, provider adoption without approval, hindsight backfill or private account data.

### Architecture and storage contract

1. **Source adapters (`SourceAdapter` per dataset):** bounded fetch plan, declared source URL/terms, schema version, parser version, accepted date/session range, missing-day policy, rate limit/backoff, raw-content capture and failure taxonomy. Probes are explicit read-only commands; no unbounded crawl.
2. **Immutable content-addressed raw store outside Git:** raw response bytes compressed and stored by content SHA-256 under a retained data-root subtree (logical layout e.g. `raw/sha256=<digest>`, `manifests/<source>/<dataset>/<session>.json`, `parsed/<schema_revision>/...`). Existing blobs are never overwritten or deleted; revisions create new blobs and manifest entries. Imperative backups/retention follow existing private data-root controls.
3. **Append-only manifest/provenance envelope:** every artifact records `source_id`, `dataset`, `source_url`, `retrieved_at` (UTC with IST display), `source_published_at` where the source exposes it, `first_observed_at` (the time this collector actually saw it), `session_date`/`effective_date`, `original_timezone`, raw content SHA-256, byte length, parser/schema revision, source sequence or event key, vintage/revision/cancellation links, missing/partial flags and outcome/status. Distinct clocks are never merged: **publication time**, **first-observed time**, **effective/session date** and **cutoff/as-of time** remain separate fields.
4. **Vintage views and as-of queries:** research reads only the latest vintage whose `first_observed_at <= cutoff`; revised/corrected values are new rows/vintages and never rewrite earlier state. Missing dates write explicit `MISSING`/`PARTIAL` evidence, never silent zeros or interpolation.
5. **Read-only and safety boundaries:** no broker/private-account access, no order/credential mutation, no Git storage of raw/private data, no network calls in tests; committed tests use small sanitized synthetic fixtures. Credentials, if ever needed for an approved public source, use the existing approved credential route and never appear in logs/artifacts. Collector runs are bounded, cancellable and auditable; no always-on scheduler/timer is enabled inside this milestone without separate owner approval.
6. **Validation and coverage reporting:** `probe`, `collect`, `verify`, `coverage` and `as_of` commands produce a deterministic coverage/feasibility report (per source/date/symbol counts, missing days, duplicates, schema failures, first/last available dates, publication-latency stats, provisional/final vintage counts). **Coverage and feasibility report must be updated and reviewed before any strategy test is pre-registered.**

### Fail-closed alias consistency

When multiple populated aliases in one semantically equivalent group are present for the same provider row or JSON envelope, every populated value must normalize through the field's existing normalizer to the same value or the source receipt fails closed as `MALFORMED` with a sanitized reason code and zero records. This applies to:

- FII/FPI and DII flow vintage indicators (`vintage_type`/`vintage`/`flow_vintage`, `data_type`/`report_type`, `provisional`/`is_provisional`), including row-versus-envelope agreement; untagged or null/blank indicators remain explicit `UNKNOWN` vintage.
- Symbol aliases (board-meeting `bm_symbol`/`symbol`/`tradingsymbol` and announcement `symbol`/`tradingsymbol`).
- Board-meeting date aliases normalized to `date`.
- Shared announcement/board-meeting publication or broadcast timestamp aliases normalized to an IST instant.

Equivalent representations (for example `30-Dec-2026` and `2026-12-30`, or equivalent UTC/IST timestamps) agree; all supplied publication alias calendar dates, including date-only values, must agree with each other and the normalized IST day of precise values. Different normalized values or calendar days fail closed with `CONFLICTING_VINTAGE`, `CONFLICTING_BOARD_MEETING_SYMBOL`, `CONFLICTING_BOARD_MEETING_DATE`, `CONFLICTING_SYMBOL`, or `CONFLICTING_BROADCAST_TIMESTAMP`. Same-day date-only plus precise uses the precise time; date-only alone, or absent/null/blank publication, remains `None` with existing missing-timestamp and unavailable treatment. Legitimate null/blank fallback between publication aliases remains valid, and existing causal clock protections remain unchanged. Distinct provider fields are not merged into one conflict group: purpose versus description/desc aliases, while `sort_date` is excluded from conflict checks and never acts as a broadcast/publication fallback. A contradictory source produces no usable records or artifact, remains unusable for decisions, and does not suppress unrelated bundle sources.

### Free-source-first priority order

| Priority | Dataset | Exact scope / fields | Historical-depth rule and caveats |
|---:|---|---|---|
| 1 | **NSE `sec_bhavdata_full` / MTO delivery %** | Daily deliverable quantity, total traded quantity, delivery percentage/value, symbol/ISIN/series, session/date, source timestamp/vintage; distinguish NSE security-wise delivery file and MTO delivery files; parse fail-closed on malformed/missing rows. | **Probe free archive depth first.** If free official history does not cover a multi-year window, mark the historical segment `DEFERRED_DATA_GAP`/prospective-only and do not claim a 2015–2026 backtest. Delivery % is distinct from raw volume (E4) and must not be inferred from OHLCV or Bhavcopy. |
| 2 | **Timestamped NSE corporate announcements and scheduled board/results calendar** | Exact `broadcast_at`, `received_at`, `disseminated_at`/`first_observed_at` IST timestamps, symbol/ISIN, company, subject, details, attachment URL/digest where retained; amendments/cancellations linked to original event; scheduled board meetings/results dates (`meeting_date`, purpose, announcement timestamp) separate from outcome. | Fixes the #571 gap (`caBroadcastDate` null on `0/30,344` rows; only two tiny timestamped announcement windows + 10 text days retained). Any missing timestamp or coverage hole is explicit; announcement vs scheduled event vs outcome is separated. No hindsight backfill as decision-time evidence. |
| 3 | **India VIX** | Daily index close/OHLC and timestamps; source official NSE public history/prospective capture; explicit session/holiday alignment and missing-day flags. | Historical archive availability must be probed first; if not retained free, start prospective and label history unavailable. |
| 4 | **USD/INR** | RBI reference rate (with publication time/basis, e.g. 13:00 IST) and/or approved public market series; timestamp and calendar mapping. | Never treat a later-day rate as prior-close known; preserve source time convention and missing dates. |
| 5 | **Brent crude** | Benchmark identity, benchmark grade/roll convention, daily close/price, source timestamp, unit/currency; public official/approved source only. | Separate contract/roll methodology and publication latency; no paid commodity terminal without separate approval. |
| 6 | **FII/FPI and DII daily flows** | Official NSE daily provisional/final cash-market buy/sell/net flows; publication timestamp, `provisional` vs `final` vintage, revision chain, missing/holiday flags. | Only latest published vintage known at cutoff enters a strategy test; flag provisional data explicitly; preserve historical revisions. |
| 7 | **Macro/RBI calendar** (lowest priority within A) | Dated official policy/release calendar entries with publication/effective timestamps where public; optional if it helps event-risk hygiene. | Official public source only; no paid feed; missing coverage explicit. |

**Free-source rule:** zero paid APIs or subscriptions; no new provider/credential adoption or spending without separate owner approval. If a free source becomes unavailable, rate-limited, changes terms or cannot support causal historical depth, record the gap explicitly and proceed with independent authorized work elsewhere — never fabricate or scrape around restrictions.

### Acceptance criteria for Milestone A

- Read-only collector exists with dry-run/probe, bounded collection, verification and coverage commands; tests run entirely against sanitized fixtures and no Git artifact contains raw licensed/private data or credentials.
- Immutable content-addressed artifacts + append-only manifests with full provenance envelope, IST/UTC timestamp separation, vintage/revision/cancellation lineage, dedupe and `MISSING`/`PARTIAL` flags; verification recomputes hashes and fails closed on corruption.
- Delivery-% depth probe reports actual free historical coverage before any backtest claim; timestamped announcement/results/VIX/USD-INR/crude/FII-DII/macro adapters each have a source/terms note and actual local coverage report (or explicit `DEFERRED_DATA_GAP`/prospective-only status).
- As-of tests prove no future vintage can leak into an earlier cutoff; duplicate collection is idempotent; zero paid spend and zero private account access.
- Updated coverage/feasibility report committed as sanitized documentation/artifact; no strategy test is pre-registered until the report exists; hosted CI and independent review pass.

## 4. Milestone B (#637) — Polars + vectorized backtest engine and simulator UI

### Goal

Replace slow 15–50 minute Python research replay loops with a **Polars + vectorized NumPy/Arrow evaluation kernel** and expose the owner-requested interactive simulator controls in the Phase 7 web app, with exact parity against the Python reference before any default switch.

### Engine architecture and parity-first delivery

- **Columnar canonical layer:** load validated panel/features/membership/actions/transfers/costs into immutable Arrow/Parquet/Polars frames keyed by exact session dates and canonical issuer/symbol identity; preserve existing causal review calendar and action/transfer semantics; keep Python data preparation/validators as the reference source of truth.
- **Vectorized kernels:** implement selection/ranking, portfolio sizing, fills/partial fills/limits/participation, cash/settlement, corporate actions/transfers, exits, fees and mark-to-market NAV as deterministic Polars/NumPy/Arrow operations with explicit ordering and bounded memory. No strategy logic fork: profiles call the same frozen rule definitions/config as the Python engine; unknowns fail closed rather than approximating.
- **Python reference oracle:** existing Python `BASELINE_R4` and `NOVOL25_RETAIN`/`GATE_RANK_NOVOL_PLUS_RETAIN` paths remain untouched and canonical until parity + owner approval. Add a deterministic comparison harness and golden fixtures covering normal days, missing marks, splits/bonuses, identity transfers, limits, partial fills, participation caps, settlement restrictions, locks/blocks, empty trades, open positions and benchmark alignment.
- **Mandatory numeric and hash parity gate:** before any default switch, reproduce `BASELINE_R4` and `NOVOL25_RETAIN` on `2015-01-01..2026-12-14` (`2,961` sessions, ₹`10,00,000`, 25/50 bps): exact ordered fills/actions, per-session NAV within contract tolerance and zero unexplained difference, all `backtest-performance@v1` fields matching; canonical normalized NAV/fills hashes must match retained Python evidence at **both** costs, e.g. `BASELINE_R4`: 25 bps `nav_sha256 cc12a6a1…`, `fills_sha256 95ca2c92…`; 50 bps `5e81465e…` / `24f7174c…`; `NOVOL25_RETAIN`: 25 bps `1f23f685…` / `9e63e2e7…`; 50 bps `843d8751…` / `1475a5a7…`. Any mismatch blocks default switch and publication of comparative claims.
- **Performance targets (measured, not assumed):** establish baseline Python timings on the canonical retained-data environment; target **warm-cache single-profile 2,961-session replay in seconds (initial target `<=60 s`, stretch `<=15 s`)** and **bounded multi-profile replay within `<=2 minutes`** with documented hardware/cache/memory conditions; report median/p95 latency and memory footprint, not only best-case. The transition goal is **minutes → seconds** with identical outputs; no speed claim without reproducible benchmark evidence.
- **Feature-flag rollout:** new kernel behind explicit opt-in configuration/flag; existing CLI/research outputs and frozen artifacts unchanged by default; switch default evaluation tooling only after parity suite, hosted CI, independent reviews and owner approval.

### Simulator inputs and canonical outputs

The web UI must gather validated inputs and display only engine-owned values. It must never recalculate metrics in React/Django.

| Owner-requested input | Validation / binding |
|---|---|
| Initial capital (INR) | Positive bounded integer (`starting_capital_inr`); preserve ₹10,00,000 and ₹25,00,000 presets and allow a bounded custom value with explicit limits; explicitly show starting capital and no inherited holdings. |
| `from_date`, `to_date` | Inclusive ISO dates; require exact validated data/session coverage and indicator warm-up disclosure; reject unsupported/short/missing-evidence ranges with actionable errors; never silently shorten; mark partial periods. |
| Multi-profile selector | One or more allowlisted registered profile identifiers from the frozen profile registry (must support `BASELINE_R4`, `NOVOL25_RETAIN`/`GATE_RANK_NOVOL_PLUS_RETAIN`, defensive candidates and shadow candidates; V5 excluded; unknown/duplicate profiles rejected; bounded profile count per job). Resolve canonical aliases explicitly; no ad-hoc formulas. |
| Cost assumption | Modeled round-trip cost presets at 25/50 bps (existing `cost_bps` bounds 0–500 preserved); state tariff/cost arm and whether after-cost or gross; never mix arms. |

| Requested output | Canonical `backtest-performance@v1` mapping |
|---|---|
| Net CAGR / total return | `metrics.cagr_pct` (calendar-day elapsed convention) and `metrics.total_return_pct` |
| Max drawdown / recovery sessions / monthly drawdown table | `metrics.max_drawdown_pct`, `max_drawdown_inr`, `drawdown_peak_date/trough_date/recovery_date`, `drawdown_peak_to_recovery_sessions`, daily `series.drawdown_pct`; engine-owned additive `monthly_drawdowns` table derived from the daily series (month, month-end drawdown %, peak/trough/recovery dates, partial-month flag, evaluated sessions) — not browser arithmetic |
| Win rate, profit factor, expectancy, closed/open/trade counts | `metrics.win_rate_pct`, `profit_factor`, `expectancy_per_trade_inr`, `closed_trades`, `winning_trades`, `losing_trades`, `breakeven_trades`, `open_positions`; null with explicit reasons where not defined |
| Calmar, Sharpe, Sortino | `metrics.calmar_ratio`, `sharpe_ratio`, `sortino_ratio` with explicit `rf_annual_pct`/`rf_basis`, canonical daily series and published formulas |
| Turnover, fees, exposure, positive years, time in market | `metrics.turnover_inr`, `fees_inr`, `mean_exposure_pct`, `median_exposure_pct`, `minimum_exposure_pct`, `maximum_exposure_pct`, `time_in_market_pct`, `period_returns.annual_returns` with partial flags; positive-year count derived by engine from complete years |
| Benchmark alpha/beta (and capture/excess where available) | `benchmark_relative.alpha_annualized_pct`, `beta`, `r_squared`, tracking error/capture with exact-session verified Nifty 500 TRI; Nifty 200 remains explicitly unavailable until verified evidence exists; price-only vs total-return basis disclosed; missing benchmark null with reason |

Existing `backtest-report@v1` fixture schema and `load_backtest_report()` in the web layer remain read-only compatibility surfaces; the real simulator result must be emitted as the canonical `backtest-performance@v1` contract (an additive engine/report schema version where needed), with immutable report storage, profile/config/data fingerprints, partial-period flags, `availability`/reason fields and no private data.

### Phase 7C-2 Redis job integration

- Reuse the existing **`ResearchJob`** Postgres model and bounded job lifecycle (`QUEUED`, `RUNNING`, `COMPLETED`, `FAILED`, `CANCELLED`), `Operation.BACKTEST_RUN`, CSRF/confirmation preview, idempotency key, owner scoping, audit events, worker lease/recovery/cancel and Redis queue (`SWING_WEB_JOB_QUEUE_KEY`, default `swing:jobs:queue`; worker command `run_job_worker`). Current backtest job execution is explicitly `SANDBOXED_FIXTURE`; add a separately named bounded local-engine execution mode (disabled until parity/approval) rather than silently pretending fixture output is live engine output.
- Web request validates inputs and enqueues a job; worker runs the Polars engine in a bounded subprocess/job context with timeout, cancellation checks, progress updates, lease renewal, resource limits and no network/provider/broker access. Zero main-thread blocking; queue outage, duplicate request, worker crash or lease expiry yield explicit recoverable states, never silent partial reports.
- Store immutable report references/results (sanitized summary and content-addressed full report in approved storage); PostgreSQL stores metadata/references, not private raw data in Git. Multi-profile job emits separate immutable contracts per profile for matching-window comparison; different windows/cost/capital are labelled sensitivity comparisons, not direct ranking.
- UI: forms for capital/date/profile multi-select, progress/status, profile comparison, canonical metric cards/tables (including monthly DD table), equity/drawdown charts, trade ledger/open positions/unfilled signals per existing dashboard PRD, partial-period and unavailable-reason display (`n/a` with reason, never zero), and exact source/provenance fingerprints. Responsive/accessible browser verification required.

### Acceptance criteria for Milestone B

- Exact numeric and canonical hash parity against Python `BASELINE_R4` and `NOVOL25_RETAIN` at 25/50 bps over the frozen 2,961-session window and edge-case fixtures; repeated runs deterministic; no unexplained diff.
- Measured performance benchmark shows minutes → seconds target met on documented hardware/cache; no default switch before parity evidence, hosted CI and independent review.
- Bounded multi-profile backtest job runs asynchronously through Phase 7C-2 Redis `ResearchJob` worker with strict validation, no main-thread blocking, cancellation/recovery, and immutable sanitized reports.
- UI exposes initial capital, from/to dates, multi-profile selector, and complete owner-requested output set mapped to `backtest-performance@v1` including monthly DD table, all required ratios, turnover/fees/exposure and verified benchmark alpha/beta or explicit unavailability.
- Hosted CI green; independent functional/domain and security/privacy/provenance reviews approved; no strategy/default/live change in this milestone.

## 5. Milestone C (#638) — Beyond-16% research track and execution hygiene

### Pre-registration gate for every experiment

No candidate is scored before all of the following are frozen in an independent experiment record:

1. exact control parity (`BASELINE_R4` and `NOVOL25_RETAIN`/named leader; 25/50 bps; exact hashes/metrics) and exact baseline/control revisions;
2. hypothesis, economic mechanism, exact formula/thresholds, point-in-time data/vintage source, universe/eligibility, decision clocks, primary horizon, sample floor, missing-data rules, cost model and capacity/liquidity assumptions;
3. comparator groups (same-date peers, exposure-matched passive, seeded random-entry twins where applicable), `2015–2020` / `2021–2026*` / `ex-2021` splits, `25%` DD ceiling, `±1.00 pp` practical-tie rule, tail/adverse-excursion/expectancy metrics, multiple-testing accounting and honest rejection criteria;
4. data/coverage pre-flight (Milestone A report) and engine parity pre-flight (Milestone B); **no strategy test on a dataset before its coverage report and no backfilled hindsight;**
5. staged promotion: diagnostic/event study → pre-registered full-account simulated comparison vs unchanged baseline and comparable-exposure control → forward-paper shadow evidence → independent review + explicit owner approval; no live/default change from this PRD or an experiment alone.

A well-supported rejection is a completed experiment and must be recorded in the ledger; parameter grids without pre-registration, overfitted threshold sweeps and re-running rejected families from §2 are prohibited.

### Candidate tracks (each requires its own pre-registered experiment)

1. **Institutional accumulation via NSE delivery %** (depends on Milestone A; only if historical depth is sufficient or prospectively via forward shadow):
   - hypothesis family: delivery quantity/% and delivery-value behavior contain demand/ownership information distinct from raw traded volume (which failed E4); e.g. delivery % or delivery value/turnover relative to trailing distribution, delivery accumulation during price consolidation vs high-volume low-delivery churn, and divergence from raw-volume spikes;
   - require point-in-time NSE source rows/vintages, no split/bonus distortion, sector/issuer and liquidity matching, same-date peers, equal-evening 5/10/20-session and full-account tests, tail/MFE/MAE, halves/ex-2021, 25/50 bps, honest missing-day/latency treatment;
   - if free historical delivery archive depth is shallow, only a prospective collector + forward-paper validation is allowed; do not extrapolate from recent rows or proxy delivery from Bhavcopy.
2. **Point-in-time liquid universe expansion feasibility (Nifty 750 / Nifty Total Market)**:
   - first deliver a feasibility report (not a backtest): historical membership captures/effective dates, additions/deletions, identity/ISIN succession, corporate actions/entitlements, delistings/suspensions, calendar/special sessions, free-float/liquidity/ADTV history, point-in-time sector labels;
   - define strict liquidity floor (e.g. ADTV/turnover and price/circuit-floor gates) and survivorship controls; never use today’s constituents for historical selection or silently drop failed/suspended names;
   - only if coverage, identity and action guards meet pre-registered completeness thresholds, test expanded-universe strategy against matched Nifty 500 control and exposure-matched/liquidity controls; incomplete membership => explicit `DEFERRED_DATA_GAP`, no inflated survivorship-biased result.
3. **Genuinely novel asymmetric winner-holding hypotheses** (must be explicitly distinct from all closed families in §2):
   - candidate space examples requiring separate pre-registration: conditional winner extension/holding based on trend/relative strength/MFE-scaled risk rather than fixed trim/stop; staged scaling of proven winners funded only by available cash/realized proceeds (never leverage); path-dependent exit asymmetry that separates losers from winners without repeating `PROFIT_TRIM_TRAIL20_15`, `EXIT_TRAIL20_LOSS_10`, stagnation time-stops, top-6/top-8 concentration, top-30/top-40 retention, or breadth/cadence grids;
   - demonstrate genuinely different decision paths/exposure and non-duplication before scoring; require positive expectancy, improved tail/DD behavior, both-cost materiality, positive halves/ex-2021, capacity/turnover/fee stress, random-entry/exposure controls; avoid overfitting small winner tails or raising drawdown above 25% without cash buffer evidence; no leverage or derivatives.
4. **Automated read-only broker fill-price/charge capture (execution hygiene; no alpha claim, no auto-order authority)**:
   - replace manual contract-note entry into the local Rotation-4 ledger with a bounded, read-only reconciliation adapter using the existing approved broker/provider credentials and wrapper rules only; **strictly read-only endpoints**: order/trade history, contract notes/fill/charge details, funds/positions snapshots if already authorized — never order placement, modification, cancellation, GTT creation/changes, fund transfer or any trading capability;
   - normalized private schema: broker order/trade IDs, exchange/segment/ISIN/symbol, side, quantity, traded price, trade timestamp IST/UTC, settlement/obligation date, charges breakup (brokerage, STT/CTT, exchange, SEBI, stamp, GST, DP/other), net amount, source payload digest, retrieved_at, contract-note reference, correction/reversal links;
   - append-only private raw store outside Git; idempotent staged import with dedupe/partial-fill/reversal handling; human-confirmed posting into the private ledger only after exact reconciliation (gross value, each charge component, net amount, settlement) against verified contract note/broker evidence to the paisa; mismatches/unavailables fail closed and remain explicit; sanitized aggregate tests/fixtures in hosted CI, no credentials/account IDs/private holdings in logs/Git/public reports;
   - existing manual path and owner-attested ledger remain intact until parallel read-only reconciliation proves agreement; no quantity, order or strategy change is triggered automatically.

### Acceptance criteria for Milestone C

- Each experiment has a committed pre-registration with frozen protocol, exact control parity, `25/50 bps`, splits (`2015–2020`, `2021–2026*`, `ex-2021`), `±1.00 pp` practical-tie, `25%` DD ceiling, tail/adverse excursion, missed-winner/avoided-loss and multiple-testing accounting; rejected candidates are recorded as completed negative evidence, not retried silently.
- Delivery-% study and universe-expansion feasibility report include actual source depth/point-in-time coverage, missingness and survivorship/action analysis; insufficient coverage blocks any performance claim.
- Winner-holding candidates pass non-duplication screening, exact matched controls and both-cost/DD/OOS gates before any shadow/owner review; no live/default change.
- Read-only broker capture has automated tests proving zero order-writing capability, credential/log sanitization, private-storage isolation, idempotent reconciliation to paisa on synthetic/owner-verified fixtures, fail-closed mismatch/ambiguity handling and explicit human confirmation before ledger posting; independent security/provenance review approved.
- Hosted CI green and independent functional/domain and security/privacy/provenance reviews approved for each implementation slice.

## 6. Execution sequence, risks, non-goals and cross-cutting acceptance criteria

### Sequence and parallel starts

**Primary sequence: A → B → C**, with bounded independent probes started early where they do not depend on the prior milestone:

| Step | Work | Dependency / exit gate |
|---|---|---|
| **Parallel probe A1** | Free NSE `sec_bhavdata_full`/MTO historical-depth and terms probe + timestamped announcement test fixture (read-only, bounded sample; no strategy test) | Can start immediately alongside B spike; output feeds Milestone A source feasibility and C1 go/no-go |
| **Parallel spike B1** | Polars/vectorized parity spike on retained `BASELINE_R4`/`NOVOL25_RETAIN` 25/50 bps data; no default switch | Can start immediately using existing retained data; exit gate exact numeric/hash parity + initial latency benchmark |
| **Milestone A (#636)** | Build immutable collector/store/vintage/as-of layer and free-data adapters in priority order; publish coverage/feasibility report | A1 probe informs archive depth; completed report gates any Milestone C data-dependent test |
| **Milestone B (#637)** | Complete vectorized engine, parity suite, performance benchmark, Phase 7C-2 Redis job execution mode and simulator UI mapped to `backtest-performance@v1` | B1 parity spike plus full tests; default tooling switches only after owner approval |
| **Milestone C (#638)** | Pre-registered delivery/universe/winner-holding experiments + read-only broker capture; shadow/forward validation | Requires A coverage (for data-dependent tracks) and B fast engine for iteration; broker capture can proceed as independent read-only hygiene after security review; never live trading |

Milestones may overlap in time only through separately scoped issues/worktrees and review ownership; shared files, baseline outputs and frozen evidence remain serialized. No milestone silently expands another.

### Risks and mitigations

| Risk | Mitigation |
|---|---|
| `>25%` CAGR may remain unreachable without leverage; overpromising damages trust | Treat target as aspirational; report all rejections and confidence intervals; never loosen DD/cost/split gates; stop/record honestly when no edge survives |
| Free data sources change format, rate-limit, restrict access or lack historical depth | Probe first; bounded adapters, fail-closed missing-day flags, no scraping around restrictions, explicit `DEFERRED_DATA_GAP`/prospective-only, no paid provider without approval |
| Survivorship, look-ahead, static labels, corporate-action/identity bias in new data | Point-in-time membership/identity/actions/date-vintage provenance; no current-list backfill; matched controls; prefix-only causal tests; explicit reconstruction caveats |
| Overfitting/data snooping across many new hypotheses | Pre-registration registry, trial counts/multiple-testing disclosure, fresh held-out/forward shadow, practical-tie rule, reject exact duplicates from §2 |
| Polars engine parity drift or hidden ordering differences | Python reference oracle, golden fixtures, exact numeric/hash parity gates at both costs, no default switch until proven, deterministic seeds/order |
| Web/job resource exhaustion, queue outage, report tampering | Reuse bounded `ResearchJob`/lease/cancel/recovery/idempotency; profile/date/capital/cost allowlists; immutable hashed reports; read-only data, no network/broker from worker; sanitized logs |
| Broker read API credential/private-data leakage or accidental order capability | Read-only scopes/endpoints only, no order methods/permissions, approved credential wrapper, private data-root storage only, sanitized fixtures/logs, human-confirmed ledger posting, independent security review |
| Scope creep/timeline slip across three milestones | Separate issues/PRs and acceptance gates; fast isolated probes only; no change to live/default/strategy code outside approved milestone |

### Explicit non-goals

- **No leverage, margin, F&O/derivatives, shorting, intraday trading or non-cash-equity instruments inside the cash-equity engine.**
- **No paid APIs/subscriptions or unapproved provider adoption/spending; no terms-of-service bypass; no private account/broker reads outside Milestone C's approved read-only capture.**
- **No live, default, scheduled-paper, strategy, policy, order, GTT or promotion change without separate shadow evidence, independent review and explicit owner approval.**
- **No automatic order placement, modification, cancellation or auto-trading authority anywhere in this roadmap.**
- **No private data, credentials, account IDs, holdings, balances or order quantities in Git, public artifacts, logs or reports.**
- **No hindsight backfill, fabricated timestamps, synthetic data presented as real evidence, or skipping/missing-mark zero-filling.**
- **No weakening of the 25% DD ceiling, 25/50 bps costs, `±1.00 pp` practical-tie rule, split gates, point-in-time/survivorship controls or shadow-first rule.**
- **No re-testing of closed families from §2 as new ideas; no V5 revival; no browser-side metric recalculation that bypasses `backtest-performance@v1`.**
- **No guaranteed returns, price targets or financial-adviser language.**

### Cross-cutting acceptance criteria for the roadmap

- Each milestone PR links its issue (#636, #637 or #638), lands docs/tests with sanitized fixtures, passes hosted CI, `git diff --check`, credential/private-data scans, and independent functional/domain plus security/privacy/provenance review before merge.
- Every output is reproducible with exact source/config/data/engine revisions and provenance; missing/insufficient evidence is a first-class explicit result.
- A milestone may complete with an honest rejection/negative finding; no milestone may claim `>25%` or any promotion without exact evidence and owner approval.
- After each milestone, update the research findings ledger and relevant workflow/metrics docs; preserve all prior frozen artifacts and closed-issue decisions.

## References

- Open milestone issues: #636 (A — prospective free-data collector), #637 (B — Polars/vectorized engine + simulator UI), #638 (C — beyond-16% research track and execution hygiene).
- Closed research context: #332 (G09 final qualification), #560 (V5 `NOT_PLANNED`), #567 (entry-type weakening), #571 (events/conditions feasibility); merged docs PRs #630–#635.
- [Research findings ledger](../notes/2026-12-25-research-findings-ledger.md), [Issue #567 note](../notes/2026-12-28-issue-567-weakening-monitor.md), [Issue #571 note](../notes/2026-12-29-issue-571-events-conditions-feasibility.md).
- [Canonical backtest metrics PRD](2026-12-25-backtest-simulator-metrics-and-benchmark-analytics.md), [long-horizon swing research PRD](2026-12-15-long-horizon-swing-research-prd.md), [forward-paper shadow tracker PRD](2026-12-27-forward-paper-shadow-tracker.md), [web backtesting dashboard PRD](2026-12-16-web-backtesting-dashboard-prd.md).
