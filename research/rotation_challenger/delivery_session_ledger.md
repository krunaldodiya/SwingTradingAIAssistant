# Isolated simulation settlement

[Transition](delivery_session_ledger.py) · [Friday to Monday fixture](test_delivery_session_ledger.py) · [Execution replay](delivery_open_projection_v1.md)

The transition requires a private simulation directory outside scheduled paper custody. It takes an immutable previous account and a separately sealed plan containing all four books’ orders, event constraints, prior liquidity and instrument identities. It checks session adjacency from the calendar available by plan time, requires same-day evidence, rejects retention at or after the open, and compares the calendar again after close. The archived opening quotes are observations used for retrospective settlement only.

Each output binds the preceding receipt, plan receipt and market evidence. It records modeled trades, cash, remaining shares, deferred sales and restrictions. The existing immutable publisher creates at most one result at that session path. An identical retry returns the first record unchanged. A changed archive conflicts even if it would produce the same trades.

The test supplies a synthetic plan and quote archive. It exercises an actual persisted simulation receipt in an isolated temporary directory, including a repeated call, conflicting digest, missed cutoff and skipped session. The routine requires trusted upstream records. A checksum alone cannot establish the planner’s authority, completeness of event coverage or the validity of the initial book. No scheduled job calls it. Verify the full producer against a prospective sealed account before enabling scheduled settlement. Broker records remain separate.

## Planner linkage

[Plan producer](delivery_session_plan.py) and the ledger’s plan_session entry point require a private simulation book with its next phase and security identifiers. Evening construction verifies the saved ranking, rebuilds the control for parity, and prices the selected allocation with the delivery planner. The closing inputs include the previous twenty sessions for participation limits. The morning reads the saved ranking without invoking selection, checks the receipt and current calendar, and applies the event veto. Settlement reconstructs the plan from the archived evening evidence and rechecks both order sides. Changing an order and resealing its checksum does not authorize that change.

Tests use a supplied close fixture and synthetic clearance. They check changed ranking, changed quantity, overtime publication, retries, a blocked candidate, immutable links, next-phase progression and an unchanged ending book on a conflicting retry. The 18 December archived liquidity calculation found positive references for 164 ranked names including all ten shortlisted stocks, using 21 December only as an evaluation date. This did not confirm the next session.

At the initial checkpoint no daily account had been seeded. A trusted initial phase, verified next-session evidence by the evening cutoff and complete action evidence for holdings are required. Held securities with incomplete event evidence block this producer. The event-free path cannot handle a new corporate action or identifier transfer. The independent historical simulator supports more cases than this prospective adapter. Do not supply broker holdings or interpret a test as an approved purchase.

An explicit isolated simulation can now start with four equal ₹250,000 cash allocations using the same-day retained ranking. Each session links its closing book to the preceding account, evening proposal and morning plan. The partial-fill fixture carries 52 of 200 requested shares under the shared liquidity limit. Scheduled jobs never initialize this simulation.

An isolated Friday run on 18 December reproduced ten shortlisted names from the retained ranking. Without the adjacent calendar date it saved an unassessed receipt with orders and purchase count unset. The temporary directory was removed. A synthetic morning confirmation linked to the same account and ranking without creating orders. This condition cannot authorize a retrospective decision. See the later cash-only continuity rule below.

The isolated closing planner now shares one dated input snapshot between historical selection verification and liquidity. Later bars are excluded only in this replay context. The original scheduled scan still rejects stale or future closes. The December 18 snapshot reproduced the sealed selection and positive prior traded values for all 164 ranked names including ten shortlisted, with December 21 used only as a hypothetical evaluation date.

## Opt-in simulation companion

The [paper companion](delivery_session_runner.py) remains manual research code
for replay and tests only. It is not invoked by any scheduled unit or wrapper.
No timer initializes it or accesses a broker. The same-day ranking is
independently checked against its archive without another market capture. The
morning uses the saved decision and projects company changes across all four
allocations. Before planning the next evening, the companion settles the
preceding open against verified observations. Missing decisions and unsupported
events cannot advance custody.

**Retired 25 December 2026 IST:** the
[wrapper](../../scripts/daily_delivery_simulation.sh) is a fail-closed
deprecation stub (exit `78`, writes nothing). Scheduled jobs no longer write
`rank-first-simulation-*` or legacy `rank-first-evening`/`rank-first-morning`
projections; the after-close scheduled quantity source is the read-only
owner-attested Rotation-4 readiness review of the verified private ledger.
Existing retained simulation files and receipts remain read-only history and
are not read or migrated by the new schedule. Synthetic clearance tests
demonstrate two simulated buys, not actual approval.

