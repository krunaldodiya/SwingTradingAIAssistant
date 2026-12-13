# PRD: Institutional-Grade Live Swing Risk, Dynamic Exposure, Proven Setup Upgrades & Statistical Stress Testing

Status: **Proposed (Revised 2026-12-11 after full `main` + rule audit; Pending Owner Approval / Subagent Handoff)**
Date: 2026-12-09 (Revised 2026-12-11)
Base Revision: `0fcc052` (`main`, post-PRs `#503` point-in-time membership and `#505`–`#511` NSE Bhavcopy live cutover)
Owner: Repository Owner (`krunaldodiya`)
Scope: Upgrading cash-equity NSE swing research and live portfolio risk monitoring to institutional discipline (live broker-neutral portfolio heat & GTT stop auditing, progressive exposure scaling, Stage 2 / industry-leadership / staged-lifecycle experiments, liquidity-capped cash sizing, statistical attribution, block-bootstrap Monte Carlo stress testing, and live execution-drift reconciliation) strictly for delivery swing trading—zero F&O, zero intraday, zero crypto, zero autonomous order placement, zero over-filtering starvation.
Governing Policy: [`docs/mandatory-agent-instructions.md`](../mandatory-agent-instructions.md) and [`docs/architecture-freeze-v1.md`](../architecture-freeze-v1.md).
Builds On:
- [`docs/prd/2026-12-08-discovery-quality-regime-gating-and-portfolio-eval-prd.md`](2026-12-08-discovery-quality-regime-gating-and-portfolio-eval-prd.md)
- [`docs/prd/2026-12-08-multi-year-daily-downloader-and-hybrid-eval-prd.md`](2026-12-08-multi-year-daily-downloader-and-hybrid-eval-prd.md)
- [`docs/prd/2026-12-09-portfolio-risk-controls-prd.md`](2026-12-09-portfolio-risk-controls-prd.md)
- [`docs/prd/2026-12-09-provider-neutral-nse-bhavcopy-market-data-prd.md`](2026-12-09-provider-neutral-nse-bhavcopy-market-data-prd.md)

---

## 1. Current Baseline (`0fcc052`) & Remaining Gaps

On `main` (`0fcc052`), the repository already has:
- **Provider-neutral multi-year daily OHLCV + NSE Bhavcopy cutover** (PRs `#482`, `#487`, `#484`, `#505`–`#511`): `DailyCandleProvider` supports `bharatstock`, `nse-bhavcopy` (live automated capture at `16:45 IST`, target research by `17:30 IST`), and `upstox`, with `adjusted_daily` multi-year coverage already stored on disk (`provider=bharatstock` from `2022-01-03`, `provider=nse-bhavcopy` from `2023-01-02`), overnight `GAP_STOP` / `GAP_TARGET` settlement, `--capital-inr` `₹`/`%` output, and optional `--intraday-tiebreak-1m`.
- **Offline backtest portfolio risk controls & membership** (PRs `#499`, `#500`, `#501`, `#503`): `portfolio_risk.py` enforces mandatory regime gating, sector cap (`2`), 60D correlation cap (`0.85`), aggregate heat cap (`20%`), earnings blackout, and `membership.py` point-in-time snapshots with explicit `CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED` fallback inside `walkforward_eval.py`.
- **Live read-only broker records** (`portfolio/`): `BrokerConnector` / `BrokerAdapter` (`ANGEL_ONE`, extensible to Zerodha/Fyers) reads holdings (`HoldingRow`, `t1_quantity`), positions, orders, trades, and GTT rules (`GttRecord`), without any cash/margin/funds endpoint in the allowlist.

However, **six high-value institutional gaps remain** between offline backtesting and live swing execution discipline:

1. **No Live Broker ↔ Scanner Risk Bridge (Read-Only Portfolio Heat & Pre-Market Stop Guard):**
   - [`portfolio_risk.py`](../../src/swing_trading_ai_assistant/historical_evaluation/portfolio_risk.py) runs only inside offline backtests. Live holdings and GTT rules (`portfolio/`), pre-market briefs (`premarket_brief.sh`), and daily pass reports ([`pass_report.py`](../../scripts/pass_report.py)) do not share open heat, live sector counts, live holding correlation, `UNPROTECTED_NO_GTT` warnings, or overnight event-notice alerts on currently held stocks.
   - `BrokerConnector` has no live cash/funds endpoint (Plan 85), and `GttRecord` carries `price`, `trigger_price`, `stoploss_price`, `stoploss_trigger_price`, `gtt_type`, and `side` **without `isin`** (while Angel One symbols may include `-EQ` suffixes). Without explicit matching and `CASH_UNAVAILABLE` handling, live heat math will either fail silently or misclassify target GTTs as protective stops.
