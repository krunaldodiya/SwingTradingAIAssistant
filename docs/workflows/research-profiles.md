# Research profile catalog and selector

The unified catalog is the stable entry point for choosing a research profile.
It routes each name to the engine that already owns that strategy; it does not
change strategy logic, scheduled paper, broker permissions or live defaults.

## Seven core profiles

| Stable ID | Display name | Engine | Historical universes |
|---|---|---|---|
| `swing-growth-v3` | Swing Growth V3 | `walkforward_eval` | `NIFTY_500`, `NIFTY_200` |
| `swing-growth-v4` | Swing Growth V4 | `walkforward_eval` | `NIFTY_500`, `NIFTY_200` |
| `fast` | Fast | `rotation_challenger` | fixture only; historical route unavailable |
| `breadth` | Breadth | `rotation_challenger` | fixture only; historical route unavailable |
| `defensive` | Defensive | `rotation_challenger` | fixture only; historical route unavailable |
| `rank-first-daily` | Rank-First Daily | `rotation_challenger` | `NIFTY_500`, `NIFTY_200` |
| `selective-sizing-pooled` | Selective Sizing | `rotation_challenger` | `NIFTY_500`, `NIFTY_200` |

`Dynamic Sizing` (`dynamic-sizing`, `dynamic_sizing`) is an alias of
`selective-sizing-pooled`, never an eighth entry. Selective Sizing is the
whole-account pooled first-batch profile from the verified-portfolio-quantities
PRD: original Selective Sizing ranking, weak-market protection, exits and
sideways + elevated-volatility trigger (252-session warm-up with the
universe/cost-matched lagged Daily reference), one shared cash/holdings ledger,
one daily review of the whole book and a 95–100% invested objective when risk
allows. The original rotating Selective Sizing is retained as the explicit
legacy control `selective-sizing`. Buffered Breadth (`buffered-breadth`) and
the older walk-forward profiles remain available through `list --legacy`; V5
is retained only as legacy and is excluded from the core seven and the universe
study.

## Commands

Fresh discovery lists the seven core choices together:

```sh
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli list --output json
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli list --legacy
```

Run a supported fixture through each real engine (no broker or private data):

```sh
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli \
  run selective-sizing-pooled --fixture --universe NIFTY_500 --output json
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli \
  run swing-growth-v3 --fixture --universe NIFTY_500 --output json
```

Save and reopen a configuration and report with stable profile identity:

```sh
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli \
  save-config /path/to/selector.json --profile selective-sizing-pooled \
  --universe NIFTY_200 --cost-bps 25 --capital-inr 1000000
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli \
  show-config /path/to/selector.json
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli \
  run selective-sizing-pooled --fixture --report /path/to/report.json
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli \
  show-report /path/to/report.json
```

The equivalent installed console script is `research-profiles` (same
subcommands). Unknown profiles, unavailable workflows and unsupported universes
fail with an explicit reason rather than falling back to another engine.
`fast`, `breadth` and `defensive` currently route only the synthetic fixture;
their historical capability is reported as unavailable until a historical
runner is implemented.

## Supported replay settings and output

The fresh historical rotation replay is valid only at the fixed ₹10,00,000
starting cash and the two documented modeled delivery-cost arms: `--cost-bps
25` (standard modeled Angel One NSE delivery tariff) and `--cost-bps 50`
(+25 bps round-trip stress). Any other `capital_inr`, `cost_bps` or rotation
`options` value is rejected explicitly instead of silently mapping to a
different account or cost experiment. Every rotation result includes
`effective_settings` with the effective capital, requested cost, extra
round-trip stress bps, tariff identifier, mode (`historical_replay` or
`synthetic_fixture`) and basis.

Replay progress is written to stderr; `--output json` writes only the report
JSON to stdout so it remains valid for pipeline consumers.

Wheels include the rotation research engine modules and their required
small identity/evidence artifacts under
`swing_trading_ai_assistant/_rotation_engine`; an installed
`research-profiles` command can therefore run the documented fixture routes
outside a source checkout as well as the in-repo engines.

## Fresh matched universe comparison

With the dedicated data root, the fresh matched research runner replays both
universes through the same membership-evidence path:

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/selective_universe_comparison.py \
  "$HOME/SwingTradingAIAssistantData" --output /tmp/selective-comparison.json
```

The Nifty 500 3-notice parity check uses the frozen capacity checkout before
the current research directory and the main checkout as the original evidence
repository; it is a separate reproducibility check, not a scheduled job.

The corrected Nifty 500 panel (recovered quotes, split/abbreviated-action
corrections, custody/calendar restoration and the 3-notice amendment) is
replayed separately with the frozen capacity checkout first on `PYTHONPATH`:

```sh
PYTHONPATH="/absolute/path/to/frozen-delivery-capacity/research/rotation_challenger:research/rotation_challenger:src:." \
  .venv/bin/python research/rotation_challenger/selective_corrected_comparison.py \
  --output /tmp/selective-corrected.json
