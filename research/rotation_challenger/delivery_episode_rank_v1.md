# Does a higher evening rank predict a profitable completed trade?

[Scored evidence](delivery_episode_rank_v1.json) · [Runner](delivery_episode_rank.py) · [Compared policies](delivery_sector_hold_v1.md)

Each instrument episode starts when the portfolio first acquires shares and closes when all allocations exit. Use the original native sector-capped shortlist at the prior close, before retention and cash rationing. Corporate-action conversions connect later exits to the original purchase and are excluded from forecast inputs. The target is positive modeled net P&L, including fees. This is conditional on a fill and eventual closure, distinct from a 20-session signal or a portfolio CAGR.

| Account | Closed | Open excluded | Scored | First five wins | Remaining wins | Mean rank forecast | Observed | Pooled Brier | Rank Brier |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Control | 1,339 | 13 | 1,129 | 130/274 | 405/855 | 46.53% | 47.39% | 0.250437 | 0.251021 |
| Industry retention | 1,144 | 13 | 933 | 81/190 | 344/743 | 46.19% | 45.55% | 0.248694 | 0.249470 |
| Control +25 bp | 1,351 | 13 | 1,141 | 130/280 | 393/861 | 44.36% | 45.84% | 0.249516 | 0.249925 |
| Industry retention +25 bp | 1,144 | 12 | 934 | 82/195 | 330/739 | 44.04% | 44.11% | 0.247375 | 0.247953 |

Each forecast uses only episodes closed strictly before the decision date. Require at least 100 completed examples from ten distinct review dates within that rank group. Evaluate both models on the same qualifying rows. Lower Brier is better. Splitting by rank increased error in all four accounts. Differences are small. Groups become eligible at different times and positions overlap. No inference about the profitability of lower ranks or a reason to reverse the ordering follows.

The ffaeec2d execution modules preceded main on the import path. All underlying comparison receipts reproduced. The independent episode grouping reconciled counts, win rates and terminal NAV to each account. Existing open trades remain unscored. This expanding historical check does not constitute an unseen walk-forward test or a validated probability for future purchases.
