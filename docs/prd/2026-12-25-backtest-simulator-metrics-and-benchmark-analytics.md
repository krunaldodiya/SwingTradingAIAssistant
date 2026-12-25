# Backtest simulator performance metrics and benchmark analytics

25 December 2026 IST · Status: planned (PRD and audit only; no implementation yet)

Governing context: [delivery roadmap](../roadmap.md), [web backtesting dashboard PRD](2026-12-16-web-backtesting-dashboard-prd.md) and [long-horizon swing research PRD](2026-12-15-long-horizon-swing-research-prd.md). Tracking issue: [#592](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/592). Current-code audit and metric definitions: [backtest performance metrics audit](../notes/2026-12-25-backtest-performance-metrics-audit.md).

## Decision and observable outcome

The owner asked for explanatory and diagnostic performance measures in the backtest simulator: starting and ending capital, total return, CAGR, maximum drawdown, trade counts, win rate, average winning and losing trade, profit factor, expectancy per trade, Sharpe, Sortino, Calmar, largest losing trade, longest losing streak, time in market and related measures, plus alpha and beta against the market. The owner also asked to improve the simulator so these measures are reported consistently.

The observable outcome is one engine-owned, versioned, deterministic performance contract, `backtest-performance@v1`, computed from the same account/trade ledgers that produce fills and NAV. Every supported replay/report surface exposes that contract; missing inputs are explicit `UNAVAILABLE`/`null` with a reason. Existing legacy fields and frozen artifacts remain readable, and no entry, exit, ranking, sizing, execution, universe, fee, policy or baseline rule changes.

This is the prerequisite measurement layer for the planned web backtesting dashboard. The browser and Django layers must display engine values; they must not recalculate or substitute metrics.

## Current state and gaps

The repository already has strong but uneven performance reporting:

- `research/rotation_challenger/rotation_allocations.py` computes starting/ending capital, total return, net CAGR, drawdown recovery, win rate, average win/loss, reward-to-risk, profit factor, expectancy per trade, annualized volatility, Sharpe and Sortino (`rf=0`), Calmar, trade/day/month losing streaks, rolling/annual returns and exposure bands.
- `src/swing_trading_ai_assistant/historical_evaluation/walkforward_eval.py` computes R-multiple trade statistics, profit factor, expectancy, payoff ratio, SQN, a closed-equity drawdown and (only in dynamic-risk mode) a daily mark-to-market block with Sharpe, Sortino, Calmar, Ulcer index, CAGR and average deployed capital.
- `research/rotation_challenger/profile_backtest.py`'s `_metrics` function is the minimal fixture/rotating-adapter shape (start/end, sessions, equity, cumulative return, CAGR, maximum drawdown, fills, fees). Historical `rank-first-daily`, `selective-sizing-pooled` and the legacy `selective-sizing` profile (engine profile `selective-sizing-rotating`) call `run_daily_universe_comparison` and receive the richer account metrics in `selective_universe_comparison._account_metrics` (CAGR, win rate, drawdown/recovery, closed trades, profit factor, exposure, fees/turnover, monthly/annual returns); historical walk-forward profiles return the full walk-forward report. Those richer paths still lack several requested measures (canonical daily Sharpe/Sortino/Calmar, average/median trade P&L, expectancy, largest trades, trade losing streaks, time-in-market percentage, benchmark alpha/beta) and use different conventions from `_metrics`.

The audit found these concrete gaps and inconsistencies:

1. **No canonical contract.** Rotation allocations, walk-forward, profile and fixture outputs use different field names, scope, sign conventions, annualization conventions and precision rules.
2. **The reported metric set is incomplete on some surfaces.** The minimal profile/rotation-fixture path has almost none of the requested trading or risk-adjusted metrics. Walk-forward lacks daily marked-to-market reporting for fixed-risk runs, drawdown recovery dates/durations, largest winning/losing trade, losing trade streaks in closed-trade order and explicit time-in-market fields. Rotation lacks largest winning/losing trade, sessions-with-exposure/time-in-market percentage, benchmark alpha/beta and explicit statistical uncertainty.
3. **Conventions differ.** Rotation uses calendar-day CAGR (`365.25`/inclusive calendar days), sample standard deviation for Sharpe and `rf=0`. Walk-forward uses session-count CAGR (`252` sessions/year), population standard deviation and a hidden CLI default `rf_annual_pct=6.5` that is an unsourced configured assumption. For Sortino, rotation uses root-mean-square downside deviation `sqrt(mean(min(0, r)^2))` at `rf=0`; walk-forward uses `statistics.pstdev([min(0, excess)])`, the **centered population standard deviation of clipped excess returns** with default `rf=6.5`. Those are materially different formulas, not merely different labels.
4. **Trade-level Calmar is misnamed.** In `walkforward_eval.summarize_trades`, `calmar` is `total net R / max drawdown in R`, not annualized portfolio CAGR divided by maximum drawdown.
5. **Mark-to-market and realized-only risk can be confused.** Walk-forward's top-level drawdown is on equity released at closed trades; its mark-to-market block is only populated on the dynamic-risk path. Fixed-risk reports have no daily equity curve for drawdown/alpha/beta analysis. The reporting series must never substitute entry price for a missing verified close silently.
6. **Breakeven, zero-loss and missing-value edge cases are not uniform.** Some paths return `null`, some could label `INF` or `999`, and win-rate/profit-factor denominators need explicit rules.
7. **Benchmark analytics are absent from standard reports.** Locally retained, gitignored official Nifty 500 total-return evidence exists (not committed; absent from a clean checkout) and the loader validates exact evaluated-session coverage. Standard replay reports do not expose alpha, beta, tracking error, information ratio or capture. No comparable verified Nifty 200 total-return dataset is retained, so Nifty 200 benchmark analytics must remain explicitly unavailable until Phase 2.8 evidence exists.
8. **The web dashboard needs engine-first metrics.** Its PRD requires net return, CAGR, win rate, trade counts, profit factor, streaks, drawdown, recovery time, fees, turnover, invested capital, benchmark returns, equity/drawdown charts and monthly/annual returns with partial periods marked. It explicitly says missing measures belong in the engine first.

## Scope and non-goals

In scope:

- A reusable engine metrics module implementing `backtest-performance@v1` from an explicit daily account series and closed-round-trip ledger, with synthetic unit tests written first.
- Additive integration into:
  - `walkforward_eval` portfolio simulation/report output, including a reporting-only daily mark-to-market series for fixed-risk runs when verified daily closes and all evaluation sessions are available, and a clearly scoped `STRATEGY_TRADES_ONLY` contract for trade-summary reports that lack an account ledger;
  - rotation allocation account/performance analysis and its JSON/CSV/Markdown/HTML report outputs, preserving existing keys and artifacts;
  - `profile_backtest`/`research-profiles` payloads for historical, fixture and walk-forward paths, with fixtures clearly labelled synthetic and non-evidence;
  - a sanitized read-only verification summary for the frozen 2015–2026 baseline under this contract, without changing baseline hashes or strategy results.
- Verified benchmark-relative fields using only a validated benchmark series aligned to the exact evaluated sessions and same currency/basis disclosure. The locally retained official Nifty 500 total-return dataset may be used where coverage is proven; if absent/uncovered or for Nifty 200, fields remain unavailable.
- Documentation of formulas, conventions, unavailable statuses, compatibility and verification in this PRD, the audit note and `docs/workflows/research-profiles.md`.

Out of scope / unchanged:

- No changes to strategy definitions, signals, ranking, selection, sizing, portfolio risk rules, execution, costs/fees, universe/membership, calendars, benchmark acquisition, baseline artifacts, policies or promotion gates.
- No retroactive rewrite of existing committed JSON/CSV/Markdown/HTML evidence. Existing legacy keys and values remain available; the new contract is additive. Re-running an unchanged existing report must preserve its trade/fill/NAV hashes and legacy metric values.
- No live/paper/broker/order/GTT/credential/private-account mutation or paid provider. No external network is added by metrics calculation.
- No Django/React dashboard implementation (Phase 7E) and no new visual design work.
- No invented risk-free rate, benchmark series, index constituents or missing marks; no zero-filling of unavailable data. Per-session verified risk-free series and inferential/deflated metrics are deferred extensions in v1.
- No strategy promotion, skill/inference claim or change to `#561` status. This work does not prove the 2010–2026 extension or unlock a backtest beyond current gates.

## Required contract: `backtest-performance@v1`

### 1. General rules, envelope and status

Every supported report contains `performance_contract` with:

- `schema`: exact string `backtest-performance@v1`;
- `scope`: `ACCOUNT` (valid daily account series plus trade ledger) or `STRATEGY_TRADES_ONLY` (trade-summary reports without an account ledger; R-based metrics only);
- `status`: `COMPLETE`, `PARTIAL` or `UNAVAILABLE`, derived as follows:
  - `COMPLETE`: the declared scope's valid core inputs exist and every required field is numeric or has a legitimate data-edge reason (`NO_TRADES`, `NO_LOSSES`, `NO_VARIANCE`, etc.). An unavailable optional benchmark has its own `benchmark_relative.status` and does not downgrade the main status;
  - `PARTIAL`: valid trade-ledger metrics exist but a required daily account series for an `ACCOUNT` scope is missing/incomplete (for example missing verified marks). All daily/account-derived fields are null with `MISSING_MARK` or `MISSING_DAILY_SERIES` and the missing count is recorded;
  - `UNAVAILABLE`: no valid core input (no valid account series or trade ledger) exists.
- `provenance`: engine/profile/config/version identifiers, requested and effective window, first/last evaluated dates, number of evaluated sessions, starting capital, cost/tariff/stress arm and whether returns are after that arm or gross-before-cost, partial-period flag, data/baseline fingerprint, metric-contract version, day-count convention, periodicity, risk-free value/basis, benchmark metadata (or null), trade-unit definition and explicit legacy-compatibility note;
- `metrics`: all required scalar or documented array fields (below), with numeric values or `null`; includes first-class `fees_inr` and `turnover_inr` (null with a scope reason when unavailable);
- `unavailable`: map from null field path to one or more machine-readable reasons (for example `NO_TRADES`, `NO_LOSSES`, `NO_WINS_OR_LOSSES`, `NO_VARIANCE`, `ZERO_BENCHMARK_VARIANCE`, `ZERO_RESPONSE_VARIANCE`, `ZERO_RESIDUAL_VARIANCE`, `INSUFFICIENT_HISTORY`, `MISSING_DAILY_SERIES`, `MISSING_MARK`, `SCOPE_TRADES_ONLY`, `BENCHMARK_UNAVAILABLE`, `BENCHMARK_COVERAGE_MISMATCH`, `RF_UNSPECIFIED`);
- `series`: daily account series object when valid, else `null` plus an unavailable reason. Fields: `basis=CLOSE_MARK_TO_MARKET`, `session_dates` (strictly increasing ISO dates, one per evaluated session), `nav_inr` (after each session close), `invested_inr`, `cash_inr`, `exposure_pct`, and `drawdown_pct` (signed non-positive percentage from running peak including starting capital). `starting_capital_inr` is `NAV_0` before the first session and is not a row of the session arrays. A held position with a missing verified close on any session makes the entire series `null` and all daily/account-derived fields null with `MISSING_MARK` plus `missing_mark_session_count` in provenance/unavailable; no partial arrays, cost fallback or entry-price substitution are allowed. Valid trade-ledger metrics remain available and status becomes `PARTIAL`;
- `benchmark_relative`: always present with its own `status` (`AVAILABLE` or `UNAVAILABLE`), metadata and metrics fields below; optional benchmark absence does not downgrade the main status;
- `period_returns`: `monthly_returns` and `annual_returns` arrays (or empty/null with scope reason), each row containing `period`, `start_date`, `end_date`, `sessions`, `return_pct` (compounded within period) and `partial_period`;
- `research_context`: nullable `protocol_family_id`, `trials_disclosed`, `selection_note` with reasons when unknown, so multiple-testing context can be attached without changing the schema.

Additional rules:

- Required metric keys are always present, even when null. Never use `0`, `999`, `INF`, `NaN`, omitted keys or silently skipped periods as missing-data sentinels. JSON must reject non-finite values and duplicate/invalid inputs.
- Store full precision in JSON; round only at human-readable display. Display `n/a` for null with its reason available.
- All monetary values are INR with `_inr`; percentages use `_pct` on a 0–100 scale unless a field explicitly says `_fraction`; returns/R fields state units. Dates are ISO `YYYY-MM-DD`. Deterministic ordering and repeatable output are required.
- The periodicity is session-based with `periods_per_year=252` for daily return/risk annualization unless a field explicitly states another convention. Account CAGR uses calendar-day elapsed time: `elapsed_days = (last_session - first_session).days + 1`, `cagr_pct = 100 * ((NAV_N / NAV_0) ** (365.25 / elapsed_days) - 1)`. Both conventions and the partial-period flag are part of provenance so a consumer cannot confuse them. CAGR for non-positive ending NAV or non-positive starting capital is unavailable, not fabricated.
- `partial_period` is true when the first evaluated session is not January 1 of its calendar year or the last evaluated session is not December 31 of its calendar year (so the frozen window ending 2026-12-14 is partial). Period rows mark the first/last calendar month/year touched by a window boundary as partial for the same boundary reason; missing evidence is handled separately by fail-closed coverage, not by silently shortening the window.
- If a valid daily series is unavailable, daily metrics are null/unavailable; trade-level metrics may still be computed from a valid closed-trade ledger, and the contract records that scope. For `STRATEGY_TRADES_ONLY`, all account/daily/INR/exposure/benchmark fields are null with `SCOPE_TRADES_ONLY` or `NO_ACCOUNT_LEDGER`; R-based trade fields are computed from the strategy's closed R ledger before any summary drops the trade list.
- Session returns are `R_t = NAV_t / NAV_{t-1} - 1` for `t=1..N` over evaluated close-to-close rows, with `NAV_0` being starting capital.

### 2. Capital, return and path fields

Required capital/return fields:

- `starting_capital_inr`, `ending_capital_inr`, `net_profit_inr`, `total_return_pct` (after the cost arm identified in provenance: standard cost, stress cost, or gross-before-cost when that is explicitly the arm), `cagr_pct`, `partial_period`, `evaluation_sessions`, `calendar_days_inclusive`, `fees_inr`, `turnover_inr`.
- Existing gross-before-cost, fee component and turnover values remain in their engine outputs; the core contract identifies the exact cost arm and never mixes arms. `fees_inr`/`turnover_inr` are null with scope reason on `STRATEGY_TRADES_ONLY` or when ledger accounting is unavailable.
- Drawdown/path fields, computed on the daily marked-to-market NAV path including `NAV_0` as the initial peak:
  - `max_drawdown_pct`: signed non-positive value `100 * min_{0<=t<=N}(NAV_t / running_peak_t - 1)`;
  - `max_drawdown_inr`: signed INR difference `NAV_trough - NAV_peak` for that episode (never scaled from starting capital);
  - `drawdown_peak_date`: ISO date of the peak session; if the peak is `NAV_0` before the first session, use `session_dates[0]` and set `drawdown_peak_is_initial_capital=true`, otherwise false;
  - `drawdown_trough_date`: ISO date of the trough session;
  - `drawdown_peak_is_initial_capital`: boolean;
  - `drawdown_recovered`: boolean; `drawdown_recovery_date` is the first later session date where `NAV >= NAV_peak`, else null;
  - `drawdown_peak_to_trough_sessions`: `trough_index - peak_index` using `NAV_0` at index 0 and sessions at indices `1..N`; `drawdown_trough_to_recovery_sessions` and `drawdown_peak_to_recovery_sessions` are null when `drawdown_recovered=false`, otherwise the index differences to the recovery index;
  - `top_drawdown_episodes`: up to three non-overlapping peak-to-recovery episodes with fields `depth_pct` (signed non-positive), `peak_date`, `trough_date`, `recovery_date` (null if unrecovered), `peak_is_initial_capital`, `recovered`, and the three session-duration fields; deterministic ordering is most negative depth first, then earlier peak index, then earlier trough index; unrecovered final episodes are retained when depth > 0.
- When `max_drawdown_pct = 0` (flat or monotonically rising NAV), `max_drawdown_inr = 0.0`, `top_drawdown_episodes = []`, and `drawdown_peak_date`, `drawdown_trough_date`, `drawdown_peak_is_initial_capital`, `drawdown_recovered`, `drawdown_recovery_date`, and the three session-duration fields are `null` with reason `NO_DRAWDOWN`.
- A closed-equity-only drawdown may remain in legacy fields but must not populate these mark-to-market fields; if only closed-equity risk exists, the fields are null with `MISSING_DAILY_SERIES`.
- Path-risk helpers: `annualized_volatility_pct` (sample standard deviation of session returns × `sqrt(252) × 100`), `ulcer_index_pct` (root mean square of percentage drawdown from running peak), `worst_day_return_pct`, `worst_month_return_pct` and `cvar_95_daily_pct` (signed mean of worst 5% session returns using deterministic nearest-rank/order convention, with the minimum observation guard stated in implementation/tests). These are diagnostics; missing/insufficient history is null with reason.

### 3. Risk-adjusted fields

Sharpe and Sortino use the same canonical daily series, explicit risk-free basis and fixed 252-period annualization; Calmar uses the same series' canonical `cagr_pct` (calendar-day convention) and mark-to-market `max_drawdown_pct`. The full formulas are published in the audit/definition note and in generated report legends.

- **Risk-free inputs in v1:** only a scalar `rf_annual_pct` is supported, with `rf_basis` equal to `ZERO_RATE` or `CONFIGURED_ASSUMPTION`. `rf_annual_pct` must be finite and >= -100; if missing/unspecified, all RF-dependent fields (Sharpe, Sortino, OLS alpha/beta/R²/alpha_t_stat, and the static-exposure-matched passive return/excess) are null with `RF_UNSPECIFIED`. The unchanged legacy walk-forward CLI default `6.5` is labelled `CONFIGURED_ASSUMPTION` (provenance note: legacy CLI default, unsourced evidence), never verified series. Per-session verified risk-free series are a future versioned extension.
- **Daily risk-free conversion:** `rf_daily = (1 + rf_annual_pct / 100) ** (1 / 252) - 1`.
- **Sharpe (`sharpe_ratio`)**: `x_t = R_t - rf_daily`; `sqrt(252) * mean(x) / sample_stdev(x)` with sample denominator `n-1`. Requires at least two valid session returns and positive variance; otherwise null with reason. `rf_annual_pct` and `rf_basis` must be shown.
- **Sortino (`sortino_ratio`)**: same `x_t`; downside deviation is exactly `sqrt((1/N) * sum(min(0, x_t)^2))` over all `N` sessions (not a centered standard deviation of clipped returns); `sqrt(252) * mean(x) / downside_deviation`. Requires at least two returns and positive downside deviation; otherwise null with reason (`NO_VARIANCE` or `NO_DOWNSIDE_DEVIATION`). Target/MAR is the explicit risk-free rate.
- **Calmar (`calmar_ratio`)**: `cagr_pct / abs(max_drawdown_pct)` using the same evaluation window and canonical mark-to-market drawdown. Requires available CAGR and non-zero drawdown (null with `NO_DRAWDOWN` when drawdown is zero). The legacy trade-level `net R / max drawdown in R` value in `walkforward_eval.summarize_trades["calmar"]` is preserved only for compatibility and documented as a misnomer; the contract exposes a properly named trade-level `net_r_to_max_drawdown_r` instead and never labels it Calmar.

### 4. Trade and streak fields

A closed trade is a completed engine round-trip episode from first purchase through final sale, including partial exits within that episode, net of modeled fees/costs. Open positions at window end are reported separately and marked to market; they are not wins/losses. Trade ordering for streaks is deterministic: exit session, then entry session, then symbol, then stable engine trade identifier. Net P&L is classified from the ledger rounded to paisa: `> 0` win, `< 0` loss, `= 0` breakeven. R-multiple trade classification uses the stored/rounded net R sign with `> 0` win, `< 0` loss, `= 0` breakeven (explicit precision documented in tests). A breakeven trade counts in closed trades and the win-rate denominator and ends both a losing and winning streak.

Required fields (for `ACCOUNT`; R fields only for `STRATEGY_TRADES_ONLY`, with INR fields null and `SCOPE_TRADES_ONLY`):

- `closed_trades`, `winning_trades`, `losing_trades`, `breakeven_trades`, `open_positions`, `fills` (where available), `win_rate_pct = 100 * winning_trades / closed_trades` (null with `NO_TRADES` if no closed trades).
- `average_winning_trade_inr`, `average_losing_trade_inr`, `median_winning_trade_inr`, `median_losing_trade_inr`, `payoff_ratio = average_winning_trade_inr / abs(average_losing_trade_inr)` (null if either side has no observations); `average_winning_trade_r`/`average_losing_trade_r` when R is defined; `profit_factor_r` when only R ledger is in scope (same edge rules as INR profit factor below).
- `profit_factor = sum(positive_net_pnl) / abs(sum(negative_net_pnl))`, net of costs, breakevens excluded from both sums but included in trade counts. Exhaustive edge rules: no closed trades → `null` (`NO_TRADES`); positive wins and negative losses → ratio; losses present but no wins → `0.0` (legitimate all-loss result); wins present but no losses → `null` (`NO_LOSSES`, never `INF`/`999`); only breakeven trades → `null` (`NO_WINS_OR_LOSSES`).
- `expectancy_per_trade_inr = mean(net P&L of all closed trades)` including breakeven trades; `expectancy_r` from net R when available. Report the trade population in provenance.
- `largest_winning_trade_inr`, `largest_losing_trade_inr` and `largest_losing_trade_r` when available; values are signed net P&L. Trade-ledger linkage may identify the instrument/exit date, but no private account data is included.
- `net_r_to_max_drawdown_r = total_net_r / abs(max_drawdown_r)` for trade-ledger R scope (null if no drawdown); `total_net_r` is the sum of net R and `max_drawdown_r` is the maximum peak-to-trough drawdown of cumulative net R in deterministic closed-trade order.
- `longest_losing_streak_trades`, `longest_winning_streak_trades` (strictly negative/positive consecutive closed trades; any non-loss/non-win breaks the respective streak). Also expose `longest_losing_streak_days` and `longest_losing_streak_months` from consecutive negative session/month returns when the corresponding series exists; otherwise null with reason.
- `average_holding_sessions`, `median_holding_sessions` for closed trades when holding dates are available.

### 5. Exposure and time-in-market fields

These require a verified daily holdings/exposure series aligned to evaluated session closes; never approximate them from closed-trade durations.

- `sessions_with_exposure`: number of evaluated session closes with marked invested value strictly greater than zero.
- `time_in_market_pct = 100 * sessions_with_exposure / evaluation_sessions` (null when sessions unavailable).
- `mean_exposure_pct`, `median_exposure_pct`, `minimum_exposure_pct`, `maximum_exposure_pct`, `mean_idle_cash_pct`: invested market value divided by NAV at each session close, averaged or ranked across all evaluated sessions including zero-exposure sessions. Reserved/unfilled cash is not invested value.
- Existing rotation utilization bands, turnover, cost drag and settlement diagnostics remain; the canonical contract states clearly that time-in-market percentage and average exposure percentage are different measures.

### 6. Benchmark-relative fields

Benchmark analytics are optional in the sense that a report may have no verified benchmark, but when unavailable every benchmark field is null under `benchmark_relative.status=UNAVAILABLE` with a reason; no proxy is silently substituted.

- **Evidence source.** Use a benchmark only when a validated resolver proves a matching level for **every** evaluated session and the same start/end dates, currency and comparison basis. The locally retained official Nifty 500 TRI evidence (`research/rotation_challenger/official_nifty500_tri.json`, validated by `official_nifty500_total_return`) is gitignored and absent from a clean checkout; if not present, benchmark fields are unavailable. The retained file contains 12 annual responses for 2015-01-01..2026-12-14, 2,961 unique dates including 2020-07-13 and the 2024-03-02 special session. The loader requires exact evaluated-session coverage plus `allowed_extra`; default `allowed_extra={2020-07-13}` applies to the 2,960-session frozen baseline that excludes that unadmitted date, while the restored 2,961-session grid passes `allowed_extra=frozenset()`. The TRI loader has no special-session supplement. Nifty 200 TRI is not retained as verified evidence; Nifty 200 benchmark fields stay unavailable until benchmark backfill under Phase 2.8 supplies verified evidence.
- **Basis disclosure.** Record benchmark identity, source URL/response provenance, digest, basis (`TOTAL_RETURN` or `PRICE_RETURN`), coverage and alignment. Whenever portfolio returns are price-only/excluding cash dividends, state that explicitly: comparison with a total-return index is conservative for omitted cash dividends and is not equivalent to a dividend-inclusive portfolio. Never relabel a price index as TRI or vice versa.
- **Observation window alignment.** The benchmark file provides closes `B_1..B_N` on the evaluated session dates but no prior close `B_0` before the first evaluated session. Therefore benchmark-relative comparison uses the common close-to-close span `t=2..N`: paired daily returns are `R_t = NAV_t/NAV_{t-1}-1` and `b_t = B_t/B_{t-1}-1`, with `paired_return_count=N-1`. Define:
  - `benchmark_total_return_pct = 100 * (B_N / B_1 - 1)` and `matched_strategy_total_return_pct = 100 * (NAV_N / NAV_1 - 1)`;
  - `benchmark_elapsed_days = max((last_session - first_session).days, 1)` for the close-to-close span; `benchmark_cagr_pct = matched_strategy_cagr_pct = 100 * ((ending / starting) ** (365.25 / benchmark_elapsed_days) - 1)` using `B_N/B_1` for the benchmark and `NAV_N/NAV_1` for the matched strategy;
  - `excess_total_return_pp = matched_strategy_total_return_pct - benchmark_total_return_pct` and `excess_cagr_pp = matched_strategy_cagr_pct - benchmark_cagr_pct`;
  - canonical account `total_return_pct`/`cagr_pct` retain their `NAV_0`/inclusive-calendar-day definitions and are not conflated with the matched span. Require `B_1..B_N` positive and at least two evaluated sessions; otherwise benchmark fields are unavailable.
- **Regression and active-risk fields.** OLS regression on paired daily excess returns with response `y_t = R_t - rf_daily` and regressor `x_t = b_t - rf_daily` (`y = alpha_daily + beta * x + error`) for `t=2..N`. `alpha_annualized_pct = alpha_daily * 252 * 100` (arithmetic annualization); `beta` is the slope; `alpha_t_stat` is intercept divided by its OLS standard error; `r_squared` is the regression R². Guards: regression fields require at least 30 paired returns (`paired_return_count >= 30`) and positive benchmark variance; otherwise null (`INSUFFICIENT_HISTORY` or `ZERO_BENCHMARK_VARIANCE`). If response variance is zero, `r_squared` is null (`ZERO_RESPONSE_VARIANCE`) while alpha/beta may remain numeric; if residual variance is zero, `alpha_t_stat` is null (`ZERO_RESIDUAL_VARIANCE`) and `r_squared` is `1.0` when response variance is positive. Also report `tracking_error_annualized_pct = sample_stdev(R_t - b_t) * sqrt(252) * 100` and `information_ratio = sqrt(252) * mean(R_t - b_t) / sample_stdev(R_t - b_t)`, both null if fewer than 30 paired returns or active-return variance is zero.
- **Capture ratios.** Use raw benchmark close-to-close returns (`b_t > 0` for up days, `b_t < 0` for down days; zero days excluded) and raw strategy returns `R_t`. `up_capture_pct = 100 * mean(R_t | b_t > 0) / mean(b_t | b_t > 0)` and `down_capture_pct = 100 * mean(R_t | b_t < 0) / mean(b_t | b_t < 0)`; require at least 20 up days and 20 down days with non-zero denominator means, else null with reason. Always include `up_capture_days` and `down_capture_days`.
- **Static-exposure-matched passive diagnostic.** `static_exposure_matched_passive_return_pct = 100 * (w * benchmark_return_fraction + (1 - w) * cash_return_fraction)`, where `w = mean_exposure_pct / 100`, `benchmark_return_fraction = B_N / B_1 - 1`, and `cash_return_fraction = (1 + rf_annual_pct / 100) ** (benchmark_elapsed_days / 365.25) - 1` (zero when `rf_basis=ZERO_RATE`); it is null if RF is unspecified, exposure is unavailable, or the benchmark is unavailable. `excess_vs_static_exposure_matched_pp = matched_strategy_total_return_pct - static_exposure_matched_passive_return_pct`. It is a static diagnostic over the matched span, not a timing-neutral replication; timing/breakout claims still require seeded random-entry twins and exposure-matched passive/equal-weight controls as already required by the research policy.
- **Multiple-testing context.** Inferential/uncertainty fields beyond the core regression (for example seeded block-bootstrap confidence intervals, probabilistic/deflated Sharpe) may be delivered as a separately versioned extension and must record the number of strategy trials/selection context in `research_context`; they cannot be inferred from a single backtest.

## Engine and report integration contract

### Walk-forward evaluation (`walkforward_eval`)

- Add canonical contract to strategy trade summaries (`STRATEGY_TRADES_ONLY`) and portfolio results (`ACCOUNT`). Strategy-summary trade metrics come from the closed R ledger before summaries drop the trade list; account/INR/daily/exposure/benchmark fields are null with the scope reason. Portfolio results expose the full account contract.
- Fixed-risk replay must build a reporting-only daily close-marked account series over the requested evaluation sessions (using the retained verified closes and same entry/exit timeline) so drawdown, exposure, time-in-market and benchmark metrics exist; this measurement must not alter entries, exits, position sizing, cash decisions, fills, fees or legacy metric values.
- Dynamic-risk replay continues using its existing mark-to-market throttle path; canonical metrics consume the same verified daily series. If any held session lacks a verified close, the canonical series and daily metrics are null with `MISSING_MARK` and count (status `PARTIAL`); do not silently mark at entry price in the canonical block.
- Legacy fields including `summarize_trades` and `_curve_metrics` keys/values remain; add legacy-convention labels and canonical fields. If no daily close history is available at all, the canonical daily metrics are unavailable while closed-trade metrics remain available.
- The JSON report and compact text report expose the canonical block and key readable metrics; generated documentation lists definitions and missing-data statuses. Existing CLI defaults for legacy fields must not silently change; the risk-free value/basis is printed with canonical ratios.

### Rotation allocation research (`rotation_allocations`, report generator)

- Produce `performance_contract` from existing verified daily rows and closed-trip ledger; add the missing canonical fields (largest win/loss, time in market, median trade statistics, benchmark fields for Nifty 500 wherever exact TRI coverage exists, explicit RF basis).
- Update generated summary CSV, Markdown and HTML tables to include the owner-requested metrics and definitions; render signed canonical drawdowns explicitly while preserving legacy positive-magnitude `max_drawdown_pct` columns/JSON keys with unchanged meaning, and render n/a explicitly. Existing frozen report artifacts are not rewritten.
- Nifty 200 panels report benchmark fields unavailable with reason until verified benchmark evidence exists; never apply Nifty 500 TRI to Nifty 200 as a silent substitute.

### Profile backtest and `research-profiles`

- Fixture/rotating-adapter reports, historical rotation account reports and walk-forward reports expose the canonical contract in their respective scopes; fixtures are labelled `synthetic=true` and non-evidence, with benchmark unavailable unless explicitly injected synthetic test data. Historical rotation profiles must not lose existing richer metrics when adding the canonical block.
- Keep existing top-level `metrics` keys for compatibility; add the contract and document report schemas and scope differences in `docs/workflows/research-profiles.md`. Reject unknown/unsupported options and keep deterministic serialization/sanitization behavior.

### Report usability and compatibility

- All display surfaces show formulas/definitions or link to the metrics note, show risk-free/benchmark/cost basis, mark partial periods, and never present missing as zero. JSON remains the source of truth. The web dashboard's required engine fields (fees, turnover, invested capital/exposure, benchmark return, equity/drawdown series, monthly/annual returns with partial flags) are first-class contract fields so the dashboard does not recalculate them.
- Public artifacts/report outputs stay sanitized: no absolute/private filesystem paths, credentials, private account data or raw private holdings; modes remain `0644`.
- No changes to locked dependencies, workflows, baseline artifacts or provider/network code. Metrics calculation must be deterministic, linear-time over session/trade rows where practical, and must not introduce a runtime dependency on pandas/numpy.

## Tests-first and acceptance

1. **Tests first**: add synthetic unit tests before production code; retain RED/GREEN logs in private cache.
2. **Metric fixtures**: hand-computed or independently derived fixtures prove every formula and edge case: no trades; all wins; all losses; all breakevens; zero variance; one session/two sessions; flat equity (including regression R²/alpha_t_stat zero-variance guards and `NO_DRAWDOWN` zero-drawdown fields); partial and unrecovered drawdown; drawdown peak at starting capital and peak/trough/recovery index conventions; top-episode ordering and unrecovered durations; simultaneous trade exits; partial exits within one round trip; open positions at window end; missing mark/partial daily series (series null, daily metrics null, trade metrics retained, status PARTIAL); zero-exposure sessions; missing/short benchmark; exact benchmark span alignment with no B_0 and percentage-scale CAGR; fewer-than-30 paired returns; zero benchmark/response/residual variance; fewer-than-20 up/down capture days; missing benchmark file; benchmark coverage mismatch; RF zero/configured/unspecified basis (including RF_UNSPECIFIED nulling regression/static-passive fields) and legacy 6.5 assumption; duplicate/unsorted dates; non-finite/NaN/string inputs rejected; `STRATEGY_TRADES_ONLY` scope fields; `partial_period` boundary cases.
3. **Invariants**: starting/ending capital reconciles with ledger; compounded session returns reconcile with total return (within paisa/precision tolerance); drawdown is non-positive and bounded; `max_drawdown_inr` equals trough-minus-peak NAV; win/loss/breakeven counts equal closed trades; profit-factor rules match the exhaustive cases; largest loss and streak fields equal direct ledger calculations; time-in-market/exposure denominator equals evaluation sessions; alpha/beta/active metrics match independent hand calculations on the exact close-to-close span; all nulls carry reasons; no sentinel numbers appear.
4. **Engine integration tests**: walk-forward fixed and dynamic modes preserve ordered trades/fills/NAV hashes and legacy metrics while adding canonical metrics; strategy summaries produce valid `STRATEGY_TRADES_ONLY` contract; rotation report JSON/CSV/Markdown/HTML reconcile to the same account ledger and frozen baseline; profile historical/fixture reports include the contract with correct scope and legacy fields; benchmark unavailable cases stay null. Tests must prove no strategy/execution/sizing changes.
5. **Static/local checks**: focused tests, full `tests/historical_evaluation`, coordinator full `tests/portfolio`, repo-wide `ruff format --check .`, `ruff check --no-cache .`, `vulture src --min-confidence 80` (plus new module), local `pyright` with host Node and project Python (0 errors/warnings), `git diff --check`, and file modes `0644`.
6. **Read-only real verification**: after implementation, run the frozen 2015–2026 baseline/profile report and rotation baseline at standard/stress in a bounded read-only check; record deterministic sanitized JSON digest/counts, benchmark coverage and parity of legacy trades/fills/NAV and metrics. Do not write into the data root or rewrite retained artifacts. Documentation and this PRD receive the final verification record.
7. **Documentation**: update `docs/workflows/research-profiles.md` with report contract, formulas, limitations, commands and verification; update the audit note status/lineage; keep the persistent research findings ledger updated at implementation/release.

## Delivery gates

- One implementation PR from `main` after the owning issue is scheduled; this PRD/docs PR is documentation-only and does not modify engine code or run heavy CI/OCI. Do not mix this milestone into the active Phase 2.3b PR.
- Coordinator writes docs/PRD/ledger; a DeepSeek V4.1 `#max` writer implements tests-first code; two fresh independent DeepSeek V4.1 `#max` reviewers (functional/domain and security/privacy/provenance) review the exact clean candidate; batch corrections into one round where needed.
- Draft PR with GitGuardian green; mark ready once after both reviewers `APPROVE`; single hosted Quality CI; merge only with unchanged `main`; verify exact-tree main CI and private OCI verification (code milestone); post closeout and update roadmap/PRD/workflow docs.
- Preserve `#561` OPEN / `In Progress` (no closing keywords near it), keep PR `#577` untouched, and close issue `#592` only with the implementation PR's exact reviewed evidence.
- No promotion, default/scheduled/paper/broker/live change, or unsupported performance claim follows from metrics reporting alone.
