# Plan 93: Stage-2 VCP, sector leadership, breakeven ratchet, staged lifecycle & reconcile-paper (PR 3 / PRD Slice 3+4-reconcile)

Status: **IMPLEMENTED 2026-12-11 — pending independent R4 review + PR (goal pause gate).** Freeze approved by owner 2026-12-11 (D1–D4 resolved as recommended, §9).
Date: 2026-12-11
Governing PRD: `docs/prd/2026-12-09-institutional-swing-risk-and-execution-prd.md` (Slice 3, Slice 4 reconcile, §5 rows 4–6)
Issue: #519
Base: `main` @ `7b2d5fdcded5b6279c41435d39489e6f086accd3` (PR #518 merged); branch `feat/pr3-strategy-experiments`
Risk tier: **R3** (offline evaluator experiments + one read-only broker reconcile command;
dual independent review required per mandatory §4)
Goal-mode note: executed under mandatory §5 fallback (no persistent goal facility in pi 1.9.1)
as an ordinary bounded workflow with the same freeze/pause gates.

## 1. Problem

The walk-forward strategies (leadership breakouts, tight VCP) have no trend-template,
industry-leadership, or breakeven-exit variant to A/B; the strict live `QUALIFIED` label
never fires (0 in 27 retained passes) and no staged candidate→watch→investable lifecycle
exists in the evaluator to test whether confirmation-timed entries beat next-open entries;
and realised broker fills are never reconciled against paper-planned entries, so the
backtest cost assumption (25 bps + slippage) is unverified against live execution.

## 2. Scope

In: `sma150`/`sma200` series; `vcp_stage2_vol` signal (fail-closed history); point-in-time
industry RS ranking + `--require-top-sector-pct` gate; `--breakeven-at-r` ratchet in exit
resolution; `leadership_20d_staged` lifecycle variant; `portfolio reconcile-paper` CLI;
funnel counters for each; multi-year A/B evidence table (§11); manifest refresh.
Out: any live scan promotion (all variants are walk-forward experiments only); dynamic-default
changes (PR 2 stays opt-in); Stage-2 live-scan wiring (needs ≥260-session live window —
separate future decision); ICT/SMC/crypto/F&O/intraday anything; order/GTT mutation.

## 3. Frozen contracts (owner approval requested; open decisions D1–D4 in §9)

### 3.1 Series additions
`SymbolSeries` gains `sma150`/`sma200` (tuples, default `()` for direct constructions),
populated by `prepare_symbol_series` via `_rolling_sma(closes, 150/200)`. Warmup entries
are `None` exactly like sma20/sma50.

### 3.2 `vcp_stage2_vol` (new strategy, healthy-gated like other filtered strategies)
Signal at idx (all causal, bars ≤ idx):
- History: `idx >= 251` required (252 sessions incl. current). Below that the signal is
  False and the collect funnel counter `insufficient_history_stage2` increments when the
  base VCP signal would otherwise have fired — never a silent bypass. Funnel also reports
  `warmup_excluded_sessions` = count of (symbol, session) pairs visited by this strategy's
  collect loop with idx < 251.
- Base: `_leadership_breakout_signal(..., horizon=20)` (safety, fresh 20d breakout,
  dual RS > cohort median, CLV ≥ 0.60, extension ≤ 1.5 ATR).
- Trend template: `close > sma50 > sma150 > sma200` at idx (all non-None),
  `sma200[idx] > sma200[idx-20]`,
  `close >= 1.25 * min(low[idx-251..idx])`, `close >= 0.75 * max(high[idx-251..idx])`.
- Volume: `vol_sma50_prev = mean(volume[idx-50..idx-1])`;
  dry-up `mean(volume[idx-5..idx-1]) < vol_sma50_prev`;
  surge `volume[idx] >= 1.25 * vol_sma50_prev`. All volumes > 0 required else False.

### 3.3 Industry-group RS leadership
- Grouping: `load_sector_map(storage_root)` static current-universe industry per symbol
  (labelled limitation in report assumptions: grouping is current-snapshot, returns are
  point-in-time — see D3). Symbols missing from the map form no group (percentile None,
  gate fails closed for them when the gate is on).
- Per signal date (memoised per collect run): for each industry with ≥1 member present in
  `series_map` at idx: `ret20_ind` = equal-weight mean of members' `ret20[idx]`
  (members with None excluded; group None if no member qualifies), `ret60_ind` likewise,
  `pct_above_sma50` = fraction of qualifying members with close > sma50[idx].
- Ranking basis per D2 (recommended: ret20 percentile primary):
  `percentile = 100 * (1 - rank_index / max(1, n_industries - 1))` over industries sorted
  by ret20 desc (ties: stable by industry name; n=1 ⇒ 100.0). Composite alternative in D2.
- Every simulated trade gets `industry` + `industry_rs_percentile` fields (new
  SimulatedTrade fields, defaults None; populated in collect for all strategies when a
  sector map is available, percentile None when unmapped/insufficient).
- Gate `--require-top-sector-pct P` (0 < P ≤ 100, validated): in collect, after
  `simulate_trade` succeeds, drop trades with percentile None or `< 100 - P`;
  funnel counter `after_sector_leadership` = post-gate count (pre-window-trim).
  Applied inside `_collect_strategy_trades_with_counts` so portfolio sim sees only survivors.

### 3.4 Breakeven ratchet (`--breakeven-at-r R`, finite R > 0, default off)
`simulate_trade(..., breakeven_at_r)` computes
`be_price = entry * (1 + (cost_bps + slippage_bps) / 10_000)` and passes it to
`_resolve_exit`. Exit loop keeps `eff_stop` (initially stop):
- Gap/ambiguous/stop/intrabar checks use `eff_stop` (precedence unchanged).
- At bar end (after stop/target/trail misses): if not armed and
  `cur.high >= entry + R * risk` and `cur.low > eff_stop`, arm for **next** bar:
  `eff_stop = max(eff_stop, be_price)`. A bar that hits the stop never arms.
- Stop exit via `cur.low <= eff_stop` after arming returns reason `BREAKEVEN_STOP`
  (gap-through retains `GAP_STOP`). Trail EMA and target logic unchanged.
Threading: `run_walkforward_evaluation(breakeven_at_r=None)` → collect → simulate_trade;
CLI `--breakeven-at-r` float; validated in `_validate_walkforward_options`.

### 3.5 Staged investable lifecycle (`leadership_20d_staged`, healthy-gated)
Sim-native mapping of Plan 92 §7.9 (the live `analyze_lifecycle` projection is not reused;
these predicates are the frozen sim equivalents, not live gate changes):
- **Candidate:** `_leadership_20d_signal` true at signal idx with healthy regime at signal.
  `broken_high` = prior-20 high at signal; `signal_low10` = min low of last 10 sessions at signal.
- **Watch:** scan sessions idx+1 … idx+EXPIRY (D1). *Touched* when a bar's low ≤ broken_high
  (exact; D1 buffer alternative). *Confirmed* at the first later bar j (after a touch) with
  close > broken_high **and** `_passes_common_safety(bars, j)` **and**
  close ≥ signal_low10 **and** healthy regime at j.
- **Investable:** entry via `simulate_trade` at confirm idx j (entry next open — D4),
  regime_label/rs_score recomputed at j, portfolio policy gates still apply downstream.
- Counters: `staged_candidates`, `staged_watch_touched`, `staged_investable`
  (simulated non-None), plus standard raw/simulated funnel keys (raw = candidates).
  Zero `staged_investable` over the whole evaluation ⇒ funnel flag
  `staged_zero_firing: true` (acceptance failure evidence, not a crash).
- Cooldown: after a simulated trade, cooldown to its exit idx (existing collect semantics);
  unconfirmed candidates simply expire.

### 3.6 `portfolio reconcile-paper` (read-only, going-forward)
- CLI: `portfolio reconcile-paper --storage-root ROOT --account ID [--output json|table]`.
  One login via `_open_client`; requires `Section.TRADES` capability (else
  `SECTION_UNSUPPORTED`). Fetches **trades only** (no holdings fetch — legacy holdings
  never enter scope).
- Planned entries: retained paper records via `paper_tracking._load_existing_events`
  filtered to `entry_session == today (Asia/Kolkata)`; planned price =
  `open_next_session_entry` when present else `entry_price_inr` (labelled `planned_source`).
- Fills: BUY trades aggregated per normalised symbol (strip `-EQ`, upper):
  VWAP = Σ(price·qty)/Σqty. Match by normalised symbol.
- Output `portfolio-reconcile-paper@v1`: `{account_id, broker, retrieved_at, entry_session,
  matched: [{symbol, planned_price_inr, planned_source, fill_vwap_inr, slippage_bps,
  filled_qty}], missed_planned: [symbols], unmatched_fills: [symbols], limitations:
  [BROKER_READ_ONLY, POINT_IN_TIME_SNAPSHOT, GOING_FORWARD_ONLY]}`.
  `slippage_bps = (fill − planned)/planned·10000` (planned ≤ 0 ⇒ row labelled
  `PLANNED_PRICE_UNAVAILABLE`, excluded from bps math). Exit codes per portfolio conventions.
- Tests: fake connector trades + injected paper records (monkeypatched loader) covering
  matched/missed/unmatched/-EQ/sell-side-ignored/VWAP aggregation; CLI wiring one-login test.

### 3.7 CLI (walkforward)
New flags: `--require-top-sector-pct` (float, default None; validate 0 < P ≤ 100),
`--breakeven-at-r` (float, default None; validate finite > 0). New strategies join
`STRATEGY_DESCRIPTIONS` (descriptions state definitions + fail-closed history).
`run_walkforward_evaluation` gains keyword-only `require_top_sector_pct=None`,
`breakeven_at_r=None`; sector map loaded when gate on or always for tagging when
`risk_policy is not None` (tagging mirrors sector_map availability today; when gate off
and no policy, percentile stays None — documented).

## 4. Adversarial matrix (tests-first)

| Case | Expected |
|---|---|
| Stage2 at idx 250 vs 251 (base breakout both) | 250 → no trade + insufficient counter; 251 → evaluated |
| sma200 falling / close ≤ sma150 / below 0.75×252-high | no signal |
| Dry-up equality (prior5 == vol_sma50_prev) / surge exactly 1.25× | dry-up False (strict <); surge True (≥) |
| Sector gate boundary percentile == 100−P | admitted; just below → dropped + funnel count |
| Single-industry universe percentile | 100.0 (only industry is top) |
| Unmapped symbol with gate on | dropped (fail-closed), percentile None |
| Breakeven: arm bar also hits stop | no ratchet (trade exits at stop that bar) |
| Breakeven: gap through ratcheted stop next open | GAP_STOP at open |
| Breakeven off (None) | identical outcomes to baseline fixtures |
| Staged: touch without later close-above within expiry | expires, no trade, counters honest |
| Staged: close-above before any touch | not confirmed (touch required first) |
| Staged: confirm bar safety fails | that bar skipped, later bars in window may confirm |
| Staged: zero confirmations over window | `staged_zero_firing=true`, zero investable trades |
| Reconcile: -EQ planned vs plain fill symbol (and vice versa) | matched |
| Reconcile: SELL fill only / planned ≤ 0 / no trades capability | ignored / labelled / exit 1 |

## 5. File ownership

Edit: `historical_evaluation/walkforward_eval.py` (series fields, stage2 signal, sector
ranking/gate, ratchet, staged variant, funnel counters, CLI), `portfolio/cli.py`
(reconcile subcommand), `tests/historical_evaluation/test_walkforward_eval.py`,
`tests/portfolio/test_portfolio_heat.py` (reconcile tests) or new
`tests/portfolio/test_broker_reconcile.py`, `docs/agent-usage.md` (walkforward flags +
reconcile row), this plan, affected manifests (audit first; edited modules may be unbound).
Untouched: `portfolio_risk.py` semantics, `market_data/` scan/premarket, `portfolio/heat.py`,
desktop/MCP (additive JSON only).

## 6. Acceptance evidence (PRD §5 rows 4, 5-reconcile, 6)

Row 4: synthetic causal tests per §4 (stage2 boundaries, sector PIT rank, k+1 ratchet,
staged zero-firing guard). Row 5 reconcile part: fake-connector tests per §3.6.
Row 6: A/B table (§11) comparing baseline vs stage2 vs sector-gated vs breakeven vs staged
on 2023–2026 nse-bhavcopy with funnel retention — **promotion to live scan is out of scope**
for PR 3 regardless of outcome. Default-flag (all new features off) outcomes byte-identical
to post-PR2 baseline fixtures.

## 7. Review ownership & gates

Coordinator: implementing session. Independent functional/domain + security/privacy
reviewers (separate AI sessions, read-only) on exact committed bytes; coordinator
re-verifies SHA/tree/clean before/after. Gates: focused suites, ruff clean,
`uv run pyright` 0, **vulture clean** (CI gate that bit PR 2), manifests fixpoint,
hosted CI green before merge.

## 8. Pause conditions

Owner decisions D1–D4 (§9); any need to change frozen policy outcomes or live-scan behaviour;
evidence that staged predicates cannot be made causal/deterministic from daily bars;
scope creep toward live promotion or PR 4+ territory; review/release boundaries.

## 9. Owner decisions (RESOLVED 2026-12-11, all as recommended)

- **D1 — Staged retest definition:** recommended exact touch (low ≤ broken_high) + later
  close above within **10 sessions**. Alternatives: 5 sessions; 2% buffer touch within 10.
- **D2 — Sector ranking basis:** recommended ret20-percentile primary (ret60/%above50
  reported as tags). Alternative: composite mean-rank of the three.
- **D3 — Sector grouping source:** recommended static current universe map, limitation
  labelled in report assumptions (returns themselves are point-in-time). Alternative:
  defer the sector gate until point-in-time industry snapshots exist.
- **D4 — Staged entry timing:** recommended next-open entry after confirmation (sim
  convention everywhere). Alternative: confirmation-session close entry.

**Resolved 2026-12-11:** D1 exact touch + close back above within 10 sessions;
D2 ret20-percentile primary ranking; D3 static industry map with labelled
limitation; D4 next-open entry after confirmation. Owner approval to proceed to
tests-first implementation recorded; the goal pauses again at review/release per §8.

## 10. Non-goals restated

No live promotion of any variant, no default enablement, no staged-label changes to the
live policy outcomes, no ICT/SMC/crypto/F&O/intraday/leverage, no order/GTT mutation,
no historical fill reconstruction (going-forward only).

## 11. Implementation + A/B evidence (2026-12-11, pending review)

Implemented per §§3–6: sma150/200 series; `vcp_stage2_vol` fail-closed below
252 bars (`insufficient_history_stage2` funnel counter: 314 in the A/B window);
point-in-time industry ret20 percentiles tagged on every simulated trade with
opt-in `--require-top-sector-pct` gate; causal `--breakeven-at-r` ratchet
(next-session activation, gap/ambiguous precedence preserved);
`leadership_20d_staged` lifecycle (687 candidates → 505 touched → 199
investable in the regenerated base run, zero-firing flag wired); `portfolio
reconcile-paper` (one login, trades-only, going-forward symbol matching).
Gates: focused suites green (historical_evaluation + portfolio + pass_report +
premarket + daily-scan + registry selections), ruff clean, full `uv run
pyright` 0 errors, vulture clean, manifests fixpoint-clean. No live broker
call was made (fake connectors only); no variant is promoted live by this PR.

A/B evidence (nse-bhavcopy, requested 2023-01-01–2026-11-30 with artifacts
recording the effective window 2023-01-02–2026-12-10, 1% risk, 10 slots, fixed
scaling; baseline = same code with each toggle off). Overall PF/win are from
signal generation (identical across BASE/BREAKEVEN; SECTOR50 drops trades
pre-simulation-count so raw counts rise via cooldown semantics — gate-dropped
trades set no cooldown, by design):

| Strategy | BASE ret / maxDD / taken | SECTOR50 ret / maxDD / taken | BREAKEVEN1.5 ret / maxDD / taken |
|---|---|---|---|
| leadership_20d_bo_filtered | −14.66% / −39.96% / 202 | −6.36% / −39.83% / 189 | −18.05% / −42.34% / 203 |
| leadership_20d_ext15 | −10.30% / −36.90% / 203 | −7.77% / −38.66% / 188 | −14.70% / −39.99% / 203 |
| vcp_tight_20d | +3.10% / −29.00% / 138 | −2.26% / −25.55% / 120 | +0.85% / −30.67% / 138 |
| vcp_stage2_vol | −8.68% / −18.90% / 75 | −8.59% / −17.56% / 57 | −10.63% / −20.63% / 75 |
| leadership_20d_staged | +15.79% / −10.63% / 123 | +18.28% / −9.66% / 113 | +15.03% / −10.29% / 123 |
| legacy_21d_bos | −1.83% / −29.48% / 156 | −3.20% / −28.27% / 143 | −4.43% / −31.41% / 158 |
| leadership_20d_bo | −16.51% / −43.21% / 183 | −9.02% / −38.76% / 168 | −21.45% / −46.58% / 185 |
| leadership_60d_ext15 | −6.49% / −33.72% / 165 | −10.83% / −40.24% / 148 | −10.37% / −36.47% / 165 |

Readings (hypotheses, not promotions; numbers regenerated on the fix-round
code — sector alignment and same-bar staged exclusion changed both the
SECTOR columns and staged rows vs the first A/B): staged lifecycle remains
the standout (687 candidates → 505 touched → 199 investable; overall
PF 1.13, portfolio SQN 1.12 base / 1.34 sector-gated) — confirmation-timed
entry beats next-open entry on the same base signals;
Stage-2 template as frozen underperforms plain VCP on this window;
breakeven-at-1.5R degrades return on every listed strategy here and worsens
maxDD on all but staged (marginally better); sector gate is mixed
(helps filtered/ext15/staged/lead20 on return, hurts vcp/stage2/legacy/60d).
Survivorship-biased universe and single-window caveats from Plan 92 §11 apply
unchanged. Live promotion of any variant needs a separate owner decision +
live-label implementation; none is taken here.
