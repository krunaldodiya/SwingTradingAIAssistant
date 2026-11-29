# PRD: Research Level & Exit Evidence v1

Status: **Proposed — narrowed implementation started under Plan 87; portfolio/GTT portion withdrawn**
Date: 2026-11-29
Owner: repository owner
Tracking issue: [#447](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/447)
Scope: Indian NSE listed-equity swing-trading **research and analysis only**. No automation, broker execution, position sizing, advice, or target-price recommendation.

This document contains the 2026-11-29 reference-repository R&D and a complete PRD for the first proposed slice. No implementation is authorised until the owner approves this PRD and a governing Plan is frozen.

> **Owner scope correction — 2026-11-29.** The portfolio/GTT comparison is removed from product scope. GTT is one person's optional external preference, not product truth, and must never be a dependency of the general research tool. A user with no GTT rules must receive the same level evidence. The implemented slice is therefore `research-levels@v1` plus `swing-analysis --levels`; the GTT sections below are retained as historical proposal and are **not** accepted requirements. See `docs/plans/87-research-level-evidence.md`.

---

## 1. Executive summary

The tool is already strong at deterministic data ingestion, provenance, structure and price-action facts, volume, relative strength, market regime, industry participation, safety eligibility, causal candidate scanning, research tiers and read-only broker records. Its remaining user-facing gap is not a missing indicator. It is **how the tool explains the space around a candidate and around an existing holding**.

The tool already computes, in `swing-analysis@v2`:

- the broken high;
- the structural stop and risk per share;
- ATR20 and risk in ATR units;
- extension above the broken high in ATR;
- up to five swing-high resistance clusters and five swing-low support clusters;
- the nearest resistance and support and their distances in ATR.

The candidate brief and the portfolio commands do not expose these levels as first-class research evidence. As a result:

- the external AI cannot answer “where is the next structural resistance?” with admitted facts;
- the tool correctly forbids target prices, but provides no descriptive substitute;
- the portfolio can list GTT rules but cannot compare a GTT trigger with admitted support/resistance;
- users may infer or invent targets, or receive `UNKNOWN` even when admitted levels exist.

The proposed first slice, **Research Level & Exit Evidence v1**, exposes the existing level facts as a versioned, descriptive contract and adds a read-only GTT level check (GTT portion withdrawn by the 2026-11-29 owner correction). It adds no indicator and no target recommendation. A second, evaluation-only phase measures whether the levels are useful over completed windows; no level is promoted into the qualification policy without evidence and owner approval.

The R&D pass reviewed 547 unique GitHub repositories, shortlisted 23 Indian-market research/analysis repositories, cloned 16 for read-only code inspection and inspected four large repositories through GitHub. The strongest cross-repository patterns were:

1. breakout + **next resistance** presentation (Screeni-py);
2. explainable factor/level breakdowns (asircar, xang1234);
3. read-only portfolio X-ray and GTT/exit visibility (PKScreener, Foursight);
4. pre-registered, cost-aware forward-return evaluation (tanmaykaper/Paper-Trading-Bot, amitashwinibhagat);
5. breadth, sector RS/RRG and multi-horizon relative strength as **context**, not signals (xang1234, Myra, RRG-Sector-Rotation-India);
6. fail-closed source status, coverage reporting and snapshot diffs (amitashwinibhagat, xang1234).

The selected first slice is deliberately smaller than the full opportunity map. It directly addresses the owner’s repeated questions about target/exit levels and structural context while preserving the project’s research-only, no-advice boundary. GTT achievability is personal context, not a product requirement.

---

## 2. Problem and current state

### 2.1 What the tool does today

Delivered research path:

```text
provider capture -> retained completed sessions -> structure/price action/volume/RS/regime/industry/events
-> safety eligibility -> causal candidate scan -> analysis/research tier -> external AI explanation
-> read-only broker holdings/positions/orders/trades/GTTs
```

Relevant current contracts:

| Capability | Where | Current output |
|---|---|---|
| Candidate scan | `signal-decisions scan` | `swing-trade-scan@v3`; `swing-trade-brief@v1`; `RESEARCH_CANDIDATE`/`NO_TRADE`/`UNKNOWN` |
| Candidate analysis | `swing-analysis` | `swing-analysis@v2`; strict policy `swing-analysis-policy@v1`; research tier `swing-analysis-research-tier@v1` |
| Level facts | `src/swing_trading_ai_assistant/market_data/swing_analysis.py` | `levels.broken_high`, `structural_stop`, `risk_per_share`, `risk_atr`, `resistance`, `support`, `nearest_resistance`, `nearest_support`, `resistance_distance_atr`, `support_distance_atr` |
| Brief claims | `src/swing_trading_ai_assistant/market_data/signal_decisions_scan_v3.py::build_trade_brief` | stop/risk/volume/candle/RS claims; explicitly forbids target prices and profit-taking exits |
| Portfolio | `portfolio accounts/review/holdings/positions/orders/trades/gtt/snapshot` | Read-only Angel One records; no level comparison, no GTT mutation |
| Evaluation | `grade-decision-evidence`, `scripts/g09_series_report.py`, `signal-decisions track` | Single-page G09 report and descriptive paper tracking; Issue #332 remains open |

### 2.2 The exact gap

Example owner question: “I have a GTT at a price; is that level achievable, and is there a structural level above it?”

Today the tool can show:

- the GTT rule from the broker;
- the current quote/holding;
- the candidate stop/risk if the symbol has an admitted candidate analysis.

It cannot answer, with admitted evidence:

- what the nearest admitted swing-high resistance above the current price is;
- how far that level is in INR and ATR;
- whether the GTT trigger is above that resistance, between support and resistance, or below support;
- whether the level evidence is stale or belongs to a different symbol identity.

The analysis module already calculates the raw levels. The missing work is **contract, projection, validation and explanation**, not a new market calculation.

### 2.3 Why not simply add a target price?

The project’s research-integrity boundary prohibits speculative targets, reward multiples and profit-taking advice. A level is a structural observation; a target is a claim that price will reach it. This slice exposes the observation, not the claim. The brief must label every level as `NOT_A_TARGET`, and a publication gate must reject target/advice language.

---

## 3. Goals and outcomes

### 3.1 Goals

1. Make the existing structural level facts available in the candidate analysis and prompt-ready brief, with exact provenance and session binding.
2. Let a human or external AI explain where the next admitted resistance/support sits and how far it is in ATR, without inventing a target.
3. Add a read-only GTT level check that compares existing broker GTT rules with admitted level evidence and returns an explicit relation or `UNKNOWN`.
4. Add a descriptive evaluation path that measures whether the levels are reached before the stop over completed windows, with no profitability or advice claim.
5. Preserve all existing v1/v2 contracts and behavior; new fields are additive/versioned.

### 3.2 Outcomes

| User | Outcome |
|---|---|
| Owner | Can ask “where is next resistance / is this GTT near a level?” and receive admitted facts or an explicit `UNKNOWN`. |
| External AI | Receives exact levels, distances, session and provenance; can explain but cannot treat them as targets. |
| Research | Can evaluate level usefulness over completed windows before any policy promotion. |
| Operator | No new provider, credential, order, or GTT-mutation path. |

### 3.3 Success measures (descriptive, not profitability)

- 100% of candidate briefs with admitted analysis include a `research_levels` object or an explicit `UNAVAILABLE`/`PARTIAL` status.
- 100% of GTT checks return one of the defined relations or `UNKNOWN`; none silently omits a rule.
- Zero target/advice strings in generated briefs and reports under the publication gate.
- Deterministic replay: identical inputs produce byte-identical level evidence and GTT-check output.
- Evaluation reports coverage, hit/first-touch rates, MFE/MAE and explicit limitations; no return/advice claim.

---

## 4. Non-goals

This slice does **not**:

- emit a target price, reward multiple, `R:R` recommendation, profit-taking exit, or buy/sell/hold recommendation;
- place, modify or cancel orders, GTTs, positions, or broker sessions;
- add Fibonacci, pivot points, order blocks, fair-value gaps, VCP, chart-pattern catalogues, or new technical indicators;
- change the qualification policy, research tier thresholds, safety gates, candidate detection, or Nifty 100 priority;
- run a provider capture implicitly for a holding or GTT check;
- add a new data provider or paid source;
- add historical backfill, walk-forward policy promotion, or profitability claims;
- copy code from an unlicensed repository.

---

## 5. R&D method and findings

### 5.1 Method

- GitHub repository search through authenticated `gh search repos`, using Indian-market, NSE/Nifty, screener, technical-analysis, breadth, relative-strength, portfolio and research queries.
- 547 unique repositories after de-duplication.
- 23 shortlisted for Indian-market research/analysis relevance.
- 16 shallow-cloned into a private temporary cache for read-only code inspection.
- Four large repositories inspected through GitHub because their full clones were 0.8–18.5 GB (`Screeni-py`, `PKScreener`, `Myra`, `NSE-Stock-Scanner`).
- No repository code was executed. Licenses were recorded. All clones were removed after the review.
- The current codebase was independently inventoried for delivered facts, gaps, and the single open Issue.

### 5.2 Strongest findings

| Repository | Relevant idea | Disposition |
|---|---|---|
| `pranjal-joshi/Screeni-py` | Breakout level **plus next resistance**; relative volume, consolidation range, pattern/trend context | **Adopt the level idea**; reject the full pattern catalogue and interactive screen catalogue |
| `pkjmesra/PKScreener` | 40+ scanners, VCP, ATR trailing, portfolio X-ray, backtest summary, barometer | **Adopt ATR/level and portfolio-X-ray concepts**; reject scanner catalogue and automation |
| `xang1234/stock-screener` | India breadth/exposure, industry-group RS/RRG, forward-return scoreboard, Minervini/RS checklist | **Defer breadth/RRG to a later slice**; adopt the forward-return cohort method for evaluation |
| `asircar/nifty-swing-screener` | Explainable factor scoring, ATR-anchored entry/stop/target, signal recency | **Adopt explainability and ATR context**; do not copy the constant R:R gate |
| `amitashwinibhagat/nse-swing-scanner` | Fail-closed source status, coverage gate, T+5/10/20 excess-return cohorts with bootstrap CIs, snapshot diff | **Defer the trust/coverage layer**; use the cohort method in evaluation |
| `nashit8421/price-action-lib` | Confirmed pivots, BOS/CHoCH, clustered S/R with touch/method confluence, FVG/order-block context | **Adopt S/R clustering and structure provenance**; reject the 95-column catalogue and intraday rules |
| `AdroitAnandAI/RRG-Sector-Rotation-India` / `Nirav846/myra` | RS-Ratio, RS-Momentum, RRG quadrants, multi-horizon RS rating | **Defer to a sector/RS slice**; no code reuse (unlicensed/Myra MIT but heavy stack) |
| `aryashreep/nse-stock-analysis` | PPA compression/expansion, ATR stops, risk score, sector RS ranking | **Defer**; position sizing/advice and yfinance-only data are out of scope |
| `tanmaykaper/Paper-Trading-Bot` | Pre-registered variants, IS/OOS split, next-open fills, costs, attribution, completed-bar guards | **Adopt the evaluation method**; reject execution/automation |
| `85599/Research-Copilot-Pro` | Deterministic level validation before display; provenance/report tree; code computes, LLM explains | **Adopt the validation principle**; reject multi-agent decision authority |
| `Shubhamkumartrichy/claude-trading-skills-india` | Breadth pack, RS percentile, MTF confluence, results-event/circuit flags | **Defer**; useful for a later breadth/RS slice |
| `RelativelyBurberry/Indian-Stock-News-Sentiment-Analysis` | Exchange-native identity mapping, confidence-weighted sentiment, time × ticker view | **Defer**; brittle feed and sentiment-as-signal risk |
| `vishalmdi/india-equity-report-skill` | Inline source tags, freshness warnings, missing-evidence sections, publication checklist | **Adopt the publication-gate checklist**; reject Buy/Sell/Hold and targets |
| `h0i5/Foursight` | Read-only holdings table, allocation/watchlist, multi-timeframe tabs | **Adopt read-only UX ideas**; reject buy/sell flows |
| `jugaad-py/jugaad-data` | Bhavcopy delivery %, corporate actions, events, holiday calendar | **Defer data-source decision**; unlicensed, scraping risk |
| `deshwalmahesh/NSE-Stock-Scanner` | Pivot/CPR, ATR/ADX, next-open backtest, risk arithmetic | **Adopt backtest execution convention**; reject position sizing/advice/automation |

### 5.3 Repository manifest

The full manifest, including stars, licenses, languages and inspected commits, is in Appendix A. The list is evidence, not an approved dependency set. No code was copied; several repositories are unlicensed or have ambiguous licensing.

### 5.4 Necessary-only evaluation of the proposed ideas

The project’s Plan 34 rule is “default do not build it.” Applying it:

| Candidate improvement | Concrete unmet question | Smallest adequate alternative | Default disposition |
|---|---|---|---|
| **Level/exit evidence** | Where is the next admitted resistance/support, and is a GTT near it? | Reuse existing `swing-analysis@v2` levels; expose them; add a read-only GTT relation | **Selected for PRD** |
| G09 series/qualification calibration | Does the strict/research policy add value over completed windows? | Existing G09 grader + cohort evaluation; Issue #332 | **Next slice, separate PRD** |
| India breadth + exposure | Is the market/cohort healthy enough for the current scan? | Existing market regime/breadth report; extend only if a named decision needs it | **Deferred** |
| Sector RS/RRG | Is a stock’s sector leading/improving? | Existing industry participation + 20-session RS; add only after evaluation | **Deferred** |
| Source-status/coverage layer | Is a missing candidate a market fact or a source outage? | Existing coverage/freshness commands; unify only if operationally needed | **Deferred** |
| Delivery/institutional data | Does delivery/accumulation add distinct evidence? | NSE bhavcopy delivery source, authorization required | **Deferred** |
| Event/news sentiment | Does news explain the move? | Existing event notices; sentiment is not deterministic | **Deferred/rejected for now** |
| Candidate lifecycle | Is the candidate still valid/expired/duplicate? | Existing age/invalidation/continuity facts; add one lifecycle fact later | **Deferred** |
| Full backtest/walk-forward | What would the policy have returned? | G09 cohort evaluation first | **Deferred** |
| Target/reward/advice catalogue | What price will it reach? | None; outside research integrity | **Rejected** |

---

## 6. Selected first slice: Research Level & Exit Evidence v1

### 6.1 Definitions

- **Broken high**: the confirmed level whose upward BOS/CHoCH created the candidate event.
- **Structural stop**: the policy stop reference (supporting swing low) or an explicit display projection when the policy stop is unavailable.
- **ATR20**: average true range over 20 completed sessions, from the same admitted bars.
- **Nearest resistance**: the closest admitted swing-high cluster above the current close.
- **Nearest support**: the closest admitted swing-low cluster below the current close.
- **Distance in ATR**: `(level − current_close) / ATR20` for resistance; inverse for support.
- **Research level**: a descriptive structural observation. It is **not** a target, forecast, recommendation, order, or profit-taking instruction.
- **GTT level check**: a read-only comparison of an existing broker GTT trigger with admitted research levels.

### 6.2 Contracts

#### 6.2.1 `research-levels@v1`

A standalone, canonical contract emitted for one admitted symbol/analysis. It is a projection of the same values already calculated by `swing-analysis@v2`; it is not a second calculation.

```json
{
  "schema": "research-levels@v1",
  "symbol": "EXAMPLE",
  "isin": "INE...",
  "exchange": "NSE",
  "as_of_session": "YYYY-MM-DD",
  "analysis_identity_sha256": "...",
  "source_basis": "BHARATSTOCK_SOURCE_REPORTED_OHLC",
  "atr20": "12.34",
  "atr_percent": "1.23",
  "broken_high_inr": "100.00",
  "structural_stop_inr": "90.00",
  "structural_stop_source": "POLICY_STRUCTURAL",
  "risk_per_share_inr": "10.00",
  "risk_atr": "0.81",
  "extension_atr": "0.50",
  "nearest_resistance": {
    "price_inr": "112.00",
    "distance_inr": "12.00",
    "distance_atr": "0.97",
    "kind": "SWING_HIGH",
    "touches": 3,
    "anchor_sessions": ["YYYY-MM-DD"],
    "methods": ["PIVOT_CLUSTER"]
  },
  "nearest_support": {
    "price_inr": "95.00",
    "distance_inr": "5.00",
    "distance_atr": "0.41",
    "kind": "SWING_LOW",
    "touches": 2,
    "anchor_sessions": ["YYYY-MM-DD"],
    "methods": ["PIVOT_CLUSTER"]
  },
  "resistance_levels": [],
  "support_levels": [],
  "status": "AVAILABLE",
  "limitations": [],
  "not_a_target": true
}
```

Rules:

- All prices and distances are exact decimal strings; no float arithmetic in the contract.
- `status` is one of `AVAILABLE`, `PARTIAL`, `UNAVAILABLE`.
- `PARTIAL` when only one side exists or ATR is unavailable; `UNAVAILABLE` when no admitted level evidence exists.
- `nearest_resistance` is omitted/null when no swing high is above the close.
- `resistance_levels`/`support_levels` are bounded to at most five levels, ordered nearest-first, with deterministic tie-breaking by exact price then anchor session.
- No `target`, `reward`, `take_profit`, `recommendation`, `buy`, `sell`, or `hold` key.
- `not_a_target` is mandatory and true.
- The contract carries the source analysis identity, session, basis and runtime identity; a reader can verify the exact input.

#### 6.2.2 Host versioning

The existing `swing-analysis@v2` and `swing-trade-brief@v1` remain valid and readable. This slice requires additive host versions frozen in the implementation Plan:

- `swing-analysis@v3`: v2 fields unchanged; each member adds `research_levels` (or a reference to the standalone contract).
- `swing-trade-brief@v2`: v1 fields unchanged; candidate summary adds `research_levels` with the same values and `allowed_claims` attribution.
- `swing-trade-scan@v4`: carries v2 briefs while preserving v3 readers; or an additive brief envelope if the implementation Plan chooses a narrower host change.
- `portfolio gtt-levels` output: new `portfolio-gtt-levels@v1`.

Exact schema numbers are an implementation decision; the PRD requires that no existing version is silently reinterpreted and that all new fields are explicitly versioned.

### 6.3 Functional requirements

| ID | Requirement |
|---|---|
| FR1 | The analysis layer MUST emit `research-levels@v1` from the same admitted bars and pivot/ATR calculation used by `swing-analysis@v2`; no second calculation. |
| FR2 | The candidate brief MUST include the level evidence or an explicit `UNAVAILABLE`/`PARTIAL` status. |
| FR3 | Every displayed level claim MUST be attributed as a descriptive structural projection and labelled `NOT_A_TARGET`; target/reward/profit-taking claims remain forbidden. |
| FR4 | The tool MUST preserve the existing stop/risk fields and policy authority; the new levels do not replace the stop or policy decision. |
| FR5 | A new read-only `portfolio gtt-levels` command MUST compare each current GTT rule with admitted level evidence for the same canonical symbol/ISIN and return a defined relation or `UNKNOWN`. |
| FR6 | Relations MUST include `ABOVE_NEAREST_RESISTANCE`, `BELOW_NEAREST_SUPPORT`, `WITHIN_SUPPORT_RESISTANCE`, `NO_ADMITTED_LEVELS`, `LEVELS_STALE`, `IDENTITY_MISMATCH`, and `UNAVAILABLE`. |
| FR7 | The GTT check MUST include the GTT trigger/limit, live quote timestamp, level as-of session, distances in INR and ATR, and the exact evidence handle. |
| FR8 | The GTT check MUST NOT place, modify, cancel or convert any order/GTT/position; it MAY read the existing read-only broker endpoints. |
| FR9 | The GTT check MUST NOT run a provider capture or a new current-structure observation implicitly. If no admitted levels exist, it returns `NO_ADMITTED_LEVELS`/`UNKNOWN`. |
| FR10 | The level evidence and GTT check MUST fail closed on stale/mismatched identity, missing ATR, missing levels, unsafe paths, malformed records, or unsupported schema. |
| FR11 | The external AI guidance MUST state exactly what the levels mean, what they do not mean, and that the AI must not convert them into targets or recommendations. |
| FR12 | Existing scan/analysis readers MUST continue to work unchanged; the new fields are additive and versioned. |
| FR13 | The implementation MUST add a publication gate that rejects forbidden target/advice strings in generated level evidence and briefs. |
| FR14 | Documentation (`docs/agent-usage.md` and the workflow doc) MUST route level/GTT questions to the new evidence and state the `UNKNOWN`/no-advice boundary. |

### 6.4 GTT relation rules

For a sell GTT, the trigger is the activating price; the limit is a floor. The check compares the **trigger** to admitted levels:

| Condition | Relation |
|---|---|
| trigger > nearest resistance | `ABOVE_NEAREST_RESISTANCE` |
| trigger < nearest support | `BELOW_NEAREST_SUPPORT` |
| support ≤ trigger ≤ resistance | `WITHIN_SUPPORT_RESISTANCE` |
| no resistance and trigger above all known levels | `ABOVE_KNOWN_LEVELS` (with `PARTIAL` status) |
| no support and trigger below all known levels | `BELOW_KNOWN_LEVELS` (with `PARTIAL` status) |
| no admitted levels | `NO_ADMITTED_LEVELS` |
| level evidence older than the allowed window | `LEVELS_STALE` |
| symbol/ISIN mismatch | `IDENTITY_MISMATCH` |
| malformed/unavailable provider record | `UNAVAILABLE` |

A relation is descriptive; it does not say the GTT is good, bad, achievable, or recommended. The output must state the level session and quote timestamp separately.

### 6.5 Failure modes and edge cases

- **No candidate analysis for a holding**: return `NO_ADMITTED_LEVELS`; never fabricate levels or trigger a live research run.
- **Multiple GTTs for one symbol**: evaluate each rule independently; never deduplicate by symbol.
- **GTT side/type**: preserve the broker side/type in the output; do not reinterpret a buy GTT as a sell exit.
- **Resistance/support absent**: `PARTIAL` with the available side; no implied level.
- **ATR absent/zero**: distances are null and status `PARTIAL`/`UNAVAILABLE`; never divide by zero.
- **Level equal to current close**: use exact Decimal equality; relation `AT_LEVEL` where applicable; do not treat as above/below.
- **Corporate action/symbol change**: identity mismatch -> `UNKNOWN`; do not map by name.
- **Stale levels**: a bounded age in completed sessions; exact threshold to be frozen in the implementation Plan. The output names the age.
- **Live quote unavailable**: `UNAVAILABLE`; retained levels may still be displayed, clearly separated.
- **Unsafe private paths**: fail with the existing sanitized error policy.
- **Replay**: identical inputs -> identical bytes; no provider effect for retained levels.

### 6.6 CLI and UX

Proposed commands:

```bash
# Level evidence for one retained analysis / scan member
market-data research-levels --symbol EXAMPLE --storage-root /absolute/private/root --output json

# Candidate brief v2 through the existing scan
signal-decisions scan --storage-root /absolute/private/root --nifty200 --output json

# Read-only GTT level check
portfolio gtt-levels --account "account-name" --storage-root /absolute/private/root --output table
```

`portfolio gtt-levels` output must include one row per GTT rule with:

- account label (never credentials);
- symbol/ISIN;
- GTT side/type, trigger, limit;
- live quote and timestamp;
- nearest support/resistance and distances;
- level as-of session and evidence handle;
- relation and limitations.

The table may be compact; JSON is canonical. The command must not print raw broker payloads or credentials.

### 6.7 Evaluation plan (descriptive only)

Before any level is promoted into a policy, run a pre-registered evaluation over completed windows:

1. **Population**: every scanned candidate in a fixed window, not only winners; include `UNKNOWN`/`PARTIAL`.
2. **Window**: completed 10-session horizon (or another frozen horizon), next-session open execution convention, explicit costs/slippage.
3. **Questions**:
   - Did price first touch the nearest resistance or the structural stop?
   - What were MFE/MAE in INR and ATR?
   - How often was the level available vs `UNKNOWN`?
   - Does the nearest resistance differ materially from simple ATR multiples?
4. **Variants**: nearest structural resistance; 1.5×ATR; 2.5×ATR; no-level baseline. Report all variants, including failures.
5. **Split**: in-sample/out-of-sample; no cherry-picking; report coverage and confidence intervals where applicable.
6. **Claims**: descriptive hit rates and coverage only; no profitability, win-rate promise, target recommendation, or advice.
7. **Promotion**: a future owner-approved Plan may promote a level only after this evidence and independent review; this PRD does not promote anything.

### 6.8 Acceptance criteria

- **Contract**: `research-levels@v1` canonical bytes, exact decimal strings, digest, schema, status, and `not_a_target`.
- **Analysis**: a candidate with admitted levels returns nearest support/resistance and distances; a candidate without returns `UNAVAILABLE`, not a guessed value.
- **Brief**: a v2 brief includes the level evidence or explicit status; allowed claims label every level `NOT_A_TARGET`; forbidden target/advice strings are rejected by a test.
- **GTT check**: above resistance, below support, within range, no levels, stale, identity mismatch and unavailable cases all return the defined relation; one row per GTT; no mutation.
- **Determinism**: same inputs -> same bytes; no provider effect for retained levels.
- **Isolation**: tests use synthetic retained evidence; no production manifest/broker mutation.
- **Compatibility**: v1/v2 readers and existing scan/analysis tests remain green.
- **Quality**: Ruff, Pyright, Vulture, build, full suite, coverage ≥87%, and independent functional/security reviews.
- **Docs**: `docs/agent-usage.md` and the workflow doc explain the levels, GTT check, `UNKNOWN`, and no-advice boundary.
- **Evaluation**: a report is produced with coverage, first-touch and MFE/MAE facts; no profitability claim.

### 6.9 Risks and mitigations

| Risk | Mitigation |
|---|---|
| Levels are read as targets | `not_a_target`, claim wording, publication gate, forbidden-claims tests, docs |
| Pivot/cluster sensitivity | Reuse the existing pivot radius/tolerance; version and expose anchors; no hidden threshold changes |
| Stale levels | Explicit as-of session, age, `LEVELS_STALE`; no silent reuse |
| GTT/quote mismatch | Separate quote timestamp and level session; identity + ISIN; `UNAVAILABLE` |
| Advice creep | No recommendation/position-size/order fields; independent release review |
| Scope creep into breadth/RRG | Separate deferred slices; this PRD only covers levels/GTT |
| Private broker data | Reuse existing read-only portfolio boundary; no raw payloads/credentials in output |
| Unlicensed reference code | No code copy; reference ideas only; license table in appendix |

### 6.10 Rollout

1. **Approval**: owner reviews this PRD; a governing Plan/Issue freezes exact schemas and thresholds.
2. **Phase 1**: `research-levels@v1` + analysis/brief additive fields; tests and docs.
3. **Phase 2**: `portfolio gtt-levels` read-only command; tests and docs.
4. **Phase 3**: descriptive evaluation report; no policy promotion.
5. Each phase is a separate bounded PR with independent functional/security review.

### 6.11 Open questions

- Exact host schema versions (`swing-analysis@v3`, `swing-trade-brief@v2`, `swing-trade-scan@v4`) and whether a standalone `research-levels@v1` is attached or embedded.
- Staleness threshold in completed sessions.
- Whether to expose one nearest level or the top three/five; default proposal: nearest plus bounded lists.
- Whether levels for non-candidate holdings should require a retained `CURRENT_STRUCTURE` observation or a separate explicit research run; default: `UNKNOWN` if absent.
- Whether to include an ATR reference range as descriptive context; default: defer to evaluation.
- How to handle multiple GTTs and buy-side rules in the table.
- Whether the GTT check is a `portfolio` subcommand or a separate read-only command.
- Whether the evaluation horizon is 10 sessions or another frozen window.

---

## 7. Deferred roadmap (not approved)

| Order | Slice | Why it matters | Gate |
|---|---|---|---|
| 1 | **Level & Exit Evidence v1** | Answers the repeated target/exit/GTT question using existing facts | This PRD |
| 2 | G09 series qualification and forward-return cohorts | Tests strict/research policy over completed windows; Issue #332 | Separate PRD; pre-registered evaluation |
| 3 | India breadth + exposure + sector RS/RRG | Adds market/sector context, not entry signals | Necessary-only evaluation; separate PRD |
| 4 | Source-status/coverage + snapshot diff | Distinguishes outage from no-candidate | Operational need |
| 5 | Delivery/institutional and event coverage | Adds objective NSE delivery/event context | Source authorization and provenance |
| 6 | Candidate lifecycle and portfolio hold/exit facts | Validity/expiry and read-only holding context | Separate contracts |

---

## 8. Approval

This PRD is **proposed**, not approved. Implementation MUST NOT start until:

1. the owner accepts the scope and the selected first slice;
2. a governing Plan/Issue freezes the exact contracts, schema versions, staleness threshold and evaluation horizon;
3. the project’s normal tests-first, independent functional/security review and release gates apply.

The R&D references are inspiration only. No repository code is to be copied, especially from unlicensed or ambiguous-license projects.

---

## Appendix A — Repository manifest

| Repository | Stars | License | Language | Inspected commit | Why reviewed |
|---|---:|---|---|---|---|
| [pranjal-joshi/Screeni-py](https://github.com/pranjal-joshi/Screeni-py) | 709 | MIT | Python | `ad1058a` | NSE breakout screener; breakout + next resistance |
| [pkjmesra/PKScreener](https://github.com/pkjmesra/PKScreener) | 415 | MIT | Python | `ab42123` | 40+ NSE scanners, VCP, ATR, portfolio X-ray, backtest |
| [xang1234/stock-screener](https://github.com/xang1234/stock-screener) | 426 | Apache-2.0 | Python | `9edd3f0` | Multi-market screeners, breadth, group RS/RRG, scoreboard |
| [AdroitAnandAI/RRG-Sector-Rotation-India](https://github.com/AdroitAnandAI/RRG-Sector-Rotation-India) | 41 | none | Python | `cd62e5a` | RRG sector rotation formulas |
| [Nirav846/myra](https://github.com/Nirav846/myra) | 2 | MIT | Python | `9b1ae22` | SMC, delivery, RRG, RS rating, data health |
| [ombhojwani11/NSE-Institutional-Swing-Strategy](https://github.com/ombhojwani11/NSE-Institutional-Swing-Strategy) | 2 | none | Python | `714eea4` | Institutional-footprint framework |
| [asircar/nifty-swing-screener](https://github.com/asircar/nifty-swing-screener) | 6 | MIT | Python | `19ba151` | Explainable multi-factor Nifty screener, ATR levels |
| [nashit8421/price-action-lib](https://github.com/nashit8421/price-action-lib) | 21 | MIT | Python | `e94b4a4` | Price action, structure, S/R, FVG/order-block context |
| [deshwalmahesh/NSE-Stock-Scanner](https://github.com/deshwalmahesh/NSE-Stock-Scanner) | 362 | none | Jupyter | `f6f47fa` | Risk/backtest/pivots, next-open convention |
| [tanmaykaper/Paper-Trading-Bot](https://github.com/tanmaykaper/Paper-Trading-Bot) | 2 | MIT | Python | `ce17513` | Cross-sectional momentum, IS/OOS, costs, attribution |
| [85599/Research-Copilot-Pro](https://github.com/85599/Research-Copilot-Pro) | 7 | MIT | Python | `fa78be6` | Deterministic level validation, provenance/report tree |
| [amitashwinibhagat/nse-swing-scanner](https://github.com/amitashwinibhagat/nse-swing-scanner) | 2 | MIT | Python | `68ce08b` | Source status, coverage, forward-return cohorts |
| [jugaad-py/jugaad-data](https://github.com/jugaad-py/jugaad-data) | 601 | ambiguous (“YOLO”) | Python | `0e8dc51` | Bhavcopy delivery/events/corporate actions |
| [aryashreep/nse-stock-analysis](https://github.com/aryashreep/nse-stock-analysis) | 3 | MIT | Python | `fca8875` | PPA, ATR levels, risk score, RS ranking |
| [chandewardnyanesh/nse-swing-screener](https://github.com/chandewardnyanesh/nse-swing-screener) | 2 | none | HTML | `fbce404` | Blocked-reason UX, sector phase, portfolio ladder |
| [RelativelyBurberry/Indian-Stock-News-Sentiment-Analysis](https://github.com/RelativelyBurberry/Indian-Stock-News-Sentiment-Analysis) | 6 | MIT | Jupyter | `ee89b01` | News identity mapping, confidence-weighted sentiment |
| [h0i5/Foursight](https://github.com/h0i5/Foursight) | 42 | MIT | TypeScript | `94ef2b8` | Read-only holdings/portfolio UX |
| [vishalmdi/india-equity-report-skill](https://github.com/vishalmdi/india-equity-report-skill) | 30 | MIT | Markdown | `395bf1e` | Evidence tags, freshness, report checklist |
| [Shubhamkumartrichy/claude-trading-skills-india](https://github.com/Shubhamkumartrichy/claude-trading-skills-india) | 82 | MIT | Python | `b62336d` | Breadth pack, RS percentile, MTF, event/circuit flags |
| [lakshaysinghal/bhavCopy](https://github.com/lakshaysinghal/bhavCopy) | 9 | none | Python | `9ebe8e2` | Thresholded breadth counts |
| [maanavshah/stock-market-india](https://github.com/maanavshah/stock-market-india) | 1056 | MIT | JavaScript | `048b6c1` | NSE/BSE data API |
| [swapniljariwala/nsepy](https://github.com/swapniljariwala/nsepy) | 810 | other | Python | `75ed85c` | NSE data library |
| [vsjha18/nsetools](https://github.com/vsjha18/nsetools) | 911 | MIT | Python | `6581f7d` | NSE data library |

License notes: “none” means no license file was found; those repositories are reference-only and must not be copied. `jugaad-data` claims a non-OSI “YOLO” license; treat it as ambiguous. `Screeni-py`, `PKScreener`, `Myra`, and `NSE-Stock-Scanner` were inspected through GitHub because full clones were large; the listed commit is the inspected default-branch head. The final three data libraries were metadata-reviewed only and were not source-cloned; they are listed to document the data-source survey, not as inspected code.

## Appendix B — Current-tool evidence

- `src/swing_trading_ai_assistant/market_data/swing_analysis.py` already computes `levels.resistance`, `levels.support`, `nearest_resistance`, `nearest_support`, `resistance_distance_atr`, `support_distance_atr`, `risk_atr`, `extension_atr`.
- `src/swing_trading_ai_assistant/market_data/signal_decisions_scan_v3.py::build_trade_brief` exposes stop/risk but not the level evidence; its `forbidden_claims` explicitly reject target prices and profit-taking exits.
- `src/swing_trading_ai_assistant/portfolio/angel_one.py` lists GTT rules read-only; there is no level comparison or mutation.
- `docs/plans/86-additive-research-tier.md` and `research_tier.py` define the provisional `RESEARCH_WATCH` tier; this PRD does not change it.
- Issue #332 remains the only open G09 qualification issue; this PRD does not close or re-scope it.
- The daily research path, safety gates, candidate detection and Nifty 100 priority are unchanged.

## Appendix C — R&D disposition summary

**Adopt in this slice:** descriptive level evidence; read-only GTT comparison; explainable/`UNKNOWN`-first output; provenance and staleness labels; publication gate against advice/targets.

**Adopt in later slices:** forward-return cohort methodology; India breadth/exposure; sector RS/RRG; source-status/coverage; delivery/event data; candidate lifecycle; portfolio hold/exit facts; full evaluation/backtest.

**Reject:** target prices, reward multiples, buy/sell/hold advice, position sizing, broker execution, GTT mutation, intraday/options/crypto, LLM decision authority, unlicensed code copying, scraped provider dependencies, indicator/pattern catalogues without a necessary-only evaluation.