```

Render the tracked comparison report and CSV views from the fresh output; the
report also reads the corrected panel JSON and the superseded `907723c2`
deltas file when present:

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/selective_universe_report.py \
  /tmp/selective-comparison.json \
  --corrected /tmp/selective-corrected.json \
  --output /tmp/selective-pooled-report.json
```

## Rotating allocation-count experiment

The configurable rotating-allocation experiment is merged in PR #566 and
remains independent of the unified profile selector and the architecture
refactoring. Rotation-4 keeps the frozen original
`(0,5,10,15)` phases as the baseline; Rotation-1/2/3/5/6/10 use exact
1/N capital fractions and cyclic one-book-per-session review. Run the
corrected Nifty 500 and symmetric Nifty 500/Nifty 200 phases in separate
processes, run from the repository worktree with
`research/rotation_challenger:src:.` on `PYTHONPATH`. The runner script
directory is first on Python's import path, so all recorded result-affecting
modules load from this worktree:

```sh
# Corrected Nifty 500 primary panel
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_rotation_allocation_experiment.py \
  corrected --output "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-allocations-corrected.json"

# Matched symmetric Nifty 500 / Nifty 200 secondary panels
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_rotation_allocation_experiment.py \
  symmetric --output "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-allocations-symmetric.json"

# Merge partial JSON, write evidence JSON, Markdown, CSVs and HTML dashboard
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_rotation_allocation_experiment.py \
  render \
  --corrected "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-allocations-corrected.json" \
  --symmetric "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-allocations-symmetric.json" \
  --output research/rotation_challenger/selective_rotation_allocations_v1.json
```

The separate replay-only diagnostics use the same uniform `PYTHONPATH`:

```sh
# Corrected Nifty 500 diagnostics
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_rotation_allocation_diagnostics.py \
  corrected --output "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-diagnostics-corrected.json"

# Symmetric diagnostics
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_rotation_allocation_diagnostics.py \
  symmetric --output "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-diagnostics-symmetric.json"

# Render diagnostics report and CSVs
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_rotation_allocation_diagnostics.py \
  render \
  --corrected "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-diagnostics-corrected.json" \
  --symmetric "$HOME/.cache/swing-trading-ai-assistant/tmp/rotation-diagnostics-symmetric.json" \
  --output research/rotation_challenger/rotation_allocations_diagnostics_v1.json
```

Artifacts are `selective_rotation_allocations_v1.{json,md,html}` plus
`rotation_allocations_*.csv` in `research/rotation_challenger/`; separate
issuer-identity, overhang, multi-allocation and repetition diagnostics are in
`rotation_allocations_diagnostics_v1.{json,md}` and their CSV tables
(`rotation_allocations_issuer_identity.csv`, `_position_overhang.csv`,
`_multi_allocation_profitability.csv`, `_repeat_qualification.csv`). Those
diagnostics inspect completed replays only and never change strategy logic.
All results are exploratory reconstructed history; no profile or scheduled
paper/broker/live behavior changes. Rotation-4 matched the frozen baseline
full-precision at both costs on all panels; Rotation-5 regressed on corrected
Nifty 500 and no variant cleared the 25% drawdown ceiling, so no promotion or
default change occurred. The dashboard exposes panel/universe, cost,
variant/profile, period and continuous-vs-annual-reset selectors. Artifact and
focused checks:

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/pytest -q --no-cov \
  tests/historical_evaluation/test_rotation_allocations.py \
  tests/historical_evaluation/test_rotation_allocations_artifacts.py \
  tests/historical_evaluation/test_rotation_allocations_diagnostics.py \
  tests/historical_evaluation/test_rotation_allocations_diagnostics_artifacts.py
```

The report includes the pooled combined strategy identity
`selective-sizing-pooled`, the rotating Selective Sizing control, the matched
Rank-First Daily control, Q01 actual-fill proof, trigger warm-up/application
audit, utilization causes, annual/monthly returns and reconciliation checks.

## Stock-selection research milestone (Phase 0/1 and frozen arms)

The stock-selection study reuses the corrected Nifty 500 panel and frozen
Rotation-4 Selective Sizing baseline. It measures Phase 0 empty-shortlist
windows, Phase 1 scanner cohort after-cost outcomes, monthly attribution,
winner/loser conditions and frozen single-change E1–E4 scanner arms plus the
isolated E5 sizing arm and four comparable accounts. No production strategy,
scheduled paper, broker or live behavior is changed.

```sh
# Run the corrected Nifty 500 Phase 0/1 and experiment pass (about 15 min)
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_stock_selection_research.py \
  run --output "$HOME/.cache/swing-trading-ai-assistant/tmp/stock-selection-research-partial.json"