2. **Binary Regime Gating, Flat Sizing & Strict Single-Day `QUALIFIED` Bottleneck:**
   - Default `MANDATORY` gating rejects all entries in `EXTENDED_HIGH_BREADTH`, while live scan uses `EXTENDED_FROTHY` / `FROTHY_CAUTION` without a shared normalized vocabulary mapping.
   - Across retained daily scan passes, frozen `swing-analysis-policy@v1` requires all 8 gates to PASS on the same day within a 1–5 session freshness window (`WEEKLY_TREND_UP` + `RETEST_CONFIRMED`), causing `QUALIFIED` to fire `0` times in live passes while `WATCH` / `PENDING` candidates dominate—yet [`swing_analysis.py`](../../src/swing_trading_ai_assistant/market_data/swing_analysis.py) (`analyze_lifecycle`) already models lifecycle stages that are not yet tracked across sessions into a separate, testable staged label.
   - Meanwhile, `walkforward_eval.py` lacks progressive risk throttling across mark-to-market equity drawdowns and lacks `filter_funnel` / `OVER_FILTERED_LOW_N` starvation guards in both backtests and `pass_report.py`.
3. **Untapped Proven Cash-Equity Setup & Exit Refinements (Weinstein + Minervini):**
   - `vcp_tight_20d` does not yet evaluate an additive **Stage 2 trend + volume-confirmed VCP** (`vcp_stage2_vol`), **point-in-time NSE industry-group RS leadership ranking**, or **next-session `+1.5R` breakeven stop ratchet** in A/B walk-forward studies.
4. **No Liquidity Participation Cap (`ADV20`) on Cash Sizing:**
   - Sizing solely by `equity * risk% / stop_distance` (with cash cap) can still suggest oversized positions in thinner mid-cap names as account equity scales (`₹10L -> ₹1Cr+`) unless bounded by a fraction of 20-session median traded turnover (`ADV20`).
5. **Incomplete Statistical Stress Testing (Block Bootstrap, SQN, Holdings Shock):**
   - `walkforward_eval.py` lacks **Tharp SQN**, **Sharpe / Sortino / Calmar / Ulcer Index**, **block/regime-cluster Monte Carlo** drawdown percentiles (preserving regime streak clustering rather than assuming IID trades), and **read-only holdings shock stress testing** (`-10%` stock/sector scenarios).
6. **No Live Broker-to-Paper Execution Drift Audit or Timer Freshness Alerting:**
   - Realized fills in `BrokerConnector.trades()` are not reconciled going-forward against `paper_tracking.py` planned `open_next_session_entry` prices (`bps` slippage drift), and live sizing/pass reports do not flag stale `16:45`/`17:30 IST` capture heartbeats.

---

## 2. Product Goals & Non-Goals

### 2.1 Goals
1. **Broker-Neutral Live Portfolio Heat, Event Guard & Cash/Liquidity Sizing:** Add `portfolio/heat.py` (`portfolio heat`) using `BrokerConnector` only (compatible with Angel One and future Zerodha/Fyers), classifying protective GTT stops accurately, handling missing cash (`CASH_UNAVAILABLE`), flagging missing stops / holding event notices, enforcing an `ADV20` liquidity participation cap, and feeding offline-safe `--portfolio-heat-json` context into `pass_report.py` / `premarket_brief`.
2. **Progressive Dynamic Exposure, Shared Regime Mapping & Funnel Guard:** Align `EXTENDED_FROTHY` / `FROTHY_CAUTION` ↔ `EXTENDED_HIGH_BREADTH`, add opt-in `--risk-scaling dynamic` (with daily mark-to-market HWM drawdown throttling), and emit `filter_funnel` + `OVER_FILTERED_LOW_N` diagnostics in both `walkforward_eval.py` and `pass_report.py`.
3. **Independently Derived Strategy & Staged-Lifecycle Experiments (Strict A/B):** Add opt-in `vcp_stage2_vol`, point-in-time NSE industry-group RS leadership (`--require-top-sector-pct`), `--breakeven-at-r`, and a separate **staged investable lifecycle label** (building on `analyze_lifecycle` without altering frozen `swing-analysis-policy@v1` `QUALIFIED` rules).
4. **Institutional Attribution, Block-Bootstrap Stress Tests & Slippage Reconciliation:** Add SQN, Sharpe/Sortino/Calmar, Ulcer Index, block/regime Monte Carlo (`P50`/`P95`/`P99` DD in `₹` & `%`), portfolio shock scenarios (`-10%` single/sector), and going-forward-only `portfolio reconcile-paper`.

