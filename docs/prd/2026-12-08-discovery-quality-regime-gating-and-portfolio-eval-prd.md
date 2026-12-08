# PRD: Candidate Discovery Quality, Regime-Gated Actionability, and Portfolio-Aware Evaluation

Status: **Proposed (Pending Owner Slice Approval)**
Date: 2026-12-08
Base Revision: `de1498b` (`main`, post-PR #477 and PR #478)
Owner: Repository Owner (`krunaldodiya`)
Scope: Discovery filtering, regime-actionability tagging, paper-tracking integrity, and portfolio-constrained walk-forward evaluation for NSE listed-equity swing research. No autonomous trading, broker order placement, target-price guarantees, or financial advice.
Governing Policy: [`docs/mandatory-agent-instructions.md`](../mandatory-agent-instructions.md) and [`docs/architecture-freeze-v1.md`](../architecture-freeze-v1.md).
Builds On: [`docs/prd/2026-12-07-research-accuracy-risk-and-profitability-prd.md`](2026-12-07-research-accuracy-risk-and-profitability-prd.md).

---

## 1. Problem Statement

Following PR #477 (`research_tier_v2`, `breadth_v2`, `LEADERSHIP_20D_BO`, `walkforward_eval.py`) and PR #478 (unbounded dynamic performance ranking), an empirical audit of `main` (`de1498b`) on the 2025-10-01 to 2026-12-07 Nifty 200 dataset (`open[t+1]` execution, `25 bps` round-trip cost, split `2026-07-01`) exposed five remaining gaps across **candidate discovery** and **portfolio-realistic evaluation**:

1. **Unfiltered Discovery in Frothy / Weak Breadth Regimes (`signal_decisions_scan_v3.py`, `paper_tracking.py`)**:
   - `signal_decisions_scan_v3.py` emits `leadership_watchlist` (`LEADERSHIP_20D_BO`) and `paper_tracking.py` opens tracked trades regardless of `regime_v2`.
   - Yet walk-forward testing across 14 months shows `leadership_20d_bo` (`2.0R`, `20D`) earns **`+51.53R` (`61.07%` win, `PF 2.13`)** in `HEALTHY_RECOVERY_THRUST` (`pct_above_sma50 < 55%` and rising 20D breadth), versus **`+2.84R` (`47.12%` win, `PF 1.03`)** in `EXTENDED_HIGH_BREADTH` and **`-14.74R` (`40.88%` win, `PF 0.81`)** in `WEAK_OR_DETERIORATING`.
2. **Missing Tight-Consolidation & Extension Controls at Discovery Time (`signal_decisions_scan_v3.py`)**:
   - Current `LEADERSHIP_20D_BO` admits overextended single-day spikes (`> 1.5 ATR` above `prior_20_high`) and wide, noisy bars alongside tight bases.
   - Without pre-breakout contraction and extension gating, simultaneous breakouts crowd out the strongest tight bases when the owner picks a 5–10 stock basket.
3. **Single-Horizon Discovery Window (`20D` / `21-bar` only)**:
   - `market_structure/current_live.py` inspects 21 sessions and `LEADERSHIP_20D_BO` inspects 20 sessions; 60-session (3-month) base breakouts with tight extension (`<= 1.5 ATR`) are not surfaced as a distinct discovery signal.
4. **Portfolio-Blind & Prematurely Capped Backtesting (`walkforward_eval.py`)**:
   - `walkforward_eval.py` defaults to `target_r = 2.0` and `max_hold_sessions = 20`, and sums **uncapped** R-multiples across up to **63 simultaneous open trades** (`2026-11-05`).
   - Under a realistic 10-slot cap (1% equity risk/trade, `2.0R / 20D`), naive FIFO selection on `leadership_20d_bo_filtered` yielded **`+9.05%` (`+9.03R`, 51 trades)** despite `+51.50R` uncapped, whereas widening holds/targets to `3.0R / 40D` with RS-ranked `vcp_tight_20d` contraction discovery lifted 10-slot return to **`+31.2%` (`+27.71R`, 35 trades) at 1% risk** and **`+70.1%` at 2% risk** (capped at `PF 3.40`, positive in both IS and OOS).
5. **`paper_tracking.py` Metadata & Execution Realism Gaps**:
   - `LEADERSHIP_20D_BO` records leave `"isin": ""` empty and anchor entry at discovery-day close (`current_price_inr`) rather than tracking next-session open or wider trailing horizons.

---

## 2. Empirical Factor Evaluation (2025-10-01 to 2026-12-07 Nifty 200 Benchmark)

Execution convention: `open[t+1]` next-session fill, `25 bps` round-trip cost, structural low capped at `2.5x ATR20`, `3.0R` target / `40`-session max hold (compared against `2.0R / 20D` baseline), split `2026-07-01`.

| Candidate Discovery / Exit Variant | Regime Scope | Trades (IS / OOS) | Win % | Total Net R | Profit Factor | IS / OOS Avg R | 10-Slot RS-Ranked (`@1%` / `@2%` risk) | Decision |
|---|---|---:|---:|---:|---:|---|---:|---|
| `leadership_20d_bo_filtered` (`2.0R`, `20D`) | `HEALTHY_RECOVERY_THRUST` | 142 (48 / 94) | 59.86% | +51.50R | 2.03 | +0.601R / +0.241R | +7.12% / +14.00% (`N=50`) | Baseline |
| `leadership_20d_bo_filtered` (`3.0R`, `40D`) | `HEALTHY_RECOVERY_THRUST` | 139 | 57.55% | +78.57R | 2.48 | — | +18.35% / +38.58% (`N=46`) | **Accepted** |
| `20d_ext1.5` (`<= 1.5 ATR` above `20D high`, `3.0R`, `40D`) | `HEALTHY_RECOVERY_THRUST` | 137 (47 / 90) | 57.66% | +78.30R | 2.49 | +0.7355R / +0.4859R | +17.8% / +37.2% (`N=46`) | **Accepted** |
| **`vcp_tight_20d`** (`ext <= 1.5 ATR` + `5d avg range <= 0.90 * ATR20`, `3.0R`, `40D`) | `HEALTHY_RECOVERY_THRUST` | **64 (24 / 40)** | **62.50%** | **+50.17R** | **3.40** | **+1.1501R / +0.5641R** | **+31.2% / +70.1% (`N=35`)** | **Accepted** |
| `60d_ext1.5` (`60D high BO`, `ext <= 1.5 ATR`, `3.0R`, `40D`) | `HEALTHY_RECOVERY_THRUST` | 54 (19 / 35) | 53.70% | +34.55R | 2.49 | +1.0960R / +0.3923R | +18.6% / +39.2% (`N=39`) | **Accepted (Additive)** |
| `pullback_20sma_bounce` (`low <= 20D SMA` + bullish bounce, `3.0R`, `40D`) | ALL / `EXTENDED` | 311 / 85 | 32.48% / 27.06% | -21.08R / -24.31R | 0.90 / 0.58 | — | — | **Rejected** |

### Five-Line Factor Screening Notes (Mandatory Governance Check)
- **Extension Cap (`<= 1.5 ATR`) + 5-Day Contraction (`vcp_tight_20d`)**: Expected value `+0.78R` overall (`PF 3.40`, IS `+1.15R` / OOS `+0.56R`); fits `LEADERSHIP_20D_BO` discovery without new providers; risk is lower signal count (`64` over 14m) and 14-month single-cycle sample; smallest alternative is tagging `contraction` & `extension_atr` on existing `leadership_watchlist` rows (`accepted`).
- **60-Day Base Breakout (`60d_ext1.5`)**: Expected value `PF 2.49` in recovery thrusts (`+18.6%` 10-slot `@1%` risk); fits multi-horizon discovery alongside 20D; risk is smaller sample (`54` trades) and higher sensitivity to 60D regime bias; smallest alternative is surfacing `breakout_horizon: 20D|60D` tag (`accepted` as additive telemetry).
- **20-SMA Pullback Bounce (`pullback_20sma_bounce`)**: Negative expectancy across `ALL` (`-21.08R`, `PF 0.90`) and `EXTENDED_HIGH_BREADTH` (`-24.31R`, `PF 0.58`); fails value bar (`rejected`).
- **Wider Hold / Trailing Exit + 10-Slot RS Portfolio Simulation (`walkforward_eval.py`)**: Lifts 10-slot return from `+7.12%` to `+18.35%–31.2%` (`@1%` risk) by removing premature `20D / 2.0R` truncation; fits offline evaluation only; risk is wider equity swings (`MaxDD -26.75R` uncapped on `3.0R/40D`); smallest alternative is configurable `--target-r`, `--max-hold`, `--max-slots` flags (`accepted`).

---

## 3. Product Goals & Non-Goals

### 3.1 Goals
1. **Upgrade Candidate Discovery Quality (`signal_decisions_scan_v3.py`, `scripts/pass_report.py`)**:
   - Add **pre-breakout contraction (`contraction_ratio_5d`)**, **extension from breakout (`extension_atr`)**, **60-day base breakout confirmation (`prior_60d_high_inr`)**, and **regime actionability (`regime_actionability`: `ACTIONABLE_RECOVERY_THRUST` vs `FROTHY_CAUTION` vs `WEAK_REGIME_BLOCK`)** to `leadership_watchlist` rows.
   - Surface tight, non-extended bases (`extension_atr <= 1.50` and `contraction_ratio_5d <= 0.90`) as `setup_tier: "TIGHT_BASE_LEADER"` vs `"STANDARD_20D_LEADER"` / `"EXTENDED_BREAKOUT"` and include contraction/extension in dynamic performance ranking without hiding valid setups behind a hard 10-slot ceiling.
2. **Add Portfolio-Constrained & Trailing-Exit Simulation (`walkforward_eval.py`)**:
   - Add `vcp_tight_20d`, `leadership_20d_ext15`, and `leadership_60d_bo` strategies, configurable `--target-r`, `--max-hold`, `--trailing-ema`, and a **10-slot (configurable `--max-slots`) RS-ranked portfolio simulator** reporting realistic compounded `%` return, `max_concurrent_positions`, and `max_drawdown_pct` at `1%` and `2%` risk per trade.
3. **Fix `paper_tracking.py` Integrity for `LEADERSHIP_20D_BO`**:
   - Populate canonical `isin` on `LEADERSHIP_20D_BO` entries from scan metadata, support `next_session_open` evaluation parity alongside close baseline, and add `40`-session / `3R` / trailing telemetry fields without breaking legacy records.
4. **Preserve All Frozen Contracts & Research-Only Boundaries**:
   - `swing-analysis-policy@v1`, `stock-eligibility@v3`, `stock-signal-decision@v3`, and `swing-trade-scan@v3` remain intact. No buy/sell recommendations, guaranteed-return claims, or order execution.

### 3.2 Non-Goals
- No automated order placement, broker mutation, or live capital sizing execution.
- No change to frozen `stock-eligibility@v3` or `swing-analysis-policy@v1` gate thresholds.
- No implementation of naive 20-SMA pullback entries (`rejected` empirically).
- No backfilling or fabricating missing historical corporate-action / bid-ask evidence.

---

## 4. Vertical Slices & Implementation Specification

### Slice 1 — Discovery Quality & Regime-Actionability in `signal_decisions_scan_v3.py`
- **New additive fields on `leadership_watchlist` items** (inside `market_regime.breadth_v2.leadership_watchlist`):
  - `extension_atr`: `(current_price - prior_20d_high) / atr20` (rounded to 2 decimals).
  - `contraction_ratio_5d`: `mean(high - low over prior 5 completed sessions before breakout) / atr20`.
  - `breakout_horizons`: `["20D"]` or `["20D", "60D"]` (whether `current_price > prior_60d_high` and `prev_close <= prior_60d_high`, or `20D` only).
  - `setup_tier`: `"TIGHT_BASE_LEADER"` (`extension_atr <= 1.50` and `contraction_ratio_5d <= 0.90`), `"STANDARD_LEADER"` (`extension_atr <= 1.50`), or `"EXTENDED_BREAKOUT"` (`extension_atr > 1.50`).
  - `regime_actionability`:
    - `"ACTIONABLE_RECOVERY_THRUST"` when `regime_v2 == "RECOVERY_THRUST"` (and `pct_above_sma50 < 55%`, `delta_5d_above_sma20 >= 0`).
    - `"FROTHY_CAUTION"` when `regime_v2 == "EXTENDED_FROTHY"` (`pct_above_sma50 >= 55%`).
    - `"WEAK_REGIME_BLOCK"` when `regime_v2 in {"DETERIORATING", "BEAR_WASHOUT"}` or `NEUTRAL_ROTATION`.
  - `isin`: attach resolved canonical ISIN onto every `leadership_watchlist` entry so downstream `paper_tracking.py` inherits it.
- **Ranking order**: Keep unbounded dynamic retention (from PR #478); sort `TIGHT_BASE_LEADER` / `STANDARD_LEADER` (`extension_atr <= 1.50`) ahead of `EXTENDED_BREAKOUT`, then by descending `performance_score` (`ex20 + ex60`), `CLV`, priority tier, and symbol.
- **Presentation (`scripts/pass_report.py`)**: Display `Setup Tier`, `Ext (ATR)`, `5D Range/ATR`, `Horizons`, and `Regime Actionability` explicitly in the Provisional Leadership Watchlist table.

### Slice 2 — Portfolio-Aware & Trailing-Exit Walk-Forward Evaluator (`walkforward_eval.py`)
- Add new strategies in `STRATEGY_DESCRIPTIONS`:
  - `leadership_20d_ext15`: `20D high BO` + `RS20>0 & RS60>0` + `CLV >= 0.60` + `ext <= 1.5 ATR`.
  - `vcp_tight_20d`: `leadership_20d_ext15` + `5d avg range <= 0.90 * ATR20`.
  - `leadership_60d_ext15`: `60D high BO` + `RS20>0 & RS60>0` + `CLV >= 0.60` + `ext <= 1.5 ATR`.
- Add exit modes & CLI options:
  - `--target-r` (default `2.0`, supporting `3.0` / `4.0` or `0` for trail-only), `--max-hold` (default `20`, supporting `40`), and optional `--trail-ema` (e.g., `20`-day EMA close stop after `+1.0R` profit) while preserving existing default output for backward compatibility.
- Add **Portfolio Simulator (`simulate_portfolio`)**:
  - Inputs: `max_slots` (e.g., `10`), `risk_per_trade_pct` (e.g., `1.0`, `2.0`), ranking key (`rs_score` or `fifo`).
  - Outputs: `trades_taken`, `trades_skipped_slot_cap`, `max_concurrent_observed`, `compounded_return_pct`, `max_drawdown_pct`, `total_net_r`, and `profit_factor`.

### Slice 3 — `paper_tracking.py` ISIN & Forward Horizon Parity
- Populate `isin` from `leadership_watchlist` items in `_extract_candidates()` (avoiding `"isin": ""`).
- Add optional `regime_actionability` and `setup_tier` metadata to `paper-trade-record@v1` so live paper tracking can measure `TIGHT_BASE_LEADER` vs `EXTENDED_BREAKOUT` and `ACTIONABLE_RECOVERY_THRUST` vs `FROTHY_CAUTION` separately in `by_source` / `by_regime`.
- Add additive `open_next_session_entry` / `horizon_40d_r` tracking fields (or paired `paper-tracking` evaluation mode) without mutating or invalidating existing retained `paper-observations-v1/*.json` records.

### Slice 4 — Historical Multi-Year Backfill Qualification (Follow-on Data Prerequisite)
- Document and verify an Upstox/BharatStock multi-year (2023–2026) adjusted daily OHLCV backfill workflow with historical Nifty 200 membership snapshots so `vcp_tight_20d` and `leadership_60d_ext15` can be validated across a full 3+ year multi-regime cycle before promoting any rule into strict policy.

---

## 5. Adversarial & Verification Matrix

| Scenario | Expected Verified Behavior |
|---|---|
| Single-day gap spike `> 1.5 ATR` above `prior_20_high` | Classified `setup_tier = "EXTENDED_BREAKOUT"`; ranked below `<= 1.5 ATR` tight/standard setups and flagged explicitly in `pass_report.py`. |
| Breakout in `EXTENDED_FROTHY` (`>= 55%` >50D SMA) or `DETERIORATING` breadth | `regime_actionability` emits `FROTHY_CAUTION` or `WEAK_REGIME_BLOCK` (never `ACTIONABLE_RECOVERY_THRUST`); paper tracking records tag separately. |
| Missing `atr20` or `< 5` prior bars in contraction calculation | Explicit `UNAVAILABLE` / excluded from `TIGHT_BASE_LEADER`; never fabricates `contraction_ratio_5d`. |
| `walkforward_eval.py` with `max_slots = 10` on simultaneous signals | Never exceeds 10 concurrent open positions; deterministic tie-break by `(-rs_score, symbol)`; counts skipped signals explicitly. |
| `paper_tracking.py` consuming legacy records with `"isin": ""` | Backward-compatible read preserved; new `LEADERSHIP_20D_BO` records populate canonical ISIN. |
| Code quality & runtime manifests | Formatted with `ruff`, type-checked with `pyright` strict, `>= 87%` branch coverage via `pytest`, runtime identity manifests updated if bound sources change, `ensure_source_permissions.py --check` passes. |
