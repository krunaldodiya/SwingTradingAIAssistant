# Verified 4-session portfolio review and manual basket preparation

21 December 2026 IST · Implementation scope · [Governing issue](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/561) · [Long-horizon research PRD](2026-12-15-long-horizon-swing-research-prd.md) · [Verified portfolio quantities](2026-12-20-verified-portfolio-quantities.md)

**Decision.** Implement a private, on-demand review for the original Nifty 500 Selective Sizing strategy using four rotating allocations. Show a timestamped review of all holdings, up to ten shortlisted candidates, off-list strategy actions, the active allocation and a human-readable table for manual entry in Angel One. Support one-time account setup and repeatable refreshes without repeated manual configuration. Keep all real trading manual and keep private account records out of Git, chat, logs and CI.

**Authority and boundaries.** This scope is authorized for implementation under issue #561. It preserves existing ranking, retention, exposure, fee, participation, stop and sale rules; leaves scheduled Rank-First Daily, default profiles and timers unchanged; and grants no live trading approval. No automated order placement, external basket scripts, browser trading automation, order files or GTT changes are implemented or invoked. The requested research profile has no live approval. Network cost remains zero: the owner manages permitted SmartAPI registration updates manually, and no paid IP, server or automated IP updater is requested.

## Start and merged dependencies

Start from `origin/main`. Read `AGENTS.md`, `docs/mandatory-agent-instructions.md`, issue #561, `docs/prd/2026-12-20-verified-portfolio-quantities.md` (especially sections 3, 4, 6 and Q01–Q11), `docs/prd/2026-12-15-long-horizon-swing-research-prd.md` and `research/rotation_challenger/broker_context.md`.

Dependencies present on the starting `origin/main` include: the read-only Angel One client and portfolio records (`src/swing_trading_ai_assistant/portfolio/`); the manual broker context, handoff, review, participation, close-scenario, session-scenario and current/daily readers (`research/rotation_challenger/broker_*.py`); the isolated paper ledger and planner (`delivery_session_ledger.py`, `delivery_session_plan.py`, `delivery_paper_preview.py`); the original four-phase rotation schedule (`rotation.PHASES = (0, 5, 10, 15)`); the Selective Sizing reference/preview modules (`delivery_selective_preview.py`, `delivery_selective_reference.py`, `delivery_selective_signal_audit.py`); and the retained public history adapters used by those modules.

Unmerged or external dependencies remain explicit:
- The configurable rotation-allocation comparison worktree/PR #566 is separate and unmerged; it is not modified here. The original four-allocation Selective Sizing reference is reproduced from the retained four-phase rules and the existing Selective preview/reference modules; no alternative algorithm is silently substituted.
- Complete corporate-action coverage source contract is unavailable; current feeds provide positive warnings only. Missing coverage blocks dependent quantities and retains warnings.
- Complete broker payout semantics, standing-instruction/cancellation readback, settlement statements, real opening-inventory attribution and real account evidence require authorized private sources. Until available, synthetic fixtures prove the logic and blocked paths; no real claim is inferred.
- Real-time prospective Q11 observations require an authorized live-market and broker read; unavailable evidence remains pending rather than fabricated.

## Implementation sequence

### 1. Establish ownership and opening inventory

Show a proposed opening inventory for owner confirmation once. Bind the opening state to the confirmed account, policy version, source receipts and session. Mark pre-existing manual holdings and manual GTT instructions as externally managed. Preserve settlement, locks, pending orders, committed cash, issuer and sector exposure. Never generate strategy sales or additions against external lots. Reconcile strategy plus external lots to the broker by account and security. Keep ambiguous manual fills unassigned pending evidence. Cover overlapping issuers, partial sales and manual trades after initialization in tests.

### 2. Verify delivery cash

Use the registered read-only adapter. Reconcile funds, net, payouts, unsettled credits, reservations, fees and blocked amounts against documented broker semantics. Never double-deduct or use borrowed funds. Recheck open orders, positions, trades, holdings and GTT list/detail including pagination. Distinguish confirmed empty, null, failed and truncated responses using the provider contract. An unclear payout or instruction requires an explicit resolution path. Return a checklist of evidence needed, acceptable dated sources and retry conditions. Never infer available capital from a balance alone.

Use 100% of verified available delivery cash for the opening strategy budget across the four allocations. A fresh account initially reviews 25%. The separate 95–100% first-batch pooled experiment remains research and is not used by this review.

### 3. Initialize and persist the ledger