### 2.2 Non-Goals & Scope Boundaries
- **Zero F&O, Zero Intraday, Zero Crypto, Zero Leverage/Margin:** NSE/BSE cash-equity delivery swing setups only (`deployed_cash <= 100%` cash-only option supported explicitly).
- **Zero Autonomous Order Placement or Credential Storage:** All broker modules remain strictly read-only via `BrokerConnector` with Doppler runtime injection; no Angel One leakage into `portfolio/heat.py`, `market_data/`, or `historical_evaluation/`.
- **Zero External-Repo Rule Copying (`docs/mandatory-agent-instructions.md` § Independent research logic):** No external repository's ICT/SMC concepts, indicators, weights, or thresholds may be consulted or imported. All rules, tests, and parameters in Slices 1–4 are independently derived in first-principles project terms. *(Owner amendment 2026-12-11: independently derived SMC/PA concepts relevant to daily swing scope are permitted under concept screening + STRICT ADOPTION; external-repo consultation/copying remains prohibited — see mandatory instructions § Independent research logic.)*
- **No Unnecessary Rewrites or P-Hacking Infrastructure:** Keep `portfolio_risk.py`'s clean functional `RiskRejection` pattern (no class-hierarchy bloat), use existing `--cost-bps` + `--slippage-bps` sensitivity runs (`0/25/35/50 bps`) instead of building a bespoke tax engine, and do not add process-pool grid-search optimizers that encourage in-sample curve-fitting.
- **No Unvalidated Default Changes or Silent Relaxations:** Every experimental rule stays behind an explicit off-by-default flag until multi-year IS/OOS A/B evidence beats the frozen baseline while passing `OVER_FILTERED_LOW_N`.
- **STRICT ADOPTION RULE (binding on every slice/PR/review):** No experimental or reference-derived rule may be adopted, enabled by default, merged as behaviour, or promoted into live scan/premarket/pass-report output unless all four gates pass with evidence recorded in the PR/benchmark artifact: (a) *independent derivation* — rules/parameters/thresholds derived in first-principles project terms, nothing copied/adapted from any reference repo; (b) *tests-first* — discriminating tests (incl. causality/look-ahead + combined-failure cases) failing before implementation; (c) *IS/OOS A/B* vs frozen baseline with `filter_funnel` retention + `OVER_FILTERED_LOW_N` passing; (d) *independent review* of exact candidate bytes at the slice risk tier. Any gate failing/unavailable ⇒ idea remains a hypothesis behind an explicit off-by-default, experimentally-labelled flag that never changes a default result; failed/missing A/B = rejection, not deferred promotion.
- **Keep Existing `desktop/` & `mcp_server/` Contracts Green:** Additive CLI flags and JSON fields only; refresh all affected `*_runtime_identity_manifest.py` digests and verify Rust desktop (`desktop/crates/swing-desktop`) + `mcp_server/tools.py` compatibility.

---

## 3. Implementation Slices

### Slice 1 — Broker-Neutral Live Portfolio Heat, GTT Stop Audit & Offline-Safe Sizing Bridge

1. **Live Heat & GTT Classification (`portfolio/heat.py` + `portfolio heat` CLI):**
   - Operate exclusively on `BrokerConnector` snapshots (`holdings()`, `positions()`, `orders()`, `gtt_rules()`).
   - **Instrument & Quantity Resolution:** Match GTT sell rules and open sell orders to holdings by `(exchange, symbol_token)` first, falling back to normalized equity trading symbol (case-insensitive `-EQ` suffix normalization) — never relying on absent `GttRecord.isin`. Include both settled `quantity` and unsettled `t1_quantity` (flagged explicitly if broker separates them, avoiding double counting against `positions()`).
   - **Protective Stop Classification (`GttRecord`):**
     - Only active `side == "SELL"` rules count toward protection (`status` active / unfilled, fixture-verified against live broker text such as `"NEW"` in Angel One GTT responses, excluding cancelled/triggered/expired).
     - Classify by `gtt_type` (fixture-verifying exact broker enum strings; unknown `gtt_type` or status fails closed to `UNPROTECTED_UNKNOWN_GTT` rather than guessing):
       - `OCO`: use `stoploss_trigger_price` (and `stoploss_price`) strictly when `stoploss_trigger_price < last_price`.
       - `SINGLE`: use `trigger_price` strictly when `trigger_price < last_price`. A sell rule with `trigger_price >= last_price` is classified as `TARGET_LIMIT_ONLY`, **never** as a protective stop.
     - Compute covered vs uncovered shares (`uncovered_qty = max(0, held_qty - sum(protective_sell_qty))`):
       - Protected shares: `open_risk_inr = max(0, (last_price - stop_trigger) * covered_qty)` and `entry_risk_inr = max(0, (average_price - stop_trigger) * covered_qty)`.
       - Any position with `uncovered_qty > 0` (including no active stop GTT at all) emits **`UNPROTECTED_NO_GTT`** (or `PARTIALLY_PROTECTED_GTT`) with uncapped notional value `uncovered_qty * last_price` (`₹`).
   - **Cash-Unavailable Handling:** Because `BrokerConnector` has no live funds/margin endpoint, require optional `--cash-inr` or `--account-equity-inr`:
     - If provided: `account_equity_inr = current_holdings_value + cash_inr` (or explicit `--account-equity-inr`), emitting `remaining_deployable_cash_inr` and exact `protected_heat_pct`.
     - If omitted: emit explicit **`CASH_UNAVAILABLE`** state and report `protected_heat_inr`, `unprotected_notional_inr`, and `% of current_holdings_value` explicitly labeled `HOLDINGS_VALUE_BASIS` (never silently treating holdings value as total account cash).
   - **Sector, Correlation & Pre-Market Event Guard on Live Holdings:**
     - Map live holdings to NSE industries using retained universe/industry snapshots (`INDUSTRY_UNAVAILABLE` if unmapped).
     - Check live holdings against retained [`current_event_notice_v2.py`](../../src/swing_trading_ai_assistant/market_data/current_event_notice_v2.py) / blackout records (`HELD_EVENT_NOTICE_ALERT`) before market open (`09:15 IST`).
     - Compute **read-only portfolio shock stress scenarios** on current holdings (for example, single-worst-holding `-10%` move, sector-cluster `-10%` shock, and `UNPROTECTED_NO_GTT` gap `-15%` impact in `₹` and `%`).
     - Surface latest capture/scan **freshness/heartbeat status** (`check_benchmark_freshness.py` / `nse-bhavcopy` `16:45`/`17:30 IST` session check), warning `STALE_MARKET_EVIDENCE` if market bars lag the last expected session.

