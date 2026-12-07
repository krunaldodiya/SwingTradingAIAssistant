# PRD: Swing Research Accuracy, Risk Reduction, and Expectancy Refactor

Status: **Proposed & Implementation-Ready (Slice-by-Slice)**
Date: 2026-12-07
Owner: Repository Owner (`krunaldodiya`)
Scope: Indian NSE listed-equity swing-trading **research, analysis, risk calibration, and deterministic evaluation**. No autonomous trading, broker execution, order placement, target-price guarantees, or financial advice.
Governing Policy: [`docs/mandatory-agent-instructions.md`](../mandatory-agent-instructions.md) and [`docs/architecture-freeze-v1.md`](../architecture-freeze-v1.md).
Unavailable External Source Recorded: Local clone of `software-engineering-handbook` was checked under `/home/krunaldodiya/WorkSpace` and was not present on disk; all engineering controls from `docs/mandatory-agent-instructions.md` and `pyproject.toml` apply directly.

---

## 1. Executive Summary & Problem Statement

A whole-codebase and 14-month empirical audit across the installed research pipeline (`signal_decisions_scan_v3.py`, `signal_decisions_v3.py`, `market_structure/current_live.py`, `swing_analysis.py`, `research_tier.py`, `paper_tracking.py`, `scripts/breadth_trend_report.py`, and `scripts/pass_report.py`) revealed **eight structural, analytical, and data-integrity defects** that directly hurt research accuracy, depress expectancy, and leave risk under-controlled:

1. **Anti-alpha baseline setup selection (`Current_21bar_BOS_StrictVolCandle`)**:
   Over 14 months (`2025-10-01` to `2026-12-04`, `190` clean Nifty 200 equities with `>= 250` sessions, `open[t+1]` next-session execution, `25 bps` round-trip cost), the current 21-bar `UPTREND` BOS with `RVOL >= 1.5x` and `Body >= 60%` (`n=118`) produced **`-1.07%` 10-day mean return (`36.4%` win rate)** and **`-0.144R` (`PF 0.63`)** — materially *worse* than an unconditional random entry (`+0.303%` 10d, `+1.040%` 20d).
2. **Broken `WEEKLY_TREND_UP` pivot logic (`0 / 69` passes across 23 retained scan sessions)**:
   `swing_analysis.py::_weekly()` requires a right-bounded `radius=1` weekly swing high `highs[-1] > highs[-2]` and swing low `lows[-1] > lows[-2]`. An actively breaking-out stock cannot have a right-bounded top pivot on its current high, causing strong uptrends (`UNIONBANK` `+16.4%`, `BANKBARODA` `+12.1%`, `FORTIS`) to be classified `RANGE_OR_TRANSITION` or `DOWNTREND` (`32 RANGE`, `37 DOWNTREND`, **`0 UPTREND`**), while **`54 / 69`** were actually above their 20-week moving average.
3. **21-bar Market Structure & Breadth Blindness**:
   `market_structure/current_live.py` inspects only **21 sessions** with `pivot_radius = 2` (effective pivot window `2..18`). Requiring 2 swing highs and 2 swing lows inside 17 bars keeps 75–85% of stocks in `RANGE_OR_TRANSITION` or `INSUFFICIENT_STRUCTURE`. During `2026-11-20` to `2026-12-04`, `breadth-2026-12-04.json` reported **`IMPROVING`** (`14.0% → 20.5%`), while actual `% above 20D SMA` fell **`-21.1 pp`** (`77.9% → 46.3%`).
4. **`RETEST_CONFIRMED` vs `age 1–5` vs `1R` Extension Catch-22 (`0 / 85` strict `QUALIFIED`)**:
   On day 1 after BOS, `retest` is always `NO_RETEST` / `TESTING` (`PENDING`). If price retests the broken high, the close often touches/dips to the level (`NO_TRADE` via `CAUSAL_BROKEN_HIGH_RELATION_NOT_ABOVE`), or extends `>1R` (`CAUSAL_EXTENSION_EXCEEDS_ONE_RISK_UNIT`), or ages out (`>5` sessions). Across 23 retained sessions (`85` candidate rows), **zero** candidates achieved strict `QUALIFIED`.
