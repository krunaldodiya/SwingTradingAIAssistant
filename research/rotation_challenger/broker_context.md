# Read-only account context for Rank-First Daily

Run broker_context.py manually from the project root with PYTHONPATH=.:src and the registered account environment injected by the private credentials manager. Use a private terminal with no logging. No scheduled login, local snapshot, broker mutation or change to paper custody. The script requires exactly one account and a current IST sealed ranking matching the archived inputs.

[Angel One funds and margins](https://smartapi.angelone.in/docs/MarketData) supplies RMS cash and net. The read-only client preserves all documented `getRMS` fields and their present/missing/null/blank/invalid states without coercing unknown values to zero. Use the lesser nonnegative headline amount, never add collateral, borrowing, intraday pay-ins or expected sale proceeds. Read twice and abort on changed cash. This ceiling does not prove settled delivery buying power; [Withdrawable Balance](https://www.angelone.in/support/add-and-withdraw-funds/withdrawable-balance) is a separate dated-statement figure. The authenticated connection checks the registered credential identity and any returned client code. These sequential reads are not atomic.

## Portfolio handoff

The manual reader now returns a separate portfolio assessment. Unverified allocation history leaves decisions null. The former quarter-cash illustration is retired. An empty decision cannot be inferred from a missing assessment. The daily scheduled jobs remain public-data only.

For offline validation, supply an independently reconciled in-memory ledger for the saved session, with the reviewing phase and four allocations keyed by strings 0, 5, 10 and 15. Each needs cash, a book of positive integer shares and an empty pending list. No outstanding or ambiguous commitments are supported. The bridge checks aggregate holdings, ISINs, broker cash and dates. It cannot authenticate the original strategy assignment from totals alone. Do not manufacture a ledger from equal splits.

The evening calculation uses the daily weak-market retention research profile. Pass the evening assessment back as prior with fresh account evidence before the next confirmed open. Changes to even an inactive allocation invalidate the replay. A morning veto suppresses the affected change without redistributing funds. The whole-portfolio view distinguishes additions from new companies and partial reductions from full exits. Outputs are simulations. There is no live execution or storage of account records. A trusted ledger source, timely session and action coverage, and external custody of the evening evidence remain prerequisites for operational use.

## Sizing safeguards

Withhold the portfolio assessment when the connector flags a missing trigger status or truncated trigger list, a potentially active buy trigger could consume cash, an order is open or has pending quantity, or relevant activity cannot be mapped directly to an NSE equity ticker. Block cross-exchange inference until a dated instrument identifier mapping exists. Keep broker limitations visible. A null quantity indicates an unavailable calculation. A zero delta can indicate an unchanged holding. Neither is an instruction to transact.

Next verify cross-exchange aliases by dated token and ISIN and recheck unresolved standing instructions using read-only broker evidence. Never infer that an absent status means a cancelled rule.

For exactly one missing status in a listing with distinct IDs, the account review also checks [SmartAPI GTT Rule Details](https://smartapi.angelone.in/docs/Edis/). Accept only a complete parsed response identical to the listed record apart from its status. An incomplete or conflicting response leaves the original limitation in force. Normal portfolio listing does not issue this additional lookup.

## Dated BSE identities

The [18 December BSE equity file](https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_20261218_F_0000.CSV) is retained locally under agent-research/bse-identity in the dedicated root. Its pinned digest, trade and business dates, exchange, segment and 5,126 distinct instrument IDs were checked. It was acquired after the scan and is used for the current read-only comparison only. No earlier decision or historical simulation uses it.

Require a matching numeric instrument ID and exact BSE symbol before mapping a stock through ISIN to the same-session roster. For a trade also require a unique order by broker order ID, matching side, product, exchange, symbol, sufficient filled quantity and no conflicting token. Preserve the separate unique order identifier. This is an identity check only, not a reconstruction of settled quantities. Mapping applies only to temporary activity flags. Missing or unpinned dates cannot reuse this file. See the automated capture procedure below.

## Automatic public reference

With SWING_BSE_IDENTITY=1, the existing after-close service requests the full public BSE equity reference after publishing the Rank-First Daily report. No holdings, credentials or individual symbols enter this request. A failure leaves the research ranking intact and emits a warning. The interactive review rechecks the original dated file, checksum and receipt before login. Morning review uses the prior close’s evidence without downloading an earlier session again. Missing or altered files block review. The service has no new brokerage access.

Use the existing bounded HTTP transport. Require a successful exact URL response on the same India date, consistent trade and business dates, BSE cash segment, distinct numeric IDs and a nonempty roster intersection. Retain the first bytes, checksum and scheduled capture receipt in the dedicated private root. Reject changed bytes. The original Friday pin remains enforced. A first observation on a new day is a local checksum of the HTTPS response, not an exchange signature. Roster overlap does not imply complete coverage.

Friday's manual capture and retry matched all 5,126 instrument IDs, with 494 rows mapping to the supported roster. The installed service configuration was verified. The next natural scheduled capture remains to be observed. The unresolved standing instruction continues to block quantities.

Only positive settled quantity rows appear in the active holdings view. Preserve zero-quantity records as activity flags and track T1 separately. Compare weights excluding cash, unrealized return against cost and matching dated quotes. Missing or nonzero RMS payout usage blocks hypothetical budgets and share quantities until the broker field is reconciled. Do not infer a withdrawal, subtract the field again or treat the cash ceiling as guaranteed purchasing power. Both reads must match on cash, net and payout fields.

## Calendar confirmation

**25 December 2026 IST:** the legacy scheduled morning watchlist/paper projection is retired, so `broker_session_scenario.evidence` returns `None` when no historical morning file is retained. Existing retained morning files remain read-only history; the new after-close scheduled quantity source is the owner-attested Rotation-4 readiness review. The morning reader requirements below describe the historical manual replay contract only.

The morning reader requires the same timely, same-session evidence as the scheduled watchlist. Match the previous close's original ranking and its receipt before accepting the opening time. A later confirmation establishes the session only. It cannot backdate a missing evening plan, clear corporate actions, or establish available funds. The verified morning session is reported separately from the evening calendar state.

## Company-level explanation

Show every shortlisted name, every positive holding and any remaining target once. Keep excluded zero balances in activity history. The evening view is provisional. The morning view replays the prior assessment before dropping vetoed changes. Show an opening limit only for a modeled purchase. Suppress the quantity and limit when evidence is incomplete. A missing assessment never implies that holding the position was an affirmative decision. No private reports are persisted.

## Private two-stage account review

The optional [in-memory bridge](broker_handoff.py) consumes one independently maintained allocation statement through a private pipe with a terminal for output. Run the script from the repository with the same private credential injection and Python path as the manual review. Disable terminal recording. Do not paste broker data into chat or the command line. No scheduled login or broker orders. The process holds the evening receipt in memory only. A blocked close ends the session. After a valid shadow close the operator can enter RECHECK in the same terminal before the confirmed next open. Closing the process discards the receipt.

The input is a single JSON object with precisely these fields.

- account_id is the local registered account alias. session is the current Indian trading date in ISO format.
- phase_zero is the documented first phase-zero decision date. All calendar days through the review need verified evidence.
- cash_paise maps string keys 0, 5, 10 and 15 to nonnegative integer paise for each allocation. pending must be an empty array.
- open_lots contains the remaining shares of each original acquisition. Each entry supplies a unique fill_id, the fill date in session, a string allocation key, symbol, isin and positive integer shares. The allocation must match the preceding trading close. Existing positions outside the documented rotation cannot be assigned arbitrarily.

The bridge checks calendar consistency, roster identities, and registration continuity. When other gates clear, the existing reviewer checks aggregate cash and holdings against fresh read-only broker data. The statement is an external prerequisite. The bridge cannot prove the historical fill attribution, resolve incomplete standing instructions or certify delivery cash from ambiguous payout fields. It does not infer any allocation from aggregate broker balances. This is research-only and does not activate either timer.

## Holdings-only exposure check

Before sizing, compare each shortlisted ISIN against positive holdings. Distinguish an existing holding from unmatched activity or a conflicting symbol. Show known peers from the retained roster and their combined weight in invested equity, excluding cash. Withhold the weight if any holding lacks a verified mark or industry. Pending activity is a separate review flag. No current holding does not establish an available allocation slot, cleared funds or purchase eligibility. These details stay in the private manual report.

## Returned account identity

Compare any returned clientid or clientcode on account records with the registered login identity. Reject mismatched list rows or funds. A mismatched individual rule cannot clear a missing status. The [broker API examples](https://smartapi.angelone.in/docs/Instruments) describe GTT filters and the [funds response](https://smartapi.angelone.in/docs/MarketData) shows the payout field. Missing filtered rows do not establish a terminal rule status. The example does not establish spendable cash when the payout field is nonzero.

## Reconstructing balances from attributed fills

The private pipe also accepts a cash-only inception and documented execution history in place of open_lots. Keep account_id, session, phase_zero, cash_paise and pending. Supply initial_cash_paise for the same four allocation keys, then executions in trading-date order. Each has fill_id, session, allocation, symbol, isin, shares, side, net_paise and sold_lots. Use positive net paise including costs, debited on BUY or credited on SELL. A buy has an empty sold_lots object. Each sale explicitly maps original buy fill IDs to share counts. A partial sale leaves the rest in its original book. A full sale in one book may leave shares in another.

Only documented fills aligned with the preceding review are supported. No borrowing against same-day sales. Net ending cash must agree separately for each allocation, then the account review requires matching broker balances, settled shares and identities before sizing. There is no automatic inference from the current holding, broker FIFO assumptions or the simulation. Use reconciled open lots instead if the history contains pre-existing holdings, transfers, outstanding cash adjustments, off-cycle fills or corporate actions. Inputs are externally supplied and their provenance cannot be established from these arithmetic checks. Never commit account records.

## Independent reconciliation on blocked reviews

A structurally valid supplied ledger is compared with the broker even when another readiness check has already stopped sizing. The private report identifies missing symbols on either side, different quantities, unverified identities and unsettled shares. A cash match covers only the reported ceiling and cannot resolve payout restrictions. Without a ledger, both comparisons remain unknown. A matched holding quantity does not certify attribution or imply a hold recommendation.

## Independent pre-open research

The manual broker_handoff.py option --independent-preopen uses the private pipe with a reconciled ledger as of the preceding trading close. This separate research path requires fresh current-day calendar evidence before reading the account, verifies the saved ranking against the morning report, checks current broker facts and rejects crossing the confirmed opening. It never supplies a missing evening receipt, modifies paper performance or places orders. It emits no reusable decision receipt. Synthetic sizing passed. Actual account data, action coverage and scheduled operation remain unverified. This is not an after-open quote or GTT execution model.

Before releasing a modeled portfolio decision, repeat the read-only holdings, positions, orders, trades, standing instructions and funds checks. Compare rows and limitations independently of retrieval timestamps. Reject changes, including reordered rows, or a review that crossed the opening. Two matching observations cannot guarantee an atomic snapshot or future execution. Synthetic manual reviews covered a stable portfolio, missing ledger, changed instruction, order and cash, and expiry during the second read. No live decision was issued.

## Company exposure

For assessed changes show starting cash plus marked holdings across all four allocations as the denominator. Report current company weight, proposed percentage-point change, and the resulting share count and weight if filled at the prior close. These are indicative weights before price movement and charges. Do not equate a single allocation target with the portfolio-wide company cap. Withhold projected exposure on blocked decisions.

## Private daily report · 19 December 2026 IST

**25 December 2026 IST quarantine:** `broker_daily.py`, `broker_now.py`, and `delivery_watchlist_audit.py` are retained historical/manual replay tools over legacy `daily-scan/rank-first-*` projections. Since the scheduled paper projections were retired, no scheduled writer produces those files; a new session without a retained historical pair fails closed. They are not the scheduled quantity source; use the owner-attested Rotation-4 readiness review for new reviews. The legacy tests remain retained to verify historical replay and missing-projection failure behavior.

[Daily reader](broker_daily.py) · [Weekend tests](test_broker_daily.py). Run from the project root in a private terminal with the existing registered account environment and no session logging, after the scheduled morning report and before the confirmed opening.

```sh
PYTHONPATH=.:src .venv/bin/python -B research/rotation_challenger/broker_daily.py
```

This interactive entry point consumes both scheduled public-data reports. The timers never receive account credentials or store account data. Terminal input requests a private account check without an allocation ledger. An optional private FIFO on standard input accepts the same documented allocation JSON as broker_handoff.py. A missing ledger leaves share changes unset, even when the broker returns cash. A malformed ledger stops the review.

Require the original evening evidence, matching dated morning projection, and fresh pre-open calendar before the broker read. Reconstruct the original ranked pool with its retained scan roster. Bind the independent review to the ranking receipt, current session, expiry, ordered candidates, closing prices, identifiers and current action checks. Repeat the report audit after the broker review and expire at the opening. Any stale or changed observation requires a fresh valid report. Keep simulation balances and pending orders out of this path. The broker reads and file checks are sequential and cannot provide atomic snapshots.

The report distinguishes existing exposure and other holdings from potential first purchases. Modeled deltas are signed whole-share changes for research. Missing means unassessed or blocked. No order placement, saved broker snapshot or reuse of a missing evening decision. The existing action feed cannot certify complete coverage. A clean software path with synthetic clearance cannot supply actual clearance.

The 18 December read-only source check reproduced the 164-stock ranking, verified all 10 shortlisted closes and security identifiers, and admitted the retained BSE file. The scheduled 21 December pair and private production result are unobserved. Synthetic tests cover a positive 2-stock case, unresolved funds and standing instructions, a missing ledger, existing exposure, missing or changed evidence, expiration and private terminal restrictions.

After the second report audit, re-read action evidence for the original reviewed identifiers, including holdings outside the shortlist. Reject any change, any modeled delta without an identity, or a check reaching the opening. The late-notice tests inject an off-list holding at the account review boundary and change its evidence after the second paired check for both partial and full reductions.

## Issuer overlap before allocation · 19 December 2026 IST

The private check previously recognized an identical ISIN or symbol, but another security from the same issuer could be classified as a new company. Use the paper workflow's issuer screen on the dated roster. For supported INE and IN9 identifiers compare characters 4–7. This is a collision warning only. Never add shares of different securities together, assume interchangeability or derive an allocation from the issuer key.

Report other securities of the same issuer already held and other candidates separately. Only the former counts as current exposure. An unresolved issuer identity or more than 1 symbol for the same issuer among the shortlist and active holdings requires reconciliation before account sizing. This conservative account check runs before reservations, so it also covers a candidate that might ultimately go unfunded. Keep all other account blockers visible. A holding of the exact same security in multiple allocations still uses the existing addition and partial-exit checks.

The 18 December sealed ranking had 164 supported distinct issuer keys and 10 distinct keys in the shortlist. That check used the dated public roster only. It makes no claim about current broker holdings or future list composition.

## Starting with existing holdings · 19 December 2026 IST

The private reader can start from an externally documented allocation of settled shares at the first review close. This supports positions acquired before the strategy began. It does not infer strategy membership, assign holdings, create purchases or change the simulated portfolio. Missing assignments still prevent sizing.

Use the private execution-history input above, including initial_cash_paise, cash_paise and executions. The executions array is empty at inception. Add an opening_statement object with the following fields.

| Field | Required evidence |
|---|---|
| account_id and session | Same registered account and canonical phase_zero trading date |
| pending | Empty list |
| settled_cash_paise | Nonnegative integer matching the total of all 4 documented initial cash allocations |
| positions | Nonempty list of unique symbol and isin pairs with positive integer settled_shares. Each must match the review roster. No duplicate symbols or identities. |
| assignments | List containing lot_id, isin, allocation and shares. Each lot ID is unique across assignments and later fills. Use an explicit allocation key from 0, 5, 10 or 15 as a string. All shares must be assigned exactly once by identity and quantity. |

Each later sale references the opening lot ID or an actual earlier buy fill ID in sold_lots. A single sale cannot reduce another allocation. The opening date is the start of strategy accounting, never a purchase date. Preserve the original statement when appending later fills. A changed source changes the ledger digest even when ending quantities agree. This binds a paired review but cannot authenticate external assignments or enforce continuity across independent invocations. No account history is stored by the reader.

The current roster cannot establish old identity changes. Unsupported transfers, splits, unsettled positions or unrecorded capital changes require separate reconciliation. The broker check still requires current matching cash and holdings, dated prices, identity, activity and action clearance. Synthetic tests cover a pre-existing holding in a different allocation, partial and complete sales of an opening lot, and an independent share discrepancy. No real statement has been admitted.

## Pre-open participation scenario · 19 December 2026 IST

Keep the original modeled_delta as a signed planning request. For each nonzero change in an independent pre-open review, [the participation check](broker_participation.py) reads the same retained inputs as the ranking. Use the paper planner’s 20-session median traded value and its 0.5% per-security participation budget. Distinct broker rows already combine all allocations of the same security. Reject duplicate requests or identities. Carry no scenario into cash, reserves, decisions, orders or settlement.

The purchase scenario uses the maximum modeled opening price. The reduction scenario uses the last verified close because the next opening price is unknown. The signed scenario_delta shows how many shares fit at that assumed price, with an unsigned shortfall. Actual fill remains unknown. A purchase above its price limit may receive no fill, and market liquidity could differ. With no modeled change or blocked evidence the scenario is absent. The independent review still expires before the opening and requires the same final account and action checks.

[Parity tests](test_broker_participation.py) use the paper opening engine at the same assumed price. With a ₹4,940 budget and 200 shares requested, a ₹98 purchase fits 50 shares and a ₹95 sale fits 52. At zero volume neither fits. The 18 December read-only check reconstructed the sealed ranking and independently matched the 20-session median of closing price times volume on all 10 shortlisted stocks. All 10 budgets exceeded ₹25,000, a comparison amount only. This check used 21 December as a hypothetical following date, without activating an assessment, admitting clearance, reading broker balances or accessing a future quote.

## On-demand quantity view

Each independent private pre-open request reads the account again. The report covers all current holdings, signed changes and shares remaining if fully filled. An unchanged allocation can be outside the review rotation. An addition appears in both views as the same request and must be counted only once. The report lists modeled purchases and additions in shortlist order followed by other retained targets with requested shares, a separate volume scenario and the modeled price ceiling. A null purchase list means the account assessment is incomplete. An empty list means the complete assessment found no purchases. Inspect the individual rows for reasons and other holding changes. An opening fill is unknown.

Repeated synthetic checks with the same ranking covered a higher cash ceiling with stale allocation records, a documented increase outside the active allocation, and larger and smaller active budgets. A mismatch leaves quantities unset. An increase elsewhere can leave sizing unchanged. The paired evening and morning workflow still rejects changed balances. The tool does not infer cash assignments, issue orders or reuse a prior result. Real quantities still need broker evidence, documented allocations, clearance and a valid pre-open report pair.

## Current request

Follow the [agent walkthrough](../../docs/agent-usage.md#portfolio-review)
for the review sequence and reporting limits. State the policy actually
returned by the account tool. The requested 4-session Selective Sizing workflow
is tracked in the [portfolio requirements](../../docs/prd/2026-12-20-verified-portfolio-quantities.md#4-session-review).
This Rank-First reader alone cannot establish parity with that policy.

The private four-session readiness entry point is
[rotation4_readiness.py](rotation4_readiness.py) (`opening-proposal`,
`initialize-ledger`, `review`). It reads the same registered read-only Angel One
account and retained ranking/action evidence, writes reports/proposals only in
the validated private cache (`0600`, rejecting symlinked cache/output paths)
and ledger state only to the explicit owner-private ledger path (`0600`,
outside Git), and reports explicit blockers when funds/payout semantics (which
may be supplied either through an owner-private dated `--funds-evidence` v2 JSON
bound to the account with withdrawable balance and attested broker component
amounts (v1 remains readable but fails closed) **or** bound automatically from
dated `--funds-statement` (`rotation4-funds-statement@v1` JSON/one-row CSV) plus
`--rms-capture` (`rotation4-rms-capture@v1`, offline-packed via `pack-rms-capture`)
with unchanged v2 validation; see `docs/agent-usage.md`), GTT readback,
corporate-action coverage, the
252-session live reference history, quote trading status, the confirmed opening
ledger or a clean second account/evidence read are unavailable. Stdout
summaries omit private counts/values and raw error details. Do not present its
blocked report as verified quantities or promote a synthetic fixture as real
account evidence.

Use [broker_now.py](broker_now.py) interactively with the same private environment and optional ledger pipe as broker_daily.py. No scheduled login. Before the open with a verified intervening calendar it uses the existing daily review. Outside that window it shows the latest completed ranking, current account observations and a separate research scenario when evidence permits. The same optional ledger is checked outside pre-open for the exact account and latest completed session. Every allocation is included in the cash and holdings comparison. A missing ledger leaves both results unknown. An unmatched share count, unsettled shares and cash differences remain visible even if another broker limitation already prevents sizing. A symbol with unsettled shares only appears as an unresolved difference when a ledger is supplied, without counting those shares as settled. Matching quantities are independent of the close price check. A reconciled ledger alone does not authorize sizing outside its review window. Unknown dates stay visible. A calendar conflict, a newer unverified report or a missing latest completed scan fails closed. The search spans today and the preceding 7 calendar dates.

The open-session check sends only public shortlist identities to the existing Upstox full quote adapter. A missing token or provider error leaves no quote overlay. Accepted observations require the same symbol and ISIN, coherent circuit limits, and a current-session quote and last trade within 15 minutes. This is a freshness check for display only. The ranking remains fixed. The separate market-hours research scenario below does not authorize an order. The account is checked again before the result is returned. Holdings prices may differ from the completed close. No local account snapshot, broker order or trading permission is created.

Synthetic checks exercise Saturday, pre-open, at-open and missing post-close reports, changed funds, identity mismatch and stale timestamps. Open-session provider behavior still requires a real market-session check. Unverified capital, allocations, broker activity and corporate actions remain barriers to operational quantities.

Outside pre-open, every candidate and existing position includes a retained_action_check for the request date in India, even on closed dates or without a morning plan. The check reads local evidence only. It reports any matching NSE notice by symbol or security identifier, the latest verified Upstox capture time, and whether any retained snapshot identifies an event effective that day. A newer empty capture cannot erase an earlier warning. Missing snapshots and unverified identity are separate states. An absent NSE match may reflect absent evidence. None of these observations certifies completeness or changes quantities. The pre-open holding view shows the same action evidence as the company assessment. Both views name unsettled-only rows separately from settled positions. Outside pre-open, those rows also show the retained check. An unsupported IN9 identifier still allows NSE warnings but cannot receive clearance from the Upstox snapshot reader.

## Completed close scenario

After a verified close or on a verified non-trading day, the current snapshot uses the latest completed trading session. A special session counts. A missing ranking for that close stops the review. No future date, opening quote or morning plan is required. An uncertain intervening calendar prevents sizing.

The private scenario checks all candidates and holdings for corporate actions from that session through the request date, then checks again after calculation. It requires a reconciled allocation ledger, matching closing marks and current account clearance. The current provider cannot establish comprehensive clearance. The isolated tests use synthetic coverage and accounts.

The existing Rank-First Daily retention planner determines requested changes with its usual cash reservations. The separate turnover scenario prices those requests at the completed close and limits each company to 0.5% of median traded value over the last 20 completed sessions. Read requested action and share change separately from the capped change and resulting holding. A requested exit can leave shares. No order, observed fill, updated balance or reusable morning decision is produced. The top-level purchase list remains unset.

## Settled cash changes

Only the current snapshot (`broker_now.py`) and daily report (`broker_daily.py`) accept this extension. Both standalone `broker_handoff.py` modes still require the original ledger format. Keep the original closing ledger and its `cash_paise` intact. Optionally supply a nonempty `settled_cash_changes` list with that ledger. Each entry requires the same `account_id`, a unique nonblank `reference`, an offset-aware `settled_at` in Python ISO format with numeric offset, and a `kind` of `SETTLED_DEPOSIT` or `SETTLED_WITHDRAWAL`. Times must increase strictly after the verified close and through the request cutoff.

Use a positive integer `amount_paise`, nonnegative integer amounts in `allocations_paise` for all 4 original allocation keys summing to the amount, and an integer `balance_after_paise` for total cash after each change. No allocation may go negative. Verify the resulting balance against the fresh broker account. These externally supplied records require independent documentation. Format checks cannot authenticate them, establish payout availability or clear pending activity. Never include pending transfers or use later funds to justify earlier fills. Keep references and ledger contents private. This extension applies only to fresh reviews and leaves scheduled paper balances unchanged.

## Market-hours research scenario

During a verified open session, [the scenario](broker_session_scenario.py) replays the saved morning watchlist at its original timestamp, checks the original evening ranking and independently confirms today's calendar. It reads no expired purchase quantities. It uses the documented allocation ledger and fresh read-only account check to rerun the existing retention planner at the original close. Unresolved account activity or missing action coverage prevents a result. Corporate-action clearance is required for the shortlist in the morning and for every candidate and current holding at request time. The provider currently cannot establish full coverage.

The separate current_research_scenario changes list shows hypothetical signed changes and remaining shares. It uses the displayed ask for a modeled purchase, the bid for a modeled sale, and the same 0.5% prior turnover budget as paper settlement. The requested quantity cannot grow beyond the original plan. A missing verified quote on a changed position, a crossed book or an ask over the original price ceiling withholds the entire scenario. No freed cash is redistributed. The public quote request never adds private holdings. Consequently a required change outside the shortlist also prevents a result. Quotes are checked again for expiry. Sequential reads are not atomic.

A null changes list indicates unavailable evidence. An empty list indicates a complete scenario with no planned changes. A zero simulated change can result from insufficient volume. Quoted prices are observations and the model has no proof of displayed depth, actual fill or current-session execution performance. Top-level purchase quantities remain unavailable outside the authorized pre-open research path. No broker write or automated trading capability is added.