2. **Offline-Safe Candidate Action-Card Sizing (`pass_report.py` & `premarket_brief.py`):**
   - **Preserve offline determinism:** `daily_after_close_scan.sh` and `pass_report.py` must **not** call broker APIs directly. Instead, accept an optional pre-captured `--portfolio-heat-json <path>` artifact generated by `portfolio heat --output json` (if omitted or unreadable, reports stay cleanly unaffected).
   - Compute explicit **unlevered cash-delivery sizing** for actionable setups, preserving **distinct stop labels** so candidates never silently display conflicting stops:
     - Report both `v3_causal_stop_inr` (when emitted by V3 scan) and `eval_stop_inr = max(structural_10d_low, entry - 2.5 * atr20)` (bounded `<= 15%` risk distance), using an explicitly named `--sizing-stop-basis` (`eval_stop_inr` default for `walkforward_eval` parity).
     - `risk_shares = floor(risk_budget_per_trade_inr / (entry_inr - stop_inr))`
     - **Cash cap:** `cash_capped_shares = floor(remaining_deployable_cash_inr / entry_inr)` (skipped with `CASH_UNAVAILABLE` warning if equity/cash override absent).
     - **Liquidity cap (`ADV20`):** cap shares so position notional `<= adv20_participation_pct * median_20d_turnover_inr` (default `1.0%` of 20D median turnover — to be justified with sensitivity evidence in the slice spec, not assumed optimal; `LIQUIDITY_UNAVAILABLE` if volume missing).
     - Final suggested `shares = min(risk_shares, cash_capped_shares, adv20_capped_shares)` alongside `deployed_inr`, `risk_inr`, `risk_pct`, `sector_headroom_ok`, and `max_corr_vs_held`.

---

### Slice 2 — Progressive Dynamic Exposure, Vocabulary Alignment & Signal Funnel

1. **Shared Regime Vocabulary Mapping (`portfolio_risk.py`):**
   - Explicitly normalize live breadth labels (`EXTENDED_FROTHY` / `FROTHY_CAUTION`, `HEALTHY_RECOVERY`, `WEAK_*`) ↔ evaluator labels (`HEALTHY_RECOVERY_THRUST`, `EXTENDED_HIGH_BREADTH`, `WEAK_OR_DETERIORATING`, `UNKNOWN`) in one shared mapper so live scans and offline backtests never drift semantically.

2. **Progressive Dynamic Risk Scaling (`--risk-scaling {fixed,dynamic}`, default `fixed`):**
   - Extends `portfolio_risk.check_entry(...)` cleanly without rewriting it into an over-engineered class hierarchy, plus adds one pure helper `compute_cash_equity_position_size(...)`:
     - **Regime multiplier (`regime_risk_scale`):**
       - `HEALTHY_RECOVERY_THRUST`: `1.0x` base risk, all approved setup tiers allowed.
       - `EXTENDED_HIGH_BREADTH` (`CAUTION` under `--risk-scaling dynamic` **only**): opt-in A/B experiment allowing `0.5x` base risk restricted strictly to `TIGHT_BASE_LEADER` (`extension_atr <= 1.5`, `contraction_ratio_5d <= 0.90`). Default `--risk-scaling fixed` preserves `MANDATORY` blocking in `CAUTION` until multi-year OOS evidence justifies enabling it.
       - `WEAK_OR_DETERIORATING` / `UNKNOWN`: `0.0x` (blocked).
     - **Daily Mark-to-Market Drawdown Throttle (`drawdown_scale`):**
       - Track **daily mark-to-market equity** (`cash + sum(open_shares * cur_close)`) relative to running equity high-water mark (`HWM`) — never closed-trade equity alone, so open drawdowns throttle risk immediately.
       - Drawdown `< 5%`: `1.0x`; `5% <= DD < 10%`: `0.5x`; `DD >= 10%`: `0.25x` (configurable `--dd-throttle-1 5.0 --dd-throttle-2 10.0`), recovering steps cleanly as MTM equity climbs back above `-5%` HWM.
     - Effective risk = `base_risk_pct * regime_risk_scale * drawdown_scale`, enforced against `max_heat_pct` and cash/ADV20 caps.

