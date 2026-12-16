# Long-horizon swing research and consistent daily decisions

**Product requirements document · 15 December 2026 · Revised 16 December 2026**

**Current status** — The owner approved research implementation and subsequent amendments. Swing Growth V3 remains the scheduled research reference. No candidate has met the full promotion requirements. The current decisions below supersede conflicting earlier proposals and historical labels in this document.

[Mandate](#mandate) · [Evidence](#evidence) · [Data](#data) · [Execution](#execution) · [Research](#research) · [Validation](#validation) · [Decision rules](#decision-rules) · [Daily experience](#daily-experience) · [Acceptance](#acceptance) · [Delivery](#delivery)

## Current decisions and revision history

The owner approved the original PRD, then directed these changes during implementation. Historical results and prior proposals below remain as an audit trail.

- **Long horizon.** Default to one continuous 2015–2026 account, aiming for 10–15 years. Do not initiate new fresh short-account comparisons. Retain prior short-window results as archival. Require at least ten complete scored walk-forward years before making a walk-forward claim.
- **Current research scope.** Nifty 500 is the default for new research, the installed V3 evening pass, the next-morning projection and the standard backtest and reporting scopes. Prior Nifty 200 runs and explicit legacy overrides are retained. All new performance evidence uses 1 January 2015 through 14 December 2026, Fast, Breadth, Defensive, leading fixed variants, and V3/V4. Walk-forward, pre-2015 acquisition and forecast calibration remain deferred. Candidate promotion requires the earlier validation standard.
- **Capacity and factors.** Run Nifty 500 capacity sensitivity at ₹10 lakh, ₹25 lakh, ₹1 crore, ₹5 crore and ₹10 crore, with base costs of 25/50 bps and separate trailing-turnover stress. Compare momentum, industry-relative, fundamental quality and combined arms after costs only where the time-stamped inputs support each arm. Compare to official Nifty 500 price and TRI histories on matching dates. Measure rolling three-year excess returns, trade quality, utilization and downside. Historical industry classifications and publication-dated fundamentals are eligibility dependencies, never replaced with current observations in confirmatory evidence.
- **History required for future validation.** To score 2015–2024 under the five-year development and one-year validation design, obtain 2009–2013 development data, 2014 validation data and at least 252 earlier exchange sessions for indicator warm-up. The current panel begins December 2013 and uses a survivor-biased cohort. Full membership, sector and corporate-action history remain missing.
- **Controls and one active policy.** Compare V3 and V4 controls. V5 figures below are historical records only, excluded from current experiments and selection. Run one active version and configuration, one evening scan, and project the same retained result in the morning. Backtest and promotion walk-forward use that same fixed profile and decision logic. Annual switching remains historical experimental evidence and cannot establish promotion.
- **Joint improvement.** Apply the one-point practical-tie rule separately to net CAGR, comparable closed-position win rate and maximum closing drawdown versus V3, V4 and the family baseline. A material regression fails independently. The primary 25–30% and fallback 15% to below 25% net CAGR objectives remain unchanged.
- **Market states.** For current descriptive reporting classify the prior-close cohort median 20-session return above +2% as rally, below −2% as bear and the inclusive interval as sideways. These short-term labels inherit cohort bias. Breadth-based strategy rules are separate.
- **Execution and calibration.** Commit quantities and cash before the opening auction with an explicit limit, retain missed fills and stress costs. Adjusted prices, transaction assumptions and corporate-action accounting are still incomplete. Measure calibration only when retained probability forecasts and observed outcomes exist. Current rankings are not probabilities.
- **History acquisition.** The user authorized the integrated NSE Bhavcopy adapter and isolated raw caching. A December 2009 probe returned `SOURCE_INVALID` because the historical CSV has no ISIN column, while the source archive itself was accessible. Preserve raw bytes and hashes. Recover dated identifiers independently rather than assigning present-day identities to old symbols.
- **Delivery status.** A digest-bound daily decision journal exists. Automated five-session outcome linkage with verified calendar, price revisions and corporate-action evidence is not yet complete. The [evidence matrix](../../research/rotation_challenger/EVIDENCE.md) lists current artifacts, validation and blockers. No candidate is promoted.


## Mandate

The owner needs to know whether a portfolio they can follow from daily research can compound through weak markets as well as strong ones. A fresh start in 2021 hides earlier losses. A high signal count says little about capital deployed, and a profitable historical rule is difficult to evaluate if the morning watch uses different picks.

### Eight governing instructions

1. **Primary objective.** Seek 25–30% net compound annual growth (CAGR). Exactly 25% qualifies here. Report results above 30% separately as exceeding the objective and audit their sources.
2. **Fallback objective.** Seek 15% to below 25% net CAGR when no robust primary candidate survives. Below 15% misses both objectives. Classify unrounded returns.
3. **Horizon.** Run the approved continuous historical backtest now. Preserve the approved future requirement for 10–15 scored walk-forward years across market regimes. Training and indicator warm-up do not count.
4. **Review first.** The owner reviewed and approved this PRD before implementation.
5. **Redesign authority.** Future work may add, replace or retire strategies and redesign portfolio construction, risk management, sector analysis, entries, exits and research workflows. Preserve prior baselines for reproduction.
6. **One strategy.** Historical replay, post-market research and pre-market research must share the selected strategy, ranking, portfolio constraints and decision lifecycle.
7. **Independent execution.** After PRD review, make technical and research decisions autonomously within scope. Record trade-offs and failures without repeated routine approval requests. Existing release controls remain binding.
8. **Evidence first.** Prefer reproducible net outcomes and robustness over optimized historical headlines. Publish negative results and retain the reference if no alternative qualifies.

**Recommended direction.** Repair the investable universe and execution model first. Then compare diversified, staggered rotation with breadth control against V3 and V4. Treat the eight technical checks as hypotheses about selection and timing. Do not optimize for more signals. The return bands apply to whole portfolios over full horizons. Regime resilience has separate tests below.

**Scope assumptions for review.** NSE cash equities, daily completed data, long only, no borrowing, ₹1,000,000 starting cash, no contributions or withdrawals. Net means after trading costs and modeled execution friction, before personal income tax. Idle cash earns zero in the base case. Numerical policies below are proposals unless explicitly identified as observed results or existing controls.

## Evidence

The [capacity report](../../research/rotation_challenger/PORTFOLIO_CAPACITY_REPORT.md) and [Nifty 500 migration and factors](../../research/rotation_challenger/NIFTY500_CURRENT.md) contain the latest scope and comparisons. The results below are dated evidence, including earlier explicit Nifty 200 runs.

The [saved reconciliation and audit](../../../long-run-research-2026-12-15/REPORT.md) covers the original comparison. A later [follow-up protocol](../../../long-run-research-2026-12-15/rotation/protocol.md) extends it. Links into `long-run-research-2026-12-15` require the local sibling folder. These private research outputs are outside Git. The [shared study note](../notes/shared-strategy-study.md) describes the initial scope. Its 15-year success standard remains the preferred horizon. This proposal separately labels evidence covering 10 to under 15 years.

### Why 25.38% and 7.39% can both be correct

| Saved V3 run | Trades taken | Total return | CAGR | Realized max drawdown |
|---|---:|---:|---:|---:|
| [1 Jan 2015 – 14 Dec 2026](../../../long-run-research-2026-12-15/2015.json) | 709 | 134.58% | 7.39% | −50.84% |
| [1 Jan 2021 – 11 Dec 2026](../../../long-run-research-2026-12-15/2021.json) | 387 | 283.50% | 25.38% | −19.27% |

The original continuous account had ₹735,601 left at end-2020 and finished at ₹2,345,752. Growth from that balance was about 21.51% annualized. Resetting changes holdings, skipped entries, cooldowns and available cash. The end dates also differ.

The archival evaluator could discard a trade after a future discontinuity, apply cooldowns to skipped trades, fill a closing trail at that close and enter beyond the evaluation boundary. Realized drawdown omitted open losses. The revised replay carries actual accepted positions, marks liquidation equity daily and defers close-based exits. The shorter V3 reset became 24.24% CAGR with −21.42% drawdown. Preserve both methods under explicit version names. Never splice their equity histories.

### Continuous portfolios under common modeled costs

All figures are percentages. The base scenario charges 25 basis points (bps) round trip. The full interval runs from 1 January 2015 through 14 December 2026. Era columns annualize changes in the same account, including carried holdings. The 2026 endpoint is partial. DD measures peak-to-trough closing equity decline.

| Portfolio | 2015–20 | 2021–24 | 2025–26 | Full CAGR | Max DD | CAGR at 50 bps | CAGR at 100 bps | Worst 60-month CAGR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Revised V3 | −5.64 | 22.04 | 18.46 | 6.73 | −50.73 | 4.63 | 0.01 | −11.03 |
| V5 | −1.94 | 22.62 | 26.10 | 10.10 | −43.23 | 8.19 | 0.94 | −8.14 |
| Fast rotation | 9.94 | 55.92 | 2.47 | 22.16 | −43.23 | 20.61 | 17.37 | −1.48 |
| Slower rotation with breadth control | 10.39 | 43.81 | 3.22 | 19.29 | −28.04 | 18.00 | 15.43 | 2.25 |

Sources include [continuous periods](../../../long-run-research-2026-12-15/rotation/periods.csv), [cost and rolling summary](../../../long-run-research-2026-12-15/rotation/rotation.csv) and [rolling observations](../../../long-run-research-2026-12-15/rotation/rolling.csv). The [initial 320 comparisons](../../../long-run-research-2026-12-15/comparisons.csv) reset each period independently. For example, V3 earned 24.56% in a fresh 2021–24 simulation. Rolling windows overlap and the saved study includes a partial final month.

- **Early losses.** Revised V3 lost 29.42% cumulatively through 2020 with a 0.81 closed-trade profit factor. V5 lost 11.12%. [Prior-close attribution](../../../long-run-research-2026-12-15/attribution.json) shows V3 averaged −13.05 bps per day over 174 positive but narrow sessions versus +6.08 over 1,607 positive and broad sessions. Exposure differs. This motivates a breadth test without establishing causation.
- **Concentration in time.** Fast rotation's worst 36-month CAGR was −4.75% versus +0.46% for breadth control. Removing 2021's growth factor and elapsed time reduced the respective annualized results to 16.94% and 14.44%. This [sensitivity calculation](../../../long-run-research-2026-12-15/rotation/stress.csv) retains later portfolio state. It cannot simulate missing that year.
- **Portfolio alternatives.** The [paused exploratory outputs](../../../long-run-research-2026-12-15/rotation/portfolio_rotation.csv) show 20.38% CAGR and −31.64% DD for fast rotation with breadth control, 17.70% and −35.58% for equal initial fast and V5 sleeves, and 15.20% and −38.51% for the volatility target. These extensions followed inspection of earlier results. Their validation is incomplete. The liquid cohort proxy returned 12.95% with −35.63% DD and lacks an investable index's provenance.

The initial V5 result led the original 2015 comparison. The later rotation results come from a separate prototype with different holding and allocation rules. Both studies use a biased panel and optimistic opening-price assumptions. Neither establishes a qualifying fallback.

### What the eight gates actually measure

The [archive](../../../long-run-research-2026-12-15/rotation/archive.json) contains 29 mixed-version reports including four undated reports. Across 25 dated reports, 5,000 evaluations yielded 4,400 safety-eligible rows. Of 174 reconstructed V3 signals, 148 were eligible. Only 12 overlapped the 108 legacy candidate rows representing 44 distinct symbol events. The pair scanner starts with a different population. One row qualified, 18 were watches and 89 did not qualify. The archive also records 16 insufficient-history observations. Keep these separate from the 108.

| Ordered technical requirement | Rows still passing | Lost at step |
|---|---:|---:|
| Valid 20-session range | 108 | 0 |
| Volume at least 1.5× reference | 57 | 51 |
| Bullish body at least 60% | 37 | 20 |
| Confirmed retest | 4 | 33 |
| Weekly uptrend | 1 | 3 |
| Valid demand zone | 1 | 0 |
| Extension within two ranges | 1 | 0 |
| Positive structural risk | 1 | 0 |

The [ordered funnel](../../../long-run-research-2026-12-15/rotation/gate_funnel.csv) attributes losses in this order only. Across all 108 rows, 67 retests were pending. A new event cannot have a later retest yet. In a [historical proxy](../../../long-run-research-2026-12-15/rotation/gate_books.csv), strict event-day qualification yielded zero of 7,343 V3 signals. At the same five-session delay, 589 of 7,326 passed and 422 trades closed. Strict CAGR was 0.47% versus 8.56% without technical screens, with DD of −27.78% versus −31.20%. This suggests a large opportunity cost under those assumptions. Reconstructed anchors, overlapping events and missing historical safety data limit the inference. Keep the separate research tier identifiable.

**Operational checks stay mandatory.** Identity, quote binding, freshness and integrity, price and circuit distance, book liquidity, price history, cash turnover and corporate actions protect daily eligibility. Neither eight-rule group scores sector strength. Peer participation is descriptive. V3 shortlisting allows three per industry, while downstream account checks can block a third or correlation at 0.85. The optional historical sector percentile filter was off. These differences must be visible in reports and reconciled before claiming portfolio parity.

## Data

**D1 · Establish the admissible history.** The observed store covers 2 December 2013 to 14 December 2026, with 3,225 observed sessions and 546,588 unique symbol-days. It covers today's 200 names, only 143 present in 2014. Fourteen third-party snapshots begin on 31 March 2021 with price coverage for 165 of the first 200. Known nonmembers can be excluded while ranks, industry and breadth still use survivors. The current panel supports exploratory work only.

**D2 · Rebuild membership as known then.** Ingest authoritative dated membership changes, announcements, effective dates, ISIN and symbol history, listings, mergers, suspensions, exits and delist consideration. Maintain effective time, publication time, retrieval time, source, revision and checksum. Reconstruct every session from the last admissible snapshot and effective changes. Require a documented publication lag for reconstructed history. Distinguish observed archives, reconstructed data and unknowns. Never backfill a member, sector or event from today's file.

**D3 · Use one eligible population.** Validate the exchange calendar including special sessions. Publish expected, present, tradable, feature-ready and excluded counts each day. Compute market breadth, relative ranks, sector denominators and candidate eligibility from the same dated universe, with explicit feature warm-up masks. Permit pre-membership price history only when actually available then. Stop new buys on removal and apply the frozen disposal rule at the next tradable opportunity. Carry suspended holdings until a documented resolution.

**D4 · Reconcile prices.** Retain raw executable OHLCV, as-of adjusted features and a separate corporate-action ledger. Audit all 298 excess source rows and 21 adjusted moves over 35% against primary records. Check split and bonus quantities, basis, cash dividends, rights and merger proceeds. Book entitlements once. Never erase a position because a later bar is inconvenient. Quarantine unresolved instruments with coverage impact and invalidate any affected scored portfolio until resolved.

**D5 · Admission report.** Require a known membership state for every scored session, 100% classification of expected member-days as observed, documented nontrading or unexplained, at least 99.5% explained per year and 99% per session. Require zero unresolved held valuations, material action errors or unknown classifications used for decisions. Show exclusion sensitivity and missing-sector rates. Block a day below threshold and invalidate the affected fold. Distinguish historical price-only evidence from safety-complete replay. Unavailable live checks remain unknown and preclude an operational equivalence claim.

## Execution

**E1 · Freeze the information clock.** Compute features after session T closes using only inputs available at the declared cutoff. Size integer shares from known prices, settled cash and a predeclared maximum entry price. Reserve fees and cash in deterministic rank order. At T+1 simulate only precommitted quantities within limits. Skip an opening gap beyond the limit. Never resize from an opening print and claim that same print. Compare one further session of delay.

**E2 · Model fills and exits.** No recycling sale proceeds at the same open. Use dated settlement availability. Cap participation initially at 1% of trailing 20-session median traded value and test 0.5%. Simulate partial fills or zero fills on liquidity constraints, locks and suspensions. Report daily-bar fill uncertainty and an adverse bound. Unfilled entry residuals expire unless the profile explicitly schedules a retry. Honor gaps through stops at the worse available price, take the stop first on ambiguous bars, and execute close-based exits no earlier than the next tradable open. Keep blocked exits pending. No fills after the evaluation end.

**E3 · Price friction explicitly.** Version the dated fee, levy, brokerage, spread, impact and slippage assumptions by side and turnover. Use documented rates or label estimates. Compare calibrated net results with separate all-in 25, 35, 50 and 100 bps round-trip scenarios, split equally by side for standardized comparisons. Avoid charging modeled friction twice. Use the worse of calibrated and 25 bps results for objective classification. Stress tests must never lower calibrated costs.

**E4 · Reconcile wealth.** Daily liquidation equity equals cash plus receivables and marked positions less payables and estimated exit costs. Keep reserved cash inside total cash. Record opening wealth, market P&L, distributions, fees, realized and unrealized changes, closing wealth and peak. Reconcile to ₹0.01 per account per session using a documented rounding policy. Report open holdings at the boundary. Compute CAGR as `(ending equity / starting equity) ^ (365.25 / inclusive calendar days) − 1` and DD as the minimum of `equity / running peak − 1`, including initial cash. Flag insolvency as failure.

## Research

**R1 · Freeze the controls.** Reproduce archived V3 separately. Run revised V3, V4, cash, a date-matched broad-market total-return index and an investable equal-weight cohort through comparable accounting. Report index tracking assumptions separately. V3 uses a 20-session breakout or leadership pullback with positive median 20-session market return. V4 adds majority participation above the 50-session mean. Preserve exact versioned parameters. Re-run every applicable control after data or execution repairs.

**R2 · Test portfolio structure before fine tuning.** Register each family, its economic rationale, a simple control and a falsifying result. Use the following sequence. Keep rejected variants in the experiment ledger.

| Hypothesis | First controlled comparison | What would weaken it |
|---|---|---|
| Slower ownership reduces repeated stop-outs | Freeze the [rotation prototype](../../../long-run-research-2026-12-15/rotation/rotation.py) rules below, compare with V3 and V4 | Edge disappears after realistic fills or early losses recur |
| Breadth controls downside | Same ranks with full exposure versus half exposure below 50% breadth | Smaller losses arise solely from lower exposure with worse return than an exposure-matched control |
| Entry timing matters | Breakout versus pullback versus scheduled entry with the same universe and risk budget | Extra delay or small changes in review date erase the gain |
| Exit design drives capital reuse | Hold entries fixed, compare V3's 3R target, low-15 trail and 35-session limit with rank exits and a volatility trail | Gains depend on ambiguous bars or a small set of gap fills |
| Combining strategies diversifies risk | Fixed starting sleeves versus a single pooled account with shared caps and explicit rebalancing | Duplicated positions, costs or correlated losses consume the benefit |

For rotation require 240 prior sessions, price above the 200-session mean and positive average momentum. Fast uses 60- and 120-session returns ending at T. Slow measures returns from T−120 and T−240 to T−20. Rank descending, break ties by stable instrument identifier, select up to ten names with at most two per industry per sleeve, leave empty slots in cash. Review every 20 sessions across four equally funded offsets of 0, 5, 10 and 15 sessions. Publish every offset and the combined account. Reconcile the prototype's second opening opportunity against the proposed precommitted execution policy.

**R3 · Control aggregate risk.** Start with cash-only exposure of at most 100%, ten aggregate names for the pooled challenger, 10% entry weight per issuer, 25% per sector and two names per industry. Compare this constrained version separately with original sleeves. Combine duplicate issuers before enforcing limits. For stop-based entries propose 0.75% equity at initial stop per name and 6% aggregate heat. For rank-only portfolios report a common 10% gap shock and volatility contribution alongside actual loss tails. Never describe a planned stop as a maximum loss. Flag drift, block added risk above caps and schedule reductions at the next permitted review. Compare correlation blocking at 0.85 over 60 completed returns against industry limits alone. Unknown required risk inputs block additions.

**R4 · Attribute regimes causally.** Label each next-session return from the previous close. Use the four combinations of positive versus nonpositive median 20-session return and at least 50% versus lower participation above the 50-session average. Separately tag index above or below its 200-session average, elevated volatility above its trailing three-year 80th percentile and the first 20 sessions after an upward recross. Require sufficient prior history or label unknown. Publish counts, exposure, turnover, contribution, downside, drawdown episodes and recovery time for each group. Preserve losses from existing positions on blocked-entry days. Compare with always-on, half-risk and cash controls. Never choose a strategy using the year or a future market label.

**R5 · Isolate sector effects.** Compare no sector signal, exposure caps only, ranking ties by sector strength, and a hard top-half sector rule. Use point-in-time sectors and the median 20-session peer return excluding the candidate, with at least five valid peers. Report small groups and unclassified names separately. Hold caps constant when testing strength. Run a common-coverage control to measure the effect of missing peers. No live sector filter follows from this proposal.

**R6 · Diagnose gates without starving the portfolio.** On identical anchors compare technical screens off, each alone, all, all minus one, and a ranking-only alternative. Measure event day, first confirmation on days 1–5 and a common day-five landmark separately. Record pass, fail, pending, missing, sole blocker and intersections. Compare accepted and rejected 20-session forward outcomes with identical start and cost rules. Exclude immature outcomes with counts. Then replay portfolios with actual cash, capacity and competing signals. Publish events → eligible names → ranked names → shortlist → planned entries → fills → closed trades. Keep safety fixed in every arm.

## Validation

### Future walk-forward protocol · deferred

For future promotion validation, run a fixed-policy continuous backtest and a separately scored walk-forward account over the **same 10–15 full years**. In each fold use five calendar years for development, one for validation and the next for scoring. Move one year at a time. Load at least 252 earlier sessions for core features and additional history for longer diagnostics. Do not count it as performance. Freeze the research budget, objective, candidate list and deterministic selection rule before accessing scored outcomes.

| Evidence level | First development / validation | First scored year | Last development / validation | Last scored year | Scored span |
|---|---|---:|---|---:|---|
| Existing panel, historical diagnostic only | Insufficient earlier history | None | Insufficient earlier history | None | No admissible walk-forward score |
| Minimum after backfill | 2009–13 / 2014 | 2015 | 2018–22 / 2023 | 2024 | 10 complete years |
| Preferred after backfill | 2005–09 / 2010 | 2011 | 2019–23 / 2024 | 2025 | 15 complete years |

Acquire earlier warm-up history before 2009 or 2005 respectively, counting actual sessions. The present panel supports only a biased descriptive backtest. Continue reporting 2015 through 14 December 2026 as the owner reconciliation window. Append 2026 separately until its final exchange session is verified. If only ten full years of prices are recovered, six years of development and validation leave four scored years. Mark the requirement unmet.

**Fold procedure.** Predeclare the single candidate version, its fixed parameters and execution assumptions before examining scored outcomes. Use V3 and V4 as controls with matched admissible inputs. Remove training labels whose outcome reaches validation and validation labels reaching scoring. Allow at least the longest forward label horizon for purging and exclude unresolved outcomes. Freeze the version before the first scored decision and never select a different profile or tune parameters between scored years. Annual folds report one continuous portfolio and do not trigger a strategy switch. Annual switching results remain archived experiments.

Carry cash, holdings, cost basis, stops, pending exits and drawdown peak across scored years. Start the first scored account flat. Compound daily changes once across nonoverlapping scored dates. Archive the source, configuration and data manifest before the first scored decision. An existing five-year retrospective exercise is not a walk-forward claim.

**Contamination and future evidence.** The project has already inspected 2015–20, 2021–24 and 2025–26. A split at 2025, new code or new data cleaning cannot restore blindness. All historical model selection here is retrospective. Seal any genuinely unexamined older block before inspection and label it an earlier-period replication. Keep a timestamped forward paper ledger for the first full 12 months after the freeze, provisionally January–December 2027 if locked before the first session. Otherwise shift to the first full month after locking. Require at least 240 eligible market sessions and extend if necessary. Any material change restarts that candidate's forward clock. Never overwrite the prior version.

**Uncertainty.** Publish all tried profiles and their selection sequence, year-by-year contributions, leave-best-year-out results, individual offsets, one-session delay, alternative start dates and modest one-at-a-time parameter perturbations of ±20%. Report paired 95% intervals from 2,000 seeded resamples of contiguous 20-session blocks of aligned daily returns, with a 60-session sensitivity. Show the number of independent years and regime episodes. Treat overlapping windows and bootstrap estimates as descriptive uncertainty. A favorable interval cannot repair contaminated selection.

## Decision rules

The table records future promotion requirements. For the current retrospective comparison, use the absolute return bands, 25% drawdown ceiling and one-point comparison rule in Final selection decision. Apply the ceiling at every reported cost for the current shortlist. The future stress limit below applies only to its named promotion protocol. They supplement the [existing adoption requirements](2026-12-09-institutional-swing-risk-and-execution-prd.md) and [project instructions](../mandatory-agent-instructions.md). The earlier study's 25% drawdown ceiling is retained. No current result passes all gates.

| Stage | Proposed requirement | Failure disposition |
|---|---|---|
| Admissible | Both horizons at least 10 complete scored years, D1–D5 and E1–E4 pass, matched controls available | Mark insufficient evidence, no performance claim |
| Return band | Classify by the lower of continuous and compounded walk-forward net CAGR under E3. Report each number and horizon | Below 15% reject. Prefer surviving primary or above-target candidates before fallback |
| Risk | Each base account DD magnitude ≤25%, worst completed rolling 60-month CAGR >0%, at least 80% of completed 36-month windows positive | Reject even if primary return achieved |
| Added value | Walk-forward CAGR at least 2 percentage points above revised V3 and positive excess over both investable equal weight and the total-return index. Report V4 comparison | Retain simpler control if incremental value fails |
| Durability | At 50 bps and independently with one extra session delay, both accounts retain ≥15% CAGR and ≤30% DD magnitude. At 100 bps require positive CAGR. Removing the best complete year must leave ≥10% CAGR | Diagnose friction or dependence, freeze a new hypothesis before retrying |
| Regime coverage | Each core regime has ≥100 scored sessions across ≥3 separate episodes. In each, annualized arithmetic mean daily excess against V3 at 252 sessions per year must be ≥−5 percentage points | Sparse regime means inconclusive. Persistent deficit means reject |
| Sample | ≥100 distinct completed position episodes across ≥30 entry months in walk-forward. For added filters retain ≥30% of matched eligible events and pass the existing filter funnel and low-count checks | Flag `OVER_FILTERED_LOW_N` or insufficient evidence. Never count sleeve duplicates as independent |
| Forward readiness | Frozen paper period complete, ≥30 distinct completed positions, positive net outcome, DD magnitude ≤25%, zero unexplained decision discrepancies or safety bypasses | Extend for low counts. Investigate any breach and block promotion |

Define an episode for regime coverage as a contiguous run in that state. A position episode spans first entry through full exit for an issuer. Count a month-end window only after a verified final session. Apply thresholds before rounding. Document which gate failed first and every other failing gate. Never relax a threshold after viewing results to make a candidate pass.

**Promotion is a separate decision.** Within a return band, prefer lower maximum drawdown, then faster recovery and greater rolling-return consistency. Use stressed walk-forward CAGR and turnover as further comparisons. A qualifying backtest may enter isolated paper observation only. Require independently derived rules, discriminating tests first, frozen in-sample and out-of-sample comparisons, retained funnel evidence, exact-version independent domain and provenance review and applicable release checks before any default can change. Report 10–14 years as minimum-horizon evidence and reserve a 15-year claim for the complete span. No automatic switch. With no survivor, issue a failure report and preserve the reference.

## Daily experience

### One decision record across three workflows

The [local study](../notes/shared-strategy-study.md) describes a shared V3 close decision and a digest-bound morning projection. The saved audit reports four matching signals on copied 14–15 December inputs. That check covers a single watch projection. The [archival CLI](../../src/swing_trading_ai_assistant/historical_evaluation/walkforward_eval.py) and exploratory rotation simulator remain separate. Full portfolio and fill parity are future requirements.

| User and phase | Required behavior | Output |
|---|---|---|
| Researcher running [historical replay](../../scripts/replay_shared.py) | Apply the selected policy to each admissible close, then advance the simulated account with later observed events | Reconstructible decision, plan, fill and wealth ledgers |
| Owner reviewing the [16:45 IST close scan](../../scripts/daily_after_close_scan.sh) | Verify completed exchange session, provider and safety inputs. Evaluate the entire dated universe once before batching dossiers | Ranked watch, holdings actions, portfolio constraints, expiry and unavailable evidence |
| Owner opening the [08:30 IST brief](../../scripts/premarket_brief.sh) | Verify prior completed session, next valid session, profile and digest. Project that decision. Apply only timestamped safety or account changes as a separate overlay | Same ordered research list, changes since close, blocked items and next review |
| Reviewer investigating a difference | Load both input manifests and replay the same phase and account state | First differing input, rule, reason, rank or amount, with both versions |

**P1 · Shared policy.** Extend the [shared decision logic](../../src/swing_trading_ai_assistant/historical_evaluation/shared_strategy.py) behind a single versioned profile resolver. Include universe, regime, entries, exits, sector treatment, gates, sizing, caps, rebalance cadence and fill assumptions in the profile digest. Scheduled consumers resolve the same approved identifier. Explicit research overrides create isolated runs. No silent fallback to an older scanner or profile.

**P2 · Immutable lifecycle.** Persist session, exchange timezone, as-of cutoff, provider revision, input hashes, account timestamp, holdings, cash, unsettled amounts, open risk, pending actions, profile and engine version. Carry stable instrument and event IDs, scores, tie-breaks, reason codes, target weights, reserved quantities and expiry. Track candidate → eligible or blocked → ranked → watch → portfolio plan → simulated filled, partially filled or expired → held → exit pending → closed. Pending confirmations retain the original event date. Append revisions linked to their predecessors.

**P3 · Parity boundary.** Given identical inputs and portfolio state, every adapter must yield identical ordered IDs, rejections, quantities, targets and exit intents at the same phase. A morning price cannot backdate a feature or replace a ranked name. New safety evidence can block an item, and account changes can reduce quantities through the shared policy. Preserve the original and explain the delta. A missing account permits an explicitly unsized watch only. Holdings alone support a capacity check. Require verified cash and open risk for quantities. Resolve historical and daily industry limits in the profile, retaining stricter mandatory safety overlays.

**P4 · Failure behavior.** A stale or missing close, unknown calendar, incompatible digest or incomplete universe blocks the strategy report and dossiers. Display the last valid timestamp and retry state. Suppress duplicate runs using session, profile, input and account hashes. Keep existing holdings and pending risk warnings visible with freshness labels. Never infer an empty portfolio, a tradable open or a successful fill from a watch. Legacy tiers and personal lists remain separately labeled.

### Illustrative screens

Fictional identifiers below illustrate the information hierarchy.

> **After close · Session T · Research only**<br>
> Profile REF-3 · Narrow positive market · 4 eligible watches · 1 portfolio candidate<br>
> AAA ranks first on leadership. Already held. Keep existing exit plan.<br>
> BBB ranks second. Industry capacity reached. No addition.<br>
> CCC ranks third. Eligible for next-session review. Quantity unavailable because cash is stale.<br>
> DDD ranks fourth. No capacity after prior reservations.

> **Before open · Next exchange session**<br>
> Prior close verified · Same four watches · No new ranking<br>
> CCC now blocked by a corporate-action notice. No replacement.<br>
> Holdings snapshot unchanged. Cash refresh required before sizing.

> **Research comparison · Preliminary**<br>
> Breadth rotation · 19.29% modeled CAGR · 28.04% maximum loss from peak<br>
> Return falls in fallback range. Risk limit exceeded. Point-in-time coverage incomplete.<br>
> Walk-forward horizon unverified. Scheduled profile unchanged.

### Reporting contract

Every report leads with admissibility, realized horizon, contamination status, return band, failed criteria and the current scheduled profile. Show continuous versus reset results, gross-to-net bridge, calendar and rolling returns, benchmark excess, daily DD and recovery duration, worst gaps, exposure, turnover, cash drag, trade counts, win rate, payoff ratio, profit factor, sector concentration and contribution by year, regime, issuer, sleeve and exit reason. Show data exclusions and unknowns next to the metrics they affect. Separate plan counts from fills and closed positions.

Deliver a readable Markdown decision memo, machine-readable manifest and CSV or equivalent ledgers for daily wealth, positions, events, funnel, fills, folds and scenario comparisons. Include source revision and local patch hash, dependency lock, dataset and calendar digests, profile, seed, exact invocation, cutoff, trial register and output hashes. Keep raw provider data and account details private. A clean offline replay using the frozen bundle must reproduce decisions and ledger totals. Publish corrected runs under new IDs with a reconciliation bridge.

## Acceptance

Require failing tests before future implementation. Use synthetic fixtures for boundary conditions and retained, sanitized snapshots for representative sessions. The following are planned checks.

| ID | Fixture or action | Required observation |
|---|---|---|
| A1 | Replay archived V3 with preserved inputs and then the revised version | Recover both archived headline rows at displayed precision. Explain each changed trade or cost in a version bridge |
| A2 | Insert a future split, later sector change, delisting and backdated provider revision | Earlier decisions remain identical. Quantities and entitlements change once on the permissible date |
| A3 | Remove a member-day, create a conflicting duplicate, omit a held mark | Coverage thresholds apply, conflict quarantined, affected valuation blocked, no disappearing loss |
| A4 | Simulate a gap, simultaneous stop and target, locked exit, insufficient settled cash and final-day signal | Conservative fills, pending blocked exit, no same-open reuse or out-of-window fill, daily reconciliation within ₹0.01 |
| A5 | Replay identical accounts with held names, an industry conflict, safety exclusion, tied ranks and 11 watches across batches | All three paths agree on decision content and order. Dossier batching leaves picks unchanged |
| A6 | Replay stale cash, missing close, a holiday, a corrupted digest and duplicate invocation | Unsized watch only where valid, no stale picks, one canonical record and explicit reasons |
| A7 | Add a retest only on day three and censor a forward outcome | Pending through day two, earliest confirmation day three, no hindsight fill or immature outcome counted |
| A8 | Change scored-year prices after a fold is frozen and carry an open holding across New Year | Earlier selection unchanged, no leaked labels, wealth and originating exit policy preserved |
| A9 | Classify 14.999%, 15%, 24.999%, 25%, 30% and 30.001%, then inject a risk breach | Miss, fallback, fallback, primary, primary, above target. Risk failure blocks promotion in every case |
| A10 | Reproduce a frozen bundle offline, then change one input hash | Exact decision match on replay. New identity and visible difference after change. No messages, orders or timer activation |

## Delivery

| Milestone | Deliverable and owner | Exit condition |
|---|---|---|
| M0 · Review | Product owner reviews this PRD | Completed. Subsequent owner decisions are recorded above |
| M1 · Evidence | Data engineering produces calendar, identity, membership and action audits | D1–D5 status and available horizons published. If blocked, limit work to labeled diagnostics |
| M2 · Replay | Engineering delivers common policy, account ledger, legacy bridge and offline adapters | A1–A7 and A10 pass, source of every parity difference explained |
| M3 · Evaluation | Research freezes trials, runs controls, ablations, stress and chronological folds when resumed | Backtest results and A9 now. A8 remains part of deferred chronological validation |
| M4 · Observation | Research operates an isolated forward paper comparison | Forward requirements met or explicit failure. No scheduled substitution |
| M5 · Release assessment | Independent reviewers assess exact artifacts under [architecture constraints](../architecture-freeze-v1.md) and release policy | Documented decision, parity rehearsal, previous profile and rollback bundle verified |

**Rollback.** Preserve the last verified profile, executable version, state schema and matching decision digests. On profile drift, unexplained parity failure, data revision invalidating evidence or a safety bypass, suppress affected recommendations, retain holdings warnings and isolate the faulty version. Restore the verified bundle only after compatibility checks. Regenerate the affected close offline and verify the next projection before resuming. Preserve failed artifacts, open-position provenance and original reports. Never replay external deliveries automatically.

**Non-goals.** No live orders, broker connectivity, leverage, derivatives, intraday strategy, guaranteed annual returns, calendar-specific switching, arbitrary post-loss halts, unrestricted parameter search, personal tax engine or wholesale UI rewrite. This PRD changes no strategy, timer, data store or deployment.

## Owner amendment · joint improvement

Evaluate net portfolio CAGR, comparable closed-position win rate and maximum closing drawdown separately against **both V3 and V4** and the applicable family baseline. Use identical eligible universe, dates, starting capital, execution and costs. Classify each exact difference with the one-point practical-tie rule in Final selection decision. A stronger result in one metric cannot offset a material regression in another. Report profit factor, sample counts, regime and cost breakdowns alongside those metrics. Require the same checks in the chronological scored account and disclose uncertainty. Missing matched results, inadequate sample, unavailable probability forecasts or insufficient point-in-time history mean the associated conclusion is inconclusive. Probability calibration applies only where timestamped probability forecasts and observed outcomes exist. Continue V3 unless every applicable validation and promotion criterion passes. Historical V5 artifacts remain archival and are excluded from active comparisons and selection.

## Owner amendment · one fixed active profile

Operate one active profile and one evening scan. The morning brief consumes that retained decision. The historical backtest and promotion walk-forward must use the identical fixed profile version, configuration and shared selection logic for the complete comparison. Carry the portfolio through chronological folds. Treat annual model switching as separate exploratory research that cannot satisfy fixed-profile promotion evidence. V3 remains the scheduled reference and V4 remains an offline control. V5 is excluded from active comparisons.

## Owner amendment · long-horizon reporting

Use 2015–2026 as the standard reported historical account and prioritize 10–15 full years. Stop producing new fresh short-account comparisons. Preserve prior short-window artifacts as archival evidence. Do not label a chronological report a walk-forward result unless at least ten complete scored years exist. Under the five-year development and one-year validation design, scoring 2016–2025 requires development history from 2010–2014, validation in 2015 and at least 252 sessions before 2010 for indicator warm-up. The existing observed panel begins in December 2013 and lacks most of that required prehistory, as well as full point-in-time membership. Mark the scored walk-forward requirement insufficient until those inputs are admitted.

## Owner amendment · signal quality and drawdown

Improve the generation and ranking of valid setups before allocating portfolio capital. Report unique events after a declared deduplication rule, sessions without a setup, longest drought, annual and regime frequency, safety and technical-gate attrition, portfolio rejections and common-horizon net outcomes. Test alternative entries and ranks with sizing, risk and exits held constant against V3 and V4. Evaluate frequency and quality together. Never force a trade to increase activity. Keep one active scan.

Prioritize a strong net return with low drawdown and consistent performance. Report time underwater, longest completed recovery and any ongoing unrecovered period, worst rolling year, positive rolling-year proportion and downside deviation. The 25% maximum drawdown is a ceiling rather than a desired loss. Among candidates meeting all joint return, accuracy and drawdown requirements, prefer the one with lower drawdown, then assess consistency, stress and net return without inventing another numeric threshold.


## Final selection decision · current owner clarification

Evaluate each fixed candidate against V3 and V4 separately on identical admissible sessions, membership, starting cash, costs and execution. A candidate qualifies only if **every** following hard gate passes against **both** controls. Calculate comparisons on unrounded results in the backtest. The same rule applies when the deferred scored walk-forward account becomes available.

| Hard gate | Required result |
|---|---|
| Net CAGR | At least 15% for the fallback band, or at least 25% for the primary band, and no material regression against either control. The primary band extends through 30%. Higher returns are separately labeled above target. Apply the cost and value-added tests in Decision rules. |
| Closed-position accuracy | Closed-position win rate with no material regression against either control, measured using a common episode definition and a declared minimum sample. Record partial exits and repeated sleeve positions transparently. |
| Drawdown | Maximum closing drawdown magnitude no greater than 25% with no material regression against either control. Apply the stated 50 bps and execution-delay stresses. A smaller loss is better. |

For net CAGR, closed-position win rate and maximum drawdown, an absolute difference below **1.00 percentage point** is a practical tie in either direction. At exactly **1.00 point** the movement becomes meaningful. Keep unrounded figures for the decision. Compare to each family baseline as well as both controls when applicable. Any material regression fails independently. Prefer material after-cost CAGR gains and require at least one material improvement before treating an otherwise tied account as improved. The 15% fallback floor, 25% primary floor and 25% drawdown ceiling are absolute. A drawdown at or below 24% has at least one point of margin. Prefer that margin when ranking candidates.

No composite score, higher return, or attractive win rate can compensate for failure of another gate. Missing historical membership, prices, corporate-action entitlements, mature outcomes, comparable trade episodes or fewer than ten complete scored walk-forward years make the corresponding gate **inconclusive**. An inconclusive gate blocks promotion. Probability calibration is reported only where genuine timestamped probabilities and observed outcomes are available.

Among candidates that pass every hard gate and all other admission and release requirements, prioritize the primary return band. Within that band prefer shallower drawdown, then shorter completed recovery and stronger rolling-return consistency. Report ongoing unrecovered periods, time underwater, worst rolling year, downside deviation and stress outcomes. The 25% drawdown ceiling is not a target. If no candidate qualifies, retain V3 and publish the failures.

## Research update · 16 December 2026

The [entry-filter study](../../research/rotation_challenger/entry_ablation.json) compares fixed V3 and V4 controls with two filters under unchanged precommitted account mechanics over the standard 2015–2026 window. Requiring the completed close above the 200-session average improved the exploratory V3 CAGR to 11.24%, closed-trade win rate to 42.00% and maximum closing drawdown to −28.22%, versus 8.90%, 40.84% and −33.04% for V3. The filtered V3 remains below the 15% fallback target and exceeds the 25% drawdown ceiling. Its worst rolling 252-session loss worsened from −25.20% to −27.02%. These retrospective results do not qualify for promotion.

The [signal funnel](../../research/rotation_challenger/signal_funnel.json) separately records 2,960 observed sessions, 1,323 without a V3 ranked setup and a maximum 45-session drought. The [breadth rank ablation](../../research/rotation_challenger/breadth_rank_ablation.json) found that reversing eligible momentum ranks reduced CAGR and win rate despite a shallower drawdown. Neither experiment establishes an independent out-of-sample effect. See the [evidence matrix](../../research/rotation_challenger/EVIDENCE.md) for sample definitions, execution limitations and remaining work.

The 2012 provider probe encountered unsupported corporate-action descriptions. The [offline wording assessment](../../research/rotation_challenger/action_wording_2012.json) proposes classifications for nine of eleven descriptions and retains two general-purpose notices as unresolved. No proposed classification has been admitted into the live provider. The append-only outcome journal accepts already-admitted typed evidence and preserves later corrections. Automatic construction from verified Nifty 200 evidence and the evening workflow remains incomplete. Missing corporate-action coverage remains unavailable rather than an assumed absence.

The [leadership-breakout setup test](../../research/rotation_challenger/setup_ablation.json) increased V3 ranked rows from 7,343 to 10,705 across the same historical period, but reduced CAGR from 8.90% to 5.06% under unchanged portfolio mechanics. On V4 it improved win rate and drawdown while reducing CAGR from 10.20% to 6.79%. Neither result satisfies the separate hard gates. It remains an offline retrospective hypothesis.

## Evidence update · legacy and exchange-wide history

The [research-only as-of legacy probe](../../research/rotation_challenger/legacy_asof_probe.json) returned five January 2012 RELIANCE bars while retaining unknown-event quarantine. An earlier full-year action parse stopped on unspecified general-purpose notices. The current research-only revision isolates identified securities and quarantines affected intervals. The later retrieval time does not prove what was known historically. No active provider or scheduled strategy was changed by this research adapter.

An [exchange-wide liquidity-universe audit](../../research/rotation_challenger/exchange_universe_audit.json) is a separate hypothesis using observed EQ/BE archives and predeclared price, trailing turnover and history floors. It is not a reconstruction of historical Nifty 200. Official-calendar, identity, corporate-action and delisting coverage must pass before it can support a portfolio comparison. The five-session availability monitor now extracts verified capture prices and resolves official opening times from retained calendar evidence, but it does not certify observed outcomes where decision-time identity or corporate-action window coverage is missing.

## Active universe comparison · 16 December 2026

Compare Nifty 200 with Nifty 500 under the same continuous window, capital, execution and cost assumptions. Use historical constituent lists where supported. Where neither side has complete point-in-time coverage, run both on comparably frozen official snapshots and label the comparison exploratory. Report both snapshots, eligible coverage, excluded names, date and identity gaps, liquidity checks and corporate-action limitations. Preserve the separate exchange-wide coverage audit. At the time of this comparison the scheduled profile was Nifty 200 V3. The existing portfolio research command reads checksum-verified raw NSE session archives through the integrated Bhavcopy adapter. This comparison has no separate downloader or parser. Fresh constituent endpoints were unavailable during the run. The official retained Nifty 200 and Nifty 500 files share a declared 15 October 2026 snapshot window end. A matched freeze measures two survivor samples rather than historical index membership. The scored date set comes from the previous 2,960-session replay. The adapter validated 3,204 selected archives including 244 warm-up sessions. All 2,960 scored sessions were available. The 13 July 2020 archive yielded zero usable rows and was outside the reference session set. Exact ISIN and continuous-mark checks admitted 196 of 200 and 475 of 501 snapshot names. All admitted Nifty 200 names also appear in the admitted Nifty 500 sample. Coverage exclusions are recorded by symbol.

## Evidence update · decision identity and action coverage

The evening decision now retains checksum-validated Nifty 200 symbol/ISIN binding when a digest-matched official source was retrieved on the same local session before the scan. Older or unverifiable sources remain explicitly unavailable. The five-session monitor checks that binding against the retained price revision and inspects digest-verified per-instrument action snapshots. A missing explicit coverage interval, stale snapshot or action in the window blocks an observed outcome. Legacy decisions without identity evidence remain unscored. The existing provider snapshot format does not prove complete action coverage, so automated real outcomes are still blocked pending a source contract that can establish it.

The [2012 current-cohort coverage audit](../../research/rotation_challenger/legacy_2012_coverage.json) tests the research-only per-security quarantine across retained archives. It is not point-in-time Nifty membership and does not establish an investable backtest.

## Evidence update · source refresh and Breadth tests

The then-active NSE evening pass checked one same-session official Nifty 200 source before the existing scan, retains its bytes and stops before capture if its symbol/ISIN pairs differ from the governed scan universe. The [isolated public probe](../../research/rotation_challenger/fresh_universe_public_probe.json) matched. No additional scan or profile switch is introduced.

The outcome monitor can retain original date-bounded NSE action responses with request URL, retrieval timestamp, source Date header, bytes and hashes. The [public probe](../../research/rotation_challenger/bounded_actions_public_probe.json) did not supply a coverage or total-count assertion. A missing matching action is therefore not accepted as proof of no action. Actual automatically observed outcomes remain blocked until completeness and decision-time identity can be established.

The [retrospective Breadth study](../../research/rotation_challenger/breadth_buffer_study.json) tests a 2% adjustment buffer and volatility-scaled strength rank. At 25 bps the buffer returned 16.00% CAGR, 53.91% closed-sleeve win rate and −21.32% drawdown versus 15.89%, 53.44% and −21.15% for original Breadth. The slightly worse drawdown and unresolved long-horizon evidence prevent promotion. Volatility ranking produced 15.57% CAGR and −21.64% drawdown. These are contaminated historical experiments, not independently validated performance.

## Current research scope · owner amendment

This earlier implementation phase concentrated on comparable 2015–2026 Nifty 200 and Nifty 500 backtests and improvements to Fast, Breadth and Defensive. Measure instrument-level flat-to-flat outcomes across sleeves, including actual modeled fees, and reconcile realized and unrealized P&L with ending portfolio equity. Compare predeclared signal, exit and exposure experiments with V3, V4 and each family's baseline across costs, regimes and recovery. Seek material gains without offsetting material regressions. Keep daily V3 unchanged. Walk-forward testing, pre-2015 acquisition, forecast calibration and unrelated infrastructure are deferred future work. Preserve prior artifacts and earlier goals as future requirements.

## Current scope · capital utilization

Audit invested market value and cash against daily NAV for the matched 2015–2026 Nifty 200 research accounts. Report average and median exposure, idle and highly deployed days, monthly new instrument episodes and holdings, turnover and fees, and exposure by month and prior-close market regime. Record identifiable causes such as absent signals, risk scaling, size limits and skipped orders, with unknown causes labeled rather than inferred. Compare an unlevered higher-deployment hypothesis on the same account, costs and separate return, accuracy and drawdown gates. Treat exposure associations as descriptive and do not impose trade quotas.

### Capital-utilization results · 16 December 2026

The [matched portfolio and utilization report](../../research/rotation_challenger/PORTFOLIO_REPORT.md) and [monthly data](../../research/rotation_challenger/portfolio_utilization_monthly.csv) cover V3, V4, Fast, Breadth, Defensive and fixed variants. A higher-deployment Breadth test raised 25 bps CAGR from 15.89% to 17.08%, but maximum drawdown worsened from −21.15% to −25.67%; it fails the family drawdown gate and 25% ceiling. No tested family variant improves all three measures against its family baseline at all costs, and none is promoted. Results are retrospective and not reliable investable evidence given missing point-in-time membership and action accounting. The instrument-level outcome definition supersedes earlier closed-sleeve win percentages for current comparisons. See the report for cash, regime and execution diagnostics.

### Selective deployment research · 16 December 2026

The [selective deployment report](../../research/rotation_challenger/SELECTIVE_REPORT.md) evaluates four predeclared retrospective candidates: risk-aware allocations for Fast, Breadth and Defensive, plus a Breadth sector-participation rank. At 25 bps, Fast selective has 14.49% CAGR, 44.64% instrument win rate and −25.50% drawdown; Breadth selective has 13.30%, 52.39% and −18.06%; Defensive selective has 11.22%, 52.57% and −14.07%; sector participation has 10.94%, 51.65% and −18.51%. No candidate improves all three metrics against its family baseline at 25, 50 or 100 bps. The report adds monthly net return distributions and holdings counts and audits same-day fills and unusually large price moves. Corporate-action sensitivity remains unresolved: the diagnostic cannot reconstruct missing entitlements, and static sector classifications and incomplete point-in-time membership remain limitations. This dated result used Nifty 200. The current universe comparison is specified above and walk-forward remains deferred.

### Practical ties and matched signal/exit experiments

The [current comparison report](../../research/rotation_challenger/PRACTICAL_REPORT.md) supersedes earlier strict directional verdicts for the current backtest evaluation. The individual dated runs retain their original verdicts and exact measurements.

### Paired universe results · 16 December 2026

The completed paired comparison covers 90 accounts over 2,960 matched scored sessions. At 25 bps, Nifty 200 to Nifty 500 changed net CAGR from 4.66% to 6.98% for V3, 2.93% to 4.62% for V4, 9.28% to 9.41% for Fast, 11.40% to 10.80% for Breadth, and 6.83% to 8.30% for Defensive. Breadth drawdown worsened from 22.85% to 26.67%. No profile reached the 15% fallback floor on the paired raw panel at any tested cost. Raw prices and ex-post continuous coverage make this a survivor-cohort diagnostic. The adjusted Nifty 200 results are a separate experiment and cannot be spliced into the same comparison. [Paired report](../../research/rotation_challenger/UNIVERSE_REPORT.md), [coverage CSV](../../research/rotation_challenger/universe_coverage.csv) and [monthly results](../../research/rotation_challenger/universe_monthly.csv).

### Starting-capital sensitivity · 16 December 2026

The default backtest starts with ₹10 lakh. Compare it with an offline ₹25 lakh account for V3, V4, Fast, Breadth and Defensive on each paired cohort at 25, 50 and 100 bps. Keep prices, session dates, priorities, rules and cost basis fixed. Controls commit at most 1.5% of prior NAV as risk per entry and at most 20% of NAV as a position at the buy limit, subject to cash. Rotation divides either starting balance equally among four sleeves. Report percentage and rupee returns, win rate, drawdown, exposure, counts and fees. Round shares down in both accounts. Current simulations model fees as a percentage of turnover and have no order size impact, fixed brokerage or actual opening liquidity constraint. Only the starting capital changes in this test.

The completed sensitivity reproduced all 30 ₹10 lakh baseline returns, win rates and drawdowns. Comparing them with ₹25 lakh yielded 28 practical CAGR ties, 27 practical win-rate ties and 13 meaningful drawdown moves. Both daily and closing equity reconstructed within ₹0.01. At 25 bps, Nifty 200 Breadth gained 263.39% on ₹10 lakh and 261.00% on ₹25 lakh, with practical ties in CAGR, win rate and drawdown. The starting-capital changes do not establish an investable result. [Sensitivity report](../../research/rotation_challenger/CAPITAL_SENSITIVITY.md) and [full measurements](../../research/rotation_challenger/capital_sensitivity.json).

### Breadth price-basis reconciliation · 16 December 2026

The legacy 15.89% adjusted-price Nifty 200 Breadth result and the 11.40% raw-price paired result differ in constituent eligibility, available symbol history, industry labels, warm-up and price basis. Reconcile the difference on the same 2,960 scored sessions before interpreting it as a strategy change or comparing additional candidates. Use the legacy adjusted replay only to diagnose its previously reported convention. Book current research execution and position marks using raw Bhavcopy prices.

The existing portfolio research runner uses the retained official annual Bhavcopy action responses for both universes. Require digest validation, consistent terms across retained revisions, an exact ISIN match, an ex-date on the retained session grid, and adjacent raw marks. Book supported whole-share multipliers before the ex-date open, carry the existing rupee cost basis and cancel outstanding instructions for the affected name. Normalize prices and volume in a separate indicator history going forward from each admitted ex-date. Keep exchange quantities, fills, cash and marks in the session’s raw units. Realized episode accounting may express quantities in a common unit for reconciliation.

Dividends, unresolved reorganizations, conflicting notices, fractional share or cash-in-lieu entitlements, combined notices and unsupported identity transitions require further evidence. Retained annual revisions establish a source record of terms and effective dates. They do not prove contemporary publication time, entitlement settlement or complete coverage. The unresolved-event stress holds fills fixed and removes observed event-date price contributions as a diagnostic. It cannot estimate actual entitlements or establish promotion evidence. This work leaves the scheduled Nifty 200 V3 decision path outside the research changes.

At 25 bps the ordered Nifty 200 bridge moved from 15.89% adjusted CAGR to 17.03% when aligning warm-up and static universe rules, 16.67% after the four raw-panel exclusions, 13.33% on matched per-symbol sessions, and 11.40% on the same histories using raw inputs. Verified share actions lift the raw result to 12.84% CAGR with −24.60% drawdown. The equivalent Nifty 500 result is 12.94% with −26.53% drawdown. Neither reaches the fallback band at any tested cost. The unresolved-event price stress is material and cannot be used to certify returns. [Completed reconciliation](../../research/rotation_challenger/BREADTH_RECONCILIATION.md).

### Consolidated action-aware matrix · 16 December 2026

Extend the same verified action method to V3, V4, Fast, Defensive, Breadth and buffered Breadth across both frozen index samples and both starting balances of ₹10 lakh and ₹25 lakh. Each account evaluates the 2,960 scored sessions through 14 December 2026 and 25, 50 or 100 bps modeled costs, with a raw-price control and identical per-name OHLCV history. The action-aware arm supersedes the raw-only metrics for current research. It does not alter the scheduled profile or constitute walk-forward evidence.

Keep verified whole-share quantities and economic basis consistent across the raw executable book, historical indicators, stops and the independent ledger. Cancel affected action-session orders and keep unverified dividend amounts out of cash and NAV. Report the held quantities and instrument-day exposure of unbooked events. Retained Bhavcopy notices contain no verified payment date, so a separately indicated gross dividend amount is only an evidence subtotal. The [consolidated backtest report](../../research/rotation_challenger/CURRENT_ACTION_BACKTEST.md) maps evidence and gaps to each data, execution, research and acceptance requirement.

The corrected matrix completed 72 action-aware accounts and 72 matched raw controls, with all daily and terminal valuations reconciled within ₹0.01. No corrected account reached the 15% fallback. Breadth at ₹10 lakh and 25 bps opened 595 instrument episodes on Nifty 200 and 707 on Nifty 500, with nine yearly increases and three decreases. The 2026 figures are partial through 14 December. [Annual position counts across all profiles and scenarios](../../research/rotation_challenger/action_matrix_annual_trades.csv).

### Attribution and fixed follow-up trials · 16 December 2026

Use the corrected action-aware matrix before further portfolio optimization. Attribute daily NAV changes and worst peak-to-trough loss to holdings and snapshot industries. Report industry exposure alongside losses to distinguish concentration from opportunity. Measure whether actual entries retain positive net price outcomes after 20 observed sessions and disclose the censoring. Keep the unbooked corporate-action scenarios separate from portfolio return. The [follow-up research](../../research/rotation_challenger/PERFORMANCE_GAP_REPORT.md) freezes one persistent-leadership gate, a single-name industry cap per sleeve and one peak-close exit for Fast, Breadth and Defensive across both universes at the three existing cost levels. No combined trials or calibration sweep.

The follow-up completed 54 candidates and reproduced 18 corrected family references. None reached the 15% fallback. A one-name-per-industry cap on Nifty 200 Breadth gave a practical three-metric tie at 25 bps and improved drawdown by 1.14 points at 50 bps, where its CAGR was only 11.14%. Metals & Mining led the worst drawdown losses of the three Nifty 200 references. The material-event stress for Nifty 500 Fast was 5.19 CAGR points with fills fixed, confirming that unbooked event exposures still prevent an investable inference. [All trials and attribution](../../research/rotation_challenger/PERFORMANCE_GAP_REPORT.md).

### Dated entitlement reconciliation · 16 December 2026

Before additional trials, investigate the issuer-days driving the 5.19-point Nifty 500 Fast sensitivity. Admit mismatched bonus notices only with explicit event-specific identifier cross-references, agreeing retained revisions, observed adjacent raw quotes and a verified trading-release date. Observe actual exchange prices without reversing ordinary returns. Record demerger securities as separate in-kind claims. Mark them only from observed listed prices, record unresolved fractions and unpriced gaps, and do not spend or assume their sale proceeds. Treat the resulting marked terminal sensitivity separately from the parent-rule drawdown and closed instrument outcomes.

Official NSE Indices notices establish recoverable membership deltas and prove that revocations and special replacements need separate states. Preserve a frozen cohort until a complete dated chain, authenticated anchor reconciliation and usable price coverage for both indices clear admission. See the [entitlement evidence and membership check](../../research/rotation_challenger/RESOLVED_ENTITLEMENTS.md).

The 72 corrected frozen-cohort runs and 36 Cupid-cutoff runs isolate the material interaction between corporate actions and index membership. At ₹10 lakh and 25 bps, Nifty 500 Fast moved from 11.50% CAGR to 16.18% after verified bonus repairs and to 13.69% when Cupid was held out before its documented 30 September 2026 addition. Its drawdown remained 30.22%. The Fast residual held-event sensitivity is 2.56 points in the cutoff scenario. No cutoff account clears the 15% floor and 25% drawdown ceiling together. The separate terminal child-security mark supplies no sale cash and does not close the unpriced NAV intervals. [Matched comparisons](../../research/rotation_challenger/resolved_event_comparison.csv) and [sampled official membership changes](../../research/rotation_challenger/official_membership_examples.csv).

### Historical membership sensitivity · 16 December 2026

Use the existing action-aware research runner and integrated Bhavcopy cache to measure the impact of verified dated changes in both indices. Retain the action-aware frozen cohorts as comparators. Replay the same six profiles, 2,960 sessions, capital levels and cost assumptions. Apply dated eligibility to the breadth inputs, close ranks and purchase permissions on the next session. Reconcile holdings through the existing raw-price exits and action rules. Admit historical entrants, exits and aliases only when verified notices and unambiguous archive identities support them.

The dated-evidence replay retains the October 2026 cohort on unknown symbol-days. It reports those fallback counts, the priced and unmatched securities, and the separate dated intervals. Complete point-in-time validation still requires authenticated constituent anchors around the missing intervals, a reconciled inventory of special notices, and usable identity-linked marks for suspended, discontinued or revised listings. Scheduled research used Nifty 200 V3 at the time. [Method, results and artifacts](../../research/rotation_challenger/MEMBERSHIP_SENSITIVITY.md).

The 72 matched backtests used 1,726 official notice clauses. They change the eligible set in 2,510 Nifty 200 sessions and 2,698 Nifty 500 sessions. Frozen eligibility still supplies 96.72% and 97.03% of admitted member-sessions respectively. None of the accounts reaches 15% net CAGR. Nifty 500 buffered Breadth leads at ₹10 lakh and 25 bps with 14.38% CAGR, 51.11% instrument win rate and 24.05% drawdown. Its 1.55-point return decrease from the frozen reference is material. Drawdown exceeds 25% at 50 and 100 bps for both capital levels. This evidence leaves the return objective unmet and point-in-time validation inconclusive. [Full matched metrics](../../research/rotation_challenger/membership_comparison.csv).

### Historical quote recovery · 16 December 2026

Research must admit a historical security by its then-observed trading identity, quote, decision-time feature history and dated membership evidence. A later suspension, delisting or identifier change cannot disqualify its earlier trading history. Keep held quantities on missing-price sessions and report both a zero mark and a last-observed-close sensitivity where applicable. Neither valuation generates an execution. Queue the exit for the next permitted observed open and reconcile daily cash, holdings and ending NAV. Recognize confirmed corporate action terms exactly once. An unmatched old-to-new ISIN or unverified distribution remains unresolved.

The retained derived Nifty 200 lists fail the effective-date check despite matching the latest anchor. The separate derived arm measures input sensitivity. Complete Nifty 200 and Nifty 500 acceptance requires authenticated membership states, dated security-master joins and settlement evidence for materially affected holdings. Daily research used Nifty 200 V3 at the time. Walk-forward remained deferred. [Recovery report and acceptance audit](../../research/rotation_challenger/HISTORICAL_QUOTE_RECOVERY.md).

The initial recovery found usable EQ quotes during bounded membership for 82 of 82 prior Nifty 200 exclusions and 322 of 328 Nifty 500 exclusions. The rejected derived lists agreed with both sides of only 16 of 208 checkable official effective changes. The official-only 25 bps replay brought Nifty 500 Breadth and buffered Breadth above the 15% floor with drawdowns below 25% at ₹10 lakh. Both failed the floor and cap at 50 bps. Treat them as sensitivity findings. The supplemental official replay corrects a Hotel Leela ticker discrepancy and models the public Hexaware suspension notice with an observed pre-suspension opening fill, with no assumed tender or cash credit. [Security-level evidence](../../research/rotation_challenger/historical_quote_recovery_coverage.csv) · [Matched quality and costs](../../research/rotation_challenger/historical_quote_recovery.json).

The supplemental 72-account replay recovered a further 154 EQ member sessions for Hotel Leela, taking Nifty 500 to 323 of 328 former exclusions, and verified 12 modeled Hexaware exits at the 23 October 2020 raw open. No account ended with an unpriced holding. Nifty 500 buffered Breadth retained 15.82% CAGR, 51.07% closed-instrument win rate and 24.89% drawdown at ₹10 lakh and 25 bps. It failed the absolute net return and drawdown gates at 50 bps and failed the drawdown gate at ₹25 lakh and 25 bps. The long-run objective and promotion evidence remain unmet. [Final official-overlay evidence](../../research/rotation_challenger/historical_quote_announced_exit.json).

### Consolidated 2015–2026 acceptance audit · 16 December 2026

Use the latest announced-exit official overlay for current retrospective headlines. The audit reconciles annual flat-to-long instrument episodes against the fill ledger and reports both capital levels and all three costs. At ₹10 lakh and 25 bps, only Nifty 500 Breadth and buffered Breadth meet the numeric fallback and drawdown gates. Their gains over both controls do not survive the required 50 bps stress. Keep the dated membership, sector, settlement and look-ahead limits attached to any quoted CAGR. The audit closes the current comparison and reporting scope. Walk-forward, new parameter trials and live changes remain outside it. [Consolidated audit](../../research/rotation_challenger/CURRENT_BACKTEST_AUDIT.md) · [Annual and full-period metrics](../../research/rotation_challenger/current_backtest_summary.csv).


### 16 December revision · Nifty 500 default and evidence status

The installed evening and morning services now default to Nifty 500 with V3. Official records from the current session bind the adjusted capture, raw archive and scanner. Only the evening service creates the ranked decision. Morning and desktop research read the same digest and reject an unverified or wrong-universe result. Explicit Nifty 200 rollback remains available for both services. The [migration evidence](../../research/rotation_challenger/nifty500_daily_verification.json) records 200 histories before the backfill and 496 aligned 120-session histories after the integrated downloader appended the remaining 35,520 bars. Coverage is through 14 December. A completed full-coverage scheduled pass is pending.

The [180-account capacity analysis](../../research/rotation_challenger/PORTFOLIO_CAPACITY_REPORT.md) finds meaningful performance and execution differences at ₹10 crore under the predeclared participation limits. Buffered Breadth earns 15.75% net CAGR with a 26.08% drawdown in the 25 bps whole-share sensitivity. At the 1% cap and 45 bps charged cost it earns 14.74% with 27.68% drawdown. The absolute return floor and drawdown ceiling remain independent.

The [factor comparison](../../research/rotation_challenger/NIFTY500_CURRENT.md) adds the industry-relative variant and the verified Nifty 500 price index. Buffered Breadth earns 16.03% at 25 bps and 14.85% at 50 bps. Its 25 bps CAGR increase over absolute momentum is a practical tie. The initial benchmark used 2,959 price closes. The follow-up below supersedes that coverage and adds the gross total-return comparison. Complete membership and industry history, settled corporate actions, walk-forward evidence and candidate promotion remain pending.


### 16 December follow-up · Exact-session benchmarks and quality availability

The [Nifty 500 factor report](../../research/rotation_challenger/NIFTY500_CURRENT.md) now measures both official price and gross total-return performance on all 2,960 scored closes. The official daily index report supplies the 2 March 2024 price close omitted by the historical price API. The current NSE Indices total-return route supplies the full gross TRI series, including that special session. Both benchmark sources include 13 July 2020. That date is outside the portfolio replay and is excluded from both comparisons. Benchmarks are before account trading costs and the gross TRI assumes dividend reinvestment. Some replay cash entitlements remain unresolved.

The factor runner accepts retained NSE filings and independently verified PDF claims. An annual record must be audited and consolidated, tied to the historical trading identity and public by 15:30 IST on the decision session. One verifiable public dissemination timestamp is sufficient. When a later valid source timestamp exists, use it. Day-only public evidence becomes available from the next local calendar day, and comparatives carry the source report's publication time. Use verified fiscal-year contexts and three consecutive published filings. The quality-only and combined arms share a restricted momentum control. The study requires at least 10 verified names and at least 80% coverage of every nonempty Fast and Breadth ranking event.

The [expanded Nifty 500 filing inventory](../../research/rotation_challenger/NIFTY500_FILING_COVERAGE.md) supersedes the five-issuer estimate. The initial 980-ticker evidence admitted 948 annual profit and equity sets across 561 tickers. A subsequent consistency check quarantined 121 allocations, and the rank trace identified delayed ISIN changes and a missing industry classification among the three original issuers with a complete fiscal-year sequence. The page-reviewed PDF bridge added audited figures for six early and recent rank-cohort issuers, with verifiable source-time and trading identity. The legacy feed has no structured attachments for FY2012–16 in the retained roster. Expand the publication-dated FY2012–14 PDF archive on the actual early rank cohort and verify recent structured filing and issuer identity links at scale. The [coverage replay](../../research/rotation_challenger/nifty500_quality_pdf_replay.json) is the acceptance evidence for this stage.

A separate single-year ROE overlay keeps all momentum candidates in the ranking and leaves their baseline scores intact when ROE is missing. Use a 20% weight on centered percentile ROE where at least 10 candidates and 20% of the rank have timely facts. Test full-window performance only after clearing at least half the nonempty ranks in four calendar years, including one before 2020. The overlay cleared that coverage in 2023–25 only. The three-year quality model recovered 302 of 123,930 observations, but all 1,184 events still failed the 80% and 10-name per-rank requirement. Neither research arm has an after-cost portfolio result.

The [rank-frequency recovery follow-up](../../research/rotation_challenger/NIFTY500_FILING_RECOVERY_STUDY.md) supersedes that coverage status. It recovered 88 reviewed PDF fact sets from 32 issuers. The unchanged single-year gate passed in 2015, 2023, 2024 and 2025. In the admitted 25 and 50 bps comparisons, all eight single-year overlay accounts had lower net CAGR than matched momentum, by 0.11 to 0.83 points. Buffered Breadth reached the fallback only at 25 bps, with 15.03% net CAGR and 24.77% drawdown. The 50 bps result missed both absolute thresholds. This overlay remains research-only. The three-year arm has 1,037 verified observations but still fails the per-rank gate everywhere. On the retained sources, even an optimistic date-and-document ceiling covers zero of 100 three-year ranks in 2021. Before further three-year extraction, obtain original dissemination evidence for the exact dates, historical identities and consolidated flows, equity and borrowing figures required by the [dated-source ceiling](../../research/rotation_challenger/nifty500_filing_recovery_ceiling.json).

An isolated default-Nifty-500 replay passed from retained scanner evidence through the evening report writer to the next-morning V3 projection. The morning reproduced the same digest, ordered signals, watch and shortlist and rejected corrupted and wrong-universe evidence. The replay used fixture observations and bars. Neither installed research timer was started. Active V3 and the deferred walk-forward scope remain in force.
