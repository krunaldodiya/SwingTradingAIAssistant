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
- `research/rotation_challenger/profile_backtest.py` and `src/swing_trading_ai_assistant/historical_evaluation/research_profiles.py`, the CLI path used for fresh profile reports, return only a minimal metrics set: dates, sessions, start/end equity, cumulative return, CAGR, maximum drawdown, fills and fees.

The audit found these concrete gaps and inconsistencies:

1. **No canonical contract.** Rotation allocations, walk-forward and profile-backtest outputs use different field names, sign conventions, annualization conventions and precision rules.
2. **The reported metric set is incomplete on some surfaces.** The profile-backtest CLI has almost none of the requested trading or risk-adjusted metrics. Walk-forward lacks daily marked-to-market reporting for fixed-risk runs, drawdown recovery dates/durations, largest winning/losing trade, losing trade streaks in closed-trade order and explicit time-in-market fields. Rotation lacks largest winning/losing trade, sessions-with-exposure/time-in-market percentage, benchmark alpha/beta and explicit statistical uncertainty.
3. **Conventions differ.** Rotation uses calendar-day CAGR (`365.25`/inclusive calendar days), sample standard deviation for Sharpe and `rf=0`; walk-forward uses session-count CAGR (`252` sessions/year), population standard deviation and a hidden/default `rf_annual_pct=6.5`. Sortino uses downside deviation over all days in one implementation and a related but differently labelled calculation in the other.
4. **Trade-level Calmar is misnamed.** In `walkforward_eval.summarize_trades`, `calmar` is `total net R / max drawdown in R`, not annualized portfolio CAGR divided by maximum drawdown.
5. **Mark-to-market and realized-only risk can be confused.** Walk-forward's top-level drawdown is on equity released at closed trades; its mark-to-market block is only populated on the dynamic-risk path. Fixed-risk reports have no daily equity curve for drawdown/alpha/beta analysis. The reporting series must never substitute entry price for a missing verified close silently.
6. **Breakeven, zero-loss and missing-value edge cases are not uniform.** Some paths return `null`, some could label `INF` or `999`, and win-rate denominators need an explicit breakeven rule.
7. **Benchmark analytics are absent from standard reports.** Retained official Nifty 500 total-return index evidence exists and is validated on exact scored sessions by `official_nifty500_total_return`; standard replay reports do not expose alpha, beta, tracking error, information ratio or capture. No comparable verified Nifty 200 total-return dataset is retained, so Nifty 200 benchmark analytics must remain explicitly unavailable until Phase 2.8 evidence exists.
8. **The web dashboard needs engine-first metrics.** Its PRD requires net return, CAGR, win rate, trade counts, profit factor, streaks, drawdown, recovery time, fees, turnover, invested capital, benchmark returns, equity/drawdown charts and monthly/annual returns with partial periods marked. It explicitly says missing measures belong in the engine first.

## Scope and non-goals

In scope:

- A reusable engine metrics module implementing `backtest-performance@v1` from an explicit daily account series and closed-round-trip ledger, with synthetic unit tests written first.
- Additive integration into:
  - `walkforward_eval` simulation/report output, including a reporting-only daily mark-to-market series for fixed-risk runs when verified daily closes and all evaluation sessions are available, and canonical metrics for both strategy-level and portfolio-level reports;
  - rotation allocation account/performance analysis and its JSON/CSV/Markdown/HTML report outputs, preserving existing keys and artifacts;
  - the profile-backtest adapter and `research-profiles` report payload/CLI output for historical and synthetic-fixture modes (fixtures remain clearly labelled synthetic and non-evidence);
  - a sanitized read-only verification summary for the frozen 2015–2026 baseline under this contract, without changing baseline hashes or strategy results.
- Verified benchmark-relative fields using only a validated benchmark series aligned to the exact evaluated sessions and same currency/basis disclosure. The retained official Nifty 500 total-return dataset may be used where coverage is proven; Nifty 200 and uncovered windows remain unavailable.
- Documentation of formulas, conventions, unavailable statuses, compatibility and verification in this PRD, the audit note and `docs/workflows/research-profiles.md`.