3. **Filter Funnel & Anti-Over-Filtering Guard (`walkforward_eval.py`, `portfolio_report.py`, `pass_report.py`):**
   - Emit `filter_funnel` across **both** offline `walkforward_eval.py` reports and live `pass_report.py` outputs:
     - Offline: `raw_breakouts` → `after_trend_and_volume` → `after_industry_leadership` → `after_regime_and_blackout` → `after_portfolio_caps` → `final_trades` (`retained_pct`, `trades_per_year`).
     - Live pass report: `evaluated_members` → `safety_eligible` → `structure_breakout` → `per_gate_pass_counts` → `watch` → `investable` → `qualified`.
   - Trigger explicit **`OVER_FILTERED_LOW_N`** diagnostic if any non-warmup rolling 12-month window averages `< 12` trades/year (`--min-trades-per-year-warn 12`).

---

### Slice 3 — Proven Cash-Equity Refinements & Staged Investable Lifecycle (A/B Only)

All Slice 3 additions are **off-by-default, A/B-evaluated** in `walkforward_eval.py` across 2023–2026 (`--provider nse-bhavcopy` and `bharatstock`) before any scan promotion:

1. **Stage 2 Trend + Volume-Confirmed VCP (`vcp_stage2_vol`):**
   - Extends `vcp_tight_20d` (`ext <= 1.5 ATR`, `5d range <= 0.90 ATR`, dual `RS20 > 0` & `RS60 > 0`, `CLV >= 0.60`) with independent trend & participation definitions:
     - **Trend alignment:** `close > sma50 > sma150 > sma200`, 1-month rising `sma200` (`sma200[t] > sma200[t - 20]`), `close >= 1.25 * low_252d`, and `close >= 0.75 * high_252d`.
     - **Fail-closed history requirement:** Requires `>= 252` prior bars (`>= 252` sessions for 52W window and `>= 220` for 20D-rising `sma200`). Never silently bypass `< 252` bars: emit `INSUFFICIENT_HISTORY_STAGE2` in funnel/eligibility telemetry and explicitly report `warmup_excluded_sessions` (note: live scan windows such as `_MAX_SESSIONS = 252` in `swing_analysis.py` would need widening to `>= 260`–`300` before any future live promotion).
     - **Volume dry-up & breakout expansion:** prior 5-session average volume `< volume_sma50[t - 1]` and breakout session `volume[t] >= 1.25 * volume_sma50[t - 1]`.

2. **Industry-Group RS Leadership Filter (`--require-top-sector-pct`):**
   - Rank NSE industries strictly point-in-time at `signal_idx` (using only bars `<= signal_idx`, zero look-ahead) by equal-weighted `20D` / `60D` cohort return and `% above sma50`.
   - Record `industry_rs_rank` and `industry_percentile` per candidate; `--require-top-sector-pct P` restricts entries to top `P%` industries.

3. **Breakeven Stop Ratchet (`--breakeven-at-r FLOAT`):**
   - When enabled, if session `k` trades `>= entry + breakeven_at_r * risk` **without hitting stop on bar `k`**, ratchet the stop for **`k + 1` onward** (preserving causal bar ordering) to `entry * (1 + (cost_bps + slippage_bps) / 10_000.0)` (`BREAKEVEN_STOP`).

