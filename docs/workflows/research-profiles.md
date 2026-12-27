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

## Canonical backtest performance contract (`backtest-performance@v1`)

Every supported replay/report surface exposes one additive, engine-owned,
deterministic contract produced by
`src/swing_trading_ai_assistant/historical_evaluation/backtest_performance.py`.
The rotation reporting adapter lives in
`research/rotation_challenger/performance_contract.py`. Existing legacy fields,
frozen artifacts and their positive-magnitude rotation drawdowns remain
unchanged; the contract is additive and never changes entries, exits, signals,
ranking, sizing, execution, universe, fees, calendar, policy, scheduled paper,
broker/order/GTT or ledger behavior.

### Envelope, scope and null semantics

A contract object has `schema = "backtest-performance@v1"`, `scope`, `status`,
`provenance`, `metrics`, `unavailable`, `series`, `benchmark_relative`,
`period_returns` and `research_context`.

- `scope = "ACCOUNT"` means a verified daily account series and closed-trade
  ledger are the declared scope; `STRATEGY_TRADES_ONLY` means only the closed
  R-multiple trade ledger exists (no account/daily/INR/exposure/benchmark
  fields; those are null with `SCOPE_TRADES_ONLY`, while R trade metrics are
  computed before a summary drops its trade list).
- `status` is `COMPLETE` when the declared scope's valid core inputs exist and
  every required field is numeric or has a legitimate data-edge reason (for
  example `NO_TRADES`, `NO_LOSSES`, `NO_VARIANCE`, `NO_DRAWDOWN`). An optional
  unavailable benchmark never downgrades the main status. `PARTIAL` means one
  core input exists (for example a valid trade ledger but missing/incomplete
  daily series, or a valid daily series without a trade ledger) and its missing
  fields are null with `MISSING_MARK`/`MISSING_DAILY_SERIES` or another explicit
  reason. `UNAVAILABLE` means no valid core input exists.
- Every non-numeric field is `null`, never `0`, `999`, `INF`, `NaN`, an omitted
  key or a skipped period. `unavailable` maps the null path (a metric field
  name, `series`, `period_returns.monthly_returns`,
  `period_returns.annual_returns`, or `benchmark_relative.<field>`) to one or
  more machine-readable reasons such as `MISSING_MARK`,
  `MISSING_DAILY_SERIES`, `NON_POSITIVE_NAV`, `SCOPE_TRADES_ONLY`,
  `NO_TRADE_LEDGER`, `NO_TRADES`, `NO_WINS`, `NO_LOSSES`,
  `NO_WINS_OR_LOSSES`, `NO_DRAWDOWN`, `NO_DRAWDOWN_R`, `NO_VARIANCE`,
  `NO_DOWNSIDE_DEVIATION`, `INSUFFICIENT_HISTORY`, `MISSING_HOLDING_DATES`,
  `R_UNAVAILABLE`, `RF_UNSPECIFIED`, `BENCHMARK_UNAVAILABLE`,
  `BENCHMARK_METADATA_INCOMPLETE`, `BENCHMARK_COVERAGE_MISMATCH`,
  `ZERO_BENCHMARK_VARIANCE`, `ZERO_RESPONSE_VARIANCE`,
  `ZERO_RESIDUAL_VARIANCE`, `ZERO_ACTIVE_RETURN_VARIANCE` or
  `ZERO_BENCHMARK_MEAN`. JSON serialization uses `allow_nan=False`; inputs
  with non-finite values, strings where numbers are required, duplicate or
  unsorted session dates, invalid dates, unsupported scopes/options and
  inconsistent RF bases are rejected.
- `provenance` merges caller-supplied engine/profile/configuration/cost-arm/
  returns-basis/fingerprint/window details with canonical fields:
  `metric_contract_version`, `day_count_convention`, `periodicity =
  "SESSION"`, `periods_per_year = 252`, `requested_window`,
  `effective_window`, `starting_capital_inr`, `evaluation_sessions`,
  `first_evaluated_date`, `last_evaluated_date`, `partial_period`,
  `risk_free = {rf_annual_pct, rf_basis, basis}`, `risk_free_note` (explicit
  unsourced/legacy-default note for configured assumptions, null for zero
  rate/unavailable), `benchmark` (metadata when available, else null),
  `benchmark_unavailable_reason`, `trade_unit_definition`,
  `legacy_compatibility`, `missing_mark_session_count` and
  `missing_mark_reason`. Every contract has `data_fingerprint`: adapters with
  source context/NAV/fill digests preserve those digests; otherwise the core
  records deterministic `{basis: CANONICAL_CONTRACT_INPUTS_SHA256, sha256}`
  over canonical validated inputs and supplied provenance context.
- `series` is non-null only for a valid ACCOUNT path: `basis =
  "CLOSE_MARK_TO_MARKET"`, `starting_capital_inr` (NAV_0, not a row),
  strictly increasing `session_dates`, `nav_inr`, `invested_inr`, `cash_inr`,
  `exposure_pct` (invested/NAV at close) and signed non-positive
  `drawdown_pct` from the running peak including NAV_0. `cash_inr` is residual
  `nav_inr - invested_inr` (the core rejects rows differing by more than 0.02
  INR and adapters derive residual cash); negative cash and exposure above 100%
  are preserved without clamping when unconstrained fixed-risk sizing exceeds
  NAV, while invested value must be non-negative on positive-NAV series and a
  non-positive-NAV path (including negative-equity subsequent entries) becomes
  null daily fields with `NON_POSITIVE_NAV`/`PARTIAL`, retaining trade metrics.
  A held position with a missing verified
  close on any evaluated session makes the entire series and all daily-derived
  fields null with `MISSING_MARK` (missing count recorded); there is no partial
  array and no entry-price/previous-close/zero fallback.
