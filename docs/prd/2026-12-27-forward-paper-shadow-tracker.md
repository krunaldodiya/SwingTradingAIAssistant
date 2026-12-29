# Forward-paper shadow tracker (`#561`) · 27 December 2026

Read-only out-of-sample tracking workflow comparing our owner-approved primary
research default **`GATE_RANK_NOVOL_PLUS_RETAIN`** (`NOVOL25_RETAIN`) side by
side with frozen **`BASELINE_R4`** and the other verified research champions
without modifying production/live defaults, broker/GTT state, or scheduled jobs.

## Tracked profiles

| Profile | Role | Formula |
|---|---|---|
| `GATE_RANK_NOVOL_PLUS_RETAIN` (`NOVOL25_RETAIN`) | **Primary default research profile** (owner-approved 29 Dec 2026; research only, no auto execution) | Top-20 `75%` base + `25%` 4-factor `NOVOL` (`weekly`, 5d CLV, `extension`, `-mean(range20)/close`) + `RETAIN_TOP20`; uncapped exposure (breadth displayed only) |
| `BASELINE_R4` | Frozen formal comparison benchmark (unchanged) | Engine top-10 with 2-per-industry cap |
| `NOVOL15_CLENOW10_BREADTH42_CAP30` | Defensive `<25%` pure-equity DD contender | Top-20 `75%` base + `15%` `NOVOL` + `10%` Clenow 90d log-slope×R² + `RETAIN_TOP20` + `breadth < 42% → 30%` max equity exposure cap |
| `NOVOL15_CL10_WEEKLY3D_B42C30` | Low-fee / high-win-rate contender | Same as above, rebalanced every 3rd session (`-35%` historical fees) |

## Owner-approved research default (`#644`, 29 December 2026)

`GATE_RANK_NOVOL_PLUS_RETAIN` (`NOVOL25_RETAIN`) is the primary default
**research** ranking shown in post-market (`scripts/daily_after_close_scan.sh`)
and pre-market (`scripts/premarket_brief.sh`) reporting surfaces and in the
forward-paper shadow tracker, with frozen `BASELINE_R4` kept visible
side-by-side. This changes research display/default ranking only: no live
broker, order, GTT, production-default, timer, or automatic execution change.

Explicit honest metadata (`research-default-profile@v1` output):

```json
{
  "research_only": true,
  "promotion": "owner_approved_research_default_2026_12_29",
  "historical_max_dd_25bps_pct": 26.07,
  "historical_max_dd_25bps_excess_pp": 1.07,
  "historical_max_dd_ceiling_pct": 25.0,
  "no_auto_execution": true
}
```

- Historical max drawdown at `25 bps` is **`26.07%`**, which is **`+1.07 pp`
  above the strict `25%` ceiling**; this research-default designation does not
  waive or relax that risk ceiling. Historical `50 bps` max drawdown is `27.34%`.
- `research_only: true` and `no_auto_execution: true`: no order placement, no
  broker/GTT/readiness-ledger mutation, no live/default strategy promotion.

## Parity checks closed (`#644`)

### 1. Raw-bounded `NOVOL` vs all-percentile `NOVOL` — verified parity with frozen definition

`forward_paper_shadow.rerank_top20()` matches the exact frozen
`GATE_RANK_NOVOL_PLUS_RETAIN` definition in
[`docs/workflows/research-profiles.md`](../workflows/research-profiles.md):
keep raw `[0, 1]` bounded `weekly`, 5-session CLV `candle`, and `extension`
factors; cross-sectionally mid-rank percentile `risk = -mean(range20)/close`
over the scored top-20; average all four; take one mid-rank percentile of that
average within the scored top-20; blend `0.75 × original_top20_pct + 0.25 ×
gate_pct` (neutral `0.5` fallback when history is unavailable); sort ties by
original rank. Percentile-ranking all four components individually is a
different formula and would change top-10 membership, so it is not used. The
parity is covered by the `test_rerank_top20_preserves_raw_bounded_novol_scales`
and neutral-fallback unit tests.

### 2. Breadth proxy: CLI `breadth_v2_latest.pct_positive_60d` vs backtest `context.features[1][4]` — exact discrepancy documented (not equal)

These are **not identical metrics** and are not claimed to have exact parity:

- **CLI** `breadth_v2_latest.pct_positive_60d` (from
  `market_regime.breadth_v2.pct_positive_60d` via `breadth-YYYY-MM-DD.json`,
  computed in `signal_decisions_scan_v3._compute_breadth_and_benchmarks_v2`)
  is the percentage of valid scanned target symbols with `close(T) >
  close(T-60)` (positive 60-session absolute return), valid when at least 61
  ordered bars exist, rounded to `0.1 pp` and serialized as a percentage string.
- **Backtest** `context.features[1][4]` (from
  `walkforward_eval._aggregate_date_cross_section` /
  `membership_cross_section`) is the percentage of eligible symbols with
  `close(T) > SMA50(T)` where `SMA50` includes the current close over 50
  sessions, requires an available 50-session SMA, and is an unrounded `0–100`
  float over the available cohort.
- Therefore the lookback/definition (`60-session return > 0` vs `close > SMA50`),
  rounding, and cohort eligibility differ; exact numeric equality does not hold.
- **Default profile policy:** uncapped `GATE_RANK_NOVOL_PLUS_RETAIN`
  (`NOVOL25_RETAIN`) **displays breadth only and does NOT cap exposure**
  (`breadth_threshold_pct=None`, `cap_exposure=1.0`). Only the defensive
  `NOVOL15_CLENOW10_BREADTH42_CAP30` / `NOVOL15_CL10_WEEKLY3D_B42C30` profiles
  currently apply the CLI breadth proxy as an exposure cap; they remain
  proxy-dependent and require exact breadth alignment plus policy promotion
  before any broader default/live claim.

## Guarantees & non-goals

- Strictly causal: `compute_symbol_features` excludes any bar with `session > decision_date`.
- Idempotent, append-only JSONL ledger (`forward-paper-shadow-entry@v1`) with canonical SHA-256 `entry_sha256`; conflicting re-writes fail closed.
- Read-only research tooling only: no order placement, no GTT/broker changes, no timer installed, `no_auto_execution: true`.
- Breadth proxy discrepancy is documented above; uncapped `NOVOL25_RETAIN` displays breadth only without capping exposure.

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

PYTHONPATH=research/rotation_challenger .venv/bin/python \
  research/rotation_challenger/forward_paper_shadow.py metadata
```