4. **Staged Investable Lifecycle Experiment (`analyze_lifecycle` grounded):**
   - Frozen `swing-analysis-policy@v1` (`QUALIFIED` / `WATCH` / `NOT_QUALIFIED`) remains **completely unchanged**.
   - Building on existing `analyze_lifecycle(...)` ([`swing_analysis.py`](../../src/swing_trading_ai_assistant/market_data/swing_analysis.py)), specify and test in `walkforward_eval.py` an additive, multi-session state machine (`RESEARCH_CANDIDATE` → `WATCH` [`0` FAIL gates] → `INVESTABLE` [retest confirmed + demand/risk/safety PASS + price still above broken level + regime allowed], with frozen expiry/staleness windows defined *before* backtesting).
   - **Evidence forcing this experiment (retained passes 2026-10-29–2026-12-10):** 92 candidates, 16 `WATCH` days, **0** strict `QUALIFIED` outcomes; over 106 candidate evaluations weekly trend passed 7 (41 FAIL / 42 PENDING), retest confirmed 32 (58 PENDING), volume failed 42, candle failed 37. A same-day all-8 conjunction inside 1–5 sessions is near-empty by construction (retests confirm after breakout; weekly flips take weeks).
   - **Weekly-gate calibration variants (same experiment, A/B only):** current weekly-pivot gate vs already-computed weekly alignment (close above a rising 20-week average) vs regime/breadth substitution; adoption only via the STRICT ADOPTION RULE (§2.2).
   - **Mandatory zero-firing & honesty rule:** Zero firings in any rolling 12-month window fails A/B acceptance (`OVER_FILTERED_LOW_N`), existing leadership/VCP returns must never be cited as staged-label returns, and if A/B fails vs baseline, the staged label is rejected.

---

### Slice 4 — Institutional Metrics, Block-Bootstrap Monte Carlo & Execution Drift Audit

1. **Institutional Portfolio Metrics (`walkforward_eval.py` & `portfolio_report.py`):**
   - Report alongside existing `₹` and `%` metrics:
     - **Expectancy (`₹` and `R`)**, **Payoff Ratio (`Avg Win / Avg Loss`)**, **Tharp SQN (`sqrt(min(N, 100)) * mean_r / stdev_r`)**, **CAGR %**, **Annualized Sharpe** & **Sortino** (computed on daily MTM portfolio equity returns, configurable `--rf-annual-pct 6.5` / `0.0` baseline comparison), **Calmar (`CAGR / MaxDD`)**, **Ulcer Index**, and **Average Capital Deployed %**.
     - Continue using `--cost-bps` + `--slippage-bps` (`25 / 35 / 50 bps`) sensitivity runs for NSE cash-equity delivery friction checks (no bespoke tax-slab engine needed; include `50 bps` sensitivity when testing small ticket sizes `<= ₹25k` where fixed per-sell-order DP/brokerage charges add larger effective `bps` drag).

2. **Block/Regime-Cluster Monte Carlo Stress Test (`--monte-carlo-runs 1000 --mc-seed 42`):**
   - Perform deterministic seeded **regime-cluster / monthly-block bootstrap** resampling over realized portfolio windows (preserving autocorrelation and win/loss clustering during bull thrusts vs drawdowns), reporting **`mc_block_dd_p50_pct` (`₹`)**, **`mc_block_dd_p95_pct` (`₹`)**, **`mc_block_dd_p99_pct` (`₹`)**, and **`prob_dd_exceeds_20pct`** (optionally alongside IID trade-shuffle labeled explicitly as `iid_lower_bound`).

3. **Going-Forward Broker Execution Drift Audit (`portfolio reconcile-paper`):**
   - Read-only matching of [`BrokerConnector.trades()`](../../src/swing_trading_ai_assistant/portfolio/brokers.py) against retained [`paper_tracking.py`](../../src/swing_trading_ai_assistant/market_data/paper_tracking.py) `open_next_session_entry` signals by `(symbol/exchange, session)`.
   - **Going-forward only:** Pre-existing legacy holdings without retained trade-book fills are excluded from drift math cleanly (`UNMATCHED_LEGACY_HOLDING`), reporting realized entry slippage (`bps`), partial/missed fill rate, and comparison against backtest `(cost_bps + slippage_bps)`.

---

## 4. Non-Functional Requirements & Governance Guardrails

1. **Zero Look-Ahead & Data Honesty:** Industry RS rankings, `sma200` slopes, MTM HWM throttles, breakeven ratchets (`k + 1`), and block bootstraps must be strictly causal and fail closed (`CASH_UNAVAILABLE`, `INDUSTRY_UNAVAILABLE`, `INSUFFICIENT_HISTORY_STAGE2`, `STALE_MARKET_EVIDENCE`). **Concept screening (pre-effort, any borrowed idea, any source):** (1) plain one-sentence statement without proprietary jargon; (2) deterministically measurable from admitted daily bars with no discretionary drawing and no look-ahead; (3) out-of-sample beat vs frozen baseline after costs without starving trade count. Passing earns only an experiment under the STRICT ADOPTION RULE (§2.2).
2. **Broker Decoupling & Research Isolation:** All live portfolio queries depend solely on `BrokerConnector` (`brokers.py`); AST/import tests must assert zero `ANGEL_ONE` imports/strings inside `portfolio/heat.py`, `market_data/`, `historical_evaluation/`, or `scripts/pass_report.py`.
3. **Desktop UI, MCP & Runtime Manifest Compatibility:** Refresh any affected `*_runtime_identity_manifest.py` digests, keep `mcp_server/tools.py` allowlisted schemas compatible, and verify Rust desktop (`desktop/crates/swing-desktop`) tests stay green.
4. **Permanent Rejections (Out of Scope Forever):** Crypto exchanges, F&O/derivatives/Greeks, leverage/margin, intraday trading, external-repo ICT/SMC rules/weights (owner amendment 2026-12-11: independently derived relevant SMC/PA concepts permitted under screening + STRICT ADOPTION; mandatory instructions governs), process-pool parameter grid search (`I11`), arbitrary post-loss cooldown starvation (`I4`), calendar P&L halts (`I3`), bespoke tax-calculator rewrites (`I6`), and `freqtrade`/`nautilus` class-hierarchy rewrites (`I1`, `I2`, `I9`, `I10`, `I16`). Equity fundamentals & FII/DII global macro remain separate future governed PRDs per `docs/architecture-freeze-v1.md` and `premarket_brief.py`. Sector-strength gating of live selection is likewise a separate future governed decision (see `mandatory-agent-instructions.md` § Research integrity) — not adopted on current mixed percentile-gate evidence.