# Render JSON, Markdown and CSV evidence (validates final source fingerprints)
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_stock_selection_research.py \
  render \
  --input "$HOME/.cache/swing-trading-ai-assistant/tmp/stock-selection-research-partial.json" \
  --output research/rotation_challenger/stock_selection_research_v1.json
```

Artifacts are `stock_selection_research_v1.{json,md}` plus
`stock_selection_phase0_summary.csv`, `stock_selection_shortlist_sizes.csv`,
`stock_selection_evening_records.csv`, `stock_selection_phase1_cohorts.csv`,
`stock_selection_experimental_arms.csv`,
`stock_selection_experiment_accounts.csv`,
`stock_selection_monthly_attribution.csv`,
`stock_selection_winner_loser_conditions.csv` and
`stock_selection_filter_discard.csv`. The final evidence records 78 current
runtime source fingerprints (the 75 rotation runtime modules plus the three
new stock-selection modules), validated partial fingerprints and per-panel
context/content hashes matching the corrected rotation evidence. Phase 0
found zero exact 10→0→0→0
windows in 2,949 eligible complete starts (3 end-of-sample censored, zero
unknown scans; shortlist size 10 on 2,952/2,961 scans), so the conditional
all-cash/first-basket replay was not estimated from an empty sample. Phase 1
uses evening-weighted outcomes, includes the final decision evening's rows as
censored/end_of_sample so cohort counts reconcile to the funnel, reports funnel
totals and censored end-of-sample orders separately, aligns next-open
fills/missed entries with each decision evening, and reports matched-cell
distinct cells, cell-days and evenings alongside evening-weighted and cell-equal
means; actual liquidity partial fills are distinguished from reservations below
the naive close-price target, and filter-discard counts are labeled 25 bps. The
frozen arms show no qualifying promotion; scanner arms E1–E4 failed
their predeclared screen and altered-account paths that encounter unverified
marks are reported `BLOCKED`, not zero. Disclosures: exploratory reconstructed
history, not point-in-time validated or walk-forward; partial December 2026 is
isolated/flagged; static October 2026 Industry classification is used for the
two-per-industry-per-sleeve rule and sector-proxy diagnostics (no
portfolio-wide 25% sector cap is applied in this rotating experiment); corporate-
action evidence is partial; V5 is excluded; the global software-engineering
handbook index was unavailable and the repository canonical adapter was applied;
no production strategy, scheduled paper, broker or live behavior changed.

Focused checks:

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/pytest -q --no-cov \
  tests/historical_evaluation/test_stock_selection_research.py \
  tests/historical_evaluation/test_stock_selection_research_artifacts.py
```

## Phase 3.1–3.2 selection, timing and full-account arm backtests

This research milestone builds on the frozen #568 scanner findings and frozen
corrected Nifty 500 Rotation-4 Selective Sizing baseline (₹10,00,000, four
sleeves, 2,961 sessions, 25/50 bps). It reports:

- carried-forward #568 selection evidence (E1–E4 scanner arms, final-10 versus
  next-10/matched cells) plus selection-missed next-10 winners;
- an exact purchase-order census with disjoint fill/shortfall states, shares
  reconciliation and reserved-unfilled reasons;
- missed-winner counts by blocker (unfunded, reserved-unfilled, partial,
  no-order) with normalized next-open-to-next-open outcomes and explicit
  unknown/censored handling;
- matched-order T1 delayed-entry and C1 follow-through-confirmation diagnostics
  on identical baseline new-entry fills; and
- two pre-registered full-portfolio arms measured on the unchanged engine:
  `T_EXTENSION_PAUSE` (block next-open purchases when the decision close is
  above its trailing 20-session mean plus two population standard deviations)
  and `C_SMA20_CONFIRMATION` (block when the close is at/below the 20-session
  SMA or history is unavailable). The full report records net CAGR, win rate,
  maximum drawdown, recovery, exposure, fees, turnover, annual threshold counts,
  deterministic block-bootstrap intervals and the predeclared continuation
  disposition.

No selection, sizing, risk, scheduled-paper, broker or live rule is changed;
these are exploratory reconstructed-history diagnostics and arm backtests with
no promotion. Unverified-mark arm paths report `BLOCKED`, never zero.

```sh
# Single-step real computation and atomic artifact publication (about 11 minutes);
# writes JSON/Markdown/CSV evidence only after in-process retained-evidence validation
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_phase3_selection_timing.py \
  run \
  --stock-selection-evidence research/rotation_challenger/stock_selection_research_v1.json \
  --rotation-evidence research/rotation_challenger/selective_rotation_allocations_v1.json \
  --output research/rotation_challenger/phase3_selection_timing_v1.json
```