Out of scope / unchanged:

- No changes to strategy definitions, signals, ranking, selection, sizing, portfolio risk rules, execution, costs/fees, universe/membership, calendars, benchmark acquisition, baseline artifacts, policies or promotion gates.
- No retroactive rewrite of existing committed JSON/CSV/Markdown/HTML evidence. Existing legacy keys and values remain available; the new contract is additive. Re-running an unchanged existing report must preserve its trade/fill/NAV hashes and legacy metric values.
- No live/paper/broker/order/GTT/credential/private-account mutation or paid provider. No external network is added by metrics calculation.
- No Django/React dashboard implementation (Phase 7E) and no new visual design work.
- No invented risk-free rate, benchmark series, index constituents or missing marks; no zero-filling of unavailable data.
- No strategy promotion, skill/inference claim or change to `#561` status. This work does not prove the 2010–2026 extension or unlock a backtest beyond current gates.

## Required contract: `backtest-performance@v1`

### 1. General rules and envelope

- Every supported report contains `performance_contract` with:
  - `schema`: exact string `backtest-performance@v1`;
  - `status`: `COMPLETE`, `PARTIAL` or `UNAVAILABLE`;
  - `provenance`: engine/profile/config/version identifiers, requested and effective window, number of evaluated sessions, starting capital, cost/tariff/stress basis, partial-period flag, data/baseline fingerprint, metric-contract version, day-count convention, periodicity, risk-free-rate value and basis, benchmark metadata (or `null`), and explicit legacy-compatibility note;
  - `metrics`: all required scalar or documented array fields (below), with numeric values or `null`;
  - `unavailable`: map from null field path to one or more machine-readable reasons (for example `NO_TRADES`, `NO_LOSSES`, `NO_VARIANCE`, `INSUFFICIENT_HISTORY`, `MISSING_DAILY_SERIES`, `MISSING_MARK`, `BENCHMARK_UNAVAILABLE`, `BENCHMARK_COVERAGE_MISMATCH`, `RF_UNSPECIFIED`);
  - `series`: daily series metadata and arrays when required data exist, else `null` plus an unavailable reason. Include `basis=CLOSE_MARK_TO_MARKET`, `session_dates` (strictly increasing ISO dates, one per evaluated session), `nav_inr`, `invested_inr`, `cash_inr` and `exposure_pct`. The initial capital is the peak starting point for drawdown and is not a row of the session array. A canonical series is valid only when every held position is marked by a verified close for that session; missing marks make the series/metrics unavailable or explicitly partial, never silently carried at cost or entry price;
  - `research_context`: nullable `protocol_family_id`, `trials_disclosed` and `selection_note` with reasons when unknown, so multiple-testing context can be attached without changing the schema.
- Required metric keys are always present, even when null. Never use `0`, `999`, `INF`, `NaN`, omitted keys or silently skipped periods as a missing-data sentinel. JSON must reject non-finite values and duplicate/invalid inputs.
- Store full precision in JSON; round only at human-readable display. Display `n/a` for null with its reason available.
- All monetary values are INR with `_inr`; percentages use `_pct` and are on a 0–100 scale unless a field explicitly says `_fraction`; returns/R fields state units. Dates are ISO `YYYY-MM-DD`. Deterministic ordering and repeatable output are required.
- The periodicity is session-based with `periods_per_year=252` for return annualization and risk ratios unless a field explicitly states another convention. CAGR uses calendar-day elapsed time (`(last_date - first_date).days + 1`, exponent `365.25 / elapsed_days`); both conventions and the partial-period flag are part of provenance so a consumer cannot confuse them. CAGR for non-positive ending NAV or non-positive starting capital is unavailable, not fabricated.
- Session returns are `R_t = NAV_t / NAV_{t-1} - 1` over evaluated close-to-close rows, with `NAV_0` being starting capital. If a valid daily series is unavailable, daily metrics are null/unavailable; trade-level metrics may still be computed from a valid closed-trade ledger, and the contract records that scope.