Split verified opening integer paise across four equal allocations, distributing any remainder in rotation order (for example ₹10,00,000 gives ₹2,50,000 each; ₹10,00,000.03 gives the first three one extra paisa). Review one allocation per eligible trading session. Repeated requests, holidays, retries and restarts must never advance rotation twice. Follow existing missed-session rules. Apply documented settled deposits and withdrawals once, preserving invested lots and using explicit transfer allocations. Never reset from a new displayed balance. Use atomic writes, replay checks and duplicate-event protection.

### 4. Verify market evidence

Reuse `broker_now.py`, `broker_daily.py`, `broker_handoff.py`, `broker_context.py`, `broker_close_scenario.py` and `broker_session_scenario.py` under `research/rotation_challenger`. Use the latest completed exchange session with its dated ranking. After close require that session's scan. During market hours retain the completed ranking, refresh bid/ask and validate time, instrument, series, trading status, circuit limits and original price ceiling. Expire pre-open counts at open. Keep an independent request separate from missing scheduled decisions. Check corporate actions for candidates, existing holdings and affected securities including revisions and cancellations. A lookup with no event alone cannot prove coverage. Preserve per-stock warnings. Document unavailable source contracts.

### 5. Reproduce Selective Sizing

Compare to the original four-session Selective Sizing reference at both modeled costs using identical inputs. Verify the required 252-session history and exposure decisions. If history is insufficient, disclose it and withhold dependent quantities. Do not substitute paper balances, pooled sizing or equal-weight cash arithmetic. Enforce liquidity, whole shares, tick rules, original limits, concentration and fee-inclusive affordability. Separate target shares, requested change, volume-limited quantity and resulting holdings. Recheck account and market evidence before display. Any conflicting refresh invalidates prior quantities.

### 6. Manual review and simulated execution

Display IST request time, ranking date, quotes, expiry, cash reconciliation, allocation, symbol, ownership, current shares, buy/add/hold/trim/exit, proposed change, resulting quantity, limit, cost and reason. Separate verified, illustrative, blocked and simulated rows. Unknown quantities stay null; zero requires completed assessment. Keep manual positions visible. Simulate submission, rejection, partial fills, cancel, unknown status, retry, settlement and restart. Only reconciled fills change holdings. Never infer a fill from an acknowledgement. Reconcile real manual activity via authorized read-only evidence with explicit strategy attribution.

### 7. Future execution readiness

Document gaps for a separately approved live milestone: registered static IP, broker permissions, fresh exact-basket approval, duplicate prevention, stale-price invalidation, stop controls and reconciliation. Do not implement or invoke live order placement, external basket scripts, browser trading automation, order files or GTT changes. If API access is unavailable, show the reason and allow a dated statement review with clear freshness limits. Never present stale data as a live assessment.

## Network decision

The owner manages permitted registration updates manually. No paid IP, server or automated IP updater is requested. This does not block offline development or simulation. Follow Angel One registration rules and update limits; do not treat a changing public address as a registered static IP. If access is unavailable, identify the affected function and retain manual review. Never use an order to test connectivity.

## Acceptance matrix

The acceptance evidence must cover every handoff requirement:
- **R4P-01 Cash split and rotation:** ₹10,00,000 verified opening cash produces four ₹2,50,000 allocations; ₹10,00,000.03 gives the first three one extra paisa; full, sparse and empty scans; day 5 returns to allocation 1; changed prices; repeated refresh produces no duplicate funding; repeated holiday/restart requests never advance twice.
- **R4P-02 Ownership and external lots:** proposed opening inventory confirmed once; pre-existing manual holdings/GTT marked externally managed; overlapping issuers, partial sales and manual trades after initialization reconcile; no strategy sale or addition against external lots; ambiguous fills remain unassigned.
- **R4P-03 Delivery cash and evidence:** funds/net/payout/unsettled/blocked/reservation reconciliation; unknown payout blocks; duplicate deposit rejected; settled changes applied once; 1-paisa and 1-share mismatches, unknown GTT, unsettled-only positions, payout ambiguity, missing/truncated/error responses distinguished from confirmed empty.
- **R4P-04 Market evidence:** latest completed session and missing latest scan; pre-open crossing opening bell expires counts; unavailable quotes; time/instrument/series/status/circuit/original price ceiling checks; corporate-action notice arriving during calculation blocks or rechecks; missing action coverage and revision/cancellation handling.
- **R4P-05 Selective Sizing parity:** reproduced against original four-session reference at both modeled costs with identical inputs; 252-session history requirement; warm-up/insufficient history withholds dependent quantities; no pooled/paper/equal-weight substitution; liquidity, whole shares, tick rules, limits, concentration, fee-inclusive affordability; target/requested/volume-limited/resulting holdings separated.
- **R4P-06 Review and simulated execution:** private synthetic example report shows IST request time, ranking date, quotes, expiry, cash reconciliation, active allocation, all holdings, up to 10 shortlisted candidates, off-list actions and manual-entry table; verified/illustrative/blocked/simulated rows distinct; unknown null, zero only after complete assessment; submission/rejection/partial fill/cancel/unknown/retry/settlement/restart simulation; only reconciled fills change holdings; manual positions remain visible.
- **R4P-07 Privacy and future readiness:** no private data/secrets in Git, logs, chat or CI; no network writes, orders, order files, GTT changes or automation; future live gaps documented; unavailable API gives reason and dated statement-review freshness limits; never present stale data as live; fixture success not claimed as real evidence; Q11 remains pending without authorized real observations.

