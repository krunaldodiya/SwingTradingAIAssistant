# PRD: Long-Term Investment Segment (Fundamental Research)

Status: **v3 — DRAFT / owner-amendable framework (updated 2026-12-11)**. No implementation starts
until each phase below is frozen in its own plan; then Issue, tests-first implementation,
dual independent review, PR, and CI per `docs/mandatory-agent-instructions.md`. The
owner may amend any adopted default below; amendments follow the same docs PR path.
Date: 2026-12-11
Realizes: `docs/prd/2026-12-09-institutional-swing-risk-and-execution-prd.md`
§4 item 4 ("Equity fundamentals & FII/DII global macro remain separate future
governed PRDs") and
`docs/architecture-freeze-v1.md` (fundamentals stay explicit equity capabilities;
unsupported evidence is typed insufficient evidence, never inferred).

## 1. Goal

Add a second, separate segment to the tool: **long-term investment research** for Indian
listed equities — multi-quarter to multi-year horizon, driven by official filings
(fundamentals), complementing the existing short-term swing segment (daily price/technical
rules, days-to-weeks horizon). The long-term segment answers *"is this a good business,
bought at a reasonable price, to hold for years?"* with research reports, quality/valuation
screens, watchlists, and thesis-breaker flags. It does not produce timing signals.

The owner directive behind this PRD (2026-12-11): two segments — short-term swing trading
and long-term investment — with fundamental analysis used **only** in the long-term
segment and formally excluded from swing trading.

Primary user (adopted default, owner may amend): a serious individual investor
managing their own portfolio. Coverage begins with single-stock research
(Phases 1–3); portfolio research arrives with the Phase-4 paper portfolio and
Phase-5 monitoring. Philosophy: research-first decision support — reports,
rankings, and flags for the investor's own judgement, never recommendations,
scores-as-advice, or black-box verdicts.

## 2. Non-goals (binding)

- **No fundamentals in swing.** Swing gates, scoring, and sizing never consume filing
  data. The swing segment is unchanged by this PRD except this written exclusion.
- **No cross-segment merged scores.** A stock may be researched independently in both
  segments with opposite conclusions; outputs never merge into a combined signal or score.
- No crypto, F&O/derivatives, leverage/margin, intraday, or order execution — permanent
  rejections from the swing PRD apply unchanged to both segments.
- No price targets presented as advice, no buy/sell recommendations, and no single
  composite score presented as a verdict. Outputs are research facts, screens, and
  labelled hypotheses.
- **Official exchange filings and official index records only.** No third-party processed
  datasets (aggregator websites/CSV dumps) as data sources in any phase. Every
  definition and threshold is independently derived and justified in its phase plan
  (mandatory instructions § Independent research logic) — no copied formulas or thresholds
  from external sources. Any future supplementary source requires its own governed
  decision proving point-in-time correctness (announcement-aligned, restatement-versioned).
- No live promotion of any long-term rule without backtest (Phase 3A) **and** forward
  paper evidence (Phase 4), under the STRICT ADOPTION RULE.
- No tax computation in Phases 1–3. If ever added, taxation is a separate versioned
  module with effective-dated Indian holding-period/capital-gains rules, never embedded
  in research metrics.
- No LLM-generated numbers. Deterministic code owns every calculation; any future
  document-reading assistance (e.g. annual-report extraction) is a separate governed
  phase with mandatory source citations and may never invent, assume, or estimate
  figures (mandatory instructions § Deterministic tool and AI boundary).

## 3. Data foundation (Phase 1 — split into 1A and 1B)

**Universe scope:** Mainboard NSE `EQ` listed equities only (`NSE EMERGE` / SME platforms
and restricted/illiquid series are explicitly excluded).

**Sources (official only):**
- **Phase 1A:** NSE financial-results filings (XBRL/JSON disclosures used on exchange
  results pages; BSE filings as a later dual-listing reconciliation extension) and official
  NSE corporate-action disclosures (splits, bonus issues, cash dividends, mergers/demergers,
  delistings/suspensions) so share counts and multi-year stock total returns remain continuous.
- **Phase 1B:** Official NSE SEBI Reg 31 shareholding-pattern filings (including promoter
  shareholding and promoter encumbrance/pledge disclosures, filed on a separate 21-day
  quarterly schedule), official NSE Indices total-return index (TRI) daily series
  (e.g., NIFTY 500 TRI / NIFTY 200 TRI), and explicit BFSI vs non-financial classification.

**Point-in-time (PIT) and SEBI LODR filing discipline — the central contract:**

- Every filing is stored immutably with its raw payload, payload digest, ISIN/symbol,
  period end, period duration (months), and **exchange broadcast/announcement datetime**.
- A filing becomes usable only at/after its announcement datetime (causal; no look-ahead).
  Each filing stream (financial results vs Reg 31 shareholding pattern vs corporate
  actions) carries its own broadcast datetime. Restatements and comparative prior-period
  revisions are stored as new versions; originally reported payloads are kept and never
  overwritten.
- **SEBI LODR Regulation 33 statement availability (factual Indian filing cadence):**
  - **Q1 & Q3 (due within 45 days):** P&L only (no balance sheet, no cash flow statement).
  - **Q2 / H1 (due within 45 days):** P&L + **Half-Yearly Balance Sheet** + **Half-Yearly Cash Flow Statement (6M)**.
  - **Q4 / FY Annual (due within 60 days):** Audited P&L + **Balance Sheet** + **Full-Year Cash Flow Statement (12M)** (`Q4` P&L is frequently a residual balancing period `FY - 9M` and inherits prior-quarter restatements).
  - Consequently, Balance Sheet metrics update **semi-annually (`H1` and `FY`)**, not quarterly. Cash-flow metrics update **semi-annually** if H1 cash-flow XBRL parsing proves clean across the Phase-1A probe (`TTM CFO = FY_prev - H1_prev + H1_curr`), otherwise **FY-annual only**.
- **Fiscal-year and reporting-basis normalization:** Non-March FY companies (e.g., Dec-end or
  Jun-end calendars) are aligned by exact `period_end` and `period_duration_months`, never
  assuming March 31 for every issuer. Reported units (₹ lakh/crore) and `standalone` vs
  `consolidated` basis are explicit per-record attributes; a consolidated filing is preferred
  when consistently available across the trailing comparison window, and mixing standalone
  and consolidated rows inside one TTM or YoY calculation is prohibited (`BASIS_MISMATCH`).
- **Price context:** Storage lives in its own partition family (e.g., `fundamentals/`),
  never mixed into price partitions. Any price input uses **NSE bhavcopy (`nse-bhavcopy`)
  only**; providers are never mixed in one calculation (owner directive 2026-12-11).

**Phase-1 deliverables:** Run a mandatory **10-stock schema & filing probe first** (covering
non-financials, banks, NBFCs, insurers, a Dec-FY company, and a historical restatement case)
before full Nifty-200 ingestion; raw-payload retention, versioned parsed fields, corporate
actions, announcement-aligned loaders, and recorded-shape unit fixtures (zero live network
calls in tests).

## 4. Research definitions (Phase 2 — candidates, each screened separately)

Screens are **percentile/distribution-based on PIT data** (evaluated against peer sets of at
least `N` companies, frozen in Phase 2, returning `INSUFFICIENT_PEER_SAMPLE` for thin
single-company niches), not magic thresholds copied from websites. Candidate families (final
formulas frozen per-metric in the Phase-2 plan after the concept-screening test:
plain-language statement, deterministic measurability from admitted filings, economic rationale):

- **Quality:** return on equity/capital persistence (semi-annual/annual balance sheets),
  core operating profit and TTM PAT consistency (explicitly separating `Other Income` and
  `Exceptional Items` from core operating EBIT), leverage and coverage (sector-aware),
  multi-year `3Y/5Y` revenue & core-profit cadence, and operating-margin stability.
- **Cash realism (H1/annual balance-sheet & cash-flow cadence only):** operating cash flow vs
  reported profit divergence (§4B).
- **Valuation (objective PIT ratios in Phase 2/3A):** trailing earnings yield / `P/E`,
  `EV/EBITDA`, `P/B` (primary for financials), and `CFO/FCF yield` vs company's own PIT
  history and PIT sector peers (with explicit lag disclosure when Q1/Q3 P&L is paired
  with the most recent H1/FY Balance Sheet debt/cash).
- **Safety flags (informational first):** promoter pledge % (encumbered / promoter shares and
  encumbered / total shares, handling `NO_PROMOTER_GROUP` safely) and promoter holding
  trend from Reg 31 SHP — surfaced as flags, not automatic exclusions, until validated.
- **Mandatory Financial-Sector (`BFSI`) Isolation:** Banks (Banking Regulation Act formats),
  NBFCs (Ind AS Division III), and Insurers/AMCs have incomparable revenue, `EBIT/EBITDA`,
  inventory/receivables, `CFO` (loan growth is operating cash outflow), and `Debt/Equity`
  semantics. Non-financial screens must exclude BFSI cleanly (`NOT_APPLICABLE_BFSI`), while
  BFSI stocks are evaluated exclusively under a separate frozen Phase-2 BFSI contract (`ROA`,
  `ROE`, `Cost-to-Income`, `GNPA`/`NNPA` or `Credit Cost`, `CAR`/`CRAR`, `P/B`). Silent mixing
  is prohibited.

Phase-2 output is **research reports only** (ranked tables with every input, filing timestamp,
and basis flag shown): no composite score presented as a recommendation, no live labels.

## 4A. Research pillars — adopted framework and dispositions

Owner-expanded framework (2026-12-11): the segment is an investment research platform, not a
single screener. Fifteen research pillars map to phases as follows; anything marked deferred
or rejected needs its own governed decision before work starts:

| # | Pillar | Disposition |
|---|---|---|
| 1 | Business understanding | Phase 2 reports structured exchange-filing facts only (NSE sector/industry classification + Ind AS 108 segment revenue/assets where available in XBRL); qualitative business narrative stays deferred to Phase 5+ |
| 2 | Fundamental analysis | Phases 1A–3A core (standalone vs consolidated & BFSI-separated) |
| 3 | Financial statement forensics | Phase 2 divergence & quality-of-earnings flags (§4B) |
| 4 | Management quality & governance | Phase 2 Reg 31 SHP/pledge flags (Phase 1B input); Phase 5 auditor/RPT/governance event monitoring from exchange disclosures |
| 5 | Competitive advantage / moat | Deferred: no numeric moat score without a screened, filing-measurable definition; narrative evidence only until then |
| 6 | Capital allocation efficiency | Phase 2 candidates incl. multi-year incremental ROCE & reinvestment (§4B) |
| 7 | Industry & competitive analysis | Phase 2 peer-relative screens (PIT sector peers with minimum peer count `N`, else `INSUFFICIENT_PEER_SAMPLE`); TAM/Porter qualitative work deferred |
| 8 | Intrinsic valuation | Split: Phase 3A objective multiples/yields for backtesting; Phase 3B assumption-driven DCF / reverse-DCF / scenario workbench for single-stock inspection only (§4C) |
| 9 | Risk assessment | Split by construction: bhavcopy liquidity/drawdown metrics separate from filing balance-sheet/governance flags (`leverage, coverage, pledge %, earnings volatility`); never conflated |
| 10 | Growth sustainability | Phase 2 `3Y/5Y` revenue & core-profit cadence (ex-Other-Income / ex-Exceptionals) + TTM consistency |
| 11 | Shareholder returns & dilution | Phase 2 split/bonus-adjusted share-count dilution, buybacks, and dividend-payout history (§4B) |
| 12 | Macro & regulatory | Deferred (FII/DII/global context remains separate per swing PRD §4 item 4); regulatory filing events are a Phase-5 candidate |
| 13 | Portfolio construction | Phase 4 paper portfolio (reuses `portfolio_risk.py` sector/correlation/concentration caps; **does not** reuse swing ATR stop-distance R-sizing because thesis exits have no fixed ATR stops) |
| 14 | Investor behaviour/discipline | Rejected as a computed engine; enforced structurally via pre-committed Phase-5 thesis records reviewed on filing dates rather than daily price noise (§4D) |
| 15 | Investment thesis monitoring | Phase 5 core (§4D) |

## 4B. Forensics, capital allocation, and dilution candidates (Phase 2)

Flags explain why a pattern deserves investigation; they are research prompts, not verdicts.
Edge cases below must be frozen explicitly in Phase 2 alongside every formula:

- **Cash-flow divergence (`CFO` vs `PAT`):** Measure signed cash-conversion gap (e.g., `(CFO - PAT) / avg(Total Assets)` and multi-year `sum_3y(CFO) / sum_3y(PAT)`). Guard negative denominators (`sum(PAT) <= 0` → `LOSS_MAKING_OR_NEGATIVE_CFO_NA`, never letting `-CFO / -PAT` appear positive), separate `Other Income` / `Exceptional Items`, and exclude BFSI (`NOT_APPLICABLE_BFSI`).
- **Working-capital divergence (`Receivables` / `Inventory`):** Evaluated strictly on `H1`/`FY` Balance Sheet dates matched to trailing 12M revenue: `ΔReceivables % - ΔRevenue %` (plus DSO change) and `ΔInventory % - ΔRevenue %`. Emit `NOT_APPLICABLE_SERVICE_OR_BFSI` where inventory is structurally absent/immaterial or issuer is BFSI.
- **Goodwill & contingent liabilities:** Track jump in `Goodwill / Net Worth` (`H1`/`FY`) and contingent-liability ratios where structured annual disclosures carry them (`UNAVAILABLE_IN_QUARTERLY` otherwise).
- **Leverage & coverage (`Debt/Equity`, `Interest Coverage`):** Freeze Ind AS 116 lease-liability inclusion rule in Phase 2; emit `EQUITY_NON_POSITIVE` when `Equity <= 0` (never a negative `Debt/Equity`), emit `DEBT_FREE_OR_MINIMAL_INTEREST` when `Interest <= 0`, and exclude BFSI (`NOT_APPLICABLE_BFSI`).
- **Capital allocation & Incremental ROCE:** Require multi-year trailing windows (`3Y`–`5Y`: `(EBIT[t] - EBIT[t-k]) / (CE[t] - CE[t-k])`) to smooth capex/CWIP cycles and avoid 1-year `ΔCE ≈ 0` explosions. Freeze `Capital Employed` definition (explicitly stating `CWIP` and `Cash` treatment); classify `ΔCE <= 0` as a distinct typed state (`ZERO_OR_NEGATIVE_DELTA_CE` — asset-light expansion vs shrinking base, never computing a misleading ratio); exclude BFSI.
- **Dilution:** Measure split- and bonus-adjusted diluted share count growth vs total `PAT` growth (requiring Phase-1A corporate-action adjustment so 1:1 bonuses and splits never masquerade as shareholder dilution!), flagging equity issuance occurring despite claimed free cash generation.
- **Governance & pledge checks:** Measure promoter pledged shares vs both promoter shares and total equity (emitting `NO_PROMOTER_GROUP` safely for zero-promoter companies instead of dividing by zero). Auditor resignation/qualification or RPT notices from exchange announcements are Phase-5 monitoring candidates, never inferred from missing data.

## 4C. Valuation ensemble (Phase 3A vs 3B)

Valuation is split strictly between **objective screening/backtesting (Phase 3A)** and
**assumption-driven single-stock inspection (Phase 3B)**:

- **Phase 3A (objective PIT multiples & yields):** Earnings yield / `P/E`, `EV/EBITDA`, `P/B`
  (BFSI primary), and `CFO/FCF yield` computed solely from PIT filings and same-date
  `nse-bhavcopy` market cap. Guard negative/zero denominators (`PAT <= 0` → `LOSS_MAKING_NA`,
  `EV/EBITDA` → `MULTIPLE_NOT_APPLICABLE_BFSI`), and surface balance-sheet lag when `Q1`/`Q3`
  P&L pairs with an earlier `H1`/`FY` Debt/Cash snapshot.
- **Phase 3B (single-stock DCF, Reverse-DCF & Scenario Bands — never an automated backtest factor):**
  Owner-earnings/DCF, Reverse-DCF implied growth, and bear/base/bull margin-of-safety bands
  **cannot** emit any figure unless the Phase-3B plan freezes and displays the full
  assumption table: `(1)` exact cash-flow/owner-earnings formula, `(2)` WACC / cost-of-equity
  inputs, `(3)` explicit fade horizon and ROIC-vs-reinvestment consistency bound, `(4)`
  terminal growth strictly below discount rate / nominal growth bound (or exit multiple), and
  `(5)` provenance links to filing payloads and calculation version. Every Phase-3B output
  carries the label `SENSITIVITY_MODEL_NOT_PRICE_TARGET` and is excluded from Phase-3A
  automated backtesting to prevent `WACC`/`g` curve-fitting.

## 4D. Thesis monitoring (Phase 5)

- **Thesis record:** At adoption, pre-committed quantitative boundaries are frozen solely
  from PIT filing facts at that date (e.g., core ROCE band, leverage ceiling, cash-conversion
  floor, promoter pledge limit). Re-evaluated strictly on new filing announcements (never daily
  price fluctuations) to produce `ON_TRACK` / `ATTENTION` / `THESIS_BREACHED` audit flags
  with source citations — research prompts only, never automated sell orders or return promises.
- **Structured event monitoring (Phase 5A) vs Guidance/Promise tracker (Phase 5B):**
  Phase 5 begins with deterministic filing-based triggers and structured Reg 30 corporate
  disclosures (auditor changes, debt defaults, major dilution/pledge jumps). Unstructured
  management guidance extraction requires a separate governed Phase-5B plan with mandatory
  verbatim citations and typed `UNVERIFIABLE_GUIDANCE` when numbers cannot be verified.

## 5. Backtest protocol (Phase 3A)

- **Signal & rebalance timing:** Rebalances align to **causal post-SEBI-deadline dates**
  (e.g., first trading session after Feb 15, May 30, Aug 14, Nov 14) using only filings with
  `announcement_datetime <= rebalance_cutoff` (`open[t+1]` execution), plus an explicit
  late/missing-filer rule (`STALE_FILING_EXCLUDED` after `N` overdue days).
- **Universe, delistings & corporate-event continuity:** Point-in-time constituent snapshots via
  `membership.py` where obtainable, else labelled `CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED`
  (weak evidence only). Multi-year backtests must enforce **corporate-merger and delisting
  terminal handling** from official exchange actions (share-swap conversion or last traded
  bhavcopy close, plus lower-circuit/liquidity deferral guards) so delisted/merged companies
  never vanish silently.
- **Dividend & Benchmark TRI parity (`nse-bhavcopy` correction):** `nse-bhavcopy` adjusts
  prices for **splits and bonuses only, not cash dividends**. Comparing price-only stock
  returns against a dividend-reinvested TRI benchmark systematically understates dividend-paying
  value/quality portfolios. Phase 3A must incorporate verified official ex-dividend cash returns
  from NSE corporate actions (`TOTAL_RETURN_EX_DIV`) when comparing against official NSE TRI
  (NIFTY 500 TRI / NIFTY 200 TRI), or report both PRI and TRI with explicit
  `EXCLUDES_DIVIDENDS_LAG_VS_TRI` labelling (`TRI_BENCHMARK_UNAVAILABLE` if official TRI fails
  to ingest, never silently substituting PRI).
- **Costs, cash & validation:** Apply NSE cash-delivery transaction costs (`25 bps` baseline +
  `25/35/50 bps` sensitivity, plus `ADV20` liquidity/impact bounds where sized), explicit
  `0%` idle-cash assumption unless separately benchmarked, time-based IS/OOS splits with an
  untouched final holdout, `filter_funnel` + `OVER_FILTERED_LOW_N`, and a success bar
  **frozen in the Phase-3A plan before running**.
- Unresolved filing-format changes or restatement conflicts produce typed insufficient evidence,
  never inferred values.

## 6. Forward paper protocol (Phase 4)

- Quarterly paper portfolio mirroring frozen Phase-3A screens on live filings, tracked to
  rebalance/thesis-breaker exits each results season. Uses only `BrokerConnector` read-only
  boundaries where holdings checks apply.
- **Strict freeze:** Once a Phase-4 cohort starts, screen parameters are immutable; any
  threshold/rule change initiates a new versioned cohort rather than rewriting history.
- Verdict cadence is quarters-to-years; pass bar (minimum quarters, trades, drawdown, and
  benchmark-relative thresholds) is frozen in the Phase-4 plan informed by Phase-3A evidence.
  Until met, every long-term output remains labelled experimental.

## 7. Relationship to the swing segment

- Independent data, cadence, plans, and evidence. Swing continues its own paper test
  (Plan 94) unaffected.
- Shared plumbing only where contracts already exist: `nse-bhavcopy` daily store,
  `membership.py` / universe snapshots, `StorageRootLease`, and read-only `BrokerConnector`
  portfolio records.
- A stock may appear in both segments with opposite conclusions; outputs must never merge.

## 8. Governance

Every metric/screen/rule follows the STRICT ADOPTION RULE (PRD 2026-12-09 §2.2):
independent derivation, tests-first including PIT-causality cases, IS/OOS A/B versus a
frozen baseline (unscreened universe / benchmark), and independent exact-bytes review.
Official exchange/provider documentation may define *contracts* (endpoint shapes, field
meanings) but never trading logic. Third-party repository code is never copied; at most,
endpoint existence may inform a contract-shape probe with zero copied concepts, lists, or code.

## 9. Delivery slices

| Phase | Deliverable | Evidence gate |
|---|---|---|
| 1A | 10-stock filing probe + PIT financial results store (`P&L`, semi-annual `BS`/`CF`, restatements, FY alignment) + NSE corporate actions (splits/bonuses/dividends/mergers/delistings) | Schema probe sign-off + restatement/versioning & causality fixtures |
| 1B | PIT Reg 31 shareholding/pledge store + official NSE TRI benchmark series + BFSI vs Non-BFSI taxonomy split | Endpoint fixture tests + basis/TRI parity tests |
| 2 | Quality, cash-realism, BFSI-separated, dilution & forensic research reports (zero composite verdicts) | Concept-screening test + edge-case unit tests (`ΔCE<=0`, `PAT<=0`, `NO_PROMOTER_GROUP`, BFSI N/A) |
| 3A | Objective PIT multiples/quality backtest vs dividend-matched TRI benchmark (IS/OOS + delistings) | Frozen success bar met OOS, funnel & `OVER_FILTERED_LOW_N` clean |
| 3B | Single-stock interactive Valuation Ensemble & Reverse-DCF workbench (assumption-transparent, non-screener) | Frozen formula/sensitivity provenance tests + `SENSITIVITY_MODEL_NOT_PRICE_TARGET` label |
| 4 | Quarterly forward paper portfolio (version-frozen cohorts) | Frozen pass bar over multiple results quarters |
| 5A | Continuous structured thesis monitoring (PIT boundaries re-checked on new filings + Reg 30 governance alerts) | Phase-4 verdict first; filing-citation tests |
| 5B | Deferred: unstructured annual-report / management-guidance tracker (AI citation-bound extraction only) | Separate governed PRD/Plan after Phase 5A; `UNVERIFIABLE_GUIDANCE` fail-closed |

Each phase: own plan under `docs/plans/`, Issue, tests-first PR(s), dual independent review,
hosted CI, merge via PR only. Phase boundaries are owner decision points.

## 10. Risks and open questions

- Filing payload / XBRL taxonomy changes without notice → fail-closed parsing with typed
  insufficient evidence; vocabulary fixes follow the probe-fix-test pattern (PR #527).
- Consolidated vs standalone switching mid-history or partial H1 cash-flow XBRL sparsity →
  verified in the mandatory Phase-1A 10-stock probe before freezing TTM/H1 formulas.
- Historical pre-snapshot index membership & old delisted-stock bhavcopy archives → runs
  without historical constituents remain explicitly survivorship-labelled weak evidence.
- Long-horizon verdicts take quarters to years; interim reviews track data/parsing fidelity
  without claiming strategy alpha prematurely.
- Tax, capital-gains holding-period rules (`LTCG` vs `STCG`), and multi-year cash-drag
  modeling remain outside Phases 1–2 and must be explicitly specified before any net-after-tax
  return claim.

---

## Appendix: Change log (v3)

| Section | What changed | Why |
|---|---|---|
| Header | Updated Status to `v3 — DRAFT / owner-amendable framework (updated 2026-12-11)` while keeping phased implementation freeze gates. | Satisfies owner review constraint keeping explicit DRAFT/amendable status without authorizing un-planned coding. |
| `§2` | Consolidated duplicate third-party dataset bullets into one tighter bullet and added explicit bans on merged cross-segment scores and single composite verdict scores. | Removed duplicate text (`v2` had two overlapping aggregator bullets) and hardened the two-segment isolation rule. |
| `§3` | **Corrected SEBI LODR Reg 33 filing fact:** `Q1`/`Q3` carry P&L only (no BS/CF), `Q2 (H1)` carries P&L + BS + 6M CF, `Q4/FY` carries audited P&L + BS + 12M CF (`Q4` standalone P&L often residual). Added non-March FY alignment, no `standalone`/`consolidated` TTM mixing (`BASIS_MISMATCH`), Mainboard `EQ` only (no SME), Reg 31 separate 21-day broadcast stream, NSE corporate actions (incl. dividends/mergers/delistings), TRI benchmark intake, and mandatory **10-stock schema probe first**. | Corrects v2's inaccurate claim that quarterly filings carry balance sheets and CF is annual-only; aligns schema design with actual Indian SEBI LODR filings and prevents silent TTM/basis/delisting corruption. |
| `§4` & `§4A` | Refined Pillars 1, 4, 7, 9, 10, 11, 13, 14: clarified Ind AS 108 segment limit in Pillar 1, minimum peer count `N` (`INSUFFICIENT_PEER_SAMPLE`) in Pillar 7, `Other Income`/`Exceptional` separation & `3Y/5Y` cadence in Pillar 10, split-adjusted dilution in Pillar 11, exclusion of swing ATR stop-distance R-sizing in Pillar 13, and explicit **BFSI isolation** (Banks/NBFCs/Insurers cannot share `EBIT`/`ROCE`/`Inventory`/`CFO`/`D/E` screens). | Fixes hidden accounting distortion across banks/NBFCs, single-company sector niches, and non-operational profit spikes in Indian equities. |
| `§4B` | Hardened mathematical definitions and edge cases for every Phase-2 candidate: `CFO/PAT` accruals & `<=0` guard, `3Y–5Y` multi-year Incremental ROCE + `ΔCE<=0` state + CWIP rule, `H1/FY`-only Working Capital divergence, Ind AS 116 lease/negative-equity/zero-interest guards, **split/bonus-adjusted** dilution, and `NO_PROMOTER_GROUP` pledge handling. | Prevents division-by-zero, misleading positive `-CFO/-PAT`, false 1:1 bonus "dilution" flags, and broken leverage ratios in real Indian filings. |
| `§4C` | Split Valuation into **Phase 3A** (objective PIT multiples/yields with BS-lag and loss-making guards) vs **Phase 3B** (single-stock DCF/Reverse-DCF/Scenario workbench requiring frozen formulas, WACC/g bounds, and `SENSITIVITY_MODEL_NOT_PRICE_TARGET` label — excluded from automated backtesting). | Prevents `WACC`/`g` sensitivity curve-fitting inside automated IS/OOS backtests while preserving full transparent intrinsic modeling for single-stock inspection. |
| `§5` & `§6` | Closed 4 backtest/paper loopholes: (1) flagged **`nse-bhavcopy` excludes cash dividends** (unlike official NSE TRI) requiring `TOTAL_RETURN_EX_DIV` or explicit `EXCLUDES_DIVIDENDS_LAG_VS_TRI` + PRI comparison; (2) anchored rebalances to post-SEBI-deadline dates (`Feb 15`, `May 30`, `Aug 14`, `Nov 14`) + stale-filer handling; (3) added merger/delisting terminal return & lower-circuit deferral rules; (4) enforced immutable cohort versioning once Phase-4 starts. | Prevents systematic underestimation of dividend-paying stocks vs TRI, pre-deadline filing look-ahead, silent delisting survivorship distortion, and retrospective paper tweaking. |
| `§9` & `§10` | Split Phase 1 into `1A` (10-stock probe + PIT results + corporate actions) and `1B` (Reg 31 SHP/pledge + NSE TRI + BFSI schema); split Phase 3 into `3A` (backtest) and `3B` (valuation workbench); split Phase 5 into `5A` (structured filing triggers) and deferred `5B` (AI citation-bound guidance extraction). | Aligns delivery slices with realistic engineering scope and isolates higher-risk unstructured NLP from deterministic core deliverables. |