### 2. Capital, return and path fields

Required capital/return fields:

- `starting_capital_inr`, `ending_capital_inr`, `net_profit_inr`, `total_return_pct` (net of modeled costs; state cost basis in provenance), `cagr_pct`, `partial_period` (boolean), `evaluation_sessions`, `calendar_days_inclusive`.
- Existing gross-before-cost and fee/turnover values remain in their engine outputs and are linked by provenance; the core contract always identifies whether the reported return is standard-cost, stress-cost or gross, and never mixes cost arms.
- Drawdown/path fields: `max_drawdown_pct` (signed, non-positive, computed on the daily marked-to-market NAV series including starting capital as initial peak), `max_drawdown_inr` (signed), `drawdown_peak_date`, `drawdown_trough_date`, `drawdown_recovery_date` (null if unrecovered), `drawdown_recovered` (boolean), `drawdown_peak_to_trough_sessions`, `drawdown_trough_to_recovery_sessions`, `drawdown_peak_to_recovery_sessions`, and `top_drawdown_episodes` (deterministic top three with depth/dates/durations and unrecovered flags). A closed-equity-only drawdown may remain in legacy fields but must not populate this mark-to-market field; if only closed-equity risk exists, the field is unavailable with its reason.
- Path-risk helpers: `annualized_volatility_pct` (sample standard deviation of session returns × `sqrt(252) × 100`), `ulcer_index_pct` (root mean square of percentage drawdown from running peak), `worst_day_return_pct`, `worst_month_return_pct` and `cvar_95_daily_pct` (mean of worst 5% session returns; deterministic nearest-rank/order convention documented and tested when enough observations exist). These are diagnostics; missing/insufficient history is null with reason.

### 3. Risk-adjusted fields

All three ratios use the same canonical daily series, explicit risk-free basis and fixed 252-period annualization; the full formula is published in the audit/definition note and in generated report legends.

- **Sharpe (`sharpe_ratio`)**: daily risk-free `rf_daily = (1 + rf_annual_pct/100)^(1/252) - 1`; excess return `x_t = R_t - rf_daily`; `sqrt(252) * mean(x) / sample_stdev(x)` (sample denominator `n-1`). Requires at least two valid session returns and positive variance; otherwise null with reason. The `rf_annual_pct` and `rf_basis` (`ZERO_RATE`, `SUPPLIED_VERIFIED_SERIES` or explicit `CONFIGURED_ASSUMPTION`) must be shown; new metrics never hide an unsourced default.
- **Sortino (`sortino_ratio`)**: same `x_t`; downside deviation `sqrt((1/N) * sum(min(0, x_t)^2))` over all `N` sessions; `sqrt(252) * mean(x) / downside_deviation`. Requires positive downside deviation and at least two returns; otherwise null with reason. Target/MAR is the explicit risk-free rate.
- **Calmar (`calmar_ratio`)**: `cagr_pct / abs(max_drawdown_pct)` using the same evaluation window and canonical mark-to-market drawdown. Requires available CAGR and non-zero drawdown. The legacy trade-level `net R / max drawdown in R` value in `walkforward_eval.summarize_trades["calmar"]` is preserved only for compatibility and documented as a misnomer; the contract exposes a properly named trade-level `net_r_to_max_drawdown_r` instead and never labels it Calmar.

### 4. Trade and streak fields

A closed trade is a completed engine round-trip episode from first purchase through final sale, including partial exits within that episode, net of modeled fees/costs. Open positions at window end are reported separately and marked to market; they are not wins/losses. Trade ordering for streaks is deterministic: exit session, then entry session, then symbol, then stable engine trade identifier. Net P&L is classified from the ledger rounded to paisa: `> 0` win, `< 0` loss, `= 0` breakeven. A breakeven trade counts in closed trades and the win-rate denominator and ends both a losing and winning streak.

