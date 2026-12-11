# PRD: Long-Term Investment Segment (Fundamental Research)

Status: **DRAFT v1 for owner review (2026-12-11)** — no implementation starts until the
owner approves this document; each phase then gets its own frozen plan, Issue, tests-first
implementation, dual independent review, PR, and CI per `docs/mandatory-agent-instructions.md`.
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

## 2. Non-goals (binding)

- **No fundamentals in swing.** Swing gates, scoring, and sizing never consume filing
  data. The swing segment is unchanged by this PRD except this written exclusion.
- No crypto, F&O/derivatives, leverage/margin, intraday, or order execution — permanent
  rejections from the swing PRD apply unchanged to both segments.
- No price targets presented as advice, no buy/sell recommendations. Outputs are research
  facts, screens, and labelled hypotheses.
- No third-party processed datasets (aggregator websites/CSV dumps) as data sources.
  Official exchange filings only (Phase 1). No copied thresholds, ratios definitions, or
  rules from external sources — every definition is independently derived and justified
  in its phase plan (mandatory instructions § Independent research logic).
- No live promotion of any long-term rule without backtest (Phase 3) **and** forward
  paper evidence (Phase 4), under the STRICT ADOPTION RULE.

## 3. Data foundation (Phase 1)

**Sources (official only):** NSE financial-results filings (results API used by the
exchange's disclosure pages) for quarterly results; BSE results as a later dual-listing
reconciliation phase. Shareholding-pattern filings (promoter holding/pledge) are a
Phase-2 candidate source, frozen separately.

**Point-in-time (PIT) discipline — the central contract:**

- Every filing is stored immutably with its raw payload, payload digest, symbol/ISIN,
  period end, and **exchange broadcast/announcement datetime**.
- A filing becomes usable only at/after its announcement datetime (causal; no
  look-ahead). Restatements/re-filings are new versions; superseded payloads are kept,
  never overwritten.
- Reported units are preserved as reported (₹ lakh/crore) with explicit normalization
  recorded per field; standalone vs consolidated is an explicit per-record attribute
  with a frozen preference rule (consolidated primary when present — confirmed against
  real payloads in the Phase-1 freeze).
- Quarterly results typically carry P&L and summarised balance sheet; full cash-flow
  statements are annual. Any metric needing cash flow is therefore TTM-annual only —
  Phase-2 definitions must respect this or explicitly defer the metric.
- Storage lives under the data root in its own partition family (e.g.
  `fundamentals/`), never mixed into price partitions. Price context (for valuation
  ratios) reuses the **bhavcopy-only** adjusted price store; providers are never mixed
  in one calculation (owner directive 2026-12-11).

**Phase-1 deliverable:** `fundamentals` ingestion for the evaluation universe (current
Nifty-200 snapshot, labelled survivorship-biased where pre-snapshot dates are used),
raw-payload retention, parsed standardized fields, announcement-aligned availability,
tests with recorded-shape fixtures (synthetic payloads; no live call needed to test).

## 4. Research definitions (Phase 2 — candidates, each screened separately)

Screens are **percentile/distribution-based on PIT data**, not magic thresholds copied
from websites. Candidate families (final formulas frozen per-metric in the Phase-2 plan
after the concept-screening test: plain-language statement, measurability from admitted
filings, economic rationale):

- **Quality:** return on equity/capital persistence (trailing reported quarters),
  earnings consistency (sign and stability of TTM profit), leverage (debt/equity,
  interest coverage), margin stability.
- **Cash realism (annual/TTM only):** operating cash flow vs reported profit divergence.
- **Valuation:** earnings/price multiples vs the company's own history and vs
  point-in-time sector peers; book multiple; dividend yield where paid.
- **Safety flags (informational first):** promoter pledge level/trend, promoter holding
  trend — surfaced as flags, not automatic exclusions, until validated.
- **Sector handling:** financials (banks/NBFCs/insurers) have incomparable leverage/
  margin semantics — either sector-specific definitions or exclusion from generic
  screens, decided and frozen in Phase 2 with rationale. Silent mixing is prohibited.

Phase-2 output is **research reports only** (ranked tables with every input shown):
no composite score presented as a recommendation, no live labels.

## 5. Backtest protocol (Phase 3)

- Signals evaluated at filing announcement + next-session entry (mirrors the swing
  segment's causal entry convention); quarterly rebalance after results season.
- Universe membership must be point-in-time where obtainable; otherwise the run is
  labelled `CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED` and treated as weak evidence.
- Benchmark: broad index price return with dividends labelled as approximation;
  costs per the swing segment defaults (25 bps round trip) plus explicit turnover cost.
- IS/OOS split by time with an untouched final segment; filter funnel with
  `OVER_FILTERED_LOW_N` guard; success bar (outperformance, PF, drawdown limits)
  **frozen in the Phase-3 plan before running**.
- Filing-format changes and restatements are handled by the PIT store contract (§3);
  unresolved mappings produce typed insufficient evidence, never inferred values.

## 6. Forward paper protocol (Phase 4)

- Quarterly paper portfolio mirroring the frozen screens on live filings; positions
  tracked to thesis-breaker exits only (deterioration flags), reviewed each results
  season. No broker calls beyond the existing read-only portfolio boundaries.
- Verdict cadence is quarters-to-years by nature; the pass bar (minimum quarters,
  trades, PF/benchmark-relative thresholds) is frozen in the Phase-4 plan informed by
  Phase-3 evidence. Until then every long-term output stays labelled experimental.

## 7. Relationship to the swing segment

- Independent data, cadence, plans, and evidence. Swing continues its own paper test
  (Plan 94) unaffected.
- Shared plumbing only where contracts already exist: bhavcopy-adjusted prices,
  universe snapshots, storage lease, read-only broker portfolio records (Phase 4+
  long-term holdings health checks are a separate frozen decision).
- A stock may appear in both segments with opposite conclusions; outputs must never
  merge into a single score.

## 8. Governance

Every metric/screen/rule follows the STRICT ADOPTION RULE (PRD 2026-12-09 §2.2):
independent derivation, tests-first including PIT-causality cases, IS/OOS A/B versus a
frozen baseline (unscreened universe / benchmark), independent exact-bytes review.
Official provider/exchange documentation may define *contracts* (endpoint shapes,
field meanings) but never trading logic. Third-party repository code is never copied;
at most, endpoint existence may inform a probe (probe limited to endpoint
existence and contract shapes; no concepts, thresholds, lists, or code are
carried over from any third-party source).

## 9. Delivery slices

| Phase | Deliverable | Evidence gate |
|---|---|---|
| 1 | PIT filings store (ingestion, raw retention, parsed fields, announcement alignment) | Fixture tests incl. restatement/versioning + causality |
| 2 | Quality/valuation screen reports (research output only) | Per-metric screening test + unit tests |
| 3 | PIT backtest vs benchmark, IS/OOS | Frozen success bar met OOS, funnel reported |
| 4 | Quarterly forward paper portfolio | Frozen pass bar over multiple quarters |

Each phase: own plan under `docs/plans/`, Issue, tests-first PR(s), dual R4 review,
hosted CI, merge via PR only. Phase boundaries are owner decision points.

## 10. Risks and open questions

- Filing payload shapes change without notice → fail-closed parsing with typed
  insufficient evidence; vocabulary patches follow the same probe-fix-test pattern as
  the 2021–22 corporate-action classifier fix (PR #527).
- Consolidated vs standalone availability varies by company/period — preference rule
  frozen in Phase 1 after schema probing; mixed-basis metrics are labelled.
- Historical constituent membership for pre-snapshot backtests may remain unavailable →
  survivorship-labelled evidence only.
- Long-horizon verdicts are slow (quarters/years). Interim annual reviews report
  fidelity (did filings arrive, parse, align?) without claiming performance proof.
- Tax, transaction-cost, and liquidity specifics for multi-year holds are out of
  scope until Phase 3 freezes them explicitly.
