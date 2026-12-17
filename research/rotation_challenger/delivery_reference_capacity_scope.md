# Nifty 500 daily delivery capacity replay

17 December 2026 IST · ₹10 lakh · 2015 through 14 December 2026

## Status

The frozen engine admits Angel One delivery charging and the native
participation budget together. It rejects that budget when the replay has
position transfers. This check runs at the start of the sleeve generator,
before a fill or valuation. The corrected historical input requires dated
transfers between identifiers. Neither the base-tariff nor the extra 25 bps
capped account has a historical NAV, drawdown, win rate or capacity result.

The [delivery-specific wrapper](portfolio_research.py#L108) checks the daily
review schedule, profile, ledger and fee mode. It admits the budget into the
native call. The [native sleeve guard](precommitted.py#L731) then rejects the
combined budget and transfers with
`position transfers are scoped to the buffered research replay`.
This is an execution-engine compatibility block. Valuation and unresolved-action
checks have yet to run on either historical capped path.

The [frozen delivery baseline](nifty500_daily_angel_one_delivery_v1.json) remains
the uncapped comparator. The preceding
[reference audit](delivery_reference_audit.md) reproduced its exact NAV and
fill hashes for both delivery accounts and both flat controls. The current
historical run was stopped during source preparation and produced no new
uncapped or capped results.

## Verified in isolation

The [research runner](delivery_reference_capacity.py) calls the existing matched
delivery engine with one account-wide 0.5% budget shared by the four sleeves.
It retains original cost, rank, sizing, fee, series and custody inputs. It
distinguishes the native transfer blocker from a missing verified close or an
unresolved held action. A rejected or unresolved capped account gets no score.

The focused suite passed 32 tests. Its native combined-path fixture spent the
same security-day cap across four sleeves, deferred sales on the zero-reference
session, then sold in four separate capped installments. It verified every
posted charge against aggregate cash, rejected a buy funded by a same-opening
sale in the independent cash check and independently reconciled gross traded
value. The direct transfer fixture reproduced the native rejection with no
fills. The mark fixture separated verified valuation-only evidence from an
unconfirmed or absent close. These checks establish mechanics for their
fixtures. The synthetic price or volume does not establish historical capacity.

## Minimum proposed version

Create an explicitly versioned research checkout or archive from the frozen
runner pair and record the old and new source hashes. Add one default-off
cap-and-transfer opt-in to the native sleeve entry and pass it solely from the
versioned daily delivery research entry. Retain the existing guard for all
other combinations. Admission should require the existing daily buffered
whole-share plan, delivery fee ledger, an account-wide exact-ISIN participation
budget and verified transfer receipts. Preserve the original runner pair and
all existing freeze identities.

Keep the current native order of operations. Apply proven share changes to
held and deferred units once before an eligible open. Block both identifiers
on the transition session. Carry the held units, original cost basis and
deferred sale obligation across the verified at-close successor transfer.
Calculate successor capacity from its own prior EQ history. Pending sales
have no cash value until their verified fills settle in the model. A sale that
cannot fill remains in the book and in the queue. If its holding loses verified
valuation, publish the unsupported period and suppress portfolio scores.

Require a synthetic recovery case with a cap-blocked old-identifier sale, a
split, an independently verified successor transfer, and a delayed partial
successor sale. Verify share quantities, no future volumes, cash, basis,
one-time transfer, valuation-only marks, and mandatory exit continuity across
all sleeves. Then rerun both uncapped accounts for exact hash parity and both
capped accounts with identical inputs. Compare results only for accounts with
reconciled and fully verified holdings.

No historical scoring can conclude before that version is implemented and
validated. The current run is held. No frozen file, private market-data store,
PRD or operational workflow was changed.