- `period_returns.monthly_returns` and `annual_returns` rows contain `period`,
  `start_date`, `end_date`, `sessions`, compounded `return_pct` and
  `partial_period`; the first/last touched calendar month/year is marked
  partial at a non-boundary window edge. Empty arrays carry the availability
  reason in `unavailable`.
- `research_context` exposes nullable `protocol_family_id`, `trials_disclosed`
  and `selection_note` with per-field `reasons` when unknown; trials/selection
  context is required before any multiple-testing/deflated metric extension.

### Metrics and formulas

- **Capital/return:** `starting_capital_inr` is NAV_0 and
  `ending_capital_inr` is NAV_N after the final session close;
  `net_profit_inr = ending - starting`; `total_return_pct = 100 * (ending /
  starting - 1)`; account CAGR is `100 * ((NAV_N / NAV_0) ** (365.25 /
  calendar_days_inclusive) - 1)` where inclusive calendar days are
  `(last_session - first_session).days + 1`. Daily return/risk annualization
  uses 252 sessions/year; both conventions are in provenance. `partial_period`
  is true unless the first session is January 1 and the last session is
  December 31. Starting capital and every session NAV must be positive in a
  valid account path; otherwise daily/account-derived fields are null with
  `NON_POSITIVE_NAV`.
- **Path/drawdown:** session returns are `R_t = NAV_t / NAV_{t-1} - 1` for
  `t = 1..N` with `NAV_0 = starting capital`. `max_drawdown_pct` is the signed
  non-positive minimum `100 * (NAV_t / running_peak_t - 1)`;
  `max_drawdown_inr = NAV_trough - NAV_peak` for the primary episode (most
  negative depth, then earlier peak index, then earlier trough index).
  `drawdown_peak_date` uses `session_dates[0]` and
  `drawdown_peak_is_initial_capital=true` when the peak is NAV_0; peak/trough/
  recovery session durations use path indices with NAV_0 at index 0 and
  sessions at `1..N`; recovery is the first later session with
  `NAV >= NAV_peak`, otherwise the recovery date and durations are null with
  `DRAWDOWN_UNRECOVERED`. `top_drawdown_episodes` retains up to three
  non-overlapping episodes in deterministic depth/peak/trough order, including
  an unrecovered final episode. When maximum drawdown is zero, depth is `0.0`,
  `max_drawdown_inr` is `0.0`, episodes are `[]`, and drawdown detail/Calmar
  fields are null with `NO_DRAWDOWN`.
- **Path diagnostics:** `annualized_volatility_pct` is
  `100 * sqrt(252) * sample_stdev(R_t)`; `ulcer_index_pct` is the root mean
  square of the N session percentage drawdowns from the running peak;
  `worst_day_return_pct` and `worst_month_return_pct` are the minimum session/
  compounded-month returns; `cvar_95_daily_pct` is the signed mean of the
  worst `max(1, ceil(0.05 * N))` session returns and requires at least 20
  session returns (`INSUFFICIENT_HISTORY` otherwise).
- **Risk-adjusted:** the only v1 risk-free input is a finite scalar
  `rf_annual_pct >= -100` with `rf_basis` `ZERO_RATE` (requiring zero) or
  `CONFIGURED_ASSUMPTION`; omitted basis with nonzero rate or a mismatched
  basis is rejected, and `rf_annual_pct = null` makes all RF-dependent fields
  null with `RF_UNSPECIFIED`. `rf_daily = (1 + rf_annual_pct/100) **
  (1/252) - 1`; excess return `x_t = R_t - rf_daily`.
  `sharpe_ratio = sqrt(252) * mean(x) / sample_stdev(x)` (two returns and
  positive variance required; `INSUFFICIENT_HISTORY` or `NO_VARIANCE`).
  `sortino_ratio = sqrt(252) * mean(x) / sqrt(mean(min(0, x)^2))` over all
  sessions (not a centered standard deviation of clipped returns; zero
  downside is `NO_DOWNSIDE_DEVIATION`). `calmar_ratio = cagr_pct /
  abs(max_drawdown_pct)` (zero drawdown is `NO_DRAWDOWN`). The legacy
  walk-forward CLI default `6.5%` is reported as the unsourced configured
  assumption (with an explicit `risk_free_note`), never as verified series;
  strategy and portfolio contracts in one walk-forward report share the run's
  RF value/basis, and rotation uses explicit `0%`/`ZERO_RATE`. Per-session
  verified RF series remain a future extension.
