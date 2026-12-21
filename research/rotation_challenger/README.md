# Rotation research reproduction

## Rotating allocation-count experiment (separate branch)

The original Selective Sizing four-allocation baseline is extended to
configurable allocation counts 1, 2, 3, 4, 5, 6 and 10 in a separate
research experiment. Rotation-4 retains the frozen original
`(0,5,10,15)` phases and reproduces the corrected Nifty 500 baseline
full-precision. Every variant is replayed on corrected Nifty 500 and
matched symmetric Nifty 500 / Nifty 200 at standard and +25 bps stress
costs, with independent January annual resets, gross-before-cost and
cost/turnover/utilization/holdings/qualification-streak diagnostics.
No default profile, scheduled paper job, broker path or live behavior
changes. Rotation-4 matched the frozen baseline full-precision at both cost
levels on every panel; Rotation-5 regressed on corrected Nifty 500 and no
variant cleared the strict 25% drawdown ceiling or 15% fallback floor. See
[the workflow commands](../../docs/workflows/research-profiles.md#rotating-allocation-count-experiment-separate-research-branch)
and `selective_rotation_allocations_v1.{md,json,html}` plus
`rotation_allocations_*.csv` for evidence and exact reproduction. Separate
`rotation_allocations_diagnostics_v1.{md,json}` and
`rotation_allocations_{issuer_identity,position_overhang,multi_allocation_profitability,repeat_qualification}.csv`
verify validated issuer-code company counts/concentration (1,133 symbols to
968 issuers on corrected Nifty 500), explain the 59-position peak as 40 active
targets plus 19 stale non-EQ/BE quote-gap holdings, and show that stocks held
across all four allocations and accumulated repeated qualifiers supplied
almost all Rotation-4 profit. Those diagnostics inspect finished replays only
and change no strategy rule. Research only; exploratory reconstructed history,
no promotion.

## Unified research profile selector

The permanent seven-profile catalog is exposed by
`research-profiles` / `python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli`:
Swing Growth V3, Swing Growth V4, Fast, Breadth, Defensive, Rank-First Daily
and Selective Sizing (Dynamic Sizing alias). Buffered Breadth and older
walk-forward options remain available with `list --legacy`; V5 is excluded from
the seven core choices and this study. See
[docs/workflows/research-profiles.md](../../docs/workflows/research-profiles.md)
for discovery, fixture execution, configuration and report persistence.

## Default daily research comparison

[Selective sizing](delivery_april_replay_v1.md) is the primary offline research comparison. Rank-First Daily with weak-market retention remains the control. Run from the repository root.

```sh
PYTHONPATH=.:src .venv/bin/python research/rotation_challenger/delivery_notice_scorecard.py
```

Use `--profile daily` to put the control first. Both views compare 12 distinct histories after checking the 4 repeated controls. The latest 3-notice correction comes first for each profile, followed by the earlier 2-notice correction and frozen history. Use `--legacy` to reproduce the earlier 8-row report. Neither profile meets the 25% drawdown ceiling. This selection leaves the scheduled paper planner and live account unchanged.

## Pooled whole-account Selective Sizing comparison

The distinct combined research profile is `selective-sizing-pooled` (original
Selective Sizing ranking, weak-market protection, exit rules and sideways +
elevated-volatility trigger, with one shared ledger and 95-100% objective). It
is compared against `selective-sizing-rotating` (legacy rotating control) and
`rank-first-daily` (matched control) in the fresh Nifty 500/Nifty 200 runner:

```sh
PYTHONPATH=research/rotation_challenger:src:. .venv/bin/python \
  research/rotation_challenger/selective_universe_comparison.py \
  "$HOME/SwingTradingAIAssistantData" --output /tmp/selective-pooled.json
PYTHONPATH=research/rotation_challenger:src:. .venv/bin/python \
  research/rotation_challenger/selective_universe_report.py \
  /tmp/selective-pooled.json
```

The generated `selective_sizing_pooled_comparison_v1.md`, CSV and JSON contain
side-by-side performance, utilization, trigger audit, Q01 actual-fill proof and
reconciliation checks. The report also consumes the corrected Nifty 500 panel
run (`selective_corrected_comparison.py`, frozen capacity checkout first on
`PYTHONPATH`) and the superseded `907723c2` deltas file. Issuer exposure is
aggregated by verified NSE issuer code `ISIN[3:7]`; the static October 2026
`Industry` snapshot is disclosed as the sector-cap proxy because no independent
dated sector map is retained, so these runs remain exploratory reconstructed
history, not point-in-time validation. No scheduled paper, broker or live
change.

## Original rotation prototype

This offline research package copies the 15 December exploratory prototype into the checkout. It retains its fixed data digest, 2015–2026 window and unchanged assumptions. Later daily bars are cut off before checking the digest. The calculation requires the retained NSE adjusted data and membership snapshots under the supplied data root. It intentionally fails if the historical data or membership identities change.

Run from the repository root:

```sh
PYTHONPATH=. .venv/bin/python research/rotation_challenger/rotation.py "$HOME/SwingTradingAIAssistantData"
```

The runner writes rotation.csv, periods.csv, rolling.csv and attribution JSON files in this directory. V3 and V4 daily curves are reconciled with the existing shared replay before comparisons. The prototype evaluates fixed rotation rules and four entry offsets. It is retrospective, does not perform chronological model selection, and is not a walk-forward test. All evaluated dates were already inspected. The 2026 endpoint is partial.

These are preliminary figures, not deployable portfolio results. The available historical universe is survivor biased, membership before 2021 is unavailable, sector mapping is current, corporate actions are not fully reconciled, and orders use same-open sizing. The 25, 50 and 100 bps scenarios are simplified round-trip costs. Cash, real-time liquidity, historical live safety and partial fills are not reconstructed. Do not promote a profile based on these results.

Priority work is point-in-time member and sector history with delisted securities, split and dividend reconciliation, precommitted order sizing, cost calibration, chronological selection with carried positions, and prospective forecasts with outcome timestamps and verifiable provenance. The approved PRD defines acceptance criteria and explains why 10 years of scored walk-forward evaluation requires earlier data.

After the portfolio run, create the machine-readable summary and prior-close regime attribution with:

```sh
.venv/bin/python research/rotation_challenger/report.py
PYTHONPATH=research/rotation_challenger:. .venv/bin/python research/rotation_challenger/regime_report.py "$HOME/SwingTradingAIAssistantData"
```

The daily ledger covers V3, V4, fast and breadth portfolios. The summary labels the 2021–2026 section retrospective because the rules and period have already been inspected. The account carries positions from 2015, so its 2021 result is not a fresh start. The annual selector and portfolio transitions required for a genuine walk-forward test remain unimplemented. The rolling report includes the incomplete final month. Neither the chronological summary nor the rolling output establishes the PRD's 10-year scored walk-forward requirement.

The probability scoring helper accepts independently recorded forecasts, but the daily strategy produces ranks and decisions rather than calibrated probabilities. It cannot verify that a supplied forecast was actually retained before the outcome. No calibration result or daily forecast integration is claimed. Future integration needs an immutable timestamped forecast record, a defined outcome and maturity horizon, then a linked realized outcome with point-in-time source provenance.

A separate fixed-policy chronological replay starts all four books flat in January 2021 and carries each account through the partial 2026 endpoint. It is reproducible with:

```sh
PYTHONPATH=research/rotation_challenger:. .venv/bin/python research/rotation_challenger/fixed_walkforward.py "$HOME/SwingTradingAIAssistantData"
```

It uses fixed rules and performs no model selection or retraining. The rules were developed after the period was known, and the scored horizon is five complete years plus partial 2026. It is a retrospective chronological test, not an independent walk-forward validation.

## Precommitted execution and annual selector

Run the experimental quantity model and coverage audit with:

```sh
PYTHONPATH=research/rotation_challenger:. .venv/bin/python research/rotation_challenger/precommitted.py "$HOME/SwingTradingAIAssistantData"
PYTHONPATH=research/rotation_challenger:. .venv/bin/python research/rotation_challenger/data_audit.py "$HOME/SwingTradingAIAssistantData"
```

The precommitted model sizes at the prior close, reserves existing cash against a buy limit 3% above that close, skips gaps above the limit and forbids spending simultaneous sale proceeds. It submits each sleeve's orders once per 20 sessions. It does not implement unfilled-order retries, exact tick sizes, actual opening auction depth, corporate-action entitlements or raw-price execution. The candidate prices are adjusted. It assumes tradability when an opening bar exists. The separately reported V3 and V4 controls use prior-close commitment and the same buy limit and cost scenarios. Their stop-based sizing and position lifecycle differ from the rotation allocation.

The selector scores the prior calendar year's precommitted fast and breadth shadow accounts at the same cost level, discards any with drawdown worse than 25%, then chooses the higher return. If neither passes or fewer than 200 sessions are present it chooses cash. The choice takes effect at each sleeve's next scheduled rebalance. Holdings remain in the selected account across years. Selection is deterministic and uses past observations, but validation scores use precommitted shadow accounts. The rules and all years were already inspected. This is a retrospective chronological experiment with five complete years plus partial 2026, not the required independently validated 10-year walk-forward.

The defensive candidate halves breadth-controlled weights. Sale win rate and realized profit factor use partial sale events and average cost within each sleeve. They exclude unrealized positions, count repeated partial exits, and cannot be directly compared with V3's closed-position win rate. Closed sleeve-level episodes are also reported and support an approximate comparison with V3 and V4 closed positions. A symbol held in multiple sleeves contributes multiple episodes. They do not measure predictive probability calibration.

The data coverage report counts missing bars within the currently observable cohort or known membership intersection. Before the first retained membership snapshot, it falls back to the current cohort and labels every session as lacking membership. Missing counts can include names not yet listed. The observed union of bar dates is not a verified exchange calendar. The report documents coverage and the existing digest guard fails on unexpected historical revisions. It does not establish a complete point-in-time universe.


## Current acceptance and regime definitions

The owner's joint improvement amendment requires higher net CAGR, closed-position win rate and lower maximum closing drawdown against both V3 and V4, under matched inputs and cost scenarios. All three must improve. Historical results remain insufficient for promotion because the universe is survivor biased, corporate actions are unresolved, all periods are contaminated, and the scored walk-forward span is less than 10 years.

For descriptive market-state reporting, classify each next-session portfolio return using the previous close's median 20-session return of the observed cohort. Above +2% is rally, below −2% is bear, and the inclusive middle range is sideways. These thresholds were chosen for this exploratory report. They describe short-term cohort conditions, not independently verified long-term market regimes. Breadth control itself uses the separate percentage of cohort names above their 50-session average. V3 and V4 apply their own market conditions. Average daily basis points are exposure-dependent and do not measure a causal effect.

Retained daily strategy snapshots already contain digest-bound watch decisions. The research-only `link_daily_outcomes.py` links such a snapshot to a five-session price outcome when supplied a verified calendar and complete bars. No probabilities are invented. The evening retain path now records a digest-bound observation timestamp in a separate research journal. The evening path now appends outcome-availability records using retained calendar and capture evidence. It does not yet publish realized outcomes. Per-instrument corporate-action coverage, next-open linkage and correction processing remain outstanding.

## Fixed active profile evaluation

Run the fixed V3 backtest and uninterrupted 2021–2026 chronological folds with:

```sh
PYTHONPATH=research/rotation_challenger:. .venv/bin/python research/rotation_challenger/fixed_profile_validation.py "$HOME/SwingTradingAIAssistantData"
```

Both intervals call the same V3 ranking and portfolio-selection functions as the evening research decision. Annual folds slice one continuously carried account. Profile, configuration and source hashes are in `fixed_profile_validation.json`. The annual selector in `precommitted.py` is a separate research experiment and does not support promotion. This is a retrospective fixed-policy replay, not an untouched walk-forward. It uses adjusted prices, incomplete membership and an assumption that historical live safety checks pass. Daily safety and holdings inputs must match for decisions to match. Research order execution models precommitted quantities, while the evening report emits a watch and holdings shortlist rather than fills. No historical cash, order-size or fill parity is claimed.

A change to shared strategy source changes the digest checked by the morning projection. A previously saved evening decision with the older version will be rejected until the next successful evening scan writes a fresh decision. No timer was triggered for this work.
