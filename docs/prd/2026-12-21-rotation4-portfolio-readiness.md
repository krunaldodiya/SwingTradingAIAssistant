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
