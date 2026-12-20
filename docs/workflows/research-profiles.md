# Research profile catalog and selector

The unified catalog is the stable entry point for choosing a research profile.
It routes each name to the engine that already owns that strategy; it does not
change strategy logic, scheduled paper, broker permissions or live defaults.

## Seven core profiles

| Stable ID | Display name | Engine | Historical universes |
|---|---|---|---|
| `swing-growth-v3` | Swing Growth V3 | `walkforward_eval` | `NIFTY_500`, `NIFTY_200` |
| `swing-growth-v4` | Swing Growth V4 | `walkforward_eval` | `NIFTY_500`, `NIFTY_200` |
| `fast` | Fast | `rotation_challenger` | `NIFTY_500`, `NIFTY_200` |
| `breadth` | Breadth | `rotation_challenger` | `NIFTY_500`, `NIFTY_200` |
| `defensive` | Defensive | `rotation_challenger` | `NIFTY_500`, `NIFTY_200` |
| `rank-first-daily` | Rank-First Daily | `rotation_challenger` | `NIFTY_500`, `NIFTY_200` |
| `selective-sizing` | Selective Sizing | `rotation_challenger` | `NIFTY_500`, `NIFTY_200` |

`Dynamic Sizing` (`dynamic-sizing`, `dynamic_sizing`) is an alias of
`selective-sizing`, never an eighth entry. Selective Sizing is the
whole-account pooled first-batch profile from the verified-portfolio-quantities
PRD: one shared cash/holdings ledger, one daily review of the whole book and a
95–100% invested target. Buffered Breadth (`buffered-breadth`) and the older
walk-forward profiles remain available through `list --legacy`; V5 is retained
only as legacy and is excluded from the core seven and the universe study.

## Commands

Fresh discovery lists the seven core choices together:

```sh
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli list --output json
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli list --legacy
```

Run a supported fixture through each real engine (no broker or private data):

```sh
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli \
  run selective-sizing --fixture --universe NIFTY_500 --output json
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli \
  run swing-growth-v3 --fixture --universe NIFTY_500 --output json
```

Save and reopen a configuration and report with stable profile identity:

```sh
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli \
  save-config /path/to/selector.json --profile selective-sizing \
  --universe NIFTY_200 --cost-bps 25 --capital-inr 1000000
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli \
  show-config /path/to/selector.json
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli \
  run selective-sizing --fixture --report /path/to/report.json
python -m swing_trading_ai_assistant.historical_evaluation.research_profiles_cli \
  show-report /path/to/report.json
```

The equivalent installed console script is `research-profiles` (same
subcommands). Unknown profiles, unavailable workflows and unsupported universes
fail with an explicit reason rather than falling back to another engine.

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
