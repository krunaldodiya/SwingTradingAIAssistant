# Limiting repeat exposure across allocations

[Receipt](delivery_overlap_trim_v1.json) from runner 5e256540 using the synchronized engine at 72e8b088 on the import path before main. The later testability change defers loading that engine until command execution. The original retention and unrestricted peer controls reproduced at both cost levels, including matching daily balances, fills and metrics for 2,961 sessions. Annual compounding matches ending NAV to the paise.

At the close, if two or more other allocations hold the same dated issuer, keep 80% of the already funded buy quantity, rounded down to whole shares. Leave unused money in that allocation. No change to selection or the sale rule. Later portfolio decisions can change.

| Costs and policy | Net CAGR | Wins | Maximum decline | Peak to recovery | Fees | Mean exposure |
|---|---:|---:|---:|---:|---:|---:|
| Standard peer | 15.13% | 45.45% | 27.35% | 695 sessions | ₹824,295 | 70.55% |
| Standard reduced | 13.51% | 46.76% | 26.16% | 503 sessions | ₹752,547 | 67.85% |
| Stressed peer | 12.49% | 43.97% | 29.22% | Unrecovered | ₹1,186,359 | 70.51% |
| Stressed reduced | 11.43% | 44.65% | 27.97% | 551 sessions | ₹1,074,675 | 67.78% |

At standard costs 4,870 funded quantities shrank and 368 rounded to zero. Under stress the counts were 4,920 and 442. The reduced accounts ended with pending sale inventory marked at ₹155,998 and ₹125,546 respectively. Their maximum decline shifted from 2024–25 to 2018–20, so the recovery lengths describe different events. Reductions of 1.19 and 1.25 drawdown points are material. Annual growth penalties of 1.62 and 1.06 points also exceed tolerance. Neither account meets the return or risk gates. Keep the rule experimental.