Required fields:

- `closed_trades`, `winning_trades`, `losing_trades`, `breakeven_trades`, `open_positions`, `fills` (where available), `win_rate_pct = 100 * winning_trades / closed_trades` (null if no closed trades).
- `average_winning_trade_inr`, `average_losing_trade_inr`, `median_winning_trade_inr`, `median_losing_trade_inr`, `payoff_ratio = average_winning_trade_inr / abs(average_losing_trade_inr)` (null if either side has no observations); `average_winning_trade_r`/`average_losing_trade_r` when R is defined.
- `profit_factor = sum(positive_net_pnl) / abs(sum(negative_net_pnl))`, net of costs, breakevens excluded from both sums but included in trade counts. If there are no losing trades and positive profit, value is `null` with reason `NO_LOSSES` (never `INF`/`999`); if no closed trades or no positive/negative denominator as applicable, null with a reason.
- `expectancy_per_trade_inr = mean(net P&L of all closed trades)` including breakeven trades; `expectancy_r` from net R when available. Report the trade population in provenance.
- `largest_winning_trade_inr`, `largest_losing_trade_inr` and `largest_losing_trade_r` when available; values are signed net P&L. Trade-ledger linkage may identify the instrument/exit date, but no private account data is included.
- `longest_losing_streak_trades`, `longest_winning_streak_trades` (strictly negative/positive consecutive closed trades; any non-loss/non-win breaks the respective streak). Also expose `longest_losing_streak_days` and `longest_losing_streak_months` from consecutive negative session/month returns when the corresponding series exists; otherwise null with reason.
- `average_holding_sessions`, `median_holding_sessions` for closed trades when holding dates are available.

### 5. Exposure and time-in-market fields

These require a verified daily holdings/exposure series aligned to evaluated session closes; never approximate them from closed-trade durations.

- `sessions_with_exposure`: number of evaluated session closes with marked invested value strictly greater than zero.
- `time_in_market_pct = 100 * sessions_with_exposure / evaluation_sessions` (null when sessions unavailable).
- `mean_exposure_pct`, `median_exposure_pct`, `minimum_exposure_pct`, `maximum_exposure_pct`, `mean_idle_cash_pct`: invested market value divided by NAV at each session close, averaged or ranked across all evaluated sessions including zero-exposure sessions. Reserved/unfilled cash is not invested value.
- Existing rotation utilization bands, turnover, cost drag and settlement diagnostics remain; the canonical contract states clearly that time-in-market percentage and average exposure percentage are different measures.

### 6. Benchmark-relative fields

Benchmark analytics are optional in the sense that a report may have no verified benchmark, but when unavailable every benchmark field is null with a reason; no proxy is silently substituted.