## Delivery and verification

Add focused regression tests for the full acceptance matrix and a fully verified synthetic path plus blocked paths. Produce a private synthetic example report in the dedicated cache temporary directory (not committed). Run focused tests, applicable full repository checks, and independent functional and data/provenance review on the exact candidate. Commit and push verified milestones; open a dedicated PR referencing #561 without closing it; report commits, test commands, CI, remaining external evidence and owner actions. Preserve prior experiments and the active scheduled strategy. Do not claim live readiness.

## Implementation record

21 December 2026 IST.

- Branch `feature/rotation4-portfolio-readiness` from `origin/main` (`ba200ca3`); scope committed first as `beff723d`.
- Added `research/rotation_challenger/rotation4_readiness.py` and `tests/portfolio/test_rotation4_readiness.py`.
- The module is research-only, read-only and manual. It has no network calls, order endpoints, order-file output, GTT mutations, timers or scheduled hooks. The only writes are explicit caller-supplied private ledger paths (atomic `0600` writes with directory fsync, replay verification and file lock) and explicit report output paths for the local CLI.
- Reuses the original rules and tariff helpers: `rotation.choose`, `portfolio_research.daily_chronology_weights`, `delivery_bear_hold.adjust`, `delivery_sideways_exposure.selective`, `delivery_full_target.full_target`, `delivery_costs.buy_total` and `delivery_costs.delivery_charges`, plus the existing registered read-only `AngelOneClient` record contracts through `snapshot_from_angel_one_client` and `read_registered_broker_snapshot`. No paper balance, pooled sizing, equal-weight cash substitution or alternative ranking is used.
- Review decisions recorded in code:
  - Opening proposal binds the confirmed account, policy version, source receipts, session, snapshot digest and one-time owner confirmation. All pre-existing manual holdings and GTT instructions are marked externally managed; unsettled-only/unassigned holdings and ambiguous fills block the proposal. Strategy and external lots reconcile to the broker by symbol, ISIN and issuer key; 1-share/1-paisa differences block.
  - Verified delivery cash is the minimum of available and net less only documented included exclusions (unsettled credits, blocked amounts, reservations, borrowings, collateral). Missing or ambiguous payout fields block unless explicitly resolved with a dated reference. Confirmed-empty responses are distinguished from null, failed and truncated/pagination-incomplete responses. A completed check requires all sections; no balance-only inference is made.
  - Opening verified cash is split in integer paise across `(0, 5, 10, 15)` with any remainder distributed in rotation order. Settled cash changes are applied once in strict time order with explicit allocation amounts and matching after-balance; invested lots are never reset. Simulated buy orders reserve fee-inclusive limit cost and release it on rejection/cancellation; only reconciled fills change lots or cash, sale proceeds remain unsettled until separate settlement, and the ledger replays from opening state plus events before every save. `run_review` performs no mutation; `record_review` is idempotent by report digest and never funds or rotates.
  - Active allocation is derived from the verified exchange-session sequence and opening session, not from request count or ledger mutation, so repeated refreshes, holidays and restarts cannot advance rotation twice. Missing/invalid calendar session sequences block. Account observation and evidence cutoff must match the request freshness rules (same IST day, not future, and within 15 minutes during market hours).
  - Market evidence reuses the retained read-only broker context/scenario contracts through explicit typed inputs: latest completed session scan is required, after-close requires today's scan, pre-open counts expire at opening, and open-market quantities require verified quotes (ISIN/symbol/exchange/series identity, trading status, bid/ask circuit validation, last price, 15-minute freshness, timestamp ordering and original buy limit). Corporate-action checks must cover all required holders/candidates through the request date; missing coverage, stale checks, warnings-only coverage, known events and revision/cancellation fields preserve warnings and withhold dependent quantities.
  - Selective Sizing reproduces the original 252-return reference chain and both modeled cost scenarios (25 bps base and 50 bps with the 25 bp stress increment). Target shares, requested change, volume-limited change, planned change and resulting quantity are separate fields; incumbent 2% buffer, 10-name/2-per-industry selection, 0.5% participation cap, 0.5% target per security at 50% base exposure or 1% at 100%, 5-paise tick ceiling, 3% original buy ceiling, fee-inclusive affordability and non-reinvestment of same-session sale proceeds are explicit.
  - Blocked reviews keep unknown quantities null and provide an evidence checklist with source, effect and retry/resolution conditions. The report separates verified, illustrative, blocked and simulated ledger rows; displays IST request time, ranking session/receipt, market state, pricing basis, expiry, freshness, active allocation, cash reconciliation, all strategy/external holdings, up to 10 shortlisted candidates, off-list actions, quotes when open, simulated ledger orders and a manual Angel One entry table. Recheck detects evidence changes during assembly and invalidates prior quantities.
  - When live API access is unavailable, `dated_statement_review` returns an explicitly stale dated-statement result (`DATED_STATEMENT_ONLY_STALE`, no live quantities, no manual entry rows) bounded to seven days, with the failure reason and receipt hash. It never presents stale data as a live assessment.
