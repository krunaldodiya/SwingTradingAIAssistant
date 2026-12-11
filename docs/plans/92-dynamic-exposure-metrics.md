# Plan 92: Dynamic exposure, MTM drawdown throttle, filter funnel & institutional metrics (PR 2 / PRD Slices 2+4-metrics)

Status: **IMPLEMENTED 2026-12-11 — pending independent R4 review + PR (goal pause gate).** Freeze approved by owner 2026-12-11 (D1–D5 resolved as recommended, §9).
Date: 2026-12-11
Governing PRD: `docs/prd/2026-12-09-institutional-swing-risk-and-execution-prd.md` (Slice 2, Slice 4 metrics/MC, §5 rows 3+5+6)
Issue: #517
Base: `main` @ `eca50125c24e322cf9c7488052952fdd07c484c3` (PR #516 merged); branch `feat/pr2-dynamic-exposure-metrics`
Risk tier: **R3** (offline evaluator + offline report surfaces; no live broker paths changed,
no credential adjacency — dual independent review still required per mandatory §4 for R3)
Goal-mode note: executed under mandatory §5 fallback (no persistent goal facility in pi 1.9.1,
verified 2026-12-11) as an ordinary bounded workflow with the same freeze/pause gates.

## 1. Problem (measured)

- Binary regime gating: `EXTENDED_HIGH_BREADTH` is a hard reject in the evaluator while the live
  scan says `EXTENDED_FROTHY`/`FROTHY_CAUTION` — two vocabularies, no mapper; strong trending
  breadth (the best momentum months in 2023–2026 evidence) is treated identically to weakness.
- No progressive exposure: sizing is flat 1%/2% regardless of regime or equity drawdown;
  portfolio equity in `_run_portfolio_days` updates only on closed trades, so open-position
  drawdowns never throttle risk.
- No funnel: nobody can see where signals die (raw → simulated → policy → slots), and no
  starvation guard exists — the live strict `QUALIFIED` label fired 0 times in 27 retained
  passes (92 candidates) without any diagnostic flagging it.
- Metrics are trade-count-level only (win%, PF, closed-equity maxDD): no SQN, no risk-adjusted
  returns on a daily MTM curve, no capital-deployment measure, no Monte Carlo stress band, so
  risk-% choices (1% vs 2%) are made blind to sequence risk.

## 2. Scope

In: shared regime-vocabulary mapper; `RiskPolicy.risk_scaling` (`fixed` default = today's exact
behaviour) + `check_entry` dynamic CAUTION path + `regime_risk_scale` helper; session-by-session
MTM equity loop in `_run_portfolio_days` (dynamic mode) producing a daily equity curve, per-trade
scaled fractions, HWM drawdown throttle, funnel counters; walkforward CLI flags
(`--risk-scaling`, `--dd-throttle-1/-2`, `--min-trades-per-year-warn`, `--monte-carlo-runs`,
`--mc-seed`, `--rf-annual-pct`); institutional metrics (trade-level in `summarize_trades`,
portfolio-level on the MTM curve in `simulate_portfolio`); block-bootstrap Monte Carlo (+ labelled
IID secondary, D2); live `filter_funnel` in `pass_report` (offline counts only, §3.5/D3);
runtime-manifest refresh.
Out: Stage-2/sector/breakeven/staged-label (PR 3); `reconcile-paper` (PR 3); any live broker/heat
change; any change to frozen `swing-analysis-policy@v1` outcomes; ICT/SMC/crypto/F&O/intraday.

## 3. Frozen contracts (owner approval requested; open decisions D1–D5 in §9)

### 3.1 Regime vocabulary (portfolio_risk.normalize_regime_label)
Canonical evaluator labels: `HEALTHY_RECOVERY_THRUST`, `EXTENDED_HIGH_BREADTH`,
`WEAK_OR_DETERIORATING`, `UNKNOWN`. Mapping (unknown input → `UNKNOWN`, never guessed):
`RECOVERY_THRUST`, `ACTIONABLE_RECOVERY_THRUST`, `HEALTHY_RECOVERY` → HEALTHY_RECOVERY_THRUST;
`EXTENDED_FROTHY`, `FROTHY_CAUTION` → EXTENDED_HIGH_BREADTH;
`BEAR_WASHOUT`, `DETERIORATING`, `NEUTRAL_ROTATION`, any `WEAK_*` → WEAK_OR_DETERIORATING;
canonical labels pass through; anything else → `UNKNOWN`. `check_entry` normalises its
`regime_label` input through this mapper first (evaluator labels unchanged). `pass_report`
emits `regime_evaluator_label` for the scan's breadth_v2 regime via the same mapper.

### 3.2 Dynamic scaling (RiskPolicy)
New fields with validation: `risk_scaling: Literal["fixed","dynamic"] = "fixed"`,
`dd_throttle_1_pct = 5.0`, `dd_throttle_2_pct = 10.0` (0 < t1 < t2 ≤ 50 validated).
`regime_risk_scale(policy, label, *, tight_base_eligible) -> float` (pure):
HEALTHY → 1.0 (both modes); EXTENDED_HIGH_BREADTH → 0.5 only when dynamic **and**
tight_base_eligible, else 0.0; WEAK/UNKNOWN → 0.0 (both modes).
`check_entry(..., extension_atr: float|None = None, contraction_ratio_5d: float|None = None)`:
under dynamic, EXTENDED is approved iff tight-base eligible (extension ≤ 1.5 **and**
contraction ≤ 0.90, both present — `None` ⇒ not eligible, fail-closed); fixed mode unchanged.
SimulatedTrade gains `extension_atr` and `contraction_ratio_5d` fields (default None), populated
in `_collect_strategy_trades` (ext via `_breakout_extension_atr(horizon=20)`, contraction via
`_contraction_ratio_5d`) so eligibility is computed from data, not stored tier strings.
Legacy-strategy trades keep None ⇒ never CAUTION-eligible.

### 3.3 MTM loop & drawdown throttle (dynamic mode only; fixed = legacy path)
`_run_portfolio_days` gains optional `closes_by_symbol` + `all_sessions` inputs.
- Fixed mode: today's closed-equity loop verbatim (byte-identical outcomes).
- Dynamic mode: iterate **every session** in [window start, window end]:
  1. Release exits with exit_session < today (closed equity updates, as today).
  2. `mtm_prev` = closed equity + Σ open positions marked at their last close **strictly before
     today** (causal; a position entered today is never marked with today's close for its own
     admission decision). `dd_scale` from (peak_mtm − mtm_prev)/peak_mtm vs thresholds
     (≥t2 → 0.25, ≥t1 → 0.5, else 1.0); peak_mtm tracks end-of-session MTM points only.
  3. For each candidate in ranked order: `regime_scale` via §3.2;
     `effective_pct = base_risk_pct × regime_scale × dd_scale`;
     `check_entry(risk_pct=effective_pct, extension/contraction from trade)` (heat and
     max-risk rules therefore see effective risk); slot cap as today.
     Position stored with its scaled fraction; release adds
     `entry_equity × scaled_fraction × net_r` (identical to today when scales are 1.0).
  4. Release exits ≤ today, then append curve point `(today, mtm_at_close)` where open marks use
     today's close (last available ≤ today per symbol) and `deployed_pct` for the session =
     Σ(entry_equity × scaled_fraction × close_today/risk_per_share) / mtm_close.
- Missing closes for a held symbol on a session: carry last prior close; no prior close ⇒ mark at
  entry price (unrealised 0) — both labelled in code, never future bars.
- `simulate_portfolio` passes closes/sessions when dynamic; direct legacy callers keep today's
  behaviour. Outputs add (additive): `mtm` block {curve points count, sharpe, sortino, calmar,
  ulcer_index, cagr_pct, max_drawdown_mtm_pct, avg_capital_deployed_pct} (nulls when curve
  unavailable/<2 points), `monte_carlo` block (§3.6), `filter_funnel` (§3.5), `risk_scaling`
  echo in `risk_policy`. Existing keys unchanged.

### 3.4 Metrics (frozen formulas; degenerate cases are explicit nulls, never 0-by-stealth)
Trade-level (`summarize_trades`, additive): `expectancy_r` = mean(net_r);
`payoff_ratio` = mean(win_r)/abs(mean(loss_r)) (None if either side empty);
`sqn` = sqrt(min(N,100)) · mean(net_r) / pstdev(net_r) (None if N<2 or pstdev=0).
Portfolio-level (taken trades, in `simulate_portfolio`): same three on taken trades plus
`expectancy_inr` = mean(pnl_fraction)·capital (null without curve/taken).
Curve-level (daily MTM, dynamic mode; fixed mode emits `mtm: null` + reason):
daily returns r_t = equity_t/equity_{t-1} − 1 over curve points;
`sharpe` = mean(r−rf_d)/pstdev(r−rf_d)·√252, rf_d = (1+rf_annual)^(1/252)−1 (D5: default rate);
`sortino` = mean(r−rf_d)/downside_deviation (pstdev of min(0, r−rf_d));
`cagr_pct` from first/last curve equity over sessions/252 years;
`calmar` = CAGR/|maxDD_mtm| (None if maxDD=0);
`ulcer_index` = sqrt(mean(((peak_t−equity_t)/peak_t)²))·100;
`avg_capital_deployed_pct` = mean daily deployed % (§3.3).
All rounded as existing metrics (documented in code); no metric is emitted for <2 curve points.

### 3.5 Filter funnel (honest counters only — every stage is a real pipeline point)
Offline (per strategy, overall — not IS/OOS split in PR 2): `raw_breakouts`
(`_strategy_triggered` true, before simulation; new counter in `_collect_strategy_trades`
via an internal counters return, public wrapper signature unchanged) →
`simulated_trades` (simulate_trade non-None) → in `simulate_portfolio`:
`portfolio_considered` (= simulated count entering slot sim) →
`after_risk_policy` (passed check_entry; dynamic CAUTION approvals included here) →
`final_trades` (taken). Plus `retained_pct` per stage, `trades_per_year`
(final / window_years from evaluation start/end dates actually used), and
`over_filtered_low_n` (rolling-365d minimum final-trade count < threshold; computed from
taken signal_dates sorted; partial first/last windows excluded — a window is evaluated only
when fully inside the evaluation span).
Live (`pass_report`, offline artifacts only — no `investable` stage until PR 3's staged label;
see D3): `evaluated_members`, `safety_eligible`, `structure_breakout` (candidates),
`per_gate_pass_counts` (from analysis members), `watch`, `qualified`,
`research_qualified`, `research_watch`, plus `retained_sessions` (distinct scan dates in the
artifacts dir ≤ session) and `annualized_watch_plus_qualified` with the same
`OVER_FILTERED_LOW_N` flag when < threshold. Rendered as a "Signal funnel" section; absent
heat/analysis artifacts degrade to labelled UNAVAILABLE counts, never invented numbers.

### 3.6 Monte Carlo (deterministic; seeded)
Primary: **monthly-block bootstrap** over daily MTM returns — blocks of 21 consecutive
sessions sampled with replacement and concatenated to the original curve length, compounded
from initial equity (1.0 fraction; ₹ via capital), N=`--monte-carlo-runs` (default 1000 when
enabled; 0 = off), seed=`--mc-seed` (default 42) via `random.Random(seed)` only (no numpy
dependence added). Outputs: `mc_block_dd_p50_pct`, `mc_block_dd_p95_pct`, `mc_block_dd_p99_pct`
(−% sign convention matching max_drawdown_pct), `mc_block_dd_p95_inr`, `prob_dd_exceeds_20pct`.
Secondary (D2): IID permutation shuffle of taken-trade net_r sequence →
`iid_lower_bound` {p95 dd %}, always labelled as lower bound (independence understates tails).
Curve < 42 sessions or < 20 taken trades ⇒ `monte_carlo: {status: INSUFFICIENT_HISTORY}`.
Same seed + same inputs ⇒ byte-identical outputs (test).

### 3.7 CLI
`walkforward` main gains: `--risk-scaling {fixed,dynamic}` (default fixed),
`--dd-throttle-1/-2` (floats, validated 0<t1<t2≤50), `--min-trades-per-year-warn` (int ≥1,
default 12), `--monte-carlo-runs` (int ≥0, default 0 = off; PRD example uses 1000 explicitly),
`--mc-seed` (int, default 42), `--rf-annual-pct` (float ≥ −100, default per D5).
`run_walkforward_evaluation`/`_evaluate_strategy`/`simulate_portfolio` gain keyword-only
options with today's defaults; `collect_strategy_trades` public signature unchanged.
`pass_report`: no new flags (funnel always emitted from artifacts).

## 4. Adversarial matrix (tests-first; synthetic fixtures, no network)

| Case | Expected |
|---|---|
| Mapper: every live label + canonical + garbage/None-ish | canonical mapping table; unknown → UNKNOWN |
| Dynamic CAUTION + tight (ext 1.5, contraction 0.90 boundary) | approved, scale 0.5 |
| Dynamic CAUTION + ext 1.51 or contraction 0.91 or None fields | rejected REGIME_CAUTION |
| Fixed CAUTION tight-base | rejected (today's behaviour, byte-identical outcomes) |
| WEAK/UNKNOWN dynamic | rejected, scale 0.0 |
| MTM throttle: open position −8% at prev close, no closes yet | next entry scaled 0.5 (proves MTM, not closed) |
| MTM recovery above −5% HWM | scale restores stepwise (0.25→0.5→1.0), no latching beyond stated bands |
| Symbol missing close on a session | carry prior close; never future bar (probe with poisoned future bar) |
| Funnel counters on synthetic trades | each stage count exact; retained_pct arithmetic; rolling-12m boundary (11 vs 12) flags correctly |
| SQN/payoff degenerate (0/1 trades, all wins, zero variance) | explicit nulls, no ZeroDivision |
| Sharpe/Sortino/Ulcer on hand-computed 5-point curve | exact freeze-formula values |
| MC determinism | same seed twice = identical; different seed differs; block length preserved; insufficient history labelled |
| Default-flag regression | fixed-mode portfolio outcome identical to pre-PR2 fixtures (existing golden tests) |
| Live funnel on retained-artifact fixtures | stage counts exact from artifacts; missing analysis ⇒ labelled unavailable counts, report still renders |

## 5. File ownership

Edit: `historical_evaluation/portfolio_risk.py` (mapper, policy fields, scale helper, check_entry),
`historical_evaluation/walkforward_eval.py` (MTM loop, funnel counters, metrics, MC, CLI flags,
table additions), `scripts/pass_report.py` (live funnel + evaluator-label field + render section),
`tests/historical_evaluation/test_portfolio_risk.py`, `tests/historical_evaluation/test_walkforward_eval.py`
(additions), `tests/test_pass_report_heat.py` or new `tests/test_pass_report_funnel.py`,
`docs/agent-usage.md` (walkforward flags), affected `*_runtime_identity_manifest.py` digests, this plan.
Untouched: `portfolio/heat.py` semantics (consumed as-is), `market_data/` scan/premarket logic,
`portfolio/cli.py`, desktop/MCP (additive JSON only).

## 6. Acceptance evidence (PRD §5 rows 3, 5, 6 + §4 guardrails)

Row 3 (dynamic/vocab/funnel tests), row 5 (metrics/MC exact-math + determinism tests), row 6
(multi-year A/B table regenerated with fixed vs dynamic — reported, **adoption of dynamic as
default is explicitly out of PR 2 scope**: dynamic ships opt-in; enabling-by-default needs its
own successor decision on the A/B evidence). Plus: default-mode regression fixtures unchanged,
ruff/pyright clean, manifests fixpoint-clean.

## 7. Review ownership & gates

Coordinator: implementing session. Independent functional/domain reviewer + independent
security/privacy/provenance reviewer (separate AI sessions, read-only) on exact committed
bytes; coordinator re-verifies SHA/tree/clean before and after. Hosted CI green required.
No live broker command is involved in PR 2 (heat untouched).

## 8. Pause conditions

Owner decisions D1–D5 (§9); any need to change frozen policy outcomes or PR 3 territory;
evidence that MTM loop cannot be made causal with available bars (stop and report rather than
approximate silently); scope creep toward sector/staged-label work; review/release boundaries.

## 9. Owner decisions (RESOLVED 2026-12-11, all as recommended)

- **D1 — MTM throttle implementation:** recommended full session-by-session MTM loop (§3.3,
  dynamic mode only, fixed mode byte-identical). Alternative: closed-equity-only throttle
  (simpler, but provably lags — rejected in PRD hardening).
- **D2 — Monte Carlo shape:** recommended monthly-block bootstrap primary (21-session blocks)
  **plus** IID shuffle labelled `iid_lower_bound`. Alternative: block only.
- **D3 — Live funnel stages pre-PR3:** recommended honest counters with **no** `investable`
  stage until PR 3's staged label exists (watch/qualified/research tiers shown as-is).
  Alternative: proxy `investable = WATCH + QUALIFIED` now ( risks inventing a label PR 3 must redefine).
- **D4 — Dynamic CAUTION eligibility:** recommended PRD shape — tight-base only
  (extension ≤1.5, contraction ≤0.90) at 0.5×. Alternative: all leaders at 0.5×.
- **D5 — Sharpe rf default:** recommended `--rf-annual-pct 6.5` default (documented India
  T-bill-ish convention, user-overridable, 0.0 comparable). Alternative: 0.0 default.

**Resolved 2026-12-11:** D1 full daily MTM loop (dynamic mode; fixed byte-identical);
D2 block-bootstrap primary + labelled IID secondary (frozen in §3.6 without separate vote);
D3 honest live counters, no investable stage until PR 3; D4 tight-base-only at 0.5× in
CAUTION; D5 `--rf-annual-pct` default 6.5. Owner approval to proceed to tests-first
implementation recorded; the goal pauses again at review/release per §8.

## 10. Non-goals restated

No Stage-2/sector-RS/breakeven/staged-label (PR 3), no reconcile-paper (PR 3), no live-broker
changes, no default enablement of dynamic scaling, no ICT/SMC/crypto/F&O/intraday/leverage,
no changes to frozen `swing-analysis-policy@v1` outcomes.

## 11. Implementation + review-fix evidence (2026-12-11, bounded re-review pending)

First-round R4 reviews BLOCKED `9c19327` (functional: fixed-mode zero-risk admission
for unfiltered policies, span-based trades/year, legacy tight measures, funnel
retained-%/missing-analysis semantics, Sortino formula deviation, IID definition,
missing A/B evidence; security: finite guards, funnel denominator). All fixed
tests-first in the fix commit: fixed mode applies scale 1.0 verbatim;
trades/year uses the evaluation window passed into `simulate_portfolio`;
legacy trades keep None measures; funnel emits retained-% stages and
analysed-session denominators with null (not zero) unavailable counts;
Sortino uses the frozen pstdev-of-clipped-excess formula with an exact-value
test; IID secondary shuffles taken-trade portfolio impacts (labelled lower
bound); MTM session set covers entry/exit dates outside the window so
`portfolio_considered` matches fixed mode; non-finite closes/eval futures are
treated as missing; `normalize_regime_label(None)` → UNKNOWN; rf/warn
validation added. Focused suites after fix: 322+ passed (historical + pass_report
+ portfolio + premarket sets), ruff clean, full `uv run pyright` 0 errors,
manifest audit clean.

Multi-year A/B evidence (nse-bhavcopy, 2023-01-01–2026-11-30, 1% risk, 10 slots;
signal generation identical — only admission/sizing/throttle differ):

| Strategy | Fixed ret / maxDD / taken | Dynamic ret / maxDD / taken | MC block p95 DD |
|---|---|---|---|
| leadership_20d_bo_filtered | −14.66% / −39.96% / 202 | +5.39% / −18.59% / 202 | −6.28% |
| leadership_20d_ext15 | −10.30% / −36.90% / 203 | +8.04% / −16.93% / 203 | −5.03% |
| vcp_tight_20d | +3.10% / −29.00% / 138 | +10.41% / −14.64% / 138 | −6.00% |
| legacy_21d_bos | −1.83% / −29.48% / 156 | +9.80% / −14.60% / 156 | −4.82% |
| leadership_20d_bo | −16.51% / −43.21% / 183 | +6.22% / −20.30% / 392 | −8.62% |

Dynamic remains opt-in (default fixed); enabling by default is a separate
owner decision on this evidence. Known limitation: 21-session block bootstrap
cannot reproduce multi-quarter regime drawdowns, so MC p95 understates realised
max-DD — realised maxDD remains the primary gauge. Not yet done (pause gates):
bounded re-review on exact fix-commit bytes, push/PR/hosted CI/merge.

## 11. Implementation evidence (2026-12-11, pending review)

- Mapper + dynamic CAUTION (tight-base only, fail-closed on missing measures) +
  `regime_risk_scale` in `portfolio_risk.py`; policy fields validated.
- Session-by-session causal MTM loop in dynamic mode (prior-close marks for admission,
  today-close marks for the curve; fixed mode unchanged), per-trade scaled fractions,
  HWM throttle 1.0/0.5/0.25. Walkforward-parity sizing inputs (extension/contraction
  captured at collect time) feed CAUTION eligibility.
- Funnel counters offline (collect → simulate → policy → taken, rolling-12m
  `OVER_FILTERED_LOW_N`) and live in `pass_report` (honest stage counts, no
  investable stage until PR 3, evaluator-label mapping).
- Metrics: expectancy/payoff/SQN (trade + portfolio), curve Sharpe/Sortino/Calmar/
  Ulcer/CAGR/avg-deployed (rf default 6.5%, configurable); seeded monthly-block
  Monte Carlo (P50/P95/P99 + P(>20%)) with labelled IID lower-bound secondary.
- Gates: focused suites 322 passed (historical_evaluation + pass_report + heat);
  ruff check/format clean on touched files; full `uv run pyright` 0 errors;
  manifest audit 0 stale (edited modules are not manifest-bound); `git diff --check` clean.
- Full-suite local failures at base `eca5012` remain pre-existing in this
  environment (proven on PR 1 by clean-tree controls); hosted CI is the merge gate.
- Not yet done (pause gates): independent R4 reviews on exact committed bytes,
  push/PR/hosted CI/merge. No live broker call involved in PR 2.
