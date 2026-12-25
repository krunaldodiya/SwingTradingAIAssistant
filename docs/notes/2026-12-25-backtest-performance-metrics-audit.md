# Backtest performance metrics and alpha/beta audit

25 December 2026 IST · Companion to [backtest simulator metrics PRD](../prd/2026-12-25-backtest-simulator-metrics-and-benchmark-analytics.md) and tracking issue [#592](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/592).

This note records why the backtesting simulator needs a canonical performance metrics layer, what it already reports, what is missing or inconsistently named, and plain-language definitions for the ratios requested by the owner on 25 December 2026. It is an audit and contract reference; it changes no strategy, baseline, data or report artifact.

## Plain-language definitions

### Alpha and beta

A common market-model/CAPM regression for a strategy's daily returns is:

`strategy_excess_t = alpha_daily + beta * benchmark_excess_t + error_t`

where `strategy_excess_t` is the strategy daily return minus the daily risk-free return and `benchmark_excess_t` is the benchmark daily return minus the same risk-free return.

- **Beta (`β`)** measures how much the strategy moves with the market. `β = 1` means it has historically moved roughly one-for-one with the benchmark; `β = 1.2` means market moves were amplified by about 20%; `β = 0.5` means roughly half the market sensitivity; `β = 0` means no linear market co-movement in the sample; a negative beta is a market hedge in that sample. Beta measures **systematic/market risk only**, not total risk: a strategy can have low beta and still suffer a large drawdown from stock-specific, sector, liquidity, timing or gap risk. A long-only strategy that holds cash part of the time will generally show lower beta partly because it is less exposed, not necessarily because it has stock-selection skill.
- **Alpha (`α`)** is the average return left over after adjusting for the beta exposure in the sample. A positive daily intercept means the strategy earned more than its market sensitivity alone would explain; a negative intercept means it lagged what its beta would imply. Annualized alpha is usually reported from the daily intercept (`alpha_daily × 252 × 100` for arithmetic annualization, with the convention stated). Alpha is not proof of skill by itself: it must be measured after realistic costs, compared with the right benchmark and total-return basis, checked for statistical uncertainty (standard error/t-statistic or confidence interval), tested out-of-sample, and interpreted with multiple-testing context. Short samples, changing exposure, survivorship/look-ahead issues, unmodeled dividends or a cheap benchmark can make alpha look large or small. If beta is about 1 and alpha is about 0, the strategy is close to market exposure rather than a distinct edge.
- **R²** reports how much of the strategy's daily return variation is explained by the benchmark; **tracking error** is the volatility of active returns (strategy minus benchmark); **information ratio** divides annualized active return by tracking error; **up/down capture** compares average strategy returns with benchmark returns on benchmark up/down days. An **exposure-matched passive** benchmark blends benchmark return and cash at the strategy's average exposure only as a labelled static diagnostic; real timing claims still need matched passive/equal-weight controls and seeded random-entry twins.
- **Observation-window caveat.** The benchmark series supplies closes `B_1..B_N` on evaluated session dates with no prior close `B_0`. Benchmark-relative returns, regression, tracking error and capture therefore use the common close-to-close span `B_1..B_N`/`NAV_1..NAV_N` (`N-1` paired returns), not `NAV_0..NAV_N`; the PRD defines those matched fields separately from the canonical full-account return.
- **Our benchmark caveat.** The locally retained, gitignored `research/rotation_challenger/official_nifty500_tri.json` (not committed; absent from a clean checkout) is validated by `official_nifty500_total_return`. Its 12 annual responses cover 2015-01-01..2026-12-14, 2,961 unique dates including the unadmitted 2020-07-13 and the 2024-03-02 special session; the loader requires exact evaluated-session coverage plus `allowed_extra={2020-07-13}` for the 2,960-session frozen baseline or `allowed_extra=frozenset()` for the restored 2,961-session grid, and has no special-session supplement. The TRI includes cash dividends; a price-only simulation that excludes cash dividends is at a conservative disadvantage against it. Reports must state both bases. No retained verified Nifty 200 total-return index was found in the audit, so Nifty 200 alpha/beta must be unavailable rather than approximated. Phase 2.8 benchmark backfill remains a separate evidence task.

### Requested performance measures

| Measure | Definition in the planned contract | What it helps answer | Main pitfalls |
|---|---|---|---|
| Starting / ending capital | Marked NAV at start and after final evaluated session close, after modeled costs | How much capital was committed and what it became | Comparing accounts with different starting capital; ignoring open positions |
| Total return | `ending / starting - 1` on the canonical account path, after the cost arm identified in provenance (or gross-before-cost only on a labelled gross arm) | Net growth over the selected window | Window/start-date sensitivity; partial years; cost-arm mixing |
| CAGR | `100 × ((ending / starting)^(365.25 / inclusive calendar days) − 1)` for the account; matched close-to-close benchmark span uses `(last−first).days` elapsed days and the same `100 × (...)` percentage scaling | Equivalent annual growth rate | Not a forecast; sensitive to endpoints; partial periods must be marked; differs from 252-session annualization; matched benchmark span differs from `NAV_0` account span |
| Maximum drawdown | Most negative peak-to-trough return on the daily marked-to-market NAV path, including starting capital as initial peak; `max_drawdown_inr = NAV_trough − NAV_peak`; peak at initial capital is represented by first session date plus `drawdown_peak_is_initial_capital=true`; zero-drawdown NAV has `0.0` depth, empty episodes and null dates/durations with `NO_DRAWDOWN` | Worst losing stretch from a prior high | Closed-trade-only drawdown understates risk; needs peak/trough/recovery dates; unrecovered recovery durations are null; sign convention must be explicit; legacy positive-magnitude fields stay unchanged |
| Trades | Closed round-trip episodes from first purchase to final sale, with partial exits inside one trade; open positions reported separately | How much evidence and turnover exists | Mixing fills/signals with trades; hiding open positions; inconsistent simultaneous-exit ordering |
| Win rate | `100 × winning closed trades / closed trades`, with breakeven trades in the denominator | How often closed trades finish positive | Ignores payoff size; sensitive to breakeven and tie rules; not a quality verdict alone |
| Average winning / losing trade | Mean net P&L (INR) of winning and losing trades; median and R versions are useful robust companions | Typical outcome size on each side | Outliers; currency sizing changes over time; use payoff ratio and R together |
| Profit factor | `sum(positive net trade P&L) / abs(sum(negative net trade P&L))`; no trades → null `NO_TRADES`; all losses/no wins → `0.0`; wins/no losses → null `NO_LOSSES`; all breakeven → null `NO_WINS_OR_LOSSES` | Gross profits per unit of gross losses | Unstable with few losses; no sentinel `INF`/`999`; ignores path/risk |
| Expectancy per trade | Mean net P&L over all closed trades (`win_rate × avg_win + loss_rate × avg_loss`); R expectancy is mean net R | Expected net P&L per trade in the sample | Variable sizing and non-normal tail outcomes; report population and costs |
| Sharpe ratio | `sqrt(252) × mean(daily excess return) / sample_stdev(daily excess return)`; `rf_daily = (1 + rf_annual_pct/100)^(1/252) - 1`; v1 supports scalar RF with `ZERO_RATE` or `CONFIGURED_ASSUMPTION` basis | Return per unit of total volatility | Penalizes upside volatility; assumes risk-free/liquidity/time horizons; short sample; auto-correlated returns; hidden or unsourced risk-free assumptions |
| Sortino ratio | `sqrt(252) × mean(daily excess return) / sqrt(mean(min(0, daily excess)^2))` over all sessions (root mean square, not centered clipped std) | Return per unit of downside volatility | Downside formulas vary across vendors; still sample-sensitive; threshold/MAR must be stated |
| Calmar ratio | `CAGR / abs(maximum drawdown)` on the same window | Annual growth per unit of worst drawdown | Not the same as net R / max DD in R; endpoint-window sensitivity; small denominator can inflate it |
| Largest losing trade | Minimum net P&L of a closed trade (INR; R when defined) | Tail loss from a single trade | Position sizing and overlapping trades; realized loss can be larger than planned stop due to gaps |
| Longest losing streak | Longest run of consecutive net-losing closed trades, deterministic exit/entry/symbol ordering; breakeven/win ends it; daily/monthly losing streaks reported separately | Psychological and operational drawdown duration | Overlapping positions make sequence ordering a convention; depends on holding period and trade count |
| Time in market | Share of evaluated session closes with any marked invested value > 0 | How often capital was exposed | Different from average exposure percentage; zero-exposure sessions must stay in the denominator |
| Average exposure / idle cash | Mean, median, min, max of marked invested value / NAV across all evaluated sessions | How much capital was typically deployed | Exposure at close, not intraday; reserved cash excluded; cash drag |
| Volatility / Ulcer / worst day/month / CVaR | Standard deviation of session returns, RMS drawdown, worst period returns, average worst 5% day | Tail and path context | Thin samples; daily data does not capture intraday gap risk |
| Annualized alpha, beta, R², tracking error, information ratio, up/down capture | Regression and active-return diagnostics against a verified session-aligned benchmark | How much return and risk came from market exposure vs residual strategy behavior | Benchmark mismatch, cash/dividend basis, short sample, multiple testing, changing beta; not a promotion verdict |

## Current-code audit (read-only, before implementation)

Repository files below are on `main` at `e98ca109831a33d44b9995e7a5152e0f461f1381`, except `research/rotation_challenger/official_nifty500_tri.json`, which is a locally retained, gitignored input (not committed; absent from a clean checkout).

### 1. Rotation allocation research

Files: `research/rotation_challenger/rotation_allocations.py`, `research/rotation_challenger/rotation_allocations_report.py`.

Already present in `performance_analysis` and account/report outputs:

- Starting/ending capital, total net profit, cumulative return, calendar-day CAGR (`(100 * (ratio^(365.25 / inclusive calendar days) - 1))`), max drawdown as a positive percentage magnitude, drawdown peak/trough/recovery dates and session durations, top three drawdown episodes.
- Win rate (wins / all closed trades), closed wins/losses, average winning/losing trade INR, reward-to-risk ratio (average win / absolute average loss), profit factor (null when no losses), expectancy per trade INR.
- Daily mean/stdev returns, annualized volatility (`sqrt(252)` × sample stdev), Sharpe `rf=0` (sample stdev), Sortino `rf=0` (root-mean-square downside deviation `sqrt(mean(min(0, r)^2))`), Calmar (`net CAGR / max drawdown magnitude`).
- Maximum consecutive losing trades, losing days and losing months; rolling 1/3/5-year return summaries; annual return statistics; performance excluding 2021; 7.5% FD comparison; detailed utilization bands, idle cash, exposure, holdings and costs in sibling fields and JSON.

Gaps/observations:

- Missing largest winning/losing trade, median trade P&L, explicit `time_in_market_pct`/sessions-with-exposure (mean/median exposure and 75–90/90–95/95–100% band shares exist instead), benchmark alpha/beta/relative-risk fields and explicit statistical uncertainty.
- Drawdown sign is positive magnitude in legacy `performance.max_drawdown_pct`, while walk-forward uses a negative sign; the new contract keeps legacy fields unchanged and adds a separate explicit signed canonical value.
- Risk-adjusted ratios use `rf=0` with the assumption in a definition note; no sourced risk-free series is attached.
- Report CSV/HTML exposes a subset of fields; largest win/loss, time-in-market and benchmark analytics are absent from the summary table.

### 2. Walk-forward evaluation

File: `src/swing_trading_ai_assistant/historical_evaluation/walkforward_eval.py`.

Already present:

- `summarize_trades`: trade count, wins/losses, win rate, average gross/net R, total net R, profit factor, `max_drawdown_r`, expectancy R, payoff ratio, SQN and a field named `calmar`. These strategy summaries contain only R aggregates by split/regime and no account ledger or trade list afterward, so the contract needs a separate `STRATEGY_TRADES_ONLY` scope for them.
- `simulate_portfolio`: `capital_inr`, `final_equity_inr`, `net_pnl_inr`, compounded return, closed-equity max drawdown (percent and INR), profit factor, expectancy R/INR, released trades, payoff, SQN, filter funnel, risk rejections, and seeded block-bootstrap Monte Carlo drawdown block when requested.
- `_curve_metrics` (populated only when `mtm_mode` is true, i.e. dynamic risk scaling with supplied closes and sessions): daily return Sharpe/Sortino/Calmar/CAGR/Ulcer index/max drawdown/average capital deployed, with `rf_annual_pct` default `6.5`, population standard deviation and 252-session CAGR.

Gaps/observations:

- `summarize_trades["calmar"]` is `net R / max drawdown in R`, not annualized portfolio CAGR / max drawdown. The name is misleading and must not feed a canonical Calmar field.
- Fixed-risk runs do not build a daily marked-to-market account series (`mtm_mode` is false), so there is no daily equity curve, MTM drawdown/recovery or exposure time series for the canonical metrics; top-level drawdown is closed-equity-only.
- `_mtm_value` falls back to entry price when a close lookup is missing. That legacy behavior must not silently fill canonical mark-to-market metrics.
- Risk-free default `6.5%` is embedded in the function signature without a source/basis label; `_curve_metrics` uses population standard deviation, unlike rotation's sample standard deviation. CAGR uses session count / 252, unlike rotation's calendar-day / 365.25. Sortino uses `statistics.pstdev([min(0.0, x) for x in excess])`, the centered population standard deviation of clipped excess returns — materially different from rotation's root-mean-square downside deviation.
- Missing from summary: largest winning/losing trade, average winning/losing trade in INR, losing trade streaks, sessions-with-exposure/time-in-market, drawdown recovery dates/durations in the MTM block, benchmark alpha/beta/relative fields.
- The compact text report renders only a small subset of columns plus SQN and Sharpe lines; full fields live in JSON.

### 3. Profile backtest and `research-profiles`

Files: `research/rotation_challenger/profile_backtest.py`, `src/swing_trading_ai_assistant/historical_evaluation/research_profiles.py`, `research/rotation_challenger/selective_universe_comparison.py`.

- `_metrics` in `profile_backtest.py` emits only start/end strings, sessions, starting/ending equity, cumulative return, CAGR, max drawdown, fill count and fees; this minimal shape covers the synthetic fixture/rotating-adapter path.
- Historical `rank-first-daily`, `selective-sizing-pooled` and the legacy `selective-sizing` profile (engine profile `selective-sizing-rotating`) route through `run_daily_universe_comparison` and return the richer `selective_universe_comparison._account_metrics` fields (net CAGR, win rate, drawdown/recovery, closed trades, profit factor, exposure, fees/turnover, monthly/annual returns, return quality, utilization). Historical walk-forward profiles return the full walk-forward report.
- Those richer paths still lack several owner-requested measures (canonical daily Sharpe/Sortino/Calmar, average/median trade P&L, expectancy, largest trades, trade losing streaks, time-in-market percentage, benchmark alpha/beta) and do not expose one consistent contract with the minimal fixture path. The dashboard PRD correctly requires measures to be added to the engine before the browser consumes them.

### 4. Other research surfaces and benchmark evidence

- `research/rotation_challenger/portfolio_research.py` has a validated official Nifty 500 total-return loader (`official_nifty500_total_return`) and rolling benchmark-excess helpers used by selected studies, but these are not standard replay outputs. The locally retained, gitignored `research/rotation_challenger/official_nifty500_tri.json` (not committed; absent from a clean checkout) contains official Nifty 500 total-return responses for 2015–2026 with provenance and SHA-256 checks in the loader. The loader's default `allowed_extra={2020-07-13}` accommodates the frozen 2,960-session baseline; the restored 2,961-session grid uses `allowed_extra=frozenset()`. The TRI file itself has no special-session supplement and includes the 2024-03-02 special session.
- Older report helpers (for example `delivery_year_reports.py`, `rotation.py`) compute smaller metric subsets and are not unified. This milestone need not rewrite frozen historical studies, but the supported replay/report surfaces must expose the canonical contract.
- No retained verified Nifty 200 total-return series was found in the audit. Nifty 200 benchmark analytics must show unavailable with a reason until benchmark backfill under Phase 2.8 produces verified evidence. Never apply Nifty 500 TRI to a Nifty 200 account without an explicit labelled substitution (which this PRD does not authorize).
- The total-return benchmark includes cash dividends while current price-only replays omit them. Reports must disclose basis and note the conservative direction of comparison; no fabricated dividend adjustment. Benchmark comparison uses the common close-to-close span `B_1..B_N`/`NAV_1..NAV_N` (`N-1` paired returns) because no verified `B_0` exists.

## Recommended implementation sequence

1. **Pure metrics module and tests-first contract**: implement `backtest-performance@v1` over explicit daily account rows + closed trades + optional benchmark/risk-free inputs; prove formulas, edge cases, null/status semantics and deterministic output with synthetic tests before wiring.
2. **Walk-forward first**: add the reporting-only fixed-risk daily marked series and canonical contract for portfolio and `STRATEGY_TRADES_ONLY` summaries; verify ordered trades, fills, NAV hashes and legacy metrics are unchanged; keep legacy `calmar` compatibility but stop presenting it as Calmar.
3. **Rotation integration and report surfaces**: add missing trade/extreme/time-in-market fields and canonical benchmark fields to account JSON and CSV/Markdown/HTML, using existing daily/trip ledgers and preserving legacy positive-magnitude display keys.
4. **Profile backtest/`research-profiles`**: add the contract and contract-level tests to fixture, historical rotation and walk-forward outputs; document scope differences and report schema.
5. **Real read-only verification and documentation**: deterministic sanitized run on the frozen 2015–2026 evidence; record digests, counts, formulas, limitations and benchmark coverage; update the workflow doc, PRD record and persistent findings ledger.
6. **Later extensions (separately scoped)**: per-session verified risk-free series, seeded block-bootstrap confidence intervals, probabilistic/deflated Sharpe only with recorded trial counts, additional ratios such as Omega/Martin/UPI, and dashboard consumption in Phase 7E. These must not delay the core contract or justify strategy promotion.

## Guardrails

- Metrics, labels and reports only; no entry/exit/sizing/execution/strategy/policy/baseline change.
- Never zero-fill missing values, use sentinel numbers, fabricate risk-free/benchmark data or silently mix total-return and price-only comparisons.
- Do not rewrite frozen artifacts; add fields and regenerate new reports deterministically.
- Any use of metrics to support a timing/breakout claim still requires seeded random-entry twins, exposure-matched passive/equal-weight benchmarks and multiple-testing context; metrics reporting alone is not strategy validation.
