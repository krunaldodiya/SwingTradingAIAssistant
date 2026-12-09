# PRD: Portfolio Risk Controls, Regime Policy, and Event Blackout

Status: **Proposed (provisional defaults, owner-adjustable)**
Date: 2026-12-09
Base Revision: `165b0a6` (`main`, post-PR #495)
Owner: Repository Owner (`krunaldodiya`)
Scope: Deterministic portfolio-level risk evidence for the 10-slot swing evaluator: explicit regime policy, sector cap, correlation cap, portfolio heat, and earnings/catalyst blackout. Research-only; no order placement or capital execution.
Governing Policy: [`docs/mandatory-agent-instructions.md`](../mandatory-agent-instructions.md), [`docs/architecture-freeze-v1.md`](../architecture-freeze-v1.md), and the accepted risk direction in [`docs/notes/2026-08-07-research-vision-validation-and-instrument-extensibility.md`](../notes/2026-08-07-research-vision-validation-and-instrument-extensibility.md).
Builds On: [`docs/prd/2026-12-08-discovery-quality-regime-gating-and-portfolio-eval-prd.md`](2026-12-08-discovery-quality-regime-gating-and-portfolio-eval-prd.md) and [`docs/prd/2026-12-08-multi-year-daily-downloader-and-hybrid-eval-prd.md`](2026-12-08-multi-year-daily-downloader-and-hybrid-eval-prd.md).

---

## 1. Problem Statement

The corrected 2023–2026 reports showed that the 10-slot portfolio is exposed to risks that the current evaluator does not model:

1. **Incomplete regime gating.** `legacy_21d_bos` and unfiltered `leadership_20d_bo` take trades in `WEAK_OR_DETERIORATING` and `EXTENDED_HIGH_BREADTH` regimes. The strategy-level `regime_actionability` tag exists in discovery, but the evaluator does not enforce it consistently.
2. **Sector concentration.** The slot cap limits total positions, not industry exposure. A single sector reversal can fill the book and dominate the monthly return.
3. **Correlation concentration.** Several high-RS names can be the same underlying trade. The evaluator has no pairwise correlation guard.
4. **No portfolio heat budget.** Each trade risks 1% or 2%, but the evaluator does not state or enforce the maximum aggregate open risk.
5. **No event blackout.** Breakouts immediately before results or corporate events carry the largest overnight gap risk and are currently allowed.
6. **Unreported rejection causes.** A skipped signal is currently attributed only to the slot cap. The owner cannot tell whether regime, sector, correlation, heat, or an event block removed it.

The accepted project direction already states that portfolio heat, concentration, gaps, costs, slippage, and drawdown require deterministic, versioned risk evidence, and that exact limits require an approved risk specification. This PRD is that specification.

## 2. Goals and Non-Goals

### Goals

1. Make the regime policy explicit and enforceable for every strategy.
2. Enforce a configurable sector cap on concurrent positions.
3. Enforce a configurable correlation cap against open positions.
4. Enforce a configurable portfolio-heat cap.
5. Implement an earnings/catalyst blackout with explicit evidence provenance.
6. Report every rejection reason at signal and monthly level.
7. Re-run 2023–2026 and compare baseline vs hardened results before deleting any report.

### Non-Goals

- No live order placement, broker mutation, or capital sizing execution.
- No fabricated earnings dates, sector labels, or historical membership.
- No threshold tuning on the same window used for final acceptance without an out-of-sample split.
- No change to frozen eligibility/policy contracts.

## 3. Provisional Defaults (owner-adjustable)

These values are proposed to make the implementation testable. They are configuration defaults, not permanent policy until the owner accepts them.

| Control | Default | Meaning |
|---|---|---|
| Regime policy | `MANDATORY` | Momentum strategies may enter only in `HEALTHY_RECOVERY_THRUST`; other regimes block. |
| Research override | `--allow-unfiltered` | Explicitly restores legacy behaviour and must be recorded in report provenance. |
| Sector cap | `2` | Maximum concurrent positions in one industry. |
| Correlation lookback | `60` sessions | Daily close-to-close returns used for pairwise correlation. |
| Correlation cap | `0.85` | Reject a candidate whose correlation with any open position is at or above this value. |
| Portfolio heat | `20%` of current equity | Sum of open per-trade risk. At 1% risk this allows 10 slots; at 2% it allows 10 slots at the boundary. |
| Earnings blackout | `3` sessions | Block entries from 3 sessions before the event through the event session. |
| Event evidence | `FAIL_CLOSED_WHEN_ENABLED` | If blackout is enabled and event evidence is unavailable, block and record `EVENT_EVIDENCE_UNAVAILABLE`. |
| Blackout default | `OFF` until retained event coverage exists | When disabled, reports record `EARNINGS_BLACKOUT_DISABLED`, not a false claim of safety. |

## 4. Functional Requirements

### 4.1 Regime policy

- Define `RegimePolicy` with `ALLOWED`, `CAUTION`, `BLOCKED`.
- Map evaluator regimes:
  - `HEALTHY_RECOVERY_THRUST` → `ALLOWED`
  - `EXTENDED_HIGH_BREADTH` → `CAUTION`
  - `WEAK_OR_DETERIORATING` → `BLOCKED`
  - `UNKNOWN` → `BLOCKED`
- Default `MANDATORY` gating: `CAUTION` and `BLOCKED` reject entries for momentum strategies.
- `--allow-unfiltered` explicitly bypasses gating for research comparison and records this in `execution_assumptions`.
- Every rejected signal records `regime_rejection` with the measured regime.

### 4.2 Sector cap

- Load industry mapping from retained universe CSV (`Industry` column) or the existing industry mapping artifact.
- Maintain concurrent industry counts during portfolio simulation.
- Reject an entry when the industry count is already at `max_sector_positions`.
- Record `sector_cap_rejection` with industry, current count, and cap.
- Missing industry classification fails closed for the sector cap, but must not silently invent a sector.

### 4.3 Correlation cap

- Build 60-session daily return series for each symbol from retained adjusted bars.
- On entry, compute Pearson correlation with every currently open position over the overlapping lookback.
- Reject when any correlation is `>= max_correlation`.
- Record `correlation_cap_rejection` with the offending symbol and measured correlation.
- Insufficient return history fails closed only when the cap is enabled; report `CORRELATION_UNAVAILABLE`.

### 4.4 Portfolio heat

- Open heat = sum of each open position's entry risk as a fraction of equity.
- Reject an entry when adding it would exceed `max_heat_pct`.
- At 1% risk and a 20% cap, the slot cap binds first for 10 positions.
- At 2% risk and a 20% cap, 10 positions sit exactly at the boundary; any additional risk is blocked.
- Record `heat_cap_rejection` with current heat, candidate heat, and cap.

### 4.5 Earnings/catalyst blackout

- Read retained event/earnings evidence by symbol and session.
- If enabled:
  - block entries in `[event_date - blackout_sessions, event_date]`.
  - if evidence is missing, block and record `EVENT_EVIDENCE_UNAVAILABLE`.
  - record evidence identity, event date, and decision.
- If disabled:
  - record `EARNINGS_BLACKOUT_DISABLED` and do not claim event safety.
- Never fabricate an event date or infer one from price action.

### 4.6 Reporting

Signal detail adds:
- `regime_policy`
- `regime_decision`
- `sector`
- `sector_count_at_entry`
- `sector_cap`
- `max_correlation_observed`
- `correlation_cap`
- `portfolio_heat_before`
- `portfolio_heat_after`
- `heat_cap`
- `event_blackout_state`
- `event_evidence_identity`
- `rejection_reason`

Monthly reports add counts and net R for:
- `skipped_slot_cap`
- `skipped_regime`
- `skipped_sector_cap`
- `skipped_correlation_cap`
- `skipped_heat_cap`
- `skipped_event_blackout`
- `skipped_unknown_event_evidence`

## 5. Implementation Slices

### Slice 2A — Regime, sector, correlation, heat

- Add policy/config types to `walkforward_eval.py` and `portfolio_report.py`.
- Extend `simulate_portfolio` and month-folder simulation with cap state.
- Add CLI flags and provenance.
- Add unit tests for each cap boundary, cap-plus-one, missing mappings, and override behavior.
- Re-run 2023–2026 and produce comparison.

### Slice 2B — Event blackout

- Add an evidence resolver interface for retained event/earnings data.
- Implement fail-closed and disabled states with provenance.
- Add tests for inside-window, outside-window, unknown evidence, and override.
- If retained event coverage is unavailable for 2023–2026, mark those months `EVENT_EVIDENCE_UNAVAILABLE`; do not block code delivery.

### Slice 3 — Point-in-time membership (software only)

- Add snapshot selection per evaluated period.
- If snapshots are unavailable, fall back to the current snapshot and keep `CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED`.
- Data acquisition remains a separate non-blocking prerequisite.

## 6. Acceptance Criteria

- [ ] No strategy takes a blocked-regime entry without explicit override.
- [ ] Sector cap, correlation cap, and heat cap are never exceeded.
- [ ] Each rejection is visible in signal JSON, signal Markdown, and monthly summary.
- [ ] Missing sector/correlation/event evidence fails closed when the relevant control is enabled.
- [ ] Disabled controls are reported as disabled, never as safe.
- [ ] `--allow-unfiltered` restores legacy behaviour and is visible in provenance.
- [ ] 2023–2026 baseline vs hardened comparison is generated.
- [ ] ruff, pyright strict, full tests, and 87% branch coverage pass.
- [ ] No live order placement, broker mutation, or advisory language.

## 7. Verification Matrix

| Scenario | Expected |
|---|---|
| Entry in `WEAK_OR_DETERIORATING` | Blocked with `REGIME_BLOCKED`; no trade. |
| Entry in `EXTENDED_HIGH_BREADTH` | Blocked under mandatory policy; `REGIME_CAUTION`. |
| `--allow-unfiltered` | Trade allowed; provenance records override. |
| 3 positions already in one industry, cap 2 | Fourth blocked with `SECTOR_CAP`. |
| Correlation 0.90 with open position, cap 0.85 | Blocked with `CORRELATION_CAP`. |
| Open heat 19.5%, candidate 2% | Blocked with `HEAT_CAP`. |
| Missing industry mapping | `SECTOR_UNAVAILABLE`; fail closed. |
| Event 2 sessions away, blackout 3 | Blocked with `EVENT_BLACKOUT`. |
| Event evidence missing, blackout enabled | Blocked with `EVENT_EVIDENCE_UNAVAILABLE`. |
| Event evidence missing, blackout disabled | Allowed; `EARNINGS_BLACKOUT_DISABLED` recorded. |

## 8. Benefits

- Drawdowns become attributable to strategy edge, not accidental concentration.
- The 2% risk rule is enforced at portfolio level, not only per trade.
- Regime failures are explicit rather than hidden in averages.
- Event-gap risk is either controlled or explicitly declared unmodeled.
- The owner can compare baseline and hardened results with the same reporting contract.

## 9. Risks and Trade-offs

- Fewer trades, lower headline returns, and more skipped winners.
- Sector/correlation caps may be too tight for concentrated sectors.
- Event evidence may be unavailable for historical periods; the code must say so rather than fabricate.
- Default thresholds require owner acceptance before they become strict policy.