- **Trades:** a closed trade is a completed round-trip episode from first
  purchase through final sale (including partial exits) net of modeled costs;
  open positions are reported separately as `open_positions` and never counted
  as wins/losses. Trade order is exit session, entry session, symbol, then
  stable engine identifier. Net P&L is classified after Decimal
  `ROUND_HALF_EVEN` rounding to paisa and net R after half-even rounding to 4
  decimals; strictly positive is a win, negative a loss, zero breakeven. Breakevens count in `closed_trades`, `win_rate_pct`
  (`100 * winning_trades / closed_trades`) and expectancy, but break both
  streaks and are excluded from both profit-factor sums.
  `average/median/largest` winning/losing values are signed; `payoff_ratio =
  average_win / abs(average_loss)`; `profit_factor = sum(positive P&L) /
  abs(sum(negative P&L))` with exhaustive rules: no trades `null`/`NO_TRADES`;
  wins and losses ratio; losses but no wins `0.0` (all-loss is a legitimate
  zero); wins but no losses `null`/`NO_LOSSES`; only breakevens
  `null`/`NO_WINS_OR_LOSSES`. `expectancy_per_trade_inr` is the mean net P&L
  over all closed trades including breakevens; `expectancy_r` is mean net R.
  R-ledger fields (`average/median/largest`, `profit_factor_r`,
  `payoff_ratio_r`, `total_net_r`, `max_drawdown_r = -max peak-to-trough of
  cumulative net R`, `net_r_to_max_drawdown_r = total_net_r /
  abs(max_drawdown_r)`) are null with `R_UNAVAILABLE` when an ACCOUNT trade
  ledger lacks R multiples; rotation has no R column so those fields are
  unavailable there. `longest_losing/winning_streak_trades` use the primary
  classification sign; `longest_losing_streak_days/months` use consecutive
  negative session/compounded-month returns; `average/median_holding_sessions`
  require holding-session evidence for every closed trade, else
  `MISSING_HOLDING_DATES`.
- **Exposure:** `sessions_with_exposure` counts evaluated session closes with
  marked invested value strictly above zero; `time_in_market_pct = 100 *
  sessions_with_exposure / evaluation_sessions`; `mean/median/minimum/maximum_
  exposure_pct` are invested value / NAV at each session close including
  zero-exposure sessions; `mean_idle_cash_pct` averages cash/NAV over sessions.
  Reserved/unfilled cash is not invested value. Time in market and mean
  exposure are distinct measures.
- **Benchmark-relative:** only a validated benchmark resolver with a fixed
  level on every evaluated session, same dates/currency/basis and metadata
  (`benchmark_id`, `source`, `sha256`, `basis` `TOTAL_RETURN` or
  `PRICE_RETURN`, plus portfolio-basis disclosure) is accepted. The benchmark
  file has `B_1..B_N` on evaluated sessions and no `B_0`; comparisons use the
  common close-to-close span `t = 2..N` (`paired_return_count = N - 1`) with
  `R_t = NAV_t/NAV_{t-1} - 1` and `b_t = B_t/B_{t-1} - 1`. Base fields:
  `benchmark_total_return_pct = 100*(B_N/B_1 - 1)`,
  `matched_strategy_total_return_pct = 100*(NAV_N/NAV_1 - 1)`, matched elapsed
  days `max((last-first).days, 1)`, both CAGRs using `(365.25/elapsed_days)` on
  those close-to-close ratios, and excess total/CAGR in percentage points; the
  canonical account total return/CAGR remain NAV_0/inclusive-day definitions.
  OLS on excess returns `y_t = R_t - rf_daily` versus `x_t = b_t - rf_daily`
  gives `beta` and `alpha_annualized_pct = alpha_daily * 252 * 100`,
  `alpha_t_stat = alpha / SE(alpha)`, `r_squared`; at least 30 paired returns
  and positive benchmark variance are required (`INSUFFICIENT_HISTORY`,
  `ZERO_BENCHMARK_VARIANCE`). Zero response variance makes R² null with
  `ZERO_RESPONSE_VARIANCE` while alpha/beta remain numeric; zero residual
  variance makes alpha t-stat null with `ZERO_RESIDUAL_VARIANCE` and sets
  R² to `1.0` when response variance is positive.
  `tracking_error_annualized_pct = sample_stdev(R-b)*sqrt(252)*100` and
  `information_ratio = sqrt(252)*mean(R-b)/sample_stdev(R-b)` require at least
  30 pairs and positive active variance (`INSUFFICIENT_HISTORY`,
  `ZERO_ACTIVE_RETURN_VARIANCE`). Capture uses raw returns, excludes zero
  benchmark days, and requires at least 20 up and 20 down days plus nonzero
  side means (`INSUFFICIENT_HISTORY`, `ZERO_BENCHMARK_MEAN`):
  `up_capture_pct = 100*mean(R_t|b_t>0)/mean(b_t|b_t>0)` and the down analogue;
  `up_capture_days`/`down_capture_days` are always numeric when benchmark data
  is available. `static_exposure_matched_passive_return_pct = 100 *
  (w*benchmark_return_fraction + (1-w)*cash_return_fraction)` where
  `w = mean_exposure_pct/100`, benchmark fraction `B_N/B_1 - 1`, cash fraction
  `(1+rf_annual_pct/100)**(benchmark_elapsed_days/365.25) - 1`; it is null with
  `RF_UNSPECIFIED` without RF and is a labelled static diagnostic, not a
  timing-neutral replication.