---

## 5. Acceptance Criteria & Verification Matrix

| # | Criterion | Verification Method |
|---|---|---|
| 1 | **Broker-Neutral Live Heat & GTT Edge Cases:** Mock non-Angel `BrokerConnector` (`ZERODHA`-style stub) + `ANGEL_ONE` fixture verify `-EQ` / `symbol_token` matching, `OCO` vs `SINGLE` vs `TARGET_LIMIT_ONLY` GTT classification, `t1_quantity` / partial GTT coverage (`UNPROTECTED_NO_GTT`), `CASH_UNAVAILABLE` fallback, `HELD_EVENT_NOTICE_ALERT`, `-10%` shock stress, and `ADV20` liquidity-capped share sizing. | Unit tests (`tests/portfolio/`) |
| 2 | **Offline Isolation of Scan & Pass Report:** `pass_report.py` runs deterministically without broker credentials; optional `--portfolio-heat-json` attaches live sizing/heat cleanly with zero network I/O and distinct `v3_causal_stop_inr` vs `eval_stop_inr` labels. | Unit tests (`tests/test_pass_report.py` / CLI) |
| 3 | **Dynamic Risk Scaling, Vocabulary & Funnel:** Shared `EXTENDED_FROTHY`↔`EXTENDED_HIGH_BREADTH` mapping verified; `--risk-scaling dynamic` (`0.5x` `TIGHT_BASE_LEADER` in `CAUTION`) vs `fixed` (`MANDATORY` block), daily MTM HWM throttling (`-5%`/`-10%`), and `filter_funnel` + `OVER_FILTERED_LOW_N` in both `walkforward_eval.py` and `pass_report.py`. | Unit tests (`tests/historical_evaluation/`, `tests/portfolio/`) |
| 4 | **Stage 2 VCP, Industry RS, Breakeven & Staged Lifecycle:** Synthetic tests prove `sma50 > sma150 > sma200` rising check + fail-closed `< 252` bar exclusion (`INSUFFICIENT_HISTORY_STAGE2`), 5D volume dry-up + `1.25x` surge, point-in-time industry RS rank, `k + 1` breakeven ratchet (no same-bar look-ahead), and staged-lifecycle zero-firing FAIL guard without altering `QUALIFIED`. | Unit tests (`tests/historical_evaluation/`, `tests/market_data/`) |
| 5 | **SQN, Calmar, Block Bootstrap & Reconcile-Paper:** Exact math tests for SQN, Sharpe/Sortino/Calmar/Ulcer, deterministic `--mc-seed` block bootstrap (`P50`/`P95`/`P99` DD), and going-forward `reconcile-paper` (`UNMATCHED_LEGACY_HOLDING` ignored cleanly). | Unit tests (`tests/historical_evaluation/`, `tests/portfolio/`) |
| 6 | **2023–2026 Multi-Year A/B Benchmark (`nse-bhavcopy` & `bharatstock`):** Complete IS/OOS A/B table comparing baseline `vcp_tight_20d` vs `dynamic scaling` vs `vcp_stage2_vol` vs `+top-sector` vs `+breakeven-at-r` vs `staged lifecycle`, plus `25/35/50 bps` cost sensitivity and `filter_funnel` retention before any live promotion. | Benchmark report artifact |
| 7 | **Repo CI, Rust Desktop, MCP & Manifests:** Full `uv run pytest` (`>= 87%` branch coverage), `uv run pyright` strict (0 errors), `uv run ruff check` & `ruff format --check` clean, `cargo test` in `desktop/`, `ensure_source_permissions.py`, and refreshed `*_runtime_identity_manifest.py` passes. | CI / local verification output |

---

## 6. Suggested Subagent Execution Order

