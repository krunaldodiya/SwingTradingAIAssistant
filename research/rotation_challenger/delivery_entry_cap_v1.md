# Ten percent issuer entry ceiling

[Full results](delivery_entry_cap_v1.json) · [Trial code](delivery_entry_cap.py) · [Closing risk](delivery_portfolio_risk_v1.md) · [Industry control](delivery_sector_hold_v1.md)

**Retain for research only.** Across 2,961 sessions from January 2015 through 14 December 2026, standard win rate gained 1.21 points and the longest completed recovery shortened by 101 sessions. Growth and maximum decline were within the one-point tolerance. Both maximum declines exceeded 25%. Stress ended underwater for 705 sessions, so the completed recovery statistic alone would be misleading.

| Account | Net CAGR | Win rate | Max drawdown | Longest completed recovery in sessions | 2016–25 CAGR |
|---|---:|---:|---:|---:|---:|
| Industry retention | 15.13% | 45.45% | 27.35% | 695 | 15.11% |
| Entry cap | 15.04% | 46.66% | 26.71% | 594 | 14.97% |
| Industry retention stressed | 12.49% | 43.97% | 29.22% | 545 | 12.51% |
| Entry cap stressed | 12.94% | 44.89% | 28.25% | 545 | 13.01% |

Compound calendar returns with existing holdings. At standard costs, the cap earned 9.55% annually in 2016–20 versus 9.87% and 20.67% in 2021–25 versus 20.60%. The ten-year result remains within one point of the previously measured 14.76% Nifty 500 TRI and below the 18.25% Parag Parikh comparison. No new forward validation. Stressed costs add 25 basis points per round trip.

## Protocol

The predeclared trial (22e379be) adds one control after funding. Combine held value and other pending buys across allocations by dated issuer. Pending sales free no exposure. Reduce each funded proposal in order to whole shares that fit 10% of current portfolio equity at its maximum permitted price. Keep unused money in cash. Never raise a limit or increase a quantity. Drift above the cap does not force an exit. Repricing and subsequent trades may raise actual weights. This isolates the entry limit. It does not implement the full pooled allocation, group limits or required reductions.

The first attempt stopped because the simulator flags absence of tradable closes even when verified portfolio marks exist. The completed run independently reconciles each allocation's cash and verified marks to closing equity within ₹0.01 before sizing. Both arms used 545 valuation-only dates. These marks do not supply execution prices. At standard fees the cap reduced 246 of 6,632 proposals and removed 45. Stress reduced 243 of 6,629 and removed 44. Proposals are distinct from fills.

Use the synchronized checkout as in the overlap study. The unchanged policy and industry controls reproduced at both costs including the industry closing queue. Next compare incremental issuer concentration and group concentration with this cap held constant. Keep scanner and paper rules unchanged.