5. **Relative Strength & Market Breadth Ignored in Qualification**:
   `signal_decisions_v3.py` explicitly marks `RELATIVE_STRENGTH_REGIME_AND_INDUSTRY` as `NOT_REQUIRED_FOR_POLICY_V1`. Yet empirically across the 28 unique scan candidates (`2026-10-29`..`2026-11-27`), `RS Excess > 0` delivered **`+2.24%` (`60.0%` win, `+0.43R`)** vs `RS Excess <= 0` **`-0.79%` (`37.5%` win, `-0.14R`)**. Across the 14-month `190`-stock dataset, **20-day breakouts with positive `20D + 60D RS` in non-frothy, improving breadth (`% above 50D SMA < 55%` and `5D delta(% above 20D SMA) >= 0`)** achieved **`+0.602R` (`70.2%` win, `PF 3.16`, IS `+0.610R` / OOS `+0.598R`)**, whereas frothy/falling breadth lost **`-0.102R` to `-0.147R` (`PF 0.74–0.80`)**.
6. **Uncapped Risk (`risk_atr` up to `6.80 ATR`), Ignored Overhead Resistance, and Close-Slippage Losses**:
   Raw `SWING_LOW` structural stops stretch up to `6.64–6.80 ATR` (`GAIL`, `AXISBANK`), making a `2R` target require `13+ ATR` in 10 sessions (`22/28` unique events expired at 10d). Meanwhile, `nearest_resistance` (`resistance_distance_atr` as tight as `0.03–0.16 ATR` on `INDUSINDBK`, `EICHERMOT`, `JSWSTEEL`, `BHEL`) is computed in `swing_analysis.py` and never compared against risk.
