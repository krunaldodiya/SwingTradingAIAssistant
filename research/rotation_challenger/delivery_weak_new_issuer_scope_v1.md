# Weak-close sizing for new issuers under the delivery cap

17 December 2026 IST · Isolated research · Historical comparison unscored

## Predeclared change

The PRD at `09d6b295c205691915c3e87c0c9d04469e23129c` specifies one comparison.
On a decision close whose liquid cohort 20-session median is strictly below
−2%, halve and round down reserved shares for an issuer absent from the four
closing books and from other pending purchases. Keep the weak-market retention
decision, existing additions, exits, original limits and next-open execution
rules. No release of unused reservation can fund a replacement that evening.

The isolated reservation transform uses the engine's issuer snapshot and a
dated issuer callback. It treats pending sales as still occupying an issuer.
It checks all pending purchases in the initial four-sleeve snapshot, excluding
each order only from its own absence test. When two simultaneous reservations
refer to the same issuer, each is therefore an other pending purchase for
the other. That choice uses the known close snapshot and is independent of
review iteration order. A weak close with any unresolved occupied or pending
identity fails attribution before changing any reservation. An unavailable
cohort median is reported and leaves quantities as proposed.

The tested transform produces a smaller reservation at the same limit,
including zero shares when the original reservation was one share. It
records the released delivery-fee-inclusive reservation under the original
tariff and each stress margin. It has no access to the next open and
does not change the native held book or pending sales.

## Native scope check

The [daily issuer hook](portfolio_research.py#L333) drives all four sleeves
to each close by setting `observe_close`. The frozen
[capacity v2 guard](precommitted.py#L711) explicitly rejects that mode.
Omitting the V2 option would instead invoke the original guard against
combining participation and position transfers. The existing issuer hook
also has a veto interface rather than a sizing callback.

The [aggregate scope probe](delivery_weak_new_issuer_scope_v1.json) is bound
to the exact published capacity sources and capped control receipt. At base
cost and at +25 bps, the unsynchronized capped synthetic control ran and
the synchronized capped probe failed before the first close, with no
reservation, fill, liquidity debit or charged fee. A separate uncapped
synthetic control pair showed the expected serialization difference. Exact
daily NAVs, dated fills including their charged fees and sleeve IDs, and
dated fill and exit reasons matched after canonical sorting. The unit checks
also reject a modified fee, sleeve ID, exit reason or NAV.

These tests establish the scope failure. They provide no historical matched
performance for the weak-close sizing rule. The uncapped probes are
illustrative and no capped assumption was removed to produce a score.

## Smallest versioned change that can admit the comparison

Add one default-off synchronized-delivery option to a new version of the
capped research sleeve and its daily issuer observer. Admit the option only
for the existing delivery profile with verified dated transfers, the same
shared cap, all four sleeve states, and the existing whole-share planner.
Allow the observer to reduce only the original close reservations after
funding and before the next open. Leave the frozen V2 runner at its current
digests. No timer, paper, or installed profile needs this research option.

Before scoring a candidate, replay both synchronized controls at base and
stress costs. Check the full daily NAV traces, canonical dated fills with
exact charges and sleeves, and the terminal holdings and delayed exit queues
against the original sleeve-major controls. Canonical sorting fixes reporting
order only. If fees are assigned differently among sleeves or losses change,
the mismatch must be explained at the first divergent fill or close.

## Verification

Run the [synthetic diagnostic](delivery_weak_new_issuer.py) with the existing
research interpreter via `PYTHONHASHSEED=0 PYTHONPATH="$PWD:$PWD/src"`. The
frozen source and receipt checks run before it writes its aggregate result.
All 58 focused tests passed. No heavy historical run was started for this
blocked comparison. No operational, PRD, or frozen engine files changed.
