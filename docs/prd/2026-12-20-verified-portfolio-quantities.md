# Verified portfolio quantities and whole-account sizing

20 December 2026 IST · Implementation handoff · [Governing issue](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/561) · [Long-horizon research PRD](2026-12-15-long-horizon-swing-research-prd.md)

**21 December 2026 scope link.** The owner authorized a separate implementation scope for the original four-session Selective Sizing private review, one-time account setup, verified delivery cash, persistent allocation ledger and manual Angel One basket preparation in [Verified 4-session portfolio review and manual basket preparation](2026-12-21-rotation4-portfolio-readiness.md). It preserves this PRD's whole-account pooled research experiment separately and leaves live/scheduled behavior unchanged.

**Decision.** On request, research the latest completed Nifty 500 session, refresh the registered Angel One account, review every holding and return one understandable portfolio report. Test using the whole eligible budget from the first review. Target 95–100% invested while respecting risk, cost, liquidity and settlement constraints. Execution stays manual. No profile is approved for live trading.

**What remains open.** The current ranking, simulations and read-only checks exist. The pooled strategy, complete evidence chain and verified account quantities are unfinished. An agent must be able to reproduce the work from this document and the repository without access to earlier conversations. Update this record and the parent decision log with each material decision, dated evidence, exceptions and remaining work.

## 4-session review

