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
PYTHONPATH="$HOME/.codex/worktrees/delivery-capacity/SwingTradingAIAssistant/research/rotation_challenger:research/rotation_challenger:src:." \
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

## Rotating allocation-count experiment (separate research branch)

The configurable rotating-allocation experiment is separate from PR #565 and
the architecture refactoring. Rotation-4 keeps the frozen original
`(0,5,10,15)` phases as the baseline; Rotation-1/2/3/5/6/10 use exact
1/N capital fractions and cyclic one-book-per-session review. Run the
corrected Nifty 500 and symmetric Nifty 500/Nifty 200 phases in separate
processes because corrected evidence requires the frozen delivery-capacity
checkout first on `PYTHONPATH`:

```sh
# Corrected Nifty 500 primary panel (frozen capacity checkout first)
PYTHONPATH="$HOME/.codex/worktrees/delivery-capacity/SwingTradingAIAssistant/research/rotation_challenger:research/rotation_challenger:src:." \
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

The separate replay-only diagnostics use the same corrected/symmetric
`PYTHONPATH` ordering:

```sh
# Corrected Nifty 500 diagnostics (frozen capacity checkout first)
PYTHONPATH="$HOME/.codex/worktrees/delivery-capacity/SwingTradingAIAssistant/research/rotation_challenger:research/rotation_challenger:src:." \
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