1. **PR 1 (Slice 1 — Live Aladdin Risk Bridge):** `portfolio/heat.py`, `portfolio heat` CLI, GTT/T+1/cash/liquidity/`ADV20` sizing + shock scenarios + capture freshness check + optional `--portfolio-heat-json` enrichment in `pass_report.py`.
2. **PR 2 (Slice 2 + Slice 4 Metrics — Progressive Exposure, Funnel & Stress Diagnostics):** Shared regime vocabulary mapping, `--risk-scaling dynamic` with daily MTM HWM throttling, `filter_funnel` + `OVER_FILTERED_LOW_N` in evaluator & `pass_report.py`, SQN/Sharpe/Sortino/Calmar/Ulcer Index, and deterministic block-bootstrap Monte Carlo. Pulling Slice 4 metrics into PR 2 ensures every PR 3 strategy experiment is judged with full risk-adjusted & funnel diagnostics immediately.
3. **PR 3 (Slice 3 + `reconcile-paper` — Strategy Refinements & Execution Audit):** `vcp_stage2_vol`, `--require-top-sector-pct`, `--breakeven-at-r`, staged investable lifecycle experiment, `portfolio reconcile-paper`, and full 2023–2026 `nse-bhavcopy` IS/OOS A/B benchmark (`25/35/50 bps` sensitivity).

---

## 7. Changelog & Disposition Rationale (2026-12-11 PRD Audit)

This section documents every removal, modification, and addition made during the 2026-12-11 code + governance audit against `main` (`0fcc052`):

| Disposition | Item | Why (Codebase / Rule / ROI Rationale) |
|---|---|---|
| **REMOVED** | `I4` (Post-loss cooldown gate) | **Prioritisation decision (unproven either way):** plausible momentum argument (stop-outs may cluster before recovery thrusts and a freeze could starve early leaders), but never A/B-tested in this project; removed to keep scope on evidenced leaks, re-openable only as a gated experiment. |
| **REMOVED** | `I3` (Calendar day/week/month P&L halt buckets) | **Wrong horizon:** Built for intraday crypto bots, not 10–40D delivery swings. Slice 2 daily MTM HWM drawdown throttling protects capital without arbitrary calendar lockouts. |
| **REMOVED** | `I11` (Process-pool grid search), `I9`/`I10`/`I16` (InputRegistry / Builder / Async Runner / Registry refactors) | **Bloat + curve-fitting risk:** Parallel grid search encourages in-sample p-hacking (violating §2.2 & `mandatory-agent-instructions.md`); `walkforward_eval.py` already runs in seconds, and framework refactors churn runtime manifests for zero edge. |
| **REMOVED** | `I1`/`I2` class-hierarchy rewrite + `I6` bespoke tax-waterfall calculator | **Unnecessary complexity:** `portfolio_risk.py` (`316` lines) is already modular (`RiskRejection`); extending it directly + adding one sizing helper avoids boilerplate. NSE delivery charges (`~20–25 bps`) are already well modeled by `--cost-bps` + `--slippage-bps` (`25/35/50 bps` sensitivity). |
| **REMOVED / QUARANTINED** | `References/` 8-repo walkthrough, crypto/F&O lists, and external-repo file paths (`§7.1–§7.8` essay) | **Rule compliance (`mandatory-agent-instructions.md` § Independent research logic):** Prohibits consulting/adapting external trading repos or SMC references. Kept only clean first-principles project specs and concise permanent non-goals (§2.2, §4). |
| **MODIFIED** | Updated `Base Revision` (`eb27e3a` → `0fcc052`), added `PR #503` + `nse-bhavcopy` cutover (`16:45`/`17:30 IST`), replaced IID-only MC with block bootstrap, fixed Stage 2 history boundary & MTM HWM | Aligns PRD with live cutover (`nse-bhavcopy` is now live default and `membership.py` is already merged), prevents closed-equity HWM lag, and prevents silent `< 252` bar bypasses. |
| **MODIFIED** | GTT matching spec (`symbol_token` + `-EQ` strip), `GttRecord` type safety (`OCO`/`SINGLE`/`TARGET_LIMIT_ONLY`), `t1_quantity`, offline `--portfolio-heat-json` handoff | Prevents false `UNPROTECTED_NO_GTT` on Angel One `-EQ` symbols (since `GttRecord` has no `isin`) and keeps research passes 100% isolated from broker network outages. |
| **ADDED** | **`ADV20` liquidity participation cap** (`<= 1%` of 20D median turnover) in Slice 1/2 sizing | Prevents unrealistic share sizing on thinner mid-caps as account equity scales (`₹10L -> ₹1Cr+`). |
| **ADDED** | **Pre-market holding event-notice guard** (`HELD_EVENT_NOTICE_ALERT`), **capture freshness check** (`STALE_MARKET_EVIDENCE`), and **Desktop/MCP/Manifest parity gate** (`desktop/crates/swing-desktop`) | Protects currently held delivery stocks before `09:15 IST`, warns on stale captures, and keeps Rust desktop + MCP + `runtime_identity_manifest.py` green in CI. |