**Owner direction · 21 December 2026 IST · Requirements pending validation.**
The [agent walkthrough](../agent-usage.md#portfolio-review) describes the
intended end-to-end review. Apply the existing evidence and privacy requirements
below. Keep the pooled 95–100% utilization experiment and scheduled paper
control separate from the requested Selective Sizing review.

- At initialization allocate 100% of verified available delivery cash across
  4 equal books. Deduct outstanding commitments once. Never assume reported
  cash is deployable. Distribute residual paise in rotation order. A verified
  ₹10 lakh opening budget gives each book ₹2.5 lakh.
- Begin on any eligible trading session. Review 1 book per session and return
  to its actual balance and holdings on session 5. Preserve the ledger across
  repeated requests, weekends and deposits. A budget is neither a target to
  force fills nor proof of invested exposure.
- Separate verified manual lots and standing instructions from strategy
  management. Reconcile both to the broker. Never guess book assignments.
  Ambiguous commitments, unverified ownership and missing account or market
  evidence prevent affected quantities. Preserve existing checks pending a
  tested ownership model.
- Acceptance includes a fully invested session 5 with fresh candidates,
  no affordable buys, repeated requests without rotation, a manual holding
  overlapping a candidate and missing history for Selective Sizing. Require
  parity with the original 4-session reference before labeling its output.
  Show the actual supported profile and gaps until then. Do not require
  paid infrastructure or broker execution for offline validation.

**21 December 2026 integration status.** The real private on-demand entry point
now reads one registered read-only Angel One account, the verified latest
completed-session ranked watchlist and closing marks, retained action evidence,
public-shortlist open quotes, and an independent second account/evidence read.
In the authorized 21 December open-market run it returned a private, sanitized
`BLOCKED` report and no quantities: the current account has unresolved payout
semantics, an unavailable GTT status and an unsettled opening holding; complete
corporate-action coverage, a 252-session live reference history and a quote
trading-status source are unavailable; no confirmed opening ledger exists; and
quote prices changed between the two independent reads. Q11 close/following
pre-open/closed-day observations and a real fully evidenced calculation remain
open, with detailed blockers and external owner inputs recorded in the
[readiness PRD](2026-12-21-rotation4-portfolio-readiness.md#remaining-gaps-external-evidence-and-owner-actions).

## 1. Deliverable and boundaries

The first screen answers “What changed, how many shares, and why?” Show a compact account summary, all current holdings, new candidates and a separate list of unresolved activity. Include off-list holdings even on a no-buy day. No extra login for public scans. No automatic trading, order files, basket deployment, order modification, GTT changes, margin, borrowing, derivatives or short sales. Never operate an external execution helper.

Keep these results separate in the UI, schema, storage and tests.

| Result | Evidence and permitted interpretation |
|---|---|
| Watchlist | Dated ranking and eligibility facts. Rank alone cannot authorize a purchase. |
| Indicative budget illustration | Optional isolated arithmetic using explicitly named hypothetical inputs. Show assumed cash, absent positions, prices, costs omitted and date. Never promote or copy its counts into account results. |
| Paper decision | Versioned simulated account and rules. Reserve separately from fills. Synthetic clearance is valid only inside labeled fixtures. |
| Verified account research | All required checks pass against one coherent private snapshot and an independently validated policy. Show modeled quantities, limits and expiry for manual review. This confers no execution authority or guaranteed fill. |
| Blocked or incomplete | Preserve trustworthy evidence, list every known blocker and its resolution, and leave affected quantities null. A failed refresh invalidates any formerly displayed counts. |

An assessment can complete with no valid purchase. Zero means a completed calculation found no change or no affordable whole share. Unknown means the evidence or assessment is missing. A holding cannot be labeled HOLD by default. Do not count blocked candidates as rejected trades.

## 2. Current implementation and why counts differ

Start at the merged tree of [the portfolio review](https://github.com/krunaldodiya/SwingTradingAIAssistant/pull/562). Recheck the actual checkout, issue, tests and private evidence before relying on historical observations. Follow AGENTS.md. The existing [private guide](../../research/rotation_challenger/broker_context.md) describes the intake formats. Use the existing project environment, provider adapters and designated data root. Keep private records out of the repository, chat, CI, telemetry and public artifacts.

Rank-First Daily with weak-market retention is the scheduled paper control. It rotates 4 allocations, one per completed trading session. With a ₹10 lakh cash start each has ₹2.5 lakh. Day 5 returns to the first allocation with its actual remaining assets. Unfilled sale retries have separate rules. The ranked universe can exceed 10. The normal shortlist contains at most 10, and retention can change final targets. The allocation count never limits the first batch to 4 stocks.

On the 18 December 2026 close, a diagnostic matched 164 ranks, 10 shortlisted identities and prices. On an assumed empty ₹10 lakh account, a separate equal-budget basket used 10% of the entire budget per stock, a 3% price buffer and upward tick rounding. Its maximum share cost was ₹9,86,898.55 before fees. The control reserved ₹2,44,623.07 including modeled costs for all 10 names under simulated clearance. Allocating the same ₹2.5 lakh to the basket formula gave ₹2,39,640.80. These totals measure commitments. Neither proves filled exposure or investment suitability.

The [earlier full-target trial](../../research/rotation_challenger/delivery_deployment_v1.md) kept 4 rotating accounts. It did not test a pooled first batch. Selective Sizing is the offline research reference. Neither profile has passed the strict 25% drawdown gate. Keep V3 and V4 controls and exclude V5.

## 3. Request lifecycle

1. Capture an offset-aware request timestamp in IST and a UTC cutoff. Use the official dated exchange calendar, including weekends, holidays, emergency closures and special sessions. On unknown dates, use the bounded public refresh if available. A conflicting or incomplete calendar blocks sizing. Preserve last verified context with a stale label.
2. Identify the most recent completed session independently of file availability. After today's official close require today's completed scan. If still running, show pending and retry when sealed. A missing, failed, late, conflicting or partially saved newest scan must never be replaced by a stale success.
3. Verify roster effective dates, replacement notices, security identities, trading series, price history, exchange archive, adjustment chain, breadth, market regime, industry map, ranking order, shortlist, policy and tariff versions. Bind source hashes and capture times. A later roster, revised price or future outcome cannot change earlier decisions.
4. Read the broker privately on each request. Reconcile the full account before calculating, then independently recheck account sections, evidence, clock, ranking and price freshness after calculation. These reads are sequential. Invalidate changes, reject time rollback and discard late results. A retry starts from fresh evidence and never duplicates a reservation.
5. Display request time, ranking close, account observation interval, quote times, last verification, profile version, status and expiry. Each new answer supersedes earlier quantities. Preserve historical decisions without rewriting them.

| Market state | Required behavior |
|---|---|
| Closed or after close | Use the verified last close and current account. Check all dates from that close through the request. No future opening, future price or morning receipt dependency. Mark counts as closing-price scenarios, expiring at new evidence or session change. |
| Before open | Confirm the actual session and opening independently. Reproduce the sealed evening ranking and decision. Overnight evidence may reduce or veto purchases. Never manufacture a missing evening decision. A separately timed on-demand calculation must carry its own evidence and status. |
| Open | Expire pre-open counts. Refresh the account and eligible quotes. Retain completed daily signals. Use verified ask for buys and bid for sales, matching symbol, ISIN, time, market and circuit limits. Reject crossed, missing, stale or halted quotes and buys above the original limit. Enforce existing 15-minute maximum age for both quote and trade, or a stricter approved policy, through final display. |
| Boundary crossed or evidence changed | Invalidate, state what changed and restart from the new state. Never combine a previous account, old limit or morning count with a later quote. |

Preserve one public evening scan and matching morning projection. A private refresh cannot change their ranking, scheduled account, corporate-action history or simulated fills. Verify a genuinely scheduled pair separately from synthetic weekend rehearsals.

## 4. Evidence required to clear each blocker

Maintain a checklist per request. Record check, scope, source, observation time, status, effect, reason, next evidence and retry condition. Distinguish an unavailable service, confirmed empty response, stale evidence, conflict and verified success. Collect independent discrepancies even when another check blocks sizing. Never suppress an existing risk warning.

| Check | Required evidence and reconciliation | Failure and route to resolution |
|---|---|---|
| Account and transport | Match the registered account, credential fingerprint and returned account identifiers on every applicable section. Validate successful status, schema, pagination, completeness, dates and stable readback. Read funds, holdings, positions, orders, trades and GTT rules. | Authentication, rate limits, timeouts, truncation, malformed payloads or errors on either read invalidate the affected snapshot. Retry transient failures with a bounded provider-compliant policy. If unresolved show the section and retry condition. Never convert a failure to an empty list. |
| Usable cash | Verify settled delivery buying power using authoritative broker field definitions and a dated account statement or equivalent read-only evidence. Reconcile available cash, net, withdrawable amount, payout requests, blocked funds, collateral, unsettled credits, fees and reservations. Establish which deductions the broker already applied. Count each once. | The existing minimum of available and net is only a ceiling. A blank or ambiguous payout, including one equal to available cash, needs documented semantics and matching account evidence. Require cases with no payout, pending, completed, cancelled and conflicting payout. No inferred spendable amount. |
| Settlement | Match delivery fills, trades, orders, positions and depository holdings by account, identity, transaction, trade date and actual settlement status. Track settled, T1, pledged, frozen, restricted, pending sale and sellable shares independently. | Preserve unsettled-only symbols and zero-balance activity without inflating holdings. Confirm delivery through fresh records before releasing shares or cash. Never assume settlement just because a calendar day passed. Do not finance a buy with same-morning sale proceeds. |
| Standing instructions and orders | Reconcile complete rule list, individual detail and status filters with exact account and rule identifiers. Handle partial fills, pending and rejected orders, triggered child orders and linked legs. Deduplicate trades by stable execution identity. Resolve overlaps and reserve outstanding exposure once. | Blank status, absence from a filter and a missing detail response cannot establish cancellation. Require an authoritative final state or dated broker confirmation. No cancellation or modification by the assistant. Keep ambiguous obligations blocked. |
| Security identity | Use dated NSE and BSE references, ISIN, series, instrument code and stable issuer mapping. Bind both order identifiers where needed. Only bridge a tokenless trade through a unique reconciled order. | Reject collisions, name-only matches and inconsistent aliases. Aggregate issuer exposure across exchanges and allocations without treating different securities as interchangeable shares. Preserve known warnings on unsupported identifiers. |
| Opening inventory | Use a documented private statement with source, account, session, settled balances and lots. For the control require explicit assignments to all 4 allocation books. Alternatively replay verified purchases, partial sales, full exits and adjustments against their original reviewed allocations. | Never infer strategy ownership or acquisition dates from totals. Reconcile every share and paise. For pooled research define a separate opening book with documented ownership and covered capital. Preserve legacy holdings and unknown strategy history. Never synthesize historical assignments to satisfy the control. |
| Cash changes | Preserve pre-change balances. Apply documented settled deposits or withdrawals once, in time order, strictly after the reference close and by the request cutoff. Require account, unique reference, timestamp with offset, kind, positive integer paise, amounts by book and matching after-balance. Verify against the broker. | Reject duplicates, negative books, unexplained changes, later transfers or a 1-paisa mismatch. Do not scale a stale ledger from a balance alone. See [settled cash changes](../../research/rotation_challenger/broker_context.md#settled-cash-changes). |
| Corporate actions | For every candidate, holding, unresolved security and modeled change, bind identity and series, dates, announcement and retrieval times, effective terms, revisions, cancellations and coverage through cutoff. Check dividends, splits, bonuses, rights, mergers, demergers, suspensions, delistings, symbol changes and unsupported terms. Reconcile adjusted prices, lots, cash, entitlements and fractional amounts exactly once. | A known event vetoes the affected action until resolved. Missing or incomplete coverage stays unknown. Preserve dated prior warnings even when later results are empty. Distinguish unsupported identity, failed lookup, no matching event, verified absence and reconciled event. |
| Capacity and risk | Reconcile cross-company and sector exposure, pending buys and sells, active commitments, drawdown state, liquidity and trading eligibility. Verify marks for positions outside the shortlist. | Block dependent sizing on missing marks, unknown aggregate risk, valuation-only prices or a stale volume reference. Continue independent diagnostics. Never upload private holdings to a quote or event feed. Use public-universe retrieval and local matching where permitted. |

### Source qualification is a real dependency

The retained [corporate-action assessment](../../research/rotation_challenger/NIFTY500_PAPER_CORPORATE_ACTION_COVERAGE.md) and current provider reader establish positive warnings only. The existing complete-coverage check deliberately fails closed. Repeating an empty query cannot clear it. Obtain a dated authoritative source contract and sample release demonstrating scope, all relevant instruments and event types, effective interval, pagination or control totals, zero-event meaning, amendments, cancellations and publication watermark. Verify one zero-event release and one revised event independently. Test missing pages, unknown series, duplicates, conflicting releases, backdated amendments, delayed delivery and stale data. Bind release, retrieval cutoff, hash and applicable license. If unavailable, record the exact missing guarantee and provider dependency. Do not silently weaken the validator or acquire a paid service without approval.

The existing broker adapter also needs evidence for payout meaning, complete order-list readback, settlement and unresolved instruction status. Use existing authorized read-only sources first. If external evidence is indispensable, request only the minimum private statement, broker confirmation or owner decision about portfolio scope. Never request passwords, API keys, tokens or one-time codes in reports. Treat externally supplied records as claims until independently reconciled.

## 5. Sizing experiments and money management

**Control.** Preserve the original 4-book schedule, daily ranking, retention, exits, costs and pending-sale retries. Log one active allocation per trading day. Report the difference between portfolio and active-book exposure.

**First challenger.** Use one pooled cash and holdings ledger from inception, with one daily review of the whole book. Start the matched simulation at ₹10 lakh in cash. Keep the same dated ranks, selection limit of 10, industry constraints, weak-market policy, retention logic, exits and execution assumptions. Document that reviewing all holdings daily may change turnover. Include a pooled-cash comparison retaining the original review cadence for existing lots to separate the effect of funding from more frequent exits. Prevent double financing across books. Never sum 4 independent buy plans against the same cash.

1. Compute total marked portfolio equity once, including cash and current positions. Reconcile the configured strategy mandate separately from total account assets. Report both when different. Anything outside the mandate remains visible for risk. Do not treat the historical ₹10 lakh example or another tool's cap as current permission to allocate that amount.
2. Determine settled cash remaining after documented restrictions, obligations, reserves and costs. Subtract only commitments not already deducted. Do not allow leverage, negative balances or reliance on unfilled sales. Use integer paise or exact decimal arithmetic throughout reservations and reconciliation.
3. Use all eligible names together in rank order. When 10 qualify, capital suffices and all gates permit, target all 10 in the first review. At full exposure and equal weights this means approximately 10% of strategy equity each. No arbitrary waiting for 3 more batches. Respect existing 10% issuer entry, 25% sector and 2-per-industry pooled limits, including existing exposure and pending orders. Apply stricter approved limits where applicable. Never override a weak-market reduction to manufacture utilization.
4. Net desired holdings against current shares and outstanding exposure. Classify BUY, ADD, HOLD, TRIM, EXIT, NO PURCHASE or BLOCKED once per company with security detail. An addition requires an eligible target and remaining capacity. A price decline alone cannot trigger averaging. A sale from one book is a full exit only if no shares remain anywhere. Resolve conflicting buys and sells before any net sizing. Cap sales by verified sellable quantity.
5. Use the existing planner's target calculations, delivery tariff, buffers, tick size and reservation order. Calculate maximum affordable whole shares including costs at the permitted price. Reduce quantity until the exact reservation fits. Keep requested shares, scenario capacity, actual fills and remaining shares separate. Apply one gross 0.5% budget per security across books using median traded value over the 20 preceding completed sessions, excluding future prices. Preserve partial fills, locked exits and retries. Never redistribute cash released by an overnight veto.
6. With fewer qualifying names, show unused funds by reason. Under a 10% issuer cap, 1 or 2 names cannot justify deploying 95% from an empty account. Show infeasibility, never force concentration. With more than 10 ranked names keep the first trial capped at 10. Separately test 15 and 20 as exploratory variants, renormalize weights, preserve constraints, record replacements, isolate any change in retention depth and compare at matched costs. No change to the default limit without evidence.
7. Report utilization as marked invested assets divided by total marked equity. Show planned exposure at reference prices, maximum cash reservation including fees, actual invested exposure after fills and residual cash separately. Measure first review, first executable open, first close, time to 95%, daily average including cash start, fraction of closes in 95–100%, and longest spell below target. Attribute shortfall without double counting to risk limits, missing evidence, settlement, commitments, insufficient names, whole-share rounding, costs and failed fills. Never count unfilled reservations as invested.

## 6. Report contract

Use one versioned report with separate public, paper and private projections. Preserve backward compatibility or version the consumer and provide migration tests. Each result carries a stable reason code, plain-language explanation and next required evidence. Text and structured output must agree.

- Header fields include request time and timezone, exchange state, ranking session and receipt, profile, account observation interval, evidence cutoff, pricing basis, freshness, expiry, assessment status and research-only flag.
- Portfolio fields include marked assets, settled and unavailable cash, obligations, reserve, mandate, deployable amount, exposures before and after, fees, available capacity and unused capital breakdown. State the denominator for every percentage.
- Per security include rank if present, company, exchange, symbol, stable identity, industry, held, unsettled, restricted, pending and sellable shares, current and target weights, price basis and timestamp, action, rationale, signed requested change, participation-limited change, resulting shares, maximum cost or sale estimate, risk and exit conditions, blockers and next review. Explain affected and unaffected holdings. Never confuse requested exit with the result of a partial sale.
- Keep order lists empty. Display verified counts only where approved. If account-wide uncertainty can change funding or risk, suppress all dependent quantities. Preserve individually verified facts and distinguish per-security vetoes from missing portfolio assessment. No silently stale screenshots, cached results or automatic promotion from simulation.

## 7. Acceptance matrix

Require failing fixtures before repairs, then passing regression tests and retained evidence for the same behavior. All simulated records must be unmistakably synthetic. A passing unit test cannot certify actual broker data.

| ID | Experiment or failure | Required evidence |
|---|---|---|
| Q01 | ₹10 lakh cash, 10 eligible distinct companies, ample volume, normal risk, costs and realistic price buffers | Size all 10 together on review 1. At unchanged executable prices reach 95–100% actual invested exposure in a feasible fixture. Demonstrate that a 24–25% reservation fails this test. No overspend after charges. |
| Q02 | 0, 1, 2, 4, 10, 11 and 20 eligible names. Include adverse breadth, tied ranks and issuer or sector overlap | Respect the candidate cap and concentration rules. Explain every omission, unfilled amount and impossible target. Report the wider-list experiments separately. |
| Q03 | Deposit, withdrawal, changed prices, existing holdings, pending purchase, a 1-paisa cash or 1-share difference, account switch and replayed transfer | Only verified changes affect sizing. Replay from unchanged inputs exactly. Reject mismatches and double counting. Verify that a higher price never increases the affordable count at a fixed budget. |
| Q04 | Settled, unsettled-only and zero-share rows, off-list names, multiple books, BSE execution, partial sale, addition, deferred sale, full exit, split and blocked instruction | Preserve activity, avoid duplicate issuer purchases, reconcile each position, prohibit negative shares and show correct remaining quantities. No sale proceeds used before eligibility. |
| Q05 | Order list fails on final read, times out, returns malformed data, valid empty data or incomplete pagination. GTT detail is blank or inconsistent with filters | Distinguish all outcomes, invalidate stale success, preserve warnings and require definitive evidence for outstanding obligations. |
| Q06 | Verified no-event release, partial provider response, conflicting or revised event, known Friday event on Sunday, change during calculation or display | Same event cannot be erased by an empty lookup. Include off-list reductions and exits. Recheck evidence before release. Current warning-only feeds must fail the exhaustive test. |
| Q07 | Weekday after close, closed weekend, holiday gap, special session, interrupted latest scan, changed opening, expired price, quote outside limit and rollback between assembly and retention | Select the correct date or block. No stale count, skipped trading date, future evidence or fabricated morning order. Test different assembly and retention timestamps. |
| Q08 | Evening ranking through morning confirmation, overnight veto, missing morning with cash and with holdings, partial fill, locked exit, failed retry and subsequent close | Exact ordered signal and plan parity before explained vetoes. Zero fabricated fills. Carry only verified cash after an unassessed evening under existing rules. Preserve sealed history and fail safely on held inventory without settlement proof. |
| Q09 | Mutate ranking, calendar, archive, member identity, tariff, industry, price history, volume or ledger and recompute dependent digests | Reject independently against original retained evidence. Future input perturbations must never change earlier signals. No share or cash drift across replay. |
| Q10 | Private and public output inspection, provider request capture, failure logs and retries | No credentials, broker identifiers, private holdings or balances in public files, logs or requests. No broker writes. Scheduled jobs remain isolated from private accounts. |
| Q11 | Real observed close, following pre-open, open-market refresh and closed-day request | Record sanitized timestamps, matched counts, checks, reasons and expiries. Demonstrate at least one fully evidenced private calculation and one legitimate no-buy or blocked result. If no real eligible case exists, leave prospective verification open. |

## 8. Backtest and validation protocol

Freeze the input inventory, hypotheses, profile versions and comparison thresholds before observing outcomes. Use identical dated Nifty 500 membership evidence, 241-session price inputs where required, daily rank order, risk rules, trading calendars and cost assumptions. Reproduce saved control balances and trades first. Test pooled sizing, cadence and wider lists separately. Never assume the top 10 all pass clearance.

- Replay 2015 through the last verified 2026 cutoff continuously and as independent calendar-year runs resetting ₹10 lakh and no holdings. Use pre-period prices for warm-up only. Do not carry positions, cash, pending obligations or future regime information across resets. Report partial years separately. Include monthly starting equity, cash, P&L in rupees and percent, ending equity, invested fraction, drawdown, completed trades, winners and win rate. Reconcile each month and year to the ledger.
- Report whole-account net CAGR, cumulative return, win rate by completed position with denominator, average win and loss, payoff ratio, profit factor, turnover, realized and unrealized results, maximum drawdown and peak, trough, recovery dates and sessions. Mark unfinished recoveries. Report trade and signal outcomes separately. Compare probability calibration only on mature observations and against simple reference rates.
- Use the existing delivery model and repeat with 25 additional round-trip basis points. Include fees, taxes on transactions, spread, opening gaps, price limits, whole shares, available volume, delays, failed sales and settlements. Report personal income tax exclusions. Compare both cost levels, weak years, 2016–2020 versus 2021–2025, excluding 2021, regimes, start offsets, 1-session delays and concentration. Include positive-year counts, years above 1%, 2% and 5%, and matched benchmarks defined in the parent PRD.
- Track utilization from the first executable batch and over the entire account history. Report raw misses, frequency inside the band, first-day cash drag and capacity lost to each restriction. A successful synthetic basket or high mean cannot conceal poor daily utilization. No guarantee of profit or positive years.
- Require 10–15 years of backtesting and separately verified walk-forward evidence across regimes. Preserve V3/V4, Rank-First Daily and the corrected Selective Sizing reference. Exclude V5. Do not claim point-in-time validation where historical publication evidence is missing. Use only matured past information for calibration and tuning. Record unavailable intervals and the evidence needed to resolve them.
- Target 25–30% net CAGR, fallback 15–25%, strict maximum drawdown 25%. Apply the parent PRD's 1-percentage-point comparison tolerance to unrounded differences. Evaluate material risk reductions independently. A separate exploratory 30% drawdown case requires substantial improvement in both CAGR and win rate at both costs under the parent protocol and grants no promotion. Report failures. Never relax a gate after inspecting performance.

## 9. Execution order and handoff

1. Read this document, the [parent PRD](2026-12-15-long-horizon-swing-research-prd.md), repository instructions, [broker guide](../../research/rotation_challenger/broker_context.md), [paper ledger](../../research/rotation_challenger/delivery_session_ledger.md) and live governing issue. Verify branch, clean tree, installed jobs and latest admissible evidence. Use a new reviewed branch for implementation. Record gaps before making changes.
2. Begin with Q01–Q02 in isolated research. Reproduce the rotating control, then add pooled sizing using the existing [preview](../../research/rotation_challenger/delivery_paper_preview.py), [planning](../../research/rotation_challenger/delivery_session_plan.py), [settlement](../../research/rotation_challenger/delivery_session_ledger.py) and [liquidity](../../research/rotation_challenger/precommitted.py) paths. Preserve existing defaults. Run section 8 comparisons before recommending a profile change.
3. Independently resolve Q03–Q06 through the [broker adapter](../../src/swing_trading_ai_assistant/portfolio/angel_one.py), [ledger intake](../../research/rotation_challenger/broker_handoff.py), [identity checks](../../research/rotation_challenger/broker_identity.py), [account context](../../research/rotation_challenger/broker_context.py) and existing action readers. Document provider limitations. Never invent overrides to make positive tests pass.
4. Integrate Q07–Q10 via [current review](../../research/rotation_challenger/broker_now.py), [daily handoff](../../research/rotation_challenger/broker_daily.py), [closing scenario](../../research/rotation_challenger/broker_close_scenario.py), [session scenario](../../research/rotation_challenger/broker_session_scenario.py) and [scheduled runner](../../research/rotation_challenger/delivery_session_runner.py). Share one policy implementation. Keep any approved change reversible by reverting the profile selection, preserving historical readers and invalidating stale previews.
5. Run focused broker, calendar, action and settlement tests, then the repository-approved broader checks. Record commands, versions, results, source fingerprints, aggregate differences and independent functional and provenance review on the exact candidate. Follow the project's hosted CI and pull-request process. Commit and push at verified milestones. Merge only after applicable gates and verify remote main. Never publish private input files.
6. Finish Q11 with authorized read-only observations. Use a dated checklist for Q01–Q11 with pass, fail or pending, evidence and next action for each. Separate research completion, portfolio verification, scheduled reliability and strategy promotion. Keep working on independent checks while a source is unavailable. If blocked, state exactly what document, adapter, observation or decision is missing and who can supply it. Do not declare the task complete on the strength of a watchlist, illustrative counts, test totals or a merged pull request.

**Starting checkpoint.** Q01–Q02 pooled implementation and full replay pending. Q03–Q10 have partial controls and synthetic checks, with missing exhaustive corporate-action coverage, account evidence and integration tests. Q11 remains open. The previous 60 synthetic portfolio comparisons matched 612 requested actions and signed changes on one ranking using simulated clearance. This establishes consistency across shared calculations only. No verified live quantities or profile promotion.