7. **Two Data-Integrity Bugs in `paper_tracking.py`**:
   - `_drop_implausible_moves()` drops any bar `>25%` from `previous_close` **without advancing `previous_close`** and runs on pre-entry bars, causing `POLICYBZR` (`2026-09-24` gap) to drop **48 valid post-entry bars** (`sessions_held = 0`).
   - `log_candidates_from_scan()` keys `trade_id` on `event_session` paired with `current_price_inr` (later discovery day's price), creating **59 duplicate records from 35 unique events** and evaluating forward bars prior to discovery (**look-ahead bias**), without deducting `25 bps` cost.
8. **Silent Fallback Fabrication & Parquet Scan Bottleneck in `signal_decisions_scan_v3.py`**:
   - `_load_historical_bars_for_symbol()` reads all `43` parquet files under `adjusted_daily/` per symbol (`O(200 × files)` reads) with arbitrary overwrite order across snapshot vintages.
   - `_compute_breakout_analytics()` returns **hardcoded fabricated values (`rvol="1.00x"`, `body_percent="75.0%"`)** if `event_session` is missing from `bars`.
   - `_compute_benchmark_median_return()` uses `sorted_s[-20]` per stock without verifying common `decision_session` alignment.

---

## 2. Empirical Evidence Summary (14-Month Nifty 200 Benchmark)

Universe: `190` clean Nifty 200 symbols (`>= 250` sessions, `2025-10-01` to `2026-12-04`, `289` sessions).
Execution convention: Next-session open (`open[t+1]`) fill, `25 bps` (`0.25%`) round-trip cost deducted from every trade.
Split: **In-Sample (IS)** `<= 2026-06-30` | **Out-of-Sample (OOS)** `>= 2026-07-01`.

| Strategy / Filter Variant | Scope | N | Win Rate | Avg R (net) | Profit Factor | Max DD (R) |
|---|---|---:|---:|---:|---:|---:|
| Random entry (every 5d, unstopped) | ALL | — | — | +0.30% (10d) / +1.04% (20d) | — | — |
| Current `21-bar BOS` (unfiltered, `struct_2r_10d`) | ALL | 358 | 42.5% | -0.090R | 0.78 | — |
| Current `21-bar BOS + Vol>=1.5 + Bull>=60 + Ext<=2` | ALL | 87 | 37.9% | -0.144R | 0.63 | — |
| `20D High BO + RS20>0 + RS60>0` (all breadth, `2.5ATR/2R/20d`) | ALL | 513 | 48.9% | +0.059R | 1.13 | -64.0R |
| `20D High BO + RS20>0 + RS60>0` (`Breadth >= 55%` frothy) | ALL | 314 | 41.7% | -0.102R | 0.80 | — |
| `20D High BO + RS20>0 + RS60>0` (`Breadth < 55%`, `2.5ATR/2R/20d`) | ALL | 199 | 60.3% | +0.313R | 1.83 | -33.1R |
| `20D High BO + RS20>0 + RS60>0` (`Breadth < 55%`, `2.5ATR/2.5R/20d`) | IS / OOS | 78 / 121 | 62.8% / 57.9% | +0.371R / +0.330R | 2.13 / 1.81 | — |
| **`20D High BO + RS20>0 + RS60>0` (`Breadth < 55% & 5d d_ab20 >= 0`)** | **ALL** | **131** | **70.2%** | **+0.602R** | **3.16** | **-14.5R** |
| Same (`Breadth < 55% & 5d d_ab20 >= 0` Improving) | **IS / OOS** | **50 / 81** | **74.0% / 67.9%** | **+0.610R / +0.598R** | **3.97 / 2.84** | **-2.2R / -14.5R** |
| `20D High BO + RS20>0 + RS60>0` (`Breadth < 55% & 5d d_ab20 < 0` Falling) | ALL | 68 | 39.7% | -0.147R | 0.74 | -20.0R |

**Key Conclusions:**
- **Leadership (`RS20 > 0` and `RS60 > 0`) + Base Breakout (`20D High`) + Dual-Horizon Breadth (`% > 50D SMA < 55%` AND 5d `% > 20D SMA` slope `>= 0`)** is a broad, non-fragile plateau positive in **both IS and OOS** with **`3.16` Profit Factor** and **`-14.5R` MaxDD** (`Calmar = 5.44`).
- **ATR-bounded risk (`<= 2.5–3.0 ATR`) + 20-session evaluation horizon** eliminates unreachable `6+ ATR` 2R targets and improves realized expectancy across all tested parameter neighbors (`2.0–3.0 ATR`, `15–20d`, `2.0R–2.5R`, close-based and intraday stops).

---

## 3. Product Goals & Non-Goals

### 3.1 Goals
1. **Fix Data & Measurement Integrity (`paper_tracking.py`, `signal_decisions_scan_v3.py`)**:
   - Eliminate look-ahead bias, duplicate event logging, and the 48-bar drop bug in `paper_tracking.py`.
   - Eliminate fabricated `"1.00x"`/`"75.0%"` analytics fallbacks and stale/misaligned parquet loading in `signal_decisions_scan_v3.py`.
2. **Fix Broken Trend, Volume, Candle, and Risk Factors (`swing_analysis.py`, `research_tier.py`)**:
   - Replace lagged weekly pivot gating in additive v2 tier with causal **Weekly Trend Alignment** (`above_20w_sma`, `20w_sma_rising`, `above_50d_sma`, `higher_low_intact`).
   - Add **ATR-bounded effective stop (`max(structural_stop, close - 2.5 * ATR20)`)**, **Resistance Headroom (`resistance_distance_atr`, `reward_to_resistance`)**, **Close Location Value (`CLV`)**, **Multi-Horizon RS (`RS20 + RS60`)**, and **Dual-Horizon Breadth Context** into `swing-analysis-research-tier@v2`.
   - Enforce **anti-climax RVOL awareness** (moderate volume `>= 1.0x` median confirmation; flag exhaustion spikes `> 3.5x`).
3. **Add Dual-Horizon Market Breadth & Regime Engine (`market_regime` / `breadth_v2`)**:
   - Compute `% above 20D SMA`, `% above 50D SMA`, 5-session deltas (`d5_ab20`, `d5_ab50`), and regime state (`RECOVERY_THRUST`, `HEALTHY_EXPANSION`, `EXTENDED_FROTHY`, `DETERIORATING`, `BEAR_WASHOUT`) alongside existing `market_regime` (`RANGE_OR_TRANSITION` etc.).
4. **Add Multi-Horizon Leadership Setup Discovery (`leadership_breakout_v1` / scanner additive tier)**:
   - Detect **20-day base/resistance breakouts** (with `RS20 > 0`, `RS60 > 0`, `CLV >= 0.60`, anti-manipulation compliance `>= INR 50`, `>= 120` sessions, `>= INR 25 Cr` turnover) alongside existing 21-bar BOS candidates without altering frozen `stock-signal-decision@v3`.
5. **Add Deterministic Walk-Forward Backtest & Empirical Evaluator (`walkforward_eval.py`)**:
   - Provide an offline, zero-look-ahead, `25 bps` cost-aware walk-forward evaluator (`IS` vs `OOS`) over retained adjusted daily bars so any strategy/policy refinement is quantitatively verified before promotion.
6. **Preserve All Frozen Contracts & Research-Only Boundaries**:
   - Keep `swing-analysis-policy@v1`, `swing-analysis-research-tier@v1`, `stock-eligibility@v3`, `stock-signal-decision@v3`, `swing-trade-scan@v3`, and `research-levels@v1` intact and backward-compatible. All new logic ships as additive fields or versioned v2/v4 contracts with no buy/sell advice, target prices, or order placement.

### 3.2 Non-Goals
- No automated broker order placement, GTT mutation, or position sizing execution.
- No modification to frozen `stock-eligibility@v3` or `stock-signal-decision@v3` rules or thresholds.
- No new external paid data provider or scraping path.
- No target-price or guaranteed-return language.

---

## 4. Architecture & Contract Design (Vertical Slices)

### Slice 1 — Paper Tracking Integrity & Cost-Aware Evaluation (`paper_tracking.py`)
- **Deduplication & Look-Ahead Fix**:
  - Track unique setups by `(symbol, event_session)` (preserving backward-compatible reads of existing `paper-observations-v1/*.json` files).
  - Record `discovery_session` (scan date, falling back to `entry_session` for legacy records) and evaluate forward bars strictly **after `discovery_session`** (`s > discovery_session`) so discovery-day close is never evaluated against pre-discovery bars.
  - When `log_candidates_from_scan()` sees an existing `ACTIVE` or resolved record for `(symbol, event_session)`, return the existing record rather than spawning duplicate rows per re-scan day.
- **Implausible-Move Guard Fix (`_drop_implausible_moves`)**:
  - Filter/validate forward bars starting from `discovery_session` rather than letting a historical gap months earlier freeze `previous_close` and drop all subsequent bars.
  - When a genuine `>25%` single-day jump occurs, flag it (`implausible_bars += 1`) and advance `previous_close` only if two consecutive sessions confirm the new level or reset cleanly at `discovery_session` baseline so valid post-gap sessions (`POLICYBZR`) are never orphaned.
- **Cost & Horizon Metrics (Additive)**:
  - Keep existing `return_multiple_r` and `status` fields intact for legacy records; add `net_return_multiple_r` (deducting `25 bps` round-trip cost), `discovery_session`, `atr_stop_reference_inr`, and `evaluation_horizon_sessions` (`20` for v2 records, `10` preserved for legacy v1).
  - Add `dedupe_by_event` aggregate summary (`unique_events_count`, `unique_win_rate_percent`, `unique_average_r_return`, `profit_factor`) in `paper-tracking-report@v1` alongside existing fields so dashboards and `pass_report.py` report honest non-duplicated statistics.

### Slice 2 — `swing_analysis.py` & `research_tier.py` (`swing-analysis-research-tier@v2`)
- **Additive Analysis Facts in `swing_analysis.py`**:
  - `candle`: add `close_location_value` (`(close - low) / (high - low)`), `body_percent`, `direction` on both event bar and latest bar.
  - `weekly`: keep `trend` (`UPTREND` / `DOWNTREND` / `RANGE_OR_TRANSITION` / `INSUFFICIENT`) unchanged; add `twenty_week_slope_up` (`twenty_week_average > prior_twenty_week_average`), `alignment` (`ALIGNED_UP` when `above_twenty_week_average` and (`twenty_week_slope_up` or `last_week_close > prior_weekly_low`), `WEAK` when below 20W SMA, else `TRANSITION`).
  - `levels`: keep `structural_stop`, `display_stop`, `risk_per_share`, `risk_atr`, `resistance_distance_atr`; add `atr_bounded_stop` (`max(structural_stop, current_close - 2.5 * atr20)` when `atr20` available), `effective_risk_per_share`, `effective_risk_atr` (`<= 2.50` when capped), and `reward_to_resistance` (`(nearest_resistance - current_close) / effective_risk_per_share` when `nearest_resistance` and `effective_risk_per_share > 0`).
  - `relative_strength`: compute `return_20d`, `return_60d`, and when benchmark medians are attached (`benchmark_median_20d`, `benchmark_median_60d`), `excess_return_20d`, `excess_return_60d`.
- **Additive `swing-analysis-research-tier@v2` (`evaluate_research_tier_v2`)**:
  - Preserves `swing-analysis-research-tier@v1` (`research_tier`) unchanged.
  - Emits additive `research_tier_v2` on each analyzed member (`tier`: `RESEARCH_QUALIFIED`, `RESEARCH_WATCH`, `NOT_QUALIFIED`, `INSUFFICIENT`) with:
    - **Hard gates**: `ATR_AVAILABLE`, `EXTENSION_WITHIN_2_ATR`, `RISK_POSITIVE`, `EFFECTIVE_RISK_WITHIN_3_0_ATR`, `RETEST_NOT_FAILED` (`state != BELOW_LEVEL`), `DEMAND_ZONE_VALID`.
    - **Soft quality & leadership gates (`STRONG` / `MODERATE` / `WEAK`)**:
      - `WEEKLY_ALIGNMENT`: `STRONG` (`ALIGNED_UP` with rising 20W avg), `MODERATE` (`above_twenty_week_average`), else `WEAK`.
      - `CANDLE_QUALITY`: `STRONG` (`CLV >= 0.60` and bullish), `MODERATE` (`CLV >= 0.45` or body `>= 40%` bullish), else `WEAK`.
      - `VOLUME_BALANCE`: `STRONG` (`1.00 <= median_rvol <= 3.50`), `MODERATE` (`0.80 <= median_rvol < 1.00` or `> 3.50` climax flag), else `WEAK`.
      - `LEADERSHIP_RS`: `STRONG` (`excess_20d > 0` and `excess_60d > 0`), `MODERATE` (`excess_20d > 0` or `excess_60d > 0`), else `WEAK`.
      - `RESISTANCE_HEADROOM`: `STRONG` (`reward_to_resistance >= 1.50` or no overhead resistance), `MODERATE` (`>= 1.00`), else `WEAK` (`OVERHEAD_WALL_NEAR`).
    - **Regime context flag**: attaches `BREADTH_FAVORABLE` (`ab50 < 55%` and `d5_ab20 >= 0`), `BREADTH_FROTHY` (`ab50 >= 55%`), or `BREADTH_DETERIORATING` (`d5_ab20 < 0`) without dropping stocks silently.
    - **Tier classification**: `RESEARCH_QUALIFIED` requires all hard gates pass, zero `WEAK` soft gates, and `LEADERSHIP_RS == STRONG`; `RESEARCH_WATCH` allows `<= 1` `WEAK` soft gate (excluding `LEADERSHIP_RS == WEAK` in deteriorating breadth); otherwise `NOT_QUALIFIED`.

### Slice 3 — Dual-Horizon Market Breadth (`breadth_v2`), Session-Aligned Bar Loading & Leadership Breakout Scanner
- **Dual-Horizon Market Breadth (`market_breadth_v2@v1`)**:
  - Computed in one aligned cross-sectional pass over the scanned universe (`Nifty 200`):
    - `pct_above_sma20`, `pct_above_sma50`, `pct_above_sma100`
    - `delta_5d_above_sma20`, `delta_5d_above_sma50`
    - `benchmark_median_return_20d`, `benchmark_median_return_60d`
    - `regime_v2`:
      - `EXTENDED_FROTHY` (`pct_above_sma50 >= 55%`)
      - `RECOVERY_THRUST` (`pct_above_sma50 < 55%` and `delta_5d_above_sma20 >= 0` and `pct_above_sma50 >= 15%`)
      - `BEAR_WASHOUT` (`pct_above_sma50 < 15%` or (`pct_above_sma50 < 35%` and `delta_5d_above_sma20 < -5%`))
      - `DETERIORATING` (`delta_5d_above_sma20 < 0` while `pct_above_sma50 < 55%`)
      - `NEUTRAL_ROTATION` otherwise
  - Attached additively to scan output (`market_regime_v2`) and rendered in `scripts/breadth_trend_report.py` & `scripts/pass_report.py` so `EXTENDED_FROTHY` / `DETERIORATING` is never mislabeled as `IMPROVING`.
- **Scanner Data Integrity & Caching (`signal_decisions_scan_v3.py`)**:
  - Load bars **once per scan** into a symbol-indexed map using the latest snapshot per `(symbol, session)` rather than reading 43 parquet files 200 times.
  - Require common `decision_session` alignment for `benchmark_median_return_20d` and `60d`.
  - Remove fabricated `"1.00x"` / `"75.0%"` defaults in `_compute_breakout_analytics()` when `event_session` is missing — return explicit `unavailable` (`None` / `"UNAVAILABLE"`) instead.
- **Additive Leadership Breakout Discovery (`leadership_candidates` / `swing-analysis --scan-json`)**:
  - Alongside existing 21-bar `UPTREND BOS` `candidates`, compute deterministic **20-day Leadership Breakout Watch** rows (`close > max(high[t-20:t-1])`, `close[t-1] <= max(...)`, `RS20 > 0`, `RS60 > 0`, `CLV >= 0.60`, anti-manipulation compliant `>= INR 50`, `>= 120` sessions, `>= INR 25 Cr` median turnover, Nifty 100 priority + Nifty 200 tier-2 rules preserved) as an additive `leadership_watchlist` field in scan/analysis so multi-week base breakouts are surfaced even when 21-bar `HH+HL` structure is `INSUFFICIENT_STRUCTURE`.

### Slice 4 — Deterministic Walk-Forward Evaluator (`walkforward_eval.py`)
- New module `src/swing_trading_ai_assistant/historical_evaluation/walkforward_eval.py` (with CLI entrypoint `swing-analysis --walkforward` or `historical-census` / `scripts/walkforward_report.py`):
  - Evaluates strategies over retained `adjusted_daily` / `bharatstock-session-cache-v1` bars with:
    - Strict `t+1` open execution (`open[t+1]`) — zero signal-close look-ahead.
    - `25 bps` (`0.25%`) round-trip cost deduction.
    - Splice/corrupt-jump protection (`>35%` single-day jump flagged and excluded).
    - Configurable IS/OOS date split (default midpoint or explicit `--split-date`).
    - Outputs `N`, `win_rate`, `avg_r`, `total_r`, `profit_factor`, `max_drawdown_r`, `calmar_ratio`, and regime breakdown (`RECOVERY_THRUST` vs `EXTENDED_FROTHY` vs `DETERIORATING`) for both Legacy 21-bar BOS and Leadership 20D Breakout models.

### Slice 5 — Daily Pipeline & Report Integration (`pass_report.py`, `breadth_trend_report.py`, `daily_after_close_scan.sh`)
- Update `scripts/pass_report.py` to display:
  - Dual-horizon breadth (`% > 20D SMA`, `% > 50D SMA`, 5d delta, `regime_v2`).
  - `research_tier_v2` table & gate matrix alongside `swing-analysis-policy@v1` (preserving §1.1 compliance).
  - `leadership_watchlist` section (clearly labeled `PROVISIONAL_RESEARCH`, never strict `QUALIFIED`).
  - Deduplicated unique-event paper-tracking metrics (`unique_events`, `unique_win_rate`, `unique_avg_r`, `profit_factor`).

---

## 5. Adversarial & Verification Matrix

| Scenario | Expected Fail-Closed / Verified Behavior |
|---|---|
| Historical gap `>25%` before `discovery_session` (e.g., `POLICYBZR`) | `_drop_implausible_moves()` does not drop valid post-discovery bars; `sessions_held` advances accurately. |
| Repeated daily scan of same `(symbol, event_session)` | `log_candidates_from_scan()` deduplicates to 1 record anchored on first `discovery_session`; no duplicate R inflation. |
| Missing `event_session` bar in `_compute_breakout_analytics()` | Returns explicit `UNAVAILABLE` / `None`; never fabricates `"1.00x"` RVOL or `"75.0%"` candle body. |
| Weekly series with active breakout (no right-bounded peak) | `weekly.alignment` evaluates causal `above_twenty_week_average` and 20W slope without rejecting active breakouts; legacy `weekly.trend` unchanged. |
| Overhead resistance wall `< 1.0x` effective risk (`res_atr < 1.0`) | Flagged `OVERHEAD_WALL_NEAR` / `RESISTANCE_HEADROOM=WEAK`; prevents `RESEARCH_QUALIFIED`. |
| Frothy breadth (`% > 50D SMA >= 55%`) or deteriorating (`d5_ab20 < 0`) | `market_regime_v2` explicitly reports `EXTENDED_FROTHY` or `DETERIORATING`; `research_tier_v2` attaches context flag and blocks silent optimism. |
| Walk-forward evaluator on synthetic/retained bars | Enforces `open[t+1]` entry, `25 bps` cost, IS/OOS separation, deterministic SHA-256 identity. |
| Runtime source manifests & permissions | Updated manifests match SHA-256 of modified modules; `ensure_source_permissions.py --check` exits `0`; `ruff`, `pyright`, `pytest` (`>=87%` branch coverage) pass. |