## Prospective isolated pilot

On Friday 18 December 2026 IST, after the routine watchlist, an explicit private simulation origin was verified with ₹10 lakh of simulated cash in four equal allocations, phase zero and standard modeled costs. The companion wrapper reproduced all ten names, no order plan, an unset purchase count and NEXT_SESSION_UNVERIFIED_AT_CLOSE. No broker information was copied. The original scheduled report was unchanged. The existing jobs will now detect this separate pilot directory. Natural pre-open and subsequent closing observations remain pending. This does not promote a strategy or authorize any broker transaction.

A cash-only non-decision can advance after the next confirmed close only with matching evening and timely morning non-decision records, verified adjacency, and unchanged session times. No competing order plan, holdings, restrictions or deferred sales are allowed. The review phase advances with the calendar. Purchase count remains unknown and the simulation records no fills. Missing evidence stops the chain. Tests cover an early settlement attempt, identical retries, conflicting orders, holdings and restrictions.

### Provisional next-day schedule

The isolated simulation can retain the audited December 2026 calendar evidence for an immediately adjacent published trading date when the captured calendar ends at the close. The plan binds the observation to the original ranking and requires a fresh confirmed morning opening at exactly the planned time. Settlement rechecks the original proof at the evening cutoff. No receipt is fetched for an already unassessed evening. Weekends remain outside this fallback. This does not certify corporate actions or establish usable broker cash. Tests exercise synthetic receipts and timing. Scheduled operation awaits a qualifying close.

### Selection and clearance

For an assessed simulation the companion now lists each shortlist member and retained target, evening and morning clearance states, and simulated purchase shares only for surviving reservations. A blocked target count accompanies the simulated purchase count. A target blocked in the evening cannot be added in the morning. A clearance failure is distinct from no addition reserved or exclusion from allocation targets. An unassessed close still has no purchase count.

The current bounded action adapter always rejects exhaustive coverage, even for a valid empty response. Under that adapter alone, an otherwise valid simulation with an empty book can select targets but cannot clear them. Positive-path tests use synthetic clearance. They do not demonstrate production clearance. Obtain dated, exhaustive evidence before relying on scheduled sizing.

### Private calendar handoff

The manual read-only account review may reuse the public adjacent-date receipt attached to a timely simulation close when the original watchlist has no next date. It checks the ranking and source digests, rejects a competing unassessed record, and validates the receipt against the original close cutoff. Only the schedule binding, public proof, ranking header and cutoff reach the private calculation. No simulated cash, positions or orders cross into the broker portfolio. The morning requires the same evidence and a matching current opening before the bell. A later calendar cannot create an evening assessment.

The private report shows action evidence even without a ledger when the session is known. Cash reconciliation, verified allocations and standing instructions remain independent requirements. Synthetic checks exercised positive sizing and rejected changes. The archived 18 December ranking retained all ten names with no eligible schedule binding. No live sizing was verified.

### Settlement replay on account load

For each settled transition, replay the archived close instructions against notices available at the morning cutoff, verify the timely opening plan and reconstruct exchange prices and schedule evidence as of settlement. Run the same participation and cash accounting code used for settlement. Compare the resulting record including fills, cash, deferred exits, restrictions, holdings and security identities before accepting the next balance. Account loading does not rerank. Original close reconstruction still occurs during settlement.

The synthetic participation test carries 52 of 200 requested shares at a price of ₹95. Replacing filled shares with requested shares, changing cash by one paisa, changing the holding identity, inserting a deferred exit or changing the fill count fails even with recomputed checksums. A changed archive also fails. The December 18 pilot had only its original ₹10 lakh simulated cash balance. No prospective fill has been observed yet. Measure replay time as the chain grows.

### Multi-day provisional schedule · 19 December 2026

The pilot can now span up to four calendar days inside the audited December release. Every intervening weekday needs a published closure. Each weekend day must have a published closure or no published hours. A special session, conflicting release, time reversal, missing intervening observation or unsupported month boundary stops this fallback. The public notice window includes the fourth date where needed. The isolated receipt uses a separate schema. Legacy one-day consumers reject it.

The fresh morning calendar must independently establish the adjacent session, the original ranking and the planned opening. Neither simulated holdings nor cash transfer to the manual review. The December 18 observations were replayed only in a test directory. The December 24 to 28 test uses synthetic evidence, including a counterexample with no verified holiday. No previous decision was rewritten. Scheduled acquisition and independent confirmation across a future gap remain unobserved.

