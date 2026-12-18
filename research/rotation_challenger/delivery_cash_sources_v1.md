# What happened to the cash reserved each evening?

17 December 2026 · [Account receipts](delivery_bear_hold_capacity_v2.json) · [Aggregate observations](delivery_cash_sources_v1.json) · [Observer](delivery_cash_sources.py)

For Rank-First Daily with weak-market retention, 2,536 of 2,560 funded evenings led to at least one simulated purchase the following session. Only 24 had no purchase. This does not establish that every order filled. The earlier claim that 78% of reserved cash went unused is unsupported.

The strategy reviews one of four allocations each trading day. The following figures are arithmetic means of percentages of that evening’s reviewed allocation value. They measure the cash present before the next open, excluding later sale proceeds. They are neither percentages of the entire portfolio nor sums of rupees across days.

| Market at review | Reviews | Cash before open | Spent incl. fees | Released reservation | Consistent with target cash | Other unreserved |
|---|---:|---:|---:|---:|---:|---:|
| All | 2,960 | 31.030 | 12.942 | 0.579 | 16.905 | 0.604 |
| Decline | 735 | 48.832 | 5.177 | 0.337 | 42.992 | 0.325 |
| Sideways | 870 | 30.511 | 12.625 | 0.520 | 16.002 | 1.363 |
| Rally | 1,355 | 21.707 | 17.358 | 0.748 | 3.334 | 0.267 |

Of the average 13.521 percentage points reserved, 12.942 were spent, roughly 95.7% as a ratio of means. Differences include execution below limit, partial fills and cancellations. The audit does not identify which caused each release. No reviewed target basket was empty. A nonempty basket may contain only held names. No inference about the next session is made for the final close.

The target cash proxy is unreserved cash up to one minus summed target weights times allocation value, before the rebalance buffer. It can include a short list of qualifying names. It is an upper bound on unreserved cash explained by target sizing, not proof that all of it must stay idle. All other unreserved money is reported separately. The residual was largest in sideways conditions. The monthly index comparison uses a different denominator and horizon.

At least one requested quantity exceeded its reservation on 1,548 reviews, including 1,150 of 1,355 rally reviews. Other allocations have separate budgets. Same-open sale proceeds cannot fund new purchases. This can leave requests underfunded even when portfolio cash looks ample.

## Next test

Measure unfunded quantities after excluding already-held names, then separate the effect of the limit buffer, allocation boundaries and unsettled sales. Compare next-session attainable fills and subsequent 20-session outcomes after costs against matched funded candidates. Preserve the overnight cutoff, shared liquidity cap and risk limits. No capital reallocation or strategy promotion based on this audit.

## Verification

All six comparison records reproduced the frozen report exactly, including two uncapped controls. Four capped accounts received diagnostics at standard delivery fees and with 25 additional round-trip basis points. The stressed retention account spent 12.951 points, released 0.581 and had 27 zero-fill evenings out of 2,556 funded reviews. The standard original account spent 14.052 and released 0.641 points. The report tests reconcile the arithmetic by market state, receipt hashes and next-session allocation mapping. The original simulator and saved decisions remain unchanged.
