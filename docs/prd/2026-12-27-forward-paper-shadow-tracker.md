# Forward-paper shadow tracker (`#561`) · 27 December 2026

Read-only out-of-sample tracking workflow comparing frozen **`BASELINE_R4`** against our three verified research champions without modifying production defaults, broker/GTT state, or scheduled jobs.

## Tracked profiles

| Profile | Role | Formula |
|---|---|---|
| `BASELINE_R4` | Frozen formal control | Engine top-10 with 2-per-industry cap |
| `GATE_RANK_NOVOL_PLUS_RETAIN` | Highest pure-CAGR uncapped challenger | Top-20 `75%` base + `25%` 4-factor `NOVOL` (`weekly`, 5d CLV, `extension`, `-mean(range20)/close`) + `RETAIN_TOP20` |
| `NOVOL15_CLENOW10_BREADTH42_CAP30` | Defensive `<25%` pure-equity DD contender | Top-20 `75%` base + `15%` `NOVOL` + `10%` Clenow 90d log-slope×R² + `RETAIN_TOP20` + `breadth < 42% → 30%` max equity exposure cap |
| `NOVOL15_CL10_WEEKLY3D_B42C30` | Low-fee / high-win-rate contender | Same as above, rebalanced every 3rd session (`-35%` historical fees) |

## Guarantees & non-goals

- Strictly causal: `compute_symbol_features` excludes any bar with `session > decision_date`.
- Idempotent, append-only JSONL ledger (`forward-paper-shadow-entry@v1`) with canonical SHA-256 `entry_sha256`; conflicting re-writes fail closed.
- Read-only research tool only: no order placement, no GTT/broker changes, no timer installed, `promotion: none`.
- Breadth proxy note: CLI mode reads `breadth_v2_latest.pct_positive_60d` (falling back to `pct_positive_20d`) from `breadth-YYYY-MM-DD.json`. Confirm exact window parity with backtest `context.features[1][4]` before any policy promotion.

## Manual usage

```sh
PYTHONPATH=research/rotation_challenger .venv/bin/python \
  research/rotation_challenger/forward_paper_shadow.py \
  --ledger <path>/forward-paper-shadow.jsonl \
  record --session YYYY-MM-DD \
  --daily-scan-dir <daily-scan-dir> \
  --adjusted-daily-root <adjusted-daily-root>

PYTHONPATH=research/rotation_challenger .venv/bin/python \
  research/rotation_challenger/forward_paper_shadow.py \
  --ledger <path>/forward-paper-shadow.jsonl summary
```