- **Benchmark evidence:** the resolver reads the locally retained, gitignored
  `research/rotation_challenger/official_nifty500_tri.json` (official NSE
  Indices `getTotalReturnIndexString` responses, 12 annual responses, 2,961
  dates for 2015-01-01..2026-12-14 including the 2024-03-02 special session
  and the unadmitted 2020-07-13 session) through
  `portfolio_research.official_nifty500_total_return`, validating exact
  session coverage plus `allowed_extra`. Default `allowed_extra =
  {2020-07-13}` admits the frozen 2,960-session grid; the restored 2,961-session
  grid uses `allowed_extra = frozenset()`. The file is absent from a clean
  checkout, in which case benchmark fields stay null with `BENCHMARK_UNAVAILABLE`.
  Metadata records the relative evidence path, source URL/provenance, SHA-256,
  `basis = TOTAL_RETURN`, `portfolio_basis =
  PRICE_RETURN_EXCLUDING_CASH_DIVIDENDS`, exact coverage and the conservative
  omitted-dividend comparison caveat. Nifty 200 has no verified TRI evidence
  and remains unavailable with `NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE`;
  the Nifty 500 series is never substituted. No network or provider acquisition
  occurs during metrics calculation.

### Report and profile integration

- **Walk-forward (`walkforward_eval`):** every strategy split/regime summary
  (including empty summaries) carries a `STRATEGY_TRADES_ONLY` contract and a
  top-level strategy `performance_contract`; every portfolio result carries an
  `ACCOUNT` contract. Portfolio simulation always passes retained closes and
  evaluation sessions for max-slot/fixed-risk profiles, building a
  reporting-only exact close-marked daily series (cash/invested/exposure/NAV)
  without changing entries, exits, sizing, cash decisions, fills, fees, legacy
  metrics or NAV/fill hashes. Legacy `mtm` remains the existing dynamic-risk
  block and `_curve_metrics` keeps its legacy formulas (now labelled
  `POPULATION_STDEV`/`SCALAR_RF_ANNUAL`/`252_SESSION_CAGR`). Legacy
  `summarize_trades["calmar"]` remains byte/value compatible and is labelled a
  misnomer; canonical `net_r_to_max_drawdown_r` is used instead. A missing
  verified mark in canonical daily series yields `PARTIAL` and `MISSING_MARK`
  while closed-trade metrics remain. Walk-forward portfolio `fills`,
  `fees_inr` and `turnover_inr` are not tracked by that simulator and are null
  with `MISSING_LEDGER_FIELD`; benchmark fields are unavailable unless a
  verified series is supplied; requested-universe unavailable metadata is
  explicit (`NIFTY_200_TOTAL_RETURN`/`NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE`
  for Nifty 200, `NIFTY_500_TOTAL_RETURN`/`BENCHMARK_UNAVAILABLE` for Nifty 500).
  Strategy summaries inherit the run's configured `rf_annual_pct`/basis and
  note so strategy and portfolio rows cannot disagree. The compact table prints
  canonical key metrics, benchmark status, RF value/basis (or `n/a`) and a
  definitions footer; JSON contains the full contract.
- **Rotation allocations and comparison:** `compact_account_metrics` attaches
  `performance_contract` to each account; full-period accounts, independent
  annual resets, gross-before-cost rows and historical comparison accounts
  (`rank-first-daily`, `selective-sizing-pooled`, `selective-sizing-rotating`)
  include it. The report writer adds canonical columns to
  `rotation_allocations_summary.csv` and canonical fields to annual-reset CSV
  rows, renders signed canonical drawdowns, largest win/loss, median/mean trade
  stats, profit factor/expectancy, streak fields, time-in-market/exposure and
  benchmark/alpha/beta rows with explicit `n/a` in Markdown and HTML, and adds
  a canonical definitions section/card. Legacy positive-magnitude
  `max_drawdown_pct` JSON/CSV keys stay unchanged; canonical drawdown is signed
  negative. Dashboard embedded data carries the trimmed contract (metrics,
  benchmark, unavailable, provenance) while the JSON account carries full
  series/period returns. Nifty 500 uses the retained official TRI only on exact
  coverage; Nifty 200 reports benchmark metadata `NIFTY_200_TOTAL_RETURN` with
  availability `UNAVAILABLE` and its explicit
  `NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE` reason.
- **`profile_backtest` and `research-profiles`:** fixture reports expose
  `performance_contract` (scope ACCOUNT) with `synthetic=true`,
  `fixture=true`, `evidence_classification =
  SYNTHETIC_FIXTURE_NOT_HISTORICAL_EVIDENCE` and benchmark `UNAVAILABLE`
  (`BENCHMARK_UNAVAILABLE`), while retaining every legacy `metrics` key/value.
  Historical rotation profiles route through `selective_universe_comparison`
  which now attaches `performance_contract` from the verified daily/trip
  ledger; if an injected engine returns only the older summary payload, the
  wrapper emits an explicit `UNAVAILABLE` contract rather than inventing
  fields. Nifty 200 fixture/unavailable contracts likewise name
  `NIFTY_200_TOTAL_RETURN` with `NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE`,
  never Nifty 500 benchmark metadata. Walk-forward profile reports expose
  contracts inside strategy/portfolio
  summaries and the wrapper copies the first portfolio contract (scope ACCOUNT)
  or else the first strategy overall contract (scope STRATEGY_TRADES_ONLY) to
  `result.performance_contract` and top-level `performance_contract`; fixture
  contracts are annotated synthetic/non-evidence. Existing `research-profiles`
  CLI options/config/report identity behavior is unchanged; unknown options and
  unsupported settings still fail closed. The legacy `calmar` key in
  `summarize_trades` remains a compatibility alias documented as net R / max
  drawdown in R.