- Use a benchmark only when a validated resolver proves a matching level for **every** evaluated session and the same start/end dates, currency and comparison basis. The retained official Nifty 500 TRI evidence (`research/rotation_challenger/official_nifty500_tri.json`, validated by `official_nifty500_total_return`) may be used for windows where coverage and the allowed special-session rule are proven. Nifty 200 TRI is not retained as verified evidence; Nifty 200 benchmark fields stay unavailable until benchmark backfill under Phase 2.8 supplies verified evidence.
- Record benchmark identity, source URL/response provenance, digest, basis (`TOTAL_RETURN` or `PRICE_RETURN`), coverage and alignment. Whenever portfolio returns are price-only/excluding cash dividends, state that explicitly: comparison with a total-return index is conservative for omitted cash dividends and is not equivalent to a dividend-inclusive portfolio. Never relabel a price index as TRI or vice versa.
- Required fields when a benchmark is available: `benchmark_total_return_pct`, `benchmark_cagr_pct`, `excess_total_return_pp`, `excess_cagr_pp`; OLS regression of paired daily excess returns with response `y = strategy daily return - rf_daily` and regressor `x = benchmark daily return - rf_daily` (`y = alpha_daily + beta * x + error`) gives `alpha_annualized_pct = alpha_daily * 252 * 100` (labelled arithmetic annualization), `beta` (slope), `alpha_t_stat` (intercept divided by its OLS standard error, labelled when not robust), and `r_squared`; also `tracking_error_annualized_pct` (sample stdev of active daily returns × `sqrt(252) × 100`), `information_ratio` (arithmetic annualized active mean divided by tracking error when positive), `up_capture_pct` and `down_capture_pct` (arithmetic mean strategy return on benchmark-positive/negative days divided by mean benchmark return on those days × 100, requiring minimum observations and non-zero denominator, with sample counts recorded).
- A labelled **static-exposure-matched passive** diagnostic uses the portfolio's mean exposure fraction over the window blended with benchmark total return and the explicit cash/risk-free assumption: `100 * (w * benchmark_total_return + (1 - w) * cash_return)` where `w = mean_exposure_pct / 100`; report its return and `excess_vs_static_exposure_matched_pp`. It is a static diagnostic, not a timing-neutral replication; timing/breakout claims still require seeded random-entry twins and exposure-matched passive/equal-weight controls as already required by the research policy.
- Minimum sample and variance guards apply: with too few paired sessions, zero benchmark variance or non-finite regression inputs, fields are null with explicit reasons, never fabricated. Inferential/uncertainty fields beyond the core regression (for example seeded block-bootstrap confidence intervals, probabilistic/deflated Sharpe) may be delivered as a separately versioned extension and must record the number of strategy trials/selection context in `research_context`; they cannot be inferred from a single backtest.

## Engine and report integration contract

### Walk-forward evaluation (`walkforward_eval`)

- Add canonical contract to strategy trade summaries and portfolio results. Fixed-risk replay must build a reporting-only daily close-marked account series over the requested evaluation sessions (using the retained verified closes and same entry/exit timeline) so drawdown, exposure, time-in-market and benchmark metrics exist; this measurement must not alter entries, exits, position sizing, cash decisions, fills, fees or legacy metric values.
- Dynamic-risk replay continues using its existing mark-to-market throttle path; canonical metrics consume the same verified daily series. If any held session lacks a verified close, the canonical series/metrics are marked unavailable/partial with the missing count and reason; do not silently mark at entry price in the canonical block.
- Legacy fields including `summarize_trades` and `_curve_metrics` keys/values remain; add legacy-convention labels and canonical fields. If no daily close history is available at all, the canonical daily metrics are unavailable while closed-trade metrics remain available.
- The JSON report and compact text report expose the canonical block and key readable metrics; generated documentation lists definitions and missing-data statuses. Existing CLI defaults for legacy fields must not silently change; the risk-free value/basis is printed with canonical ratios.

### Rotation allocation research (`rotation_allocations`, report generator)

- Produce `performance_contract` from existing verified daily rows and closed-trip ledger; add the missing canonical fields (largest win/loss, time in market, median trade statistics, benchmark fields for Nifty 500 wherever exact TRI coverage exists, explicit RF basis).
- Update generated summary CSV, Markdown and HTML tables to include the owner-requested metrics and definitions; render signed drawdowns and n/a explicitly without changing legacy JSON keys. Existing frozen report artifacts are not rewritten.
- Nifty 200 panels report benchmark fields unavailable with reason until verified benchmark evidence exists; never apply Nifty 500 TRI to Nifty 200 as a silent substitute.

### Profile backtest and `research-profiles`

- Historical profile reports and fixture reports expose the canonical contract (fixtures labelled `synthetic=true` and non-evidence, with benchmark unavailable unless explicitly injected synthetic test data).
- Keep existing top-level `metrics` keys for compatibility; add the contract and document the report schema in `docs/workflows/research-profiles.md`. Reject unknown/unsupported options and keep deterministic serialization/sanitization behavior.

### Report usability and compatibility

