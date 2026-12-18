# Should daily research prioritize unfunded new companies?

18 December 2026 · Nifty 500 · 2015 to partial December 2026 · [Funding evidence](delivery_funding_v2.md) · [Counts and sensitivities](delivery_funding_outcomes_v1.json)

**Decision.** Keep rank priority. Do not automatically move money between allocations. The matched observations offer no stable advantage to underfunded names. The test does not measure the return on deploying idle cash versus leaving it idle.

Weak-market retention, average net 20-session returns per matched evening

| Comparison | Dates | Fully funded | Short of funds | Difference in points |
|---|---:|---:|---:|---:|
| All, standard fees | 153 | 1.49% | 0.79% | −0.70 |
| All, extra 25 bp | 147 | 1.35% | 0.74% | −0.61 |
| Standard, exits through 2025 | 146 | 1.20% | 0.99% | −0.20 |
| Standard, reviews through 2020 | 72 | −1.17% | 1.04% | +2.22 |
| Standard, reviews from 2021 | 81 | 3.86% | 0.56% | −3.30 |
| Standard, no request for that new issuer in prior 20 sessions | 49 | 1.09% | 0.55% | −0.54 |
| Standard, zero reserved versus full | 85 | 1.56% | −0.64% | −2.20 |

The first row's date-weighted win rates were 55.45% and 52.29%. Underfunded names won the comparison on 79 of 153 dates and the median difference was positive at 1.16 points. Magnitudes drove the negative mean. At higher costs the median was −0.20 points. The original daily control also showed negative mean differences at both cost levels. A positive average in sideways conditions rests on only 15 matched dates at standard costs. Just two matched dates were in declines.

## Method and limits

All six simulation records and the four funding reports matched frozen results. Classify each request from that evening's combined holdings after custody changes. Full means the entire request was reserved. Short includes partial and zero reservations. Simulate the entire requested quantity for both groups independently, using next-session open subject to the original limit and selling at the open 20 sessions later. Apply delivery charges including a separate demat debit per hypothetical sale. Entry replaces recorded buys for that security and keeps sales against the volume budget. Exit retains all recorded volume usage. No same-open sale proceeds or shared cash are simulated.

Standard costs yielded 818 measurable full and 1,311 measurable short observations. Excluded 16 event or restriction conflicts, 9 missing or inactive endpoint quotes, 33 opening gaps over limit and 9 unfinished horizons. No additional capacity exclusions. Known action conflicts are retrospective exclusions, never entry information. This is a price-based comparison without dividend credits. Filter to dates where both groups remain, then average within each group before weighting dates equally. Matched dates are a minority of 934 dates with new-company shortfalls. Horizons overlap, ranks differ, and one issuer can recur. No causal inference, portfolio CAGR, or drawdown improvement follows from these observations.

Next prioritize avoiding unnecessary repeated turnover. For existing holdings only, test skipping top-ups when the shortfall is below 3% of the reviewed allocation value, versus the current 2%. Keep trims unchanged. Keep new entries, mandatory exits, exposure cuts and daily ranking fixed. Compare all costs, turnover, risk, recovery and win rate against the identical reference before considering any change.