### Limitations and out of scope

Per-session verified risk-free series, seeded block-bootstrap confidence
intervals, probabilistic/deflated Sharpe and other extensions remain future
versioned work. Benchmark alpha/beta, static-exposure passive returns and
capture are diagnostics only; timing claims still require seeded random-entry
twins, exposure-matched passive/equal-weight controls and multiple-testing
context. This milestone adds no strategy, signal, ranking, sizing, execution,
universe, cost, calendar, baseline, policy, promotion, scheduled-paper,
broker/order/GTT/ledger, credentials/private-data or web-dashboard behavior.

### Read-only real verification

`research/rotation_challenger/verify_backtest_performance.py` replays the
frozen corrected Nifty 500 Rotation-4 baseline at 25 bps standard and 50 bps
stress from the owner data root without writing to that root or rewriting
retained artifacts, checks parity of NAV/fill hashes, ending equity and the
recorded legacy metric fields (CAGR, win rate, drawdown, mean exposure, fees,
turnover) against `selective_rotation_allocations_v1.json`, validates canonical
reconciliation and benchmark coverage, and writes a deterministic sanitized
JSON summary:

```sh
# Corrected Nifty 500 Rotation-4 baseline at 25 and 50 bps
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/verify_backtest_performance.py \
  --mode baseline --data-root "$HOME/SwingTradingAIAssistantData" \
  --output research/rotation_challenger/backtest_performance_verification_v1.json \
  --require-benchmark --verification-date 2026-12-26

# Historical rotating profile report route (generic comparison runner's
# symmetric reconstructed Nifty 500 panel) at standard 25 bps
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/verify_backtest_performance.py \
  --mode historical-profile --data-root "$HOME/SwingTradingAIAssistantData" \
  --output research/rotation_challenger/backtest_performance_profile_verification_v1.json \
  --require-benchmark --verification-date 2026-12-26
```

