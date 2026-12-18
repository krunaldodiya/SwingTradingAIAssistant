# Does prior market participation distinguish overlapping positions?

[Paired output](delivery_peer_breadth_v1.json) · [Method](delivery_peer_breadth.py) · [Concentration accounts](delivery_peer_concentration_v1.md)

The replay reproduced the concentration study and its underlying controls with the ffaeec2d execution modules. Compare holdings present after actual opening fills in three or four allocations against those in one or two. For each group divide gross open-to-close P&L by opening capital. Average the difference equally across matched sessions. Use only the preceding close for the existing 50% breadth threshold. Missing comparisons are excluded and counted. No overnight gain, fee allocation or unobservable open enters the estimates.

| Industry retention trial | Below 50%, standard | At least 50%, standard | Below 50%, stressed | At least 50%, stressed |
|---|---:|---:|---:|---:|
| All sessions, basis points | −1.12 | +0.86 | −1.12 | +0.07 |
| 2016–2020 | −7.26 | −1.56 | −7.92 | −3.23 |
| 2021–2025 | +3.49 | +3.83 | +5.35 | +5.70 |
| 2024–25 maximum decline | +6.43 | −15.42 | +5.22 | −14.59 |
| 2018–20 decline | −4.98 | −12.86 | −2.36 | −14.27 |

The full standard trial paired 1,191 thin and 1,671 broad sessions out of 2,961. The prior regime is observable, while actual post-fill groups are retrospective. Stressed charges affect the held inventory, not the measured gross returns. In both market states the sign switched across five-year halves. The original weak-market retention control also showed positive differences in both states across the full history. Do not condition a new overlap limit on this statistic. Selected declines are diagnostic, not independent validation.
