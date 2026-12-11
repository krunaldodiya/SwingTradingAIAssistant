# Plan 94: Forward paper test — staged lifecycle + dynamic scaling books (PR 4)

Status: **FROZEN by owner direction 2026-12-11 (shorter bar: 15 staged trades or 30 sessions, PF ≥ 1.10; no questionnaire — owner present and directed "lets go with paper trading, keep it shorter")**
Date: 2026-12-11
Governing PRD: `docs/prd/2026-12-09-institutional-swing-risk-and-execution-prd.md` (Slice 3 staged experiment, Plan 92 §7.9 staged decision, Plan 93 §3.5 predicates)
Issue: #524
Base: `main` @ `0de372a7860788c198a08e1000dcf0b223cedf6c` (PR #523 merged); branch `feat/paper-staged-test`
Risk tier: **R3** (offline paper research; no live broker path — dual independent review still applied)

## 1. Problem

Two owner decisions are pending live evidence: (a) whether the staged
candidate→watch→investable lifecycle (sim-proven in Plan 93 §11) should become a live
report label, and (b) whether dynamic scaling (PR 2, opt-in) should ever become default.
Neither can be answered from backtests alone — both need a forward, paper-only test on
live daily data with pre-registered pass bars. The strict live `QUALIFIED` label has
never fired (0 in 27 retained passes), so the staged track is the candidate buy path
under test, on paper only.

## 2. Scope

In: `market_data/staged_paper.py` (state store + transitions + scoreboard + pass-bar),
`market-data staged-paper-update` CLI, daily-scan plumbing (update step before pass_report,
never fails the pass), pass_report scoreboard section (read-only render of the store's
scoreboard artifact), tests.
Out: any real orders/GTT changes, live promotion of staged/dynamic behaviour, changes to
frozen policy outcomes, ICT/SMC/crypto/F&O/intraday.

## 3. Frozen contracts

### 3.1 Store
`<storage-root>/staged-paper-v1/state.json` (schema `staged-paper@v1`): records keyed by
deterministic candidate id `sha256(symbol|event_session|provider)[:32]`; each record:
symbol/isin/exchange/provider, event_session, broken_high_inr, signal_low10_inr,
stop_reference_inr (all decimal strings), state (`WATCH`|`CONFIRMED`|`EXPIRED`),
touched_session, confirm_session, staged_entry {session, price_inr} | null,
dynamic_scale (float|None, set at confirmation), baseline/staged/dynamic outcomes
({status, net_r float|None, exit_session} | nulls while open). Writes are atomic
(temp file + replace) under `StorageRootLease`; lease-busy or unreadable store degrades
to an explicit `UNAVAILABLE` scoreboard section — never a crash, never a half-write.
Re-running the same session is idempotent (deterministic replay from bars).

### 3.2 Watch creation (from today's scan, once per candidate)
Candidates = scan `RESEARCH_CANDIDATE` rows with `setup_direction == "UP"`, safety
eligible, and present broken-high/stop/event fields (invalid rows skipped + counted).
`signal_low10` = min low of the 10 sessions ending event_session from retained bars.
Seed evaluation immediately replays bars event+1…session so touches/confirms that
already happened are captured causally (never future bars).

### 3.3 Transitions (per bar, strictly after event, ≤ session, expiry = event_idx+10)
- *Touched:* first bar with low ≤ broken_high.
- *Confirmed:* first later bar (strictly after touch bar) with close > broken_high,
  sim-safety proxy (price ≥ ₹50, 20-session median turnover ≥ ₹25 Cr, no single-day
  move > 35% in last 20 — same thresholds as walkforward `_passes_common_safety`),
  close ≥ signal_low10, and live-healthy regime that date
  (scan breadth: pct_above_sma50 < 55 and delta_5d_above_sma20 ≥ 0; missing scan ⇒ not healthy).
- *Investable:* confirmation creates the staged paper entry at the **next bar's open**
  (pending until that bar exists ≤ session). Expiry without confirmation ⇒ `EXPIRED`.

### 3.4 Outcome evaluation (identical rules for all three books)
Records are evaluated with the existing `paper_tracking._evaluate_forward_trade`
(close-based invalidation, 2R target, horizon rules) on bars sliced ≤ session:
- **Baseline book:** every watch candidate, entry = open of first bar after event, stop = stop_reference.
- **Staged book:** confirmed candidates only, entry = open after confirmation bar, same stop.
- **Dynamic book:** staged entries with risk scaled at entry by PR2 rules mapped live:
  healthy regime at entry date → 1.0; `EXTENDED_FROTHY` + tight (extension ≤1.5 ATR20 and
  5-session range/ATR20 ≤0.90 at confirmation) → 0.5; otherwise excluded (scale 0).
  Extension/contraction computed from retained bars at confirmation.
Book stats per book: trades (entries), closed, win%, PF (closed R), total R,
compounded return % (1% base risk × scale, compounded in exit order), max drawdown %
of that curve. Open trades count as trades but not closed/PF.

### 3.5 Pass bar (owner-shortened, frozen before first forward data)
Status computed in `evaluate_pass_bar(scoreboard, session_count)`:
`IN_PROGRESS` until **both** staged closed trades ≥ 15 **and** retained sessions ≥ 30;
then `PASS` iff staged PF ≥ 1.10 **and** staged return > baseline return **and**
staged maxDD ≥ baseline maxDD (less negative); else `FAIL`.
Dynamic book is reported for information; widening/narrowing the bar later is a new
owner decision recorded here, never retroactive.

### 3.6 CLI & plumbing
`market-data staged-paper-update --storage-root ROOT [--date YYYY-MM-DD] [--provider P]
--output json` — loads that date's scan page (latest ≤ date when omitted), retained bars
and per-date regime inputs, updates the store under lease, prints the update summary +
scoreboard, writes `staged-paper-v1/scoreboard.json`. Exit 0 even when degraded
(`status: UNAVAILABLE` + warning) so the daily pass never fails because of paper tracking;
exit 2 only for invalid arguments (non-absolute root, bad date).
Daily scan script runs it before pass_report with output to
`$LOG/staged-paper-$STAMP.json` (failure logged, pass continues).
`pass_report` reads `scoreboard.json` read-only when present and renders a
"Staged paper test (fake money)" section with per-book stats and pass-bar status;
absent ⇒ section omitted (byte-identical legacy output).

## 4. Adversarial matrix (tests-first)

| Case | Expected |
|---|---|
| Touch then close-above next bar (healthy) | CONFIRMED, entry next open |
| Touch+close-above same bar | not confirmed that bar; later close-above confirms |
| No touch within 10 sessions | EXPIRED; baseline book still evaluated |
| Confirm bar safety fail (move >35%) | skipped, later bars may confirm |
| Confirm bar regime missing/unhealthy | skipped (fail-closed) |
| Rerun same session twice | identical state/counts, created=0 second run |
| Lease held by another process | UNAVAILABLE, state file unchanged |
| Malformed state file | UNAVAILABLE scoreboard, no crash, no partial write |
| Dynamic: frothy+tight at entry | scale 0.5 in dynamic book |
| Dynamic: frothy non-tight / weak regime | excluded from dynamic book |
| Pass bar: 14 closed trades | IN_PROGRESS regardless of PF |
| Pass bar: 15 closed, PF 1.10, beats baseline return+DD | PASS |
| Pass bar: 15 closed, return ≤ baseline | FAIL |

## 5. File ownership

New: `src/swing_trading_ai_assistant/market_data/staged_paper.py`,
`tests/test_staged_paper.py`, this plan. Edit: `market_data/cli.py` (subcommand),
`scripts/pass_report.py` (scoreboard render), `scripts/daily_after_close_scan.sh`
(update step), `docs/agent-usage.md` (row + paragraph), manifests if bound (audit).
Untouched: scan/policy logic, paper_tracking records semantics (reused evaluator only),
broker/heat paths, desktop/MCP.

## 6. Acceptance evidence

Focused suites (new module + pass_report + daily-scan runner), ruff clean, full
`uv run pyright` 0, vulture clean, manifest audit clean, independent R4 reviews
APPROVE on exact bytes, hosted CI green. Live forward accumulation begins only
after merge (first real update runs in the next daily pass); the pass-bar verdict
itself is reached weeks later by the unattended daily scan — this PR delivers the
instrument, not the verdict.

## 7. Review-fix addendum (2026-12-11, pre-merge)

R4 functional BLOCK fix: `session_count` now counts **distinct forward update
sessions persisted in the store** (`update_sessions`), never full retained bar
history — the sessions arm of §3.5 binds from the first forward run. Security
minors fixed in the same round: deeply-nested corrupt JSON degrades to
`UNAVAILABLE` (RecursionError guarded), and the atomic writer now uses
O_EXCL|O_NOFOLLOW|O_CLOEXEC 0600 + fsync. Live-mirror definitions are pinned as
implemented: safety uses upper-median turnover and 20 in-window moves with the
walkforward thresholds, without the sim 119-bar prerequisite (scan eligibility
already gates on full retained history); dynamic extension is measured vs the
signal broken-high and contraction includes the confirmation bar. PF uses a
documented all-wins sentinel (no losses); entries at/below stop record
`INVALID_RISK` instead of staying silently pending; pass_report labels a
scoreboard whose session differs from the report session as stale. `skipped_invalid`
counts only malformed candidate rows (`skipped_filtered` counts direction/safety
exclusions).