The recorded 26 December 2026 runs matched retained evidence exactly:
baseline artifact payload SHA-256 `070fe95b10aa64f21afbdc15b3b6612b8c2516cf171185fbcb0dda758592d74d`
(25/50 bps `COMPLETE` ACCOUNT contracts, recorded legacy metric fields and
NAV/fill hashes matching, exact 2,961-session Nifty 500 TRI coverage `AVAILABLE` with 2,960
paired returns, annualized alpha 6.0623%/3.9110% and beta 0.7279/0.7273) and
profile artifact payload SHA-256 `20a4325c0f8fb5ddb29619e1a318045ed4bef818d23d2d0eadd2a4f443e78bc3`
(standard 25 bps `COMPLETE` ACCOUNT contract, exact 2,961-session benchmark
coverage `AVAILABLE`, annualized alpha 6.3695% and beta 0.7089). The 19
hand-computed core fixtures passed (17 original plus the >100% exposure/negative
cash and residual-cash reconciliation corrections); the full
`tests/historical_evaluation` suite passed (1,238 tests) and retained
`tests/portfolio` passed (3,694 tests). Both retained artifacts are sanitized and mode
`0644`; detailed counts and formulas are recorded in the PRD and audit note.
Clean checkouts without the locally retained gitignored TRI file still produce
a complete account contract with benchmark fields unavailable and
`BENCHMARK_UNAVAILABLE`; passing `--require-benchmark` fails closed unless
exact local TRI evidence is present. The historical profile route uses the
generic matched comparison runner's symmetric reconstructed Nifty 500 panel;
its recorded legacy metrics and NAV/fill hashes match the retained symmetric
Rotation-4 account and are kept separate from the corrected-panel
standard/stress baseline verification. Implementation delivery: PR #613
(merged as `581b20c30dcd016cd11b1a2746b6154372969f81`, tree
`c0dc95b8e16e736a9ed5ff9f1a13ee3642b0a0ab`; final reviews approved; Quality CI
`51982996937`, main CI `52042823320`, private OCI `52042849688` passed; issue
#592 closed COMPLETED).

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
PYTHONPATH="/absolute/path/to/frozen-delivery-capacity/research/rotation_challenger:research/rotation_challenger:src:." \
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

## Rotating allocation-count experiment

The configurable rotating-allocation experiment is merged in PR #566 and
remains independent of the unified profile selector and the architecture
refactoring. Rotation-4 keeps the frozen original
`(0,5,10,15)` phases as the baseline; Rotation-1/2/3/5/6/10 use exact
1/N capital fractions and cyclic one-book-per-session review. Run the
corrected Nifty 500 and symmetric Nifty 500/Nifty 200 phases in separate
processes, run from the repository worktree with
`research/rotation_challenger:src:.` on `PYTHONPATH`. The runner script
directory is first on Python's import path, so all recorded result-affecting
modules load from this worktree:

```sh
# Corrected Nifty 500 primary panel
PYTHONPATH=research/rotation_challenger:src:. \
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

The separate replay-only diagnostics use the same uniform `PYTHONPATH`:

```sh
# Corrected Nifty 500 diagnostics
PYTHONPATH=research/rotation_challenger:src:. \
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

## Stock-selection research milestone (Phase 0/1 and frozen arms)

The stock-selection study reuses the corrected Nifty 500 panel and frozen
Rotation-4 Selective Sizing baseline. It measures Phase 0 empty-shortlist
windows, Phase 1 scanner cohort after-cost outcomes, monthly attribution,
winner/loser conditions and frozen single-change E1–E4 scanner arms plus the
isolated E5 sizing arm and four comparable accounts. No production strategy,
scheduled paper, broker or live behavior is changed.

```sh
# Run the corrected Nifty 500 Phase 0/1 and experiment pass (about 15 min)
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_stock_selection_research.py \
  run --output "$HOME/.cache/swing-trading-ai-assistant/tmp/stock-selection-research-partial.json"

# Render JSON, Markdown and CSV evidence (validates final source fingerprints)
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_stock_selection_research.py \
  render \
  --input "$HOME/.cache/swing-trading-ai-assistant/tmp/stock-selection-research-partial.json" \
  --output research/rotation_challenger/stock_selection_research_v1.json
```

Artifacts are `stock_selection_research_v1.{json,md}` plus
`stock_selection_phase0_summary.csv`, `stock_selection_shortlist_sizes.csv`,
`stock_selection_evening_records.csv`, `stock_selection_phase1_cohorts.csv`,
`stock_selection_experimental_arms.csv`,
`stock_selection_experiment_accounts.csv`,
`stock_selection_monthly_attribution.csv`,
`stock_selection_winner_loser_conditions.csv` and
`stock_selection_filter_discard.csv`. The final evidence records 78 current
runtime source fingerprints (the 75 rotation runtime modules plus the three
new stock-selection modules), validated partial fingerprints and per-panel
context/content hashes matching the corrected rotation evidence. Phase 0
found zero exact 10→0→0→0
windows in 2,949 eligible complete starts (3 end-of-sample censored, zero
unknown scans; shortlist size 10 on 2,952/2,961 scans), so the conditional
all-cash/first-basket replay was not estimated from an empty sample. Phase 1
uses evening-weighted outcomes, includes the final decision evening's rows as
censored/end_of_sample so cohort counts reconcile to the funnel, reports funnel
totals and censored end-of-sample orders separately, aligns next-open
fills/missed entries with each decision evening, and reports matched-cell
distinct cells, cell-days and evenings alongside evening-weighted and cell-equal
means; actual liquidity partial fills are distinguished from reservations below
the naive close-price target, and filter-discard counts are labeled 25 bps. The
frozen arms show no qualifying promotion; scanner arms E1–E4 failed
their predeclared screen and altered-account paths that encounter unverified
marks are reported `BLOCKED`, not zero. Disclosures: exploratory reconstructed
history, not point-in-time validated or walk-forward; partial December 2026 is
isolated/flagged; static October 2026 Industry classification is used for the
two-per-industry-per-sleeve rule and sector-proxy diagnostics (no
portfolio-wide 25% sector cap is applied in this rotating experiment); corporate-
action evidence is partial; V5 is excluded; the global software-engineering
handbook index was unavailable and the repository canonical adapter was applied;
no production strategy, scheduled paper, broker or live behavior changed.

Focused checks:

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/pytest -q --no-cov \
  tests/historical_evaluation/test_stock_selection_research.py \
  tests/historical_evaluation/test_stock_selection_research_artifacts.py
```

## Phase 3.1–3.2 selection, timing and full-account arm backtests

This research milestone builds on the frozen #568 scanner findings and frozen
corrected Nifty 500 Rotation-4 Selective Sizing baseline (₹10,00,000, four
sleeves, 2,961 sessions, 25/50 bps). It reports:

- carried-forward #568 selection evidence (E1–E4 scanner arms, final-10 versus
  next-10/matched cells) plus selection-missed next-10 winners;
- an exact purchase-order census with disjoint fill/shortfall states, shares
  reconciliation and reserved-unfilled reasons;
- missed-winner counts by blocker (unfunded, reserved-unfilled, partial,
  no-order) with normalized next-open-to-next-open outcomes and explicit
  unknown/censored handling;
- matched-order T1 delayed-entry and C1 follow-through-confirmation diagnostics
  on identical baseline new-entry fills; and
- two pre-registered full-portfolio arms measured on the unchanged engine:
  `T_EXTENSION_PAUSE` (block next-open purchases when the decision close is
  above its trailing 20-session mean plus two population standard deviations)
  and `C_SMA20_CONFIRMATION` (block when the close is at/below the 20-session
  SMA or history is unavailable). The full report records net CAGR, win rate,
  maximum drawdown, recovery, exposure, fees, turnover, annual threshold counts,
  deterministic block-bootstrap intervals and the predeclared continuation
  disposition.

No selection, sizing, risk, scheduled-paper, broker or live rule is changed;
these are exploratory reconstructed-history diagnostics and arm backtests with
no promotion. Unverified-mark arm paths report `BLOCKED`, never zero.

```sh
# Single-step real computation and atomic artifact publication (about 11 minutes);
# writes JSON/Markdown/CSV evidence only after in-process retained-evidence validation
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_phase3_selection_timing.py \
  run \
  --stock-selection-evidence research/rotation_challenger/stock_selection_research_v1.json \
  --rotation-evidence research/rotation_challenger/selective_rotation_allocations_v1.json \
  --output research/rotation_challenger/phase3_selection_timing_v1.json
```

Artifacts: `phase3_selection_timing_v1.{json,md}` plus
`phase3_unfilled_orders.csv`, `phase3_missed_winners.csv`,
`phase3_entry_timing.csv`, `phase3_selection_evidence.csv` and
`phase3_backtest_arms.csv`.

Focused checks:

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/pytest -q --no-cov \
  tests/historical_evaluation/test_phase3_selection_timing.py \
  tests/historical_evaluation/test_phase3_selection_timing_artifacts.py
```

## Phase 3.3–3.5 exit, trim, retention/replacement and losing-month attribution

This research milestone builds on the frozen corrected Nifty 500 Rotation-4
Selective Sizing baseline and tests three pre-registered single-change
review-target transforms on the unchanged engine (₹10,00,000, 2,961 sessions,
25/50 bps, adjusted feature-panel closes with complete aligned 21-session spans;
missing/misaligned history or retained uncertain corporate-action evidence
leaves the baseline target unchanged and is counted as unavailable):

- `PROFIT_TRIM_TRAIL20_15`: cap a held target at 5% when its trailing
  20-session adjusted return is at least +15%;
- `EXIT_TRAIL20_LOSS_10`: remove a held target when its trailing 20-session
  adjusted return is at most −10%;
- `RETAIN_TOP20_REPLACEMENT`: replace the lowest-ranked new target with the
  highest-ranked held raw rank 11–20 incumbent at the same weight.

It reports ending equity, net CAGR, closed-round-trip win rate, maximum
drawdown window, recovery, exposure, fees, turnover, closed trips, annual
counts, deterministic 20-session block-bootstrap intervals (1,000 draws, seed
`20261226`), predeclared continuation/rejection gates and FIFO losing-month
attribution including open holdings, month-end positions/invested value,
realized/unrealized splits and recovery sessions. All three arms were rejected
for this milestone; no promotion and no baseline, default, scheduled-paper,
broker, order/GTT or live change.

```sh
# Single-step real computation and atomic artifact publication (about 10 minutes);
# writes JSON/Markdown/CSV evidence only after in-process retained-evidence validation
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_phase3_exit_retention.py \
  run \
  --stock-selection-evidence research/rotation_challenger/stock_selection_research_v1.json \
  --rotation-evidence research/rotation_challenger/selective_rotation_allocations_v1.json \
  --output research/rotation_challenger/phase3_exit_retention_v1.json
```

Artifacts: `phase3_exit_retention_v1.{json,md}` plus
`phase3_exit_arm_summary.csv`, `phase3_exit_transform_stats.csv` and
`phase3_losing_month_attribution.csv`.

Focused checks:

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/pytest -q --no-cov \
  tests/historical_evaluation/test_phase3_exit_retention.py \
  tests/historical_evaluation/test_phase3_exit_retention_artifacts.py
```

## Phase 3.6–3.8 risk-aware sizing, matched pooled deployment, financial boundary and V5 gate

This research milestone measures one pre-registered risk-aware sizing transform
on the frozen corrected Nifty 500 Rotation-4 Selective Sizing baseline
(`RISK_VOL_TARGET_20`: scale each baseline target by `min(1, 20% / trailing
20-session annualized adjusted-close population volatility)`; no weight
increase, no redistribution, fail-closed unavailable/zero-volatility handling),
validates and compares the retained corrected pooled Selective Sizing
full-account evidence against the rotating baseline at matched 25/50 bps costs
(no new pooled replay; exposure reported not equalized), records the retained
company-financial coverage boundary as insufficient for active swing scoring,
and preserves the V5 `#560` gate without revisiting V5. Both risk and pooled
comparisons were rejected for this milestone; no promotion.

```sh
# Single-step real computation and atomic artifact publication (about 11 minutes);
# writes JSON/Markdown/CSV evidence only after in-process retained-evidence validation
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/python research/rotation_challenger/run_phase3_risk_pooled.py \
  run \
  --stock-selection-evidence research/rotation_challenger/stock_selection_research_v1.json \
  --rotation-evidence research/rotation_challenger/selective_rotation_allocations_v1.json \
  --pooled-evidence research/rotation_challenger/selective_sizing_corrected_comparison_v1.json \
  --output research/rotation_challenger/phase3_risk_pooled_financial_v1.json
```

Artifacts: `phase3_risk_pooled_financial_v1.{json,md}` plus
`phase3_risk_arm_summary.csv`, `phase3_pooled_comparison.csv` and
`phase3_financial_evidence_boundary.csv`.

Focused checks:

```sh
PYTHONPATH=research/rotation_challenger:src:. \
  .venv/bin/pytest -q --no-cov \
  tests/historical_evaluation/test_phase3_risk_pooled.py \
  tests/historical_evaluation/test_phase3_risk_pooled_artifacts.py
```

## Dual-benchmark & `gate_summary_v2` protocol (27 December 2026)

Use `research/rotation_challenger/research_gates_v2.py` (`gate_summary_v2`,
schema `phase3-gate-summary@v2`) for all new Phase 3/5 full-account research
comparisons. Leave `phase3_backtest.py` (`gate_summary` v1) byte-for-byte
unchanged so SHA-pinned Phase 3 artifacts stay valid.

### Disposition tiers (no tier authorizes live/default promotion)

- **`continuation_candidate`**: passes every absolute target at both 25 and
  50 bps (`net_cagr_pct >= 15.0`, `max_drawdown_pct <= 25.0`, no `>= 1.00 pp`
  CAGR or win regression, and `>= 1.00 pp` CAGR or win gain at 25 bps).
- **`beats_baseline_candidate`**: misses an absolute target or the `1.00 pp`
  bar, yet strictly improves `net_cagr_delta_pp > 0` and does not worsen max
  drawdown (`drawdown_improvement_pp >= 0`) at **both** 25 and 50 bps with no
  `>= 1.00 pp` CAGR or win regression. `failed_gates` still lists every missed
  absolute target.
- **`rejected_for_this_milestone`**: everything else (or
  `blocked_unverified_marks` fail-closed on any `UnverifiedMark`).

### Compare every new experiment against both references (2015–2026 corrected Nifty 500)

| Reference | Role | 25 bps CAGR / ex-2021 / Win / DD / Rec | 50 bps CAGR / ex-2021 / Win / DD / Rec |
|---|---|---|---|
| **`BASELINE_R4`** | Frozen formal baseline | `14.83% / 9.34% / 46.69% / 26.19% / 651d` | `12.43% / 7.14% / 44.71% / 28.80% / 700d` |
| **`GATE_RANK_NOVOL_PLUS_RETAIN`** | Named challenger reference *(exploratory in-sample; `promotion: none`)* | `16.18% / 10.49% / 46.74% / 26.07% / 413d` | `14.21% / 8.79% / 44.93% / 27.34% / 426d` |
| **`NOVOL15_CLENOW10_BREADTH42_CAP30`** | Leading defensive `<25%` pure-equity DD contender *(3×3 `CAP30` plateau; exact `+5.5%` cash: `16.96%/23.34% DD` @ 25 bps, `15.17%/24.23% DD` @ 50 bps)* | `15.33% / 11.35% / — / 24.45% / —` | `13.57% / 9.30% / — / 25.33% / —` |
| **`NOVOL15_CLENOW10_BREADTH40_CAP25`** | Earlier defensive `<40%` breadth-cap contender *(illustrative flat `+4%` cash @ 25 bps: `16.45% / 24.64% DD / 2 neg`; exact `+4%`: `16.40% / 24.50% DD / 2 neg`)* | `15.17% / 10.87% / 46.02% / 25.34% / 410d` | `12.72% / 8.92% / 44.71% / 26.53% / 424d` |
| **`NOVOL15_CL10_WEEKLY3D_B42C30`** | Low-fee / high-win-rate contender *(`-35%` fees `₹5.70L/₹8.56L`; exact `+5.5%` cash: `16.60% / 24.33% DD / 2 neg` @ 25 bps, `14.99% / 25.00% DD` @ 50 bps)* | `14.96% / 11.06% / 47.81% / 25.46% / 588d` | `13.37% / 9.52% / 47.14% / 26.12% / 591d` |

Note: top-20-only Clenow blends (`NOVOL20_CLENOW05_RETAIN`: `15.99%/14.22%`, `46.80%/45.90%` win; `NOVOL15_CLENOW10_RETAIN`: `15.92%/14.13%`, `46.92%/45.83%` win) are tracked as higher-friction / rally-tilted research contenders alongside `GATE_RANK_NOVOL_PLUS_RETAIN`. All remain exploratory in-sample (`promotion: none`).

Standalone Phase 3 `RETAIN_TOP20_REPLACEMENT` (`15.37% / 13.16%` CAGR,
`26.09% / 27.09%` DD, `411 / 426d` recovery) also qualifies as a
`beats_baseline_candidate` under v2.

### Exact `GATE_RANK_NOVOL_PLUS_RETAIN` definition

1. Take the existing eligible `context.rankings[idx]` top-20 list (never
   re-rank the full ~114-stock pool; full-pool blends regressed to `28.5%–31.6%`
   DD). Leave ranks 21+ unchanged.
2. For each top-20 stock with 100 aligned causal adjusted OHLCV sessions ending
   at `days[idx]` (no unresolved corporate-action uncertainty in the latest 40
   sessions), compute four `[0, 1]` factors (volume excluded — dropping volume
   beat volume-included in every matched pair):
   - **`weekly`**: `1.0` if `close > SMA100` and `20d return > 0`; `0.5` if
     `close > SMA100` only; else `0.0`.
   - **`candle` (CLV)**: mean 5-session `(close - low) / (high - low)`.
   - **`extension`**: `clamp(1 - max(0, (close - prior20_high) / med_range20) / 2, 0, 1)`.
   - **`risk`**: cross-sectional mid-rank percentile of `-mean(range20) / close`
     (lower turbulence = higher score). **Load-bearing**: dropping `risk` was
     the only leave-one-out ablation that broke `beats_baseline_candidate`.
3. Average the 4 factors, take the mid-rank percentile within the scored
   top-20, blend `0.75 * original_top20_pct + 0.25 * gate_pct` (neutral
   fallback when history is unavailable), and re-sort ties by original rank.
4. Apply `RETAIN_TOP20_REPLACEMENT` using that re-ranked order (same 2-per-industry
   cap, frozen engine, fees, limits, and exits).

Validation check (27 Dec 2026): beat or tied `BASELINE_R4` in **11/12 years at
25 bps** (only `2023` trailed by `-0.74 pp`) and **12/12 years at 50 bps**;
smooth weight basin across `15% / 25% / 35%` (`16.11% / 16.18% / 15.80%` at
25 bps; `13.79% / 14.21% / 14.04%` at 50 bps; all three
`beats_baseline_candidate`). Keep live/default rules frozen until hard `<=25%`
DD and out-of-sample / forward-paper validation pass.
