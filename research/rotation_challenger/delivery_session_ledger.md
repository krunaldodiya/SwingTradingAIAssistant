# Isolated simulation settlement

[Transition](delivery_session_ledger.py) · [Friday to Monday fixture](test_delivery_session_ledger.py) · [Execution replay](delivery_open_projection_v1.md)

The transition requires a private simulation directory outside scheduled paper custody. It takes an immutable previous account and a separately sealed plan containing all four books’ orders, event constraints, prior liquidity and instrument identities. It checks session adjacency from the calendar available by plan time, requires same-day evidence, rejects retention at or after the open, and compares the calendar again after close. The archived opening quotes are observations used for retrospective settlement only.

Each output binds the preceding receipt, plan receipt and market evidence. It records modeled trades, cash, remaining shares, deferred sales and restrictions. The existing immutable publisher creates at most one result at that session path. An identical retry returns the first record unchanged. A changed archive conflicts even if it would produce the same trades.

The test supplies a synthetic plan and quote archive. It exercises an actual persisted simulation receipt in an isolated temporary directory, including a repeated call, conflicting digest, missed cutoff and skipped session. The routine requires trusted upstream records. A checksum alone cannot establish the planner’s authority, completeness of event coverage or the validity of the initial book. No scheduled job calls it. Verify the full producer against a prospective sealed account before enabling scheduled settlement. Broker records remain separate.

## Planner linkage

[Plan producer](delivery_session_plan.py) and the ledger’s plan_session entry point require a private simulation book with its next phase and security identifiers. Evening construction verifies the saved ranking, rebuilds the control for parity, and prices the selected allocation with the delivery planner. The closing inputs include the previous twenty sessions for participation limits. The morning reads the saved ranking without invoking selection, checks the receipt and current calendar, and applies the event veto. Settlement reconstructs the plan from the archived evening evidence and rechecks both order sides. Changing an order and resealing its checksum does not authorize that change.

Tests use a supplied close fixture and synthetic clearance. They check changed ranking, changed quantity, overtime publication, retries, a blocked candidate, immutable links, next-phase progression and an unchanged ending book on a conflicting retry. The 18 December archived liquidity calculation found positive references for 164 ranked names including all ten shortlisted stocks, using 21 December only as an evaluation date. This did not confirm the next session.

No daily account has been seeded. A trusted initial phase, verified next-session evidence by the evening cutoff and complete action evidence for holdings are required. Held securities with incomplete event evidence block this producer. The event-free path cannot handle a new corporate action or identifier transfer. The independent historical simulator supports more cases than this prospective adapter. Do not supply broker holdings or interpret a test as an approved purchase.

An explicit isolated simulation can now start with four equal ₹250,000 cash allocations using the same-day retained ranking. Each session links its closing book to the preceding account, evening proposal and morning plan. The partial-fill fixture carries 52 of 200 requested shares under the shared liquidity limit. Scheduled jobs never initialize this simulation.

An isolated Friday run on 18 December reproduced ten shortlisted names from the retained ranking. Without the adjacent calendar date it saved an unassessed receipt with orders and purchase count unset. The temporary directory was removed. A synthetic morning confirmation linked to the same account and ranking without creating orders. This condition does not advance the simulation or permit a retrospective trading decision.

The isolated closing planner now shares one dated input snapshot between historical selection verification and liquidity. Later bars are excluded only in this replay context. The original scheduled scan still rejects stale or future closes. The December 18 snapshot reproduced the sealed selection and positive prior traded values for all 164 ranked names including ten shortlisted, with December 21 used only as a hypothetical evaluation date.

## Opt-in simulation companion

The existing watchlist jobs invoke the [paper companion](delivery_session_runner.py) only when the dedicated root contains the separate private directory rank-first-delivery-simulation-v1. It requires an explicit verified simulation origin. No timer initializes it or accesses a broker. The same-day ranking is independently checked against its archive without another market capture. The morning uses the saved decision and projects company changes across all four allocations. Before planning the next evening, the companion settles the preceding open against verified observations. Missing decisions and unsupported events cannot advance custody.

The [wrapper](../../scripts/daily_delivery_simulation.sh) writes private rank-first-simulation evening or morning projections alongside the public-data reports. An attempted retry invalidates the previous projection, including when a subsequent calculation fails. An unassessed close leaves purchase counts unset. Synthetic clearance tests demonstrate two simulated buys, not actual approval. No production origin or historical decision was created. Actual end-to-end scheduled confirmation remains open.
