# Higher sideways targets only for intended purchases

## Protocol fixed before replay · 19 December 2026 IST

The [paired loss study](delivery_sideways_gap_v1.md) found smaller sales accounted for most incremental loss during 1 decline. Test the same 782 sideways dates as [broader sizing](delivery_sideways_only_v1.md), including the same warm-up. On each eligible reviewed allocation first calculate the ordinary plan using the candidate portfolio's own holdings, equity, settled cash and available prices. Restore full 10% allocation weights only for selected names with positive ordinary purchase requests after the turnover buffer, including requests limited by available cash. Do not alter target weights of holds or sales. Recompute whole-share reservations in original rank order and require identical sell quantities, buy candidate set and price limits. Larger early reservations can crowd out later purchases. This preserves the sale decision on the same book. As holdings diverge, sales can differ from those in the control account.

Run both costs and all 6 controls. Compare realized fills, utilization, CAGR, wins, drawdown, recovery, 2016–2020, 2021–2025, and the decade excluding 2021. Retain the 25% ceiling, conditional research screen at 30% with both growth and win gains ≥3 points, and 1-point materiality threshold. No automatic promotion.

## Results · 19 December 2026 IST

[Replay](delivery_sideways_buys.py) · [Planner checks](test_delivery_sideways_buys.py) · [Evidence](delivery_sideways_buys_v1.json)

All 6 reference runs reproduced. Of 782 eligible reviews at standard costs, 266 changed weights and 245 changed reservations. Larger allocations displaced 27 previously funded reservations. Under stress those counts were 258, 239 and 30 respectively. The same-book comparison preserved all 1,579 standard and 1,582 stressed planned sale quantities. Reservations are plans, not completed purchases.

| Measure | Daily | Buy increases only | Daily +25 bps | Buy increases only +25 bps |
|---|---:|---:|---:|---:|
| Full CAGR | 13.66% | 12.76% | 11.22% | 10.34% |
| Win rate | 46.75% | 46.59% | 45.15% | 44.33% |
| Drawdown magnitude | 26.95% | 28.26% | 29.66% | 29.27% |
| Trough to recovery, sessions | 119 | 121 | 169 | 168 |
| Average invested | 69.07% | 69.44% | 69.02% | 69.39% |
| Closes at ≥95% invested | 166 | 163 | 158 | 147 |
| Ending NAV, ₹ lakh | 46.20 | 42.04 | 35.65 | 32.42 |
| 2016–2020 CAGR | 7.44% | 6.46% | 4.93% | 4.33% |
| 2021–2025 CAGR | 20.86% | 19.60% | 18.46% | 16.94% |
| 2016–2025 CAGR | 13.95% | 12.84% | 11.49% | 10.45% |
| Excluding 2021 | 9.49% | 8.50% | 6.99% | 6.01% |

**Reject.** Against broad sideways sizing, drawdown improved by 1.92 and 1.83 points, but growth fell by 1.04 and 1.33 points. Compared with daily, ordinary drawdown worsened by 1.31 points and the trial trailed in all 6 overlapping 5-year windows at each cost. Standard and stressed fills totaled 13,338 and 13,292. Neither risk screen passed. This finding limits the value of extending a diagnosis from the 2015–2016 decline to other periods. Return to stock selection. Do not infer that the 27 displaced requests alone caused the performance gap.