Artifacts: `phase3_selection_timing_v1.{json,md}` plus
`phase3_unfilled_orders.csv`, `phase3_missed_winners.csv`,
`phase3_entry_timing.csv`, `phase3_selection_evidence.csv` and
`phase3_backtest_arms.csv`.

Focused checks:

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/pytest -q --no-cov \
  tests/historical_evaluation/test_phase3_selection_timing.py \
  tests/historical_evaluation/test_phase3_selection_timing_artifacts.py
```

## Phase 3.3–3.5 exit, trim, retention/replacement and losing-month attribution

This research milestone builds on the frozen corrected Nifty 500 Rotation-4
Selective Sizing baseline and tests three pre-registered single-change
review-target transforms on the unchanged engine (₹10,00,000, 2,961 sessions,
25/50 bps, adjusted feature-panel closes with complete aligned 21-session spans;
missing/misaligned history or retained uncertain corporate-action evidence
leaves the baseline target unchanged and is counted as unavailable):

- `PROFIT_TRIM_TRAIL20_15`: cap a held target at 5% when its trailing
  20-session adjusted return is at least +15%;
- `EXIT_TRAIL20_LOSS_10`: remove a held target when its trailing 20-session
  adjusted return is at most −10%;
- `RETAIN_TOP20_REPLACEMENT`: replace the lowest-ranked new target with the
  highest-ranked held raw rank 11–20 incumbent at the same weight.

It reports ending equity, net CAGR, closed-round-trip win rate, maximum
drawdown window, recovery, exposure, fees, turnover, closed trips, annual
counts, deterministic 20-session block-bootstrap intervals (1,000 draws, seed
`20261226`), predeclared continuation/rejection gates and FIFO losing-month
attribution including open holdings, month-end positions/invested value,
realized/unrealized splits and recovery sessions. All three arms were rejected
for this milestone; no promotion and no baseline, default, scheduled-paper,
broker, order/GTT or live change.

```sh
# Single-step real computation and atomic artifact publication (about 10 minutes);
# writes JSON/Markdown/CSV evidence only after in-process retained-evidence validation
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_phase3_exit_retention.py \
  run \
  --stock-selection-evidence research/rotation_challenger/stock_selection_research_v1.json \
  --rotation-evidence research/rotation_challenger/selective_rotation_allocations_v1.json \
  --output research/rotation_challenger/phase3_exit_retention_v1.json
```

Artifacts: `phase3_exit_retention_v1.{json,md}` plus
`phase3_exit_arm_summary.csv`, `phase3_exit_transform_stats.csv` and
`phase3_losing_month_attribution.csv`.

Focused checks:

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/pytest -q --no-cov \
  tests/historical_evaluation/test_phase3_exit_retention.py \
  tests/historical_evaluation/test_phase3_exit_retention_artifacts.py
```

## Phase 3.6–3.8 risk-aware sizing, matched pooled deployment, financial boundary and V5 gate

This research milestone measures one pre-registered risk-aware sizing transform
on the frozen corrected Nifty 500 Rotation-4 Selective Sizing baseline
(`RISK_VOL_TARGET_20`: scale each baseline target by `min(1, 20% / trailing
20-session annualized adjusted-close population volatility)`; no weight
increase, no redistribution, fail-closed unavailable/zero-volatility handling),
validates and compares the retained corrected pooled Selective Sizing
full-account evidence against the rotating baseline at matched 25/50 bps costs
(no new pooled replay; exposure reported not equalized), records the retained
company-financial coverage boundary as insufficient for active swing scoring,
and preserves the V5 `#560` gate without revisiting V5. Both risk and pooled
comparisons were rejected for this milestone; no promotion.

```sh
# Single-step real computation and atomic artifact publication (about 11 minutes);
# writes JSON/Markdown/CSV evidence only after in-process retained-evidence validation
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_phase3_risk_pooled.py \
  run \
  --stock-selection-evidence research/rotation_challenger/stock_selection_research_v1.json \
  --rotation-evidence research/rotation_challenger/selective_rotation_allocations_v1.json \
  --pooled-evidence research/rotation_challenger/selective_sizing_corrected_comparison_v1.json \
  --output research/rotation_challenger/phase3_risk_pooled_financial_v1.json
```

Artifacts: `phase3_risk_pooled_financial_v1.{json,md}` plus
`phase3_risk_arm_summary.csv`, `phase3_pooled_comparison.csv` and
`phase3_financial_evidence_boundary.csv`.

Focused checks:

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/pytest -q --no-cov \
  tests/historical_evaluation/test_phase3_risk_pooled.py \
  tests/historical_evaluation/test_phase3_risk_pooled_artifacts.py
```