- Private synthetic example generated at `~/.cache/swing-trading-ai-assistant/tmp/rotation4-readiness-example/rotation4_synthetic_review.{json,txt}` (files mode `0600`, outside Git) using the `demo` CLI command; the synthetic `VERIFIED_REVIEW` is fixture evidence only, not a real account or market claim.
- Focused tests cover R4P-01..R4P-07: exact cash split/remainder, day-5 return to allocation 1 with changed prices and refresh/restart, sparse/empty scans, ownership/external lots/issuer overlap/partial sales/manual trades/ambiguous fills, cash/payout/deduction/mismatch/GTT/pagination cases, action/quotes/calendar/freshness failures, reference-chain parity, reservation priority/limits/fees, full synthetic report rendering, both cost scenarios, simulation lifecycle/replay/tampering and dated-statement limits.

## Verification

- `python -m ruff check research/rotation_challenger/rotation4_readiness.py tests/portfolio/test_rotation4_readiness.py` and `ruff format` clean; `git diff --check` clean.
- Focused readiness suite: `pytest -q --no-cov -n0 tests/portfolio/test_rotation4_readiness.py` → **34 passed**.
- Portfolio suite: `pytest -q --no-cov -n0 tests/portfolio` → **277 passed**.
- Synthetic CLI demo generated `rotation4_synthetic_review.{json,txt}` (mode `0600`, `VERIFIED_REVIEW`, review id in private cache) and `statement-review` generated the explicit stale result with `live_quantities_available=false`. Full pytest/coverage result is recorded in the PR verification after the exact candidate run.

## Remaining gaps, external evidence and owner actions

- Real account evidence is absent in this environment. The verified synthetic path proves logic only; it does not satisfy real delivery cash, payout, order/GTT state, opening inventory attribution or settlement-statement requirements. Q11 prospective real close/pre-open/open/closed observations remain pending until an authorized private read is performed.
- Rotation-allocation PR #566 is separate and unmerged; this branch neither depends on it for runtime behavior nor modifies it. The four-phase reference retains the original `(0, 5, 10, 15)` rules.
- Complete corporate-action coverage source contract is unavailable; feeds provide positive warnings only. Missing coverage blocks dependent quantities and warnings are preserved. A dated authoritative source contract and verified zero-event/revised-event samples are owner inputs still needed.
- Broker payout semantics, standing-instruction detail/cancellation readback, settlement statements and ambiguous manual fill attribution require authorized private sources. The owner must provide documented semantics/a dated statement reference (not inferred from balance alone) before a real verified review.
- Live execution gaps for any later separately approved milestone remain unimplemented: registered static IP, broker permissions, fresh exact-basket approval, duplicate prevention, stale-price invalidation, stop controls and post-trade reconciliation. No order was placed, modified or cancelled, and no GTT or scheduled strategy was changed. No live readiness is claimed.