- All display surfaces show formulas/definitions or link to the metrics note, show risk-free/benchmark/cost basis, mark partial periods, and never present missing as zero. JSON remains the source of truth.
- Public artifacts/report outputs stay sanitized: no absolute/private filesystem paths, credentials, private account data or raw private holdings; modes remain `0644`.
- No changes to locked dependencies, workflows, baseline artifacts or provider/network code. Metrics calculation must be deterministic, linear-time over session/trade rows where practical, and must not introduce a runtime dependency on pandas/numpy.

## Tests-first and acceptance

1. **Tests first**: add synthetic unit tests before production code; retain RED/GREEN logs in private cache.
2. **Metric fixtures**: hand-computed or independently derived fixtures prove every formula and edge case: no trades; all wins; all losses; all breakevens; zero variance; one session/two sessions; flat equity; partial and unrecovered drawdown; drawdown peak at starting capital; simultaneous trade exits; partial exits within one round trip; open positions at window end; missing mark/partial daily series; zero-exposure sessions; missing/short benchmark; zero benchmark variance; benchmark coverage mismatch; risk-free zero/supplied/configured basis; duplicate/unsorted dates; non-finite/NaN/string inputs rejected.
3. **Invariants**: starting/ending capital reconciles with ledger; compounded session returns reconcile with total return (within paisa/precision tolerance); drawdown is non-positive and bounded; win/loss/breakeven counts equal closed trades; profit factor, largest loss and streak fields equal direct ledger calculations; time-in-market/exposure denominator equals evaluation sessions; alpha/beta regression matches independent hand calculation; all nulls carry reasons; no sentinel numbers appear.
4. **Engine integration tests**: walk-forward fixed and dynamic modes preserve ordered trades/fills/NAV hashes and legacy metrics while adding canonical metrics; rotation report JSON/CSV/Markdown/HTML reconcile to the same account ledger and frozen baseline; profile-backtest historical/fixture report includes contract; benchmark unavailable cases stay null. Tests must prove no strategy/execution/sizing changes.
5. **Static/local checks**: focused tests, full `tests/historical_evaluation`, coordinator full `tests/portfolio`, repo-wide `ruff format --check .`, `ruff check --no-cache .`, `vulture src --min-confidence 80` (plus new module), local `pyright` with host Node (0 errors/warnings), `git diff --check`, and file modes `0644`.
6. **Read-only real verification**: after implementation, run the frozen 2015–2026 baseline/profile report and rotation baseline at standard/stress in a bounded read-only check; record deterministic sanitized JSON digest/counts, benchmark coverage and parity of legacy trades/fills/NAV and metrics. Do not write into the data root or rewrite retained artifacts. Documentation and this PRD receive the final verification record.
7. **Documentation**: update `docs/workflows/research-profiles.md` with report contract, formulas, limitations, commands and verification; update the audit note status/lineage; keep the persistent research findings ledger updated at implementation/release.

## Delivery gates

- One implementation PR from `main` after the owning issue is scheduled; this PRD/docs PR is documentation-only and does not modify engine code or run heavy CI/OCI. Do not mix this milestone into the active Phase 2.3b PR.
- Coordinator writes docs/PRD/ledger; a DeepSeek V4.1 `#max` writer implements tests-first code; two fresh independent DeepSeek V4.1 `#max` reviewers (functional/domain and security/privacy/provenance) review the exact clean candidate; batch corrections into one round where needed.
- Draft PR with GitGuardian green; mark ready once after both reviewers `APPROVE`; single hosted Quality CI; merge only with unchanged `main`; verify exact-tree main CI and private OCI verification (code milestone); post closeout and update roadmap/PRD/workflow docs.
- Preserve `#561` OPEN / `In Progress` (no closing keywords near it), keep PR `#577` untouched, and close issue `#592` only with the implementation PR's exact reviewed evidence.
- No promotion, default/scheduled/paper/broker/live change, or unsupported performance claim follows from metrics reporting alone.