## Missing morning receipt after a sealed non-decision · 19 December 2026

Only the isolated simulation may advance an entirely cash account after a missed morning when the previous evening has a sealed unassessed receipt bound to the same ranking and account. Require a same-day schedule identifying the previous session and a verified close strictly before settlement. Pin the calendar evidence and prior evening receipt. Preserve all four cash balances, advance the review phase once, leave purchases unset and record no fills. Show the missing receipt in the next evening report. Replay checks the same evidence again at settlement time.

Any existing morning receipt must pass its original checks. A malformed record, an opening or closing plan, holdings, restricted shares or deferred sales preclude this fallback. A missing morning after a real plan requires separate resolution. No backdated morning assessment or broker operation is permitted. The synthetic weekend test covers this branch, repeated settlement, late conflicts and the report field using a stub next plan. Prospective scheduled confirmation remains open.

## Conflicting assessment records · 19 December 2026 IST

For each date and stage in the isolated simulation, the assessed and unassessed record paths are mutually exclusive. Check the opposite path before retaining a plan and when reading the receipt, including retries and historical settlement replay. Treat a dangling link as conflicting evidence. Preserve the existing files for investigation. These checks detect observed conflicts and do not lock out concurrent writers.

Before the change, 3 synthetic weekend cases allowed conflicting morning paths to coexist, including an assessed plan with simulated purchases. The runner now refuses both directions before writing. The historical settlement check rejects a conflicting unassessed morning link. Tests cover both directions at each stage, other dates, other stages and unchanged retries. The 18 December pilot readback matched the sealed account and original unassessed record with 164 ranked names, 10 shortlisted and no purchase count. No new receipt was generated. Actual next-session execution remains unobserved.

## Calendar reads during account replay

The isolated account loader reads the verified schedule history at the requested cutoff. It filters those records again for each earlier evening, opening and settlement. A second read before returning must reproduce the history visible by the original cutoff. A later request starts fresh. This comparison detects a change visible at the final read and provides no lock against concurrent changes. Direct planning and settlement calls still obtain their own calendar evidence.

The [20-transition regression](test_delivery_session_ledger.py) uses 21 synthetic sessions, an isolated cash account, stub rankings and no morning receipts. It checks the original balances and final receipt with 2 calendar scans, then verifies that the next request fails if the evidence disappears. A separate test changes an observation during replay and checks the cutoff. The partial-fill fixture stubs closing verification and exercises the ledger read count with a modeled opening archive. The count concerns the ledger’s schedule loader. It excludes direct reads of individual session files by digest and other steps outside the account reload.

On 19 December 2026, a local timing run included 19,291 retained schedule records alongside the synthetic schedules. Loading the 20 transitions took 47.01 seconds with 22 scans before the change and 4.56 seconds with 2 scans afterward. Both runs returned the same final receipt digest and ₹10 lakh cash. These are single wall-clock measurements of account loading only. The synthetic sessions do not represent exchange dates or strategy performance. The benchmark excludes historical price reconstruction for filled positions. Scheduled operation with longer histories remains unverified.

The historical price check previously consulted the current schedule for the warm-up extension and the separate expected-session diagnostic. The isolated planner now passes the original evening schedule to both checks. A missing or disputed extension date stops reconstruction. The diagnostic follows the replay calendar’s equal-time conflict rules. The shared V3 reader and fresh scans are unchanged. A [warm-up regression](test_delivery_warmup_snapshot.py) disables the independent calendar readers and tests missing coverage.

A separate read-only exercise used the 18 December retained prices, 164 ranked names and 1 synthetic holding outside the ranking. The price check reproduced the same 165 identifiers with independent calendar scans disabled. The planner still refused incomplete event coverage. This exercise did not represent an actual purchase, settlement or timed end-to-end run.

## Morning action readback · 19 December 2026

The isolated assessed path checks the full set of planned security identifiers, including positions outside the shortlist, against the retained action evidence after order calculation and again after company projection. A change during calculation prevents the initial write. A later difference prevents display and leaves any sealed record intact. The observation and final clock must remain before opening. The readback cannot authorize a previously blocked stock. These are sequential local observations and cannot guarantee instantaneous coverage or discover uncollected notices.

Synthetic tests introduce a notice between calculation and saving, and separately between saving and display. They exercise both a clear plan and a blocked plan, plus changed off-list evidence, clock rollback and expiry at the opening bell. Historical settlement continues to use evidence available at its original decision time. A later display failure does not rewrite the simulated decision. No production account, execution or broker access is involved.
